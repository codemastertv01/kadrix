"""AI Montaj agent (brief → storyboard → edit+captions → YouTube package → private upload) and «Yaratish»."""

from __future__ import annotations

import json
import shutil
from datetime import timedelta

import pytest

from factory.content import create, repurpose
from factory.media import ffmpeg
from factory.montage import agent as ag
from factory.studio import store
from factory.timeutil import utcnow

HAVE_FFMPEG = bool(shutil.which("ffmpeg"))
WORDS = [
    {"word": w, "start": 0.2 + i * 0.4, "end": 0.5 + i * 0.4}
    for i, w in enumerate("salom bu sinov videosi".split())
]


def _video(path, secs=3, size="320x568"):
    ffmpeg.run(["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:d={secs}", "-f", "lavfi",
                "-i", f"sine=f=440:d={secs}", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-y", str(path)])  # fmt: skip
    return path


def _with_footage(tmp_path, n=2):
    p = ag.new(1, "t")
    for i in range(n):
        src = _video(tmp_path / f"src{i}.mp4")
        tmp = store.pdir(p["id"]) / "media" / f"_up_{i}.mp4"
        shutil.copyfile(src, tmp)
        a = store.add_asset(p, tmp, f"{i + 1}_kadr.mp4")
        p["assets"][a["id"]] = a
    store.save(p)
    return p["id"]


def test_message_routing_and_yes_words():
    assert ag.YES.match("ha, boshla") and ag.YES.match("Boshla!") and ag.YES.match("ok")
    assert not ag.YES.match("hamma sahnani qisqartir")
    p = ag.new(1, "x")
    assert ag.agent(p)["stage"] == "brief" and ag.agent(p)["chat"][0]["role"] == "ai"
    # brief without footage: the agent only notes it and asks for the video
    assert ag.message(p["id"], "60 soniyalik shorts qil") == "noted"
    a = ag.agent(store.load(p["id"]))
    assert a["brief"] == "60 soniyalik shorts qil" and a["chat"][-1]["role"] == "ai"
    with pytest.raises(ag.AgentError):
        ag.action(p["id"], "storyboard")  # no footage yet


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg")
def test_full_flow_storyboard_edit_package_publish(tmp_path, monkeypatch):
    monkeypatch.setattr(repurpose, "transcribe", lambda src, language=None: WORDS)
    pid = _with_footage(tmp_path)
    ag.set_settings(pid, {"aspect": "9:16", "target_s": 4, "channel": "moribitefood"})
    ag._update(pid, lambda p: ag.agent(p).update(brief="tez shorts, subtitr"))

    ag._do_storyboard(pid, "")
    a = ag.agent(store.load(pid))
    assert a["stage"] == "storyboard" and a["sb_version"] == 1
    card = a["chat"][-1]["card"]
    assert card["type"] == "storyboard" and card["scenes"] and card["scenes"][0]["thumb"]
    assert (store.pdir(pid) / "thumbs" / card["scenes"][0]["thumb"]).exists()

    ag._do_edit(pid)
    a = ag.agent(store.load(pid))
    assert a["stage"] == "review" and a["final"]["captions"] is True
    out = store.pdir(pid) / "out" / a["final"]["file"]
    info = ffmpeg.probe(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (int(v["width"]), int(v["height"])) == (1080, 1920)
    assert a["chat"][-1]["card"]["type"] == "video"

    ag._do_package(pid, "")
    a = ag.agent(store.load(pid))
    assert a["stage"] == "package" and a["package"]["title"] and a["thumb"]["file"]
    assert (store.pdir(pid) / "thumbs" / a["thumb"]["file"]).exists()
    ag.set_package(pid, {"title": "Yangi nom", "tags": "bir, #ikki, ,uch"})
    assert ag.agent(store.load(pid))["package"]["tags"] == ["bir", "ikki", "uch"]

    # YOUTUBE_UPLOAD=false → dry run, nothing leaves the machine
    ag._do_publish(pid, {"channel": "moribitefood"})
    a = ag.agent(store.load(pid))
    assert a["stage"] == "published" and a["published"]["video_id"].startswith("dry-")

    class Up:
        calls: list = []

        def upload(self, video, meta, when, synthetic):
            self.calls.append((meta, when, synthetic))
            return "VID123"

        def set_thumbnail(self, vid, thumb):
            self.calls.append(("thumb", vid))

    up = Up()
    when = (utcnow() + timedelta(days=2)).replace(tzinfo=None)
    local = (when + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")  # Tashkent = UTC+5
    ag._do_publish(pid, {"channel": "moribitefood", "publish_at": local}, uploader=up)
    meta, at, synthetic = up.calls[0]
    assert meta["title"] == "Yangi nom" and synthetic is False
    assert abs((at - when).total_seconds()) < 60
    assert up.calls[1] == ("thumb", "VID123")
    with pytest.raises(ag.AgentError):  # never twice
        ag._do_publish(pid, {"channel": "moribitefood"}, uploader=up)


def test_output_words_follow_cuts_and_speed():
    p = ag.new(1, "w")
    p["assets"]["a1"] = {"id": "a1", "kind": "video", "name": "a.mp4", "file": "a.mp4", "dur": 10.0,
                         "has_audio": True, "w": 100, "h": 100}  # fmt: skip
    p["timeline"]["clips"] = [{"id": "c1", "asset": "a1", "in": 2.0, "out": 6.0, "speed": 2.0}]
    store.save(p)
    f = store.pdir(p["id"]) / "cache" / "words_a1.json"
    words = [{"word": "x", "start": 1.0, "end": 1.5}, {"word": "y", "start": 4.0, "end": 4.4}]
    f.write_text(json.dumps(words))
    words = ag._output_words(store.load(p["id"]), {})
    assert words == [{"word": "y", "start": 1.0, "end": 1.2}]  # (4-2)/2 = 1.0; word before the cut dropped


def test_create_takes_free_slot_and_builds_pack(monkeypatch):
    from factory.db import PublishSlot, session

    s = PublishSlot(channel_id="moribitefood", format="short", publish_at=utcnow() + timedelta(days=1))
    with session() as db:
        db.add(s)
        db.commit()
        db.refresh(s)
    monkeypatch.setattr(create, "run_async", lambda sid: None)
    slot = create.start("moribitefood", "bubble tea uyda", "short", note="kulgili")
    assert slot.id == s.id
    topic = json.loads((create.slot_dir(s.id) / "topic.json").read_text())
    assert topic["phrase"] == "bubble tea uyda" and topic["note"] == "kulgili"
    create.build(s.id)
    sm = create.summary(s.id)
    assert all(sm["steps"].values()), sm["steps"]
    assert sm["title"]
    # the slot is taken now: the next topic gets a new slot a day later
    other = create.start("moribitefood", "ramen", "short")
    assert other.id != s.id and other.publish_at > s.publish_at
    assert [x["id"] for x in create.recent("moribitefood")] == [other.id, s.id]
