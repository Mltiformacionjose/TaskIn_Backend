"""Listas: crear, listar con resumen, ver, borrar y miembros (RF-08 a RF-10, RF-17, RF-24).

Aplicación real sobre taskin_test (esquema temporal). Como las rutas de
invitaciones aún no existen, la pertenencia se prepara escribiendo
invitaciones directamente en la base.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Invitation, Task, TaskList

pytestmark = pytest.mark.integration

SHARED = {"name": "Equipo", "description": "Trabajo de clase", "list_type": "shared"}


def create(client: TestClient, **changes):
    return client.post("/api/v1/lists", json={**SHARED, **changes})


def invite(db: Session, list_id: int, user_id: int, status: str = "accepted") -> None:
    db.add(
        Invitation(
            list_id=list_id,
            invited_user_id=user_id,
            status=status,
            responded_at=None if status == "pending" else datetime.now(timezone.utc),
        )
    )
    db.flush()


def add_task(db: Session, list_id: int, creator_id: int, status: str = "todo") -> None:
    db.add(
        Task(
            list_id=list_id,
            title="Tarea",
            creator_id=creator_id,
            status=status,
            completed_at=datetime.now(timezone.utc) if status == "done" else None,
        )
    )
    db.flush()


def default_list_id(client: TestClient) -> int:
    (row,) = [lst for lst in client.get("/api/v1/lists").json() if lst["is_default"]]
    return row["id"]


def error_code(response) -> str:
    return response.json()["error"]["code"]


# ---------- Crear (RF-08, RF-09)


def test_create_a_shared_list(api) -> None:
    ana = api.person("ana")
    response = create(ana, name="  Equipo  ", description="  Trabajo de clase ")

    assert response.status_code == 201
    body = response.json()
    assert body == {
        "id": body["id"],
        "name": "Equipo",
        "description": "Trabajo de clase",
        "list_type": "shared",
        "owner_id": ana.user_id,
        "is_default": False,
        "due_date_required": False,
    }


def test_new_list_is_never_the_default_one_and_blank_description_is_null(api) -> None:
    ana = api.person("ana")
    body = create(ana, list_type="personal", description="   ", is_default=True).json()

    assert body["is_default"] is False
    assert body["description"] is None
    assert body["list_type"] == "personal"


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"name": "   "}, "name"),
        ({"name": "x" * 151}, "name"),
        ({"description": "x" * 501}, "description"),
        ({"list_type": "publica"}, "list_type"),
    ],
)
def test_create_validates_the_fields(api, changes: dict, field: str) -> None:
    response = create(api.person("ana"), **changes)

    assert response.status_code == 422
    assert response.json()["error"]["fields"] == [field]


def test_lists_require_a_session(api) -> None:
    anonymous = api.anonymous()

    assert error_code(anonymous.get("/api/v1/lists")) == "not_authenticated"
    assert create(anonymous).status_code == 401


# ---------- Listar con resumen (RF-10, WF-002)


def test_my_lists_show_the_default_one_first_with_their_counts(
    api, model_session: Session
) -> None:
    ana = api.person("ana")
    luis = api.person("luis")
    team = create(ana).json()["id"]
    invite(model_session, team, luis.user_id)
    add_task(model_session, team, ana.user_id)
    add_task(model_session, team, ana.user_id, "in_progress")
    add_task(model_session, team, luis.user_id, "done")

    lists = ana.get("/api/v1/lists").json()

    assert [(lst["name"], lst["is_default"]) for lst in lists] == [
        ("Mis tareas", True),
        ("Equipo", False),
    ]
    assert lists[0] | {"id": 0} == {
        "id": 0,
        "name": "Mis tareas",
        "description": None,
        "list_type": "personal",
        "owner_id": ana.user_id,
        "is_default": True,
        "due_date_required": False,
        "task_count": 0,
        "done_count": 0,
        "member_count": 1,
    }
    assert (lists[1]["task_count"], lists[1]["done_count"], lists[1]["member_count"]) == (3, 1, 2)


def test_lists_shared_with_me_appear_only_once_accepted(api, model_session: Session) -> None:
    ana = api.person("ana")
    luis = api.person("luis")
    accepted = create(ana, name="Aceptada").json()["id"]
    invite(model_session, accepted, luis.user_id)
    for status in ("pending", "rejected", "cancelled", "removed"):
        other = create(ana, name=status).json()["id"]
        invite(model_session, other, luis.user_id, status)

    names = [lst["name"] for lst in luis.get("/api/v1/lists").json()]
    assert names == ["Mis tareas", "Aceptada"]


def test_other_peoples_lists_are_not_listed(api) -> None:
    ana = api.person("ana")
    create(ana)

    assert [lst["name"] for lst in api.person("luis").get("/api/v1/lists").json()] == ["Mis tareas"]


# ---------- Ver una lista


def test_members_can_see_a_list(api, model_session: Session) -> None:
    ana = api.person("ana")
    luis = api.person("luis")
    team = create(ana).json()
    invite(model_session, team["id"], luis.user_id)

    assert ana.get(f"/api/v1/lists/{team['id']}").json() == team
    assert luis.get(f"/api/v1/lists/{team['id']}").json() == team


def test_non_members_get_the_same_404_as_for_a_missing_list(api, model_session: Session) -> None:
    ana = api.person("ana")
    luis = api.person("luis")
    team = create(ana).json()["id"]
    invite(model_session, team, luis.user_id, "pending")

    foreign = luis.get(f"/api/v1/lists/{team}")
    missing = luis.get("/api/v1/lists/999999")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert error_code(foreign) == "not_found"


# ---------- Miembros (RF-24)


def test_members_are_the_owner_first_and_then_who_accepted(api, model_session: Session) -> None:
    ana = api.person("ana")
    luis = api.person("luis")
    eva = api.person("eva")
    team = create(ana).json()["id"]
    invite(model_session, team, luis.user_id)
    invite(model_session, team, eva.user_id, "pending")

    expected = [
        {"user_id": ana.user_id, "username": "ana", "is_owner": True},
        {"user_id": luis.user_id, "username": "luis", "is_owner": False},
    ]
    assert ana.get(f"/api/v1/lists/{team}/members").json() == expected
    assert luis.get(f"/api/v1/lists/{team}/members").json() == expected
    assert eva.get(f"/api/v1/lists/{team}/members").status_code == 404


# ---------- Borrar (RF-17)


def test_owner_sends_a_list_to_the_trash_keeping_everything_inside(
    api, model_session: Session
) -> None:
    """RF-18 (v0.8): nadie la ve, pero sus tareas e invitaciones siguen en la base."""
    ana = api.person("ana")
    luis = api.person("luis")
    team = create(ana).json()["id"]
    invite(model_session, team, luis.user_id)
    add_task(model_session, team, ana.user_id)

    response = ana.delete(f"/api/v1/lists/{team}")

    assert response.status_code == 204
    model_session.expire_all()
    assert model_session.get(TaskList, team).deleted_at is not None
    assert model_session.scalar(select(func.count()).select_from(Task)) == 1
    assert model_session.scalar(select(func.count()).select_from(Invitation)) == 1
    assert ana.get(f"/api/v1/lists/{team}").status_code == 404
    assert luis.get(f"/api/v1/lists/{team}").status_code == 404
    assert [lst["name"] for lst in ana.get("/api/v1/lists").json()] == ["Mis tareas"]
    assert [lst["name"] for lst in luis.get("/api/v1/lists").json()] == ["Mis tareas"]


def test_the_default_list_cannot_be_deleted(api) -> None:
    ana = api.person("ana")
    response = ana.delete(f"/api/v1/lists/{default_list_id(ana)}")

    assert response.status_code == 409
    assert error_code(response) == "default_list"


def test_a_member_who_is_not_the_owner_cannot_delete(api, model_session: Session) -> None:
    ana = api.person("ana")
    luis = api.person("luis")
    team = create(ana).json()["id"]
    invite(model_session, team, luis.user_id)

    response = luis.delete(f"/api/v1/lists/{team}")
    assert response.status_code == 403
    assert error_code(response) == "not_owner"
    assert ana.get(f"/api/v1/lists/{team}").status_code == 200


def test_non_members_cannot_delete_and_learn_nothing(api) -> None:
    team = create(api.person("ana")).json()["id"]
    luis = api.person("luis")

    assert error_code(luis.delete(f"/api/v1/lists/{team}")) == "not_found"
    assert error_code(luis.delete("/api/v1/lists/999999")) == "not_found"
