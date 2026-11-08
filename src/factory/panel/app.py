"""Web panel + Telegram Mini App backend (FastAPI). Multi-user: clients see only their channels."""

import json
import logging
import re
import threading
import traceback
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlmodel import func, select

from factory import budget
from factory.channel_config import ChannelConfig, config_path, load_config, save_config
from factory.db import Channel, PublishSlot, User, kv_get, session
from factory.panel.auth import resolve_user, sign_media, verify_media
from factory.settings import get_settings
from factory.timeutil import fmt_local, utcnow
from factory.users import (
    AccessDenied,
    LimitReached,
    can_access_channel,
    check_can_add_channel,
    get_plan,
    list_plans,
    list_users,
    save_plan,
    set_platform_setting,
    update_user,
    user_ids_for_broadcast,
    videos_this_month,
)

log = logging.getLogger("factory")
STATIC = Path(__file__).parent / "static"
MEDIA_FILES = {"final.mp4", "thumbnail.jpg", "thumbnail_B.jpg", "thumbnail_C.jpg"}

app = FastAPI(title="Kadrix", docs_url=None, redoc_url=None)
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


# ---------------------------------------------------------------- auth
def current_user(
    x_telegram_init_data: str | None = Header(default=None),
    x_panel_key: str | None = Header(default=None),
) -> User:
    user = resolve_user(x_telegram_init_data, x_panel_key)
    if not user:
        raise HTTPException(401, "no_access")
    return user


def active_user(user: User = Depends(current_user)) -> User:
    if user.status != "active":
        raise HTTPException(403, f"user_{user.status}")
    return user


def admin_user(user: User = Depends(active_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin_only")
    return user


def _channel_ids(user: User) -> list[str]:
    d = get_settings().config_dir
    all_ids = sorted(p.stem for p in d.glob("*.yaml") if not p.stem.startswith("_"))
    return [c for c in all_ids if can_access_channel(user, c)] if user.role != "admin" else all_ids


def _need_channel(user: User, cid: str) -> ChannelConfig:
    if not config_path(cid).exists() or (user.role != "admin" and not can_access_channel(user, cid)):
        raise HTTPException(404, "not_found")
    return load_config(cid)


def _need_slot(user: User, sid: str) -> PublishSlot:
    from factory.pipeline import get_slot

    try:
        x = get_slot(sid)
    except KeyError:
        raise HTTPException(404, "not_found") from None
    _need_channel(user, x.channel_id)
    return x


# ---------------------------------------------------------------- helpers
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
        "publish_iso": x.publish_at.isoformat() + "Z",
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
            raise HTTPException(409, "already_running")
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


def _user_dict(u: User) -> dict[str, Any]:
    plan = get_plan(u.plan_id)
    with session() as s:
        n_ch = s.exec(select(func.count()).select_from(Channel).where(Channel.owner_id == u.id)).one()
    return {
        "id": u.id,
        "telegram_id": u.telegram_id,
        "first_name": u.first_name,
        "username": u.username,
        "language": u.language,
        "role": u.role,
        "status": u.status,
        "plan_id": u.plan_id,
        "plan": plan.model_dump(),
        "google_email": u.google_email,
        "note": u.note,
        "channels": n_ch,
        "videos_month": videos_this_month(u.id) if u.id else 0,
        "created_at": fmt_local(u.created_at),
        "last_seen_at": fmt_local(u.last_seen_at),
    }


# ---------------------------------------------------------------- pages
SITE_LANGS = ("uz", "ru", "en")


def _site_lang(lang: str | None, cookie: str | None, accept: str | None) -> str:
    for cand in (lang, cookie):
        if cand in SITE_LANGS:
            return cand
    for part in (accept or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in SITE_LANGS:
            return code
        if code in ("kk", "ky", "tg", "be", "uk"):
            return "ru"
    return "uz"


def _bot_url() -> str:
    """Bot link from kv (set at panel startup); never calls Telegram during a page request."""
    name = kv_get("bot_username")
    return f"https://t.me/{name}" if name else "/app"


WEEK = {
    "uz": ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"],
    "ru": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
}


def _plans_html(lang: str) -> str:
    import html as h

    from factory.i18n import t
    from factory.users import list_plans

    check = '<svg class="i"><use href="#i-check"/></svg>'
    plans = list_plans(include_inactive=False)
    bot, cta = h.escape(_bot_url()), h.escape(t("lp_cta", lang))
    out = []
    for i, p in enumerate(plans):
        if p.price_uzs <= 0 and p.price_usd <= 0:
            price = ("$0" if lang == "en" else "0 " + ("so'm" if lang == "uz" else "сум")) + (
                f"<small>{h.escape(t('lp_free', lang))}</small>"
            )
            alt = ""
        elif lang == "en" and p.price_usd > 0:
            price = f"${p.price_usd:g}<small>{h.escape(t('lp_per_month', lang))}</small>"
            alt = f"{p.price_uzs:,.0f} UZS".replace(",", " ") if p.price_uzs else ""
        else:
            cur = "so'm" if lang == "uz" else "сум"
            price = (
                f"{p.price_uzs:,.0f}".replace(",", " ")
                + f" {cur}<small>{h.escape(t('lp_per_month', lang))}</small>"
            )
            alt = f"${p.price_usd:g}" if p.price_usd else ""
        ch = t("lp_pl_channel1", lang) if p.max_channels == 1 else t("lp_pl_channels", lang, n=p.max_channels)
        items = [ch, t("lp_pl_videos", lang, n=p.max_videos_month), t("lp_pl_free_mode", lang)]
        if p.allow_veo:
            items.append(t("lp_pl_veo", lang))
        feat = " feat" if len(plans) >= 3 and i == 1 else ""
        out.append(
            f'<div class="plan rv{feat}"><h3>{h.escape(p.name)}</h3><div class="price num">{price}</div>'
            + (f'<div class="alt num">{h.escape(alt)}</div>' if alt else "")
            + "<ul>"
            + "".join(f"<li>{check}{h.escape(x)}</li>" for x in items)
            + "</ul>"
            + f'<a class="btn{" primary" if feat else ""}" href="{bot}" rel="noopener">{cta}</a></div>'
        )
    return "".join(out)


def _landing(lang: str) -> str:
    import html as h
    import re as _re

    from factory.i18n import t

    tpl = (STATIC / "landing.html").read_text("utf-8")
    email, tgc = kv_get("contact_email"), kv_get("support_contact")
    contact = ""
    if email:
        contact = f'<a href="mailto:{h.escape(email)}">{h.escape(email)}</a>'
    elif tgc:
        contact = f'<a href="https://t.me/{h.escape(tgc.lstrip("@"))}">{h.escape(t("lp_contact", lang))}</a>'
    days = WEEK[lang]
    week = "".join(
        f'<div class="{"on" if i < 5 else ""}">{d}<b class="num">{"18:00" if i < 5 else "12:00"}</b></div>'
        for i, d in enumerate(days)
    )
    langs = "".join(
        f'<a href="/?lang={c}" hreflang="{c}"{' aria-current="true"' if c == lang else ""}>{c.upper()}</a>'
        for c in SITE_LANGS
    )
    vals = {
        "lang": lang,
        "langs": langs,
        "bot_url": h.escape(_bot_url()),
        "plans": _plans_html(lang),
        "week": week,
        "contact": contact,
        "year": str(utcnow().year),
    }
    tpl = _re.sub(r"\{\{t:(\w+)\}\}", lambda m: h.escape(t(m.group(1), lang)), tpl)
    return _re.sub(r"\{\{(\w+)\}\}", lambda m: vals.get(m.group(1), ""), tpl)


@app.get("/", response_class=HTMLResponse)
def landing(
    request: Request,
    lang: str | None = None,
    key: str | None = None,
    lang_cookie: str | None = Cookie(None, alias="lang"),
):
    if key:  # old panel links (/?key=...) keep working
        return RedirectResponse(f"/app?key={key}", status_code=307)
    chosen = _site_lang(lang, lang_cookie, request.headers.get("accept-language"))
    resp = HTMLResponse(_landing(chosen))
    if lang in SITE_LANGS:
        resp.set_cookie("lang", lang, max_age=365 * 86400, samesite="lax")
    return resp


@app.get("/app", response_class=HTMLResponse)
def index() -> str:
    return (STATIC / "index.html").read_text("utf-8")


@app.get("/privacy", response_class=HTMLResponse)
def privacy(
    request: Request, lang: str | None = None, lang_cookie: str | None = Cookie(None, alias="lang")
) -> str:
    from factory.panel.legal import render

    chosen = _site_lang(lang, lang_cookie, request.headers.get("accept-language"))
    return render("privacy", chosen, email=kv_get("contact_email"), telegram=kv_get("support_contact"))


@app.get("/terms", response_class=HTMLResponse)
def terms(
    request: Request, lang: str | None = None, lang_cookie: str | None = Cookie(None, alias="lang")
) -> str:
    from factory.panel.legal import render

    chosen = _site_lang(lang, lang_cookie, request.headers.get("accept-language"))
    return render("terms", chosen, email=kv_get("contact_email"), telegram=kv_get("support_contact"))


@app.get("/static/{name}")
def static_file(name: str) -> FileResponse:
    p = STATIC / Path(name).name
    if not p.exists() or p.suffix not in (".svg", ".png", ".ico", ".css", ".js", ".woff2"):
        raise HTTPException(404, "not_found")
    return FileResponse(p)


# ---------------------------------------------------------------- i18n & me
@app.get("/api/i18n")
def i18n_bundle(lang: str = "uz") -> dict[str, Any]:
    from factory.i18n import bundle, languages

    return {"lang": lang, "texts": bundle(lang), "languages": languages()}


@app.get("/api/me")
def me(user: User = Depends(current_user)) -> dict[str, Any]:
    s = get_settings()
    return {
        **_user_dict(user),
        "dry_run": s.dry_run,
        "youtube_upload": s.youtube_upload,
        "support": kv_get("support_contact"),
        "oauth_mode": kv_get("oauth_mode", "testing"),
    }


class MePatch(BaseModel):
    language: str | None = None
    google_email: str | None = None


@app.put("/api/me")
def me_update(body: MePatch, user: User = Depends(current_user)) -> dict[str, Any]:
    from factory.i18n import languages

    fields: dict[str, Any] = {}
    if body.language:
        if body.language not in {x["code"] for x in languages()}:
            raise HTTPException(422, "language")
        fields["language"] = body.language
    if body.google_email is not None:
        fields["google_email"] = body.google_email.strip()[:200]
    return _user_dict(update_user(user.id, **fields)) if fields else _user_dict(user)


# ---------------------------------------------------------------- channels
def _next_slot(slots: list[PublishSlot], tz: str) -> dict[str, Any] | None:
    up = sorted(
        (x for x in slots if x.publish_at > utcnow() and x.status != "skipped"), key=lambda x: x.publish_at
    )
    return _slot_dict(up[0], tz) if up else None


@app.get("/api/channels")
def channels(user: User = Depends(active_user)) -> list[dict[str, Any]]:
    from factory.channels import channel_stats, list_channels

    connected = {c.id: c for c in list_channels()}
    owners = {}
    if user.role == "admin":
        with session() as s:
            owners = {u.id: u for u in s.exec(select(User))}
    out = []
    now = utcnow()
    for cid in _channel_ids(user):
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
        ch = connected.get(cid)
        owner = owners.get(ch.owner_id) if ch and ch.owner_id else None
        out.append(
            {
                "id": cid,
                "name": cfg.name or cid,
                "connected": ch is not None,
                "counts": counts,
                "review": counts.get("review", 0),
                "active": cfg.active,
                "handle": cfg.handle,
                "avatar_url": cfg.avatar_url,
                "stats": channel_stats(cid) if ch else None,
                "next": _next_slot(slots, cfg.schedule.timezone),
                "spent": round(budget.month_spent(cid), 2),
                "cap": cfg.budget.monthly_cap_usd,
                "visual_mode": cfg.visual_mode,
                "approval": cfg.schedule.approval,
                "owner": (owner.first_name or owner.telegram_id) if owner else None,
            }
        )
    return out


@app.get("/api/channels/{cid}")
def channel(cid: str, days: int = 14, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.schedule.slots import upcoming

    cfg = _need_channel(user, cid)
    return {
        "config": cfg.model_dump(),
        "slots": [_slot_dict(x, cfg.schedule.timezone) for x in upcoming(cid, days)],
    }


class ConfigPatch(BaseModel):
    data: dict[str, Any]


CLIENT_FIELDS = {
    "name",
    "language",
    "niche",
    "style",
    "audience",
    "short_target_s",
    "long_target_s",
    "competitors",
    "schedule",
    "visual_mode",
    "voice",
    "voice_rate",
    "seo_languages",
    "category_id",
    "editor",
    "montaj",
    "voiceover",
    "captions",
    "scene_plan",
    "character_voice",
}

PREVIEW_TEXT = {
    "uz": "Salom! Bugun sizga juda foydali bir sirni ko'rsataman.",
    "ru": "Привет! Сегодня я покажу вам один очень полезный секрет.",
    "en": "Hi! Today I'll show you one really useful trick.",
    "tr": "Merhaba! Bugün size çok faydalı bir sır göstereceğim.",
    "kk": "Сәлем! Бүгін сізге өте пайдалы бір құпияны көрсетемін.",
    "de": "Hallo! Heute zeige ich dir einen wirklich nützlichen Trick.",
    "es": "¡Hola! Hoy te voy a mostrar un truco muy útil.",
    "fr": "Salut ! Aujourd'hui je vais te montrer une astuce très utile.",
}


@app.get("/api/voices")
def voices(user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.media.voices import catalog

    return catalog()


@app.get("/api/montaj")
def montaj_options(user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.media.montaj_pro import options

    return options()


class VoicePreview(BaseModel):
    language: str
    voice: str = ""
    rate: str = ""


@app.post("/api/voice/preview")
def voice_preview(body: VoicePreview, user: User = Depends(active_user)) -> dict[str, Any]:
    """Short free edge-tts sample as a data: URL (cached on disk)."""
    import asyncio
    import base64
    import hashlib

    import edge_tts

    from factory.media.voices import LANGUAGES, resolve_rate, resolve_voice

    if body.language not in LANGUAGES or not re.fullmatch(r"[+-]?\d{1,2}%|", body.rate):
        raise HTTPException(422, "invalid")
    voice, rate = resolve_voice(body.language, body.voice), resolve_rate(body.rate)
    cache = get_settings().production_dir / "_voice_preview"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / (hashlib.sha1(f"{voice}|{rate}".encode()).hexdigest()[:16] + ".mp3")
    if not f.exists():
        text = PREVIEW_TEXT.get(body.language, PREVIEW_TEXT["en"])
        try:
            asyncio.run(edge_tts.Communicate(text, voice, rate=rate).save(str(f)))
        except Exception as e:  # noqa: BLE001
            f.unlink(missing_ok=True)
            raise HTTPException(502, f"tts: {e}") from None
    return {"voice": voice, "audio": "data:audio/mpeg;base64," + base64.b64encode(f.read_bytes()).decode()}


@app.put("/api/channels/{cid}/config")
def update_config(cid: str, patch: ConfigPatch, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.schedule.slots import regenerate

    cur = _need_channel(user, cid).model_dump()
    allowed = CLIENT_FIELDS | ({"budget"} if user.role == "admin" else set())
    for k, v in patch.data.items():
        if k in allowed:
            cur[k] = v
    if user.role != "admin" and cur.get("visual_mode") == "veo" and not get_plan(user.plan_id).allow_veo:
        raise HTTPException(403, "plan_no_veo")
    try:
        cfg = ChannelConfig.model_validate(cur)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"invalid: {e}") from None
    save_config(cfg)
    return {"ok": True, "regen": regenerate(cid) if cfg.active else None}


@app.get("/api/slots/{sid}")
def slot(sid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    x = _need_slot(user, sid)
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
    out["flow"] = _flow_info(x, d)
    return out


def _flow_info(x: PublishSlot, d: Path) -> dict[str, Any] | None:
    from factory.analysis.dna import ref_images
    from factory.pipeline import flow_clip

    sbp = d / "storyboard.json"
    if not sbp.exists():
        return None
    scenes = [sc for sc in json.loads(sbp.read_text("utf-8"))["scenes"] if sc.get("kind") == "flow"]
    if not scenes:
        return None
    refs = []
    for r in ref_images(x.channel_id):
        key = f"ref/{x.channel_id}/{r.name}"
        refs.append(f"/media/ref/{x.channel_id}/{r.name}?{sign_media(key)}")
    return {
        "scenes": [
            {
                "n": sc["n"],
                "duration_s": sc["duration_s"],
                "action": sc.get("action", ""),
                "prompt": sc["visual_prompt"],
                "have": flow_clip(d, sc["n"]).exists(),
            }
            for sc in scenes
        ],
        "refs": refs,
    }


@app.put("/api/slots/{sid}/clips/{n}")
async def upload_clip(
    sid: str, n: int, request: Request, user: User = Depends(active_user)
) -> dict[str, Any]:
    """Raw video body (no multipart) for one Flow scene."""
    from factory.publish.flow import save_clip

    _need_slot(user, sid)
    d = get_settings().production_dir / Path(sid).name / "clips"
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"_upload_{n:02d}.mp4"
    size = 0
    with open(tmp, "wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > 300 * 1024 * 1024:
                f.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, "too_large")
            f.write(chunk)
    if size < 1000:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, "empty")
    try:
        got, missing = save_clip(sid, n, tmp)
    except ValueError as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(409, str(e)) from None
    return {"ok": True, "scene": got, "missing": missing}


@app.post("/api/channels/{cid}/dna")
def dna_start(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.analysis.dna import start_background

    _need_channel(user, cid)
    if kv_get(f"dna_status:{cid}") == "running":
        return {"status": "running"}
    start_background(cid)
    return {"status": "running"}


@app.get("/api/channels/{cid}/dna")
def dna_get(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.analysis.dna import ref_images
    from factory.media.veo import estimate_cost

    cfg = _need_channel(user, cid)
    refs = [f"/media/ref/{cid}/{r.name}?{sign_media(f'ref/{cid}/{r.name}')}" for r in ref_images(cid)]
    plan = cfg.scene_plan or [8.0] * max(1, round(cfg.short_target_s / 8))
    return {
        "status": kv_get(f"dna_status:{cid}") or ("done" if cfg.dna else "none"),
        "dna": cfg.dna,
        "refs": refs,
        "veo_cost_short": estimate_cost(plan),
    }


@app.put("/api/channels/{cid}/refs")
async def ref_upload(cid: str, request: Request, user: User = Depends(active_user)) -> dict[str, Any]:
    """Owner's character image (raw body). First upload replaces the auto-picked frames; max 3."""
    from factory.analysis.dna import save_owner_ref, work_dir

    _need_channel(user, cid)
    body = await request.body()
    if not 1000 < len(body) < 15 * 1024 * 1024:
        raise HTTPException(422, "invalid")
    tmp = work_dir(cid) / "_panel_ref"
    tmp.write_bytes(body)
    try:
        n = save_owner_ref(cid, tmp)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "invalid") from None
    return {"ok": True, "n": n}


@app.post("/api/channels/{cid}/refs/reset")
def ref_reset(cid: str, user: User = Depends(active_user)) -> dict[str, bool]:
    """Start a new set of owner images (next upload replaces all)."""
    from factory.db import kv_set

    _need_channel(user, cid)
    kv_set(f"refcount:{cid}", "0")
    return {"ok": True}


class Decision(BaseModel):
    decision: str  # approved | regenerate | skipped


@app.post("/api/slots/{sid}/decision")
def decide(sid: str, body: Decision, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.orchestrator import advance
    from factory.publish.approval import apply_decision

    _need_slot(user, sid)
    if body.decision not in ("approved", "regenerate", "skipped"):
        raise HTTPException(422, "decision")
    apply_decision(sid, body.decision)
    job = _start_job(f"advance:{sid}", advance, sid) if body.decision == "approved" else None
    return {"ok": True, "job": job}


@app.post("/api/slots/{sid}/produce")
def produce(sid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.orchestrator import produce as do_produce
    from factory.pipeline import get_slot

    _need_slot(user, sid)
    return {"job": _start_job(f"produce:{sid}", lambda: do_produce(get_slot(sid)))}


@app.post("/api/channels/{cid}/audit")
def audit(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.analysis.audit import run_audit

    _need_channel(user, cid)
    return {"job": _start_job(f"audit:{cid}", run_audit, cid)}


@app.get("/api/channels/{cid}/reports")
def reports(cid: str, user: User = Depends(active_user)) -> list[dict[str, str]]:
    _need_channel(user, cid)
    d = get_settings().reports_dir / cid
    files = sorted(d.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True) if d.exists() else []
    return [{"name": p.name} for p in files[:50]]


@app.get("/api/channels/{cid}/reports/{name}")
def report(cid: str, name: str, user: User = Depends(active_user)) -> dict[str, str]:
    _need_channel(user, cid)
    p = get_settings().reports_dir / cid / Path(name).name
    if p.suffix != ".md" or not p.exists():
        raise HTTPException(404, "not_found")
    return {"name": p.name, "text": p.read_text("utf-8")}


@app.get("/api/jobs")
def jobs(_: User = Depends(active_user)) -> dict[str, Any]:
    return dict(list(_jobs.items())[-20:])


@app.get("/media/ref/{cid}/{name}")
def media_ref(cid: str, name: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    from factory.analysis.dna import ref_dir

    if not re.fullmatch(r"ref_\d\.jpg", name) or not verify_media(f"ref/{cid}/{name}", exp, sig):
        raise HTTPException(403, "expired")
    p = ref_dir(Path(cid).name) / name
    if not p.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(p)


@app.get("/media/{sid}/{name}")
def media(sid: str, name: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    if name not in MEDIA_FILES or not verify_media(f"{sid}/{name}", exp, sig):
        raise HTTPException(403, "expired")
    p = get_settings().production_dir / Path(sid).name / name
    if not p.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(p)


# ---------------------------------------------------------------- connect / manage channels
class OAuthStart(BaseModel):
    reconnect_id: str | None = None


@app.post("/api/oauth/start")
def oauth_start(body: OAuthStart, user: User = Depends(active_user)) -> dict[str, str]:
    from factory.channels import ChannelError, start_web_oauth

    if body.reconnect_id:
        _need_channel(user, body.reconnect_id)
    else:
        try:
            check_can_add_channel(user)
        except LimitReached:
            raise HTTPException(403, "limit_channels") from None
    try:
        return {"url": start_web_oauth(body.reconnect_id, owner_id=user.id)}
    except ChannelError as e:
        raise HTTPException(400, str(e)) from None


class EmailRequest(BaseModel):
    email: str


@app.post("/api/oauth/request")
def oauth_request(body: EmailRequest, user: User = Depends(active_user)) -> dict[str, Any]:
    """Testing mode: ask the admin to add this Google email to OAuth Test users."""
    from factory.bot import notify_admins

    email = body.email.strip()
    if "@" not in email or len(email) > 200:
        raise HTTPException(422, "email")
    update_user(user.id, google_email=email)
    if user.role != "admin":
        notify_admins(
            "bot_testing_email",
            [[("✅ Qo'shdim / Добавил / Added", f"em:{user.id}")]],
            name=user.first_name or user.telegram_id,
            email=email,
        )
    return {"ok": True}


class OAuthFinish(BaseModel):
    url: str


def _connect_error(e: Exception) -> HTTPException:
    if isinstance(e, LimitReached):
        return HTTPException(403, "limit_channels")
    if isinstance(e, AccessDenied):
        return HTTPException(403, "channel_taken")
    return HTTPException(400, str(e) or type(e).__name__)


@app.post("/api/oauth/finish")
def oauth_finish(body: OAuthFinish, _: User = Depends(active_user)) -> dict[str, str]:
    from factory.channels import complete_from_url

    try:
        ch = complete_from_url(body.url)
    except Exception as e:  # noqa: BLE001
        raise _connect_error(e) from None
    _learn_new_channel(ch.id)
    return {"id": ch.id, "title": ch.title}


def _learn_new_channel(cid: str) -> None:
    """A freshly connected channel is studied first, so its videos look like the channel."""
    from factory.analysis.dna import start_background

    try:
        if not load_config(cid).dna and kv_get(f"dna_status:{cid}") != "running":
            start_background(cid)
    except Exception:  # noqa: BLE001
        log.exception("DNA start %s", cid)


@app.get("/oauth/callback", response_class=HTMLResponse)
def oauth_callback(code: str = "", state: str = "", error: str = "") -> str:
    """Google redirects here when consent happened on this computer."""
    from factory.channels import ChannelError, complete_web_oauth, oauth_error_text

    if error:
        return _result_page(False, oauth_error_text(error))
    try:
        ch = complete_web_oauth(code, state)
    except (ChannelError, LimitReached, AccessDenied) as e:
        return _result_page(False, str(e))
    except Exception as e:  # noqa: BLE001
        log.error("oauth callback: %s", traceback.format_exc())
        return _result_page(False, type(e).__name__)
    _learn_new_channel(ch.id)
    return _result_page(True, ch.title)


def _result_page(ok: bool, msg: str) -> str:
    from html import escape

    color = "#3ddc97" if ok else "#ff6b6b"
    title = "✓" if ok else "✕"
    return (
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Kadrix</title><body style='margin:0;min-height:100vh;display:grid;place-items:center;"
        "background:#101014;color:#f2efe8;font:16px system-ui'><div style='max-width:420px;padding:24px;"
        f"text-align:center'><div style='font-size:40px;font-weight:800;color:{color}'>{title}</div>"
        f"<p>{escape(msg)}</p></div></body>"
    )


class Active(BaseModel):
    active: bool


@app.post("/api/channels/{cid}/active")
def channel_active(cid: str, body: Active, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.channels import set_active
    from factory.schedule.slots import regenerate

    _need_channel(user, cid)
    set_active(cid, body.active)
    return {"ok": True, "regen": regenerate(cid) if body.active else None}


@app.delete("/api/channels/{cid}")
def channel_delete(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.channels import delete_channel

    _need_channel(user, cid)
    return delete_channel(cid)


# ---------------------------------------------------------------- admin
@app.get("/api/admin/overview")
def admin_overview(_: User = Depends(admin_user)) -> dict[str, Any]:
    users = list_users()
    by: dict[str, int] = {}
    for u in users:
        by[u.status] = by.get(u.status, 0) + 1
    with session() as s:
        n_channels = s.exec(select(func.count()).select_from(Channel)).one()
        month = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        produced = s.exec(
            select(func.count())
            .select_from(PublishSlot)
            .where(
                PublishSlot.created_at >= month, PublishSlot.status.in_(["review", "scheduled", "published"])
            )
        ).one()
    return {"users": len(users), "by_status": by, "channels": n_channels, "videos_month": produced}


@app.get("/api/admin/stats")
def admin_stats(_: User = Depends(admin_user)) -> dict[str, Any]:
    """Quota, spend and production numbers for the admin Statistics tab."""
    from factory.channels import list_channels
    from factory.db import Spend
    from factory.youtube import quota

    now = utcnow()
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    hist = quota.history(14)
    with session() as s:
        spends = s.exec(select(Spend).where(Spend.created_at >= month)).all()
        slots = s.exec(select(PublishSlot).where(PublishSlot.publish_at >= month - timedelta(days=1))).all()
    by_service: dict[str, float] = {}
    by_channel_usd: dict[str, float] = {}
    for x in spends:
        by_service[x.service] = by_service.get(x.service, 0) + x.amount_usd
        by_channel_usd[x.channel_id] = by_channel_usd.get(x.channel_id, 0) + x.amount_usd

    names: dict[str, str] = {}
    d = get_settings().config_dir
    for f in sorted(d.glob("[!_]*.yaml")):
        try:
            names[f.stem] = load_config(f.stem).name or f.stem
        except Exception:  # noqa: BLE001
            names[f.stem] = f.stem
    for c in list_channels():
        names.setdefault(c.id, c.title or c.id)

    days = [(now - timedelta(days=i)).date() for i in range(13, -1, -1)]
    uploads = {dd.isoformat(): 0 for dd in days}
    rows: dict[str, dict[str, int]] = {}
    for x in slots:
        r = rows.setdefault(x.channel_id, {"planned": 0, "review": 0, "uploaded": 0, "failed": 0})
        if x.publish_at >= month:
            if x.status in ("planned", "producing"):
                r["planned"] += 1
            elif x.status == "review":
                r["review"] += 1
            elif x.status in ("scheduled", "published"):
                r["uploaded"] += 1
            elif x.status == "failed":
                r["failed"] += 1
        if x.video_id and not x.video_id.startswith("dry-"):
            k = x.updated_at.date().isoformat()
            if k in uploads:
                uploads[k] += 1
    channels = [
        {
            "id": cid,
            "name": names.get(cid, cid),
            **rows.get(cid, {"planned": 0, "review": 0, "uploaded": 0, "failed": 0}),
            "usd": round(by_channel_usd.get(cid, 0), 2),
        }
        for cid in sorted(set(names) | set(rows), key=lambda c: names.get(c, c).lower())
    ]
    return {
        "quota": {
            "limit": quota.DAILY_LIMIT,
            "today": hist[-1]["units"],
            "today_by": hist[-1]["by"],
            "resets_in_h": quota.resets_in_hours(),
            "history": hist,
            "uploads_left": max(
                0, (quota.DAILY_LIMIT - hist[-1]["units"]) // (quota.COST["upload"] + quota.COST["thumbnail"])
            ),
        },
        "spend": {
            "month_usd": round(sum(by_service.values()), 2),
            "by_service": [
                {"service": k, "usd": round(v, 2)}
                for k, v in sorted(by_service.items(), key=lambda kv: -kv[1])
            ],
        },
        "uploads": [{"day": k, "n": v} for k, v in uploads.items()],
        "uploads_month": sum(c["uploaded"] for c in channels),
        "channels": channels,
    }


@app.get("/api/admin/users")
def admin_users(q: str = "", status: str = "", _: User = Depends(admin_user)) -> list[dict[str, Any]]:
    return [_user_dict(u) for u in list_users(q, status)]


class UserPatch(BaseModel):
    status: str | None = None
    role: str | None = None
    plan_id: str | None = None
    note: str | None = None


@app.patch("/api/admin/users/{uid}")
def admin_user_update(uid: int, body: UserPatch, _: User = Depends(admin_user)) -> dict[str, Any]:
    from factory.bot import notify_user
    from factory.users import get_user

    before = get_user(uid)
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    try:
        u = update_user(uid, **fields)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, f"invalid: {e}") from None
    if before.status != "active" and u.status == "active":
        notify_user(u.telegram_id, "bot_activated", with_panel=True)
    elif before.status != "blocked" and u.status == "blocked":
        notify_user(u.telegram_id, "bot_blocked")
    return _user_dict(u)


@app.get("/api/admin/plans")
def admin_plans(_: User = Depends(admin_user)) -> list[dict[str, Any]]:
    return [p.model_dump() for p in list_plans()]


@app.put("/api/admin/plans/{pid}")
def admin_plan_save(pid: str, body: dict[str, Any], _: User = Depends(admin_user)) -> dict[str, Any]:
    body["id"] = pid
    try:
        return save_plan(body).model_dump()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"invalid: {e}") from None


@app.get("/api/admin/settings")
def admin_settings(_: User = Depends(admin_user)) -> dict[str, str]:
    return {
        "registration_mode": kv_get("registration_mode", "approval"),
        "default_plan": kv_get("default_plan", "free"),
        "oauth_mode": kv_get("oauth_mode", "testing"),
        "support_contact": kv_get("support_contact"),
        "contact_email": kv_get("contact_email"),
    }


@app.put("/api/admin/settings")
def admin_settings_save(body: dict[str, str], _: User = Depends(admin_user)) -> dict[str, str]:
    for k, v in body.items():
        try:
            set_platform_setting(k, str(v))
        except ValueError:
            raise HTTPException(422, f"invalid: {k}") from None
    return admin_settings(_)


@app.get("/api/admin/i18n")
def admin_i18n(_: User = Depends(admin_user)) -> dict[str, Any]:
    from factory.i18n import table

    return table()


class TextPatch(BaseModel):
    key: str
    lang: str
    text: str


@app.put("/api/admin/i18n")
def admin_i18n_save(body: TextPatch, _: User = Depends(admin_user)) -> dict[str, bool]:
    from factory.i18n import set_text

    try:
        set_text(body.key, body.lang, body.text)
    except KeyError:
        raise HTTPException(404, "not_found") from None
    return {"ok": True}


class LangAdd(BaseModel):
    code: str
    name: str


@app.post("/api/admin/languages")
def admin_lang_add(body: LangAdd, _: User = Depends(admin_user)) -> list[dict[str, str]]:
    from factory.i18n import add_language, languages

    try:
        add_language(body.code, body.name)
    except ValueError:
        raise HTTPException(422, "code") from None
    return languages()


class Broadcast(BaseModel):
    text: str
    segment: str = "active"  # all | active | pending | plan:<id>


@app.post("/api/admin/broadcast")
def admin_broadcast(body: Broadcast, _: User = Depends(admin_user)) -> dict[str, Any]:
    from factory.notify.telegram import TelegramClient

    text = body.text.strip()
    if not text:
        raise HTTPException(422, "text")
    ids = user_ids_for_broadcast(body.segment)

    def run() -> None:
        import time

        for tid in ids:
            try:
                TelegramClient(chat_id=tid).send(text)
            except Exception:  # noqa: BLE001
                log.warning("broadcast %s failed", tid)
            time.sleep(0.05)  # stay under Telegram's 30 msg/s

    return {"count": len(ids), "job": _start_job("broadcast", run)}
