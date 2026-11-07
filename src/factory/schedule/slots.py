"""Turn schedule rules into concrete publish_slot rows (stored UTC)."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlmodel import select

from factory.channel_config import ScheduleConfig, load_config
from factory.db import PublishSlot, session
from factory.timeutil import to_utc_naive, utcnow


def expected_slots(cfg: ScheduleConfig, start: date, days: int = 14) -> list[tuple[str, datetime]]:
    """Unique (format, publish_at_utc) for [start, start+days). Duplicates across rules merge."""
    tz = ZoneInfo(cfg.timezone)
    out: set[tuple[str, datetime]] = set()
    for i in range(days):
        d = start + timedelta(days=i)
        for rule in cfg.rules:
            if d.isoweekday() not in rule.weekdays:
                continue
            for t in rule.times:
                h, m = map(int, t.split(":"))
                local = datetime.combine(d, time(h, m), tzinfo=tz)
                out.add((rule.format, to_utc_naive(local)))
    return sorted(out, key=lambda x: (x[1], x[0]))


def regenerate(channel_id: str, days: int = 14, today: date | None = None) -> dict[str, int]:
    """Create missing future slots; drop only untouched 'planned' slots no longer in the rules."""
    cfg = load_config(channel_id).schedule
    tz = ZoneInfo(cfg.timezone)
    today = today or datetime.now(tz).date()
    now = utcnow()
    wanted = {k for k in expected_slots(cfg, today, days) if k[1] > now}
    added = removed = 0
    with session() as s:
        existing = list(
            s.exec(
                select(PublishSlot).where(PublishSlot.channel_id == channel_id, PublishSlot.publish_at > now)
            )
        )
        have = {(x.format, x.publish_at) for x in existing}
        for slot in existing:
            if (slot.format, slot.publish_at) not in wanted and slot.status == "planned" and not slot.step:
                s.delete(slot)
                removed += 1
        for fmt, at in sorted(wanted - have, key=lambda x: x[1]):
            s.add(PublishSlot(channel_id=channel_id, format=fmt, publish_at=at))
            added += 1
        s.commit()
    return {"added": added, "removed": removed, "kept": len(have & wanted)}


def upcoming(channel_id: str | None = None, days: int = 14) -> list[PublishSlot]:
    now = utcnow()
    with session() as s:
        q = select(PublishSlot).where(
            PublishSlot.publish_at > now - timedelta(hours=1),
            PublishSlot.publish_at < now + timedelta(days=days),
        )
        if channel_id:
            q = q.where(PublishSlot.channel_id == channel_id)
        return list(s.exec(q.order_by(PublishSlot.publish_at)))
