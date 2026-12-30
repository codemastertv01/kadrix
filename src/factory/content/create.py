"""Content creation on demand (the app's «✨ Yaratish» tab): the owner gives a topic (or picks one from the
radar) and gets the whole content pack at once: idea + hooks, timed script, storyboard with per-scene
image/video prompts, the YouTube package (titles, description, tags, thumbnail text) and the production pack.

It is a real publish slot: the next free planned slot of that format takes the topic (a new slot is added
when none is free), and the content steps are run now. Every step is cached by its file, so the factory
later goes on from the storyboard (visuals, voice, montage…) exactly as for any other slot. Only claude -p
(the owner's subscription) is used — no paid API.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import timedelta
from typing import Any

from sqlmodel import select

from factory.db import PublishSlot, kv_get, kv_set, session
from factory.pipeline import Production, get_slot, save_slot, slot_dir
from factory.timeutil import fmt_local, utcnow

log = logging.getLogger("factory")
MARK = "created.json"


def _thread(sid: str) -> str:
    return f"create-{sid}"


def is_running(sid: str) -> bool:
    return any(t.name == _thread(sid) and t.is_alive() for t in threading.enumerate())


def status(sid: str) -> str:
    st = kv_get(f"create:{sid}") or ""
    if st == "running" and not is_running(sid):
        return "interrupted"  # the service restarted mid-way: the cached steps make a re-run cheap
    return st


def _free_slot(cid: str, fmt: str) -> PublishSlot:
    """Next planned future slot of this format that has no idea yet; a new one after the last otherwise."""
    with session() as s:
        slots = s.exec(
            select(PublishSlot)
            .where(PublishSlot.channel_id == cid, PublishSlot.format == fmt)
            .where(PublishSlot.publish_at > utcnow())
            .order_by(PublishSlot.publish_at)
        ).all()
    for slot in slots:
        d = slot_dir(slot.id)
        if slot.status == "planned" and not slot.step and not (d / "idea.json").exists():
            return slot
    last = slots[-1].publish_at if slots else utcnow().replace(hour=13, minute=0, second=0, microsecond=0)
    slot = PublishSlot(channel_id=cid, format=fmt, publish_at=last + timedelta(days=1))
    with session() as s:
        s.add(slot)
        s.commit()
        s.refresh(slot)
    return slot


def start(cid: str, topic: str, fmt: str, note: str = "", bucket: str = "exploit") -> PublishSlot:
    slot = _free_slot(cid, fmt)
    d = slot_dir(slot.id)
    d.mkdir(parents=True, exist_ok=True)
    chosen = {"phrase": topic.strip()[:200], "bucket": bucket, "note": note.strip()[:1000]}
    (d / "topic.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=2), "utf-8")
    (d / MARK).write_text(
        json.dumps({"topic": chosen["phrase"], "note": chosen["note"], "at": str(utcnow())}),
        "utf-8",
    )
    run_async(slot.id)
    return slot


def run_async(sid: str) -> None:
    if is_running(sid):
        return
    kv_set(f"create:{sid}", "running")
    threading.Thread(target=_work, args=(sid,), name=_thread(sid), daemon=True).start()


def _work(sid: str) -> None:
    try:
        build(sid)
        kv_set(f"create:{sid}", "done")
    except Exception as e:  # noqa: BLE001
        log.exception("content create %s failed", sid)
        kv_set(f"create:{sid}", f"error: {str(e)[-300:]}")


def build(sid: str) -> None:
    """ideas → script → storyboard → YouTube package → production pack (each skipped when done)."""
    from factory.content.prompts import load_pack, make_pack

    slot = get_slot(sid)
    prod = Production(slot)
    prod.run(until="storyboard")
    save_slot(prod.slot)
    prod.step_package()
    if not load_pack(prod.dir):
        make_pack(prod.ctx, prod.storyboard(), prod.dir, prod.cfg.language)


def _load(p) -> Any:
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def summary(sid: str) -> dict[str, Any]:
    slot = get_slot(sid)
    d = slot_dir(sid)
    mark = _load(d / MARK) or {}
    ideas = _load(d / "idea.json")
    idea = ideas["ideas"][ideas["best"]] if ideas else None
    pkg = (_load(d / "package.json") or {}).get("metadata")
    sb = _load(d / "storyboard.json")
    return {
        "id": sid,
        "topic": mark.get("topic", ""),
        "format": slot.format,
        "when": fmt_local(slot.publish_at),
        "status": status(sid),
        "slot_status": slot.status,
        "idea": idea and {k: idea[k] for k in ("title", "angle", "hook", "why", "summary") if idea.get(k)},
        "title": (pkg or {}).get("title") or (idea or {}).get("title") or "",
        "scenes": len(sb["scenes"]) if sb else 0,
        "steps": {
            "idea": bool(ideas),
            "script": (d / "script.json").exists(),
            "storyboard": bool(sb),
            "package": bool(pkg),
            "prompts": (d / "pack.json").exists(),
        },
    }


def recent(cid: str, limit: int = 20) -> list[dict[str, Any]]:
    with session() as s:
        slots = s.exec(
            select(PublishSlot)
            .where(PublishSlot.channel_id == cid)
            .order_by(PublishSlot.created_at.desc())
            .limit(200)
        ).all()
    out = []
    for slot in slots:
        if (slot_dir(slot.id) / MARK).exists():
            out.append(summary(slot.id))
        if len(out) >= limit:
            break
    return out
