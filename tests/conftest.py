"""Fixtures comunes de las pruebas del backend."""

import uuid
from collections.abc import Generator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.safety import UnsafeDatabaseError, assert_safe_test_database
from app.db.session import create_database_engine, create_session_factory


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """URL de pruebas validada contra las protecciones de BE-01."""
    url = settings.test_database_url
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL no está configurada. Copia .env.example "
            "a .env y apunta a taskin_test."
        )
    try:
        assert_safe_test_database(url, settings.database_url)
    except UnsafeDatabaseError as exc:
        pytest.fail(f"Configuración de pruebas rechazada: {exc}")
    return url


@pytest.fixture(scope="session")
def test_engine(test_database_url: str) -> Generator[Engine, None, None]:
    """Engine de integración ligado exclusivamente a taskin_test."""
    engine = create_database_engine(test_database_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def test_session_factory(test_engine: Engine) -> sessionmaker:
    return create_session_factory(test_engine)


@pytest.fixture()
def test_session(
    test_session_factory: sessionmaker,
) -> Generator[Session, None, None]:
    session = test_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def bdd_context() -> dict[str, object]:
    """Contexto compartido entre los pasos Gherkin."""
    return {}


@pytest.fixture(scope="session")
def model_schema(test_engine: Engine) -> Generator[Engine, None, None]:
    """Crea las tablas de los modelos en un esquema temporal de taskin_test.

    Así las pruebas de modelos no dependen de las migraciones ni dejan
    tablas en el esquema public. El esquema se borra siempre al terminar.
    """
    from app.db.base import Base
    import app.models  # noqa: F401  (registra las tablas en Base.metadata)

    schema = f"test_models_{uuid.uuid4().hex[:8]}"
    engine = test_engine.execution_options(schema_translate_map={None: schema})
    with test_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        with engine.begin() as connection:
            Base.metadata.create_all(connection)
        yield engine
    finally:
        with test_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


@pytest.fixture()
def model_session(model_schema: Engine) -> Generator[Session, None, None]:
    """Sesión sobre el esquema temporal; todo se deshace al terminar."""
    connection = model_schema.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def api(model_session: Session) -> Generator["ApiPeople", None, None]:
    """Aplicación real sobre model_session y personas con la sesión iniciada.

    ``api.person("ana")`` registra a «ana» por la API, inicia sesión y
    devuelve un TestClient con su cookie (y la cabecera Origin del frontend).
    ``api.anonymous()`` devuelve un cliente sin sesión.
    """
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app
    from app.models import User

    def override_get_db() -> Generator[Session, None, None]:
        yield model_session

    class ApiPeople:
        def anonymous(self) -> TestClient:
            return TestClient(app, headers={"Origin": settings.frontend_origin})

        def person(self, name: str) -> TestClient:
            client = self.anonymous()
            password = f"{name}-contraseña-larga"
            email = f"{name}@example.com"
            response = client.post(
                "/api/v1/auth/register",
                json={"username": name, "email": email, "password": password},
            )
            assert response.status_code == 201, response.text
            response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
            assert response.status_code == 200, response.text
            client.user_id = response.json()["id"]
            client.user = model_session.get(User, client.user_id)
            return client

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield ApiPeople()
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def _no_reset_padding(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin el tiempo mínimo de «¿Has olvidado tu contraseña?» (2,5 s), salvo donde se prueba."""
    monkeypatch.setattr("app.routers.auth.RESET_MIN_SECONDS", 0.0)


@pytest.fixture(autouse=True)
def _clear_rate_limits() -> Generator[None, None, None]:
    """El límite de intentos vive en memoria: cada prueba empieza sin intentos."""
    from app.core.rate_limit import login_limiter, reset_limiter

    login_limiter.clear()
    reset_limiter.clear()
    yield
    login_limiter.clear()
    reset_limiter.clear()


class Outbox(list):
    """Correos «enviados» durante una prueba (nunca salen de verdad)."""

    def send(self, email) -> None:
        self.append(email)

    def to(self, address: str) -> list:
        return [email for email in self if email.to == address]


@pytest.fixture(autouse=True)
def outbox() -> Generator[Outbox, None, None]:
    """Sustituye el emisor de correo en todas las pruebas (RF-34)."""
    from app.core.email import set_mailer

    box = Outbox()
    previous = set_mailer(box)
    yield box
    set_mailer(previous)
