"""Protección CSRF (AT-04): comprobación de Origin y de cuerpo JSON.

La cookie de sesión ya es SameSite=Lax. Además, toda petición que cambia
datos (POST, PUT, PATCH, DELETE) debe:

- traer la cabecera ``Origin`` igual a FRONTEND_ORIGIN; si falta, se acepta
  un ``Referer`` de ese origen; si no hay ninguna de las dos o no coincide,
  se responde 403 ``forbidden_origin``;
- si trae cuerpo, declararlo como ``application/json``; si no, 415.

Un formulario HTML de otro sitio no puede cumplir ninguna de las dos cosas.
GET, HEAD y OPTIONS no se comprueban: no cambian datos.
"""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import error_response

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _origin_of(url: str) -> str:
    """«http://localhost:3000/login?x» → «http://localhost:3000»."""
    scheme, sep, rest = url.partition("://")
    if not sep:
        return ""
    return f"{scheme}://{rest.split('/', 1)[0]}".lower()


def _has_body(headers: Headers) -> bool:
    length = headers.get("content-length")
    if length is not None:
        return length.strip() not in ("", "0")
    return "transfer-encoding" in headers


class CSRFMiddleware:
    def __init__(self, app: ASGIApp, allowed_origin: str, extra_origins: tuple[str, ...] = ()) -> None:
        """``extra_origins``: orígenes añadidos solo en desarrollo (DOCS_ORIGIN)."""
        self.app = app
        self.allowed_origins = frozenset(
            origin.rstrip("/").lower() for origin in (allowed_origin, *extra_origins) if origin
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        origin = headers.get("origin")
        source = origin if origin is not None else headers.get("referer", "")
        if _origin_of(source) not in self.allowed_origins:
            response = error_response(
                403,
                "forbidden_origin",
                "La solicitud no procede de la aplicación de TaskIn.",
            )
            await response(scope, receive, send)
            return

        if _has_body(headers):
            media_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if media_type != "application/json":
                response = error_response(
                    415, "unsupported_media_type", "El cuerpo de la solicitud debe ser JSON."
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
