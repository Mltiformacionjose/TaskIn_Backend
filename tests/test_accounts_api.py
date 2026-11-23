"""Cuentas: registro, acceso, perfil, ajustes y recuperación (RF-01 a RF-04).

Pruebas de extremo a extremo con la aplicación real y taskin_test (esquema
temporal; todo se deshace al terminar cada prueba).
"""

import logging
import re
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import SESSION_COOKIE_NAME
from app.db.session import get_db
from app.main import app
from app.models import TaskList, User, UserSession

pytestmark = pytest.mark.integration

ANA = {"username": "Ana", "email": "ana@example.com", "password": "una-contraseña-larga"}


@pytest.fixture()
def client(model_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield model_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app, headers={"Origin": settings.frontend_origin})
    finally:
        app.dependency_overrides.pop(get_db, None)


def register(client: TestClient, **changes: str):
    return client.post("/api/v1/auth/register", json={**ANA, **changes})


def login(client: TestClient, email: str = ANA["email"], password: str = ANA["password"]):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def error_of(response) -> dict:
    return response.json()["error"]


# ---------- Registro (RF-01)


def test_register_creates_the_account_and_its_default_list(
    client: TestClient, model_session: Session
) -> None:
    response = register(client)

    assert response.status_code == 201
    body = response.json()
    assert body == {"id": body["id"], "username": "Ana", "email": "ana@example.com"}
    user = model_session.get(User, body["id"])
    assert user.password_hash.startswith("$argon2id$")
    assert user.notifications_enabled is True
    (default_list,) = model_session.scalars(select(TaskList).where(TaskList.owner_id == user.id))
    assert default_list.name == "Mis tareas"
    assert default_list.is_default is True
    assert default_list.list_type == "personal"


def test_register_does_not_start_a_session(client: TestClient, model_session: Session) -> None:
    response = register(client)

    assert "set-cookie" not in response.headers
    assert model_session.scalar(select(func.count()).select_from(UserSession)) == 0


def test_register_trims_username_and_email(client: TestClient) -> None:
    body = register(client, username="  Ana  ", email="  ana@example.com ").json()

    assert body["username"] == "Ana"
    assert body["email"] == "ana@example.com"


@pytest.mark.parametrize(
    ("changes", "code", "field"),
    [
        ({"username": "ANA", "email": "otra@example.com"}, "username_taken", "username"),
        ({"username": "Otra", "email": "ANA@Example.com"}, "email_taken", "email"),
    ],
)
def test_register_rejects_duplicates_ignoring_case(
    client: TestClient, model_session: Session, changes: dict, code: str, field: str
) -> None:
    register(client)
    response = register(client, **changes)

    assert response.status_code == 409
    assert error_of(response)["code"] == code
    assert error_of(response)["fields"] == [field]
    assert model_session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"password": "corta"}, "password"),
        ({"password": "x" * 129}, "password"),
        ({"email": "no-es-un-correo"}, "email"),
        ({"username": "   "}, "username"),
        ({"username": "a" * 51}, "username"),
    ],
)
def test_register_validates_the_fields(client: TestClient, changes: dict, field: str) -> None:
    response = register(client, **changes)

    assert response.status_code == 422
    assert error_of(response)["code"] == "validation_error"
    assert error_of(response)["fields"] == [field]


# ---------- Acceso, perfil y cierre (RF-02)


def test_login_sets_the_session_cookie_and_returns_the_profile(client: TestClient) -> None:
    user_id = register(client).json()["id"]
    response = login(client, email="ANA@example.com")

    assert response.status_code == 200
    assert response.json() == {"id": user_id, "username": "Ana", "email": "ana@example.com"}
    assert SESSION_COOKIE_NAME in response.cookies
    assert client.get("/api/v1/me").json()["id"] == user_id


def test_wrong_password_and_unknown_email_give_the_same_error(client: TestClient) -> None:
    register(client)
    wrong_password = login(client, password="otra-contraseña-larga")
    unknown_email = login(client, email="nadie@example.com")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert error_of(wrong_password)["code"] == "invalid_credentials"
    assert "set-cookie" not in wrong_password.headers


def test_me_requires_a_session(client: TestClient) -> None:
    response = client.get("/api/v1/me")

    assert response.status_code == 401
    assert error_of(response)["code"] == "not_authenticated"


def test_logout_closes_only_the_current_session(client: TestClient) -> None:
    register(client)
    login(client)
    other_device = TestClient(app, headers={"Origin": settings.frontend_origin})
    login(other_device)

    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    assert 'max-age=0' in response.headers["set-cookie"].lower()
    assert client.get("/api/v1/me").status_code == 401
    assert other_device.get("/api/v1/me").status_code == 200


def test_logout_without_a_session_gives_401(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout").status_code == 401


def test_login_and_logout_need_the_frontend_origin(client: TestClient) -> None:
    register(client)
    response = TestClient(app).post(
        "/api/v1/auth/login", json={"email": ANA["email"], "password": ANA["password"]}
    )

    assert response.status_code == 403
    assert error_of(response)["code"] == "forbidden_origin"


# ---------- Ajustes (RF-04 y RF-36, P-16)


def test_notifications_are_on_by_default_and_can_be_turned_off(
    client: TestClient, model_session: Session
) -> None:
    user_id = register(client).json()["id"]
    login(client)

    assert client.get("/api/v1/me/settings").json() == {"notifications_enabled": True}
    response = client.patch("/api/v1/me/settings", json={"notifications_enabled": False})

    assert response.status_code == 200
    assert response.json() == {"notifications_enabled": False}
    model_session.expire_all()
    assert model_session.get(User, user_id).notifications_enabled is False


def test_settings_require_a_session_and_a_boolean(client: TestClient) -> None:
    assert client.get("/api/v1/me/settings").status_code == 401
    register(client)
    login(client)

    response = client.patch("/api/v1/me/settings", json={"notifications_enabled": "quizá"})
    assert response.status_code == 422
    assert error_of(response)["fields"] == ["notifications_enabled"]


# ---------- Recuperación de contraseña (RF-03, P-09)


def request_reset(client: TestClient, caplog: pytest.LogCaptureFixture, email: str) -> str | None:
    """Pide el enlace y devuelve el token que aparece en el registro, si lo hay."""
    with caplog.at_level(logging.INFO, logger="app.services.accounts"):
        response = client.post("/api/v1/auth/password-reset/request", json={"email": email})
    assert response.status_code == 204
    match = re.search(r"/reset-password\?token=([A-Za-z0-9_-]+)", caplog.text)
    caplog.clear()
    return match.group(1) if match else None


def confirm_reset(client: TestClient, token: str, password: str = "contraseña-nueva-larga"):
    return client.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "password": password}
    )


def test_reset_request_answers_the_same_for_unknown_emails(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    register(client)

    assert request_reset(client, caplog, "nadie@example.com") is None


def test_reset_link_lasts_thirty_minutes_and_only_its_hash_is_stored(
    client: TestClient, model_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    user_id = register(client).json()["id"]
    before = datetime.now(timezone.utc)
    token = request_reset(client, caplog, "ANA@example.com")

    assert token is not None
    user = model_session.get(User, user_id)
    model_session.refresh(user)
    assert user.reset_token_hash != token
    assert len(user.reset_token_hash) == 64
    assert before + timedelta(minutes=29) < user.reset_expires_at <= (
        datetime.now(timezone.utc) + timedelta(minutes=30)
    )


def test_reset_changes_the_password_and_closes_every_session(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    register(client)
    login(client)
    token = request_reset(client, caplog, ANA["email"])

    assert confirm_reset(client, token).status_code == 204
    assert client.get("/api/v1/me").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password="contraseña-nueva-larga").status_code == 200


def test_reset_link_works_only_once(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    register(client)
    token = request_reset(client, caplog, ANA["email"])
    confirm_reset(client, token)

    response = confirm_reset(client, token, "otra-contraseña-larga")
    assert response.status_code == 400
    assert error_of(response)["code"] == "invalid_reset_token"


def test_a_new_request_replaces_the_previous_link(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    register(client)
    first = request_reset(client, caplog, ANA["email"])
    second = request_reset(client, caplog, ANA["email"])

    assert confirm_reset(client, first).status_code == 400
    assert confirm_reset(client, second).status_code == 204


def test_expired_reset_link_is_rejected(
    client: TestClient, model_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    user_id = register(client).json()["id"]
    token = request_reset(client, caplog, ANA["email"])
    user = model_session.get(User, user_id)
    user.reset_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    model_session.flush()

    assert error_of(confirm_reset(client, token))["code"] == "invalid_reset_token"


def test_reset_validates_the_new_password(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    register(client)
    token = request_reset(client, caplog, ANA["email"])

    response = confirm_reset(client, token, "corta")
    assert response.status_code == 422
    assert error_of(response)["fields"] == ["password"]
