"""Dashboard personal: totales, creadas, próximas y vencidas (RF-37, RF-38; CA-11, CA-14, CA-16).

Aplicación real sobre taskin_test. Las fechas se calculan desde hoy.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def new_task(client: TestClient, list_id: int, title: str, **fields) -> dict:
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": title, **fields}).json()


def default_list(client: TestClient) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


@pytest.fixture
def team(api):
    ana, luis = api.person("ana"), api.person("luis")
    list_id = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    return ana, luis, list_id


def test_a_new_person_has_an_empty_dashboard(api) -> None:
    body = api.person("ana").get("/api/v1/dashboard").json()
    zero = {"todo": 0, "in_progress": 0, "done": 0, "total": 0}

    assert body == {
        "today": date.today().isoformat(),
        "assigned": zero,
        "created": zero,
        "upcoming": [],
        "overdue": [],
    }


def test_my_tasks_are_the_assigned_ones_and_those_of_my_personal_lists(team) -> None:
    ana, luis, list_id = team
    new_task(ana, default_list(ana), "Personal de Ana")
    new_task(ana, list_id, "Para Luis", assignee_ids=[luis.user_id])
    both = new_task(ana, list_id, "Para los dos", assignee_ids=[ana.user_id, luis.user_id])
    new_task(ana, list_id, "Sin responsable")
    luis.patch(f"/api/v1/tasks/{both['id']}", json={"status": "done"})
    new_task(luis, default_list(luis), "Personal de Luis", )

    ana_board = ana.get("/api/v1/dashboard").json()
    luis_board = luis.get("/api/v1/dashboard").json()

    assert ana_board["assigned"] == {"todo": 1, "in_progress": 0, "done": 1, "total": 2}
    assert ana_board["created"] == {"todo": 3, "in_progress": 0, "done": 1, "total": 4}
    assert luis_board["assigned"] == {"todo": 2, "in_progress": 0, "done": 1, "total": 3}
    assert luis_board["created"] == {"todo": 1, "in_progress": 0, "done": 0, "total": 1}


def test_upcoming_is_the_next_two_days_and_overdue_is_before_today(api) -> None:
    ana = api.person("ana")
    mine = default_list(ana)
    for title, offset in [("ayer", -1), ("hoy", 0), ("pasado", 2), ("en tres días", 3), ("hace un mes", -30)]:
        new_task(ana, mine, title, due_date=day(offset))
    new_task(ana, mine, "sin fecha")
    done = new_task(ana, mine, "hecha y vencida", due_date=day(-2))
    ana.patch(f"/api/v1/tasks/{done['id']}", json={"status": "done"})

    body = ana.get("/api/v1/dashboard").json()

    assert [t["title"] for t in body["upcoming"]] == ["hoy", "pasado"]
    assert [t["title"] for t in body["overdue"]] == ["hace un mes", "ayer"]
    assert body["overdue"][0]["list_name"] == "Mis tareas"


def test_the_dashboard_creates_missing_overdue_notifications(api) -> None:
    ana = api.person("ana")
    new_task(ana, default_list(ana), "Vencida", due_date=day(-1))

    ana.get("/api/v1/dashboard")
    ana.get("/api/v1/dashboard")

    types = [n["notification_type"] for n in ana.get("/api/v1/notifications").json()]
    assert types == ["task_overdue"]


def test_removed_members_stop_counting_those_tasks(team) -> None:
    ana, luis, list_id = team
    new_task(ana, list_id, "Para Luis", due_date=day(-1), assignee_ids=[luis.user_id])
    new_task(luis, list_id, "De Luis")
    ana.delete(f"/api/v1/lists/{list_id}/members/{luis.user_id}")

    body = luis.get("/api/v1/dashboard").json()
    assert (body["assigned"]["total"], body["created"]["total"], body["overdue"]) == (0, 0, [])


def test_the_dashboard_requires_a_session(api) -> None:
    assert api.anonymous().get("/api/v1/dashboard").status_code == 401
