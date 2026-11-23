"""Punto de entrada de la API de TaskIn.

Todas las rutas cuelgan de /api/v1 (ADR-0009). Capas, de fuera hacia dentro:

1. CORS: solo FRONTEND_ORIGIN, con credenciales (AT-04).
2. CSRF: Origin y cuerpo JSON en las peticiones que cambian datos (AT-04).
3. Manejadores de error: todas las respuestas de error con el formato único.
"""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.csrf import CSRFMiddleware
from app.core.errors import register_exception_handlers
from app.routers.api import api_router as default_api_router

API_PREFIX = "/api/v1"
ALLOWED_METHODS = ["GET", "POST", "PATCH", "DELETE"]


def create_app(api_router: APIRouter | None = None) -> FastAPI:
    """Crea la aplicación. Las pruebas pueden pasar un router propio."""
    application = FastAPI(title="TaskIn API", version="0.1.0")
    register_exception_handlers(application)

    application.include_router(api_router or default_api_router, prefix=API_PREFIX)

    # Starlette ejecuta primero el último middleware añadido: CORS va por
    # fuera para responder a las peticiones previas (OPTIONS) y añadir sus
    # cabeceras también a los 403 de CSRF.
    application.add_middleware(CSRFMiddleware, allowed_origin=settings.frontend_origin)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=ALLOWED_METHODS,
        allow_headers=["Content-Type"],
    )
    return application


app = create_app()
