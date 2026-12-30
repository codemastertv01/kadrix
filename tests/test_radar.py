"""Stage 12 E: demand radar, 70/20/10 strategy, topic → slot. Network and YouTube are fakes."""

import json
from datetime import timedelta

import pytest

from factory.analysis import radar
from factory.db import PublishSlot, session
from factory.timeutil import utcnow
from test_library import FakeData, _v

CID = "moribitefood"
SUGGEST = {
    ("ramen", "yt"): ["ramen uyda", "ramen retsepti", "ramen tonkotsu"],
    ("ramen", "web"): ["ramen retsepti", "ramen narxi"],
    ("ramen qanday", "yt"): ["ramen qanday pishiriladi"],
    ("ovqat", "yt"): ["ovqat retseptlari", "koreys ovqat"],
}


@pytest.fixture
def net(monkeypatch):
    calls = []

    def fake_suggest(q, lang, timeout=6.0, source="yt"):
        calls.append((q, source))
        return SUGGEST.get((q, source), [])

    monkeypatch.setattr(radar, "suggest", fake_suggest)
    return calls


class FakeSearchData(FakeData):
    """Data client whose YouTube search returns young, fast videos for 'ramen uyda' (growing demand)."""

    def __init__(self, videos):
        super().__init__(videos)
        self.searches = []
        outer = self

        class Search:
            def list(self, q, **k):
                outer.searches.append(q)
                return type(
                    "R",
                    (),
                    {
                        "execute": lambda _s: {
                            "items": [{"id": {"videoId": f"s{q[:3]}{i}"}} for i in range(4)]
                        }
                    },
                )()

        self.yt = type("YT", (), {"search": lambda _s: Search()})()

    def videos(self, ids):
        if ids and ids[0].startswith("s"):
            young = ids[0].startswith("sram")
            age = 10 if young else 900
            return [
                _v(1, views=5000)
                | {"id": i, "published_at": (utcnow() - timedelta(days=age)).isoformat() + "Z"}
                for i in ids
            ]
        return super().videos(ids)


def _cfg(**kw):
    from factory.channel_config import load_config, save_config

    cfg = load_config(CID)
    cfg.niche, cfg.language = "ovqat", "uz"
    for k, v in kw.items():
        setattr(cfg, k, v)
    save_config(cfg)
    return cfg


def test_refresh_scores_labels_buckets_and_map(net):
    _cfg(radar_seeds=["ramen"])
    own = [_v(1, views=9000) | {"title": "Ramen uyda 5 daqiqada"}, _v(2, views=1000), _v(3, views=1200)]
    data = FakeSearchData(own)
    r = radar.refresh(CID, data=data)
    phrases = [x["phrase"] for x in r["topics"]]
    assert "ramen uyda" in phrases and len(phrases) == len(set(phrases))
    top = next(x for x in r["topics"] if x["phrase"] == "ramen uyda")
    assert "proven" in top["labels"] and top["bucket"] == "exploit" and top["own"] and top["own"] >= 1.2
    assert top["growth"] is not None and "growing" in top["labels"]
    retsept = next(x for x in r["topics"] if x["phrase"] == "ramen retsepti")
    assert (
        retsept["web"]
        and retsept["demand"] > next(x for x in r["topics"] if x["phrase"] == "ramen tonkotsu")["demand"]
    )
    assert len(data.searches) <= radar.MAX_SEARCHES
    assert r["sources"]["autocomplete"].startswith("ok") and r["sources"]["search"].startswith("ok")
    assert r["sources"]["trends"] == "—"  # never pretend we have Trends data
    assert all(0 <= x["score"] <= 100 for x in r["topics"]) and r["topics"] == sorted(
        r["topics"], key=lambda x: -x["score"]
    )
    assert r["map"] and r["map"][0]["name"] == "Ovqat"
    assert radar.cached(CID)["topics"][0]["phrase"] == r["topics"][0]["phrase"]


def test_refresh_survives_without_youtube(net, monkeypatch):
    _cfg(radar_seeds=["ramen"])

    def broken(*a, **k):
        raise RuntimeError("token yangilanmadi")

    monkeypatch.setattr("factory.analysis.library._clients", broken)
    monkeypatch.setattr("factory.youtube.auth.get_credentials", broken)
    r = radar.refresh(CID)
    assert (
        r["topics"] and r["sources"]["own"].startswith("error") and r["sources"]["search"].startswith("error")
    )


def test_competition_growth_and_gap():
    young_fast = [{"age_days": 5, "views": 50_000, "per_day": 10_000}] * 3
    old_weak = [{"age_days": 1000, "views": 3000, "per_day": 3}] * 7
    growth, gap = radar.competition(young_fast + old_weak)
    assert growth == 1.0 and gap == 0.7
    assert radar.competition([]) == (0.5, 0.5)


def _slot(bucket=None, hours=48, status="planned", video_id=""):
    from factory.pipeline import slot_dir

    s = PublishSlot(
        channel_id=CID,
        format="short",
        publish_at=utcnow() + timedelta(hours=hours),
        status=status,
        video_id=video_id,
    )
    with session() as db:
        db.add(s)
        db.commit()
        db.refresh(s)
    if bucket:
        d = slot_dir(s.id)
        d.mkdir(parents=True, exist_ok=True)
        (d / "idea.json").write_text(json.dumps({"ideas": [], "best": 0, "bucket": bucket}))
    return s


def test_pick_bucket_follows_the_mix():
    _cfg()
    assert radar.pick_bucket(CID) == "exploit"
    for _ in range(7):
        _slot("exploit", hours=-5)
    assert radar.pick_bucket(CID) == "adjacent"
    for _ in range(2):
        _slot("adjacent", hours=-5)
    assert radar.pick_bucket(CID) == "explore"
    _cfg(topic_mix={"exploit": 0, "adjacent": 100, "explore": 0})
    assert radar.pick_bucket(CID) == "adjacent"


def test_assign_topic_to_next_free_slot_and_ideas_use_it(net):
    from factory.content.ideas import generate_ideas
    from factory.pipeline import Production, get_slot, slot_dir

    _cfg(radar_seeds=["ramen"])
    radar.refresh(CID, use_search=False, data=FakeData([_v(1)]))
    busy = _slot("exploit", hours=10)  # already has an idea -> skipped
    later = _slot(hours=30)
    got = radar.assign(CID, "ramen uyda")
    assert got.id == later.id and busy.id != got.id
    topic = json.loads((slot_dir(later.id) / "topic.json").read_text())
    assert topic["phrase"] == "ramen uyda"
    prod = Production(get_slot(later.id))
    res = generate_ideas(prod.ctx, prod.dir, [])
    assert res["topic"] == "ramen uyda" and "ramen uyda" in res["ideas"][0]["title"]
    assert json.loads((prod.dir / "idea.json").read_text())["bucket"] == topic["bucket"]
    assert radar.assign(CID, "ramen uyda", fmt="long") is None  # no free long slot


def test_ideas_get_bucket_and_radar_topics_without_owner_choice(net):
    from factory.content.ideas import generate_ideas
    from factory.pipeline import Production, get_slot

    _cfg(radar_seeds=["ramen"])
    radar.refresh(CID, use_search=False, data=FakeData([_v(1)]))
    s = _slot()
    prod = Production(get_slot(s.id))
    strat = radar.strategy_for_slot(CID, prod.dir)
    assert strat["bucket"] == "exploit" and all("phrase" in x for x in strat["radar_topics"])
    assert generate_ideas(prod.ctx, prod.dir, [])["bucket"] == "exploit"


def test_bot_radar_view_and_assign(net, monkeypatch):
    from factory.notify import radar as rbot
    from test_library import _user
    from test_pack import FakeTG

    FakeTG.sent = []
    monkeypatch.setattr(rbot, "TelegramClient", FakeTG)
    _cfg(radar_seeds=["ramen"])
    user = _user()
    text, rows = rbot.view(user, CID)
    assert "Yangilash" in rows[-1][0][0] or "Yangilash" in str(rows)
    radar.refresh(CID, use_search=False, data=FakeData([_v(1)]))
    text, rows = rbot.view(user, CID)
    assert "1." in text and rows[0][0][1] == f"ra:{CID}:0"
    _slot(hours=20)
    assert "✅" in rbot.handle_callback(user, "ra", f"{CID}:0")
    assert rbot.handle_callback(user, "ra", f"{CID}:99") == "?"
    assert rbot.handle_callback(user, "ra", "nochannel:0") == "?"


def test_panel_radar_endpoints(net, monkeypatch):
    from fastapi.testclient import TestClient

    from factory.settings import get_settings

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    from factory.panel.app import app

    _cfg(radar_seeds=["ramen"])
    c, h = TestClient(app), {"X-Panel-Key": "k"}
    r = c.get(f"/api/channels/{CID}/radar", headers=h).json()
    assert r["never"] and r["topic_mix"]["exploit"] == 70
    radar.refresh(CID, use_search=False, data=FakeData([_v(1)]))
    assert (
        c.post(f"/api/channels/{CID}/radar/assign", headers=h, json={"phrase": "ramen uyda"}).status_code
        == 409
    )
    _slot(hours=20)
    res = c.post(f"/api/channels/{CID}/radar/assign", headers=h, json={"phrase": "ramen uyda"}).json()
    assert res["slot"] and res["format"] == "short"
    put = c.put(
        f"/api/channels/{CID}/config",
        headers=h,
        json={"data": {"topic_mix": {"exploit": 80, "adjacent": 15, "explore": 5}, "radar_seeds": ["sushi"]}},
    )
    assert put.status_code == 200
    r = c.get(f"/api/channels/{CID}/radar", headers=h).json()
    assert r["topic_mix"]["exploit"] == 80 and r["radar_seeds"] == ["sushi"] and r["topics"]


def test_seeds_from_a_long_channel_description():
    niche = "Welcome to MoriBiteFood — where anime magic meets food! Japanese comfort food (ramen, sushi)"
    cfg = _cfg(niche=niche)
    got = radar.phrases_of(cfg.niche, cfg)
    assert "japanese comfort food" in got and "ramen" in got
    assert not any("welcome" in g or "moribite" in g for g in got)


def test_hype_words_are_not_seeds():
    niche = (
        "Step into a cozy world of anime-inspired cooking, mouthwatering recipes, sizzling steaks, delicious "
        "meals, and beautiful cinematic food animations. Watch, enjoy, get inspired! Or kitchen scenes."
    )
    got = radar.phrases_of(niche, _cfg(niche=niche))
    assert "steaks" in got
    bad_ones = ("mouthwatering recipes", "delicious meals", "recipes", "watch", "get inspired")
    for bad in bad_ones:
        assert bad not in got
    assert not any(g.startswith("or ") for g in got)


def test_stale_running_flag_does_not_block_refresh(monkeypatch):
    from fastapi.testclient import TestClient

    from factory.db import kv_get, kv_set
    from factory.panel import app as appmod
    from factory.settings import get_settings

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    started = []
    monkeypatch.setattr(appmod, "start_radar", lambda cid: started.append(cid))
    kv_set(f"radar_status:{CID}", "running")  # left over from a process that was restarted
    c = TestClient(appmod.app)
    assert c.get(f"/api/channels/{CID}/radar", headers={"X-Panel-Key": "k"}).json()["status"] == ""
    assert kv_get(f"radar_status:{CID}") == ""
    c.post(f"/api/channels/{CID}/radar/refresh", headers={"X-Panel-Key": "k"})
    assert started == [CID]
