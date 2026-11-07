from datetime import UTC, datetime
from zoneinfo import ZoneInfo

TASHKENT = ZoneInfo("Asia/Tashkent")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def to_utc_naive(dt: datetime) -> datetime:
    """Store everything as naive UTC in SQLite."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(UTC).replace(tzinfo=None)


def to_local(dt_utc_naive: datetime, tz: str = "Asia/Tashkent") -> datetime:
    return dt_utc_naive.replace(tzinfo=UTC).astimezone(ZoneInfo(tz))


def fmt_local(dt_utc_naive: datetime, tz: str = "Asia/Tashkent") -> str:
    return to_local(dt_utc_naive, tz).strftime("%Y-%m-%d %H:%M")


def rfc3339(dt_utc_naive: datetime) -> str:
    return dt_utc_naive.replace(microsecond=0).isoformat() + "Z"
