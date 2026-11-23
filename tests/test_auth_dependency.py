"""Cookie de sesión y dependencia get_current_user (ADR-0008, AT-04)."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import APIRouter, Depends, Response
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import SESSION_COOKIE_NAME
from app.db.session import get_db
from app.dependencies.auth import clear_session_cookie, get_current_user, set_session_cookie
from app.main import create_app
from app.models import User, UserSession
from app.services.sessions import create_session, revoke_session

ORIGIN = settings.frontend_origin


def build_client(db: Session | None = None) -> TestClient:
    router = APIRouter()

    @router.get("/whoami")
    def whoami(user: User = Depends(get_current_user)) -> dict[str, str]:
        return {"username": user.username}

    @router.post("/cookie", status_code=204)
    def give_cookie(response: Response) -> None:
        set_session_cookie(response, "identificador-de-prueba")

    @router.post("/no-cookie", status_code=204)
    def remove_cookie(response: Response) -> None:
        clear_session_cookie(response)

    application = create_app(router)
    if db is not None:

        def override_get_db() -> Generator[Session, None, None]:
            yield db

        application.dependency_overrides[get_db] = override_get_db
    return TestClient(application)


def cookie_header(response) -> str:
    (header,) = response.headers.get_list("set-cookie")
    return header.lower()


# ---------- Cookie (sin base de datos)


def test_session_cookie_attributes() -> None:
    header = cookie_header(build_client().post("/api/v1/cookie", headers={"Origin": ORIGIN}))

    assert header.startswith(f"{SESSION_COOKIE_NAME}=identificador-de-prueba")
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/" in header
    assert f"max-age={7 * 24 * 3600}" in header
    assert "domain=" not in header
    assert ("secure" in header.replace("samesite", "")) is settings.cookie_secure


def test_clearing_the_cookie_expires_it() -> None:
    header = cookie_header(build_client().post("/api/v1/no-cookie", headers={"Origin": ORIGIN}))

    assert header.startswith(f"{SESSION_COOKIE_NAME}=")
    assert "max-age=0" in header


# ---------- get_current_user (taskin_test, esquema temporal)


@pytest.fixture()
def ana(model_session: Session) -> User:
    user = User(username="ana", email="ana@example.com", password_hash="hash")
    model_session.add(user)
    model_session.flush()
    return user


def assert_not_authenticated(response) -> None:
    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Inicia sesión para continuar.",
            "fields": [],
        }
    }


@pytest.mark.integration
def test_valid_session_cookie_identifies_the_person(model_session: Session, ana: User) -> None:
    token, _ = create_session(model_session, ana.id)
    client = build_client(model_session)
    client.cookies.set(SESSION_COOKIE_NAME, token)

    response = client.get("/api/v1/whoami")
    assert response.status_code == 200
    assert response.json() == {"username": "ana"}


@pytest.mark.integration
def test_missing_cookie_gives_401(model_session: Session) -> None:
    assert_not_authenticated(build_client(model_session).get("/api/v1/whoami"))


@pytest.mark.integration
def test_unknown_cookie_gives_the_same_401(model_session: Session, ana: User) -> None:
    create_session(model_session, ana.id)
    client = build_client(model_session)
    client.cookies.set(SESSION_COOKIE_NAME, "identificador-inventado")

    assert_not_authenticated(client.get("/api/v1/whoami"))


@pytest.mark.integration
def test_revoked_session_gives_the_same_401(model_session: Session, ana: User) -> None:
    token, _ = create_session(model_session, ana.id)
    revoke_session(model_session, token)
    client = build_client(model_session)
    client.cookies.set(SESSION_COOKIE_NAME, token)

    assert_not_authenticated(client.get("/api/v1/whoami"))


@pytest.mark.integration
def test_expired_session_gives_the_same_401(model_session: Session, ana: User) -> None:
    eight_days_ago = datetime.now(timezone.utc) - timedelta(days=8)
    token, user_session = create_session(model_session, ana.id, now=eight_days_ago)
    assert user_session.expires_at < datetime.now(timezone.utc)
    client = build_client(model_session)
    client.cookies.set(SESSION_COOKIE_NAME, token)

    assert_not_authenticated(client.get("/api/v1/whoami"))
    assert model_session.get(UserSession, user_session.id) is not None
