"""Textos de los correos de TaskIn (RF-34, NEX-DOC-001 §7).

En el MVP hay dos: asignación de tarea (respeta el interruptor de avisos,
CA-24) y recuperación de contraseña (se envía siempre). Texto plano, en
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
