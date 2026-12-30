"""Stage 12 D: channel library + per-video analytics (bot + Mini App). YouTube clients are fakes."""

from datetime import date, timedelta

import pytest

from factory.analysis import library as lib
from test_pack import FakeTG

TODAY = date.today()


def _v(i, fmt="short", views=1000, privacy="public"):
    return {
        "id": f"vid{i:08d}",
        "title": f"Pizza {i}",
        "published_at": (TODAY - timedelta(days=i)).isoformat() + "T10:00:00Z",
        "duration_s": 30 if fmt == "short" else 300,
        "format": fmt,
        "views": views,
        "likes": views // 20,
        "comments": 3,
        "tags": [],
        "privacy": privacy,
    }


class FakeData:
    def __init__(self, videos):
        self.vs, self.calls = videos, 0

    def my_channel(self):
        return {"contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}

    def recent_videos(self, ch, limit=200):
        self.calls += 1
        return [dict(v) for v in self.vs]

    def videos(self, ids):
        return [dict(v) for v in self.vs if v["id"] in ids]


class FakeAn:
    def __init__(self, curve):
        self.curve = curve

    def video_totals(self, vid, s, e):
        return {"views": 9000, "averageViewDuration": 21.0, "averageViewPercentage": 70.0, "likes": 400,
                "comments": 12, "shares": 30, "subscribersGained": 25, "subscribersLost": 5}  # fmt: skip

    def video_daily(self, vid, s, e):
        return [
            {"day": str(TODAY - timedelta(days=3 - i)), "views": v}
            for i, v in enumerate((5000, 3000, 700, 300))
        ]

    def video_retention(self, vid, s, e):
        return [{"elapsedVideoTimeRatio": x, "audienceWatchRatio": y} for x, y in self.curve]

    def video_traffic(self, vid, s, e):
        return [{"insightTrafficSourceType": "SHORTS", "views": 8000}, {"insightTrafficSourceType": "YT_SEARCH", "views": 1000}]  # noqa: E501

    def video_search_terms(self, vid, s, e):
        return [{"insightTrafficSourceDetail": "pepperoni pizza", "views": 300}]


# weak hook: 100% → 45% by 3 s of a 30 s short, then a sharp drop at 15 s and a re-watch bump at 24 s
CURVE = [
    (0.01, 1.0),
    (0.1, 0.45),
    (0.3, 0.42),
    (0.5, 0.40),
    (0.55, 0.25),
    (0.7, 0.22),
    (0.8, 0.28),
    (1.0, 0.2),
]


def test_library_cached_filtered_and_marks_produced_videos():
    from factory.db import PublishSlot, session
    from factory.timeutil import utcnow

    with session() as s:
        s.add(
            PublishSlot(
                channel_id="moribitefood", format="short", publish_at=utcnow(), video_id="vid00000002"
            )
        )
        s.commit()
    data = FakeData(
        [_v(1, views=100), _v(2, views=5000), _v(3, "long", 800), _v(4, views=50, privacy="private")]
    )
    got = lib.library("moribitefood", data=data)
    assert got["median"] == {"short": 2550, "long": 800}  # private videos don't count
    assert next(v for v in got["videos"] if v["id"] == "vid00000002")["slot"]
    lib.library("moribitefood", data=data)
    assert data.calls == 1  # cached
    assert [v["id"] for v in lib.filtered(got, "short", "views")][:2] == ["vid00000002", "vid00000001"]
    assert [v["id"] for v in lib.filtered(got, "long")] == ["vid00000003"]
    assert lib.filtered(got, q="PIZZA 4")[0]["id"] == "vid00000004"


def test_report_finds_weak_hook_drop_rewatch_and_writes_takeaways():
    data = FakeData([_v(1, views=9000), _v(2, views=1000), _v(3, views=1000)])
    rep = lib.report("moribitefood", "vid00000001", lang="uz", clients=(data, FakeAn(CURVE)))
    s = rep["stats"]
    assert s["kept_3s"] == pytest.approx(0.45, abs=0.01)
    assert s["drop"]["at_s"] == 15.0 and s["drop"]["pct"] == 15.0
    assert 24 in s["rewatch_s"] and s["vs_median"] == 9.0 and s["subs"] == 20 and s["first48h"] == 8000
    assert s["traffic"][0] == {"type": "SHORTS", "pct": 88.9}
    assert s["search_terms"][0]["term"] == "pepperoni pizza"
    text = " ".join(rep["takeaways"])
    assert "55%" in text and "hook" in text.lower() and "15.0-soniyada" in text and "9.0×" in text
    again = lib.report("moribitefood", "vid00000001", lang="uz", clients=(None, None))  # cache, no API calls
    assert again["stats"]["views"] == 9000


def test_takeaways_in_russian_and_little_data():
    f = lib.compute(_v(1), {}, [], [], [], 0)
    assert lib.rule_takeaways(f, "short", "ru") == ["Данных пока мало — загляните через 2–3 дня."]
    assert (
        lib.source_name("SHORTS", "ru") == "Лента Shorts" and lib.source_name("NEW_KIND", "uz") == "New Kind"
    )


def test_chart_png(tmp_path):
    from PIL import Image

    data = FakeData([_v(1)])
    rep = lib.report("moribitefood", "vid00000001", clients=(data, FakeAn(CURVE)))
    out = lib.chart_png(rep, tmp_path / "c.png")
    assert Image.open(out).size == (1200, 820)
    rep["stats"]["curve"], rep["stats"]["daily"] = [], []
    lib.chart_png(rep, tmp_path / "empty.png")  # no data yet -> still an image


def _user(tid=91):
    from factory.db import Channel, session
    from factory.users import get_or_create, update_user

    user, _ = get_or_create({"id": tid, "first_name": "Ega"})
    user = update_user(user.id, status="active", role="admin")
    with session() as s:
        if not s.get(Channel, "moribitefood"):
            s.add(Channel(id="moribitefood", title="Mori Bite", youtube_channel_id="UC1", token_enc="x"))
            s.commit()
    return user


def test_bot_list_filters_pages_and_card(monkeypatch):
    from factory.notify import videos

    FakeTG.sent = []
    monkeypatch.setattr(videos, "TelegramClient", FakeTG)
    vs = [_v(i, "short" if i % 3 else "long", views=i * 100) for i in range(1, 21)]
    monkeypatch.setattr(lib, "_clients", lambda cid: (FakeData(vs), FakeAn(CURVE)))
    user = _user()
    text, rows = videos.list_view(user, "moribitefood", 0, "sv")
    assert "Mori Bite" in text and "20" in text
    vids = [r[0] for r in rows if r[0][1].startswith("yv:")]
    assert len(vids) == 8 and vids[0][1] == "yv:moribitefood:vid00000020"  # most viewed short first
    assert all(len(b[1].encode()) <= 64 for r in rows for b in r)
    assert any(b[1] == "yl:moribitefood:1:sv" for r in rows for b in r)  # next page
    videos.send_list(user)
    assert FakeTG.sent[-1][0] == "send" and "Mori Bite" in FakeTG.sent[-1][1]

    class Sync:
        def __init__(self, target, **_k):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(videos.threading, "Thread", Sync)
    assert videos.handle_callback(user, "yv", "moribitefood:vid00000020", {}).startswith("⏳")
    kind, path, buttons = FakeTG.sent[-1]
    assert kind == "file" and path.endswith("vid00000020.png")
    assert buttons[0][0][1] == "url:https://youtu.be/vid00000020"
    assert videos.handle_callback(user, "yv", "someoneelse:vid00000020", {}) in (
        "?",
        "⏳ Analitika yuklanmoqda…",
    )


def test_link_buttons_are_plain_urls():
    from factory.notify.telegram import _kb

    kb = _kb([[("YT", "url:https://youtu.be/x"), ("App", "https://p/app"), ("cb", "yl:-")]])[
        "inline_keyboard"
    ][0]
    assert (
        kb[0] == {"text": "YT", "url": "https://youtu.be/x"}
        and "web_app" in kb[1]
        and "callback_data" in kb[2]
    )


def test_panel_library_and_video_endpoints(monkeypatch):
    from fastapi.testclient import TestClient

    from factory.settings import get_settings

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    from factory.panel.app import app

    _user()
    monkeypatch.setattr(
        lib, "_clients", lambda cid: (FakeData([_v(1, views=900), _v(2, "long")]), FakeAn(CURVE))
    )
    c, h = TestClient(app), {"X-Panel-Key": "k"}
    r = c.get("/api/channels/moribitefood/library?fmt=short", headers=h).json()
    assert r["total"] == 2 and [v["id"] for v in r["videos"]] == ["vid00000001"]
    rep = c.get("/api/channels/moribitefood/library/vid00000001", headers=h).json()
    assert rep["stats"]["curve"] and rep["takeaways"] and rep["stats"]["traffic"][0]["label"]
    assert c.get("/api/channels/moribitefood/library/bad!id", headers=h).status_code == 422
    assert c.get("/api/channels/moribitefood/library/zzzzzzzzzzz", headers=h).status_code == 404
