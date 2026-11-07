"""Channel registry (local DB only - never touches YouTube data)."""

import re

from sqlmodel import select

from factory.channel_config import config_path, default_config, save_config
from factory.db import Channel, session
from factory.youtube.auth import creds_to_enc, run_oauth_flow
from factory.youtube.data import YouTubeDataClient


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())[:32] or "channel"


def add_channel(local_id: str | None = None) -> Channel:
    creds = run_oauth_flow()
    info = YouTubeDataClient(creds).my_channel()
    return upsert_channel(info["id"], info["snippet"]["title"], creds_to_enc(creds), local_id)


def upsert_channel(yt_id: str, title: str, token_enc: str, local_id: str | None = None) -> Channel:
    with session() as s:
        ch = s.exec(select(Channel).where(Channel.youtube_channel_id == yt_id)).first()
        if ch:
            ch.token_enc, ch.title = token_enc, title
        else:
            ch = Channel(
                id=local_id or slugify(title), youtube_channel_id=yt_id, title=title, token_enc=token_enc
            )
        s.add(ch)
        s.commit()
        s.refresh(ch)
    if not config_path(ch.id).exists():
        save_config(default_config(ch.id, title))
    return ch


def list_channels() -> list[Channel]:
    with session() as s:
        return list(s.exec(select(Channel).order_by(Channel.created_at)))


def remove_channel(local_id: str) -> bool:
    with session() as s:
        ch = s.get(Channel, local_id)
        if not ch:
            return False
        s.delete(ch)
        s.commit()
        return True
