from datetime import date

from factory.reports.alerts import classify, due_reports
from factory.reports.base import period, run_report


class FakeAnalytics:
    def totals(self, start, end):
        days = (end - start).days + 1
        return {
            "views": 100 * days,
            "estimatedMinutesWatched": 50 * days,
            "averageViewDuration": 20,
            "net_subscribers": days,
            "likes": 1,
            "comments": 0,
            "shares": 0,
        }

    def traffic_sources(self, start, end):
        return [{"insightTrafficSourceType": "SHORTS", "views": 90}]


def test_periods():
    d = date(2026, 11, 9)  # Monday
    assert period("daily", d)[:2] == (date(2026, 11, 8), date(2026, 11, 8))
    assert period("weekly", d)[:2] == (date(2026, 11, 2), date(2026, 11, 8))
    assert period("monthly", d) == (
        date(2026, 10, 1),
        date(2026, 10, 31),
        date(2026, 9, 1),
        date(2026, 9, 30),
    )
    assert period("yearly", d)[:2] == (date(2025, 1, 1), date(2025, 12, 31))


def test_daily_report_uzbek(tmp_path):
    p = run_report("moribitefood", "daily", analytics=FakeAnalytics(), today=date(2026, 11, 9))
    text = p.read_text()
    assert "Kunlik hisobot" in text and "Ko'rishlar: 100" in text
    assert (tmp_path / "reports/moribitefood/daily-2026-11-08.json").exists()


def test_weekly_updates_learnings():
    run_report("moribitefood", "weekly", analytics=FakeAnalytics(), today=date(2026, 11, 9))


def test_alert_rules():
    assert classify(40, 100) == "low"
    assert classify(301, 100) == "high"
    assert classify(100, 100) is None


def test_report_timetable():
    from datetime import datetime

    assert due_reports(datetime(2026, 11, 9, 8, 59)) == []
    assert due_reports(datetime(2026, 11, 9, 9, 0)) == ["daily", "weekly"]
    assert due_reports(datetime(2027, 1, 1, 9, 0)) == ["daily", "monthly", "yearly"]
