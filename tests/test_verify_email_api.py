"""Verificación del correo (RF-06): enlace al registrarse y al cambiar de correo,
POST /auth/verify-email y POST /me/verify-email (reenviar).

Aplicación real sobre taskin_test (esquema temporal). Los correos quedan en
la bandeja `outbox` de conftest.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import User

pytestmark = pytest.mark.integration


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def verify_token(outbox, email: str) -> str:
    mails = [m for m in outbox.to(email) if m.subject == "Confirma tu correo de TaskIn"]
    assert mails, "no hay correo de verificación"
    return re.search(r"/verify-email\?token=([A-Za-z0-9_-]+)", mails[-1].text).group(1)


def test_registering_sends_a_verification_link(api, outbox, model_session: Session) -> None:
    ana = api.person("ana")

    (mail,) = [m for m in outbox.to("ana@example.com") if "Confirma" in m.subject]
    assert f"{settings.frontend_origin}/verify-email?token=" in mail.text
    assert "caduca en 24 horas" in mail.text
    assert ana.get("/api/v1/me").json()["email_verified"] is False
    # En la base solo queda el hash.
    token = verify_token(outbox, "ana@example.com")
    assert model_session.get(User, ana.user_id).verify_token_hash != token


def test_the_link_verifies_the_email_once_and_needs_no_session(api, outbox, model_session: Session) -> None:
    ana = api.person("ana")
    token = verify_token(outbox, "ana@example.com")

    response = api.anonymous().post("/api/v1/auth/verify-email", json={"token": token})

    assert response.status_code == 204
    assert ana.get("/api/v1/me").json()["email_verified"] is True
    user = model_session.get(User, ana.user_id)
    assert user.email_verified_at is not None and user.verify_token_hash is None
    again = api.anonymous().post("/api/v1/auth/verify-email", json={"token": token})
    assert error(again) == (400, "invalid_verify_token")


def test_unknown_and_expired_links_are_rejected(api, outbox, model_session: Session) -> None:
    ana = api.person("ana")
    token = verify_token(outbox, "ana@example.com")
    user = model_session.get(User, ana.user_id)
    user.verify_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    model_session.flush()

    expired = api.anonymous().post("/api/v1/auth/verify-email", json={"token": token})
    unknown = api.anonymous().post("/api/v1/auth/verify-email", json={"token": "no-existe"})

    assert error(expired) == error(unknown) == (400, "invalid_verify_token")
    assert expired.json()["error"]["fields"] == ["token"]
    assert error(api.anonymous().post("/api/v1/auth/verify-email", json={})) == (422, "validation_error")


def test_resending_replaces_the_previous_link(api, outbox) -> None:
    ana = api.person("ana")
    first = verify_token(outbox, "ana@example.com")

    assert ana.post("/api/v1/me/verify-email").status_code == 204
    second = verify_token(outbox, "ana@example.com")

    assert first != second
    old = api.anonymous().post("/api/v1/auth/verify-email", json={"token": first})
    assert error(old) == (400, "invalid_verify_token")
    assert api.anonymous().post("/api/v1/auth/verify-email", json={"token": second}).status_code == 204
    assert error(ana.post("/api/v1/me/verify-email")) == (409, "already_verified")


def test_resending_is_rate_limited_and_needs_a_session(api) -> None:
    ana = api.person("ana")
    for _ in range(5):
        assert ana.post("/api/v1/me/verify-email").status_code == 204
    assert error(ana.post("/api/v1/me/verify-email")) == (429, "too_many_attempts")
    assert error(api.anonymous().post("/api/v1/me/verify-email")) == (401, "not_authenticated")


def test_changing_the_email_requires_verifying_the_new_one(api, outbox) -> None:
    ana = api.person("ana")
    api.anonymous().post("/api/v1/auth/verify-email", json={"token": verify_token(outbox, "ana@example.com")})
    outbox.clear()

    changed = ana.patch(
        "/api/v1/me", json={"email": "nueva@example.com", "current_password": "ana-contraseña-larga"}
    ).json()

    assert changed["email_verified"] is False
    assert outbox.to("ana@example.com") == []
    token = verify_token(outbox, "nueva@example.com")
    assert api.anonymous().post("/api/v1/auth/verify-email", json={"token": token}).status_code == 204
    assert ana.get("/api/v1/me").json()["email_verified"] is True


def test_changing_only_the_username_keeps_the_verification(api, outbox) -> None:
    ana = api.person("ana")
    api.anonymous().post("/api/v1/auth/verify-email", json={"token": verify_token(outbox, "ana@example.com")})
    outbox.clear()

    body = ana.patch("/api/v1/me", json={"username": "anita", "email": "ANA@example.com"}).json()

    assert body["email_verified"] is True
    assert outbox == []
