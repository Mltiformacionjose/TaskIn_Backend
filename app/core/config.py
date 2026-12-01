"""Configuración de la aplicación leída desde variables de entorno."""

import logging
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

logger = logging.getLogger("app.config")

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Correo (2026-12-01): un valor mal escrito en el panel de Vercel no debe tumbar la API entera.
# Se aceptan mayúsculas, espacios y comillas; lo que siga sin ser válido se registra y se usa el
# valor por defecto (el correo se queda en el registro o con su puerto por defecto).
EMAIL_CHOICES: dict[str, tuple[str, ...]] = {
    "email_backend": ("console", "smtp"),
    "email_send_mode": ("background", "inline"),
    "smtp_security": ("none", "starttls", "ssl"),
}
EMAIL_DEFAULTS = {"email_backend": "console", "email_send_mode": "background", "smtp_security": "none", "smtp_port": 1025}
EMAIL_ALIASES = {"tls": "starttls", "start_tls": "starttls"}


def _clean(value: object) -> object:
    """Quita espacios y comillas de alrededor de un texto."""
    return value.strip().strip("\"'").strip() if isinstance(value, str) else value
ENV_FILE = BACKEND_DIR / ".env"

TEST_DATABASE_NAME = "taskin_test"

# Bases que nunca se usan, en cualquier equipo. Cada desarrollador puede
# bloquear otras bases de su entorno local con DATABASE_DENYLIST en .env
# (nombres separados por comas), sin escribirlas en el código.
FORBIDDEN_DATABASE_NAMES = frozenset({"postgres"})


def parse_denylist(value: str) -> frozenset[str]:
    """Convierte «base_a, base_b» en un conjunto de nombres sin espacios."""
    return frozenset(name.strip() for name in value.split(",") if name.strip())


class Settings(BaseSettings):
    """Variables de entorno; los ejemplos están en .env.example."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    # Conexión directa (sin pooler) para las migraciones. Neon la publica como
    # DATABASE_URL_UNPOOLED; si falta, las migraciones usan DATABASE_URL.
    database_url_unpooled: str | None = None
    test_database_url: str | None = None
    frontend_origin: str = "http://localhost:3000"
    # Solo desarrollo y demostraciones: origen de /docs (por ejemplo
    # http://localhost:8000) al que CSRF deja también cambiar datos, para usar
    # «Try it out». Vacío (por defecto) = desactivado. Nunca en producción.
    docs_origin: str = ""
    # Cookie de sesión solo por HTTPS. false en local (http://localhost); true en producción.
    cookie_secure: bool = False
    database_denylist: str = ""
    # Despliegue (Vercel): secreto de las tareas programadas (/api/v1/jobs/*), que el
    # programador envía como «Authorization: Bearer <secreto>». Vacío = rutas desactivadas.
    cron_secret: SecretStr | None = None
    # Detrás de un proxy, todas las peticiones llegan desde la misma IP. Si se indica una
    # cabecera (p. ej. x-forwarded-for), el límite de intentos usa la primera IP de ella.
    # Solo con un proxy que la fije siempre; si no, el cliente podría inventarla.
    client_ip_header: str = ""
    # Correo (RF-34, AT-05). console = al registro del servidor; smtp = envío real.
    email_backend: Literal["console", "smtp"] = "console"
    email_from: str = "TaskIn <no-reply@taskin.local>"
    smtp_host: str = "localhost"
    # 1025 = Mailpit en local; con un proveedor real suele ser 587 (starttls) o 465 (ssl).
    smtp_port: int = 1025
    smtp_security: Literal["none", "starttls", "ssl"] = "none"
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # background = en un hilo aparte, sin retrasar la respuesta (servidor propio, local).
    # inline = antes de responder (2026-12-01): en Vercel la función se congela al responder
    # y un hilo en segundo plano podría no llegar a enviar el correo.
    email_send_mode: Literal["background", "inline"] = "background"

    @property
    def forbidden_database_names(self) -> frozenset[str]:
        """Bases reservadas fijas más las de DATABASE_DENYLIST."""
        return FORBIDDEN_DATABASE_NAMES | parse_denylist(self.database_denylist)

    @property
    def migration_database_url(self) -> str:
        """URL para Alembic: la directa si existe (Neon recomienda no migrar por el pooler)."""
        return self.database_url_unpooled or self.database_url

    @field_validator("email_backend", "email_send_mode", "smtp_security", mode="before")
    @classmethod
    def _tolerant_email_choice(cls, value: object, info) -> object:
        """«SMTP», « smtp », "smtp" → smtp; «tls» → starttls; lo demás, el valor por defecto."""
        cleaned = _clean(value)
        if isinstance(cleaned, str):
            cleaned = EMAIL_ALIASES.get(cleaned.lower(), cleaned.lower())
            if cleaned in EMAIL_CHOICES[info.field_name]:
                return cleaned
        default = EMAIL_DEFAULTS[info.field_name]
        logger.error(
            "%s=%r no es válido (%s): se usa %r.",
            info.field_name.upper(), value, " / ".join(EMAIL_CHOICES[info.field_name]), default,
        )
        return default

    @field_validator("smtp_port", mode="before")
    @classmethod
    def _tolerant_smtp_port(cls, value: object) -> object:
        cleaned = _clean(value)
        if isinstance(cleaned, int) or (isinstance(cleaned, str) and cleaned.isdigit()):
            return int(cleaned)
        logger.error("SMTP_PORT=%r no es un número: se usa %d.", value, EMAIL_DEFAULTS["smtp_port"])
        return EMAIL_DEFAULTS["smtp_port"]

    @field_validator("email_from", "smtp_host", "smtp_username", mode="before")
    @classmethod
    def _strip_email_text(cls, value: object) -> object:
        return _clean(value)

    @field_validator("database_url", "database_url_unpooled", "test_database_url", mode="before")
    @classmethod
    def _use_psycopg_driver(cls, value: str | None) -> str | None:
        """«postgresql://» o «postgres://» (como las da Neon) → «postgresql+psycopg://»."""
        if isinstance(value, str):
            for prefix in ("postgresql://", "postgres://"):
                if value.startswith(prefix):
                    return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @field_validator("database_url", "database_url_unpooled", "test_database_url")
    @classmethod
    def _validate_database_url(cls, value: str | None) -> str | None:
        """Exige PostgreSQL con Psycopg 3 y bloquea bases reservadas."""
        if value is None:
            return None
        try:
            url = make_url(value)
        except ArgumentError as exc:
            raise ValueError("La URL de base de datos no es válida.") from exc

        if url.get_backend_name() != "postgresql" or url.get_driver_name() != "psycopg":
            raise ValueError(
                "La URL de base de datos debe usar PostgreSQL con Psycopg 3."
            )
        if not url.database:
            raise ValueError("La URL de base de datos debe incluir un nombre de base.")
        if url.database in FORBIDDEN_DATABASE_NAMES:
            raise ValueError(
                "La base de datos indicada está reservada y no puede utilizarse."
            )
        return value

    @model_validator(mode="after")
    def _validate_denylist(self) -> "Settings":
        """Rechaza las bases que el entorno local declara en DATABASE_DENYLIST."""
        denied = parse_denylist(self.database_denylist)
        for value in (self.database_url, self.test_database_url):
            if value is not None and make_url(value).database in denied:
                raise ValueError(
                    "La base de datos indicada está reservada y no puede utilizarse."
                )
        return self

    @model_validator(mode="after")
    def _validate_test_database(self) -> "Settings":
        """La base de pruebas debe ser taskin_test y no coincidir con desarrollo."""
        if self.test_database_url is None:
            return self

        test_url = make_url(self.test_database_url)
        development_url = make_url(self.database_url)

        if test_url.database != TEST_DATABASE_NAME:
            raise ValueError(
                f"TEST_DATABASE_URL debe apuntar exactamente a '{TEST_DATABASE_NAME}'."
            )
        if (
            self.test_database_url == self.database_url
            or test_url.database == development_url.database
        ):
            raise ValueError(
                "TEST_DATABASE_URL debe ser distinta de DATABASE_URL."
            )
        return self


settings = Settings()
