"""YouTube Data API quota accounting (10,000 units/day per Google project, resets at Pacific midnight).

Every Data API call site records its cost here so the admin panel can show daily usage
before Google starts refusing uploads."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from factory.db import kv_get, kv_set

DAILY_LIMIT = 10_000
COST = {"upload": 1600, "thumbnail": 50, "list": 1, "search": 100}
PACIFIC = ZoneInfo("America/Los_Angeles")


def quota_day(now: datetime | None = None) -> str:
    return (now or datetime.now(PACIFIC)).astimezone(PACIFIC).strftime("%Y-%m-%d")


def add(kind: str, units: int | None = None) -> None:
    """Record one call. Never raises: accounting must not break uploads."""
    try:
        key = "quota:" + quota_day()
        d = json.loads(kv_get(key) or "{}")
        n = COST.get(kind, 1) if units is None else units
        d["total"] = d.get("total", 0) + n
        by = d.setdefault("by", {})
        by[kind] = by.get(kind, 0) + n
        kv_set(key, json.dumps(d))
    except Exception:  # noqa: BLE001
        pass


def day(day_str: str) -> dict:
    return json.loads(kv_get("quota:" + day_str) or "{}")


def history(days: int = 14, now: datetime | None = None) -> list[dict]:
    end = (now or datetime.now(PACIFIC)).astimezone(PACIFIC)
    out = []
    for i in range(days - 1, -1, -1):
        ds = (end - timedelta(days=i)).strftime("%Y-%m-%d")
        d = day(ds)
        out.append({"day": ds, "units": d.get("total", 0), "by": d.get("by", {})})
    return out


def resets_in_hours(now: datetime | None = None) -> float:
    n = (now or datetime.now(PACIFIC)).astimezone(PACIFIC)
    nxt = (n + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return round((nxt - n).total_seconds() / 3600, 1)
