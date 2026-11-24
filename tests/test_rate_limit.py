"""Límite de intentos (P-29): el limitador y su uso en acceso y recuperación."""

from datetime import timedelta

import pytest

from app.core.rate_limit import RateLimiter, keys, login_limiter


def test_blocks_after_the_maximum_and_frees_when_the_window_passes() -> None:
    limiter = RateLimiter(3, timedelta(seconds=60))
    for second in (0, 10, 20):
        assert not limiter.is_blocked("k", now=second)
        limiter.hit("k", now=second)

    assert limiter.is_blocked("k", now=30)
    assert not limiter.is_blocked("otra", now=30)
    assert not limiter.is_blocked("k", now=60.5)  # el intento del segundo 0 ya salió


def test_reset_forgets_a_key() -> None:
    limiter = RateLimiter(1, timedelta(minutes=1))
    limiter.hit("k", now=1)
    limiter.reset("k")
    assert not limiter.is_blocked("k", now=2)


def test_keys_ignore_case_and_spaces_in_the_email() -> None:
    assert keys("1.2.3.4", " Ana@Example.COM ") == ("ip:1.2.3.4", "email:ana@example.com")
    assert keys(None, "a@b.c")[0] == "ip:desconocida"


# ---------- En la API (con taskin_test)


def login(client, email: str, password: str):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


@pytest.mark.integration
def test_ten_failed_logins_block_that_email(api) -> None:
    ana = api.person("ana")
    client = api.anonymous()
    for _ in range(10):
        assert login(client, "ana@example.com", "incorrecta").status_code == 401

    blocked = login(client, "ana@example.com", "ana-contraseña-larga")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert ana.get("/api/v1/me").status_code == 200  # las sesiones abiertas siguen


@pytest.mark.integration
def test_a_successful_login_clears_the_email_failures_but_not_the_ip_ones(api) -> None:
    api.person("ana")
    client = api.anonymous()
    for _ in range(9):
        login(client, "ana@example.com", "incorrecta")

    assert login(client, "ana@example.com", "ana-contraseña-larga").status_code == 200
    assert login_limiter.attempts("email:ana@example.com") == 0
    assert login_limiter.attempts("ip:testclient") == 9


@pytest.mark.integration
def test_the_ip_is_blocked_too_whatever_the_email(api) -> None:
    client = api.anonymous()
    for n in range(10):
        login(client, f"nadie{n}@example.com", "incorrecta")

    assert login(client, "otro@example.com", "incorrecta").status_code == 429


@pytest.mark.integration
def test_five_reset_requests_per_hour(api) -> None:
    client = api.anonymous()
    url = "/api/v1/auth/password-reset/request"
    for _ in range(5):
        assert client.post(url, json={"email": "ana@example.com"}).status_code == 204

    response = client.post(url, json={"email": "ana@example.com"})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "too_many_attempts"
