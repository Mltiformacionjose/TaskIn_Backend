"""Pruebas de la configuración leída desde variables de entorno."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import (
    FORBIDDEN_DATABASE_NAMES,
    TEST_DATABASE_NAME,
    Settings,
)

DEV_URL = "postgresql+psycopg://taskin@localhost:5432/taskin_dev"
TEST_URL = "postgresql+psycopg://taskin@localhost:5432/taskin_test"
ENV_EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


@pytest.fixture(autouse=True)
def clean_database_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in (
        "DATABASE_URL",
        "DATABASE_URL_UNPOOLED",
        "TEST_DATABASE_URL",
        "FRONTEND_ORIGIN",
        "COOKIE_SECURE",
        "DATABASE_DENYLIST",
    ):
        monkeypatch.delenv(variable, raising=False)


def build_settings(
    monkeypatch: pytest.MonkeyPatch,
    **values: Any,
) -> Settings:
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def read_env_example() -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator:
            values[key.strip()] = value.strip()
    return values


def test_settings_reads_database_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = build_settings(
        monkeypatch,
        DATABASE_URL=DEV_URL,
        TEST_DATABASE_URL=TEST_URL,
    )

    assert configured.database_url == DEV_URL
    assert configured.test_database_url == TEST_URL
    assert configured.frontend_origin == "http://localhost:3000"
    assert configured.cookie_secure is False


def test_cookie_secure_can_be_enabled_for_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured = build_settings(monkeypatch, DATABASE_URL=DEV_URL, COOKIE_SECURE="true")

    assert configured.cookie_secure is True


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError):
        build_settings(monkeypatch)


def test_test_database_url_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = build_settings(monkeypatch, DATABASE_URL=DEV_URL)

    assert configured.test_database_url is None


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///taskin.db",
        "mysql+pymysql://taskin@localhost:3306/taskin_dev",
    ],
)
def test_rejects_urls_that_are_not_postgresql_psycopg(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
) -> None:
    with pytest.raises(ValidationError):
        build_settings(monkeypatch, DATABASE_URL=url)


@pytest.mark.parametrize("database", sorted(FORBIDDEN_DATABASE_NAMES))
def test_rejects_reserved_databases(
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    with pytest.raises(ValidationError):
        build_settings(
            monkeypatch,
            DATABASE_URL=f"postgresql+psycopg://taskin@localhost:5432/{database}",
        )


@pytest.mark.parametrize("database", sorted(FORBIDDEN_DATABASE_NAMES))
def test_rejects_reserved_test_databases(
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    with pytest.raises(ValidationError):
        build_settings(
            monkeypatch,
            DATABASE_URL=DEV_URL,
            TEST_DATABASE_URL=(
                f"postgresql+psycopg://taskin@localhost:5432/{database}"
            ),
        )


DENYLIST = "otra_base, otra_base_test ,"


def test_denylist_is_empty_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = build_settings(monkeypatch, DATABASE_URL=DEV_URL)

    assert configured.forbidden_database_names == FORBIDDEN_DATABASE_NAMES


def test_denylist_adds_local_databases(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = build_settings(
        monkeypatch,
        DATABASE_URL=DEV_URL,
        DATABASE_DENYLIST=DENYLIST,
    )

    assert configured.forbidden_database_names == FORBIDDEN_DATABASE_NAMES | {
        "otra_base",
        "otra_base_test",
    }


@pytest.mark.parametrize("database", ["otra_base", "otra_base_test"])
def test_rejects_denylisted_development_database(
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    with pytest.raises(ValidationError):
        build_settings(
            monkeypatch,
            DATABASE_URL=f"postgresql+psycopg://taskin@localhost:5432/{database}",
            DATABASE_DENYLIST=DENYLIST,
        )


def test_rejects_denylisted_test_database(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError):
        build_settings(
            monkeypatch,
            DATABASE_URL=DEV_URL,
            TEST_DATABASE_URL=TEST_URL,
            DATABASE_DENYLIST="taskin_test",
        )


def test_rejects_test_database_with_another_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValidationError):
        build_settings(
            monkeypatch,
            DATABASE_URL=DEV_URL,
            TEST_DATABASE_URL=(
                "postgresql+psycopg://taskin@localhost:5432/taskin_test_extra"
            ),
        )


def test_rejects_test_database_equal_to_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValidationError):
        build_settings(
            monkeypatch,
            DATABASE_URL=TEST_URL,
            TEST_DATABASE_URL=TEST_URL,
        )


def test_env_example_documents_separate_databases_without_real_secrets() -> None:
    values = read_env_example()

    assert values["DATABASE_URL"].endswith("/taskin_dev")
    assert values["TEST_DATABASE_URL"].endswith(f"/{TEST_DATABASE_NAME}")
    assert "USER:PASSWORD" in values["DATABASE_URL"]
    assert "USER:PASSWORD" in values["TEST_DATABASE_URL"]
    assert "FRONTEND_ORIGIN" in values
    assert values["DATABASE_DENYLIST"] == ""


NEON_POOLED = "postgresql://owner:secret@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require"
NEON_DIRECT = "postgres://owner:secret@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require"


def test_neon_urls_use_the_psycopg_driver(monkeypatch: pytest.MonkeyPatch) -> None:
    configured = build_settings(
        monkeypatch, DATABASE_URL=NEON_POOLED, DATABASE_URL_UNPOOLED=NEON_DIRECT
    )

    assert configured.database_url == NEON_POOLED.replace("postgresql://", "postgresql+psycopg://")
    assert configured.migration_database_url == NEON_DIRECT.replace(
        "postgres://", "postgresql+psycopg://"
    )


def test_migrations_use_database_url_without_an_unpooled_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured = build_settings(monkeypatch, DATABASE_URL=DEV_URL)

    assert configured.database_url_unpooled is None
    assert configured.migration_database_url == DEV_URL


def test_other_postgresql_drivers_are_still_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError):
        build_settings(monkeypatch, DATABASE_URL="postgresql+psycopg2://taskin@localhost/taskin_dev")


# Correo (2026-12-01): un valor mal escrito en Vercel no debe tumbar la API.
def _email_settings(**env):
    return Settings(_env_file=None, database_url="postgresql://u:p@localhost/taskin_dev", **env)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("SMTP", "smtp"), (' "smtp" ', "smtp"), ("Smtp", "smtp"), ("correo", "console")],
)
def test_email_backend_is_tolerant_and_never_fatal(raw, expected) -> None:
    assert _email_settings(email_backend=raw).email_backend == expected


@pytest.mark.parametrize(
    ("raw", "expected"), [("STARTTLS", "starttls"), ("tls", "starttls"), ("'ssl'", "ssl"), ("raro", "none")]
)
def test_smtp_security_is_tolerant_and_never_fatal(raw, expected) -> None:
    assert _email_settings(smtp_security=raw).smtp_security == expected


@pytest.mark.parametrize(("raw", "expected"), [("Inline", "inline"), ("ahora", "background")])
def test_email_send_mode_is_tolerant_and_never_fatal(raw, expected) -> None:
    assert _email_settings(email_send_mode=raw).email_send_mode == expected


@pytest.mark.parametrize(("raw", "expected"), [(" 587 ", 587), ("", 1025), ("puerto", 1025), (465, 465)])
def test_smtp_port_is_tolerant_and_never_fatal(raw, expected) -> None:
    assert _email_settings(smtp_port=raw).smtp_port == expected


def test_email_texts_lose_surrounding_quotes_and_spaces() -> None:
    settings = _email_settings(email_from=' "TaskIn <taskin@example.com>" ', smtp_host=" smtp.gmail.com ")
    assert settings.email_from == "TaskIn <taskin@example.com>"
    assert settings.smtp_host == "smtp.gmail.com"
