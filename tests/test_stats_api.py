"""Estadísticas con periodo y lista (RF-39): GET /dashboard/stats.

Aplicación real sobre taskin_test (esquema temporal). Las fechas de creación
y finalización se fijan directamente en la base para controlar el periodo.
"""

from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import Task

pytestmark = pytest.mark.integration

TODAY = date.today()


def at(day: date) -> datetime:
    """Mediodía local de ese día, con zona horaria."""
    return datetime.combine(day, time(12)).astimezone()


def new_task(client, list_id: int, **fields) -> dict:
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Tarea", **fields}).json()


def set_dates(db: Session, task_id: int, created: date, completed: date | None = None) -> None:
    task = db.get(Task, task_id)
    task.created_at = at(created)
    if completed:
        task.status = "done"
        task.completed_at = at(completed)
    db.flush()


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


@pytest.fixture
def ana(api):
    return api.person("ana")


def default_list(client) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


def test_default_period_is_the_last_eight_weeks(ana) -> None:
    body = ana.get("/api/v1/dashboard/stats").json()

    assert body["end"] == TODAY.isoformat()
    assert body["start"] == (TODAY - timedelta(days=55)).isoformat()
    assert len(body["weeks"]) in (8, 9)
    assert date.fromisoformat(body["weeks"][0]["week_start"]).weekday() == 0
    assert (body["created"], body["completed"], body["completion_rate"]) == (0, 0, None)


def test_created_and_completed_are_counted_by_week(ana, model_session: Session) -> None:
    list_id = default_list(ana)
    monday = TODAY - timedelta(days=TODAY.weekday())
    last_week = monday - timedelta(days=7)
    a = new_task(ana, list_id, title="A")
    b = new_task(ana, list_id, title="B")
    c = new_task(ana, list_id, title="C")
    set_dates(model_session, a["id"], last_week, completed=monday)
    set_dates(model_session, b["id"], last_week + timedelta(days=1))
    set_dates(model_session, c["id"], monday - timedelta(days=60))  # fuera del periodo

    body = ana.get(f"/api/v1/dashboard/stats?start={last_week}&end={TODAY}").json()

    assert (body["created"], body["completed"]) == (2, 1)
    assert body["weeks"] == [
        {"week_start": last_week.isoformat(), "created": 2, "completed": 0},
        {"week_start": monday.isoformat(), "created": 0, "completed": 1},
    ]
    # El estado actual cuenta todas las tareas, también las de fuera del periodo.
    assert body["status"] == {"todo": 2, "in_progress": 0, "done": 1, "total": 3}


def test_completion_rate_counts_on_time_late_and_still_pending(ana, model_session: Session) -> None:
    list_id = default_list(ana)
    ten_days_ago = TODAY - timedelta(days=10)
    on_time = new_task(ana, list_id, due_date=str(TODAY - timedelta(days=5)))
    late = new_task(ana, list_id, due_date=str(TODAY - timedelta(days=5)))
    new_task(ana, list_id, due_date=str(TODAY - timedelta(days=2)))  # vencida y sin hacer: tarde
    new_task(ana, list_id, due_date=str(TODAY + timedelta(days=2)))  # aún no vence: no cuenta
    set_dates(model_session, on_time["id"], ten_days_ago, completed=TODAY - timedelta(days=6))
    set_dates(model_session, late["id"], ten_days_ago, completed=TODAY - timedelta(days=1))

    body = ana.get(f"/api/v1/dashboard/stats?start={ten_days_ago}&end={TODAY + timedelta(days=5)}").json()

    assert (body["on_time"], body["late"]) == (1, 2)
    assert body["completion_rate"] == pytest.approx(0.3333)


def test_filter_by_list_and_by_list_summary(api, model_session: Session) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    shared = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    personal = default_list(ana)
    new_task(ana, shared, title="S1")
    done = new_task(ana, shared, title="S2")
    ana.patch(f"/api/v1/tasks/{done['id']}", json={"status": "done"})
    new_task(ana, personal, title="P1")

    everything = ana.get("/api/v1/dashboard/stats").json()
    only_shared = ana.get(f"/api/v1/dashboard/stats?list_id={shared}").json()

    assert [(item["list_name"], item["total"], item["done"]) for item in everything["by_list"]] == [
        ("Equipo", 2, 1),
        ("Mis tareas", 1, 0),
    ]
    assert only_shared["list_id"] == shared
    assert only_shared["created"] == 2 and only_shared["completed"] == 1
    assert [item["list_id"] for item in only_shared["by_list"]] == [shared]
    assert error(luis.get(f"/api/v1/dashboard/stats?list_id={shared}")) == (404, "not_found")


def test_scopes_follow_my_tasks(api) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    shared = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{shared}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    new_task(ana, shared, title="Para luis", assignee_ids=[luis.user_id])
    new_task(ana, shared, title="Sin nadie")

    def total(client, scope: str) -> int:
        return client.get(f"/api/v1/dashboard/stats?scope={scope}").json()["status"]["total"]

    assert (total(ana, "created"), total(ana, "assigned"), total(ana, "all")) == (2, 0, 2)
    assert (total(luis, "created"), total(luis, "assigned"), total(luis, "all")) == (0, 1, 1)


@pytest.mark.parametrize(
    "query",
    [
        f"start={TODAY}&end={TODAY - timedelta(days=1)}",
        f"start={TODAY - timedelta(days=366)}&end={TODAY}",
    ],
)
def test_invalid_periods(ana, query: str) -> None:
    response = ana.get(f"/api/v1/dashboard/stats?{query}")
    assert error(response) == (422, "invalid_period")
    assert response.json()["error"]["fields"] == ["start", "end"]


def test_bad_parameters_and_no_session(api, ana) -> None:
    assert error(ana.get("/api/v1/dashboard/stats?scope=otro")) == (422, "validation_error")
    assert error(ana.get("/api/v1/dashboard/stats?start=ayer")) == (422, "validation_error")
    assert error(api.anonymous().get("/api/v1/dashboard/stats")) == (401, "not_authenticated")
