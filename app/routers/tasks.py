"""Rutas de tareas (RF-19 a RF-24, RF-28, RF-30). Delegan en services.tasks.

Las de una lista cuelgan de /lists/{list_id}/tasks; las de una tarea
concreta, de /tasks/{task_id} (un nivel de anidación como máximo).
"""

from fastapi import APIRouter, Depends
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.ids import PathId
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.tasks import TaskCreateIn, TaskOut, TaskPatch, TaskStatus
from app.services import tasks

router = APIRouter(tags=["tasks"])


@router.get("/lists/{list_id}/tasks", response_model=list[TaskOut])
def read_tasks(
    list_id: PathId,
    status: TaskStatus | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Filtro opcional por estado; orden por fecha límite, sin fecha al final."""
    return tasks.list_tasks(db, user, list_id, status)


@router.post("/lists/{list_id}/tasks", status_code=http_status.HTTP_201_CREATED, response_model=TaskOut)
def create_task(
    list_id: PathId,
    data: TaskCreateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return tasks.create_task(db, user, list_id, data)


@router.get("/tasks/{task_id}", response_model=TaskOut)
def read_task(task_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return tasks.get_task(db, user, task_id)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: PathId,
    data: TaskPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Solo cambian los campos enviados; assignee_ids sustituye a todos."""
    return tasks.update_task(db, user, task_id, data)


@router.delete("/tasks/{task_id}", status_code=http_status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    """La lleva a la papelera 30 días (RF-30)."""
    tasks.delete_task(db, user, task_id)


@router.post("/tasks/{task_id}/restore", response_model=TaskOut)
def restore_task(task_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Cualquier miembro de la lista la saca de la papelera (RF-30)."""
    return tasks.restore_task(db, user, task_id)
