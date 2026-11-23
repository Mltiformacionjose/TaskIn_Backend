"""Gestión centralizada de errores de la API (ADR-0009).

Todas las respuestas de error tienen la misma forma:

    {"error": {"code": "...", "message": "...", "fields": [...]}}

``message`` es apto para mostrarse al usuario y nunca incluye detalles
técnicos. ``fields`` nombra los campos del formulario afectados (puede ir
vacío).
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class DatabaseConnectionError(RuntimeError):
    """Error controlado al establecer o verificar la conexión con PostgreSQL.

    El mensaje es apto para mostrarse sin revelar la URL de conexión ni
    credenciales. La causa original queda encadenada para su depuración.
    """

    def __init__(
        self,
        message: str = "No se pudo establecer conexión con la base de datos.",
    ) -> None:
        super().__init__(message)


class ApiError(Exception):
    """Error de negocio o de acceso que se devuelve al cliente tal cual."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields or []


# Errores de FastAPI/Starlette sin ApiError (ruta inexistente, método no
# permitido...): código y mensaje genéricos según el estado HTTP.
_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "La solicitud no es válida."),
    401: ("not_authenticated", "Inicia sesión para continuar."),
    403: ("forbidden", "No tienes permiso para hacer esto."),
    404: ("not_found", "No se ha encontrado lo que buscas."),
    405: ("method_not_allowed", "Operación no permitida."),
    409: ("conflict", "La operación entra en conflicto con el estado actual."),
    415: ("unsupported_media_type", "El cuerpo de la solicitud debe ser JSON."),
    429: ("too_many_requests", "Demasiados intentos. Espera un momento y vuelve a probar."),
}
_DEFAULT_ERROR = ("error", "Ha ocurrido un error. Inténtalo de nuevo.")
_INTERNAL_ERROR = ("internal_error", "Ha ocurrido un error inesperado. Inténtalo de nuevo.")
VALIDATION_MESSAGE = "Revisa los datos marcados."


def error_body(code: str, message: str, fields: list[str] | None = None) -> dict:
    return {"error": {"code": code, "message": message, "fields": fields or []}}


def error_response(
    status_code: int, code: str, message: str, fields: list[str] | None = None
) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_body(code, message, fields))


def _validation_fields(exc: RequestValidationError) -> list[str]:
    """Nombres de campo de los errores de Pydantic, sin repetir y en orden.

    ``loc`` es por ejemplo ("body", "email"); se toma el último elemento que
    sea un nombre (no un índice de lista). «body» solo, sin campo, se omite.
    """
    fields: list[str] = []
    for error in exc.errors():
        names = [part for part in error.get("loc", ()) if isinstance(part, str)]
        name = names[-1] if names else None
        if name and name not in ("body", "query", "path") and name not in fields:
            fields.append(name)
    return fields


async def _api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message, exc.fields)


async def _validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(422, "validation_error", VALIDATION_MESSAGE, _validation_fields(exc))


async def _http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, message = _HTTP_ERRORS.get(exc.status_code, _DEFAULT_ERROR)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(code, message),
        headers=getattr(exc, "headers", None),
    )


async def _unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Error no controlado", exc_info=exc)
    return error_response(500, *_INTERNAL_ERROR)


def register_exception_handlers(app: FastAPI) -> None:
    """Hace que todos los errores de la aplicación usen el formato único."""
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(Exception, _unexpected_error_handler)
