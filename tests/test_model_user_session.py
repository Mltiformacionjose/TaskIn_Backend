"""Pruebas del modelo UserSession frente a la tabla user_sessions del modelo v0.6."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import DateTime, String, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User, UserSession

TABLE = UserSession.__table__
HASH = "a" * 64


def add_user(session: Session, name: str = "ana") -> User:
    user = User(username=name, email=f"{name}@example.com", password_hash="hash")
    session.add(user)
    session.flush()
    return user


def in_seven_days() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=7)


def count_sessions(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(UserSession))


# ---------- Estructura (sin base de datos)


def test_columns_and_nullability() -> None:
    assert list(TABLE.columns.keys()) == [
        "id",
        "user_id",
        "token_hash",
        "created_at",
        "expires_at",
        "revoked_at",
    ]
    nullable = {c.name: c.nullable for c in TABLE.columns}
    assert nullable == {
        "id": False,
        "user_id": False,
        "token_hash": False,
        "created_at": False,
        "expires_at": False,
        "revoked_at": True,
    }


def test_token_hash_fits_a_sha256_hex_digest_and_dates_have_time_zone() -> None:
    token_hash = TABLE.columns["token_hash"]
    assert isinstance(token_hash.type, String)
    assert token_hash.type.length == 64
    assert token_hash.unique is True
    for name in ("created_at", "expires_at", "revoked_at"):
        column_type = TABLE.columns[name].type
        assert isinstance(column_type, DateTime)
        assert column_type.timezone is True


def test_user_foreign_key_cascades() -> None:
    (fk,) = TABLE.foreign_keys
    assert (fk.parent.name, fk.target_fullname, fk.ondelete) == (
        "user_id",
        "users.id",
        "CASCADE",
    )


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "user_sessions_pkey",
        "user_sessions_user_id_fkey",
        "user_sessions_token_hash_key",
        "ck_user_sessions_expiry",
    } <= names
    assert {i.name for i in TABLE.indexes} == {"ix_user_sessions_user"}


# ---------- Comportamiento en PostgreSQL (taskin_test, esquema temporal)


@pytest.mark.integration
def test_insert_applies_created_at_and_leaves_it_unrevoked(model_session: Session) -> None:
    user_session = UserSession(
        user=add_user(model_session), token_hash=HASH, expires_at=in_seven_days()
    )
    model_session.add(user_session)
    model_session.flush()
    model_session.refresh(user_session)

    assert user_session.id is not None
    assert user_session.created_at is not None
    assert user_session.revoked_at is None


@pytest.mark.integration
def test_token_hash_is_unique(model_session: Session) -> None:
    user = add_user(model_session)
    model_session.add(UserSession(user=user, token_hash=HASH, expires_at=in_seven_days()))
    model_session.flush()

    model_session.add(UserSession(user=user, token_hash=HASH, expires_at=in_seven_days()))
    with pytest.raises(IntegrityError, match="user_sessions_token_hash_key"):
        model_session.flush()


@pytest.mark.integration
def test_expiry_must_be_after_creation(model_session: Session) -> None:
    model_session.add(
        UserSession(
            user=add_user(model_session),
            token_hash=HASH,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
    )
    with pytest.raises(IntegrityError, match="ck_user_sessions_expiry"):
        model_session.flush()


@pytest.mark.integration
def test_a_person_can_have_several_open_sessions(model_session: Session) -> None:
    user = add_user(model_session)
    model_session.add_all(
        [
            UserSession(user=user, token_hash=c * 64, expires_at=in_seven_days())
            for c in ("a", "b", "c")
        ]
    )
    model_session.flush()

    assert count_sessions(model_session) == 3


@pytest.mark.integration
def test_deleting_the_person_deletes_their_sessions(model_session: Session) -> None:
    user = add_user(model_session)
    model_session.add(UserSession(user=user, token_hash=HASH, expires_at=in_seven_days()))
    model_session.flush()
    model_session.expunge_all()

    model_session.execute(delete(User).where(User.id == user.id))
    assert count_sessions(model_session) == 0
