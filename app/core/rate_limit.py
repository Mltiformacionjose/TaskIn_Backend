"""Límite de intentos en memoria (P-29, SECURITY): sin servicios externos.

Ventana deslizante por clave: si una clave acumula `max_attempts` intentos
en `window`, queda bloqueada hasta que el más antiguo sale de la ventana.

- Inicio de sesión: 10 intentos fallidos en 15 minutos, por IP y por correo
  (el bloqueo por correo frena ataques a una cuenta desde varias IP). Un
  acceso correcto borra los fallos de ese correo, no los de la IP (si no,
  una cuenta válida serviría para limpiar el contador de la IP).
- Recuperación de contraseña: 5 solicitudes por hora, por IP y por correo.

Limitaciones aceptadas en el MVP: el contador se pierde al reiniciar el
servidor y no se comparte entre varios procesos (un solo proceso uvicorn).
"""

import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from app.core.errors import ApiError


class RateLimiter:
    def __init__(self, max_attempts: int, window: timedelta) -> None:
        self.max_attempts = max_attempts
        self.window = window.total_seconds()
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits[key]
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        return hits

    def attempts(self, key: str, now: float | None = None) -> int:
        with self._lock:
            return len(self._prune(key, time.monotonic() if now is None else now))

    def is_blocked(self, key: str, now: float | None = None) -> bool:
        return self.attempts(key, now) >= self.max_attempts

    def hit(self, key: str, now: float | None = None) -> None:
        with self._lock:
            now = time.monotonic() if now is None else now
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


login_limiter = RateLimiter(10, timedelta(minutes=15))
reset_limiter = RateLimiter(5, timedelta(hours=1))


def too_many_attempts() -> ApiError:
    return ApiError(429, "too_many_attempts", "Demasiados intentos. Espera unos minutos y vuelve a intentarlo.")


def keys(ip: str | None, email: str) -> tuple[str, str]:
    return f"ip:{ip or 'desconocida'}", f"email:{email.strip().lower()}"


def check(limiter: RateLimiter, *limit_keys: str) -> None:
    """429 si alguna de las claves está bloqueada."""
    if any(limiter.is_blocked(key) for key in limit_keys):
        raise too_many_attempts()
