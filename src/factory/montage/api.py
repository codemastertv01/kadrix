"""HTTP API of the AI Montaj section (/montage page inside the app). Files are uploaded through the Studio
upload endpoint (chunked / Wi-Fi / from the notebook) — an AI Montaj project is a Studio project."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from factory.montage import agent as ag
from factory.studio import store
from factory.studio.api import _url, _view

MAX_THUMB = 12 * 1024 * 1024


class NewReq(BaseModel):
    name: str = ""


class ChatReq(BaseModel):
    text: str


class ActionReq(BaseModel):
    action: str
    t: float | None = None
    text: str | None = None
    variant: int | None = None
    channel: str | None = None
    publish_at: str | None = None
    synthetic: bool = False


def view(p: dict[str, Any]) -> dict[str, Any]:
    pid = p["id"]
    a = ag.agent(p)
    v = _view(p)
    assets = {
        k: {**x, "role": ag.role_of(p, k)} for k, x in v["assets"].items() if not x["name"].startswith("ai_")
    }
    chat = []
    for m in a["chat"]:
        m = dict(m)
        c = m.get("card")
        if c:
            c = dict(c)
            if c.get("type") == "storyboard":
                c["scenes"] = [{**s, "thumb_url": _url(pid, "thumbs", s.get("thumb"))} for s in c["scenes"]]
            if c.get("type") == "video" and c.get("file"):
                c["url"] = _url(pid, "out", c["file"])
            m["card"] = c
        chat.append(m)
    fin = a.get("final")
    th = a.get("thumb")
    return {
        "id": pid,
        "name": p.get("name"),
        "updated": p.get("updated"),
        "assets": assets,
        "agent": {
            **{k: a[k] for k in ("stage", "settings", "brief", "package", "published", "sb_version")},
            "busy": ag.busy(p),
            "chat": chat,
            "has_storyboard": bool(a.get("storyboard")),
            "final": fin and {**fin, "url": _url(pid, "out", fin["file"])},
            "thumb": th and {**th, "url": _url(pid, "thumbs", th["file"])},
        },
    }


def make_router(active_user: Callable[..., Any]) -> APIRouter:
    r = APIRouter()

    def need(pid: str, user: Any) -> dict[str, Any]:
        try:
            p = store.load(pid)
        except store.StudioError:
            raise HTTPException(404, "not_found") from None
        if getattr(user, "role", "") != "admin" and p.get("owner") != user.id:
            raise HTTPException(404, "not_found")
        if not ag.is_agent(p):
            raise HTTPException(404, "not_montage")
        return p

    def guard(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ag.AgentError as e:
            raise HTTPException(409, str(e)) from None
        except store.StudioError as e:
            raise HTTPException(422, str(e)) from None

    @r.get("/api/montage/projects")
    def projects(user: Any = Depends(active_user)) -> dict[str, Any]:
        out = []
        root = store.root()
        if root.exists():
            for d in root.iterdir():
                try:
                    p = store.load(d.name)
                except (store.StudioError, ValueError, OSError):
                    continue
                if not ag.is_agent(p):
                    continue
                if getattr(user, "role", "") != "admin" and p.get("owner") != user.id:
                    continue
                a = ag.agent(p)
                out.append({"id": p["id"], "name": p.get("name"), "updated": p.get("updated", 0),
                            "stage": a["stage"], "busy": bool(ag.busy(p)),
                            "title": (a.get("package") or {}).get("title")})  # fmt: skip
        out.sort(key=lambda x: -(x["updated"] or 0))
        return {"projects": out}

    @r.post("/api/montage/projects")
    def create(body: NewReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        return view(ag.new(user.id, body.name.strip()[:80]))

    @r.get("/api/montage/projects/{pid}")
    def get(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        return view(need(pid, user))

    @r.delete("/api/montage/projects/{pid}")
    def delete(pid: str, user: Any = Depends(active_user)) -> dict[str, bool]:
        p = need(pid, user)
        if ag.busy(p):
            raise HTTPException(409, "busy")
        store.delete(pid)
        return {"ok": True}

    @r.patch("/api/montage/projects/{pid}")
    def rename(pid: str, body: NewReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)

        def f(p: dict[str, Any]) -> None:
            p["name"] = body.name.strip()[:80] or p["name"]

        return view(ag._update(pid, f))

    @r.post("/api/montage/projects/{pid}/chat")
    def chat(pid: str, body: ChatReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)
        started = guard(lambda: ag.message(pid, body.text[:4000]))
        return {"started": started, "project": view(store.load(pid))}

    @r.post("/api/montage/projects/{pid}/action")
    def action(pid: str, body: ActionReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)
        kw = {k: v for k, v in body.model_dump().items() if k != "action" and v is not None}
        if body.action == "publish":
            from factory.users import can_access_channel

            cid = body.channel or ""
            if getattr(user, "role", "") != "admin" and not can_access_channel(user, cid):
                raise HTTPException(403, "channel")
        started = guard(lambda: ag.action(pid, body.action, **kw))
        return {"started": started, "project": view(store.load(pid))}

    @r.put("/api/montage/projects/{pid}/settings")
    def settings(pid: str, body: dict[str, Any], user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)
        return view(ag.set_settings(pid, body))

    @r.put("/api/montage/projects/{pid}/roles")
    def roles(pid: str, body: dict[str, str], user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)
        return view(ag.set_roles(pid, body))

    @r.put("/api/montage/projects/{pid}/package")
    def package(pid: str, body: dict[str, Any], user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)
        return view(ag.set_package(pid, body))

    @r.put("/api/montage/projects/{pid}/thumb")
    async def thumb(pid: str, request: Request, user: Any = Depends(active_user)) -> dict[str, Any]:
        """The owner's own thumbnail: raw image body."""
        need(pid, user)
        tmp = store.pdir(pid) / "cache" / f"_thumb_{time.time_ns()}"
        size = 0
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_THUMB:
                    f.close()
                    tmp.unlink(missing_ok=True)
                    raise HTTPException(413, "too_large")
                f.write(chunk)
        try:
            await asyncio.to_thread(ag.custom_thumb, pid, tmp)
        except Exception as e:  # noqa: BLE001 - not an image
            raise HTTPException(422, f"bad_image: {str(e)[:100]}") from None
        finally:
            tmp.unlink(missing_ok=True)
        return view(store.load(pid))

    return r
