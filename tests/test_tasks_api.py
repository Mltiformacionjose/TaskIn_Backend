"""Tareas: crear, listar con filtro y orden, ver, editar, estado y borrar (RF-19 a RF-24).

Aplicación real sobre taskin_test (esquema temporal). Como las rutas de
invitaciones aún no existen, la pertenencia se prepara escribiendo
invitaciones directamente en la base.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Invitation, TaskAssignee

pytestmark = pytest.mark.integration


def shared_list(client: TestClient) -> int:
    body = {"name": "Equipo", "list_type": "shared"}
    return client.post("/api/v1/lists", json=body).json()["id"]


def default_list(client: TestClient) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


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


def new_task(client: TestClient, list_id: int, **fields):
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Tarea", **fields})


def error(response) -> tuple[int, str, list[str]]:
    body = response.json()["error"]
    return response.status_code, body["code"], body["fields"]


@pytest.fixture
def team(api, model_session: Session):
    """Ana es propietaria de una lista compartida; Luis la aceptó; Eva tiene la invitación pendiente."""
    ana, luis, eva = api.person("ana"), api.person("luis"), api.person("eva")
    list_id = shared_list(ana)
    invite(model_session, list_id, luis.user_id)
    invite(model_session, list_id, eva.user_id, "pending")
    return ana, luis, eva, list_id


# ---------- Crear (RF-19, RF-20, RF-24)


def test_create_a_task_with_assignees(team) -> None:
    ana, luis, _, list_id = team
    response = new_task(
        ana,
        list_id,
        title="  Preparar la memoria ",
        description="  Capítulo 3 ",
        due_date="2026-12-01",
        assignee_ids=[luis.user_id, ana.user_id, luis.user_id],
    )

    assert response.status_code == 201
    body = response.json()
    assert body | {"id": 0, "created_at": "", "updated_at": ""} == {
        "id": 0,
        "list_id": list_id,
        "title": "Preparar la memoria",
        "description": "Capítulo 3",
        "due_date": "2026-12-01",
        "status": "todo",
        "creator_id": ana.user_id,
        "assignee_ids": sorted([ana.user_id, luis.user_id]),
        "completed_at": None,
        "created_at": "",
        "updated_at": "",
    }


def test_a_loose_task_goes_to_my_default_list(api) -> None:
    ana = api.person("ana")
    body = new_task(ana, default_list(ana), description="   ", status="done").json()

    assert body["status"] == "todo"
    assert body["description"] is None
    assert body["assignee_ids"] == []


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"title": "   "}, "title"),
        ({"title": "x" * 151}, "title"),
        ({"description": "x" * 2001}, "description"),
        ({"due_date": "01/12/2026"}, "due_date"),
    ],
)
def test_create_validates_the_fields(api, fields: dict, field: str) -> None:
    ana = api.person("ana")
    assert error(new_task(ana, default_list(ana), **fields)) == (422, "validation_error", [field])


def test_personal_lists_do_not_accept_assignees(api) -> None:
    ana = api.person("ana")
    response = new_task(ana, default_list(ana), assignee_ids=[ana.user_id])

    assert error(response) == (422, "validation_error", ["assignee_ids"])
    assert response.json()["error"]["message"] == "Las listas personales no admiten responsables."


def test_only_members_can_be_assigned(team) -> None:
    ana, _, eva, list_id = team
    response = new_task(ana, list_id, assignee_ids=[eva.user_id])

    assert error(response) == (422, "validation_error", ["assignee_ids"])
    assert response.json()["error"]["message"] == "Solo puedes asignar miembros de esta lista."


def test_a_member_who_accepted_creates_and_assigns(team) -> None:
    ana, luis, _, list_id = team
    body = new_task(luis, list_id, assignee_ids=[ana.user_id]).json()

    assert (body["creator_id"], body["assignee_ids"]) == (luis.user_id, [ana.user_id])


def test_non_members_cannot_create_tasks(team) -> None:
    _, _, eva, list_id = team
    assert error(new_task(eva, list_id))[:2] == (404, "not_found")
    assert new_task(eva, 999999).status_code == 404


def test_tasks_require_a_session(api, team) -> None:
    *_, list_id = team
    anonymous = api.anonymous()

    assert anonymous.get(f"/api/v1/lists/{list_id}/tasks").status_code == 401
    assert new_task(anonymous, list_id).status_code == 401


# ---------- Listar, filtrar y ordenar (RF-21, RF-23)


def test_tasks_are_ordered_by_due_date_with_undated_ones_last(team) -> None:
    ana, luis, _, list_id = team
    for title, due in [("sin fecha", None), ("diciembre", "2026-12-20"), ("enero", "2027-01-05"),
                       ("noviembre", "2026-11-30")]:
        new_task(ana, list_id, title=title, due_date=due)

    titles = [task["title"] for task in luis.get(f"/api/v1/lists/{list_id}/tasks").json()]
    assert titles == ["noviembre", "diciembre", "enero", "sin fecha"]


def test_tasks_can_be_filtered_by_status(team) -> None:
    ana, _, _, list_id = team
    ids = [new_task(ana, list_id, title=t).json()["id"] for t in ("a", "b", "c")]
    ana.patch(f"/api/v1/tasks/{ids[1]}", json={"status": "done"})
    ana.patch(f"/api/v1/tasks/{ids[2]}", json={"status": "in_progress"})

    def titles(status: str) -> list[str]:
        response = ana.get(f"/api/v1/lists/{list_id}/tasks", params={"status": status})
        return [task["title"] for task in response.json()]

    assert (titles("todo"), titles("in_progress"), titles("done")) == (["a"], ["c"], ["b"])
    bad = ana.get(f"/api/v1/lists/{list_id}/tasks", params={"status": "hecha"})
    assert error(bad) == (422, "validation_error", ["status"])


def test_list_tasks_include_their_assignees_and_hide_other_lists(team) -> None:
    ana, luis, _, list_id = team
    new_task(ana, list_id, title="común", assignee_ids=[luis.user_id])
    new_task(ana, default_list(ana), title="mía")

    (task,) = luis.get(f"/api/v1/lists/{list_id}/tasks").json()
    assert (task["title"], task["assignee_ids"]) == ("común", [luis.user_id])


# ---------- Ver una tarea (RF-21)


def test_members_see_a_task_and_others_get_the_same_404(team) -> None:
    ana, luis, eva, list_id = team
    task = new_task(ana, list_id).json()

    assert luis.get(f"/api/v1/tasks/{task['id']}").json() == task
    foreign = eva.get(f"/api/v1/tasks/{task['id']}")
    missing = eva.get("/api/v1/tasks/999999")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


# ---------- Editar y cambiar estado (RF-19, RF-22, RF-24)


def test_patch_changes_only_the_fields_sent(team) -> None:
    ana, luis, _, list_id = team
    task = new_task(ana, list_id, description="algo", due_date="2026-12-01").json()

    body = luis.patch(f"/api/v1/tasks/{task['id']}", json={"title": " Nuevo título "}).json()
    assert (body["title"], body["description"], body["due_date"]) == ("Nuevo título", "algo", "2026-12-01")
    assert body["updated_at"] >= task["updated_at"]

    body = ana.patch(f"/api/v1/tasks/{task['id']}", json={"description": None, "due_date": None}).json()
    assert (body["description"], body["due_date"]) == (None, None)


@pytest.mark.parametrize("field", ["title", "status", "assignee_ids"])
def test_required_fields_cannot_be_set_to_null(team, field: str) -> None:
    ana, _, _, list_id = team
    task_id = new_task(ana, list_id).json()["id"]

    response = ana.patch(f"/api/v1/tasks/{task_id}", json={field: None})
    assert error(response) == (422, "validation_error", [field])


def test_done_sets_completed_at_and_reopening_clears_it(team) -> None:
    ana, _, _, list_id = team
    task_id = new_task(ana, list_id).json()["id"]
    url = f"/api/v1/tasks/{task_id}"

    done = ana.patch(url, json={"status": "done"}).json()
    assert done["status"] == "done" and done["completed_at"] is not None

    again = ana.patch(url, json={"status": "done", "title": "Otra"}).json()
    assert again["completed_at"] == done["completed_at"]

    reopened = ana.patch(url, json={"status": "in_progress"}).json()
    assert (reopened["status"], reopened["completed_at"]) == ("in_progress", None)
    assert ana.patch(url, json={"status": "todo"}).json()["completed_at"] is None


def test_assignees_are_replaced_and_checked(team, model_session: Session) -> None:
    ana, luis, eva, list_id = team
    url = f"/api/v1/tasks/{new_task(ana, list_id, assignee_ids=[ana.user_id]).json()['id']}"

    assert ana.patch(url, json={"assignee_ids": [luis.user_id]}).json()["assignee_ids"] == [luis.user_id]
    assert error(ana.patch(url, json={"assignee_ids": [eva.user_id]}))[2] == ["assignee_ids"]
    assert ana.get(url).json()["assignee_ids"] == [luis.user_id]
    assert ana.patch(url, json={"assignee_ids": []}).json()["assignee_ids"] == []
    assert model_session.scalar(select(func.count()).select_from(TaskAssignee)) == 0


def test_personal_list_tasks_cannot_get_assignees_by_patch(api) -> None:
    ana = api.person("ana")
    task_id = new_task(ana, default_list(ana)).json()["id"]

    response = ana.patch(f"/api/v1/tasks/{task_id}", json={"assignee_ids": [ana.user_id]})
    assert error(response) == (422, "validation_error", ["assignee_ids"])


def test_non_members_cannot_edit(team) -> None:
    ana, _, eva, list_id = team
    task_id = new_task(ana, list_id).json()["id"]

    assert eva.patch(f"/api/v1/tasks/{task_id}", json={"status": "done"}).status_code == 404
    assert ana.get(f"/api/v1/tasks/{task_id}").json()["status"] == "todo"


# ---------- Borrar (RF-19)


def test_any_member_sends_a_task_to_the_trash(team, model_session: Session) -> None:
    """RF-30 (v0.8): deja de verse, pero conserva sus responsables para recuperarla."""
    ana, luis, _, list_id = team
    task_id = new_task(ana, list_id, assignee_ids=[luis.user_id]).json()["id"]

    assert luis.delete(f"/api/v1/tasks/{task_id}").status_code == 204
    assert ana.get(f"/api/v1/tasks/{task_id}").status_code == 404
    assert ana.get(f"/api/v1/lists/{list_id}/tasks").json() == []
    assert ana.patch(f"/api/v1/tasks/{task_id}", json={"title": "x"}).status_code == 404
    assert ana.delete(f"/api/v1/tasks/{task_id}").status_code == 404
    model_session.expire_all()
    assert model_session.scalar(select(func.count()).select_from(TaskAssignee)) == 1


def test_non_members_cannot_delete(team) -> None:
    ana, _, eva, list_id = team
    task_id = new_task(ana, list_id).json()["id"]

    assert eva.delete(f"/api/v1/tasks/{task_id}").status_code == 404
    assert ana.get(f"/api/v1/tasks/{task_id}").status_code == 200


# ---------- Edición simultánea (RF-29)


def test_saving_with_the_updated_at_seen_works(team) -> None:
    ana, _, _, list_id = team
    task = new_task(ana, list_id).json()

    response = ana.patch(
        f"/api/v1/tasks/{task['id']}", json={"title": "Nuevo", "expected_updated_at": task["updated_at"]}
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Nuevo"
    assert response.json()["updated_at"] != task["updated_at"]


def test_saving_over_someone_elses_change_is_a_conflict(team) -> None:
    ana, luis, _, list_id = team
    task = new_task(ana, list_id).json()
    luis.patch(f"/api/v1/tasks/{task['id']}", json={"status": "in_progress"})

    stale = ana.patch(
        f"/api/v1/tasks/{task['id']}", json={"title": "Mío", "expected_updated_at": task["updated_at"]}
    )

    assert error(stale)[:2] == (409, "edit_conflict")
    current = ana.get(f"/api/v1/tasks/{task['id']}").json()
    assert (current["title"], current["status"]) == ("Tarea", "in_progress")
    # Sin expected_updated_at (p. ej. el selector de estado) se guarda sin comprobar.
    assert ana.patch(f"/api/v1/tasks/{task['id']}", json={"title": "Mío"}).status_code == 200


def test_expected_updated_at_needs_a_time_zone(team) -> None:
    ana, _, _, list_id = team
    task = new_task(ana, list_id).json()
    response = ana.patch(
        f"/api/v1/tasks/{task['id']}", json={"expected_updated_at": "2026-11-24T10:00:00"}
    )
    assert error(response) == (422, "validation_error", ["expected_updated_at"])
