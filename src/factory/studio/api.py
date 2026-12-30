"""Studio HTTP API (mounted by the panel app): projects, uploads, timeline, render queue, signed media."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError
from starlette.requests import ClientDisconnect

from factory.panel.auth import make_user_token, sign_media, verify_media
from factory.settings import get_settings
from factory.studio import engine, enhance, fast, smart, store
from factory.studio.timeline import ANIMS, ASPECTS, RESOLUTIONS, TRANSITIONS, Timeline, layout, total_length

log = logging.getLogger("factory")
MAX_UPLOAD = 4 * 1024 * 1024 * 1024
_jobs: dict[str, dict[str, Any]] = {}
_render_slot = threading.Semaphore(1)  # one heavy render at a time keeps the machine responsive
_SUBS = {"media", "thumbs", "out"}


def _url(pid: str, sub: str, name: str | None) -> str | None:
    if not name:
        return None
    return f"/studio/media/{pid}/{sub}/{name}?{sign_media(f'studio/{pid}/{sub}/{name}')}"


def _view(p: dict[str, Any]) -> dict[str, Any]:
    pid = p["id"]
    assets = {}
    for k, a in p["assets"].items():
        play = a.get("proxy") and ("thumbs", a["proxy"]) or ("media", a["file"])
        assets[k] = {
            **a,
            "url": _url(pid, *play),
            "src_url": _url(pid, "media", a["file"]),
            "thumb_url": _url(pid, "thumbs", a.get("thumb")),
            "strip_url": _url(pid, "thumbs", a.get("strip")),
        }
    renders = [{**r, "url": _url(pid, "out", r.get("file"))} for r in p.get("renders", [])]
    try:
        tl = Timeline.model_validate(p["timeline"])
        lay, main = layout(tl, store.durations(p))
        total = total_length(tl, store.durations(p))
        size = tl.output.size()
    except ValidationError:
        lay, main, total, size = [], 0.0, 0.0, (1920, 1080)
    return {
        **p,
        "assets": assets,
        "renders": renders[::-1],
        "layout": lay,
        "main_len": main,
        "total": total,
        "size": size,
        "job": _job_view(pid),
    }


def _job_view(pid: str) -> dict[str, Any] | None:
    j = _jobs.get(pid)
    return {k: v for k, v in j.items() if k != "job"} if j else None


class NewProject(BaseModel):
    name: str = ""


class ProjectPatch(BaseModel):
    name: str | None = None
    timeline: dict[str, Any] | None = None


class EnhanceReq(BaseModel):
    scale: float = 2.0


class AiReq(BaseModel):
    brief: str = ""
    target_s: float = 0.0


class ShortsReq(BaseModel):
    asset: str = ""
    n: int = 3
    brief: str = ""


_ai: dict[str, dict[str, Any]] = {}  # pid -> {kind, state, error, notes, project}


def _ai_worker(pid: str, kind: str, fn: Callable[[], Any]) -> None:
    j = _ai[pid]
    try:
        res = fn()
        j.update(state="done", **(res or {}))
    except Exception as e:  # noqa: BLE001
        log.exception("studio %s failed", kind)
        j.update(state="error", error=str(e)[-400:])


class LocalImport(BaseModel):
    paths: list[str]


class AutoReq(BaseModel):
    transition: str = "auto"
    trim_black: bool = True
    cover_s: float = 0.5


def make_router(active_user: Callable[..., Any]) -> APIRouter:
    r = APIRouter()

    def owner_of(user: Any) -> int | None:
        return None if getattr(user, "role", "") == "admin" else user.id

    def need(pid: str, user: Any) -> dict[str, Any]:
        try:
            p = store.load(pid)
        except store.StudioError:
            raise HTTPException(404, "not_found") from None
        if owner_of(user) is not None and p.get("owner") != user.id:
            raise HTTPException(404, "not_found")
        return p

    @r.get("/api/studio/caps")
    def caps(user: Any = Depends(active_user)) -> dict[str, Any]:
        from factory.media.ffmpeg import encoder_ok, resolve

        return {
            **enhance.capabilities(),
            "ffmpeg": resolve()[0],
            "x264": encoder_ok(),
            "transitions": TRANSITIONS,
            "anims": ANIMS,
            "aspects": list(ASPECTS),
            "resolutions": list(RESOLUTIONS),
        }

    @r.get("/api/studio/projects")
    def projects(user: Any = Depends(active_user)) -> dict[str, Any]:
        items = store.list_for(owner_of(user))
        for it in items:
            if it.get("thumb"):
                it["thumb_url"] = _url(it["id"], "thumbs", it["thumb"])
        return {"projects": items}

    @r.post("/api/studio/projects")
    def create(body: NewProject, user: Any = Depends(active_user)) -> dict[str, Any]:
        return _view(store.create(user.id, body.name))

    @r.get("/api/studio/projects/{pid}")
    def get(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        return _view(need(pid, user))

    @r.patch("/api/studio/projects/{pid}")
    def patch(pid: str, body: ProjectPatch, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        if body.name is not None:
            p["name"] = body.name.strip()[:80] or p["name"]
        if body.timeline is not None:
            try:
                tl = Timeline.model_validate(body.timeline)
            except ValidationError as e:
                raise HTTPException(422, str(e.errors()[:3])) from None
            missing = (
                {c.asset for c in tl.clips} | {o.asset for o in tl.overlays} | {a.asset for a in tl.audio}
            )
            if missing - set(p["assets"]):
                raise HTTPException(422, "unknown_asset")
            p["timeline"] = tl.model_dump(by_alias=True)
        store.save(p)
        return _view(p)

    @r.delete("/api/studio/projects/{pid}")
    def delete(pid: str, user: Any = Depends(active_user)) -> dict[str, bool]:
        need(pid, user)
        j = _jobs.get(pid)
        if j and j.get("state") in ("queued", "running"):
            raise HTTPException(409, "rendering")
        store.delete(pid)
        _jobs.pop(pid, None)
        return {"ok": True}

    @r.put("/api/studio/projects/{pid}/assets")
    async def upload(
        pid: str,
        request: Request,
        name: str = Query(..., max_length=200),
        upload: str = Query("", pattern=r"^[A-Za-z0-9]{0,40}$"),
        part: int = Query(0, ge=0, le=10000),
        last: int = 1,
        at: int = Query(-1, ge=-1),
        user: Any = Depends(active_user),
    ) -> dict[str, Any]:
        """Raw file body (no multipart): ?name=original.mp4. Big files come in parts
        (&upload=<id>&part=<n>&last=0|1) because tunnels cap one request at ~100 MB."""
        need(pid, user)
        if not store.kind_of(name):
            raise HTTPException(415, "unsupported_file")
        ext = Path(name).suffix.lower()
        tmp = store.pdir(pid) / "media" / (f"_up_{upload}{ext}" if upload else f"_up_{time.time_ns()}{ext}")
        size = tmp.stat().st_size if (upload and part > 0 and tmp.exists()) else 0
        if upload and part > 0 and not tmp.exists():
            raise HTTPException(409, "upload_part_missing")
        if part > 0 and at >= 0:  # a retried part: cut whatever a broken attempt appended
            if size < at:
                raise HTTPException(409, "upload_part_missing")
            size = at
            os.truncate(tmp, at)
        try:
            with open(tmp, "ab" if size else "wb") as f:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        f.close()
                        tmp.unlink(missing_ok=True)
                        raise HTTPException(413, "too_large")
                    f.write(chunk)
        except ClientDisconnect:  # phone/tunnel dropped mid-part: the browser re-sends it with &at=
            log.info("studio upload %s part %s interrupted", upload or "-", part)
            raise HTTPException(400, "interrupted") from None
        if upload and not last:
            return {"ok": True, "received": size}
        if size < 100:
            tmp.unlink(missing_ok=True)
            raise HTTPException(422, "empty")
        p = store.load(pid)  # re-read: parallel uploads each add their own asset
        try:
            # probing + thumbnails run in a worker thread: the event loop keeps serving other uploads
            a = await asyncio.to_thread(store.add_asset, p, tmp, name)
        except store.StudioError as e:
            tmp.unlink(missing_ok=True)
            raise HTTPException(422, str(e)) from None
        if upload:
            a["upload"] = upload  # lets the browser find it if the tunnel dropped this response
        with store._lock:
            fresh = store.load(pid)
            fresh["assets"][a["id"]] = a
            store.save(fresh)
        if a.get("needs_proxy"):
            threading.Thread(target=_proxy, args=(pid, a["id"]), daemon=True).start()
        return {"asset": _view(fresh)["assets"][a["id"]]}

    @r.get("/api/studio/fastlink")
    def fastlink(
        pid: str = Query("", pattern=r"^[a-f0-9]{0,20}$"), user: Any = Depends(active_user)
    ) -> dict[str, Any]:
        """Same Studio straight from the notebook (no tunnel): Wi-Fi address for a phone, localhost for the
        notebook's own browser. The token logs this user in there for 12 h."""
        port = get_settings().panel_port
        q = f"/studio?kxt={make_user_token(user.id)}" + (f"&p={pid}" if pid else "")
        ip = fast.lan_ip()
        return {"lan": f"http://{ip}:{port}{q}" if ip else None, "local": f"http://127.0.0.1:{port}{q}",
                "ip": ip, "local_files": getattr(user, "role", "") == "admin"}  # fmt: skip

    @r.get("/api/studio/local-files")
    def local_files(
        dir: str = Query("", max_length=1000), user: Any = Depends(active_user)
    ) -> dict[str, Any]:
        if getattr(user, "role", "") != "admin":  # the notebook's disk is the owner's only
            raise HTTPException(403, "admin_only")
        try:
            return fast.listing(dir)
        except (store.StudioError, OSError) as e:
            raise HTTPException(422, str(e)) from None

    @r.post("/api/studio/projects/{pid}/import-local")
    async def import_local(pid: str, body: LocalImport, user: Any = Depends(active_user)) -> dict[str, Any]:
        if getattr(user, "role", "") != "admin":
            raise HTTPException(403, "admin_only")
        need(pid, user)
        if not body.paths or len(body.paths) > 300:
            raise HTTPException(422, "paths")
        assets, errors = await asyncio.to_thread(fast.import_files, pid, body.paths)
        for a in assets:
            if a.get("needs_proxy"):
                threading.Thread(target=_proxy, args=(pid, a["id"]), daemon=True).start()
        v = _view(store.load(pid))
        return {"assets": [v["assets"][a["id"]] for a in assets], "errors": errors}

    @r.delete("/api/studio/projects/{pid}/assets/{aid}")
    def delete_asset(pid: str, aid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        a = p["assets"].pop(aid, None)
        if not a:
            raise HTTPException(404, "not_found")
        tl = p["timeline"]
        tl["clips"] = [c for c in tl["clips"] if c["asset"] != aid]
        tl["overlays"] = [o for o in tl["overlays"] if o["asset"] != aid]
        tl["audio"] = [x for x in tl["audio"] if x["asset"] != aid]
        d = store.pdir(pid)
        for f in [
            d / "media" / a["file"],
            *(d / "thumbs" / a[k] for k in ("thumb", "strip", "proxy") if a.get(k)),
        ]:
            f.unlink(missing_ok=True)
        store.save(p)
        return _view(p)

    @r.post("/api/studio/projects/{pid}/assets/{aid}/enhance")
    def enhance_asset(
        pid: str, aid: str, body: EnhanceReq, user: Any = Depends(active_user)
    ) -> dict[str, Any]:
        """Image -> sharper, bigger copy (Real-ESRGAN when installed, else Pillow) as a new asset."""
        p = need(pid, user)
        a = p["assets"].get(aid)
        if not a or a["kind"] != "image":
            raise HTTPException(422, "image_only")
        scale = max(1.0, min(body.scale, 4.0))
        src = store.pdir(pid) / "media" / a["file"]
        ext = ".png" if a.get("alpha") else ".jpg"
        tmp = store.pdir(pid) / "media" / f"_enh_{time.time_ns()}{ext}"
        info = enhance.enhance_image(src, tmp, scale=scale, ai=True, sharpen=0.5)
        stem = Path(a["name"]).stem
        new = store.add_asset(p, tmp, f"{stem}_HD{ext}")
        new["enhanced"] = info["method"]
        store.save(p)
        return {"asset": _view(p)["assets"][new["id"]], "method": info["method"]}

    @r.post("/api/studio/projects/{pid}/auto")
    def auto(pid: str, body: AutoReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        if body.transition not in (*TRANSITIONS, "auto"):
            raise HTTPException(422, "transition")
        p["timeline"] = Timeline.model_validate(
            smart.auto_arrange(
                p, transition=body.transition, trim_black=body.trim_black, cover_s=body.cover_s
            )
        ).model_dump(by_alias=True)
        store.save(p)
        return _view(p)

    # ---- AI montage (claude -p plans the edit) and long video -> Shorts --------------------------
    def start_ai(pid: str, kind: str, fn: Callable[[], Any]) -> dict[str, Any]:
        j = _ai.get(pid)
        if j and j.get("state") == "running":
            raise HTTPException(409, "ai_busy")
        _ai[pid] = {"kind": kind, "state": "running", "error": None, "started": time.time()}
        threading.Thread(target=_ai_worker, args=(pid, kind, fn), daemon=True).start()
        return {"ai": _ai[pid]}

    @r.post("/api/studio/projects/{pid}/ai")
    def ai_start(pid: str, body: AiReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        from factory.studio import ai_edit

        p = need(pid, user)
        if not any(a["kind"] == "video" for a in p["assets"].values()):
            raise HTTPException(422, "no_video")
        target = max(0.0, min(body.target_s, 3600.0))

        def fn() -> dict[str, Any]:
            res = ai_edit.run(pid, body.brief.strip()[:1000], target)
            return {"notes": res.get("ai_notes", [])}

        return start_ai(pid, "montage", fn)

    @r.get("/api/studio/projects/{pid}/ai")
    def ai_status(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        out: dict[str, Any] = {
            "ai": _ai.get(pid),
            "notes": p.get("ai_notes", []),
            "can_undo": bool(p.get("ai_prev")),
        }
        if out["ai"] and out["ai"]["state"] == "done" and out["ai"]["kind"] == "montage":
            out["project"] = _view(p)
        return out

    @r.post("/api/studio/projects/{pid}/ai/undo")
    def ai_undo(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        from factory.studio import ai_edit

        need(pid, user)
        try:
            return _view(ai_edit.undo(pid))
        except store.StudioError:
            raise HTTPException(409, "nothing_to_undo") from None

    @r.post("/api/studio/projects/{pid}/shorts")
    def shorts_start(pid: str, body: ShortsReq, user: Any = Depends(active_user)) -> dict[str, Any]:
        from factory.content import repurpose

        p = need(pid, user)
        vids = [a for a in p["assets"].values() if a["kind"] == "video"]
        a = p["assets"].get(body.asset) or max(vids, key=lambda a: a.get("dur") or 0, default=None)
        if not a or a["kind"] != "video":
            raise HTTPException(422, "no_video")
        if (a.get("dur") or 0) < repurpose.MIN_S + 5:
            raise HTTPException(422, "too_short")
        n = max(1, min(body.n, 6))
        src = store.pdir(pid) / "media" / a["file"]
        out_dir = store.pdir(pid) / "cache" / f"shorts_{a['id']}"
        owner = p.get("owner") or user.id

        def fn() -> dict[str, Any]:
            shorts = repurpose.make_shorts(src, out_dir, n=n, brief=body.brief.strip()[:500])
            q = repurpose.to_studio(owner, Path(a["name"]).stem, out_dir, shorts)
            return {"project_id": q["id"], "shorts": q["shorts"]}

        return start_ai(pid, "shorts", fn)

    @r.post("/api/studio/projects/{pid}/render")
    def render(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        j = _jobs.get(pid)
        if j and j.get("state") in ("queued", "running"):
            raise HTTPException(409, "already_rendering")
        if not p["timeline"]["clips"]:
            raise HTTPException(422, "empty_timeline")
        job = engine.Job()
        _jobs[pid] = {
            "state": "queued",
            "progress": 0.0,
            "phase": "Navbatda",
            "error": None,
            "job": job,
            "started": time.time(),
        }
        threading.Thread(target=_render_worker, args=(pid, job), daemon=True).start()
        return {"job": _job_view(pid)}

    @r.get("/api/studio/projects/{pid}/job")
    def job_status(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        out: dict[str, Any] = {"job": _job_view(pid)}
        if out["job"] and out["job"]["state"] == "done":
            out["renders"] = _view(p)["renders"]
        return out

    @r.post("/api/studio/projects/{pid}/cancel")
    def cancel(pid: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        need(pid, user)
        j = _jobs.get(pid)
        if j and j.get("state") in ("queued", "running"):
            j["job"].cancel()
            j["state"], j["phase"] = "cancelled", "Bekor qilindi"
        return {"job": _job_view(pid)}

    @r.delete("/api/studio/projects/{pid}/renders/{name}")
    def delete_render(pid: str, name: str, user: Any = Depends(active_user)) -> dict[str, Any]:
        p = need(pid, user)
        p["renders"] = [x for x in p.get("renders", []) if x.get("file") != name]
        (store.pdir(pid) / "out" / Path(name).name).unlink(missing_ok=True)
        store.save(p)
        return _view(p)

    @r.get("/studio/media/{pid}/{sub}/{name}")
    def media(
        pid: str, sub: str, name: str, exp: int = Query(...), sig: str = Query(...), dl: int = 0
    ) -> FileResponse:
        if sub not in _SUBS or not re.fullmatch(r"[\w.\-]+", name):
            raise HTTPException(404, "not_found")
        if not verify_media(f"studio/{pid}/{sub}/{name}", exp, sig):
            raise HTTPException(403, "expired")
        try:
            f = store.pdir(pid) / sub / name
        except store.StudioError:
            raise HTTPException(404, "not_found") from None
        if not f.exists():
            raise HTTPException(404, "not_found")
        return FileResponse(f, filename=name if dl else None)

    return r


def _proxy(pid: str, aid: str) -> None:
    try:
        p = store.load(pid)
        a = p["assets"].get(aid)
        if not a:
            return
        store.make_proxy(pid, a)
        p = store.load(pid)
        if aid in p["assets"]:
            p["assets"][aid]["proxy"] = a["proxy"]
            store.save(p)
    except Exception:  # noqa: BLE001
        log.exception("studio proxy failed")


def _render_worker(pid: str, job: engine.Job) -> None:
    j = _jobs[pid]

    def progress(pct: float, phase: str) -> None:
        if j["state"] != "cancelled":
            j.update(progress=round(min(pct, 100.0), 1), phase=phase)

    with _render_slot:
        if job.cancelled:
            return
        j.update(state="running", phase="Boshlanmoqda", started=time.time())
        try:
            p = store.load(pid)
            n = len(p.get("renders", [])) + 1
            W, H = Timeline.model_validate(p["timeline"]).output.size()
            name = f"kadrix_{n:02d}_{W}x{H}.mp4"
            dst = store.pdir(pid) / "out" / name
            res = engine.render(p, dst, progress, job)
            p = store.load(pid)
            p.setdefault("renders", []).append({**res, "n": n, "at": time.time()})
            store.save(p)
            engine.prune_cache(pid)
            j.update(state="done", progress=100.0, phase="Tayyor", result=res)
        except engine.Cancelled:
            j.update(state="cancelled", phase="Bekor qilindi")
        except Exception as e:  # noqa: BLE001
            log.exception("studio render failed")
            j.update(state="error", error=str(e)[-600:], phase="Xato")
