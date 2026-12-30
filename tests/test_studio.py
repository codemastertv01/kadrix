from pathlib import Path

import pytest
from PIL import Image

from factory.studio import engine, enhance, store
from factory.studio.timeline import Output, Timeline, layout, total_length


def _project(tmp_path, clips=None, overlays=None, audio=None, output=None):
    p = store.create(1, "t")
    media = store.pdir(p["id"]) / "media"
    for i in range(3):
        (media / f"v{i}.mp4").write_bytes(b"x" * 2000)
        p["assets"][f"vid{i:07d}"] = {
            "id": f"vid{i:07d}",
            "kind": "video",
            "name": f"{i}.mp4",
            "file": f"v{i}.mp4",
            "w": 480,
            "h": 854,
            "dur": 4.0,
            "has_audio": True,
        }
    Image.new("RGB", (200, 100), "red").save(media / "c.jpg")
    p["assets"]["img0000000"] = {
        "id": "img0000000",
        "kind": "image",
        "name": "c.jpg",
        "file": "c.jpg",
        "w": 200,
        "h": 100,
        "dur": None,
    }
    (media / "m.mp3").write_bytes(b"x" * 2000)
    p["assets"]["aud0000000"] = {
        "id": "aud0000000",
        "kind": "audio",
        "name": "m.mp3",
        "file": "m.mp3",
        "dur": 30.0,
        "has_audio": True,
    }
    tl = {"clips": clips or [], "overlays": overlays or [], "audio": audio or [], "output": output or {}}
    p["timeline"] = Timeline.model_validate(tl).model_dump(by_alias=True)
    store.save(p)
    return p


def _clip(i, tr="none", **kw):
    return {"id": f"c{i}", "asset": f"vid{i:07d}", "transition": {"type": tr, "dur": 0.5}, **kw}


def test_output_sizes():
    assert Output(aspect="16:9", resolution="1080p").size() == (1920, 1080)
    assert Output(aspect="9:16", resolution="1080p").size() == (1080, 1920)
    assert Output(aspect="16:9", resolution="1440p").size() == (2560, 1440)
    assert Output(aspect="9:16", resolution="2160p").size() == (2160, 3840)
    assert Output(aspect="4:5", resolution="1080p").size() == (1080, 1350)


def test_layout_overlaps_transitions_and_trims(tmp_path):
    p = _project(tmp_path, clips=[_clip(0), _clip(1, "fade"), _clip(2, "none", **{"in": 1.0, "out": 3.0})])
    tl = Timeline.model_validate(p["timeline"])
    lay, main = layout(tl, store.durations(p))
    assert [x["start"] for x in lay] == [0.0, 3.5, 7.5] and lay[1]["trans"] == 0.5
    assert lay[2]["len"] == 2.0 and main == 9.5
    tl.overlays = []
    assert total_length(tl, store.durations(p)) == 9.5


def test_transition_clamped_to_short_neighbours(tmp_path):
    p = _project(
        tmp_path, clips=[_clip(0, out=0.5), {**_clip(1, "fade"), "transition": {"type": "fade", "dur": 2.0}}]
    )
    lay, _ = layout(Timeline.model_validate(p["timeline"]), store.durations(p))
    assert lay[1]["trans"] == pytest.approx(0.2)  # 40% of the 0.5 s clip


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError):
        Timeline.model_validate({"clips": [_clip(0), _clip(0)]})


def test_clip_cmd_upscales_480p_with_enhancement(tmp_path):
    p = _project(
        tmp_path, clips=[_clip(0)], output={"aspect": "9:16", "resolution": "1080p", "enhance": "hq"}
    )
    tl = Timeline.model_validate(p["timeline"])
    a = p["assets"]["vid0000000"]
    cmd = engine.clip_cmd(
        a, Path("v.mp4"), tl.clips[0], 4.0, tl.output, Path("o.mp4"), gpu_scale=False, gpu_enc=False
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "hqdn3d" in fc and "scale=1080:1920:flags=lanczos" in fc and "cas=" in fc and "fps=30" in fc
    assert "libx264" in cmd and "-init_hw_device" not in cmd
    gpu = engine.clip_cmd(
        a,
        Path("v.mp4"),
        tl.clips[0],
        4.0,
        tl.output.model_copy(update={"enhance": "ultra"}),
        Path("o.mp4"),
        gpu_scale=True,
        gpu_enc=True,
    )
    assert "libplacebo" in gpu[gpu.index("-filter_complex") + 1] and "h264_nvenc" in gpu


def test_final_fast_path_copies_video(tmp_path):
    p = _project(tmp_path, clips=[_clip(0), _clip(1)])
    tl = Timeline.model_validate(p["timeline"])
    parts = [tmp_path / "a.mp4", tmp_path / "b.mp4"]
    args, reencode = engine.final_cmd(p, tl, parts, tmp_path / "out.mp4", gpu_enc=False)
    assert not reencode and "copy" in args and "concat" in args
    listing = (tmp_path / "out_parts.txt").read_text()
    assert str(parts[0].resolve()) in listing


def test_final_graph_transitions_overlays_and_ducking(tmp_path):
    ov = [
        {"id": "o1", "asset": "img0000000", "start": 0, "dur": 0.5, "full": True},
        {"id": "o2", "asset": "img0000000", "start": 2, "dur": 1, "w": 0.3, "anim_in": "left", "lane": 1},
    ]
    au = [{"id": "a1", "asset": "aud0000000", "start": 0, "volume": 0.4}]
    p = _project(tmp_path, clips=[_clip(0), _clip(1, "dissolve"), _clip(2)], overlays=ov, audio=au)
    tl = Timeline.model_validate(p["timeline"])
    parts = [tmp_path / f"{i}.mp4" for i in range(3)]
    args, reencode = engine.final_cmd(p, tl, parts, tmp_path / "out.mp4", gpu_enc=False)
    fc = args[args.index("-filter_complex") + 1]
    assert reencode
    assert "xfade=transition=dissolve:duration=0.500:offset=3.500" in fc and "settb=AVTB" in fc
    assert "concat=n=2:v=1:a=1" in fc  # hard cut between clip 2 and 3
    assert "enable='between(t,0.000,0.500)'" in fc and "crop=1920:1080" in fc
    assert "pow(1-min(max((t-2.000)" in fc  # slide-in from the left
    assert "sidechaincompress" in fc and "loudnorm=I=-14" in fc


def test_overlay_past_the_end_extends_video(tmp_path):
    ov = [{"id": "o1", "asset": "img0000000", "start": 3.5, "dur": 2, "full": True}]
    p = _project(tmp_path, clips=[_clip(0)], overlays=ov)
    tl = Timeline.model_validate(p["timeline"])
    args, _ = engine.final_cmd(p, tl, [tmp_path / "a.mp4"], tmp_path / "o.mp4", gpu_enc=False)
    assert (
        "tpad=" in args[args.index("-filter_complex") + 1]
        and args[len(args) - 1 - args[::-1].index("-t") + 1] == "5.500"
    )


def test_encoder_settings_scale_with_resolution():
    o = Output(quality="high")
    hd = engine.video_codec_args(o, 1920, 1080, gpu=True)
    uhd = engine.video_codec_args(o, 3840, 2160, gpu=True)
    assert float(hd[hd.index("-maxrate") + 1][:-1]) * 3.9 < float(uhd[uhd.index("-maxrate") + 1][:-1])
    cpu = engine.video_codec_args(o, 1920, 1080, gpu=False)
    assert "libx264" in cpu and cpu[cpu.index("-crf") + 1] == "18"


def test_enhance_image_upscales_with_pillow(tmp_path, monkeypatch):
    monkeypatch.setattr(enhance, "esrgan_bin", lambda: None)
    src = tmp_path / "s.png"
    Image.new("RGBA", (120, 80), (10, 200, 30, 255)).save(src)
    info = enhance.enhance_image(src, tmp_path / "o.png", scale=3)
    assert (info["w"], info["h"], info["method"]) == (360, 240, "pillow")


def test_studio_api_project_flow(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from factory.settings import get_settings

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    from factory.panel.app import app

    c = TestClient(app)
    h = {"X-Panel-Key": "k"}
    assert c.get("/api/studio/projects").status_code == 401
    pid = c.post("/api/studio/projects", json={"name": "Demo"}, headers=h).json()["id"]
    img = tmp_path / "x.png"
    Image.new("RGB", (64, 48), "blue").save(img)
    r = c.put(f"/api/studio/projects/{pid}/assets?name=cover.png", content=img.read_bytes(), headers=h)
    assert r.status_code == 200, r.text
    a = r.json()["asset"]
    assert a["kind"] == "image" and a["w"] == 64 and "sig=" in a["url"]
    assert c.get(a["thumb_url"]).status_code == 200
    assert c.get(a["thumb_url"].replace("sig=", "sig=0")).status_code == 403
    tl = {"clips": [{"id": "c1", "asset": a["id"], "still": 2}], "overlays": [], "audio": []}
    v = c.patch(f"/api/studio/projects/{pid}", json={"timeline": tl}, headers=h).json()
    assert v["total"] == 2.0 and v["layout"][0]["len"] == 2.0
    bad = {"clips": [{"id": "c1", "asset": "nope000000"}]}
    assert c.patch(f"/api/studio/projects/{pid}", json={"timeline": bad}, headers=h).status_code == 422
    assert (
        c.put(f"/api/studio/projects/{pid}/assets?name=x.exe", content=b"x" * 200, headers=h).status_code
        == 415
    )
    assert [p["id"] for p in c.get("/api/studio/projects", headers=h).json()["projects"]] == [pid]


def test_chunked_upload_and_montaj_access(tmp_path, monkeypatch):
    import io

    from fastapi.testclient import TestClient

    from factory.settings import get_settings
    from factory.studio import montaj_app

    monkeypatch.setenv("PANEL_KEY", "k")
    get_settings.cache_clear()
    from factory.panel.app import app

    c = TestClient(app)
    h = {"X-Panel-Key": "k"}
    pid = c.post("/api/studio/projects", json={}, headers=h).json()["id"]
    buf = io.BytesIO()
    Image.new("RGB", (300, 200), "green").save(buf, "PNG")
    data = buf.getvalue()
    half = len(data) // 2
    url = f"/api/studio/projects/{pid}/assets?name=big.png&upload=abc123XYZ"
    assert c.put(url + "&part=0&last=0", content=data[:half], headers=h).json()["received"] == half
    a = c.put(url + "&part=1&last=1", content=data[half:], headers=h).json()["asset"]
    assert (a["w"], a["h"]) == (300, 200)
    assert (
        c.put(url.replace("abc", "zzz") + "&part=3&last=1", content=b"x" * 200, headers=h).status_code == 409
    )

    # a part re-sent after a dropped connection (&at=offset) must not duplicate bytes
    url2 = f"/api/studio/projects/{pid}/assets?name=b.png&upload=retry1"
    c.put(url2 + "&part=0&last=0&at=0", content=data[:half], headers=h)
    c.put(url2 + f"&part=1&last=0&at={half}", content=data[half:][:50], headers=h)  # broken attempt
    a2 = c.put(url2 + f"&part=1&last=1&at={half}", content=data[half:], headers=h).json()["asset"]
    assert (a2["w"], a2["upload"]) == (300, "retry1")

    # Montaj Pro behind the panel: no cookie -> 401; URL token -> cookie -> proxied
    monkeypatch.setattr(montaj_app, "ensure_running", lambda *a, **k: True)
    assert c.get("/montaj/", follow_redirects=False).status_code == 401
    launch = c.get("/api/montaj/launch", headers=h).json()["url"]
    r = c.get(launch, follow_redirects=False)
    assert r.status_code == 303 and montaj_app.COOKIE in r.headers["set-cookie"]

    async def fake_proxy(request, path):
        from fastapi.responses import PlainTextResponse

        return PlainTextResponse("montaj:" + path)

    monkeypatch.setattr(montaj_app, "proxy", fake_proxy)
    assert c.get("/montaj/api/config").text == "montaj:api/config"
    assert not montaj_app.check_token("1.1.forged")
