"""Búsqueda de la paleta de comandos (Ctrl+K, 2026-12-01).

Busca por nombre en las listas de las que la persona es miembro y en las
tareas de esas listas, con la misma regla de acceso que el resto de la API
(`member_clause`): nunca devuelve nada de una lista ajena ni de la papelera.
Sin distinguir mayúsculas; `%` y `_` se buscan tal cual (no son comodines).
Las tareas pendientes van antes que las hechas, y por fecha límite.
"""

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models import Task, TaskList, User
from app.schemas.search import SearchListOut, SearchOut, SearchTaskOut
from app.services.access import member_clause

RESULTS_PER_KIND = 8


def _contains(text: str) -> str:
    """Patrón LIKE «contiene `text`», con sus comodines escapados (escape `\\`)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search(db: Session, user: User, query: str) -> SearchOut:
    pattern = _contains(query.strip())
    lists = db.scalars(
        select(TaskList)
        .where(member_clause(user.id), TaskList.name.ilike(pattern, escape="\\"))
        .order_by(TaskList.is_default.desc(), TaskList.name, TaskList.id)
        .limit(RESULTS_PER_KIND)
    ).all()
    rows = db.execute(
        select(Task, TaskList.name)
        .join(TaskList, Task.list_id == TaskList.id)
        .where(member_clause(user.id), Task.deleted_at.is_(None), Task.title.ilike(pattern, escape="\\"))
        .order_by(
            case((Task.status == "done", 1), else_=0),
            Task.due_date.asc().nulls_last(),
            Task.id,
        )
        .limit(RESULTS_PER_KIND)
    ).all()
    return SearchOut(
        lists=[
            SearchListOut(id=l.id, name=l.name, list_type=l.list_type, is_default=l.is_default) for l in lists
        ],
        tasks=[
            SearchTaskOut(
                id=t.id, list_id=t.list_id, list_name=name, title=t.title, due_date=t.due_date, status=t.status
            )
            for t, name in rows
        ],
    )
