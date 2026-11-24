"""Avisos internos: asignación, vencimiento, invitación, interruptor y lectura.

RF-33, RF-36, ADR-0010; CA-12 y CA-24. Aplicación real sobre taskin_test.
Las fechas se calculan desde hoy para que las pruebas no caduquen.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Notification

pytestmark = pytest.mark.integration

YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def kinds(client: TestClient) -> list[tuple[str, str | None]]:
    return [(n["notification_type"], n["task_title"]) for n in client.get("/api/v1/notifications").json()]


def new_task(client: TestClient, list_id: int, **fields) -> dict:
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Tarea", **fields}).json()


def default_list(client: TestClient) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


@pytest.fixture
def team(api):
    """Ana es propietaria de «Equipo» y Luis la aceptó."""
    ana, luis = api.person("ana"), api.person("luis")
    list_id = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    return ana, luis, list_id


# ---------- Asignación


def test_assigned_people_are_notified_but_not_the_author(team) -> None:
    ana, luis, list_id = team
    new_task(ana, list_id, title="Informe", assignee_ids=[ana.user_id, luis.user_id])

    assert kinds(luis)[0] == ("task_assigned", "Informe")
    assert [k for k in kinds(ana) if k[0] == "task_assigned"] == []


def test_only_newly_assigned_people_are_notified(team) -> None:
    ana, luis, list_id = team
    task = new_task(luis, list_id, title="Informe", assignee_ids=[luis.user_id])
    url = f"/api/v1/tasks/{task['id']}"

    luis.patch(url, json={"assignee_ids": [luis.user_id, ana.user_id]})
    luis.patch(url, json={"assignee_ids": [luis.user_id, ana.user_id], "title": "Otro"})

    assert [k for k in kinds(ana) if k[0] == "task_assigned"] == [("task_assigned", "Otro")]


def test_the_switch_stops_new_notifications(team) -> None:
    ana, luis, list_id = team
    luis.patch("/api/v1/me/settings", json={"notifications_enabled": False})
    new_task(ana, list_id, due_date=YESTERDAY, assignee_ids=[luis.user_id])

    # Solo queda el aviso de la invitación, recibido antes de apagarlo.
    assert kinds(luis) == [("invitation_received", None)]


# ---------- Vencimiento (ADR-0010)


def test_overdue_tasks_notify_their_assignees_once(team, model_session: Session) -> None:
    ana, luis, list_id = team
    new_task(ana, list_id, title="Vencida", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    new_task(ana, list_id, title="Mañana", due_date=TOMORROW, assignee_ids=[luis.user_id])
    new_task(ana, list_id, title="Sin responsable", due_date=YESTERDAY)
    done = new_task(ana, list_id, title="Hecha", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    ana.patch(f"/api/v1/tasks/{done['id']}", json={"status": "done"})

    luis.get("/api/v1/notifications")
    overdue = [k for k in kinds(luis) if k[0] == "task_overdue"]

    assert overdue == [("task_overdue", "Vencida")]
    assert [k for k in kinds(ana) if k[0] == "task_overdue"] == []
    count = select(func.count()).select_from(Notification).where(Notification.notification_type == "task_overdue")
    assert model_session.scalar(count) == 1


def test_overdue_tasks_of_a_personal_list_notify_its_owner(api) -> None:
    ana = api.person("ana")
    new_task(ana, default_list(ana), title="Mía", due_date=YESTERDAY)

    assert kinds(ana) == [("task_overdue", "Mía")]


# ---------- Invitación, orden, 30 días y lectura


def test_invitations_show_their_list(api) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    list_id = ana.post("/api/v1/lists", json={"name": "Club", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()

    (notice,) = luis.get("/api/v1/notifications").json()
    assert notice | {"id": 0, "created_at": ""} == {
        "id": 0,
        "notification_type": "invitation_received",
        "task_id": None,
        "task_title": None,
        "invitation_id": invitation["id"],
        "list_id": list_id,
        "list_name": "Club",
        "created_at": "",
        "read_at": None,
    }


def test_newest_first_and_only_the_last_30_days(team, model_session: Session) -> None:
    ana, luis, list_id = team
    old = new_task(ana, list_id, title="Antigua", assignee_ids=[luis.user_id])
    new_task(ana, list_id, title="Nueva", assignee_ids=[luis.user_id])
    model_session.execute(
        update(Notification)
        .where(Notification.task_id == old["id"])
        .values(created_at=datetime.now(timezone.utc) - timedelta(days=31))
    )

    assert [k[1] for k in kinds(luis)] == ["Nueva", None]


def test_mark_as_read_and_unread(team) -> None:
    ana, luis, list_id = team
    new_task(ana, list_id, assignee_ids=[luis.user_id])
    notice_id = luis.get("/api/v1/notifications").json()[0]["id"]
    url = f"/api/v1/notifications/{notice_id}"

    assert luis.patch(url, json={"read": True}).json()["read_at"] is not None
    assert luis.patch(url, json={"read": False}).json()["read_at"] is None
    assert ana.patch(url, json={"read": True}).status_code == 404
    assert luis.patch("/api/v1/notifications/999999", json={"read": True}).status_code == 404


def test_notifications_require_a_session(api) -> None:
    assert api.anonymous().get("/api/v1/notifications").status_code == 401
