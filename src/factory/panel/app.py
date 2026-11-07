"""Web panel + Telegram Mini App backend (FastAPI)."""

import json
import logging
import threading
import traceback
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlmodel import select

from factory import budget
from factory.channel_config import ChannelConfig, config_path, load_config, save_config
from factory.db import PublishSlot, session
from factory.panel.auth import check_request, sign_media, verify_media
from factory.settings import get_settings
from factory.timeutil import fmt_local, utcnow

log = logging.getLogger("factory")
STATIC = Path(__file__).parent / "static"
MEDIA_FILES = {"final.mp4", "thumbnail.jpg", "thumbnail_B.jpg", "thumbnail_C.jpg"}

app = FastAPI(title="YouTube AI Factory", docs_url=None, redoc_url=None)
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


def auth(
    x_telegram_init_data: str | None = Header(default=None),
    x_panel_key: str | None = Header(default=None),
) -> str:
    who = check_request(x_telegram_init_data, x_panel_key)
    if not who:
        raise HTTPException(401, "Ruxsat yo'q")
    return who


# ---------------------------------------------------------------- helpers
def _channel_ids() -> list[str]:
    d = get_settings().config_dir
    return sorted(p.stem for p in d.glob("*.yaml") if not p.stem.startswith("_"))


def _slot_dict(x: PublishSlot, tz: str = "Asia/Tashkent") -> dict[str, Any]:
    return {
        "id": x.id,
        "channel_id": x.channel_id,
        "format": x.format,
        "status": x.status,
        "step": x.step,
        "approval": x.approval,
        "title": x.title or _working_title(x.id),
        "publish_at": fmt_local(x.publish_at, tz),
        "video_id": x.video_id,
        "error": x.error[:300],
        "has_video": (get_settings().production_dir / x.id / "final.mp4").exists(),
    }


def _working_title(slot_id: str) -> str:
    d = get_settings().production_dir / slot_id
    try:
        return json.loads((d / "package.json").read_text("utf-8"))["metadata"]["title"]
    except (OSError, KeyError, ValueError):
        pass
    try:
        ideas = json.loads((d / "idea.json").read_text("utf-8"))
        return ideas["ideas"][ideas["best"]]["title"]
    except (OSError, KeyError, ValueError):
        return ""


def _start_job(name: str, fn, *args) -> str:
    with _jobs_lock:
        if any(j["name"] == name and j["state"] == "running" for j in _jobs.values()):
            raise HTTPException(409, "Bu ish allaqachon bajarilmoqda")
        jid = f"{name}:{utcnow().strftime('%H%M%S%f')}"
        _jobs[jid] = {"name": name, "state": "running", "error": ""}

    def run() -> None:
        try:
            fn(*args)
            _jobs[jid]["state"] = "done"
        except Exception as e:  # noqa: BLE001
            log.error("panel job %s: %s", name, traceback.format_exc())
            _jobs[jid].update(state="failed", error=f"{type(e).__name__}: {str(e)[:300]}")

    threading.Thread(target=run, daemon=True).start()
    return jid


# ---------------------------------------------------------------- pages
@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC / "index.html").read_text("utf-8")


# ---------------------------------------------------------------- api
@app.get("/api/me")
def me(who: str = Depends(auth)) -> dict[str, Any]:
    s = get_settings()
    return {"user": who, "dry_run": s.dry_run, "youtube_upload": s.youtube_upload, "llm_mode": s.llm_mode}


def _next_slot(slots: list[PublishSlot], tz: str) -> dict[str, Any] | None:
    up = sorted(
        (x for x in slots if x.publish_at > utcnow() and x.status != "skipped"), key=lambda x: x.publish_at
    )
    return _slot_dict(up[0], tz) if up else None


@app.get("/api/channels")
def channels(_: str = Depends(auth)) -> list[dict[str, Any]]:
    from factory.channels import channel_stats, list_channels

    connected = {c.id: c for c in list_channels()}
    out = []
    now = utcnow()
    for cid in _channel_ids():
        cfg = load_config(cid)
        with session() as s:
            slots = list(
                s.exec(
                    select(PublishSlot).where(
                        PublishSlot.channel_id == cid,
                        PublishSlot.publish_at > now - timedelta(days=1),
                        PublishSlot.publish_at < now + timedelta(days=14),
                    )
                )
            )
        counts: dict[str, int] = {}
        for x in slots:
            counts[x.status] = counts.get(x.status, 0) + 1
        out.append(
            {
                "id": cid,
                "name": cfg.name or cid,
                "connected": cid in connected,
                "youtube_channel_id": connected[cid].youtube_channel_id if cid in connected else "",
                "counts": counts,
                "review": counts.get("review", 0),
                "active": cfg.active,
                "handle": cfg.handle,
                "avatar_url": cfg.avatar_url,
                "stats": channel_stats(cid) if cid in connected else None,
                "next": _next_slot(slots, cfg.schedule.timezone),
                "spent": round(budget.month_spent(cid), 2),
                "cap": cfg.budget.monthly_cap_usd,
                "visual_mode": cfg.visual_mode,
                "approval": cfg.schedule.approval,
            }
        )
    return out


@app.get("/api/channels/{cid}")
def channel(cid: str, days: int = 14, _: str = Depends(auth)) -> dict[str, Any]:
    if not config_path(cid).exists():
        raise HTTPException(404, "Kanal topilmadi")
    from factory.schedule.slots import upcoming

    cfg = load_config(cid)
    return {
        "config": cfg.model_dump(),
        "slots": [_slot_dict(x, cfg.schedule.timezone) for x in upcoming(cid, days)],
    }


class ConfigPatch(BaseModel):
    data: dict[str, Any]


@app.put("/api/channels/{cid}/config")
def update_config(cid: str, patch: ConfigPatch, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.schedule.slots import regenerate

    cur = load_config(cid).model_dump()
    allowed = {
        "name",
        "language",
        "niche",
        "style",
        "audience",
        "short_target_s",
        "long_target_s",
        "competitors",
        "schedule",
        "budget",
        "visual_mode",
        "voice",
    }
    for k, v in patch.data.items():
        if k in allowed:
            cur[k] = v
    try:
        cfg = ChannelConfig.model_validate(cur)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"Noto'g'ri sozlama: {e}") from None
    save_config(cfg)
    return {"ok": True, "regen": regenerate(cid)}


@app.get("/api/slots/{sid}")
def slot(sid: str, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.pipeline import get_slot

    try:
        x = get_slot(sid)
    except KeyError:
        raise HTTPException(404, "Slot topilmadi") from None
    d = get_settings().production_dir / sid
    out = _slot_dict(x)

    def rd(name: str) -> Any:
        p = d / name
        if not p.exists():
            return None
        return p.read_text("utf-8") if name.endswith(".md") else json.loads(p.read_text("utf-8"))

    out["script_md"] = rd("script.md")
    pkg = rd("package.json")
    out["metadata"] = pkg["metadata"] if pkg else None
    out["qa"] = rd("qa.json")
    out["media"] = {
        f: f"/media/{sid}/{f}?{sign_media(f'{sid}/{f}')}" for f in MEDIA_FILES if (d / f).exists()
    }
    return out


class Decision(BaseModel):
    decision: str  # approved | regenerate | skipped


@app.post("/api/slots/{sid}/decision")
def decide(sid: str, body: Decision, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.orchestrator import advance
    from factory.publish.approval import apply_decision

    if body.decision not in ("approved", "regenerate", "skipped"):
        raise HTTPException(422, "decision: approved | regenerate | skipped")
    apply_decision(sid, body.decision)
    job = _start_job(f"advance:{sid}", advance, sid) if body.decision == "approved" else None
    return {"ok": True, "job": job}


@app.post("/api/slots/{sid}/produce")
def produce(sid: str, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.orchestrator import produce as do_produce
    from factory.pipeline import get_slot

    def run() -> None:
        s = get_slot(sid)
        do_produce(s)

    return {"job": _start_job(f"produce:{sid}", run)}


@app.post("/api/channels/{cid}/audit")
def audit(cid: str, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.analysis.audit import run_audit

    return {"job": _start_job(f"audit:{cid}", run_audit, cid)}


@app.get("/api/channels/{cid}/reports")
def reports(cid: str, _: str = Depends(auth)) -> list[dict[str, str]]:
    d = get_settings().reports_dir / cid
    files = sorted(d.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True) if d.exists() else []
    return [{"name": p.name} for p in files[:50]]


@app.get("/api/channels/{cid}/reports/{name}")
def report(cid: str, name: str, _: str = Depends(auth)) -> dict[str, str]:
    p = get_settings().reports_dir / cid / Path(name).name
    if p.suffix != ".md" or not p.exists():
        raise HTTPException(404, "Topilmadi")
    return {"name": p.name, "text": p.read_text("utf-8")}


@app.get("/api/jobs")
def jobs(_: str = Depends(auth)) -> dict[str, Any]:
    return dict(list(_jobs.items())[-20:])


@app.get("/media/{sid}/{name}")
def media(sid: str, name: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    if name not in MEDIA_FILES or not verify_media(f"{sid}/{name}", exp, sig):
        raise HTTPException(403, "Havola eskirgan")
    p = get_settings().production_dir / Path(sid).name / name
    if not p.exists():
        raise HTTPException(404, "Fayl yo'q")
    return FileResponse(p)


# ---------------------------------------------------------------- channel management
class OAuthStart(BaseModel):
    reconnect_id: str | None = None


@app.post("/api/oauth/start")
def oauth_start(body: OAuthStart, _: str = Depends(auth)) -> dict[str, str]:
    from factory.channels import ChannelError, start_web_oauth

    try:
        return {"url": start_web_oauth(body.reconnect_id)}
    except ChannelError as e:
        raise HTTPException(400, str(e)) from None


class OAuthFinish(BaseModel):
    url: str


@app.post("/api/oauth/finish")
def oauth_finish(body: OAuthFinish, _: str = Depends(auth)) -> dict[str, str]:
    from factory.channels import ChannelError, complete_from_url

    try:
        ch = complete_from_url(body.url)
    except ChannelError as e:
        raise HTTPException(400, str(e)) from None
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Ulanmadi: {type(e).__name__}") from None
    return {"id": ch.id, "title": ch.title}


@app.get("/oauth/callback", response_class=HTMLResponse)
def oauth_callback(code: str = "", state: str = "", error: str = "") -> str:
    """Google redirects here (works when consent happened on this computer)."""
    from factory.channels import ChannelError, complete_web_oauth, oauth_error_text

    if error:
        return _result_page(False, oauth_error_text(error))
    try:
        ch = complete_web_oauth(code, state)
    except ChannelError as e:
        return _result_page(False, str(e))
    except Exception as e:  # noqa: BLE001
        log.error("oauth callback: %s", traceback.format_exc())
        return _result_page(False, f"Ulanmadi: {type(e).__name__}")
    return _result_page(True, f"{ch.title} ulandi. Panelga qayting.")


def _result_page(ok: bool, msg: str) -> str:
    from html import escape

    color = "#3ddc97" if ok else "#ff6b6b"
    return (
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Kanal ulash</title><body style='margin:0;min-height:100vh;display:grid;place-items:center;"
        "background:#0b0d12;color:#eef1f6;font:16px system-ui'><div style='max-width:420px;padding:24px;"
        f"text-align:center'><div style='font-size:20px;font-weight:700;color:{color}'>"
        f"{'Ulandi' if ok else 'Ulanmadi'}</div><p>{escape(msg)}</p></div></body>"
    )


class Active(BaseModel):
    active: bool


@app.post("/api/channels/{cid}/active")
def channel_active(cid: str, body: Active, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.channels import set_active
    from factory.schedule.slots import regenerate

    if not config_path(cid).exists():
        raise HTTPException(404, "Kanal topilmadi")
    set_active(cid, body.active)
    return {"ok": True, "regen": regenerate(cid) if body.active else None}


@app.delete("/api/channels/{cid}")
def channel_delete(cid: str, _: str = Depends(auth)) -> dict[str, Any]:
    from factory.channels import delete_channel

    if not config_path(cid).exists():
        raise HTTPException(404, "Kanal topilmadi")
    return delete_channel(cid)
