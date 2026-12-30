"""Open a produced video in Kadrix Studio: its scene clips go on the main track in order, the cover/thumbnail
is added (and placed as the 0.4 s cover card when the cover intro is on), and the finished mix is in the
media bin — so the owner can re-edit by hand from the bot with one tap."""

from __future__ import annotations

import json
import shutil
from typing import Any

from factory.pipeline import Production, flow_clip, get_slot, slot_dir
from factory.studio import store
from factory.studio.timeline import Timeline


def from_slot(slot_id: str, owner_id: int) -> dict[str, Any]:
    slot = get_slot(slot_id)
    d = slot_dir(slot_id)
    sb = json.loads((d / "storyboard.json").read_text("utf-8"))
    title = ""
    try:
        title = json.loads((d / "package.json").read_text("utf-8"))["metadata"]["title"]
    except (OSError, KeyError, ValueError):
        title = slot_id
    p = store.create(owner_id, title)
    media = store.pdir(p["id"]) / "media"

    def add(src, name: str) -> dict[str, Any] | None:
        if not src.exists():
            return None
        tmp = media / f"_up_{name}"
        shutil.copyfile(src, tmp)
        return store.add_asset(p, tmp, name)

    clips = []
    for sc in sb["scenes"]:
        n = sc["n"]
        src = flow_clip(d, n)
        if not src.exists():
            src = d / "clips" / f"norm_{n:02d}.mp4"
        a = add(src, f"{n:02d}_sahna{src.suffix}")
        if a:
            clips.append({"id": f"c{n:02d}", "asset": a["id"]})
    overlays = []
    cover = add(d / "cover_frame.jpg", "muqova_kadr.jpg") or add(d / "thumbnail.jpg", "muqova.jpg")
    if (d / "cover_frame.jpg").exists():  # vertical cover card + the 16:9 YouTube thumbnail
        add(d / "thumbnail.jpg", "thumbnail.jpg")
    if cover and Production(slot).intro_wanted():
        overlays.append({"id": "cover", "asset": cover["id"], "start": 0, "dur": 0.4, "full": True})
    add(d / "audio.wav", "ovoz_musiqa.wav")
    add(d / "final.mp4", "tayyor_video.mp4")
    out = {"aspect": "9:16" if slot.format == "short" else "16:9", "resolution": "1080p"}
    p["timeline"] = Timeline.model_validate(
        {"clips": clips, "overlays": overlays, "audio": [], "output": out}
    ).model_dump(by_alias=True)
    store.save(p)
    return p
