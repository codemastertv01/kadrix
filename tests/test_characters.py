"""Stage 12 F: character library (cards, images, voice, DNA draft) and its use in prompts/refs."""

import io
import shutil

import pytest
from PIL import Image

from factory import characters as chars

CID = "moribitefood"
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg")


def _jpg(path, color="red"):
    Image.new("RGB", (640, 640), color).save(path)
    return path


def test_cards_crud_and_unique_ids():
    a = chars.save(CID, {"name": "Mori", "role": "oshpaz", "catchphrases": "Mazza!\n\nKetdik", "look": "a"})
    b = chars.save(CID, {"name": "Mori"})
    assert a["id"] == "mori" and b["id"] == "mori-2" and a["catchphrases"] == ["Mazza!", "Ketdik"]
    chars.save(CID, {"status": "draft", "persona": "quvnoq"}, "mori-2")
    assert [c["id"] for c in chars.approved(CID)] == ["mori"]
    assert chars.load(CID, "mori-2")["persona"] == "quvnoq"
    with pytest.raises(ValueError):
        chars.save(CID, {"role": "no name"})
    with pytest.raises(KeyError):
        chars.load(CID, "../etc")
    chars.delete(CID, "mori-2")
    assert [c["id"] for c in chars.list_all(CID)] == ["mori"]


@needs_ffmpeg
def test_images_voice_and_refs(tmp_path):
    chars.save(CID, {"name": "Mori", "look": "short chef in a red apron"})
    chars.save(CID, {"name": "Bobo", "look": "old man with a white beard"})
    for i in range(6):
        chars.add_image(CID, "mori", _jpg(tmp_path / f"m{i}.png"))
    with pytest.raises(ValueError):
        chars.add_image(CID, "mori", _jpg(tmp_path / "x.png"))
    chars.add_image(CID, "bobo", _jpg(tmp_path / "b.png", "blue"))
    chars.remove_image(CID, "mori", "img_6.jpg")
    assert len(chars.images(CID, "mori")) == 5
    v = tmp_path / "v.mp3"
    v.write_bytes(b"x" * 2000)
    assert chars.set_voice_sample(CID, "mori", v, ".mp3") == "voice.mp3"
    assert chars.load(CID, "mori")["voice_sample"] == "voice.mp3"
    refs = chars.ref_images(CID, ["bobo", "mori"])
    assert [p.parent.name for p in refs] == ["mori", "bobo", "mori"]  # first image of each, then top up
    assert [p.parent.name for p in chars.ref_images(CID, ["Bobo"])] == ["bobo"]


def test_prompt_uses_exactly_the_scene_characters():
    from factory.content.storyboard import add_audio_direction, normalize

    chars.save(CID, {"name": "Mori", "look": "short chef in a red apron", "voice": "cheerful high voice"})
    chars.save(CID, {"name": "Bobo", "look": "old man with a white beard"})
    cards = chars.approved(CID)
    def sc(n, prompt, line, who, speaker=""):
        d = {"n": n, "duration_s": 6, "visual_prompt": prompt, "voiceover": line, "on_screen_text": ""}
        return d | {"characters": who} | ({"speaker": speaker} if speaker else {})

    sb = {
        "scenes": [
            sc(1, "stirs the pot", "Ketdik!", ["mori"], "mori"),
            sc(2, "both taste the soup", "", ["mori", "Bobo"]),
            sc(3, "close-up of noodles", "", []),
        ]
    }
    normalize(sb, "short", False, "flow", dna={}, characters=cards)
    add_audio_direction(sb, {}, characters=cards)
    s1, s2, s3 = sb["scenes"]
    assert s1["visual_prompt"].startswith("short chef in a red apron. stirs the pot")
    assert 'Mori says "Ketdik!" in a cheerful high voice' in s1["visual_prompt"] and s1["veo_speech"]
    assert "Mori: short chef" in s2["visual_prompt"] and "Bobo: old man" in s2["visual_prompt"]
    assert "chef" not in s3["visual_prompt"] and s3["characters"] == []


def test_single_main_character_is_kept_when_writer_says_nothing():
    from factory.content.storyboard import scene_characters

    chars.save(CID, {"name": "Mori", "look": "chef"})
    cards = chars.approved(CID)
    assert scene_characters({"visual_prompt": "x"}, cards) == cards
    assert scene_characters({"characters": []}, cards) == []


@needs_ffmpeg
def test_dna_draft_and_owner_image_approves(tmp_path):
    from factory.analysis import dna
    from factory.channel_config import load_config, save_config

    cfg = load_config(CID)
    cfg.dna = {"character": {"present": True, "name": "Mori", "prompt": "chef in red", "personality": "kind"}}
    save_config(cfg)
    rd = dna.ref_dir(CID)
    rd.mkdir(parents=True)
    _jpg(rd / "ref_1.jpg")
    card = chars.from_dna(CID)
    assert card["status"] == "draft" and card["look"] == "chef in red" and card["images"] == ["img_1.jpg"]
    assert chars.approved(CID) == [] and chars.ref_images(CID)[0].name == "ref_1.jpg"  # DNA fallback
    dna.save_owner_ref(CID, _jpg(tmp_path / "own.png", "green"))  # bot: "here is the character image"
    card = chars.load(CID, card["id"])
    assert card["status"] == "approved" and card["images"] == ["img_1.jpg"]  # auto frame replaced
    r, g, _ = Image.open(chars.images(CID, card["id"])[0]).convert("RGB").getpixel((10, 10))
    assert g > 100 and r < 60  # it is the owner's (green) image
    chars.save(CID, {"look": "edited by owner"}, card["id"])
    assert chars.from_dna(CID)["look"] == "edited by owner"  # approved card is never overwritten


@needs_ffmpeg
def test_panel_character_endpoints(monkeypatch):
    from fastapi.testclient import TestClient

    # the real study would keep running in a thread and leak into the next tests
    monkeypatch.setattr("factory.analysis.dna.start_background", lambda cid, notify=True: None)

    from factory.settings import get_settings

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    from factory.panel.app import app

    c, h = TestClient(app), {"X-Panel-Key": "k"}
    r = c.post(
        f"/api/channels/{CID}/characters", headers=h, json={"name": "Mori", "catchphrases": ["Mazza!"]}
    )
    assert r.status_code == 200 and r.json()["id"] == "mori"
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), "red").save(buf, "JPEG")
    assert c.put(f"/api/channels/{CID}/characters/mori/image", headers=h, content=buf.getvalue()).json()["ok"]
    assert (
        c.put(f"/api/channels/{CID}/characters/mori/image", headers=h, content=b"y" * 2000).status_code == 422
    )
    lst = c.get(f"/api/channels/{CID}/characters", headers=h).json()
    url = lst[0]["image_urls"][0]["url"]
    assert c.get(url).status_code == 200 and c.get(url.replace("sig=", "sig=x")).status_code == 403
    r = c.put(f"/api/channels/{CID}/characters/mori", headers=h, json={"status": "draft", "look": "chef"})
    assert r.json()["status"] == "draft"
    assert c.post(f"/api/channels/{CID}/characters/extract", headers=h).json()["status"] in (
        "dna_running",
        "no_character",
    )
    assert c.delete(f"/api/channels/{CID}/characters/mori", headers=h).json()["ok"]
    assert c.put(f"/api/channels/{CID}/characters/mori", headers=h, json={"name": "x"}).status_code == 404


def test_dna_draft_without_name_uses_channel_name_and_stale_dna_status():
    from factory.analysis import dna
    from factory.channel_config import load_config, save_config
    from factory.db import kv_set

    cfg = load_config(CID)
    cfg.dna = {"character": {"present": True, "name": "", "prompt": "chef"}}
    save_config(cfg)
    assert chars.from_dna(CID)["name"] == f"{cfg.name} qahramoni"
    kv_set(f"dna_status:{CID}", "running")  # the thread died with a restart
    assert not dna.is_running(CID) and dna.status(CID) == "interrupted"
