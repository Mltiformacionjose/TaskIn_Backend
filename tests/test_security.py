"""Pruebas de contraseñas e identificadores de sesión (ADR-0008). Sin base de datos."""

import re
from datetime import timedelta

from app.core.security import (
    SESSION_COOKIE_NAME,
    SESSION_DURATION,
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)

PASSWORD = "una-contraseña-larga"


def test_decided_cookie_name_and_duration() -> None:
    assert SESSION_COOKIE_NAME == "taskin_session"
    assert SESSION_DURATION == timedelta(days=7)


def test_passwords_are_hashed_with_argon2id_and_salted() -> None:
    first = hash_password(PASSWORD)
    second = hash_password(PASSWORD)

    assert first.startswith("$argon2id$")
    assert PASSWORD not in first
    assert first != second
    assert len(first) <= 255  # cabe en users.password_hash


def test_verify_password_accepts_the_right_one_only() -> None:
    stored = hash_password(PASSWORD)

    assert verify_password(PASSWORD, stored) is True
    assert verify_password("otra-contraseña", stored) is False


def test_verify_password_never_raises() -> None:
    assert verify_password(PASSWORD, None) is False
    assert verify_password(PASSWORD, "no-es-un-hash") is False
    assert verify_password(PASSWORD, "") is False


def test_session_tokens_are_random_and_url_safe() -> None:
    tokens = {generate_session_token() for _ in range(100)}

    assert len(tokens) == 100
    for token in tokens:
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)  # 32 bytes en base64 URL


def test_session_token_hash_is_sha256_hex_and_stable() -> None:
    token = generate_session_token()
    digest = hash_session_token(token)

    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == hash_session_token(token)
    assert digest != hash_session_token(generate_session_token())
    assert token not in digest
