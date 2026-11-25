"""Textos de los correos de TaskIn (RF-34, NEX-DOC-001 §7).

Asignación de tarea y vencimiento (RF-35) respetan el interruptor de avisos
(CA-24); recuperación de contraseña y verificación del correo (RF-06) se
envían siempre. Texto plano, en
español, con el enlace a la pantalla correspondiente del frontend.
"""

from app.core.config import settings
from app.core.email import Email, send_email
from app.models import Task, TaskList, User


def send_password_reset(user: User, token: str, minutes: int) -> None:
    link = f"{settings.frontend_origin}/reset-password?token={token}"
    send_email(
        Email(
            to=user.email,
            subject="Recupera tu contraseña de TaskIn",
            text=(
                f"Hola, {user.username}:\n\n"
                "Hemos recibido una solicitud para cambiar la contraseña de tu cuenta de TaskIn.\n"
                f"Para elegir una nueva, abre este enlace (caduca en {minutes} minutos y sirve una sola vez):\n\n"
                f"{link}\n\n"
                "Si no lo has pedido tú, ignora este correo: tu contraseña no cambiará.\n"
            ),
        )
    )


def send_email_verification(user: User, token: str, hours: int) -> None:
    """Enlace para verificar el correo (RF-06), al registrarse o al cambiarlo."""
    link = f"{settings.frontend_origin}/verify-email?token={token}"
    send_email(
        Email(
            to=user.email,
            subject="Confirma tu correo de TaskIn",
            text=(
                f"Hola, {user.username}:\n\n"
                "Para confirmar que este correo es tuyo, abre este enlace "
                f"(caduca en {hours} horas):\n\n"
                f"{link}\n\n"
                "Si no has creado una cuenta en TaskIn ni has cambiado tu correo, ignora este mensaje.\n"
            ),
        )
    )


def send_task_assigned(recipients: list[User], task: Task, task_list: TaskList, author: User) -> None:
    """Un correo a cada persona recién asignada (ya filtradas por el interruptor)."""
    link = f"{settings.frontend_origin}/lists/{task_list.id}/tasks/{task.id}"
    due = f"\nFecha de vencimiento: {task.due_date.isoformat()}" if task.due_date else ""
    for user in recipients:
        send_email(
            Email(
                to=user.email,
                subject=f"Te han asignado «{task.title}»",
                text=(
                    f"Hola, {user.username}:\n\n"
                    f"{author.username} te ha asignado la tarea «{task.title}» "
                    f"en la lista «{task_list.name}».{due}\n\n"
                    f"Ábrela en TaskIn: {link}\n\n"
                    "Puedes desactivar estos avisos en Ajustes.\n"
                ),
            )
        )


def send_overdue(user: User, tasks: list[tuple[Task, TaskList]]) -> None:
    """Un correo con las tareas que acaban de vencer (RF-35)."""
    if not tasks:
        return
    lines = "\n".join(
        f"- «{task.title}» ({task_list.name}), venció el {task.due_date.isoformat()}: "
        f"{settings.frontend_origin}/lists/{task_list.id}/tasks/{task.id}"
        for task, task_list in tasks
    )
    count = len(tasks)
    subject = "Tienes una tarea vencida" if count == 1 else f"Tienes {count} tareas vencidas"
    intro = "Esta tarea ha vencido" if count == 1 else "Estas tareas han vencido"
    send_email(
        Email(
            to=user.email,
            subject=subject,
            text=(
                f"Hola, {user.username}:\n\n"
                f"{intro} sin completarse:\n\n"
                f"{lines}\n\n"
                "Puedes desactivar estos avisos en Ajustes.\n"
            ),
        )
    )
