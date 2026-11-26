"""Punto de entrada de la API de TaskIn.

Todas las rutas cuelgan de /api/v1 (ADR-0009). Capas, de fuera hacia dentro:

1. CORS: solo FRONTEND_ORIGIN, con credenciales (AT-04).
2. CSRF: Origin y cuerpo JSON en las peticiones que cambian datos (AT-04).
3. Manejadores de error: todas las respuestas de error con el formato único.

Todas las respuestas, también los errores, llevan cabeceras de seguridad.
"""

import logging

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.csrf import CSRFMiddleware
from app.core.errors import register_exception_handlers
from app.core.security_headers import SecurityHeadersMiddleware
from app.routers.api import api_router as default_api_router

API_PREFIX = "/api/v1"
ALLOWED_METHODS = ["GET", "POST", "PATCH", "DELETE"]


def configure_logging() -> None:
    """Muestra en la consola los mensajes INFO de la aplicación (logger «app»).

    Uvicorn solo configura sus propios loggers. Entre otras cosas, aquí sale
    el enlace de recuperación de contraseña mientras no haya correo (AT-05).
    """
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.INFO)
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
        app_logger.addHandler(handler)


def create_app(api_router: APIRouter | None = None) -> FastAPI:
    """Crea la aplicación. Las pruebas pueden pasar un router propio."""
    configure_logging()
    application = FastAPI(title="TaskIn API", version="0.1.0")
    register_exception_handlers(application)

    application.include_router(api_router or default_api_router, prefix=API_PREFIX)

    # Starlette ejecuta primero el último middleware añadido: CORS va por
    # fuera para responder a las peticiones previas (OPTIONS) y añadir sus
    # cabeceras también a los 403 de CSRF.
    # DOCS_ORIGIN (solo desarrollo) deja usar «Try it out» de /docs. No hace
    # falta en CORS: /docs y la API comparten origen.
    application.add_middleware(
        CSRFMiddleware,
        allowed_origin=settings.frontend_origin,
        extra_origins=(settings.docs_origin,),
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=ALLOWED_METHODS,
        allow_headers=["Content-Type"],
    )
    # Lo más exterior: así también los 403 de CSRF y las respuestas de CORS
    # llevan las cabeceras de seguridad.
    application.add_middleware(SecurityHeadersMiddleware, api_prefix=API_PREFIX)
    return application


app = create_app()
