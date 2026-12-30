"""Channel registry: connect (CLI or web OAuth), pause, reconnect, delete.

Deleting only touches local data and revokes our own access token; nothing on YouTube is deleted.
"""

import os
import re
import secrets
import shutil
import time
import urllib.parse
import urllib.request
from typing import Any

from sqlmodel import select

from factory.channel_config import config_path, default_config, load_config, save_config
from factory.db import Channel, PublishSlot, session
from factory.settings import get_settings
from factory.timeutil import utcnow
from factory.youtube.auth import SCOPES, creds_from_enc, creds_to_enc, run_oauth_flow
from factory.youtube.data import YouTubeDataClient

OAUTH_TTL_S = 15 * 60
_pending: dict[str, dict[str, Any]] = {}


class ChannelError(RuntimeError):
    pass


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())[:32] or "channel"


def _finish_connect(creds, local_id: str | None, owner_id: int | None = None) -> Channel:
    info = YouTubeDataClient(creds).my_channel()
    sn = info["snippet"]
    avatar = (sn.get("thumbnails", {}).get("medium") or sn.get("thumbnails", {}).get("default") or {}).get(
        "url", ""
    )
    if owner_id is not None:
        from factory.users import check_can_add_channel, get_user

        check_can_add_channel(get_user(owner_id), info["id"])
    return upsert_channel(
        info["id"],
        sn["title"],
        creds_to_enc(creds),
        local_id,
        avatar=avatar,
        handle=sn.get("customUrl", ""),
        owner_id=owner_id,
    )


def add_channel(local_id: str | None = None) -> Channel:
    """CLI flow (opens a browser on this computer)."""
    return _finish_connect(run_oauth_flow(), local_id)


def upsert_channel(
    yt_id: str,
    title: str,
    token_enc: str,
    local_id: str | None = None,
    avatar: str = "",
    handle: str = "",
    owner_id: int | None = None,
) -> Channel:
    with session() as s:
        ch = s.exec(select(Channel).where(Channel.youtube_channel_id == yt_id)).first()
        if ch:
            ch.token_enc, ch.title = token_enc, title
        else:
            base = local_id or slugify(title)
            cid, n = base, 2
            while s.get(Channel, cid) or (config_path(cid).exists() and not local_id):
                cid, n = f"{base}{n}", n + 1
            ch = Channel(
                id=cid, youtube_channel_id=yt_id, title=title, token_enc=token_enc, owner_id=owner_id
            )
        s.add(ch)
        s.commit()
        s.refresh(ch)
    from factory.db import kv_set

    kv_set(f"stats:{ch.id}", "")  # drop the cached "access expired" state right away
    cfg = load_config(ch.id) if config_path(ch.id).exists() else default_config(ch.id, title)
    cfg.avatar_url = avatar or cfg.avatar_url
    cfg.handle = handle or cfg.handle
    save_config(cfg)
    return ch


# ---------------------------------------------------------------- web OAuth (panel / Mini App)
# Two modes:
#  * relay (preferred): a "Web application" OAuth client redirects to a fixed relay page
#    (deploy/oauth-relay, a free Cloudflare Worker). The panel's current public address travels in `state`,
#    and the relay forwards the browser to <panel>/oauth/callback — works from any device, no copy-paste.
#  * loopback (fallback): the "Desktop" client can only return to http://localhost:<port> (this computer).
def relay_mode() -> bool:
    s = get_settings()
    return bool(s.oauth_relay_url.strip()) and os.path.exists(s.google_web_client_secret_path)


def _redirect_uri(web: bool) -> str:
    if web:
        return get_settings().oauth_relay_url.strip().rstrip("/") + "/oauth/callback"
    return f"http://localhost:{get_settings().panel_port}/oauth/callback"


def _flow(state: str | None = None, web: bool = False):
    from google_auth_oauthlib.flow import Flow

    s = get_settings()
    path = s.google_web_client_secret_path if web else s.google_client_secret_path
    if not os.path.exists(path):
        raise ChannelError(f"{path} topilmadi")
    return Flow.from_client_secrets_file(path, scopes=SCOPES, redirect_uri=_redirect_uri(web), state=state)


def _b64(text: str) -> str:
    import base64

    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def start_web_oauth(
    reconnect_id: str | None = None, owner_id: int | None = None, return_base: str = ""
) -> tuple[str, str]:
    """(Google consent URL, state). Completes via /oauth/callback (directly or through the relay)."""
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["ts"] > OAUTH_TTL_S]:
        _pending.pop(k, None)
    for k in [k for k, v in _done.items() if now - v["ts"] > OAUTH_TTL_S]:
        _done.pop(k, None)
    web = relay_mode()
    flow = _flow(web=web)
    flow.code_verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(24)
    if web and return_base:
        state += "." + _b64(return_base.rstrip("/"))  # the relay reads this to find the panel
    url, state = flow.authorization_url(
        access_type="offline", prompt="consent select_account", include_granted_scopes="true", state=state
    )
    _pending[state] = {
        "verifier": flow.code_verifier,
        "local_id": reconnect_id,
        "owner_id": owner_id,
        "web": web,
        "ts": now,
    }
    return url, state


_done: dict[str, dict[str, Any]] = {}  # state -> outcome, polled by the panel ("connecting…" screen)


def oauth_outcome(state: str) -> dict[str, Any] | None:
    return _done.get(state)


def record_outcome(state: str, ok: bool, title: str = "", cid: str = "", error: str = "") -> None:
    if state:
        _done[state] = {"ok": ok, "title": title, "id": cid, "error": error, "ts": time.time()}


def complete_web_oauth(code: str, state: str) -> Channel:
    p = _pending.pop(state, None)
    if not p or time.time() - p["ts"] > OAUTH_TTL_S:
        raise ChannelError("Havola eskirgan. «Qayta ulash» ni yana bir bor bosing.")
    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
    flow = _flow(state, web=p.get("web", False))
    flow.code_verifier = p["verifier"]
    flow.fetch_token(code=code)
    return _finish_connect(flow.credentials, p["local_id"], p.get("owner_id"))


def complete_from_url(redirect_url: str) -> Channel:
    """Phone fallback: user pastes the localhost address the browser could not open."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(redirect_url.strip()).query)
    if q.get("error"):
        raise ChannelError(oauth_error_text(q["error"][0]))
    if not q.get("code") or not q.get("state"):
        raise ChannelError("Havolada 'code' yo'q. Brauzer manzil qatoridagi to'liq havolani nusxalang.")
    return complete_web_oauth(q["code"][0], q["state"][0])


def oauth_error_text(err: str) -> str:
    if err == "access_denied":
        return (
            "Google ruxsat bermadi. Agar 'has not completed the Google verification process' chiqqan bo'lsa, "
            "bu email Google Cloud → Audience → Test users ro'yxatida yo'q."
        )
    return f"Google xatosi: {err}"


# ---------------------------------------------------------------- management
def list_channels() -> list[Channel]:
    with session() as s:
        return list(s.exec(select(Channel).order_by(Channel.created_at)))


def set_active(local_id: str, active: bool) -> None:
    cfg = load_config(local_id)
    cfg.active = active
    save_config(cfg)
    if not active:  # drop untouched future slots; videos in progress / uploaded stay
        with session() as s:
            for x in s.exec(
                select(PublishSlot).where(
                    PublishSlot.channel_id == local_id,
                    PublishSlot.status == "planned",
                    PublishSlot.step == "",
                    PublishSlot.publish_at > utcnow(),
                )
            ):
                s.delete(x)
            s.commit()


def _revoke(token_enc: str) -> None:
    try:
        creds = creds_from_enc(token_enc)
        tok = creds.refresh_token or creds.token
        if tok:
            req = urllib.request.Request(
                "https://oauth2.googleapis.com/revoke",
                data=urllib.parse.urlencode({"token": tok}).encode(),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            urllib.request.urlopen(req, timeout=15).close()
    except Exception:  # noqa: BLE001 - best effort; local removal must still happen
        pass


def delete_channel(local_id: str, revoke: bool = True) -> dict[str, Any]:
    """Remove token + future unpublished slots; archive the YAML. YouTube itself is untouched."""
    removed_slots = 0
    with session() as s:
        ch = s.get(Channel, local_id)
        if ch:
            if revoke:
                _revoke(ch.token_enc)
            s.delete(ch)
        for x in s.exec(
            select(PublishSlot).where(
                PublishSlot.channel_id == local_id, PublishSlot.status.in_(["planned", "producing", "review"])
            )
        ):
            s.delete(x)
            removed_slots += 1
        s.commit()
    p = config_path(local_id)
    archived = ""
    if p.exists():
        dest = p.parent / "_archive"
        dest.mkdir(exist_ok=True)
        archived = str(shutil.move(str(p), dest / f"{local_id}-{utcnow():%Y%m%d%H%M%S}.yaml"))
    return {"removed_slots": removed_slots, "archived_config": archived, "had_token": bool(ch)}


def remove_channel(local_id: str) -> bool:
    """CLI: local token only (kept for backwards compatibility)."""
    with session() as s:
        ch = s.get(Channel, local_id)
        if not ch:
            return False
        s.delete(ch)
        s.commit()
        return True


def channel_stats(local_id: str) -> dict[str, Any] | None:
    """Live YouTube counters, cached for an hour (1 quota unit per refresh)."""
    import json

    from factory.db import kv_get, kv_set

    key = f"stats:{local_id}"
    cached = kv_get(key)
    if cached:
        d = json.loads(cached)
        if time.time() - d.get("ts", 0) < (3600 if d.get("token_ok") else 120):
            return d
    try:
        from factory.youtube.auth import get_credentials

        ch = YouTubeDataClient(get_credentials(local_id)).my_channel()
        st = ch["statistics"]
        d = {
            "ts": time.time(),
            "subscribers": int(st.get("subscriberCount", 0)),
            "views": int(st.get("viewCount", 0)),
            "videos": int(st.get("videoCount", 0)),
            "token_ok": True,
        }
    except Exception:  # noqa: BLE001
        d = {"ts": time.time(), "token_ok": False}
    kv_set(key, json.dumps(d))
    return d
