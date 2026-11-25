"""Modelos ORM de SQLAlchemy (modelo de datos v0.6 y propuesta v0.7).

Se importan aquí para que Base.metadata conozca las ocho tablas: las siete
del modelo v0.6 y `activities` (v0.7, migración 0003).
"""

from app.models.activity import Activity
from app.models.invitation import Invitation
from app.models.notification import Notification
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_list import TaskList
from app.models.user import User
from app.models.user_session import UserSession

__all__ = ["Activity", "Invitation", "Notification", "Task", "TaskAssignee", "TaskList", "User", "UserSession"]
