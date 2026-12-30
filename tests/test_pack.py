"""Stage 12 A/B: production pack (brief, image/video/thumbnail prompts, 🔄 stronger, feedback memory),
clips named by scene, cover intro, review extras and Studio import."""

import json
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

from factory.content import prompts
from factory.db import PublishSlot, session
from factory.pipeline import Production, flow_clip, get_slot
from factory.timeutil import utcnow


def _slot(scenes=(1, 2, 3)) -> str:
    s = PublishSlot(channel_id="moribitefood", format="short", publish_at=utcnow() + timedelta(hours=40))
    with session() as db:
        db.add(s)
        db.commit()
        db.refresh(s)
    p = Production(s)
    sb = {
        "scenes": [
            {
                "n": i,
                "kind": "flow",
                "duration_s": 8,
                "visual_prompt": f"Pizza scene {i}, cheese pull. Audio: sizzle.",
                "voiceover": "",
                "action": f"action {i}",
            }
            for i in scenes
        ]
    }
    (p.dir / "storyboard.json").write_text(json.dumps(sb))
    (p.dir / "idea.json").write_text(json.dumps({"ideas": [{"title": "Pepperoni pizza"}], "best": 0}))
    return s.id


class FakeTG:
    sent: list = []

    def __init__(self, chat_id="", token=None):
        self.chat_id = chat_id

    def send(self, text, buttons=None):
        FakeTG.sent.append(("send", text, buttons))
        return {"message_id": len(FakeTG.sent)}

    def send_file(self, path, caption="", buttons=None):
        FakeTG.sent.append(("file", str(path), buttons))
        return {"message_id": len(FakeTG.sent)}

    def edit_text(self, message_id, text, buttons=None):
        FakeTG.sent.append(("edit", message_id, text))


@pytest.fixture
def tg(monkeypatch):
    from factory.publish import approval, flow

    FakeTG.sent = []
    monkeypatch.setattr(flow, "TelegramClient", FakeTG)
    monkeypatch.setattr(approval, "TelegramClient", FakeTG)

    class SyncThread:  # run background work inline
        def __init__(self, target, **_k):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(flow.threading, "Thread", SyncThread)
    monkeypatch.setattr("threading.Thread", SyncThread)
    return FakeTG


def test_pack_has_brief_image_video_and_thumbnail_prompts():
    sid = _slot()
    prod = Production(get_slot(sid))
    pack = prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "uz")
    assert set(pack["brief"]) == set(prompts.BRIEF_KEYS)
    assert prompts.current(pack, "video:2").startswith("Pizza scene 2")
    assert "Photoreal still frame" in prompts.current(pack, "image:2")
    assert len(prompts.current(pack, "thumb")) > 20
    assert prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "ru") is not pack  # loaded, not rebuilt
    assert json.loads((prod.dir / "pack.json").read_text())["lang"] == "uz"


def test_stronger_rewrite_versions_and_updates_storyboard():
    sid = _slot()
    prod = Production(get_slot(sid))
    prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "uz")
    pack, critique = prompts.regenerate(prod.dir, prod.ctx, "video:2", note="kamera tepadan")
    assert prompts.version(pack, "video:2") == 2 and "kamera tepadan" in critique
    new = prompts.current(pack, "video:2")
    assert "dolly-in" in new and new.endswith("Audio: sizzle.")  # sound direction kept at the end
    assert Production(get_slot(sid)).storyboard()["scenes"][1]["visual_prompt"] == new
    assert prompts.prefs("moribitefood")[-1] == {
        **prompts.prefs("moribitefood")[-1],
        "note": "kamera tepadan",
    }
    pack, _ = prompts.regenerate(prod.dir, prod.ctx, "image:1")
    assert prompts.version(pack, "image:1") == 2 and prompts.version(pack, "image:3") == 1
    with pytest.raises(KeyError):
        prompts.regenerate(prod.dir, prod.ctx, "video:9")


def test_likes_and_dislikes_become_preferences():
    sid = _slot()
    prod = Production(get_slot(sid))
    prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "uz")
    prompts.rate(prod.dir, "moribitefood", "video:1", good=True)
    prompts.rate(prod.dir, "moribitefood", "image:1", good=False)
    texts = prompts._prefs_text("moribitefood")
    assert texts[0].startswith("LIKES: [video]") and texts[1].startswith("AVOID: [image]")


def test_flow_request_sends_brief_scene_buttons_and_thumbnail(tg):
    from factory.publish import flow

    sid = _slot()
    flow.send_flow_request(sid, [1, 2, 3])
    texts = [x[1] for x in tg.sent if x[0] == "send"]
    assert any("Hook" in x for x in texts)  # brief
    scene_msgs = [x for x in tg.sent if x[0] == "send" and "Sahna" in x[1]]
    assert len(scene_msgs) == 3 and "Rasm (start-kadr)" in scene_msgs[0][1]
    assert scene_msgs[0][2][0][0][1] == f"pv:{sid}:1" and scene_msgs[0][2][1][1][1] == f"pd:{sid}:1"
    assert any("Muqova (thumbnail)" in x for x in texts)


def test_reply_note_rewrites_image_prompt_and_edits_message(tg, monkeypatch):
    from factory.db import kv_set
    from factory.publish import flow
    from factory.users import get_or_create, update_user

    sid = _slot()
    prod = Production(get_slot(sid))
    prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "uz")
    kv_set(flow._map_key("55", 900), json.dumps({"slot": sid, "n": 2}))
    user, _ = get_or_create({"id": 55, "first_name": "Ega"})
    user = update_user(user.id, status="active", role="admin")
    msg = {"chat": {"id": 55}, "reply_to_message": {"message_id": 900}}
    assert flow.handle_prompt_reply(user, msg, "rasm: yuqoridan, iliq yorug'lik")
    assert prompts.version(prompts.load_pack(prod.dir), "image:2") == 2
    edit = [x for x in tg.sent if x[0] == "edit"][-1]
    assert edit[1] == 900 and "v2" in edit[2] and "iliq" in edit[2]
    assert not flow.handle_prompt_reply(user, {"chat": {"id": 55}}, "salom")  # not a reply -> not handled


def test_callback_stronger_and_like(tg):
    from factory.publish import flow
    from factory.users import get_or_create, update_user

    sid = _slot()
    prod = Production(get_slot(sid))
    prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "uz")
    user, _ = get_or_create({"id": 56, "first_name": "Ega"})
    user = update_user(user.id, status="active", role="admin")
    cq = {"message": {"chat": {"id": 56}, "message_id": 7}}
    assert "⏳" in flow.handle_prompt_callback(user, "pt", f"{sid}:0", cq)
    assert prompts.version(prompts.load_pack(prod.dir), "thumb") == 2
    assert "👍" in flow.handle_prompt_callback(user, "pu", f"{sid}:1", cq)
    assert flow.handle_prompt_callback(user, "pv", "nope000000:1", cq) == "?"


@pytest.mark.parametrize(
    "name,n",
    [
        ("3.mp4", 3),
        ("scene_03.mov", 3),
        ("sahna-7 (1).mp4", 7),
        ("IMG_20261217_1234.mp4", None),
        ("x.mp4", None),
    ],
)
def test_scene_number_from_file_name(name, n):
    from factory.publish.flow import scene_from_name

    assert scene_from_name(name) == n


def _video(path: Path, seconds=2, size="1080x1920"):
    from factory.media import ffmpeg

    src = ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30", "-f", "lavfi", "-i", "sine=f=440"]
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest"]
    ffmpeg.run([*src, "-t", str(seconds), *enc, str(path)])
    return path


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg")


@needs_ffmpeg
def test_cover_intro_toggle_adds_and_removes_half_second(tmp_path):
    from factory.media import ffmpeg

    sid = _slot()
    prod = Production(get_slot(sid))
    _video(prod.dir / "final.mp4")
    (prod.dir / "package.json").write_text(
        json.dumps({"package": {"thumbnail_text": "PIZZA"}, "metadata": {"title": "Pizza"}})
    )
    assert not prod.intro_wanted()
    prod.step_intro()  # channel default is off -> nothing happens
    assert ffmpeg.duration(prod.dir / "final.mp4") == pytest.approx(2.0, abs=0.05)
    prod.set_intro(True)
    assert ffmpeg.duration(prod.dir / "final.mp4") == pytest.approx(2.4, abs=0.06)
    assert (prod.dir / "cover_frame.jpg").exists()
    prod.set_intro(False)
    assert ffmpeg.duration(prod.dir / "final.mp4") == pytest.approx(2.0, abs=0.05)


def test_cover_length_never_over_half_second():
    from factory.media.cover import clamp

    assert clamp(2) == 0.5 and clamp(0.4) == 0.4 and clamp(0) == 0.1


@needs_ffmpeg
def test_open_produced_video_in_studio(tmp_path):
    from factory.studio import store
    from factory.studio.importer import from_slot

    sid = _slot(scenes=(1, 2))
    d = Production(get_slot(sid)).dir
    for n in (1, 2):
        dst = flow_clip(d, n)
        dst.parent.mkdir(parents=True, exist_ok=True)
        _video(dst, seconds=1)
    from PIL import Image

    Image.new("RGB", (1280, 720), "red").save(d / "thumbnail.jpg")
    (d / "package.json").write_text(json.dumps({"metadata": {"title": "Pepperoni"}, "package": {}}))
    p = from_slot(sid, owner_id=1)
    p = store.load(p["id"])
    assert p["name"] == "Pepperoni" and p["timeline"]["output"]["aspect"] == "9:16"
    assert [p["assets"][c["asset"]]["name"] for c in p["timeline"]["clips"]] == [
        "01_sahna.mp4",
        "02_sahna.mp4",
    ]
    assert any(a["kind"] == "image" for a in p["assets"].values())


def test_panel_rewrite_endpoint_and_named_clip_upload(monkeypatch):
    from fastapi.testclient import TestClient

    from factory.settings import get_settings

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    from factory.panel.app import app

    monkeypatch.setattr("factory.publish.flow.resume_async", lambda sid: None)

    class SyncThread:
        def __init__(self, target, **_k):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr("factory.panel.app.threading.Thread", SyncThread)
    sid = _slot()
    prod = Production(get_slot(sid))
    prompts.make_pack(prod.ctx, prod.storyboard(), prod.dir, "uz")
    c, h = TestClient(app), {"X-Panel-Key": "k"}
    flow = c.get(f"/api/slots/{sid}", headers=h).json()["flow"]
    assert flow["brief"]["hook"] and flow["scenes"][0]["image_prompt"] and flow["tv"] == 1
    r = c.post(f"/api/slots/{sid}/prompts/rewrite", headers=h, json={"key": "video:3", "note": "sekinroq"})
    assert r.status_code == 200
    assert c.get(f"/api/slots/{sid}", headers=h).json()["flow"]["scenes"][2]["vv"] == 2
    assert c.post(f"/api/slots/{sid}/prompts/rewrite", headers=h, json={"key": "bad"}).status_code == 422
    r = c.put(f"/api/slots/{sid}/clips/0?name=scene_03.mp4", headers=h, content=b"v" * 2000).json()
    assert r["scene"] == 3 and r["missing"] == [1, 2]
    r = c.put(f"/api/slots/{sid}/clips/0?name=klip.mp4", headers=h, content=b"v" * 2000).json()
    assert r["scene"] == 1  # no number in the name -> next missing scene
