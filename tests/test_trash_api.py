"""Papelera de listas (RF-18) y de tareas (RF-30), propuesta v0.8 (P-40).

Aplicación real sobre taskin_test (esquema temporal), todo a través de la
API salvo el paso del tiempo (se mueve deleted_at en la base) y el vaciado,
que es la tarea diaria app.jobs.purge_trash.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Task, TaskList
from app.services.trash import purge

pytestmark = pytest.mark.integration


def new_list(client: TestClient, name: str = "Equipo") -> int:
    return client.post("/api/v1/lists", json={"name": name, "list_type": "shared"}).json()["id"]


def new_task(client: TestClient, list_id: int, title: str = "Informe", **fields) -> int:
    response = client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": title, **fields})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def join(owner: TestClient, guest: TestClient, list_id: int, username: str) -> None:
    invitation = owner.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": username}).json()
    assert guest.post(f"/api/v1/invitations/{invitation['id']}/accept").status_code == 200


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


@pytest.fixture
def team(api):
    """ana es propietaria de «Equipo»; luis participa; eva no."""
    ana, luis, eva = api.person("ana"), api.person("luis"), api.person("eva")
    list_id = new_list(ana)
    join(ana, luis, list_id, "luis")
    return ana, luis, eva, list_id


def age(db: Session, model, row_id: int, days: int) -> None:
    """Hace que la fila lleve `days` días en la papelera."""
    db.execute(
        update(model)
        .where(model.id == row_id)
        .values(deleted_at=datetime.now(timezone.utc) - timedelta(days=days))
    )
    db.flush()


# ---------- Tareas (RF-30)


def test_a_deleted_task_appears_in_the_trash_of_every_member(team) -> None:
    ana, luis, eva, list_id = team
    task_id = new_task(ana, list_id)

    assert luis.delete(f"/api/v1/tasks/{task_id}").status_code == 204

    for person in (ana, luis):
        body = person.get("/api/v1/trash").json()
        assert body["retention_days"] == 30
        assert body["lists"] == []
        (entry,) = body["tasks"]
        assert (entry["id"], entry["title"], entry["list_id"], entry["list_name"]) == (
            task_id,
            "Informe",
            list_id,
            "Equipo",
        )
        assert (entry["deleted_by_id"], entry["deleted_by_username"]) == (luis.user_id, "luis")
        deleted_at = datetime.fromisoformat(entry["deleted_at"])
        assert datetime.fromisoformat(entry["purge_at"]) - deleted_at == timedelta(days=30)
    assert eva.get("/api/v1/trash").json()["tasks"] == []


def test_any_member_restores_a_task_with_its_assignees(team) -> None:
    ana, luis, _, list_id = team
    task_id = new_task(ana, list_id, assignee_ids=[luis.user_id])
    ana.delete(f"/api/v1/tasks/{task_id}")

    response = luis.post(f"/api/v1/tasks/{task_id}/restore")

    assert response.status_code == 200
    assert (response.json()["id"], response.json()["assignee_ids"]) == (task_id, [luis.user_id])
    assert [t["id"] for t in ana.get(f"/api/v1/lists/{list_id}/tasks").json()] == [task_id]
    assert ana.get("/api/v1/trash").json()["tasks"] == []


def test_restore_is_only_for_tasks_in_the_trash_and_for_members(team) -> None:
    ana, _, eva, list_id = team
    task_id = new_task(ana, list_id)

    assert error(ana.post(f"/api/v1/tasks/{task_id}/restore"))[0] == 404  # no está en la papelera
    ana.delete(f"/api/v1/tasks/{task_id}")
    assert error(eva.post(f"/api/v1/tasks/{task_id}/restore"))[0] == 404
    assert ana.post("/api/v1/tasks/999999/restore").status_code == 404


def test_tasks_in_the_trash_do_not_count_anywhere(team) -> None:
    ana, luis, _, list_id = team
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    task_id = new_task(ana, list_id, due_date=yesterday, assignee_ids=[luis.user_id])
    ana.delete(f"/api/v1/tasks/{task_id}")

    summary = next(lst for lst in ana.get("/api/v1/lists").json() if lst["id"] == list_id)
    assert (summary["task_count"], summary["done_count"]) == (0, 0)
    dashboard = luis.get("/api/v1/dashboard").json()
    assert (dashboard["assigned"]["total"], dashboard["overdue"]) == (0, [])
    assert ana.get("/api/v1/dashboard").json()["created"]["total"] == 0
    assert luis.get("/api/v1/me/tasks").json() == []
    assert ana.get("/api/v1/dashboard/stats").json()["created"] == 0
    # La vencida no genera aviso (y el de asignación se oculta mientras está borrada).
    def task_notices() -> list[str]:
        notices = luis.get("/api/v1/notifications").json()
        return sorted(n["notification_type"] for n in notices if n["task_id"] is not None)

    assert task_notices() == []

    ana.post(f"/api/v1/tasks/{task_id}/restore")
    assert task_notices() == ["task_assigned", "task_overdue"]


# ---------- Listas (RF-18)


def test_only_the_owner_sees_a_deleted_list_in_the_trash_and_restores_it(team) -> None:
    ana, luis, _, list_id = team
    task_id = new_task(ana, list_id)
    ana.delete(f"/api/v1/lists/{list_id}")

    (entry,) = ana.get("/api/v1/trash").json()["lists"]
    assert (entry["id"], entry["name"], entry["list_type"], entry["task_count"]) == (
        list_id,
        "Equipo",
        "shared",
        1,
    )
    assert luis.get("/api/v1/trash").json() == {"retention_days": 30, "lists": [], "tasks": []}
    assert error(luis.post(f"/api/v1/lists/{list_id}/restore")) == (404, "not_found")
    assert error(ana.get(f"/api/v1/tasks/{task_id}"))[0] == 404

    response = ana.post(f"/api/v1/lists/{list_id}/restore")

    assert response.status_code == 200
    assert response.json()["id"] == list_id
    assert [m["username"] for m in luis.get(f"/api/v1/lists/{list_id}/members").json()] == ["ana", "luis"]
    assert luis.get(f"/api/v1/tasks/{task_id}").status_code == 200
    assert ana.get("/api/v1/trash").json()["lists"] == []


def test_a_live_list_cannot_be_restored(team) -> None:
    ana, _, _, list_id = team
    assert error(ana.post(f"/api/v1/lists/{list_id}/restore")) == (404, "not_found")


def test_tasks_of_a_deleted_list_only_come_back_with_the_list(team) -> None:
    ana, luis, _, list_id = team
    task_id = new_task(ana, list_id)
    ana.delete(f"/api/v1/tasks/{task_id}")
    ana.delete(f"/api/v1/lists/{list_id}")

    assert ana.get("/api/v1/trash").json()["tasks"] == []
    assert error(luis.post(f"/api/v1/tasks/{task_id}/restore"))[0] == 404

    ana.post(f"/api/v1/lists/{list_id}/restore")
    # La tarea sigue en la papelera de la lista recuperada.
    assert [t["id"] for t in luis.get("/api/v1/trash").json()["tasks"]] == [task_id]


def test_invitations_of_a_deleted_list_are_hidden_until_it_comes_back(api) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    list_id = new_list(ana)
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    ana.delete(f"/api/v1/lists/{list_id}")

    assert luis.get("/api/v1/invitations").json() == []
    assert error(luis.post(f"/api/v1/invitations/{invitation['id']}/accept"))[0] == 404

    ana.post(f"/api/v1/lists/{list_id}/restore")
    assert [i["id"] for i in luis.get("/api/v1/invitations").json()] == [invitation["id"]]


def test_the_history_records_deleting_and_restoring(team) -> None:
    ana, luis, _, list_id = team
    task_id = new_task(ana, list_id)
    luis.delete(f"/api/v1/tasks/{task_id}")

    latest = ana.get(f"/api/v1/lists/{list_id}/activity").json()[0]
    # Sin enlace mientras la tarea está en la papelera.
    assert (latest["action"], latest["task_id"], latest["task_title"]) == ("task_deleted", None, "Informe")

    ana.post(f"/api/v1/tasks/{task_id}/restore")
    ana.delete(f"/api/v1/lists/{list_id}")
    ana.post(f"/api/v1/lists/{list_id}/restore")
    actions = [e["action"] for e in ana.get(f"/api/v1/lists/{list_id}/activity").json()]
    assert actions[:4] == ["list_restored", "list_deleted", "task_restored", "task_deleted"]
    assert ana.get(f"/api/v1/lists/{list_id}/activity").json()[3]["task_id"] == task_id


def test_the_trash_requires_a_session(api) -> None:
    assert api.anonymous().get("/api/v1/trash").status_code == 401


# ---------- Vaciado (app.jobs.purge_trash)


def test_purge_deletes_only_what_has_been_in_the_trash_for_30_days(team, model_session: Session) -> None:
    ana, _, _, list_id = team
    old_task, new_task_id, live = new_task(ana, list_id, "Vieja"), new_task(ana, list_id, "Nueva"), new_task(ana, list_id, "Viva")
    ana.delete(f"/api/v1/tasks/{old_task}")
    ana.delete(f"/api/v1/tasks/{new_task_id}")
    age(model_session, Task, old_task, 31)
    age(model_session, Task, new_task_id, 29)
    old_list, recent_list = new_list(ana, "Vieja"), new_list(ana, "Reciente")
    inside = new_task(ana, old_list, "Dentro")
    ana.delete(f"/api/v1/lists/{old_list}")
    ana.delete(f"/api/v1/lists/{recent_list}")
    age(model_session, TaskList, old_list, 30)

    assert purge(model_session) == (1, 1)

    model_session.expire_all()
    remaining = set(model_session.scalars(select(Task.id)))
    assert remaining == {new_task_id, live}
    assert inside not in remaining
    assert model_session.get(TaskList, old_list) is None
    assert model_session.get(TaskList, recent_list) is not None
    assert purge(model_session) == (0, 0)


def test_purge_trash_job_runs_with_its_own_session(monkeypatch, model_schema) -> None:
    """`python -m app.jobs.purge_trash` abre su sesión y no falla con la papelera vacía."""
    from sqlalchemy.orm import sessionmaker

    import app.db.session as db_session
    from app.jobs import purge_trash

    monkeypatch.setattr(db_session, "SessionLocal", sessionmaker(bind=model_schema))
    purge_trash.main()
