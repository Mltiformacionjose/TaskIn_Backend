"""Eliminar la cuenta (RF-07), propuesta v0.8 (P-40).

Reglas (NEX-DOC-001 §8): se borran sus listas personales; si es propietaria
de listas compartidas, antes tiene que transferirlas; sus tareas en listas
de otras personas siguen, con autor «usuario eliminado».

Aplicación real sobre taskin_test (esquema temporal), a través de la API.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Invitation, Notification, Task, TaskAssignee, TaskList, User, UserSession

pytestmark = pytest.mark.integration


def password(name: str) -> str:
    return f"{name}-contraseña-larga"  # la de conftest.api.person


def delete_account(client: TestClient, name: str, secret: str | None = None):
    return client.post("/api/v1/me/delete", json={"current_password": secret or password(name)})


def new_list(client: TestClient, name: str = "Equipo", list_type: str = "shared") -> int:
    return client.post("/api/v1/lists", json={"name": name, "list_type": list_type}).json()["id"]


def new_task(client: TestClient, list_id: int, title: str, **fields) -> int:
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": title, **fields}).json()["id"]


def join(owner: TestClient, guest: TestClient, list_id: int, username: str) -> None:
    invitation = owner.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": username}).json()
    assert guest.post(f"/api/v1/invitations/{invitation['id']}/accept").status_code == 200


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where))


def test_deleting_the_account_removes_what_was_only_mine(api, model_session: Session) -> None:
    luis = api.person("luis")
    personal = new_list(luis, "Casa", "personal")
    new_task(luis, personal, "Comprar pan")
    trashed = new_list(luis, "Vieja")
    luis.delete(f"/api/v1/lists/{trashed}")

    response = delete_account(luis, "luis")

    assert response.status_code == 204
    assert "taskin_session" in response.headers.get("set-cookie", "")
    model_session.expire_all()
    assert model_session.get(User, luis.user_id) is None
    assert count(model_session, TaskList, TaskList.owner_id == luis.user_id) == 0
    assert count(model_session, Task) == 0
    assert count(model_session, UserSession) == 0
    # La sesión ya no vale.
    assert luis.get("/api/v1/me").status_code == 401


def test_my_tasks_in_other_lists_stay_without_author(api, model_session: Session) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    team = new_list(ana)
    join(ana, luis, team, "luis")
    mine = new_task(luis, team, "De Luis")
    assigned = new_task(ana, team, "Para Luis", assignee_ids=[luis.user_id])

    assert delete_account(luis, "luis").status_code == 204

    tasks = {t["id"]: t for t in ana.get(f"/api/v1/lists/{team}/tasks").json()}
    assert set(tasks) == {mine, assigned}
    assert tasks[mine]["creator_id"] is None
    assert tasks[assigned]["assignee_ids"] == []
    assert [m["username"] for m in ana.get(f"/api/v1/lists/{team}/members").json()] == ["ana"]
    model_session.expire_all()
    assert count(model_session, TaskAssignee) == 0
    assert count(model_session, Invitation) == 0
    assert count(model_session, Notification, Notification.user_id == luis.user_id) == 0

    history = ana.get(f"/api/v1/lists/{team}/activity").json()
    left = history[0]
    assert (left["action"], left["actor_id"], left["target_user_id"], left["target_username"]) == (
        "member_left",
        None,
        None,
        None,
    )
    created = next(e for e in history if e["task_id"] == mine and e["action"] == "task_created")
    assert (created["actor_id"], created["actor_username"]) == (None, None)


def test_owners_of_shared_lists_must_transfer_them_first(api) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    first, second = new_list(ana, "Club"), new_list(ana, "Viaje")
    join(ana, luis, first, "luis")

    response = delete_account(ana, "ana")

    assert error(response) == (409, "owns_shared_lists")
    assert "«Club»" in response.json()["error"]["message"]
    assert "«Viaje»" in response.json()["error"]["message"]
    assert ana.get("/api/v1/me").status_code == 200

    ana.post(f"/api/v1/lists/{first}/transfer", json={"user_id": luis.user_id})
    ana.delete(f"/api/v1/lists/{second}")  # en la papelera ya no cuenta
    assert delete_account(ana, "ana").status_code == 204
    assert [lst["name"] for lst in luis.get("/api/v1/lists").json()] == ["Mis tareas", "Club"]


def test_the_current_password_is_required(api) -> None:
    luis = api.person("luis")

    assert error(delete_account(luis, "luis", "otra-contraseña")) == (400, "invalid_password")
    assert luis.post("/api/v1/me/delete", json={}).status_code == 422
    assert luis.get("/api/v1/me").status_code == 200
    assert api.anonymous().post("/api/v1/me/delete", json={"current_password": "x"}).status_code == 401


def test_too_many_wrong_passwords_are_limited(api) -> None:
    luis = api.person("luis")
    for _ in range(10):
        delete_account(luis, "luis", "otra-contraseña")

    assert error(delete_account(luis, "luis")) == (429, "too_many_attempts")


def test_the_username_and_email_can_be_used_again(api) -> None:
    luis = api.person("luis")
    delete_account(luis, "luis")

    again = api.person("luis")
    assert again.get("/api/v1/me").json()["username"] == "luis"
