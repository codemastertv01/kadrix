"""SQLite storage via SQLModel."""

import threading
import uuid
from functools import lru_cache
from pathlib import Path

from pydantic import NaiveDatetime
from sqlalchemy import Engine
from sqlmodel import Field, Session, SQLModel, create_engine, select

from factory.settings import get_settings
from factory.timeutil import utcnow

SLOT_STATUSES = ("planned", "producing", "review", "scheduled", "published", "failed", "skipped")


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    telegram_id: str = Field(index=True, unique=True)
    first_name: str = ""
    username: str = ""
    language: str = "uz"
    role: str = "client"  # admin | client
    status: str = "pending"  # pending | active | blocked
    plan_id: str = "free"
    google_email: str = ""
    note: str = ""
    created_at: NaiveDatetime = Field(default_factory=utcnow)
    last_seen_at: NaiveDatetime = Field(default_factory=utcnow)


class Plan(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    max_channels: int = 1
    max_videos_month: int = 30
    allow_veo: bool = False
    price_uzs: int = 0
    price_usd: float = 0.0
    active: bool = True
    sort: int = 0


class Translation(SQLModel, table=True):
    key: str = Field(primary_key=True)
    lang: str = Field(primary_key=True)
    text: str = ""


class Channel(SQLModel, table=True):
    id: str = Field(primary_key=True)  # local slug, e.g. "moribitefood"
    owner_id: int | None = Field(default=None, index=True)  # User.id; None = platform admin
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


_init_lock = threading.Lock()


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
    with _init_lock:  # bot, panel and audit threads may all open a brand-new database at once
        SQLModel.metadata.create_all(engine)
        _migrate(engine)
        _seed(engine)
    return engine


def _migrate(engine: Engine) -> None:
    """Tiny forward-only migrations for SQLite (create_all never adds columns)."""
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as c:
        cols = {r[1] for r in c.exec_driver_sql("PRAGMA table_info(channel)")}
        if "owner_id" not in cols:
            c.exec_driver_sql("ALTER TABLE channel ADD COLUMN owner_id INTEGER")


DEFAULT_PLANS = [
    Plan(id="free", name="Free", max_channels=1, max_videos_month=30, allow_veo=False, sort=0),
    Plan(
        id="pro",
        name="Pro",
        max_channels=3,
        max_videos_month=120,
        allow_veo=True,
        price_uzs=490_000,
        price_usd=39,
        sort=1,
    ),
    Plan(
        id="business",
        name="Business",
        max_channels=10,
        max_videos_month=500,
        allow_veo=True,
        price_uzs=1_490_000,
        price_usd=119,
        sort=2,
    ),
]


def _seed(engine: Engine) -> None:
    with Session(engine) as s:
        if not s.exec(select(Plan)).first():
            for p in DEFAULT_PLANS:
                s.add(Plan.model_validate(p.model_dump()))
            s.commit()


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
