"""Límite de tamaño del cuerpo de las peticiones HTTP.

Sin límite, una sola petición (p. ej. un CSV de varios GB) agota la memoria del
servidor. Se comprueba ``Content-Length`` y también lo realmente recibido, porque
una petición *chunked* no lo declara.
"""
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

_DETAIL = "Archivo o petición demasiado grande"


class BodySizeLimitMiddleware:
    def __init__(self, app, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or int(length) > self.max_bytes:
            return await JSONResponse({"detail": _DETAIL}, status_code=413)(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(413, _DETAIL)
            return message

        await self.app(scope, limited_receive, send)
