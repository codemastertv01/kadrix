"""Panel auth: Telegram Mini App initData (HMAC) or a local panel key. Media links are signed."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from factory.settings import get_settings

MAX_AGE_S = 24 * 3600


def allowed_ids() -> set[str]:
    s = get_settings()
    ids = {s.telegram_chat_id} | {x.strip() for x in s.panel_allowed_ids.split(",")}
    return {i for i in ids if i}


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


def check_request(init_data: str | None, panel_key: str | None) -> str | None:
    """Return a user label if allowed, else None."""
    s = get_settings()
    if panel_key and s.panel_key and hmac.compare_digest(panel_key, s.panel_key):
        return "local"
    user = verify_init_data(init_data or "", s.telegram_bot_token)
    if user and str(user.get("id")) in allowed_ids():
        return user.get("first_name") or str(user["id"])
    return None


def _media_secret() -> bytes:
    s = get_settings()
    return hashlib.sha256(("media:" + (s.panel_key or s.fernet_key)).encode()).digest()


def sign_media(path: str, ttl_s: int = 6 * 3600) -> str:
    exp = int(time.time()) + ttl_s
    sig = hmac.new(_media_secret(), f"{path}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"exp={exp}&sig={sig}"


def verify_media(path: str, exp: int, sig: str) -> bool:
    if exp < time.time():
        return False
    good = hmac.new(_media_secret(), f"{path}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(good, sig)
