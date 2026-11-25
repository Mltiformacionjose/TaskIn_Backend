"""Perfil y contraseña con la sesión iniciada (RF-05): PATCH /me y POST /me/password.

Aplicación real sobre taskin_test (esquema temporal), todo a través de la API.
"""

import pytest

pytestmark = pytest.mark.integration


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def password(name: str) -> str:
    """La contraseña con la que conftest registra a cada persona."""
    return f"{name}-contraseña-larga"


# ---------- Perfil


def test_change_username_without_password(api) -> None:
    ana = api.person("ana")

    response = ana.patch("/api/v1/me", json={"username": "  anita "})

    assert response.status_code == 200
    assert response.json() == {
        "id": ana.user_id,
        "username": "anita",
        "email": "ana@example.com",
        "email_verified": False,
    }
    assert ana.get("/api/v1/me").json()["username"] == "anita"


def test_change_email_needs_the_current_password(api) -> None:
    ana = api.person("ana")

    missing = ana.patch("/api/v1/me", json={"email": "nueva@example.com"})
    wrong = ana.patch(
        "/api/v1/me", json={"email": "nueva@example.com", "current_password": "otra-cosa-larga"}
    )
    ok = ana.patch(
        "/api/v1/me", json={"email": "Nueva@Example.com", "current_password": password("ana")}
    )

    assert error(missing) == error(wrong) == (400, "invalid_password")
    assert wrong.json()["error"]["fields"] == ["current_password"]
    assert ok.status_code == 200
    assert ok.json()["email"] == "Nueva@Example.com"
    # Se entra con el correo nuevo (sin distinguir mayúsculas), no con el viejo.
    anonymous = api.anonymous()
    login = {"password": password("ana")}
    assert anonymous.post("/api/v1/auth/login", json=login | {"email": "ana@example.com"}).status_code == 401
    assert anonymous.post("/api/v1/auth/login", json=login | {"email": "nueva@example.com"}).status_code == 200


def test_same_email_with_other_case_needs_no_password(api) -> None:
    ana = api.person("ana")
    response = ana.patch("/api/v1/me", json={"email": "ANA@example.com"})
    assert response.status_code == 200
    assert response.json()["email"] == "ANA@example.com"


def test_username_and_email_stay_unique(api) -> None:
    ana, _ = api.person("ana"), api.person("luis")

    taken_name = ana.patch("/api/v1/me", json={"username": "LUIS"})
    taken_email = ana.patch(
        "/api/v1/me", json={"email": "luis@example.com", "current_password": password("ana")}
    )

    assert error(taken_name) == (409, "username_taken")
    assert taken_name.json()["error"]["fields"] == ["username"]
    assert error(taken_email) == (409, "email_taken")
    assert ana.patch("/api/v1/me", json={"username": "ANA"}).status_code == 200


@pytest.mark.parametrize(
    "body",
    [{"username": ""}, {"username": None}, {"email": "sin-arroba"}, {"email": None}, {"username": "x" * 51}],
)
def test_invalid_profile_changes(api, body) -> None:
    ana = api.person("ana")
    assert error(ana.patch("/api/v1/me", json=body)) == (422, "validation_error")


def test_profile_needs_a_session(api) -> None:
    assert error(api.anonymous().patch("/api/v1/me", json={"username": "x"})) == (
        401,
        "not_authenticated",
    )


# ---------- Contraseña


def test_change_password_keeps_this_session_and_closes_the_others(api) -> None:
    ana = api.person("ana")
    other_device = api.anonymous()
    other_device.post(
        "/api/v1/auth/login", json={"email": "ana@example.com", "password": password("ana")}
    )
    new = "una-contraseña-nueva"

    response = ana.post(
        "/api/v1/me/password", json={"current_password": password("ana"), "new_password": new}
    )

    assert response.status_code == 204
    assert ana.get("/api/v1/me").status_code == 200
    assert other_device.get("/api/v1/me").status_code == 401
    anonymous = api.anonymous()
    old_login = {"email": "ana@example.com", "password": password("ana")}
    assert anonymous.post("/api/v1/auth/login", json=old_login).status_code == 401
    new_login = {"email": "ana@example.com", "password": new}
    assert anonymous.post("/api/v1/auth/login", json=new_login).status_code == 200


def test_change_password_cancels_a_pending_reset_link(api, outbox) -> None:
    ana = api.person("ana")
    outbox.clear()
    api.anonymous().post("/api/v1/auth/password-reset/request", json={"email": "ana@example.com"})
    (mail,) = outbox.to("ana@example.com")
    token = mail.text.split("token=")[1].split()[0]

    ana.post(
        "/api/v1/me/password",
        json={"current_password": password("ana"), "new_password": "una-contraseña-nueva"},
    )
    confirm = api.anonymous().post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "password": "otra-más-larga-aún"}
    )
    assert error(confirm) == (400, "invalid_reset_token")


def test_change_password_rules(api) -> None:
    ana = api.person("ana")

    wrong = ana.post(
        "/api/v1/me/password",
        json={"current_password": "no-es-la-buena", "new_password": "una-contraseña-nueva"},
    )
    short = ana.post(
        "/api/v1/me/password", json={"current_password": password("ana"), "new_password": "corta"}
    )

    assert error(wrong) == (400, "invalid_password")
    assert error(short) == (422, "validation_error")
    assert error(api.anonymous().post("/api/v1/me/password", json={})) == (401, "not_authenticated")


def test_wrong_current_passwords_are_rate_limited(api) -> None:
    ana = api.person("ana")
    body = {"current_password": "no-es-la-buena", "new_password": "una-contraseña-nueva"}
    for _ in range(10):
        assert error(ana.post("/api/v1/me/password", json=body)) == (400, "invalid_password")

    blocked = ana.post(
        "/api/v1/me/password",
        json={"current_password": password("ana"), "new_password": "una-contraseña-nueva"},
    )
    assert error(blocked) == (429, "too_many_attempts")
    email = ana.patch(
        "/api/v1/me", json={"email": "nueva@example.com", "current_password": password("ana")}
    )
    assert error(email) == (429, "too_many_attempts")
