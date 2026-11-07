"""SQLite storage via SQLModel."""

import uuid
from functools import lru_cache
from pathlib import Path

from pydantic import NaiveDatetime
from sqlalchemy import Engine
from sqlmodel import Field, Session, SQLModel, create_engine

from factory.settings import get_settings
from factory.timeutil import utcnow

SLOT_STATUSES = ("planned", "producing", "review", "scheduled", "published", "failed", "skipped")


class Channel(SQLModel, table=True):
    id: str = Field(primary_key=True)  # local slug, e.g. "moribitefood"
    youtube_channel_id: str = Field(index=True, unique=True)
    title: str
    token_enc: str  # Fernet-encrypted OAuth credentials JSON
    created_at: NaiveDatetime = Field(default_factory=utcnow)


class PublishSlot(SQLModel, table=True):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12], primary_key=True)
    channel_id: str = Field(index=True, foreign_key="channel.id")
    format: str  # short | long
    publish_at: NaiveDatetime = Field(index=True)  # naive UTC
    status: str = Field(default="planned", index=True)
    step: str = ""  # last completed pipeline step
    attempts: int = 0
    approval: str = ""  # "" | pending | approved | regenerate | skipped
    approval_sent_at: NaiveDatetime | None = None
    video_id: str = ""
    title: str = ""
    error: str = ""
    economy: bool = False
    created_at: NaiveDatetime = Field(default_factory=utcnow)
    updated_at: NaiveDatetime = Field(default_factory=utcnow)


class Spend(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    channel_id: str = Field(index=True)
    service: str
    amount_usd: float
    note: str = ""
    created_at: NaiveDatetime = Field(default_factory=utcnow, index=True)


class KV(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str = ""


class AlertLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True)  # dedupe key
    created_at: NaiveDatetime = Field(default_factory=utcnow)


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    return engine


def session() -> Session:
    return Session(get_engine(), expire_on_commit=False)


def kv_get(key: str, default: str = "") -> str:
    with session() as s:
        row = s.get(KV, key)
        return row.value if row else default


def kv_set(key: str, value: str) -> None:
    with session() as s:
        row = s.get(KV, key) or KV(key=key)
        row.value = value
        s.add(row)
        s.commit()
