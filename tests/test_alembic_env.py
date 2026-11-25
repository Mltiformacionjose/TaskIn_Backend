"""Alembic debe ver las tablas de los modelos para generar migraciones."""

from pathlib import Path

from app.db.base import Base

ENV_PY = Path(__file__).resolve().parents[1] / "alembic" / "env.py"


def test_alembic_env_imports_the_models() -> None:
    source = ENV_PY.read_text(encoding="utf-8")

    assert "import app.models" in source
    assert "target_metadata = Base.metadata" in source


def test_models_package_registers_every_model() -> None:
    import app.models  # noqa: F401

    assert set(Base.metadata.tables) == {
        "users",
        "task_lists",
        "tasks",
        "task_assignees",
        "invitations",
        "notifications",
        "user_sessions",
        "activities",
    }
