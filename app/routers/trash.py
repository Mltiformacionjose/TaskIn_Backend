"""Ruta de la papelera: /trash (RF-18, RF-30; propuesta v0.8). Delega en services.trash.

Recuperar cuelga de cada recurso: POST /lists/{id}/restore y
POST /tasks/{id}/restore.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.trash import TrashOut
from app.services import trash

router = APIRouter(prefix="/trash", tags=["trash"])


@router.get("", response_model=TrashOut)
def read_trash(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Mis listas borradas y las tareas borradas de mis listas, con la fecha de borrado definitivo."""
    return trash.trash(db, user)
