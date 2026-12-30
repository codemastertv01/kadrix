"""Stage 12 C: natural-language revisions → changes → partial re-render."""

import json
import shutil

import pytest

from factory.content import revise
from factory.pipeline import Production, flow_clip, get_slot
from test_pack import FakeTG, _slot, _video

S = [1, 2, 3]


@pytest.mark.parametrize(
    "text,expect",
    [
        ("tepadagi yozuvlar chapdan kirsin", [{"op": "caption_anim", "value": "left"}]),
        ("Текст пусть выезжает справа", [{"op": "caption_anim", "value": "right"}]),
        (
            "captions from the top please, bigger",
            [{"op": "caption_anim", "value": "down"}, {"op": "caption_size", "value": 1.25}],
        ),
        (
            "yozuvlarni o'rtaga qo'y, qizil rangda",
            [{"op": "caption_pos", "value": "middle"}, {"op": "caption_color", "value": "red"}],
        ),
        ("musiqa baland", [{"op": "music_vol", "value": 0.6}]),
        ("musiqani balandroq qil", [{"op": "music_vol", "value": 1.6}]),
        ("музыка слишком громкая", [{"op": "music_vol", "value": 0.6}]),
        ("2-sahnani boshiga qo'y", [{"op": "reorder", "order": [2, 1, 3]}]),
        ("3-sahnani olib tashla", [{"op": "drop", "scene": 3}]),
        ("hooklar yoqmadi", [{"op": "reorder", "order": [3, 1, 2]}]),
        ("boshida muqova kerak emas", [{"op": "cover_intro", "value": False}]),
        ("salom, qalaysan", []),
    ],
)
def test_rule_parser_understands_common_requests(text, expect):
    assert revise.rule_parse(text, S) == expect


def _ready_slot(tmp_files=True) -> Production:
    sid = _slot(scenes=(1, 2))
    p = Production(get_slot(sid))
    files = ["voice.wav", "words.json", "video_raw.mp4", "captions.ass", "captions.srt", "audio.wav"]
    for f in [*files, "final.mp4", "qa.json"]:
        (p.dir / f).write_text("x")
    (p.dir / "clips").mkdir(exist_ok=True)
    (p.dir / "clips" / "norm_01.mp4").write_text("x")
    (p.dir / "clips" / "norm_02.mp4").write_text("x")
    return p


@pytest.fixture
def no_run(monkeypatch):
    calls = []

    def fake_run(self, **k):
        calls.append(self.slot.step)

    monkeypatch.setattr(Production, "run", fake_run)
    return calls


def test_caption_change_redoes_only_captions_and_later(no_run):
    p = _ready_slot()
    done = revise.apply(
        p, [{"op": "caption_anim", "value": "left"}, {"op": "caption_size", "value": 1.25}], "t"
    )
    assert len(done) == 2 and no_run == ["assemble"]  # resumes at captions -> audio, render…
    assert (p.dir / "video_raw.mp4").exists() and (p.dir / "voice.wav").exists()
    assert not (p.dir / "captions.ass").exists() and not (p.dir / "final.mp4").exists()
    assert p.style()["captions"]["anim"] == "left" and p.style()["captions"]["size"] == 1.25
    revise.apply(p, [{"op": "caption_size", "value": 1.25}], "again")  # relative to the current size
    assert Production(get_slot(p.slot.id)).style()["captions"]["size"] == 1.56
    assert [h["text"] for h in revise.history(p)] == ["t", "again"]


def test_music_change_keeps_captions(no_run):
    p = _ready_slot()
    revise.apply(p, [{"op": "music_vol", "value": 0.6}])
    assert no_run == ["captions"] and (p.dir / "captions.ass").exists() and not (p.dir / "audio.wav").exists()
    assert p.style()["mix"]["music"] == 0.6


def test_reorder_and_trim_touch_storyboard(no_run):
    p = _ready_slot()
    revise.apply(p, [{"op": "reorder", "order": [2, 1]}, {"op": "trim", "scene": 1, "value": 3}])
    sb = p.storyboard()["scenes"]
    assert [sc["n"] for sc in sb] == [2, 1] and sb[1]["duration_s"] == 3
    assert no_run == ["storyboard"] and not (p.dir / "clips" / "norm_01.mp4").exists()
    assert (p.dir / "clips" / "norm_02.mp4").exists()  # untouched scene is not re-encoded


def test_invalid_changes_are_dropped(no_run):
    p = _ready_slot()
    bad = [
        {"op": "drop", "scene": 9},
        {"op": "caption_anim", "value": "spin"},
        {"op": "reorder", "order": [1, 2]},
    ]
    assert revise.apply(p, bad) == [] and no_run == []


def test_presets_and_payoff_first(no_run):
    p = _ready_slot()
    _, ch = revise.PRESETS["5"]
    assert revise.apply(p, ch)[0]["order"] == [2, 1]


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg")


@needs_ffmpeg
def test_real_partial_rerender_after_owner_text():
    sid = _slot(scenes=(1, 2))
    p = Production(get_slot(sid))
    sb = json.loads((p.dir / "storyboard.json").read_text())
    for sc in sb["scenes"]:
        sc["duration_s"], sc["voiceover"] = 2, f"Bu {sc['n']}-sahna juda mazali pitsa"
    (p.dir / "storyboard.json").write_text(json.dumps(sb))
    (p.dir / "script.json").write_text(
        json.dumps({"hooks": ["h"], "best_hook": 0, "script": "Bu pitsa", "target_s": 4})
    )
    for n in (1, 2):
        f = flow_clip(p.dir, n)
        f.parent.mkdir(parents=True, exist_ok=True)
        _video(f, seconds=3)
    p.slot.step, p.target = "storyboard", 4
    p.run()
    raw_before = (p.dir / "video_raw.mp4").stat().st_mtime_ns
    done = revise.apply(p, revise.understand(p, "tepadagi yozuvlar chapdan kirsin")["changes"], "chapdan")
    assert done == [{"op": "caption_anim", "value": "left"}]
    assert "\\move(" in (p.dir / "captions.ass").read_text() and (p.dir / "final.mp4").exists()
    assert (p.dir / "video_raw.mp4").stat().st_mtime_ns == raw_before  # the joined video was not redone


def test_bot_revise_button_then_text(monkeypatch):
    from factory.publish import approval, revision
    from factory.users import get_or_create, update_user

    FakeTG.sent = []
    monkeypatch.setattr(revision, "TelegramClient", FakeTG)
    got = []
    monkeypatch.setattr(
        revision, "run_async", lambda sid, chat, lang, text, changes=None: got.append((sid, text, changes))
    )
    monkeypatch.setattr(approval, "TelegramClient", FakeTG)
    p = _ready_slot()
    p.slot.status = "review"
    from factory.pipeline import save_slot

    save_slot(p.slot)
    user, _ = get_or_create({"id": 77, "first_name": "Ega"})
    user = update_user(user.id, status="active", role="admin")
    assert revision.handle_callback(user, f"{p.slot.id}:0") == "✏️"
    assert "rv:" in FakeTG.sent[-1][2][0][0][1]
    assert revision.handle_text(user, {"chat": {"id": 77}}, "musiqa baland")
    assert got == [(p.slot.id, "musiqa baland", None)]
    assert not revision.handle_text(user, {"chat": {"id": 77}}, "yana")  # wait is used once
    revision.remember_review("77", {"message_id": 5}, p.slot.id)
    assert revision.handle_text(
        user, {"chat": {"id": 77}, "reply_to_message": {"message_id": 5}}, "hook kuchsiz"
    )
    revision.handle_callback(user, f"{p.slot.id}:3")
    assert got[-1][2] == [{"op": "music_vol", "value": 0.6}]


def test_run_async_unclear_asks_one_question(monkeypatch):
    from factory.publish import revision

    FakeTG.sent = []
    monkeypatch.setattr(revision, "TelegramClient", FakeTG)

    class Sync:
        def __init__(self, target, **_k):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(revision.threading, "Thread", Sync)
    p = _ready_slot()
    revision.run_async(p.slot.id, "77", "uz", "salom")
    assert FakeTG.sent[-1][1].startswith("🤔") and FakeTG.sent[-1][2]  # one question + fix buttons
