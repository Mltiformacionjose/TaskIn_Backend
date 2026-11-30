"""Matriz de acceso: cada ruta con un identificador frente a cada tipo de persona (paso 2, 2026-11-27).

Petición de la profesora: si alguien cambia el ``list_id`` (o cualquier otro
identificador) de la dirección por uno que no conoce o al que no tiene
derecho, no debe ver ni cambiar nada. Reglas que se comprueban:

1. Quien no es miembro (ajena, invitación pendiente, ex miembro expulsado)
   recibe exactamente la misma respuesta que con un identificador que no
   existe: 404 con el mismo cuerpo. Así no se puede averiguar qué
   identificadores existen recorriéndolos (enumeración).
2. Ninguna de esas peticiones cambia nada en la base.
3. Un miembro que no es propietario recibe 403 en lo reservado al propietario.
4. Identificadores raros (negativos, enormes, texto) no provocan errores 500.
"""

from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Activity, Invitation, Notification, Task, TaskList, User

pytestmark = pytest.mark.integration

API = "/api/v1"
MISSING = 987_654_321


@dataclass
class World:
    owner: TestClient
    member: TestClient
    pending: TestClient
    removed: TestClient
    outsider: TestClient
    list_id: int
    task_id: int
    notification_id: int
    invitation_id: int


def _invite_and_accept(owner: TestClient, guest: TestClient, list_id: int) -> int:
    invitation = owner.post(f"{API}/lists/{list_id}/invitations", json={"identifier": guest.user.username})
    assert invitation.status_code == 201, invitation.text
    accepted = guest.post(f"{API}/invitations/{invitation.json()['id']}/accept")
    assert accepted.status_code == 200, accepted.text
    return invitation.json()["id"]


@pytest.fixture()
def world(api) -> World:
    owner, member, pending, removed, outsider = (
        api.person(name) for name in ("propietaria", "miembro", "pendiente", "expulsado", "ajena")
    )
    lst = owner.post(f"{API}/lists", json={"name": "Secreta", "description": "Solo miembros", "list_type": "shared"})
    assert lst.status_code == 201, lst.text
    list_id = lst.json()["id"]
    _invite_and_accept(owner, member, list_id)
    _invite_and_accept(owner, removed, list_id)
    assert owner.delete(f"{API}/lists/{list_id}/members/{removed.user_id}").status_code == 204
    invitation = owner.post(f"{API}/lists/{list_id}/invitations", json={"identifier": pending.user.username})
    assert invitation.status_code == 201, invitation.text
    task = owner.post(
        f"{API}/lists/{list_id}/tasks",
        json={"title": "Plan secreto", "description": "Datos privados", "due_date": None, "assignee_ids": [member.user_id]},
    )
    assert task.status_code == 201, task.text
    notifications = member.get(f"{API}/notifications").json()
    assigned = next(n for n in notifications if n["notification_type"] == "task_assigned")
    return World(
        owner, member, pending, removed, outsider,
        list_id=list_id, task_id=task.json()["id"],
        notification_id=assigned["id"], invitation_id=invitation.json()["id"],
    )


def _snapshot(db: Session) -> tuple:
    """Huella de todo lo que una petición podría cambiar."""
    db.expire_all()
    return (
        db.scalar(select(func.count()).select_from(TaskList)),
        db.scalar(select(func.count()).select_from(Task)),
        db.scalar(select(func.count()).select_from(Invitation)),
        db.scalar(select(func.count()).select_from(Activity)),
        tuple(db.execute(select(TaskList.id, TaskList.name, TaskList.owner_id, TaskList.deleted_at).order_by(TaskList.id)).all()),
        tuple(db.execute(select(Task.id, Task.title, Task.status, Task.list_id, Task.deleted_at).order_by(Task.id)).all()),
        tuple(db.execute(select(Invitation.id, Invitation.status).order_by(Invitation.id)).all()),
        tuple(db.execute(select(Notification.id, Notification.read_at).order_by(Notification.id)).all()),
    )


# Rutas de una lista o de una tarea. {list} y {task} se sustituyen por el identificador.
LIST_ROUTES = [
    ("GET", "/lists/{list}", None),
    ("PATCH", "/lists/{list}", {"name": "Robada"}),
    ("DELETE", "/lists/{list}", None),
    ("POST", "/lists/{list}/restore", None),
    ("GET", "/lists/{list}/members", None),
    ("GET", "/lists/{list}/activity", None),
    ("GET", "/lists/{list}/tasks", None),
    ("POST", "/lists/{list}/tasks", {"title": "Intrusa", "description": None, "due_date": None, "assignee_ids": []}),
    ("GET", "/lists/{list}/invitations", None),
    ("POST", "/lists/{list}/invitations", {"identifier": "ajena"}),
    ("DELETE", "/lists/{list}/members/{member}", None),
    ("POST", "/lists/{list}/leave", None),
    ("POST", "/lists/{list}/transfer", {"user_id": "{self}"}),
]
TASK_ROUTES = [
    ("GET", "/tasks/{task}", None),
    ("PATCH", "/tasks/{task}", {"title": "Cambiada", "status": "done"}),
    ("DELETE", "/tasks/{task}", None),
    ("POST", "/tasks/{task}/restore", None),
]


def _call(client: TestClient, method: str, path: str, body):
    return client.request(method, f"{API}{path}", json=body)


def _fill(path: str, world: World, list_id, task_id, client: TestClient) -> str:
    return (
        path.replace("{list}", str(list_id))
        .replace("{task}", str(task_id))
        .replace("{member}", str(world.member.user_id))
    )


def _body(body, client: TestClient):
    if isinstance(body, dict) and body.get("user_id") == "{self}":
        return {"user_id": client.user_id}
    return body


@pytest.mark.parametrize("who", ["outsider", "pending", "removed"])
@pytest.mark.parametrize(("method", "path", "body"), LIST_ROUTES + TASK_ROUTES)
def test_without_access_the_answer_is_the_same_as_for_a_missing_id_and_nothing_changes(
    world: World, model_session: Session, who: str, method: str, path: str, body
) -> None:
    client: TestClient = getattr(world, who)
    before = _snapshot(model_session)

    real = _call(client, method, _fill(path, world, world.list_id, world.task_id, client), _body(body, client))
    missing = _call(client, method, _fill(path, world, MISSING, MISSING, client), _body(body, client))

    assert real.status_code == 404, f"{who} {method} {path}: {real.status_code} {real.text}"
    assert real.json() == missing.json(), "la respuesta delata que el identificador existe"
    assert "Plan secreto" not in real.text and "Secreta" not in real.text
    assert _snapshot(model_session) == before, f"{who} {method} {path} cambió datos"


OWNER_ONLY = [
    ("PATCH", "/lists/{list}", {"name": "Renombrada"}),
    ("DELETE", "/lists/{list}", None),
    ("GET", "/lists/{list}/invitations", None),
    ("POST", "/lists/{list}/invitations", {"identifier": "ajena"}),
    ("DELETE", "/lists/{list}/members/{member}", None),
    ("POST", "/lists/{list}/transfer", {"user_id": "{self}"}),
]


@pytest.mark.parametrize(("method", "path", "body"), OWNER_ONLY)
def test_a_member_gets_403_for_owner_only_actions_and_nothing_changes(
    world: World, model_session: Session, method: str, path: str, body
) -> None:
    before = _snapshot(model_session)
    response = _call(world.member, method, _fill(path, world, world.list_id, world.task_id, world.member), _body(body, world.member))
    assert response.status_code == 403, f"{method} {path}: {response.status_code} {response.text}"
    assert response.json()["error"]["code"] == "not_owner"
    assert _snapshot(model_session) == before


def test_members_can_read_what_they_share(world: World) -> None:
    for path in ("/lists/{list}", "/lists/{list}/members", "/lists/{list}/activity", "/lists/{list}/tasks", "/tasks/{task}"):
        response = world.member.get(f"{API}{_fill(path, world, world.list_id, world.task_id, world.member)}")
        assert response.status_code == 200, f"{path}: {response.text}"


def test_a_task_cannot_be_moved_to_another_list_by_sending_list_id(world: World, model_session: Session) -> None:
    mine = world.outsider.post(f"{API}/lists", json={"name": "Mía", "description": None, "list_type": "personal"}).json()
    response = world.owner.patch(f"{API}/tasks/{world.task_id}", json={"title": "Sigue aquí", "list_id": mine["id"]})
    assert response.status_code == 200
    model_session.expire_all()
    assert model_session.get(Task, world.task_id).list_id == world.list_id


def test_other_peoples_notifications_look_missing_and_stay_unread(world: World, model_session: Session) -> None:
    path = f"{API}/notifications/{world.notification_id}"
    for client in (world.owner, world.outsider, world.pending):
        real = client.patch(path, json={"read": True})
        missing = client.patch(f"{API}/notifications/{MISSING}", json={"read": True})
        assert real.status_code == 404 and real.json() == missing.json()
    model_session.expire_all()
    assert model_session.get(Notification, world.notification_id).read_at is None
    assert world.member.patch(path, json={"read": True}).status_code == 200


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_only_the_invited_person_can_answer_an_invitation(world: World, model_session: Session, action: str) -> None:
    path = f"{API}/invitations/{world.invitation_id}/{action}"
    before = _snapshot(model_session)
    for client in (world.owner, world.member, world.outsider, world.removed):
        real = client.post(path)
        missing = client.post(f"{API}/invitations/{MISSING}/{action}")
        assert real.status_code == 404 and real.json() == missing.json(), f"{action}: {real.status_code} {real.text}"
    assert _snapshot(model_session) == before
    assert world.pending.post(path).status_code == 200


def test_a_list_in_the_trash_is_invisible_even_to_its_members(world: World) -> None:
    assert world.owner.delete(f"{API}/lists/{world.list_id}").status_code == 204
    for path in (f"/lists/{world.list_id}", f"/lists/{world.list_id}/tasks", f"/tasks/{world.task_id}"):
        assert world.member.get(f"{API}{path}").status_code == 404
    assert world.member.post(f"{API}/lists/{world.list_id}/restore").status_code == 404
    assert world.owner.post(f"{API}/lists/{world.list_id}/restore").status_code == 200


def test_without_a_session_every_id_route_answers_401(api, world: World) -> None:
    anonymous = api.anonymous()
    for method, path, body in LIST_ROUTES + TASK_ROUTES:
        response = _call(anonymous, method, _fill(path, world, world.list_id, world.task_id, anonymous), body if not isinstance(body, dict) or body.get("user_id") != "{self}" else {"user_id": 1})
        assert response.status_code == 401, f"{method} {path}: {response.status_code}"


@pytest.mark.parametrize("raw_id", ["0", "-1", "2147483648", "99999999999999999999", "abc", "1.5", "1%20OR%201=1"])
@pytest.mark.parametrize("prefix", ["/lists/", "/tasks/", "/notifications/", "/invitations/"])
def test_odd_ids_never_cause_a_server_error(world: World, raw_id: str, prefix: str) -> None:
    method, suffix, body = {
        "/lists/": ("GET", "", None),
        "/tasks/": ("GET", "", None),
        "/notifications/": ("PATCH", "", {"read": True}),
        "/invitations/": ("POST", "/accept", None),
    }[prefix]
    response = world.outsider.request(method, f"{API}{prefix}{raw_id}{suffix}", json=body)
    assert response.status_code in (404, 422), f"{prefix}{raw_id}: {response.status_code} {response.text}"
    assert "Traceback" not in response.text and "psycopg" not in response.text.lower()


@pytest.mark.parametrize("raw_id", ["0", "-1", "2147483648", "99999999999999999999"])
def test_odd_ids_in_query_and_body_are_rejected_before_reaching_the_database(world: World, raw_id: str) -> None:
    big = int(raw_id)
    calls = [
        world.owner.get(f"{API}/lists/{world.list_id}/activity?task_id={raw_id}"),
        world.owner.get(f"{API}/dashboard/stats?list_id={raw_id}"),
        world.owner.post(
            f"{API}/lists/{world.list_id}/tasks",
            json={"title": "Con responsable raro", "description": None, "due_date": None, "assignee_ids": [big]},
        ),
        world.owner.patch(f"{API}/tasks/{world.task_id}", json={"assignee_ids": [big]}),
        world.owner.post(f"{API}/lists/{world.list_id}/transfer", json={"user_id": big}),
    ]
    for response in calls:
        assert response.status_code == 422, f"{response.request.url}: {response.status_code} {response.text}"


def test_the_largest_valid_id_is_simply_not_found(world: World) -> None:
    assert world.outsider.get(f"{API}/lists/2147483647").status_code == 404
    assert world.outsider.get(f"{API}/tasks/2147483647").status_code == 404
