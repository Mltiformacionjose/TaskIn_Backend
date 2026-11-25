"""Correos de vencimiento (RF-35): la tarea app.jobs.due_emails.

Aplicación real sobre taskin_test (esquema temporal). Los correos quedan en
la bandeja `outbox` de conftest.
"""

from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.jobs import due_emails

pytestmark = pytest.mark.integration

YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
LAST_WEEK = (date.today() - timedelta(days=7)).isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def new_task(client, list_id: int, **fields) -> dict:
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Tarea", **fields}).json()


def default_list(client) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


@pytest.fixture
def team(api):
    ana, luis = api.person("ana"), api.person("luis")
    list_id = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    return ana, luis, list_id


def test_one_email_per_person_with_their_newly_overdue_tasks(team, model_session: Session, outbox) -> None:
    ana, luis, list_id = team
    old = new_task(ana, list_id, title="Informe", due_date=LAST_WEEK, assignee_ids=[luis.user_id])
    new_task(ana, list_id, title="Acta", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    new_task(ana, list_id, title="Futura", due_date=TOMORROW, assignee_ids=[luis.user_id])
    new_task(ana, list_id, title="Hecha", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    done = [t for t in luis.get(f"/api/v1/lists/{list_id}/tasks").json() if t["title"] == "Hecha"][0]
    luis.patch(f"/api/v1/tasks/{done['id']}", json={"status": "done"})
    outbox.clear()

    assert due_emails.run(model_session) == 1

    assert outbox.to("ana@example.com") == []
    (mail,) = outbox.to("luis@example.com")
    assert mail.subject == "Tienes 2 tareas vencidas"
    assert mail.text.index("«Informe»") < mail.text.index("«Acta»")
    assert "Futura" not in mail.text and "Hecha" not in mail.text
    assert f"{settings.frontend_origin}/lists/{list_id}/tasks/{old['id']}" in mail.text
    assert f"venció el {LAST_WEEK}" in mail.text


def test_each_overdue_task_is_emailed_only_once(team, model_session: Session, outbox) -> None:
    ana, luis, list_id = team
    new_task(ana, list_id, title="Informe", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    due_emails.run(model_session)
    outbox.clear()

    assert due_emails.run(model_session) == 0
    assert outbox == []
    new_task(ana, list_id, title="Otra", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    outbox.clear()  # el correo de asignación de «Otra»
    due_emails.run(model_session)
    (mail,) = outbox
    assert mail.subject == "Tienes una tarea vencida"
    assert "«Otra»" in mail.text and "Informe" not in mail.text


def test_no_email_if_the_notice_was_already_seen_in_the_app(team, model_session: Session, outbox) -> None:
    ana, luis, list_id = team
    new_task(ana, list_id, title="Informe", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    luis.get("/api/v1/notifications")  # crea el aviso al consultar (ADR-0010)
    outbox.clear()

    assert due_emails.run(model_session) == 0
    assert outbox == []


def test_the_switch_stops_overdue_emails(team, model_session: Session, outbox) -> None:
    ana, luis, list_id = team
    luis.patch("/api/v1/me/settings", json={"notifications_enabled": False})
    new_task(ana, list_id, title="Informe", due_date=YESTERDAY, assignee_ids=[luis.user_id])
    outbox.clear()

    assert due_emails.run(model_session) == 0
    assert outbox == []


def test_personal_list_tasks_email_their_owner(api, model_session: Session, outbox) -> None:
    ana = api.person("ana")
    new_task(ana, default_list(ana), title="Mía", due_date=YESTERDAY)
    outbox.clear()

    due_emails.run(model_session)
    (mail,) = outbox.to("ana@example.com")
    assert "«Mía» (Mis tareas)" in mail.text
