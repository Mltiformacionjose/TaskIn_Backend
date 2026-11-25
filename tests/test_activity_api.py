"""Historial de actividad (RF-31) y de cambios de estado (RN-16, RF-32):
GET /lists/{list_id}/activity.

Aplicación real sobre taskin_test (esquema temporal), todo a través de la API.
"""

import pytest

pytestmark = pytest.mark.integration


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def history(client, list_id: int, query: str = "") -> list[tuple]:
    """(acción, autor, título, persona afectada, detalle), del más antiguo al más reciente."""
    entries = client.get(f"/api/v1/lists/{list_id}/activity{query}").json()
    return [
        (e["action"], e["actor_username"], e["task_title"], e["target_username"], e["detail"])
        for e in reversed(entries)
    ]


@pytest.fixture
def team(api):
    ana, luis, eva = api.person("ana"), api.person("luis"), api.person("eva")
    list_id = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    return ana, luis, eva, list_id


def test_task_actions_are_recorded_with_author_and_title(team) -> None:
    ana, luis, _, list_id = team
    task = ana.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Informe"}).json()
    luis.patch(f"/api/v1/tasks/{task['id']}", json={"title": "Informe final"})
    luis.patch(f"/api/v1/tasks/{task['id']}", json={"status": "in_progress"})
    ana.patch(f"/api/v1/tasks/{task['id']}", json={"status": "done", "due_date": "2026-12-01"})
    ana.delete(f"/api/v1/tasks/{task['id']}")

    assert history(ana, list_id) == [
        ("member_joined", "luis", None, "luis", None),
        ("task_created", "ana", "Informe", None, None),
        ("task_updated", "luis", "Informe final", None, None),
        ("task_status_changed", "luis", "Informe final", None, "in_progress"),
        ("task_updated", "ana", "Informe final", None, None),
        ("task_status_changed", "ana", "Informe final", None, "done"),
        ("task_deleted", "ana", "Informe final", None, None),
    ]
    # La tarea borrada deja sus entradas, sin enlace.
    entries = ana.get(f"/api/v1/lists/{list_id}/activity").json()
    assert all(e["task_id"] is None for e in entries if e["task_title"])


def test_saving_without_changes_records_nothing(team) -> None:
    ana, luis, _, list_id = team
    task = ana.post(
        f"/api/v1/lists/{list_id}/tasks", json={"title": "Informe", "assignee_ids": [luis.user_id]}
    ).json()
    before = len(history(ana, list_id))

    ana.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"title": "Informe", "status": "todo", "assignee_ids": [luis.user_id]},
    )

    assert len(history(ana, list_id)) == before


def test_membership_and_list_actions_are_recorded(team) -> None:
    ana, luis, eva, list_id = team
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "eva"}).json()
    eva.post(f"/api/v1/invitations/{invitation['id']}/accept")
    ana.patch(f"/api/v1/lists/{list_id}", json={"name": "Equipo A"})
    ana.delete(f"/api/v1/lists/{list_id}/members/{eva.user_id}")
    ana.post(f"/api/v1/lists/{list_id}/transfer", json={"user_id": luis.user_id})
    ana.post(f"/api/v1/lists/{list_id}/leave")

    assert history(luis, list_id) == [
        ("member_joined", "luis", None, "luis", None),
        ("member_joined", "eva", None, "eva", None),
        ("list_updated", "ana", None, None, None),
        ("member_removed", "ana", None, "eva", None),
        ("owner_changed", "ana", None, "luis", None),
        ("member_left", "ana", None, "ana", None),
    ]


def test_status_history_of_one_task_in_a_personal_list(api) -> None:
    ana = api.person("ana")
    list_id = next(lst["id"] for lst in ana.get("/api/v1/lists").json() if lst["is_default"])
    task = ana.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Mía"}).json()
    other = ana.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Otra"}).json()
    for status in ("in_progress", "done", "todo"):
        ana.patch(f"/api/v1/tasks/{task['id']}", json={"status": status})
    ana.patch(f"/api/v1/tasks/{other['id']}", json={"status": "done"})

    changes = [
        (action, detail)
        for action, _, _, _, detail in history(ana, list_id, f"?task_id={task['id']}")
        if action == "task_status_changed"
    ]
    assert changes == [("task_status_changed", "in_progress"), ("task_status_changed", "done"), ("task_status_changed", "todo")]


def test_newest_first_and_limit(team) -> None:
    ana, _, _, list_id = team
    for title in ("A", "B", "C"):
        ana.post(f"/api/v1/lists/{list_id}/tasks", json={"title": title})

    entries = ana.get(f"/api/v1/lists/{list_id}/activity?limit=2").json()

    assert [e["task_title"] for e in entries] == ["C", "B"]
    assert error(ana.get(f"/api/v1/lists/{list_id}/activity?limit=0")) == (422, "validation_error")
    assert error(ana.get(f"/api/v1/lists/{list_id}/activity?limit=201")) == (422, "validation_error")


def test_only_members_see_the_history(team, api) -> None:
    ana, luis, eva, list_id = team
    assert luis.get(f"/api/v1/lists/{list_id}/activity").status_code == 200
    assert error(eva.get(f"/api/v1/lists/{list_id}/activity")) == (404, "not_found")
    assert error(api.anonymous().get(f"/api/v1/lists/{list_id}/activity")) == (401, "not_authenticated")
    # Quien abandona deja de verlo.
    luis.post(f"/api/v1/lists/{list_id}/leave")
    assert error(luis.get(f"/api/v1/lists/{list_id}/activity")) == (404, "not_found")
