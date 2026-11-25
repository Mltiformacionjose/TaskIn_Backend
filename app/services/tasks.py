"""Tareas: listar con filtro y orden, crear, ver, editar y borrar.

Reglas (modelo v0.6 y NEX-DOC-001):
- Toda tarea pertenece a una lista (RF-20) y solo la ven y cambian los
  miembros de esa lista (regla 3); para el resto, 404.
- Cualquier miembro crea, edita, cambia el estado y borra tareas (RF-19).
- El estado cambia libremente (RF-22). completed_at se fija al pasar a
  «done» y se borra al reabrir (regla 9, ck_tasks_completed).
- Responsables: solo miembros de la lista (RN-09, regla 8) y nunca en una
  lista personal (CA-17). Error 422 en el campo assignee_ids, como el mock
  del frontend.
- Listado: filtro opcional por estado y orden por due_date, sin fecha al
  final (P-14).

Cada persona recién asignada recibe el aviso «task_assigned» y el correo de
asignación (RF-34), salvo quien hace el cambio y quien tiene los avisos
desactivados. El correo se envía tras el commit (services.emails).

Propuesta v0.8 (P-40):
- Borrar una tarea la lleva a la papelera (RF-30): deja de verse en todas
  partes y cualquier miembro de la lista la recupera durante 30 días; después
  la borra de verdad la tarea diaria (app.jobs.purge_trash). Si la lista
  también está en la papelera, la tarea solo vuelve con la lista.
- Fecha límite obligatoria por lista (RF-28): si la lista la exige, una
  tarea nueva necesita fecha, y una que se edite (título, descripción, fecha
  o responsables) también. Cambiar solo el estado no la exige: las tareas
  que ya existían sin fecha no se tocan.
"""

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Invitation, Task, TaskAssignee, TaskList, User
from app.schemas.tasks import MyTaskOut, MyTasksScope, TaskCreateIn, TaskOut, TaskPatch, TaskStatus
from app.services.access import get_list_for_member, live_task_clause, member_clause
from app.services.activity import record
from app.services.emails import send_task_assigned
from app.services.notifications import notify_assigned, responsible_clause


def task_not_found() -> ApiError:
    return ApiError(404, "not_found", "La tarea no existe o no tienes acceso a ella.")


def _invalid_assignees(message: str) -> ApiError:
    return ApiError(422, "validation_error", message, ["assignee_ids"])


def _due_date_required() -> ApiError:
    return ApiError(
        422, "validation_error", "Esta lista exige fecha límite en cada tarea.", ["due_date"]
    )


DATE_RULE_FIELDS = {"title", "description", "due_date", "assignee_ids"}


def _member_ids(db: Session, task_list: TaskList) -> set[int]:
    accepted = db.scalars(
        select(Invitation.invited_user_id).where(
            Invitation.list_id == task_list.id, Invitation.status == "accepted"
        )
    )
    return {task_list.owner_id, *accepted}


def _check_assignees(db: Session, task_list: TaskList, assignee_ids: list[int]) -> list[int]:
    """Sin duplicados y en orden; 422 si la lista es personal o alguien no es miembro."""
    unique = sorted(set(assignee_ids))
    if not unique:
        return unique
    if task_list.list_type == "personal":
        raise _invalid_assignees("Las listas personales no admiten responsables.")
    if not set(unique) <= _member_ids(db, task_list):
        raise _invalid_assignees("Solo puedes asignar miembros de esta lista.")
    return unique


def _assignees_by_task(db: Session, task_ids: list[int]) -> dict[int, list[int]]:
    result: dict[int, list[int]] = {task_id: [] for task_id in task_ids}
    if task_ids:
        rows = db.execute(
            select(TaskAssignee.task_id, TaskAssignee.user_id)
            .where(TaskAssignee.task_id.in_(task_ids))
            .order_by(TaskAssignee.user_id)
        )
        for task_id, user_id in rows:
            result[task_id].append(user_id)
    return result


def _out(task: Task, assignee_ids: list[int]) -> TaskOut:
    return TaskOut(
        id=task.id,
        list_id=task.list_id,
        title=task.title,
        description=task.description,
        due_date=task.due_date,
        status=task.status,
        creator_id=task.creator_id,
        assignee_ids=assignee_ids,
        completed_at=task.completed_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _task_out(db: Session, task: Task) -> TaskOut:
    return _out(task, _assignees_by_task(db, [task.id])[task.id])


def _set_assignees(db: Session, task: Task, assignee_ids: list[int]) -> None:
    db.execute(delete(TaskAssignee).where(TaskAssignee.task_id == task.id))
    db.add_all(TaskAssignee(task_id=task.id, user_id=user_id) for user_id in assignee_ids)


def _get_task_for_member(
    db: Session, task_id: int, user: User, lock: bool = False, in_trash: bool = False
) -> tuple[Task, TaskList]:
    """La tarea y su lista si la persona es miembro; si no, 404. Con `lock`,
    la fila de la tarea queda bloqueada hasta el commit (ediciones a la vez).
    Con `in_trash`, solo una tarea de la papelera (para recuperarla)."""
    deleted = Task.deleted_at.is_not(None) if in_trash else Task.deleted_at.is_(None)
    query = (
        select(Task, TaskList)
        .join(TaskList, Task.list_id == TaskList.id)
        .where(Task.id == task_id, deleted, member_clause(user.id))
    )
    if lock:
        query = query.with_for_update(of=Task).execution_options(populate_existing=True)
    row = db.execute(query).first()
    if row is None:
        raise task_not_found()
    return row.Task, row.TaskList


def list_tasks(
    db: Session, user: User, list_id: int, status: TaskStatus | None = None
) -> list[TaskOut]:
    task_list = get_list_for_member(db, list_id, user)
    query = select(Task).where(Task.list_id == task_list.id, Task.deleted_at.is_(None))
    if status is not None:
        query = query.where(Task.status == status)
    tasks = db.scalars(
        query.order_by(Task.due_date.asc().nulls_last(), Task.created_at, Task.id)
    ).all()
    assignees = _assignees_by_task(db, [task.id for task in tasks])
    return [_out(task, assignees[task.id]) for task in tasks]


def create_task(db: Session, user: User, list_id: int, data: TaskCreateIn) -> TaskOut:
    task_list = get_list_for_member(db, list_id, user)
    if task_list.due_date_required and data.due_date is None:
        raise _due_date_required()
    assignee_ids = _check_assignees(db, task_list, data.assignee_ids)
    task = Task(
        list_id=task_list.id,
        title=data.title,
        description=data.description,
        due_date=data.due_date,
        status="todo",
        creator_id=user.id,
    )
    db.add(task)
    db.flush()
    _set_assignees(db, task, assignee_ids)
    recipients = notify_assigned(db, task.id, set(assignee_ids), author=user)
    record(db, task_list.id, user, "task_created", task=task)
    db.commit()
    db.refresh(task)
    send_task_assigned(recipients, task, task_list, author=user)
    return _task_out(db, task)


def get_task(db: Session, user: User, task_id: int) -> TaskOut:
    task, _ = _get_task_for_member(db, task_id, user)
    return _task_out(db, task)


def update_task(db: Session, user: User, task_id: int, data: TaskPatch) -> TaskOut:
    task, task_list = _get_task_for_member(db, task_id, user, lock=True)
    changes = data.model_dump(exclude_unset=True)
    expected = changes.pop("expected_updated_at", None)
    if expected is not None and expected != task.updated_at:
        # RF-29: otra persona la ha cambiado mientras se editaba.
        raise ApiError(
            409,
            "edit_conflict",
            "Alguien ha cambiado esta tarea mientras la editabas. Revisa los cambios y vuelve a guardar.",
        )

    if (
        task_list.due_date_required
        and changes.keys() & DATE_RULE_FIELDS
        and changes.get("due_date", task.due_date) is None
    ):
        raise _due_date_required()

    recipients: list[User] = []
    edited = False  # para el historial (RF-31): ¿cambió algo además del estado?
    if "assignee_ids" in changes:
        before = set(_assignees_by_task(db, [task.id])[task.id])
        after = _check_assignees(db, task_list, changes.pop("assignee_ids"))
        _set_assignees(db, task, after)
        recipients = notify_assigned(db, task.id, set(after) - before, author=user)
        edited = set(after) != before

    old_status = task.status
    new_status = changes.pop("status", task.status)
    if new_status == "done" and task.status != "done":
        task.completed_at = datetime.now(timezone.utc)
    elif new_status != "done":
        task.completed_at = None
    task.status = new_status

    for field, value in changes.items():
        edited = edited or getattr(task, field) != value
        setattr(task, field, value)

    if edited:
        record(db, task_list.id, user, "task_updated", task=task)
    if new_status != old_status:
        # RN-16, RF-32: cada cambio de estado queda con su autor y su hora.
        record(db, task_list.id, user, "task_status_changed", task=task, detail=new_status)

    # Cambiar solo los responsables también cuenta como edición.
    task.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(task)
    send_task_assigned(recipients, task, task_list, author=user)
    return _task_out(db, task)


def delete_task(db: Session, user: User, task_id: int) -> None:
    """La lleva a la papelera (RF-30). Sus responsables se conservan para
    cuando se recupere."""
    task, task_list = _get_task_for_member(db, task_id, user)
    task.deleted_at = datetime.now(timezone.utc)
    task.deleted_by_id = user.id
    record(db, task_list.id, user, "task_deleted", task=task)
    db.commit()


def restore_task(db: Session, user: User, task_id: int) -> TaskOut:
    """Cualquier miembro de la lista la saca de la papelera (RF-30)."""
    task, task_list = _get_task_for_member(db, task_id, user, in_trash=True)
    task.deleted_at = None
    task.deleted_by_id = None
    record(db, task_list.id, user, "task_restored", task=task)
    db.commit()
    db.refresh(task)
    return _task_out(db, task)


def scope_clause(user_id: int, scope: MyTasksScope):
    """Condición SQL de «mis tareas» según el alcance (P-34); la usan también las estadísticas."""
    mine = responsible_clause(user_id)
    created = (Task.creator_id == user_id) & member_clause(user_id) & live_task_clause()
    return {"assigned": mine, "created": created, "all": mine | created}[scope]


def my_tasks(db: Session, user: User, scope: MyTasksScope = "all") -> list[MyTaskOut]:
    """Tareas de la persona en todas sus listas (panel «Mis tareas» de WF-001).

    - `assigned`: mis tareas (asignadas a mí y las de mis listas personales,
      D-21), las mismas que cuenta el dashboard.
    - `created`: las que he creado en listas de las que sigo siendo miembro.
    - `all`: la unión de las dos.
    Orden: fecha límite, sin fecha al final, y después antigüedad (P-14).
    """
    condition = scope_clause(user.id, scope)
    rows = db.execute(
        select(Task, TaskList.name)
        .join(TaskList, Task.list_id == TaskList.id)
        .where(condition)
        .order_by(Task.due_date.asc().nulls_last(), Task.created_at, Task.id)
    ).all()
    assignees = _assignees_by_task(db, [task.id for task, _ in rows])
    return [
        MyTaskOut(**_out(task, assignees[task.id]).model_dump(), list_name=list_name)
        for task, list_name in rows
    ]
