"""Vaciado de la papelera (RF-18, RF-30; propuesta v0.8).

Uso: `python -m app.jobs.purge_trash` (una vez al día, con cron o el
Programador de tareas de Windows, igual que app.jobs.due_emails).

Borra de verdad las listas y tareas que llevan más de 30 días en la
papelera. Se puede ejecutar varias veces: lo que ya no está, no se cuenta.
"""

import logging

from app.services.trash import purge

logger = logging.getLogger(__name__)


def main() -> None:
    from app.db.session import SessionLocal

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with SessionLocal() as db:
        lists, tasks = purge(db)
    logger.info("Papelera vaciada: %d listas y %d tareas borradas.", lists, tasks)


if __name__ == "__main__":
    main()
