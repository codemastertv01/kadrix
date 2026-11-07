"""Google OAuth for YouTube Data + Analytics. Tokens are stored Fernet-encrypted in SQLite."""

import json
import logging

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from factory.crypto import decrypt, encrypt
from factory.db import Channel, session
from factory.notify.telegram import notify_channel
from factory.settings import get_settings

log = logging.getLogger("factory")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


class TokenError(RuntimeError):
    pass


def run_oauth_flow() -> Credentials:
    from pathlib import Path

    from google_auth_oauthlib.flow import InstalledAppFlow

    path = Path(get_settings().google_client_secret_path)
    if not path.exists():
        raise FileNotFoundError(f"{path} topilmadi. README dagi 'Google Cloud sozlash' bo'limini bajaring.")
    flow = InstalledAppFlow.from_client_secrets_file(str(path), SCOPES)
    # prompt=consent guarantees a refresh_token
    return flow.run_local_server(port=0, prompt="consent", access_type="offline")


def creds_to_enc(creds: Credentials) -> str:
    return encrypt(creds.to_json())


def creds_from_enc(token_enc: str) -> Credentials:
    return Credentials.from_authorized_user_info(json.loads(decrypt(token_enc)), SCOPES)


def get_credentials(channel_id: str) -> Credentials:
    with session() as s:
        ch = s.get(Channel, channel_id)
        if not ch:
            raise TokenError(f"Kanal topilmadi: {channel_id}")
        creds = creds_from_enc(ch.token_enc)
        if creds.valid:
            return creds
        if not creds.refresh_token:
            raise TokenError(f"{channel_id}: refresh_token yo'q, qayta ulang")
        try:
            creds.refresh(Request())
        except RefreshError:
            msg = (
                f"⚠️ <b>{ch.title}</b> kanali tokeni yaroqsiz. Qayta ulang: "
                f"<code>factory channel add --id {channel_id}</code>\n"
                "(OAuth ilova 'Testing' rejimida bo'lsa token 7 kunda o'chadi.)"
            )
            notify_channel(channel_id, msg)
            log.error("token refresh failed for %s", channel_id)
            raise TokenError(f"{channel_id}: token yangilanmadi, qayta ulang") from None
        ch.token_enc = creds_to_enc(creds)
        s.add(ch)
        s.commit()
        return creds
