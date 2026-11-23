"""Pruebas del servicio de sesiones (ADR-0008) en taskin_test, esquema temporal."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.core.security import hash_session_token
from app.models import User, UserSession
from app.services.sessions import (
    create_session,
    get_active_session,
    revoke_all_sessions,
    revoke_session,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=timezone.utc)


def add_user(session: Session, name: str = "ana") -> User:
    user = User(username=name, email=f"{name}@example.com", password_hash="hash")
    session.add(user)
    session.flush()
    return user


def test_create_session_stores_only_the_hash_and_lasts_seven_days(
    model_session: Session,
) -> None:
    user = add_user(model_session)
    token, user_session = create_session(model_session, user.id, now=NOW)

    assert user_session.token_hash == hash_session_token(token)
    assert user_session.token_hash != token
    assert user_session.created_at == NOW
    assert user_session.expires_at == NOW + timedelta(days=7)
    assert user_session.revoked_at is None


def test_active_session_is_found_by_its_token(model_session: Session) -> None:
    user = add_user(model_session)
    token, user_session = create_session(model_session, user.id, now=NOW)

    found = get_active_session(model_session, token, now=NOW + timedelta(days=1))
    assert found is not None
    assert found.id == user_session.id
    assert found.user_id == user.id


@pytest.mark.parametrize("token", [None, "", "identificador-desconocido"])
def test_missing_or_unknown_token_gives_no_session(
    model_session: Session, token: str | None
) -> None:
    create_session(model_session, add_user(model_session).id, now=NOW)

    assert get_active_session(model_session, token, now=NOW) is None


def test_expiry_is_fixed_and_not_extended_by_use(model_session: Session) -> None:
    token, _ = create_session(model_session, add_user(model_session).id, now=NOW)

    # Usarla el día 6 no la alarga.
    assert get_active_session(model_session, token, now=NOW + timedelta(days=6))
    just_before = NOW + timedelta(days=7) - timedelta(seconds=1)
    assert get_active_session(model_session, token, now=just_before) is not None
    assert get_active_session(model_session, token, now=NOW + timedelta(days=7)) is None


def test_logout_revokes_only_the_current_session(model_session: Session) -> None:
    user = add_user(model_session)
    laptop, _ = create_session(model_session, user.id, now=NOW)
    phone, _ = create_session(model_session, user.id, now=NOW)

    assert revoke_session(model_session, laptop, now=NOW) is True
    assert get_active_session(model_session, laptop, now=NOW) is None
    assert get_active_session(model_session, phone, now=NOW) is not None


def test_revoking_twice_or_an_unknown_token_does_nothing(model_session: Session) -> None:
    token, _ = create_session(model_session, add_user(model_session).id, now=NOW)
    revoke_session(model_session, token, now=NOW)

    assert revoke_session(model_session, token, now=NOW) is False
    assert revoke_session(model_session, "identificador-desconocido", now=NOW) is False
    assert revoke_session(model_session, None, now=NOW) is False


def test_password_change_revokes_every_session_of_that_person_only(
    model_session: Session,
) -> None:
    ana = add_user(model_session, "ana")
    luis = add_user(model_session, "luis")
    ana_tokens = [create_session(model_session, ana.id, now=NOW)[0] for _ in range(3)]
    luis_token, _ = create_session(model_session, luis.id, now=NOW)

    assert revoke_all_sessions(model_session, ana.id, now=NOW) == 3
    for token in ana_tokens:
        assert get_active_session(model_session, token, now=NOW) is None
    assert get_active_session(model_session, luis_token, now=NOW) is not None
    assert revoke_all_sessions(model_session, ana.id, now=NOW) == 0


def test_revoked_sessions_keep_their_row(model_session: Session) -> None:
    token, user_session = create_session(model_session, add_user(model_session).id, now=NOW)
    revoke_session(model_session, token, now=NOW + timedelta(hours=1))

    model_session.refresh(user_session)
    assert user_session.revoked_at == NOW + timedelta(hours=1)
    assert model_session.get(UserSession, user_session.id) is not None
