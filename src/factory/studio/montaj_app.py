"""Run the vendored Montaj Pro editor (./montaj/app.py, stdlib server on 127.0.0.1) next to the panel and
serve it through the panel at /montaj/ — so it works over the LAN and the cloudflared tunnel, behind the
panel's login (Montaj Pro itself has no auth and stays bound to localhost)."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator

from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from factory.media.montaj_pro import home
from factory.panel.auth import sign_media, verify_media
from factory.users import get_user

COOKIE = "kx_montaj"
_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_PASS_REQ = ("content-type", "range", "if-none-match", "if-modified-since", "accept", "accept-language")
_PASS_RESP = {"content-type", "content-length", "content-range", "accept-ranges", "cache-control",
              "content-disposition", "etag", "last-modified"}  # fmt: skip


def port() -> int:
    return int(os.environ.get("MONTAJ_PORT", "8001"))


def _listening(p: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", p)) == 0


def ensure_running(studio_url: str = "/studio") -> bool:
    """Start Montaj Pro once (if nothing listens on its port). True when it is reachable."""
    global _proc
    with _lock:
        if _listening(port()):
            return True
        app = home() / "app.py"
        if not app.exists():
            return False
        env = {**os.environ, "PORT": str(port()), "KADRIX_STUDIO_URL": studio_url}
        _proc = subprocess.Popen(
            [sys.executable, str(app)],
            cwd=app.parent,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    for _ in range(40):
        if _listening(port()):
            return True
        time.sleep(0.15)
    return False


# ---------------------------------------------------------------- access tokens
def make_token(user_id: int, ttl_s: int) -> str:
    q = dict(x.split("=", 1) for x in sign_media(f"montaj:{user_id}", ttl_s).split("&"))
    return f"{user_id}.{q['exp']}.{q['sig']}"


def check_token(token: str | None) -> bool:
    try:
        uid, exp, sig = (token or "").split(".")
        if not verify_media(f"montaj:{int(uid)}", int(exp), sig):
            return False
        user = get_user(int(uid))
    except (ValueError, KeyError):
        return False
    return user.role == "admin" and user.status == "active"  # Montaj Pro has one shared project list


# ---------------------------------------------------------------- reverse proxy
async def proxy(request: Request, path: str) -> Response:
    if any(c in path for c in "\r\n ") or ".." in path.split("/"):
        return Response("bad path", status_code=400)
    if not _listening(port()) and not await asyncio.to_thread(ensure_running):
        return Response("Montaj Pro ishga tushmadi", status_code=503)
    reader, writer = await asyncio.open_connection("127.0.0.1", port())
    try:
        target = "/" + path + (f"?{request.url.query}" if request.url.query else "")
        body: bytes | None = None
        length = request.headers.get("content-length")
        if request.method in ("POST", "PUT") and length is None:
            body = await request.body()  # rare: no length announced -> buffer
            length = str(len(body))
        lines = [f"{request.method} {target} HTTP/1.1", f"Host: 127.0.0.1:{port()}", "Connection: close"]
        lines += [f"{k}: {request.headers[k]}" for k in _PASS_REQ if k in request.headers]
        if length is not None:
            lines.append(f"Content-Length: {length}")
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
        if body is not None:
            writer.write(body)
        elif length and int(length) > 0:
            async for chunk in request.stream():
                writer.write(chunk)
                await writer.drain()
        await writer.drain()
        head = await reader.readuntil(b"\r\n\r\n")
    except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        writer.close()
        return Response("Montaj Pro javob bermadi", status_code=502)
    status_line, *hdr_lines = head.decode("latin-1").split("\r\n")
    status = int(status_line.split(" ")[1])
    headers = {}
    for ln in hdr_lines:
        if ":" in ln:
            k, v = ln.split(":", 1)
            if k.strip().lower() in _PASS_RESP:
                headers[k.strip()] = v.strip()

    async def stream() -> AsyncIterator[bytes]:
        try:
            while chunk := await reader.read(1 << 16):
                yield chunk
        finally:
            writer.close()

    return StreamingResponse(stream(), status_code=status, headers=headers)
