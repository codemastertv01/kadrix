"""Users, roles, plans, ownership and per-user notifications."""

from datetime import datetime
from typing import Any

from sqlmodel import func, select

from factory.db import Channel, Plan, PublishSlot, User, kv_get, kv_set, session
from factory.settings import get_settings
from factory.timeutil import TASHKENT, to_utc_naive, utcnow

LANGS_DEFAULT = ("uz", "ru", "en")


class AccessDenied(RuntimeError):
    pass


class LimitReached(RuntimeError):
    pass


# ---------------------------------------------------------------- settings
def registration_mode() -> str:
    """auto = new users active immediately; approval = admin must activate."""
    return kv_get("registration_mode", "approval")


def default_plan() -> str:
    return kv_get("default_plan", "free")


def set_platform_setting(key: str, value: str) -> None:
    if key not in ("registration_mode", "default_plan", "oauth_mode", "support_contact", "contact_email"):
        raise ValueError(key)
    kv_set(key, value)


# ---------------------------------------------------------------- users
def _guess_lang(code: str | None) -> str:
    code = (code or "").lower()[:2]
    return code if code in LANGS_DEFAULT else ("ru" if code in ("kk", "ky", "tg", "be", "uk") else "uz")


def is_owner_tg(telegram_id: str) -> bool:
    return bool(telegram_id) and telegram_id == get_settings().telegram_chat_id


def get_or_create(tg: dict[str, Any]) -> tuple[User, bool]:
    """From a Telegram user dict. Returns (user, created). The bot owner is always an active admin."""
    tid = str(tg["id"])
    with session() as s:
        u = s.exec(select(User).where(User.telegram_id == tid)).first()
        created = u is None
        if created:
            u = User(
                telegram_id=tid,
                language=_guess_lang(tg.get("language_code")),
                status="active" if registration_mode() == "auto" else "pending",
                plan_id=default_plan(),
            )
        u.first_name = tg.get("first_name", u.first_name) or u.first_name
        u.username = tg.get("username", u.username) or u.username
        u.last_seen_at = utcnow()
        if is_owner_tg(tid):
            u.role, u.status = "admin", "active"
            if created:
                u.plan_id = "business"
        s.add(u)
        s.commit()
        s.refresh(u)
    return u, created


def owner_admin() -> User:
    """The platform owner (TELEGRAM_CHAT_ID), created on demand. Used for local panel-key access."""
    tid = get_settings().telegram_chat_id or "local-admin"
    u, _ = get_or_create({"id": tid, "first_name": "Admin"})
    if u.role != "admin":
        update_user(u.id, role="admin", status="active")
        u = get_user(u.id)
    return u


def get_user(uid: int) -> User:
    with session() as s:
        u = s.get(User, uid)
        if not u:
            raise KeyError(uid)
        return u


def find_by_telegram(tid: str) -> User | None:
    with session() as s:
        return s.exec(select(User).where(User.telegram_id == str(tid))).first()


def update_user(uid: int, **fields: Any) -> User:
    allowed = {"status", "role", "plan_id", "language", "note", "google_email", "first_name"}
    with session() as s:
        u = s.get(User, uid)
        if not u:
            raise KeyError(uid)
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(k)
            if k == "status" and v not in ("pending", "active", "blocked"):
                raise ValueError(v)
            if k == "role" and v not in ("admin", "client"):
                raise ValueError(v)
            if k == "plan_id" and not s.get(Plan, v):
                raise ValueError(v)
            setattr(u, k, v)
        if is_owner_tg(u.telegram_id):  # the owner can never lock themselves out
            u.role, u.status = "admin", "active"
        s.add(u)
        s.commit()
        s.refresh(u)
        return u


def list_users(q: str = "", status: str = "") -> list[User]:
    with session() as s:
        stmt = select(User).order_by(User.created_at.desc())
        if status:
            stmt = stmt.where(User.status == status)
        rows = list(s.exec(stmt))
    if q:
        ql = q.lower().lstrip("@")
        rows = [
            u for u in rows if ql in f"{u.first_name} {u.username} {u.telegram_id} {u.google_email}".lower()
        ]
    return rows


def user_ids_for_broadcast(segment: str) -> list[str]:
    with session() as s:
        stmt = select(User).where(User.status != "blocked")
        if segment in ("active", "pending"):
            stmt = stmt.where(User.status == segment)
        elif segment.startswith("plan:"):
            stmt = stmt.where(User.plan_id == segment[5:])
        return [u.telegram_id for u in s.exec(stmt) if u.telegram_id.isdigit()]


# ---------------------------------------------------------------- plans & limits
def get_plan(plan_id: str) -> Plan:
    with session() as s:
        return s.get(Plan, plan_id) or s.get(Plan, "free") or Plan(id="free", name="Free")


def list_plans(include_inactive: bool = True) -> list[Plan]:
    with session() as s:
        rows = list(s.exec(select(Plan).order_by(Plan.sort)))
    return rows if include_inactive else [p for p in rows if p.active]


def save_plan(data: dict[str, Any]) -> Plan:
    p = Plan.model_validate(data)
    with session() as s:
        s.merge(p)
        s.commit()
    return p


def channels_of(user: User) -> list[str]:
    with session() as s:
        stmt = select(Channel.id)
        if user.role != "admin":
            stmt = stmt.where(Channel.owner_id == user.id)
        return list(s.exec(stmt))


def can_access_channel(user: User, channel_id: str) -> bool:
    if user.role == "admin":
        return True
    with session() as s:
        ch = s.get(Channel, channel_id)
        return bool(ch and ch.owner_id == user.id)


def require_channel(user: User, channel_id: str) -> None:
    if not can_access_channel(user, channel_id):
        raise AccessDenied(channel_id)


def check_can_add_channel(user: User, youtube_channel_id: str | None = None) -> None:
    if user.role == "admin":
        return
    with session() as s:
        if youtube_channel_id:
            existing = s.exec(select(Channel).where(Channel.youtube_channel_id == youtube_channel_id)).first()
            if existing and existing.owner_id not in (None, user.id):
                raise AccessDenied("channel_taken")
            if existing:
                return  # reconnecting own channel
        n = s.exec(select(func.count()).select_from(Channel).where(Channel.owner_id == user.id)).one()
    if n >= get_plan(user.plan_id).max_channels:
        raise LimitReached("max_channels")


def channel_owner(channel_id: str) -> User | None:
    with session() as s:
        ch = s.get(Channel, channel_id)
        if ch and ch.owner_id:
            return s.get(User, ch.owner_id)
    return None


def videos_this_month(user_id: int) -> int:
    start = to_utc_naive(datetime.now(TASHKENT).replace(day=1, hour=0, minute=0, second=0, microsecond=0))
    with session() as s:
        ids = list(s.exec(select(Channel.id).where(Channel.owner_id == user_id)))
        if not ids:
            return 0
        return s.exec(
            select(func.count())
            .select_from(PublishSlot)
            .where(
                PublishSlot.channel_id.in_(ids),
                PublishSlot.created_at >= start,
                PublishSlot.status.in_(["review", "scheduled", "published"]),
            )
        ).one()


def check_production_allowed(channel_id: str) -> dict[str, Any]:
    """Raise LimitReached/AccessDenied when the owner may not produce. Returns plan flags."""
    owner = channel_owner(channel_id)
    if owner is None or owner.role == "admin":
        return {"allow_veo": True}
    if owner.status != "active":
        raise AccessDenied(f"user_{owner.status}")
    plan = get_plan(owner.plan_id)
    if videos_this_month(owner.id) >= plan.max_videos_month:
        raise LimitReached("max_videos_month")
    return {"allow_veo": plan.allow_veo}


# ---------------------------------------------------------------- notifications
def owner_chat(channel_id: str) -> str:
    u = channel_owner(channel_id)
    if u and u.status == "active" and u.telegram_id.isdigit():
        return u.telegram_id
    return get_settings().telegram_chat_id


def admin_chats() -> list[str]:
    with session() as s:
        ids = [
            u.telegram_id for u in s.exec(select(User).where(User.role == "admin", User.status == "active"))
        ]
    owner = get_settings().telegram_chat_id
    return sorted({i for i in [*ids, owner] if i and i.isdigit()})
