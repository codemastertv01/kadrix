from datetime import date, datetime, timedelta

from sqlmodel import select

from factory.channel_config import ScheduleConfig, ScheduleRule, load_config
from factory.db import PublishSlot, session
from factory.schedule.slots import expected_slots, regenerate
from factory.timeutil import to_local


def test_example_yaml_slots_in_tashkent():
    cfg = load_config("moribitefood").schedule
    start = date(2026, 11, 9)  # Monday
    slots = expected_slots(cfg, start, 7)
    local = [(f, to_local(t).strftime("%a %H:%M")) for f, t in slots]
    # 7 shorts at 00:00 + long Mon(12:00, 18:00), Wed 12:00, Fri 12:00 (Mon 12:00 deduped)
    assert sum(1 for f, _ in local if f == "short") == 7
    longs = [x for f, x in local if f == "long"]
    assert longs == ["Mon 12:00", "Mon 18:00", "Wed 12:00", "Fri 12:00"]
    assert all(x.endswith("00:00") for f, x in local if f == "short")


def test_utc_conversion_no_dst():
    cfg = ScheduleConfig(rules=[ScheduleRule(format="short", weekdays=[1, 2, 3, 4, 5, 6, 7],
                                             times=["00:00", "18:00"])])
    for d in (date(2026, 1, 15), date(2026, 7, 15)):  # winter & summer: always UTC+5
        slots = expected_slots(cfg, d, 1)
        assert [t for _, t in slots] == [datetime(d.year, d.month, d.day - 1, 19, 0),
                                         datetime(d.year, d.month, d.day, 13, 0)]


def test_multiple_times_per_day():
    cfg = ScheduleConfig(rules=[ScheduleRule(format="long", weekdays=[3], times=["09:00", "12:00", "21:00"])])
    assert len(expected_slots(cfg, date(2026, 11, 11), 1)) == 3


def test_regen_keeps_slots_in_production():
    today = datetime.now().date() + timedelta(days=1)
    r1 = regenerate("moribitefood", 14, today)
    assert r1["added"] > 0
    with session() as s:
        busy = s.exec(select(PublishSlot)).first()
        busy.status, busy.step = "producing", "script"
        s.add(busy)
        s.commit()
        busy_id = busy.id
    # change rules: remove everything
    from factory.channel_config import save_config

    cfg = load_config("moribitefood")
    cfg.schedule.rules = [ScheduleRule(format="short", weekdays=[7], times=["10:00"])]
    save_config(cfg)
    regenerate("moribitefood", 14, today)
    with session() as s:
        assert s.get(PublishSlot, busy_id) is not None
        planned = [x for x in s.exec(select(PublishSlot)).all() if x.status == "planned"]
        assert all(to_local(x.publish_at).isoweekday() == 7 for x in planned)


def test_regen_is_idempotent():
    today = datetime.now().date() + timedelta(days=1)
    regenerate("moribitefood", 14, today)
    assert regenerate("moribitefood", 14, today)["added"] == 0
