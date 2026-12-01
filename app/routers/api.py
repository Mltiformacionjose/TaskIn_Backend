"""Router raíz de la API: reúne los routers de cada módulo bajo /api/v1.

Cada módulo (auth, lists, tasks...) se añade aquí con include_router a
medida que se implementa.
"""

from fastapi import APIRouter

from app.routers import auth, dashboard, invitations, jobs, lists, me, notifications, search, tasks, trash

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(lists.router)
api_router.include_router(tasks.router)
api_router.include_router(invitations.router)
api_router.include_router(notifications.router)
api_router.include_router(dashboard.router)
api_router.include_router(trash.router)
api_router.include_router(search.router)
api_router.include_router(jobs.router)
