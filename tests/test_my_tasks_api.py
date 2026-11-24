"""GET /me/tasks: mis tareas en todas mis listas (panel «Mis tareas» de WF-001, P-34).

Aplicación real sobre taskin_test. `assigned` = asignadas a mí y las de mis
listas personales (D-21); `created` = creadas por mí en listas de las que soy
miembro; `all` = la unión.
"""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def new_task(client: TestClient, list_id: int, title: str, **fields) -> dict:
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": title, **fields}).json()


def default_list(client: TestClient) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


def titles(client: TestClient, scope: str | None = None) -> list[str]:
    params = {"scope": scope} if scope else {}
    return [t["title"] for t in client.get("/api/v1/me/tasks", params=params).json()]


@pytest.fixture
def team(api):
    ana, luis = api.person("ana"), api.person("luis")
    list_id = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    return ana, luis, list_id


def test_scopes_split_created_and_assigned(team) -> None:
    ana, luis, list_id = team
    new_task(ana, default_list(ana), "Personal de Ana", due_date="2026-12-03")
    new_task(ana, list_id, "Ana para Luis", due_date="2026-12-01", assignee_ids=[luis.user_id])
    new_task(luis, list_id, "Luis para Ana", due_date="2026-12-02", assignee_ids=[ana.user_id])
    new_task(ana, list_id, "De Ana sin responsable")

    assert titles(ana, "assigned") == ["Luis para Ana", "Personal de Ana"]
    assert titles(ana, "created") == ["Ana para Luis", "Personal de Ana", "De Ana sin responsable"]
    assert titles(ana) == ["Ana para Luis", "Luis para Ana", "Personal de Ana", "De Ana sin responsable"]
    assert titles(luis, "assigned") == ["Ana para Luis"]


def test_each_task_carries_its_list_name_and_assignees(team) -> None:
    ana, luis, list_id = team
    task = new_task(ana, list_id, "Informe", assignee_ids=[luis.user_id])

    (mine,) = luis.get("/api/v1/me/tasks").json()
    assert mine == {**task, "list_name": "Equipo"}


def test_removed_members_stop_seeing_those_tasks(team) -> None:
    ana, luis, list_id = team
    new_task(luis, list_id, "Creada por Luis")
    new_task(ana, list_id, "Para Luis", assignee_ids=[luis.user_id])
    ana.delete(f"/api/v1/lists/{list_id}/members/{luis.user_id}")

    assert titles(luis) == []


def test_unknown_scope_and_no_session(api) -> None:
    ana = api.person("ana")
    response = ana.get("/api/v1/me/tasks", params={"scope": "todas"})

    assert response.status_code == 422
    assert response.json()["error"]["fields"] == ["scope"]
    assert api.anonymous().get("/api/v1/me/tasks").status_code == 401
