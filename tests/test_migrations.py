"""Pruebas de las migraciones de Alembic.

Las de integración aplican las migraciones en un esquema temporal de la base
de pruebas (nunca en public ni en la base de desarrollo) y comparan con
PostgreSQL lo que crean frente a lo que crean los modelos ORM: columnas,
restricciones e índices. Los esquemas se borran siempre al terminar.
"""

import uuid
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, text

from app.db.base import Base
import app.models  # noqa: F401  (registra las tablas en Base.metadata)

ALEMBIC_DIR = Path(__file__).resolve().parents[1] / "alembic"
MODEL_TABLES = set(Base.metadata.tables)


def alembic_config(connection: Connection | None = None) -> Config:
    # Sin archivo .ini: Alembic no reconfigura el registro de pytest.
    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def describe(connection: Connection, schema: str) -> dict[str, dict[str, list]]:
    """Columnas, restricciones e índices de cada tabla, tal como los ve PostgreSQL."""
    params = {"s": schema}
    tables = connection.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = :s AND table_name <> 'alembic_version' ORDER BY 1"
        ),
        params,
    ).scalars()
    result = {}
    for table in tables:
        params = {"s": schema, "t": table}
        columns = connection.execute(
            text(
                "SELECT column_name, data_type, character_maximum_length, is_nullable,"
                " column_default, is_identity, identity_generation"
                " FROM information_schema.columns"
                " WHERE table_schema = :s AND table_name = :t ORDER BY ordinal_position"
            ),
            params,
        ).all()
        constraints = connection.execute(
            text(
                "SELECT c.conname, c.contype, pg_get_constraintdef(c.oid)"
                " FROM pg_constraint c JOIN pg_class r ON r.oid = c.conrelid"
                " JOIN pg_namespace n ON n.oid = r.relnamespace"
                " WHERE n.nspname = :s AND r.relname = :t ORDER BY 1"
            ),
            params,
        ).all()
        indexes = connection.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes"
                " WHERE schemaname = :s AND tablename = :t ORDER BY 1"
            ),
            params,
        ).all()

        def clean(rows: list) -> list[tuple]:
            return [
                tuple(None if v is None else str(v).replace(f"{schema}.", "") for v in row)
                for row in rows
            ]

        result[table] = {
            "columnas": clean(columns),
            "restricciones": clean(constraints),
            "indices": clean(indexes),
        }
    return result


# ---------- Sin base de datos


def test_there_is_a_single_head_and_the_first_revision_has_no_parent() -> None:
    scripts = ScriptDirectory.from_config(alembic_config())

    assert scripts.get_heads() == ["0004"]
    assert scripts.get_revision("0001").down_revision is None
    assert scripts.get_revision("0002").down_revision == "0001"
    assert scripts.get_revision("0003").down_revision == "0002"
    assert scripts.get_revision("0004").down_revision == "0003"


# ---------- Con la base de pruebas (esquemas temporales)


@pytest.fixture()
def migrated(test_engine: Engine) -> Generator[tuple[Connection, str], None, None]:
    """Conexión cuyo search_path es un esquema temporal migrado hasta head."""
    schema = f"test_migrations_{uuid.uuid4().hex[:8]}"
    with test_engine.begin() as setup:
        setup.execute(text(f'CREATE SCHEMA "{schema}"'))
    connection = test_engine.connect()
    try:
        connection.execute(text(f'SET search_path TO "{schema}"'))
        connection.commit()
        command.upgrade(alembic_config(connection), "head")
        connection.commit()
        yield connection, schema
    finally:
        connection.rollback()
        connection.close()
        with test_engine.begin() as cleanup:
            cleanup.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


@pytest.mark.integration
def test_upgrade_creates_every_model_table(migrated: tuple[Connection, str]) -> None:
    connection, _ = migrated
    tables = set(
        connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
        ).scalars()
    )
    version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()

    assert tables == MODEL_TABLES | {"alembic_version"}
    assert version == "0004"


@pytest.mark.integration
def test_upgrade_matches_the_orm_models_in_postgresql(
    migrated: tuple[Connection, str], test_engine: Engine
) -> None:
    _, migrated_schema = migrated
    models_schema = f"test_orm_{uuid.uuid4().hex[:8]}"
    with test_engine.begin() as setup:
        setup.execute(text(f'CREATE SCHEMA "{models_schema}"'))
    try:
        orm_engine = test_engine.execution_options(
            schema_translate_map={None: models_schema}
        )
        with orm_engine.begin() as connection:
            Base.metadata.create_all(connection)
        with test_engine.connect() as connection:
            from_migration = describe(connection, migrated_schema)
            from_models = describe(connection, models_schema)
    finally:
        with test_engine.begin() as cleanup:
            cleanup.execute(text(f'DROP SCHEMA "{models_schema}" CASCADE'))

    assert set(from_migration) == MODEL_TABLES
    for table in MODEL_TABLES:
        assert from_migration[table] == from_models[table], table


@pytest.mark.integration
def test_autogenerate_finds_nothing_pending_after_upgrade(
    migrated: tuple[Connection, str],
) -> None:
    connection, _ = migrated
    context = MigrationContext.configure(connection)

    assert compare_metadata(context, Base.metadata) == []


@pytest.mark.integration
def test_downgrade_removes_every_table(migrated: tuple[Connection, str]) -> None:
    connection, _ = migrated
    command.downgrade(alembic_config(connection), "base")
    connection.commit()

    tables = set(
        connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
        ).scalars()
    )
    assert tables == {"alembic_version"}
    assert connection.execute(text("SELECT count(*) FROM alembic_version")).scalar() == 0


@pytest.mark.integration
def test_downgrade_to_v07_drops_what_v07_cannot_store(migrated: tuple[Connection, str]) -> None:
    """0004 → 0003: lo que está en la papelera y las tareas sin autor se borran."""
    connection, _ = migrated
    run = lambda sql: connection.execute(text(sql))  # noqa: E731
    ana = run("INSERT INTO users (username, email, password_hash) VALUES ('ana', 'a@x.es', 'h') RETURNING id").scalar()
    live = run(f"INSERT INTO task_lists (name, list_type, owner_id) VALUES ('Viva', 'shared', {ana}) RETURNING id").scalar()
    run(f"INSERT INTO task_lists (name, list_type, owner_id, deleted_at) VALUES ('Borrada', 'shared', {ana}, now())")
    run(f"INSERT INTO tasks (list_id, title, creator_id) VALUES ({live}, 'Se queda', {ana})")
    run(f"INSERT INTO tasks (list_id, title, creator_id, deleted_at) VALUES ({live}, 'Papelera', {ana}, now())")
    run(f"INSERT INTO tasks (list_id, title, creator_id) VALUES ({live}, 'Sin autor', NULL)")
    run(f"INSERT INTO activities (list_id, actor_id, action) VALUES ({live}, {ana}, 'list_restored')")
    run(f"INSERT INTO activities (list_id, actor_id, action) VALUES ({live}, {ana}, 'list_updated')")
    connection.commit()

    command.downgrade(alembic_config(connection), "0003")
    connection.commit()

    assert run("SELECT name FROM task_lists").scalars().all() == ["Viva"]
    assert run("SELECT title FROM tasks").scalars().all() == ["Se queda"]
    assert run("SELECT action FROM activities").scalars().all() == ["list_updated"]
    columns = set(run("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema()").scalars())
    assert not {"deleted_at", "deleted_by_id", "due_soon_days", "due_date_required"} & columns
