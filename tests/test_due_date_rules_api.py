"""Antelación de «próxima a vencer» configurable (RF-27) y fecha límite
obligatoria por lista (RF-28), propuesta v0.8 (P-40).

Aplicación real sobre taskin_test (esquema temporal), a través de la API.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def default_list(client: TestClient) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


def new_task(client: TestClient, list_id: int, title: str, **fields):
    return client.post(f"/api/v1/lists/{list_id}/tasks", json={"title": title, **fields})


def error(response) -> tuple[int, str, list[str]]:
    body = response.json()["error"]
    return response.status_code, body["code"], body["fields"]


# ---------- Antelación (RF-27)


def test_the_upcoming_window_follows_my_setting(api) -> None:
    ana = api.person("ana")
    home = default_list(ana)
    for offset in (0, 2, 3, 7):
        new_task(ana, home, f"En {offset} días", due_date=day(offset))

    def upcoming() -> list[str]:
        return [t["title"] for t in ana.get("/api/v1/dashboard").json()["upcoming"]]

    assert upcoming() == ["En 0 días", "En 2 días"]  # 2 días por defecto (RN-13)

    response = ana.patch("/api/v1/me/settings", json={"due_soon_days": 7})
    assert response.json() == {"notifications_enabled": True, "due_soon_days": 7}
    assert upcoming() == ["En 0 días", "En 2 días", "En 3 días", "En 7 días"]

    ana.patch("/api/v1/me/settings", json={"due_soon_days": 1})
    assert upcoming() == ["En 0 días"]


def test_each_person_has_their_own_window(api) -> None:
    ana, luis = api.person("ana"), api.person("luis")
    ana.patch("/api/v1/me/settings", json={"due_soon_days": 10})

    assert luis.get("/api/v1/me/settings").json()["due_soon_days"] == 2


def test_settings_change_only_the_fields_sent(api) -> None:
    ana = api.person("ana")
    ana.patch("/api/v1/me/settings", json={"due_soon_days": 5})
    ana.patch("/api/v1/me/settings", json={"notifications_enabled": False})

    assert ana.get("/api/v1/me/settings").json() == {"notifications_enabled": False, "due_soon_days": 5}


@pytest.mark.parametrize("value", [0, 15, "pronto", None, 2.5])
def test_the_window_is_between_1_and_14_days(api, value) -> None:
    ana = api.person("ana")
    response = ana.patch("/api/v1/me/settings", json={"due_soon_days": value})

    assert error(response) == (422, "validation_error", ["due_soon_days"])


# ---------- Fecha obligatoria por lista (RF-28)


@pytest.fixture
def strict(api):
    """ana tiene «Entregas», que exige fecha, con una tarea sin fecha de antes."""
    ana = api.person("ana")
    list_id = ana.post("/api/v1/lists", json={"name": "Entregas", "list_type": "shared"}).json()["id"]
    old = new_task(ana, list_id, "Sin fecha").json()
    response = ana.patch(f"/api/v1/lists/{list_id}", json={"due_date_required": True})
    assert response.json()["due_date_required"] is True
    return ana, list_id, old


def test_a_new_list_can_require_a_due_date(api) -> None:
    ana = api.person("ana")
    body = ana.post(
        "/api/v1/lists", json={"name": "Entregas", "list_type": "personal", "due_date_required": True}
    ).json()

    assert body["due_date_required"] is True
    assert ana.get(f"/api/v1/lists/{body['id']}").json()["due_date_required"] is True


def test_new_tasks_need_a_due_date(strict) -> None:
    ana, list_id, _ = strict

    assert error(new_task(ana, list_id, "Informe")) == (422, "validation_error", ["due_date"])
    assert new_task(ana, list_id, "Informe", due_date=day(3)).status_code == 201


def test_existing_tasks_keep_no_date_until_they_are_edited(strict) -> None:
    ana, _, old = strict
    url = f"/api/v1/tasks/{old['id']}"

    # Cambiar solo el estado no exige fecha.
    assert ana.patch(url, json={"status": "in_progress"}).status_code == 200
    # Editar otros datos sí, y no se puede quitar la fecha.
    assert error(ana.patch(url, json={"title": "Otro"})) == (422, "validation_error", ["due_date"])
    assert ana.patch(url, json={"title": "Otro", "due_date": day(1)}).status_code == 200
    assert error(ana.patch(url, json={"due_date": None})) == (422, "validation_error", ["due_date"])


def test_turning_the_rule_off_allows_tasks_without_date(strict) -> None:
    ana, list_id, _ = strict
    ana.patch(f"/api/v1/lists/{list_id}", json={"due_date_required": False})

    assert new_task(ana, list_id, "Libre").status_code == 201


def test_only_the_owner_changes_the_rule_and_it_cannot_be_null(api, strict) -> None:
    ana, list_id, _ = strict
    luis = api.person("luis")
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")

    assert luis.patch(f"/api/v1/lists/{list_id}", json={"due_date_required": False}).status_code == 403
    assert error(ana.patch(f"/api/v1/lists/{list_id}", json={"due_date_required": None}))[0] == 422
