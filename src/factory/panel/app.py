"""Web panel + Telegram Mini App backend (FastAPI). Multi-user: clients see only their channels."""

import json
import logging
import re
import threading
import time
import traceback
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlmodel import func, select

from factory import budget
from factory.channel_config import ChannelConfig, config_path, load_config, save_config
from factory.db import Channel, PublishSlot, User, kv_get, kv_set, session
from factory.panel.auth import resolve_user, sign_media, user_from_token, verify_media
from factory.panel.security import SecurityHeaders, read_body
from factory.settings import get_settings
from factory.timeutil import fmt_local, utcnow
from factory.users import (
    AccessDenied,
    LimitReached,
    can_access_channel,
    check_can_add_channel,
    get_plan,
    get_user,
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

app = FastAPI(title="Kadrix", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SecurityHeaders)
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


# ---------------------------------------------------------------- auth
def current_user(
    x_telegram_init_data: str | None = Header(default=None),
    x_panel_key: str | None = Header(default=None),
    x_login_token: str | None = Header(default=None),
) -> User:
    user = resolve_user(x_telegram_init_data, x_panel_key)
    if not user and (uid := user_from_token(x_login_token)):
        try:
            user = get_user(uid)
        except KeyError:  # deleted user: the token is just invalid
            user = None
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
            res = fn(*args)
            if isinstance(res, tuple) and res and isinstance(res[-1], Path):
                _jobs[jid]["result"] = res[-1].name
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
@app.get("/healthz")
def healthz() -> dict[str, bool]:
    """Uptime check: the process answers and the database can be read (500 otherwise)."""
    with session() as s:
        s.exec(select(func.count()).select_from(Channel)).one()
    return {"ok": True}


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


@app.get("/studio", response_class=HTMLResponse)
def studio_page() -> str:
    """Kadrix Studio: timeline editor (join many clips, overlays, upscale to 1080p/2K/4K)."""
    return (STATIC / "studio.html").read_text("utf-8")


@app.get("/montage", response_class=HTMLResponse)
def montage_page() -> str:
    """AI Montaj: ready video → AI edit (storyboard approval) → YouTube package chat → private upload."""
    return (STATIC / "montage.html").read_text("utf-8")


class CreateReq(BaseModel):
    topic: str = Field(min_length=2, max_length=200)
    format: str = Field("short", pattern="^(short|long)$")
    note: str = Field("", max_length=1000)
    bucket: str = Field("exploit", pattern="^(exploit|adjacent|explore)$")


@app.post("/api/channels/{cid}/create")
def content_create(cid: str, body: CreateReq, user: User = Depends(active_user)) -> dict[str, Any]:
    """«✨ Yaratish»: topic → idea, script, storyboard + prompts, YouTube package (claude -p, no paid API)."""
    from factory.content import create

    _need_channel(user, cid)
    slot = create.start(cid, body.topic, body.format, body.note, body.bucket)
    return create.summary(slot.id)


@app.get("/api/channels/{cid}/create")
def content_created(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.content import create

    _need_channel(user, cid)
    return {"items": create.recent(cid)}


@app.get("/api/create/{sid}")
def content_create_status(sid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.content import create

    _need_slot(user, sid)
    return create.summary(sid)


@app.post("/api/create/{sid}/retry")
def content_create_retry(sid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.content import create

    _need_slot(user, sid)
    create.run_async(sid)
    return create.summary(sid)


@app.get("/api/montaj/launch")
def montaj_launch(user: User = Depends(admin_user)) -> dict[str, Any]:
    """Start the Montaj Pro editor (vendored in ./montaj); it is served through the panel at /montaj/."""
    from factory.studio import montaj_app

    if not montaj_app.ensure_running():
        raise HTTPException(503, "montaj_unavailable")
    return {"url": f"/montaj/?kxt={montaj_app.make_token(user.id, 600)}"}


@app.get("/montaj")
def montaj_root() -> RedirectResponse:
    return RedirectResponse("/montaj/", status_code=307)


@app.api_route("/montaj/{path:path}", methods=["GET", "POST", "HEAD"])
async def montaj_proxy(path: str, request: Request, kx_montaj: str | None = Cookie(None)):
    """Montaj Pro behind the panel login: a short URL token (from /api/montaj/launch) becomes a cookie."""
    from factory.studio import montaj_app

    kxt = request.query_params.get("kxt")
    if kxt and montaj_app.check_token(kxt):
        resp = RedirectResponse("/montaj/" + path, status_code=303)
        uid = kxt.split(".")[0]
        resp.set_cookie(montaj_app.COOKIE, montaj_app.make_token(int(uid), 7 * 86400), max_age=7 * 86400,
                        path="/montaj", httponly=True, samesite="lax")  # fmt: skip
        return resp
    if not montaj_app.check_token(kx_montaj):
        return HTMLResponse(
            "<h3 style='font-family:system-ui'>Montaj Pro: avval Kadrix panel yoki Studio'dan "
            "«Montaj Pro» tugmasi orqali kiring.</h3>",
            status_code=401,
        )
    return await montaj_app.proxy(request, path)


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
        "oauth_auto": _relay_mode(),
    }


def _relay_mode() -> bool:
    from factory.channels import relay_mode

    return relay_mode()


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
    "topic_mix",
    "radar_seeds",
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
        f: f"/media/{sid}/{f}?{sign_media(f'{sid}/{f}')}&v={int((d / f).stat().st_mtime)}"
        for f in MEDIA_FILES
        if (d / f).exists()
    }
    out["flow"] = _flow_info(x, d)
    out["revisions"] = rd("revisions.json") or []
    out["revising"] = _live_status(f"revising:{sid}", f"revise-{sid}")
    out["dubs"] = _dubs(x, d)
    return out


def _dubs(x: PublishSlot, d: Path) -> dict[str, Any]:
    from factory.content.dub import dubs, languages_for

    items = []
    for it in dubs(x.id):
        f = d / "dub" / it["lang"] / "final.mp4"
        key = f"{x.id}/dub/{it['lang']}"
        url = None
        if it["ready"]:
            url = f"/media/dub/{x.id}/{it['lang']}?{sign_media(key)}&v={int(f.stat().st_mtime)}"
        running = time.time() - float(kv_get(f"dubbing:{x.id}:{it['lang']}", "0") or 0) < 3600
        items.append({**it, "url": url, "running": running and not it["ready"]})
    cfg_lang = load_config(x.channel_id).language
    can = load_config(x.channel_id).voiceover and (d / "video_raw.mp4").exists()
    return {"items": items, "languages": languages_for(cfg_lang), "can": can}


class DubReq(BaseModel):
    lang: str = Field(..., pattern=r"^[a-z]{2}$")


@app.post("/api/slots/{sid}/dub")
def dub_slot(sid: str, body: DubReq, user: User = Depends(active_user)) -> dict[str, Any]:
    """Dub the finished video into another language in the background (free voices)."""
    from factory.content.dub import dub, languages_for

    x = _need_slot(user, sid)
    if body.lang not in languages_for(load_config(x.channel_id).language):
        raise HTTPException(422, "lang")
    key = f"dubbing:{sid}:{body.lang}"
    if time.time() - float(kv_get(key, "0") or 0) < 3600:
        raise HTTPException(409, "busy")
    kv_set(key, str(time.time()))

    def run() -> None:
        try:
            dub(sid, body.lang)
        except Exception:  # noqa: BLE001
            log.error("dub: %s", traceback.format_exc())
        finally:
            kv_set(key, "0")

    threading.Thread(target=run, name=f"dub-{sid}-{body.lang}", daemon=True).start()
    return {"ok": True}


class Revise(BaseModel):
    text: str = Field("", max_length=1000)
    preset: str = Field("", max_length=4)


@app.post("/api/slots/{sid}/revise")
def revise_slot(sid: str, body: Revise, user: User = Depends(active_user)) -> dict[str, Any]:
    """Free-text revision ("yozuvlar chapdan kirsin") or a ready-made fix; redone in the background."""
    from factory.content.revise import PRESETS
    from factory.i18n import t
    from factory.publish.approval import send_for_review
    from factory.publish.revision import revise

    x = _need_slot(user, sid)
    if x.status != "review" or x.approval == "approved":
        raise HTTPException(409, "locked")
    if _live_status(f"revising:{sid}", f"revise-{sid}") == "running":
        raise HTTPException(409, "busy")
    if body.preset and body.preset not in PRESETS:
        raise HTTPException(422, "preset")
    text = body.text.strip() or (t(PRESETS[body.preset][0], user.language) if body.preset else "")
    if not text:
        raise HTTPException(422, "empty")
    kv_set(f"revising:{sid}", "running")

    def run() -> None:
        try:
            res = revise(sid, text, PRESETS[body.preset][1] if body.preset else None)
            if res["applied"]:
                send_for_review(sid)
                kv_set(f"revising:{sid}", "")
            else:
                kv_set(
                    f"revising:{sid}", "unclear:" + (res["question"] or t("n_revise_unclear", user.language))
                )
        except Exception as e:  # noqa: BLE001
            log.error("revise: %s", traceback.format_exc())
            kv_set(f"revising:{sid}", f"error:{str(e)[:200]}")

    threading.Thread(target=run, name=f"revise-{sid}", daemon=True).start()
    return {"ok": True}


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
    from factory.content.prompts import current, load_pack, version

    pack = load_pack(d) or {"items": {}, "brief": {}}
    return {
        "scenes": [
            {
                "n": sc["n"],
                "duration_s": sc["duration_s"],
                "action": sc.get("action", ""),
                "prompt": sc["visual_prompt"],
                "image_prompt": current(pack, f"image:{sc['n']}"),
                "vv": version(pack, f"video:{sc['n']}"),
                "iv": version(pack, f"image:{sc['n']}"),
                "have": flow_clip(d, sc["n"]).exists(),
            }
            for sc in scenes
        ],
        "brief": pack.get("brief") or {},
        "thumb_prompt": current(pack, "thumb"),
        "tv": version(pack, "thumb"),
        "refs": refs,
    }


class Rewrite(BaseModel):
    key: str = Field(..., pattern=r"^(video:\d{1,3}|image:\d{1,3}|thumb)$")
    note: str = Field("", max_length=500)


@app.post("/api/slots/{sid}/prompts/rewrite")
def rewrite_prompt(sid: str, body: Rewrite, user: User = Depends(active_user)) -> dict[str, Any]:
    """ "🔄 Stronger" from the panel: runs in the background; the page polls the slot for the new version."""
    from factory.content.prompts import load_pack, regenerate
    from factory.pipeline import Production, get_slot

    _need_slot(user, sid)
    d = get_settings().production_dir / Path(sid).name
    pack = load_pack(d)
    if not pack or body.key not in pack["items"]:
        raise HTTPException(404, "no_pack")

    def run() -> None:
        try:
            regenerate(d, Production(get_slot(sid)).ctx, body.key, body.note.strip())
        except Exception:  # noqa: BLE001
            log.error("prompt rewrite: %s", traceback.format_exc())

    threading.Thread(target=run, name=f"rewrite-{sid}", daemon=True).start()
    return {"ok": True, "version": len(pack["items"][body.key]["versions"])}


@app.put("/api/slots/{sid}/clips/{n}")
async def upload_clip(
    sid: str,
    n: int,
    request: Request,
    name: str = Query("", max_length=200),
    user: User = Depends(active_user),
) -> dict[str, Any]:
    """Raw video body (no multipart) for one Flow scene. n=0: scene from the file name (3.mp4), else the
    next missing scene — so many clips can be uploaded at once."""
    from factory.publish.flow import save_clip, scene_from_name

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
        got, missing = save_clip(sid, n or scene_from_name(name), tmp)
    except ValueError as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(409, str(e)) from None
    return {"ok": True, "scene": got, "missing": missing}


# ---- demand radar ----------------------------------------------------------------------------
@app.get("/api/channels/{cid}/radar")
def radar_get(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.analysis.radar import cached, mix_stats

    cfg = _need_channel(user, cid)
    out = cached(cid) or {"topics": [], "map": [], "sources": {}, "never": True}
    out["mix"] = mix_stats(cid, cfg)
    out["status"] = _live_status(f"radar_status:{cid}", f"radar-{cid}")
    if out.get("at"):  # stored UTC, shown in Tashkent time
        from datetime import datetime

        out["at_local"] = fmt_local(datetime.fromisoformat(out["at"]).replace(tzinfo=None))
    out["topic_mix"], out["radar_seeds"] = cfg.topic_mix, cfg.radar_seeds
    return out


def _alive(thread_name: str) -> bool:
    return any(t.name == thread_name and t.is_alive() for t in threading.enumerate())


def _live_status(key: str, thread_name: str) -> str:
    """A stored "running" is only true while its thread lives (a restart kills it, the flag stayed)."""
    st = kv_get(key)
    if st == "running" and not _alive(thread_name):
        kv_set(key, "")
        return ""
    return st


def start_radar(cid: str) -> None:
    from factory.analysis.radar import refresh

    kv_set(f"radar_status:{cid}", "running")

    def run() -> None:
        try:
            refresh(cid)
            kv_set(f"radar_status:{cid}", "")
        except Exception as e:  # noqa: BLE001
            log.error("radar: %s", traceback.format_exc())
            kv_set(f"radar_status:{cid}", f"error: {str(e)[:200]}")

    threading.Thread(target=run, name=f"radar-{cid}", daemon=True).start()


@app.post("/api/channels/{cid}/radar/refresh")
def radar_refresh(cid: str, user: User = Depends(active_user)) -> dict[str, str]:
    _need_channel(user, cid)
    if _live_status(f"radar_status:{cid}", f"radar-{cid}") != "running":
        start_radar(cid)
    return {"status": "running"}


class Assign(BaseModel):
    phrase: str = Field(..., min_length=2, max_length=200)
    format: str | None = Field(None, pattern="^(short|long)$")


@app.post("/api/channels/{cid}/radar/assign")
def radar_assign(cid: str, body: Assign, user: User = Depends(active_user)) -> dict[str, Any]:
    """ "Make a video on this topic" → the next planned slot gets it."""
    from factory.analysis.radar import assign

    _need_channel(user, cid)
    slot = assign(cid, body.phrase, body.format)
    if not slot:
        raise HTTPException(409, "no_free_slot")
    return {"slot": slot.id, "when": fmt_local(slot.publish_at), "format": slot.format}


@app.get("/api/channels/{cid}/library")
def channel_library(
    cid: str,
    refresh: bool = False,
    fmt: str = Query("all", pattern="^(all|short|long)$"),
    sort: str = Query("new", pattern="^(new|views|likes)$"),
    q: str = Query("", max_length=100),
    user: User = Depends(active_user),
) -> dict[str, Any]:
    """Every video of the channel (cached 1 h) — the Mini App "YouTube" tab."""
    from factory.analysis.library import filtered, library

    _need_channel(user, cid)
    try:
        lib = library(cid, refresh=refresh)
    except Exception as e:  # noqa: BLE001 - token expired, quota…
        raise HTTPException(502, f"youtube: {str(e)[:200]}") from None
    return {"videos": filtered(lib, fmt, sort, q), "median": lib["median"], "total": len(lib["videos"])}


@app.get("/api/channels/{cid}/library/{vid}")
def channel_video(
    cid: str, vid: str, refresh: bool = False, user: User = Depends(active_user)
) -> dict[str, Any]:
    """One video: retention curve, views by day, traffic, search terms, AI takeaways (cached 6 h)."""
    from factory.analysis.library import report, source_name

    _need_channel(user, cid)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
        raise HTTPException(422, "video")
    try:
        rep = report(cid, vid, lang=user.language, refresh=refresh)
    except KeyError:
        raise HTTPException(404, "video") from None
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"youtube: {str(e)[:200]}") from None
    for x in rep["stats"].get("traffic", []):
        x["label"] = source_name(x["type"], user.language)
    return rep


@app.post("/api/channels/{cid}/dna")
def dna_start(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.analysis.dna import start_background

    _need_channel(user, cid)
    if _dna_running(cid):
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
        "status": _dna_status(cid) or ("done" if cfg.dna else "none"),
        "dna": cfg.dna,
        "refs": refs,
        "veo_cost_short": estimate_cost(plan),
    }


# ---- character library -----------------------------------------------------------------------
class CharacterIn(BaseModel):
    name: str | None = Field(None, max_length=80)
    role: str | None = Field(None, max_length=200)
    persona: str | None = Field(None, max_length=400)
    speech_style: str | None = Field(None, max_length=400)
    look: str | None = Field(None, max_length=1200)
    voice: str | None = Field(None, max_length=400)
    catchphrases: list[str] | None = None
    outfits: list[str] | None = None
    status: str | None = Field(None, pattern="^(approved|draft)$")


def _char_out(cid: str, c: dict[str, Any]) -> dict[str, Any]:
    def url(name: str) -> str:
        key = f"char/{cid}/{c['id']}/{name}"
        return f"/media/char/{cid}/{c['id']}/{name}?{sign_media(key)}"

    return {
        **c,
        "image_urls": [{"name": n, "url": url(n)} for n in c.get("images", [])],
        "voice_url": url(c["voice_sample"]) if c.get("voice_sample") else "",
    }


@app.get("/api/channels/{cid}/characters")
def characters_list(cid: str, user: User = Depends(active_user)) -> list[dict[str, Any]]:
    from factory import characters

    _need_channel(user, cid)
    return [_char_out(cid, c) for c in characters.list_all(cid)]


@app.post("/api/channels/{cid}/characters")
def character_create(cid: str, body: CharacterIn, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory import characters

    _need_channel(user, cid)
    if not (body.name or "").strip():
        raise HTTPException(422, "name")
    return _char_out(cid, characters.save(cid, body.model_dump(exclude_none=True)))


@app.put("/api/channels/{cid}/characters/{chid}")
def character_update(
    cid: str, chid: str, body: CharacterIn, user: User = Depends(active_user)
) -> dict[str, Any]:
    from factory import characters

    _need_channel(user, cid)
    try:
        return _char_out(cid, characters.save(cid, body.model_dump(exclude_none=True), chid))
    except KeyError:
        raise HTTPException(404, "not_found") from None
    except ValueError:
        raise HTTPException(422, "name") from None


@app.delete("/api/channels/{cid}/characters/{chid}")
def character_delete(cid: str, chid: str, user: User = Depends(active_user)) -> dict[str, bool]:
    from factory import characters

    _need_channel(user, cid)
    try:
        characters.delete(cid, chid)
    except KeyError:
        raise HTTPException(404, "not_found") from None
    return {"ok": True}


@app.put("/api/channels/{cid}/characters/{chid}/image")
async def character_image(cid: str, chid: str, request: Request, user: User = Depends(active_user)) -> dict:
    from factory import characters

    _need_channel(user, cid)
    body = await read_body(request, 15 * 1024 * 1024)
    if len(body) <= 1000:
        raise HTTPException(422, "invalid")
    tmp = characters.root(cid) / f"_up_{chid}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(body)
    try:
        name = characters.add_image(cid, chid, tmp)
    except KeyError:
        raise HTTPException(404, "not_found") from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    except Exception:  # noqa: BLE001 - not an image
        raise HTTPException(422, "invalid") from None
    finally:
        tmp.unlink(missing_ok=True)
    return {"ok": True, "name": name}


@app.delete("/api/channels/{cid}/characters/{chid}/image/{name}")
def character_image_delete(cid: str, chid: str, name: str, user: User = Depends(active_user)) -> dict:
    from factory import characters

    _need_channel(user, cid)
    try:
        characters.remove_image(cid, chid, name)
    except KeyError:
        raise HTTPException(404, "not_found") from None
    return {"ok": True}


@app.put("/api/channels/{cid}/characters/{chid}/voice")
async def character_voice(
    cid: str,
    chid: str,
    request: Request,
    ext: str = Query(".ogg", max_length=6),
    user: User = Depends(active_user),
) -> dict:
    from factory import characters

    _need_channel(user, cid)
    body = await read_body(request, 20 * 1024 * 1024)
    if len(body) <= 1000:
        raise HTTPException(422, "invalid")
    tmp = characters.root(cid) / f"_upv_{chid}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(body)
    try:
        name = characters.set_voice_sample(cid, chid, tmp, ext.lower())
    except KeyError:
        raise HTTPException(404, "not_found") from None
    finally:
        tmp.unlink(missing_ok=True)
    return {"ok": True, "name": name}


def _dna_running(cid: str) -> bool:
    from factory.analysis.dna import is_running

    return is_running(cid)


def _dna_status(cid: str) -> str:
    from factory.analysis.dna import status

    return status(cid)


@app.post("/api/channels/{cid}/characters/extract")
def characters_extract(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    """Draft a character card from the channel's own videos (DNA). Starts the DNA study if needed."""
    from factory import characters
    from factory.analysis.dna import start_background

    cfg = _need_channel(user, cid)
    if not cfg.dna:
        if not _dna_running(cid):
            start_background(cid)
        return {"status": "dna_running"}
    card = characters.from_dna(cid)
    return {"status": "done" if card else "no_character", "card": _char_out(cid, card) if card else None}


@app.put("/api/channels/{cid}/refs")
async def ref_upload(cid: str, request: Request, user: User = Depends(active_user)) -> dict[str, Any]:
    """Owner's character image (raw body). First upload replaces the auto-picked frames; max 3."""
    from factory.analysis.dna import save_owner_ref, work_dir

    _need_channel(user, cid)
    body = await read_body(request, 15 * 1024 * 1024)
    if len(body) <= 1000:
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


REPORT_KINDS = ("audit", "daily", "weekly", "monthly", "yearly", "dna")


def _report_meta(cid: str, p: Path) -> dict[str, Any]:
    kind, _, day = p.stem.partition("-")
    out: dict[str, Any] = {"name": p.name, "kind": kind if kind in REPORT_KINDS else "other", "date": day}
    if kind == "audit":
        from factory.analysis.audit import summary

        out["audit"] = summary(cid, day)
    return out


@app.get("/api/channels/{cid}/reports")
def reports(cid: str, user: User = Depends(active_user)) -> list[dict[str, Any]]:
    _need_channel(user, cid)
    d = get_settings().reports_dir / cid
    files = sorted(d.glob("*.md"), key=lambda p: (p.stem.partition("-")[2], p.stat().st_mtime), reverse=True)
    return [_report_meta(cid, p) for p in files[:60]] if d.exists() else []


@app.get("/api/channels/{cid}/audit/status")
def audit_status(cid: str, user: User = Depends(active_user)) -> dict[str, Any]:
    """Panel polls this after «Yangi audit»: running / done (+ report name) / failed (+ error)."""
    _need_channel(user, cid)
    mine = [(k, j) for k, j in _jobs.items() if j["name"] == f"audit:{cid}"]
    if not mine:
        return {"state": "idle"}
    k, j = mine[-1]
    return {"state": j["state"], "error": j.get("error", ""), "report": j.get("result", "")}


@app.get("/api/channels/{cid}/reports/{name}")
def report(cid: str, name: str, user: User = Depends(active_user)) -> dict[str, Any]:
    _need_channel(user, cid)
    p = get_settings().reports_dir / cid / Path(name).name
    if p.suffix != ".md" or not p.exists():
        raise HTTPException(404, "not_found")
    key = f"report/{cid}/{p.name}"
    return dict(_report_meta(cid, p), text=p.read_text("utf-8"), download=f"/media/{key}?{sign_media(key)}")


@app.get("/media/report/{cid}/{name}")
def media_report(cid: str, name: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    """Signed .md download (Telegram's downloadFile cannot send auth headers)."""
    name = Path(name).name
    if not name.endswith(".md") or not verify_media(f"report/{cid}/{name}", exp, sig):
        raise HTTPException(403, "expired")
    p = get_settings().reports_dir / Path(cid).name / name
    if not p.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(p, media_type="text/markdown; charset=utf-8", filename=name)


@app.get("/api/jobs")
def jobs(_: User = Depends(admin_user)) -> dict[str, Any]:
    return dict(list(_jobs.items())[-20:])


@app.get("/media/char/{cid}/{chid}/{name}")
def media_char(cid: str, chid: str, name: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    from factory import characters

    if not re.fullmatch(r"(img_\d+\.jpg|voice\.\w{2,4})", name) or not verify_media(
        f"char/{cid}/{chid}/{name}", exp, sig
    ):
        raise HTTPException(403, "expired")
    try:
        p = characters.root(Path(cid).name) / chid / name
        characters.load(Path(cid).name, chid)
    except KeyError:
        raise HTTPException(404, "not_found") from None
    if not p.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(p)


@app.get("/media/ref/{cid}/{name}")
def media_ref(cid: str, name: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    from factory.analysis.dna import ref_dir

    if not re.fullmatch(r"ref_\d\.jpg", name) or not verify_media(f"ref/{cid}/{name}", exp, sig):
        raise HTTPException(403, "expired")
    p = ref_dir(Path(cid).name) / name
    if not p.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(p)


@app.get("/media/dub/{sid}/{lang}")
def dub_media(sid: str, lang: str, exp: int = Query(...), sig: str = Query(...)) -> FileResponse:
    if not re.fullmatch(r"[a-z]{2}", lang) or not verify_media(f"{sid}/dub/{lang}", exp, sig):
        raise HTTPException(403, "expired")
    p = get_settings().production_dir / Path(sid).name / "dub" / lang / "final.mp4"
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


def _public_base(request: Request) -> str:
    """The address the user opened the panel at (tunnel, LAN or localhost) — where Google should return."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    name = host.split(":")[0]
    lan = re.match(r"^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", name)
    local = name in ("localhost", "127.0.0.1") or bool(lan)
    proto = request.headers.get("x-forwarded-proto") or ("http" if local else "https")
    if host:
        return f"{proto}://{host}"
    return (kv_get("panel_url") or "").rsplit("/app", 1)[0]


@app.post("/api/oauth/start")
def oauth_start(body: OAuthStart, request: Request, user: User = Depends(active_user)) -> dict[str, Any]:
    from factory.channels import ChannelError, relay_mode, start_web_oauth

    if body.reconnect_id:
        _need_channel(user, body.reconnect_id)
    else:
        try:
            check_can_add_channel(user)
        except LimitReached:
            raise HTTPException(403, "limit_channels") from None
    try:
        url, state = start_web_oauth(body.reconnect_id, owner_id=user.id, return_base=_public_base(request))
    except ChannelError as e:
        raise HTTPException(400, str(e)) from None
    return {"url": url, "state": state, "auto": relay_mode()}


@app.get("/api/oauth/status")
def oauth_status(state: str = Query(..., max_length=300), _: User = Depends(active_user)) -> dict[str, Any]:
    """Polled by the panel while the user is on Google's consent screen."""
    from factory.channels import oauth_outcome

    return oauth_outcome(state) or {"pending": True}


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
        if not load_config(cid).dna and not _dna_running(cid):
            start_background(cid)
    except Exception:  # noqa: BLE001
        log.exception("DNA start %s", cid)


@app.get("/oauth/callback", response_class=HTMLResponse)
def oauth_callback(code: str = "", state: str = "", error: str = "") -> str:
    """Google (directly or through the relay) returns here after consent."""
    from factory.channels import ChannelError, complete_web_oauth, oauth_error_text, record_outcome

    if error:
        record_outcome(state, False, error=oauth_error_text(error))
        return _result_page(False, oauth_error_text(error))
    try:
        ch = complete_web_oauth(code, state)
    except (ChannelError, LimitReached, AccessDenied) as e:
        record_outcome(state, False, error=str(e))
        return _result_page(False, str(e))
    except Exception as e:  # noqa: BLE001
        log.error("oauth callback: %s", traceback.format_exc())
        record_outcome(state, False, error=type(e).__name__)
        return _result_page(False, type(e).__name__)
    record_outcome(state, True, title=ch.title, cid=ch.id)
    _learn_new_channel(ch.id)
    from factory.channel_config import load_config as _lc

    avatar = ""
    try:
        avatar = _lc(ch.id).avatar_url or ""
    except Exception:  # noqa: BLE001
        pass
    return _result_page(True, ch.title, avatar)


def _result_page(ok: bool, msg: str, avatar: str = "") -> str:
    from html import escape

    bot = kv_get("bot_username")
    tpl = (STATIC / "oauth_done.html").read_text("utf-8")
    vals = {
        "state": "ok" if ok else "bad",
        "title": "Kanal ulandi" if ok else "Ulanmadi",
        "msg": escape(msg),
        "avatar": f'<img class="av" src="{escape(avatar)}" alt="">' if avatar else "",
        "tg": f"https://t.me/{escape(bot)}" if bot else "",
    }
    for k, v in vals.items():
        tpl = tpl.replace("{{" + k + "}}", v)
    return tpl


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


# ---------------------------------------------------------------- studio (timeline editor)
from factory.studio.api import make_router as _studio_router  # noqa: E402

app.include_router(_studio_router(active_user))

from factory.montage.api import make_router as _montage_router  # noqa: E402

app.include_router(_montage_router(active_user))
