"""HTTP hardening for the public panel: response headers and bounded request bodies."""

from fastapi import HTTPException, Request
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    # login keys and signed links travel in URLs: never leak them to other sites
    "Referrer-Policy": "same-origin",
    # Telegram Web shows the Mini App in an iframe; nobody else may frame the panel
    "Content-Security-Policy": "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
}


class SecurityHeaders:
    """Plain ASGI middleware: does not buffer uploads or video streams."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def with_headers(msg: Message) -> None:
            if msg["type"] == "http.response.start":
                h = MutableHeaders(scope=msg)
                for k, v in HEADERS.items():
                    h.setdefault(k, v)
            await send(msg)

        await self.app(scope, receive, with_headers)


async def read_body(request: Request, limit: int) -> bytes:
    """Whole body, refused as soon as it passes `limit` (request.body() would buffer any size in RAM)."""
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, "too_large")
    return bytes(buf)
