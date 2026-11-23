"""Contraseñas e identificadores de sesión (ADR-0008).

- Contraseñas con Argon2id mediante pwdlib.
- La sesión viaja en la cookie taskin_session como un identificador opaco y
  aleatorio de 32 bytes; en la base solo se guarda su hash SHA-256.
- La sesión dura 7 días fijos desde el inicio de sesión.

Ver SECURITY en la documentación del backend.
"""

import hashlib
import secrets
from datetime import timedelta

from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError

SESSION_COOKIE_NAME = "taskin_session"
SESSION_DURATION = timedelta(days=7)
SESSION_TOKEN_BYTES = 32

_password_hash = PasswordHash.recommended()  # Argon2id

# Hash de una contraseña cualquiera. Se verifica contra él cuando la persona
# no existe, para que responder no tarde menos en ese caso y no se pueda
# saber por el tiempo si un correo está registrado.
_DUMMY_HASH = _password_hash.hash("taskin-dummy-password")


def hash_password(password: str) -> str:
    """Devuelve el hash Argon2id de la contraseña."""
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Comprueba la contraseña. Nunca lanza excepción: si no coincide, False.

    Con ``password_hash=None`` (persona inexistente) hace igualmente una
    verificación y devuelve False.
    """
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False
    try:
        return _password_hash.verify(password, password_hash)
    except PwdlibError:
        return False


def generate_session_token() -> str:
    """Identificador opaco para la cookie (32 bytes aleatorios en base64 URL)."""
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def hash_session_token(token: str) -> str:
    """Hash SHA-256 en hexadecimal (64 caracteres) que se guarda en user_sessions."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
