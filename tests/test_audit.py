import json
from datetime import datetime

from factory.analysis import audit, audit_md
from factory.analysis.insights import analyze, tag_status, topic_words
from factory.settings import get_settings
from factory.timeutil import TASHKENT


def _v(i, title, views, when, dur=42, tags=("a", "b"), privacy="public"):
    return {
        "id": f"v{i}",
        "title": title,
        "published_at": when,
        "duration_s": dur,
        "format": "short",
        "views": views,
        "likes": views // 50,
        "comments": 1,
        "tags": list(tags),
        "privacy": privacy,
    }


def payload(day="2026-11-09"):
    videos = [
        _v(1, "Spicy Chicken Ramen 🍜 | Anime Cooking #Shorts", 1276, "2026-10-22T08:00:00Z"),
        _v(2, "Authentic Spicy Chicken Ramen 🍜 | Rich! #Shorts", 42, "2026-11-03T20:00:00Z", tags=()),
        _v(3, "Fluffy Pancakes 🥞 | Jiggly! #Shorts", 1197, "2026-10-26T19:00:00Z"),
        _v(4, "Lava Cake 🍫 | Gooey #Shorts", 300, "2026-11-04T08:00:00Z", tags=("a, b, c",)),
        _v(5, "Katsu Curry 🍛 | Crispy #Shorts", 250, "2026-11-04T12:00:00Z", dur=21),
        _v(6, "Bubble Tea 🧋 | Boba #Shorts", 90, "2026-11-04T16:00:00Z", dur=22),
        _v(7, "Takoyaki 🐙 | Octopus #Shorts", 0, "2026-11-08T10:00:00Z", privacy="private"),
        _v(8, "Sushi 🍣 | Beautiful #Shorts", 400, "2026-10-28T08:00:00Z"),
    ]
    totals = {
        "views": 3500,
        "estimatedMinutesWatched": 600,
        "averageViewDuration": 19,
        "averageViewPercentage": 44.0,
        "subscribersGained": 7,
        "subscribersLost": 2,
        "likes": 40,
        "comments": 8,
        "shares": 3,
        "impressionClickThroughRate": None,
    }
    traffic = [
        {"insightTrafficSourceType": "SHORTS", "views": 3300},
        {"insightTrafficSourceType": "YT_SEARCH", "views": 200},
    ]
    daily = [
        {"day": f"2026-10-{12 + i:02d}", "views": 50 + i * 10, "subscribersGained": 0} for i in range(20)
    ]
    return {
        "date": day,
        "channel": {
            "id": "UC1",
            "title": "MoriBite",
            "subscribers": 11,
            "total_views": 9695,
            "video_count": 8,
        },
        "analytics_28d": {"totals": totals, "traffic_sources": traffic},
        "daily_28d": daily,
        "video_analytics": [{"video": "v1", "averageViewPercentage": 61.5, "averageViewDuration": 25}],
        "videos": videos,
        "competitors": [],
    }


def test_topics_and_tags():
    assert topic_words("Spicy Chicken Ramen 🍜 | x") == topic_words("Authentic Chicken Ramen! | y")
    assert tag_status([]) == "none" and tag_status(["a, b, c"]) == "glued" and tag_status(["a", "b"]) == "ok"


def test_insights_find_the_real_problems():
    ins = analyze(payload())
    keys = {f["key"] for f in ins["findings"]}
    assert {"repeat", "crowded", "retention", "conversion", "tags", "private"} <= keys
    rep = ins["repeats"][0]
    assert rep["first"]["views"] == 1276 and rep["change_pct"] == -97
    assert ins["cadence"]["crowded"][0]["videos"] == 4  # 20:00 UTC = 01:00 Tashkent next day
    assert ins["tags"] == {"total": 7, "none": 1, "glued": 1, "ok": 5}
    assert 0 <= ins["score"]["total"] <= 100 and set(ins["score"]["parts"]) == set(audit_md.PART_UZ)
    v1 = next(v for v in ins["videos"] if v["id"] == "v1")
    assert v1["avg_view_pct"] == 61.5 and v1["status"] == "growing"
    assert next(v for v in ins["videos"] if v["id"] == "v7")["status"] == "private"


def test_markdown_has_charts_tables_and_plan():
    ins = analyze(payload())
    md = audit_md.render(ins, audit_md.fallback_narrative(ins))
    for part in (
        "# Kanal auditi — MoriBite",
        "```kpi",
        "```score",
        "type: column",
        "## Nimaga o'smayapti",
        "## Qayerda o'sish bor",
        "## Nima qilish kerak",
        "- [ ] ",
        "## Qanday videolar chiqarish kerak",
        "## Barcha videolar",
        "Spicy Chicken Ramen 🍜 \\| Anime Cooking",  # pipes in titles are escaped for tables
    ):
        assert part in md, part
    assert "1 276" in md  # Uzbek number format


def test_daily_audit_compares_with_yesterday(monkeypatch):
    monkeypatch.setattr(audit, "load_config", lambda cid: None)
    jp, _ = audit.write_report("moribitefood", payload("2026-11-08"))
    p = payload("2026-11-09")
    p["channel"]["subscribers"] = 14
    jp2, mp2 = audit.write_report("moribitefood", p)
    ins = json.loads(jp2.read_text("utf-8"))["insights"]
    assert ins["delta"]["since"] == "2026-11-08" and ins["delta"]["subscribers"] == 3
    assert "2026-11-08 dan beri" in mp2.read_text("utf-8")
    s = audit.summary("moribitefood", "2026-11-09")
    assert s["delta"] == 0 and len(s["findings"]) == 3


def test_run_daily_audits_once_per_day_and_notifies(monkeypatch):
    from factory.notify import events
    from factory.reports import alerts

    calls, sent = [], []

    def fake_run(cid):
        calls.append(cid)
        return audit.write_report(cid, payload())

    monkeypatch.setattr("factory.analysis.audit.run_audit", fake_run)
    monkeypatch.setattr(events, "notify_event", lambda *a, **k: sent.append((a, k)))
    early = datetime(2026, 11, 9, 7, 30, tzinfo=TASHKENT)
    assert alerts.run_daily_audits(["moribitefood"], early) == []
    morning = datetime(2026, 11, 9, 8, 10, tzinfo=TASHKENT)
    assert alerts.run_daily_audits(["moribitefood"], morning) == ["audit:moribitefood:2026-11-09"]
    assert alerts.run_daily_audits(["moribitefood"], morning) == []  # once per day
    assert calls == ["moribitefood"]
    (cid, event, link), fmt = sent[0]
    assert event == "audit_ready" and link == "report/moribitefood/audit-2026-11-09.md"
    assert "•" in fmt["issues"]


def test_failed_audit_retries_once(monkeypatch):
    from factory.reports import alerts

    n = []
    monkeypatch.setattr(
        "factory.analysis.audit.run_audit", lambda cid: n.append(1) or (_ for _ in ()).throw(OSError)
    )
    monkeypatch.setattr(alerts, "alert_once", lambda *a, **k: None)
    now = datetime(2026, 11, 9, 9, 0, tzinfo=TASHKENT)
    for _ in range(4):
        alerts.run_daily_audits(["x"], now)
    assert len(n) == 2


def test_panel_lists_and_downloads_audit(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PANEL_KEY", "localkey")
    get_settings.cache_clear()
    from factory.panel.app import app

    audit.write_report("moribitefood", payload())
    c, h = TestClient(app), {"X-Panel-Key": "localkey"}
    lst = c.get("/api/channels/moribitefood/reports", headers=h).json()
    assert lst[0]["kind"] == "audit" and lst[0]["date"] == "2026-11-09" and lst[0]["audit"]["score"] >= 0
    r = c.get("/api/channels/moribitefood/reports/audit-2026-11-09.md", headers=h).json()
    assert r["text"].startswith("# Kanal auditi") and r["download"].startswith("/media/report/")
    d = c.get(r["download"])
    assert d.status_code == 200 and d.text.startswith("# Kanal auditi")
    assert c.get("/media/report/moribitefood/audit-2026-11-09.md?exp=1&sig=x").status_code == 403
    assert c.get("/api/channels/moribitefood/audit/status", headers=h).json() == {"state": "idle"}
