"""Panel auth: Telegram Mini App initData (HMAC) or a local panel key. Media links are signed."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from factory.settings import get_settings

MAX_AGE_S = 24 * 3600


def verify_init_data(init_data: str, bot_token: str, now: float | None = None) -> dict | None:
    """Return the Telegram user dict if initData is authentic and fresh, else None."""
    if not init_data or not bot_token:
        return None
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        return None
    if (now or time.time()) - int(pairs.get("auth_date", "0")) > MAX_AGE_S:
        return None
    try:
        return json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError:
        return None


def resolve_user(init_data: str | None, panel_key: str | None):
    """Return the User for this request (any status), or None. Opening the Mini App registers a user."""
    from factory.users import get_or_create, owner_admin

    s = get_settings()
    if panel_key and s.panel_key and hmac.compare_digest(panel_key, s.panel_key):
        return owner_admin()
    tg = verify_init_data(init_data or "", s.telegram_bot_token)
    if tg and tg.get("id"):
        user, created = get_or_create(tg)
        if created and user.status == "pending":
            from factory.bot import notify_admins

            uname = f"@{user.username}" if user.username else ""
            notify_admins(
                "bot_new_user",
                [[("✅", f"ua:{user.id}"), ("⛔", f"ub:{user.id}")]],
                name=user.first_name,
                username=uname,
                id=user.telegram_id,
            )
        return user
    return None


def _media_secret() -> bytes:
    s = get_settings()
    return hashlib.sha256(("media:" + (s.panel_key or s.fernet_key)).encode()).digest()


def sign_media(path: str, ttl_s: int = 6 * 3600) -> str:
    exp = int(time.time()) + ttl_s
    sig = hmac.new(_media_secret(), f"{path}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"exp={exp}&sig={sig}"


def make_user_token(user_id: int, ttl_s: int = 12 * 3600) -> str:
    """Short-lived login for the same user on another address (Wi-Fi / localhost fast upload link)."""
    q = dict(x.split("=", 1) for x in sign_media(f"login:{user_id}", ttl_s).split("&"))
    return f"{user_id}.{q['exp']}.{q['sig']}"


def user_from_token(token: str | None) -> int | None:
    try:
        uid, exp, sig = (token or "").split(".")
        return int(uid) if verify_media(f"login:{int(uid)}", int(exp), sig) else None
    except ValueError:
        return None


def verify_media(path: str, exp: int, sig: str) -> bool:
    if exp < time.time():
        return False
    good = hmac.new(_media_secret(), f"{path}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(good, sig)
