"""Gestión de listas: editar y pasar a compartida (RF-16), abandonar (RF-13)
y transferir la propiedad (RF-15).

Aplicación real sobre taskin_test (esquema temporal), todo a través de la API.
"""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def new_list(client: TestClient, list_type: str = "shared", name: str = "Equipo") -> int:
    return client.post("/api/v1/lists", json={"name": name, "list_type": list_type}).json()["id"]


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def members(client: TestClient, list_id: int) -> list[tuple[str, bool]]:
    return [
        (m["username"], m["is_owner"]) for m in client.get(f"/api/v1/lists/{list_id}/members").json()
    ]


def join(owner: TestClient, guest: TestClient, list_id: int, username: str) -> None:
    invitation = owner.post(
        f"/api/v1/lists/{list_id}/invitations", json={"identifier": username}
    ).json()
    assert guest.post(f"/api/v1/invitations/{invitation['id']}/accept").status_code == 200


def default_list_id(client: TestClient) -> int:
    return next(lst["id"] for lst in client.get("/api/v1/lists").json() if lst["is_default"])


@pytest.fixture
def team(api):
    """ana es propietaria de «Equipo»; luis participa; eva no."""
    ana, luis, eva = api.person("ana"), api.person("luis"), api.person("eva")
    list_id = new_list(ana)
    join(ana, luis, list_id, "luis")
    return ana, luis, eva, list_id


# ---------- Editar (RF-16)


def test_owner_edits_name_and_description(api) -> None:
    ana = api.person("ana")
    list_id = new_list(ana, name="Viejo")

    response = ana.patch(
        f"/api/v1/lists/{list_id}", json={"name": "  Nuevo ", "description": "  Notas  "}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["name"], body["description"], body["list_type"]) == ("Nuevo", "Notas", "shared")
    cleared = ana.patch(f"/api/v1/lists/{list_id}", json={"description": "   "}).json()
    assert (cleared["name"], cleared["description"]) == ("Nuevo", None)


def test_a_personal_list_becomes_shared_and_accepts_invitations(api) -> None:
    ana, _ = api.person("ana"), api.person("luis")
    list_id = new_list(ana, "personal")

    response = ana.patch(f"/api/v1/lists/{list_id}", json={"list_type": "shared"})

    assert response.status_code == 200
    assert response.json()["list_type"] == "shared"
    invite = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"})
    assert invite.status_code == 201


def test_a_shared_list_cannot_go_back_to_personal(team) -> None:
    ana, _, _, list_id = team
    response = ana.patch(f"/api/v1/lists/{list_id}", json={"list_type": "personal"})
    assert error(response) == (409, "cannot_make_personal")
    assert response.json()["error"]["fields"] == ["list_type"]


def test_the_default_list_stays_personal_but_can_be_renamed(api) -> None:
    ana = api.person("ana")
    list_id = default_list_id(ana)

    assert error(ana.patch(f"/api/v1/lists/{list_id}", json={"list_type": "shared"})) == (
        409,
        "default_list",
    )
    assert ana.patch(f"/api/v1/lists/{list_id}", json={"name": "Lo mío"}).json()["name"] == "Lo mío"
    assert ana.patch(f"/api/v1/lists/{list_id}", json={"list_type": "personal"}).status_code == 200


def test_only_the_owner_edits_and_outsiders_get_404(team) -> None:
    _, luis, eva, list_id = team
    assert error(luis.patch(f"/api/v1/lists/{list_id}", json={"name": "Mío"})) == (403, "not_owner")
    assert error(eva.patch(f"/api/v1/lists/{list_id}", json={"name": "Mío"})) == (404, "not_found")


@pytest.mark.parametrize(
    "body",
    [{"name": ""}, {"name": None}, {"list_type": None}, {"list_type": "otra"}, {"name": "x" * 151}],
)
def test_invalid_edits_are_rejected(api, body) -> None:
    ana = api.person("ana")
    list_id = new_list(ana)
    assert error(ana.patch(f"/api/v1/lists/{list_id}", json=body)) == (422, "validation_error")


# ---------- Abandonar (RF-13)


def test_a_participant_leaves_and_stops_being_responsible(team) -> None:
    ana, luis, _, list_id = team
    task = ana.post(
        f"/api/v1/lists/{list_id}/tasks",
        json={"title": "Informe", "assignee_ids": [ana.user_id, luis.user_id]},
    ).json()

    assert luis.post(f"/api/v1/lists/{list_id}/leave").status_code == 204

    assert luis.get(f"/api/v1/lists/{list_id}").status_code == 404
    assert members(ana, list_id) == [("ana", True)]
    assert ana.get(f"/api/v1/tasks/{task['id']}").json()["assignee_ids"] == [ana.user_id]
    # Puede volver si le invitan de nuevo.
    join(ana, luis, list_id, "luis")
    assert members(ana, list_id) == [("ana", True), ("luis", False)]


def test_the_owner_cannot_leave(team, api) -> None:
    ana, _, _, list_id = team
    response = ana.post(f"/api/v1/lists/{list_id}/leave")
    assert error(response) == (409, "owner_cannot_leave")
    assert "transfiere" in response.json()["error"]["message"]

    personal = ana.post(f"/api/v1/lists/{default_list_id(ana)}/leave")
    assert error(personal) == (409, "owner_cannot_leave")


def test_outsiders_cannot_leave(team) -> None:
    _, _, eva, list_id = team
    assert error(eva.post(f"/api/v1/lists/{list_id}/leave")) == (404, "not_found")


# ---------- Transferir (RF-15)


def test_transfer_swaps_owner_and_participant(team) -> None:
    ana, luis, _, list_id = team
    task = ana.post(
        f"/api/v1/lists/{list_id}/tasks", json={"title": "Informe", "assignee_ids": [ana.user_id]}
    ).json()

    response = ana.post(f"/api/v1/lists/{list_id}/transfer", json={"user_id": luis.user_id})

    assert response.status_code == 200
    assert response.json()["owner_id"] == luis.user_id
    assert members(luis, list_id) == [("luis", True), ("ana", False)]
    summary = next(lst for lst in ana.get("/api/v1/lists").json() if lst["id"] == list_id)
    assert summary["member_count"] == 2
    # Las tareas y sus responsables siguen igual.
    assert ana.get(f"/api/v1/tasks/{task['id']}").json()["assignee_ids"] == [ana.user_id]
    # Ahora manda luis; ana ya puede abandonar.
    assert error(ana.patch(f"/api/v1/lists/{list_id}", json={"name": "x"})) == (403, "not_owner")
    assert luis.patch(f"/api/v1/lists/{list_id}", json={"name": "De luis"}).status_code == 200
    assert ana.post(f"/api/v1/lists/{list_id}/leave").status_code == 204
    assert members(luis, list_id) == [("luis", True)]


def test_the_new_owner_can_transfer_it_back(team) -> None:
    ana, luis, _, list_id = team
    ana.post(f"/api/v1/lists/{list_id}/transfer", json={"user_id": luis.user_id})
    response = luis.post(f"/api/v1/lists/{list_id}/transfer", json={"user_id": ana.user_id})
    assert response.status_code == 200
    assert members(ana, list_id) == [("ana", True), ("luis", False)]


def test_transfer_rules(team, api) -> None:
    ana, luis, eva, list_id = team
    transfer = f"/api/v1/lists/{list_id}/transfer"

    assert error(luis.post(transfer, json={"user_id": ana.user_id})) == (403, "not_owner")
    assert error(eva.post(transfer, json={"user_id": eva.user_id})) == (404, "not_found")
    assert error(ana.post(transfer, json={"user_id": ana.user_id})) == (409, "already_owner")
    # eva no participa (ni con invitación pendiente).
    ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "eva"})
    assert error(ana.post(transfer, json={"user_id": eva.user_id})) == (404, "not_found")
    assert error(ana.post(transfer, json={"user_id": 999999})) == (404, "not_found")
    personal = f"/api/v1/lists/{default_list_id(ana)}/transfer"
    assert error(ana.post(personal, json={"user_id": luis.user_id})) == (409, "personal_list")
    assert error(ana.post(transfer, json={})) == (422, "validation_error")
