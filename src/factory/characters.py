"""Character library: several recurring characters per channel, each with a name, role, personality,
way of speaking, catch-phrases, a precise look (English prompt paragraph), 1–6 reference images,
a voice description and an optional voice sample.

Stored next to the channel config: config/channels/<cid>_characters/<char_id>/{card.json, img_N.jpg,
voice.*}. Only "approved" cards are used in production; cards drafted from the channel's own videos
(DNA) wait for the owner's OK. Storyboards mark which characters are in each scene, so prompts carry
exactly their look and Veo/Flow get their reference images."""

from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from factory.media import ffmpeg
from factory.settings import get_settings
from factory.timeutil import utcnow

MAX_IMAGES = 6
VOICE_EXT = (".wav", ".mp3", ".ogg", ".oga", ".m4a", ".opus")
FIELDS = ("name", "role", "persona", "speech_style", "look", "voice", "catchphrases", "outfits", "status")
_lock = threading.Lock()


def root(cid: str) -> Path:
    return get_settings().config_dir / f"{Path(cid).name}_characters"


def _dir(cid: str, char_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", char_id):
        raise KeyError(char_id)
    return root(cid) / char_id


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30]
    return s or "personaj"


def _clean(card: dict[str, Any]) -> dict[str, Any]:
    out = {k: card.get(k) for k in FIELDS if k in card}
    for k in ("name", "role", "persona", "speech_style", "look", "voice"):
        if k in out:
            out[k] = str(out[k] or "").strip()[: 1200 if k == "look" else 400]
    for k in ("catchphrases", "outfits"):
        if k in out:
            vals = out[k] if isinstance(out[k], list) else str(out[k] or "").split("\n")
            out[k] = [str(x).strip()[:200] for x in vals if str(x).strip()][:10]
    if out.get("status") not in (None, "approved", "draft"):
        out.pop("status")
    return out


def load(cid: str, char_id: str) -> dict[str, Any]:
    p = _dir(cid, char_id) / "card.json"
    if not p.exists():
        raise KeyError(char_id)
    card = json.loads(p.read_text("utf-8"))
    card["images"] = [x.name for x in images(cid, char_id)]
    v = voice_sample(cid, char_id)
    card["voice_sample"] = v.name if v else ""
    return card


def list_all(cid: str) -> list[dict[str, Any]]:
    d = root(cid)
    if not d.exists():
        return []
    cards = []
    for sub in sorted(d.iterdir()):
        if (sub / "card.json").exists():
            cards.append(load(cid, sub.name))
    return sorted(cards, key=lambda c: (c.get("status") != "approved", c.get("created", "")))


def approved(cid: str) -> list[dict[str, Any]]:
    return [c for c in list_all(cid) if c.get("status") == "approved"]


def save(cid: str, card: dict[str, Any], char_id: str | None = None) -> dict[str, Any]:
    with _lock:
        if char_id:
            cur = load(cid, char_id)
        else:
            base = slug(card.get("name") or "")
            char_id, i = base, 2
            while (root(cid) / char_id).exists():
                char_id, i = f"{base}-{i}", i + 1
            cur = {"id": char_id, "status": "approved", "source": "owner", "created": utcnow().isoformat()}
        cur.update(_clean(card))
        if not cur.get("name"):
            raise ValueError("name")
        d = _dir(cid, char_id)
        d.mkdir(parents=True, exist_ok=True)
        keep = {k: v for k, v in cur.items() if k not in ("images", "voice_sample")}
        (d / "card.json").write_text(json.dumps(keep, ensure_ascii=False, indent=2), "utf-8")
    return load(cid, char_id)


def delete(cid: str, char_id: str) -> None:
    d = _dir(cid, char_id)
    if d.exists():
        shutil.rmtree(d)


def images(cid: str, char_id: str) -> list[Path]:
    d = _dir(cid, char_id)
    return sorted(d.glob("img_*.jpg"), key=lambda p: int(p.stem.split("_")[1])) if d.exists() else []


def add_image(cid: str, char_id: str, src: Path) -> str:
    """Add a reference image (front view first is best). Returns its file name."""
    load(cid, char_id)
    have = images(cid, char_id)
    if len(have) >= MAX_IMAGES:
        raise ValueError("max_images")
    n = max([int(p.stem.split("_")[1]) for p in have], default=0) + 1
    out = _dir(cid, char_id) / f"img_{n}.jpg"
    ffmpeg.run(["-i", str(src), "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2", "-q:v", "3", str(out)])
    return out.name


def remove_image(cid: str, char_id: str, name: str) -> None:
    if re.fullmatch(r"img_\d+\.jpg", name):
        (_dir(cid, char_id) / name).unlink(missing_ok=True)


def voice_sample(cid: str, char_id: str) -> Path | None:
    d = _dir(cid, char_id)
    found = [p for p in d.glob("voice.*") if p.suffix in VOICE_EXT] if d.exists() else []
    return found[0] if found else None


def set_voice_sample(cid: str, char_id: str, src: Path, ext: str) -> str:
    load(cid, char_id)
    ext = ext if ext in VOICE_EXT else ".ogg"
    for old in _dir(cid, char_id).glob("voice.*"):
        old.unlink()
    out = _dir(cid, char_id) / f"voice{ext}"
    shutil.copyfile(src, out)
    return out.name


# ---- production helpers ---------------------------------------------------------------
def brief(cid: str) -> list[dict[str, Any]]:
    """What the writers need (approved characters only)."""
    keys = ("id", "name", "role", "persona", "speech_style", "catchphrases", "voice")
    return [{k: c.get(k) for k in keys if c.get(k)} for c in approved(cid)]


def by_ids(cid: str, ids: list[str] | None) -> list[dict[str, Any]]:
    chars = approved(cid)
    if not ids:
        return []
    want = {str(i).lower() for i in ids}
    return [c for c in chars if c["id"] in want or c["name"].lower() in want]


def look_prompt(chars: list[dict[str, Any]]) -> str:
    """'Mori: <look>. Bobo: <look>' — the exact look of every character in the scene."""
    parts = []
    for c in chars:
        look = (c.get("look") or "").strip().rstrip(". ")
        if look:
            parts.append(f"{c['name']}: {look}" if len(chars) > 1 else look)
    return ". ".join(parts)


def ref_images(cid: str, ids: list[str] | None = None, limit: int = 3) -> list[Path]:
    """Reference images for Veo/Flow: the first image of each character in the scene (or of all approved
    characters), topped up with their other images; falls back to the DNA frames."""
    chars = by_ids(cid, ids) if ids else approved(cid)
    per = [images(cid, c["id"]) for c in chars]
    out: list[Path] = []
    for depth in range(MAX_IMAGES):
        for imgs in per:
            if depth < len(imgs) and len(out) < limit:
                out.append(imgs[depth])
    if out:
        return out
    from factory.analysis.dna import ref_images as dna_refs

    return dna_refs(cid)


def from_dna(cid: str) -> dict[str, Any] | None:
    """Draft a card from what the channel DNA learnt (character bible + best frames). Owner approves it.
    Re-running updates the same draft; an approved DNA card is left as the owner edited it."""
    from factory.analysis.dna import ref_images as dna_refs
    from factory.channel_config import load_config

    cfg = load_config(cid)
    ch = (cfg.dna or {}).get("character") or {}
    if not ch.get("present"):
        return None
    existing = next((c for c in list_all(cid) if c.get("source") == "dna"), None)
    if existing and existing.get("status") == "approved":
        return existing
    card = {
        "name": ch.get("name") or (f"{cfg.name} qahramoni" if getattr(cfg, "name", "") else "Personaj"),
        "role": "asosiy qahramon",
        "persona": ch.get("personality") or "",
        "look": ch.get("prompt") or "",
        "voice": cfg.character_voice or ch.get("voice") or "",
        "status": "draft",
    }
    card = save(cid, card, existing["id"] if existing else None)
    if not existing:
        p = _dir(cid, card["id"]) / "card.json"
        data = json.loads(p.read_text("utf-8"))
        data["source"] = "dna"
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        for ref in dna_refs(cid):
            add_image(cid, card["id"], ref)
    return load(cid, card["id"])


def main(cid: str) -> dict[str, Any]:
    """The channel's main character (bot uploads of "the character image / voice" go here)."""
    cards = list_all(cid)
    if cards:
        return cards[0]
    return from_dna(cid) or save(cid, {"name": "Personaj 1", "role": "asosiy qahramon"})
