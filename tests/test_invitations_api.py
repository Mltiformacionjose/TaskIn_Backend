"""Invitaciones y participantes: invitar, ver, aceptar, rechazar, cancelar y expulsar.

RF-11, RF-12, RF-14; CA-07, CA-22 y CA-23. Aplicación real sobre
taskin_test (esquema temporal), todo a través de la API.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification

pytestmark = pytest.mark.integration


def shared_list(client: TestClient, list_type: str = "shared") -> int:
    return client.post("/api/v1/lists", json={"name": "Equipo", "list_type": list_type}).json()["id"]


def invite(client: TestClient, list_id: int, identifier: str):
    return client.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": identifier})


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def members(client: TestClient, list_id: int) -> list[str]:
    return [m["username"] for m in client.get(f"/api/v1/lists/{list_id}/members").json()]


@pytest.fixture
def people(api):
    return api.person("ana"), api.person("luis"), api.person("eva")


# ---------- Invitar (RF-11)


def test_owner_invites_by_username_or_email(people) -> None:
    ana, luis, eva = people
    list_id = shared_list(ana)

    by_name = invite(ana, list_id, " LUIS ")
    by_email = invite(ana, list_id, "Eva@Example.com")

    assert by_name.status_code == by_email.status_code == 201
    body = by_name.json()
    assert body | {"id": 0, "created_at": ""} == {
        "id": 0,
        "list_id": list_id,
        "list_name": "Equipo",
        "owner_username": "ana",
        "invited_user_id": luis.user_id,
        "invited_username": "luis",
        "status": "pending",
        "created_at": "",
        "responded_at": None,
    }
    assert by_email.json()["invited_user_id"] == eva.user_id


def test_a_pending_invitation_gives_no_access(people) -> None:
    ana, luis, _ = people
    list_id = shared_list(ana)
    invite(ana, list_id, "luis")

    assert luis.get(f"/api/v1/lists/{list_id}").status_code == 404
    assert [lst["name"] for lst in luis.get("/api/v1/lists").json()] == ["Mis tareas"]


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("nadie", (404, "user_not_found")),
        ("nadie@example.com", (404, "user_not_found")),
        ("ana", (409, "already_member")),
    ],
)
def test_invite_checks_the_person(people, identifier: str, expected: tuple) -> None:
    ana, *_ = people
    response = invite(ana, shared_list(ana), identifier)

    assert error(response) == expected
    assert response.json()["error"]["fields"] == ["identifier"]


def test_cannot_invite_twice_or_a_member(people) -> None:
    ana, luis, _ = people
    list_id = shared_list(ana)
    first = invite(ana, list_id, "luis").json()

    assert error(invite(ana, list_id, "luis")) == (409, "invitation_pending")
    luis.post(f"/api/v1/invitations/{first['id']}/accept")
    assert error(invite(ana, list_id, "luis")) == (409, "already_member")


def test_personal_lists_do_not_accept_invitations(people) -> None:
    ana, *_ = people
    assert error(invite(ana, shared_list(ana, "personal"), "luis")) == (409, "personal_list")


def test_only_the_owner_invites(people) -> None:
    ana, luis, eva = people
    list_id = shared_list(ana)
    luis.post(f"/api/v1/invitations/{invite(ana, list_id, 'luis').json()['id']}/accept")

    assert error(invite(luis, list_id, "eva")) == (403, "not_owner")
    assert error(invite(eva, list_id, "luis")) == (404, "not_found")


def test_an_invitation_notifies_the_invited_person(people, model_session: Session) -> None:
    ana, luis, eva = people
    eva.patch("/api/v1/me/settings", json={"notifications_enabled": False})
    list_id = shared_list(ana)
    to_luis = invite(ana, list_id, "luis").json()["id"]
    invite(ana, list_id, "eva")

    rows = model_session.execute(
        select(Notification.user_id, Notification.notification_type, Notification.invitation_id)
    ).all()
    assert rows == [(luis.user_id, "invitation_received", to_luis)]


# ---------- Ver, aceptar y rechazar (RF-12)


def test_received_invitations_are_the_pending_ones_newest_first(people) -> None:
    ana, luis, eva = people
    old = shared_list(ana)
    new = eva.post("/api/v1/lists", json={"name": "Club", "list_type": "shared"}).json()["id"]
    cancelled = shared_list(ana)
    invite(ana, old, "luis")
    invite(eva, new, "luis")
    gone = invite(ana, cancelled, "luis").json()["id"]
    ana.delete(f"/api/v1/lists/{cancelled}/invitations/{gone}")

    received = luis.get("/api/v1/invitations").json()
    assert [(i["list_id"], i["owner_username"]) for i in received] == [(new, "eva"), (old, "ana")]
    assert ana.get("/api/v1/invitations").json() == []


def test_accepting_makes_you_a_member(people) -> None:
    ana, luis, _ = people
    list_id = shared_list(ana)
    invitation_id = invite(ana, list_id, "luis").json()["id"]

    response = luis.post(f"/api/v1/invitations/{invitation_id}/accept")

    assert response.status_code == 200
    assert response.json()["status"] == "accepted"
    assert response.json()["responded_at"] is not None
    assert members(luis, list_id) == ["ana", "luis"]
    assert luis.get("/api/v1/invitations").json() == []


def test_rejecting_gives_no_access_and_allows_a_new_invitation(people) -> None:
    ana, luis, _ = people
    list_id = shared_list(ana)
    invitation_id = invite(ana, list_id, "luis").json()["id"]

    assert luis.post(f"/api/v1/invitations/{invitation_id}/reject").json()["status"] == "rejected"
    assert luis.get(f"/api/v1/lists/{list_id}").status_code == 404
    assert invite(ana, list_id, "luis").status_code == 201


def test_only_the_invited_person_answers_and_only_once(people) -> None:
    ana, luis, eva = people
    invitation_id = invite(ana, shared_list(ana), "luis").json()["id"]

    assert error(eva.post(f"/api/v1/invitations/{invitation_id}/accept")) == (404, "not_found")
    assert error(ana.post(f"/api/v1/invitations/{invitation_id}/accept")) == (404, "not_found")
    assert error(luis.post("/api/v1/invitations/999999/accept")) == (404, "not_found")
    luis.post(f"/api/v1/invitations/{invitation_id}/reject")
    assert error(luis.post(f"/api/v1/invitations/{invitation_id}/accept")) == (
        409,
        "invitation_not_pending",
    )


# ---------- Cancelar (RF-12)


def test_owner_sees_and_cancels_pending_invitations(people) -> None:
    ana, luis, _ = people
    list_id = shared_list(ana)
    invitation_id = invite(ana, list_id, "luis").json()["id"]

    assert [i["invited_username"] for i in ana.get(f"/api/v1/lists/{list_id}/invitations").json()] == ["luis"]
    assert ana.delete(f"/api/v1/lists/{list_id}/invitations/{invitation_id}").status_code == 204
    assert ana.get(f"/api/v1/lists/{list_id}/invitations").json() == []
    assert error(luis.post(f"/api/v1/invitations/{invitation_id}/accept")) == (
        409,
        "invitation_not_pending",
    )
    assert error(ana.delete(f"/api/v1/lists/{list_id}/invitations/{invitation_id}")) == (
        409,
        "invitation_not_pending",
    )


def test_cancel_checks_owner_and_list(people) -> None:
    ana, luis, eva = people
    list_id = shared_list(ana)
    other = shared_list(ana)
    luis.post(f"/api/v1/invitations/{invite(ana, list_id, 'luis').json()['id']}/accept")
    to_eva = invite(ana, list_id, "eva").json()["id"]

    assert error(luis.delete(f"/api/v1/lists/{list_id}/invitations/{to_eva}")) == (403, "not_owner")
    assert error(luis.get(f"/api/v1/lists/{list_id}/invitations")) == (403, "not_owner")
    assert error(ana.delete(f"/api/v1/lists/{other}/invitations/{to_eva}")) == (404, "not_found")


# ---------- Expulsar (RF-14, CA-23)


def test_owner_removes_a_member_and_their_assignments(people) -> None:
    ana, luis, _ = people
    list_id = shared_list(ana)
    luis.post(f"/api/v1/invitations/{invite(ana, list_id, 'luis').json()['id']}/accept")
    task = ana.post(
        f"/api/v1/lists/{list_id}/tasks",
        json={"title": "Común", "assignee_ids": [ana.user_id, luis.user_id]},
    ).json()
    only_luis = ana.post(
        f"/api/v1/lists/{list_id}/tasks", json={"title": "Suya", "assignee_ids": [luis.user_id]}
    ).json()
    elsewhere = luis.post(
        f"/api/v1/lists/{shared_list(luis)}/tasks", json={"title": "Fuera", "assignee_ids": [luis.user_id]}
    ).json()

    assert ana.delete(f"/api/v1/lists/{list_id}/members/{luis.user_id}").status_code == 204

    assert members(ana, list_id) == ["ana"]
    assert luis.get(f"/api/v1/lists/{list_id}").status_code == 404
    assert ana.get(f"/api/v1/tasks/{task['id']}").json()["assignee_ids"] == [ana.user_id]
    assert ana.get(f"/api/v1/tasks/{only_luis['id']}").json()["assignee_ids"] == []
    assert luis.get(f"/api/v1/tasks/{elsewhere['id']}").json()["assignee_ids"] == [luis.user_id]
    assert invite(ana, list_id, "luis").status_code == 201


def test_remove_member_checks(people) -> None:
    ana, luis, eva = people
    list_id = shared_list(ana)
    luis.post(f"/api/v1/invitations/{invite(ana, list_id, 'luis').json()['id']}/accept")
    invite(ana, list_id, "eva")

    assert error(ana.delete(f"/api/v1/lists/{list_id}/members/{ana.user_id}")) == (
        409,
        "cannot_remove_owner",
    )
    assert error(ana.delete(f"/api/v1/lists/{list_id}/members/{eva.user_id}")) == (404, "not_found")
    assert error(luis.delete(f"/api/v1/lists/{list_id}/members/{ana.user_id}")) == (403, "not_owner")
    assert error(eva.delete(f"/api/v1/lists/{list_id}/members/{luis.user_id}")) == (404, "not_found")
