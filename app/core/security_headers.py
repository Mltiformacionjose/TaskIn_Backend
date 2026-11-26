"""Cabeceras de seguridad en todas las respuestas (mejora 5, 2026-11-26).

La API solo devuelve JSON: no carga scripts, estilos ni marcos. Por eso su
CSP lo prohíbe todo (`default-src 'none'`). La documentación interactiva
(/docs, /redoc) carga Swagger UI desde un CDN y no lleva CSP, solo el resto.
HSTS se añadirá al desplegar con HTTPS (AT-07).
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

COMMON = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
API_ONLY = {
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, api_prefix: str) -> None:
        self.app = app
        self.api_prefix = api_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        extra = {**COMMON, **(API_ONLY if scope["path"].startswith(self.api_prefix) else {})}

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for key, value in extra.items():
                    headers.setdefault(key, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)
