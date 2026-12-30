"""Stage 12 G: AI montage (Studio), multi-language dubbing, long video → Shorts."""

import json
import shutil

import pytest

from factory.content import dub, repurpose
from factory.media import ffmpeg
from factory.pipeline import Production, get_slot
from factory.studio import ai_edit, smart, store
from factory.studio.timeline import Timeline
from test_studio import _project

HAVE_FFMPEG = bool(shutil.which("ffmpeg"))


# ------------------------------------------------------------------------------- dubbing
@pytest.fixture
def voiced_slot(monkeypatch):
    from test_pack import _slot

    sid = _slot(scenes=(1, 2))
    p = Production(get_slot(sid))
    sb = p.storyboard()
    for sc in sb["scenes"]:
        sc["voiceover"] = f"Bu {sc['n']}-sahna, juda mazali pitsa"
    (p.dir / "storyboard.json").write_text(json.dumps(sb))
    (p.dir / "video_raw.mp4").write_bytes(b"v")
    meta = {"title": "Pitsa sirlari", "description": "Tavsif", "tags": ["pitsa"]}
    (p.dir / "package.json").write_text(json.dumps({"metadata": meta, "package": {}}))
    calls = {"tts": [], "render": []}

    def scene_voice(text, dur, work, n, lang, cid, voice="", rate="", engine=""):
        calls["tts"].append((n, lang, voice, text))
        out = work / f"vo_{n:02d}.wav"
        out.write_bytes(b"a")
        return out, [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(text.split())]

    def final_render(video, audio, ass, out):
        calls["render"].append((video.name, ass is not None))
        out.write_bytes(b"x")
        return out

    monkeypatch.setattr(dub.tts, "scene_voice", scene_voice)
    monkeypatch.setattr(dub.edit, "concat_audio", lambda parts, out: out.write_bytes(b"x") or out)
    monkeypatch.setattr(dub.audio, "silence", lambda d, out: out.write_bytes(b"x") or out)
    monkeypatch.setattr(
        dub.audio, "mix_and_normalize", lambda voice, music, total, out, **k: out.write_bytes(b"x")
    )
    monkeypatch.setattr(dub.edit, "final_render", final_render)
    return sid, calls


def test_dub_translates_voices_and_localizes(voiced_slot):
    sid, calls = voiced_slot
    out = dub.dub(sid, "ru")
    assert out.exists() and out.parent.name == "ru"
    assert [c[1] for c in calls["tts"]] == ["ru", "ru"] and calls["tts"][0][2].startswith("ru-RU")
    assert calls["tts"][0][3].startswith("[ru] Bu 1-sahna")  # fake translation
    assert calls["render"] == [("video_raw.mp4", True)]
    pkg = json.loads((out.parents[2] / "package.json").read_text())
    assert pkg["metadata"]["localizations"]["ru"]["title"] == "[ru] Pitsa sirlari"
    assert dub.dubs(sid) == [{"lang": "ru", "ready": True, "title": "[ru] Pitsa sirlari"}]
    assert dub.dub(sid, "ru") == out and len(calls["render"]) == 1  # cached


def test_dub_refuses_own_language_and_missing_video(voiced_slot):
    sid, _ = voiced_slot
    own = Production(get_slot(sid)).cfg.language
    with pytest.raises(dub.DubError):
        dub.dub(sid, own)
    assert own not in dub.languages_for(own)
    (Production(get_slot(sid)).dir / "video_raw.mp4").unlink()
    with pytest.raises(dub.DubError, match="video_raw"):
        dub.dub(sid, "en" if own != "en" else "ru")


def test_dub_word_budget_is_enforced(voiced_slot, monkeypatch):
    sid, _ = voiced_slot
    long = " ".join(["so'z"] * 80)
    monkeypatch.setattr(
        dub,
        "run_skill_json",
        lambda *a, **k: {
            "scenes": [{"n": 1, "text": long}, {"n": 2, "text": "ok"}],
            "title": "T",
            "description": "",
        },
    )
    tr = dub.translate(Production(get_slot(sid)), "en")
    assert len(tr["scenes"][0]["text"].split()) <= int(8 * dub.WORDS_PER_S * 1.3)


# ------------------------------------------------------------------------------- long -> shorts
def _words(n_sent=12, sent_s=6.0):
    words, t = [], 0.0
    for k in range(n_sent):
        text = f"Why is step {k} the secret?" if k % 4 == 0 else f"Then we mix part {k} slowly and calmly."
        toks = text.split()
        for i, w in enumerate(toks):
            a = t + i * sent_s / len(toks)
            words.append({"word": w, "start": round(a, 2), "end": round(a + sent_s / len(toks) * 0.8, 2)})
        t += sent_s + 0.2
    return words


def test_sentences_and_rule_pick_whole_sentences_no_overlap():
    words = _words()
    sents = repurpose.sentences(words)
    assert len(sents) == 12 and sents[0]["text"].startswith("Why is step 0")
    clips = repurpose.rule_pick(words, 80.0, n=2)
    assert len(clips) == 2 and clips[0]["end"] <= clips[1]["start"]
    for c in clips:
        assert repurpose.MIN_S <= c["end"] - c["start"] <= repurpose.MAX_S
        assert any(abs(c["start"] - s["start"]) < 0.01 for s in sents)  # starts on a sentence
    assert clips[0]["hook"].startswith("Why is step")


def test_fix_clamps_snaps_and_drops_overlaps():
    words = _words()
    out = repurpose.fix(
        [
            {"start": 3.1, "end": 200, "title": "", "hook": ""},
            {"start": 10, "end": 30, "title": "", "hook": ""},
        ],
        words,
        70.0,
    )
    assert len(out) == 1 and out[0]["end"] - out[0]["start"] <= repurpose.MAX_S + 0.5
    assert repurpose.fix([{"start": 60, "end": 62, "title": "", "hook": ""}], words, 65.0) == []  # too short


def test_silent_video_is_cut_evenly():
    clips = repurpose.rule_pick([], 120.0, n=3)
    assert len(clips) == 3 and clips[1]["start"] == 40.0


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg yo'q")
def test_make_shorts_cuts_vertical_with_captions(tmp_path, monkeypatch):
    monkeypatch.setattr(repurpose, "SIZE", (270, 480))
    src = tmp_path / "long.mp4"
    ffmpeg.run(
        ["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=40", "-f", "lavfi", "-i",
         "sine=frequency=300:duration=40", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
         "-shortest", str(src)]
    )  # fmt: skip
    res = repurpose.make_shorts(src, tmp_path / "out", language="en", n=1, words=_words(6))
    assert len(res) == 1 and res[0]["hook"]
    f = tmp_path / "out" / res[0]["file"]
    v = next(s for s in ffmpeg.probe(f)["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (270, 480)
    assert repurpose.MIN_S - 0.5 <= ffmpeg.duration(f) <= repurpose.MAX_S + 1
    assert (tmp_path / "out" / "short_01.ass").read_text().count("Dialogue") > 2
    p = repurpose.to_studio(1, "long", tmp_path / "out", res)
    assert p["shorts"][0]["n"] == 1 and len(p["timeline"]["clips"]) == 1
    assert store.load(p["id"])["timeline"]["output"]["aspect"] == "9:16"


# ------------------------------------------------------------------------------- AI montage
@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(smart, "black_edges", lambda src, dur: (0.0, 0.0))
    p = _project(tmp_path)
    store.save(p)
    return p


def test_ai_montage_offline_builds_timeline_with_hook_and_undo(proj):
    before = proj["timeline"]
    p = ai_edit.run(proj["id"], "Eng mazali kadr bilan boshlansin", target_s=6)
    tl = Timeline.model_validate(p["timeline"])
    assert len(tl.clips) == 3 and tl.output.aspect == "9:16"
    assert all(c.transition.type == "none" for c in tl.clips)  # Shorts rhythm: hard cuts
    hook = next(o for o in tl.overlays if o.id.startswith("otext"))
    assert hook.start == 0.0 and p["assets"][hook.asset]["name"].startswith("ai_text")
    assert any(o.full and o.dur <= 0.5 for o in tl.overlays)  # cover flash
    assert tl.audio and tl.audio[0].asset == "aud0000000"
    assert p["ai_notes"]
    back = ai_edit.undo(proj["id"])
    assert back["timeline"] == before
    with pytest.raises(store.StudioError):
        ai_edit.undo(proj["id"])


def test_check_repairs_a_bad_plan(proj):
    plan = {
        "aspect": "9:16",
        "clips": [
            {"asset": "nope"},
            {"asset": "vid0000000", "in": 3.9, "out": 99, "transition": "fade"},
            {"asset": "vid0000001", "in": 0, "out": 4, "transition": "dissolve"},
            {"asset": "vid0000002", "in": 0, "out": 4, "transition": "wipeleft"},
            {"asset": "vid0000000", "in": 0, "out": 4, "transition": "zoomin"},
            {"asset": "vid0000001", "in": 0, "out": 4, "transition": "fade"},
        ],
        "texts": [{"text": "HOOK", "start": 3.0}],
        "music": {"asset": "img0000000"},
        "notes": [],
    }
    fixed, why = ai_edit.check(proj, plan, target_s=8)
    assert len(fixed["clips"]) == 5 and fixed["clips"][0]["transition"] == "none"
    c0 = fixed["clips"][0]
    assert c0["out"] - c0["in"] >= ai_edit.MIN_CLIP - 1e-6 and c0["out"] <= 4.0
    assert sum(1 for c in fixed["clips"] if c.get("transition", "none") != "none") <= 2
    total = sum(c["out"] - c["in"] for c in fixed["clips"])
    assert total <= 8 * 1.2
    assert fixed["texts"][0]["start"] == 0.0 and fixed["music"] == {}
    assert any("noma'lum" in w for w in why) and any("hook" in w for w in why)


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg yo'q")
def test_build_adds_whoosh_on_transitions(proj):
    plan = {
        "aspect": "16:9",
        "clips": [
            {"asset": "vid0000000", "in": 0, "out": 4},
            {"asset": "vid0000001", "in": 0, "out": 4, "transition": "dissolve"},
        ],
        "sfx": True,
        "notes": [],
    }
    tl = ai_edit.build(proj, plan)
    sfx = [a for a in tl["audio"] if a["id"].startswith("asfx")]
    assert len(sfx) == 1 and 3.0 < sfx[0]["start"] < 4.0
    assert proj["assets"][sfx[0]["asset"]]["kind"] == "audio"


def test_dub_refuses_channel_without_voice(voiced_slot):
    from factory.channel_config import load_config, save_config

    sid, _ = voiced_slot
    cfg = load_config("moribitefood")
    cfg.voiceover = False
    save_config(cfg)
    assert not dub.possible(Production(get_slot(sid)))
    with pytest.raises(dub.DubError, match="ovoz"):
        dub.dub(sid, "ru")
