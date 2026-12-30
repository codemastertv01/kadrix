"""Demand radar + 70/20/10 topic strategy.

Is a topic really searched, is it growing, how strong is the competition, does it fit the channel?
Sources (all free): YouTube and Google autocomplete (what people type, per language), YouTube search
results for the best candidates (age and views/day of the top videos — 100 quota units each, capped),
the channel's own results (library) and its DNA topics. Google Trends has no official API, so it is not
used; the page always shows which sources answered and when (estimates are never shown as facts).

Score 0–100 = demand · growth · competition gap · channel fit · novelty. Every topic gets a bucket:
exploit (proven), adjacent (new nearby category, the niche guard keeps it on-topic), explore (a test).
Slots take buckets by the channel's mix (default 70/20/10); a topic can also be put on the next slot."""

from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from typing import Any

from factory.analysis.insights import topic_words
from factory.content.keywords import suggest
from factory.db import PublishSlot, kv_get, kv_set, session
from factory.timeutil import utcnow

log = logging.getLogger("factory")
BUCKETS = ("exploit", "adjacent", "explore")
DEFAULT_MIX = {"exploit": 70, "adjacent": 20, "explore": 10}
MODIFIERS = {
    "uz": ["qanday", "uyda", "eng"],
    "ru": ["как", "рецепт", "лучший"],
    "en": ["how to", "best", "easy"],
}
MAX_SEEDS = 10
MAX_SEARCHES = 6  # 600 quota units per refresh (of 10 000/day)
CLASSIFY = {
    "type": "object",
    "required": ["topics"],
    "properties": {
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["phrase", "bucket"],
                "properties": {
                    "phrase": {"type": "string"},
                    "bucket": {"enum": [*BUCKETS, "reject"]},
                    "path": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
                    "fit": {"type": "number", "minimum": 0, "maximum": 1},
                    "title": {"type": "string"},
                    "why": {"type": "string"},
                },
            },
        },
        "adjacent_categories": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
    },
}


def _key(cid: str) -> str:
    return f"radar:{cid}"


def cached(cid: str) -> dict[str, Any] | None:
    raw = kv_get(_key(cid))
    return json.loads(raw) if raw else None


# ---- collecting ------------------------------------------------------------------------------
_NOISE = re.compile(
    r"welcome|subscribe|channel|where .* meets|xush kelibsiz|obuna|kanal|добро пожаловать|подпис|канал", re.I
)

# Hype words describe a style, not what people search: "mouthwatering recipes" -> "recipes" (dropped as too
# generic), "sizzling steaks" -> "steaks". A phrase left with only generic words is not a seed.
_HYPE = {
    "mouthwatering", "mouth-watering", "delicious", "beautiful", "cinematic", "amazing", "awesome", "epic",
    "incredible", "stunning", "satisfying", "sizzling", "gooey", "juicy", "tasty", "yummy", "best",
    "ultimate",
    "perfect", "relaxing", "cozy", "aesthetic", "irresistible", "warm", "lazzatli", "mazali", "ajoyib",
    "chiroyli", "вкусный", "вкусные", "вкусная", "красивые", "красивый", "аппетитные", "идеальный",
}  # fmt: skip
_GENERIC = {
    "food", "foods", "meal", "meals", "recipe", "recipes", "video", "videos", "animation", "animations",
    "content", "dish", "dishes", "cooking", "taom", "taomlar", "retsept", "еда", "рецепты", "видео",
    "creativity", "happiness", "vibes", "moments", "moment", "visuals", "scenes", "inspiration", "inspired",
    "preparation", "kitchen", "watch", "enjoy", "discover", "get", "easy",
}  # fmt: skip
_LEAD = {
    "or", "and", "to", "with", "for", "the", "a", "an", "of", "discover", "watch", "enjoy", "get", "va", "и",
}  # fmt: skip


def _clean_phrase(words: list[str]) -> list[str]:
    kept = [w for w in words if w not in _HYPE]
    while kept and kept[0] in _LEAD:
        kept = kept[1:]
    return kept if any(w not in _GENERIC for w in kept) else []


def phrases_of(text: str, cfg=None) -> list[str]:
    """Short search seeds out of free text (a long channel description → 'japanese comfort food', 'ramen')."""
    names = {x.lower() for x in (getattr(cfg, "id", ""), getattr(cfg, "name", "")) if x}
    out = []
    for chunk in re.split(r"[,.;:!?()\[\]{}|/—–\n•]+| - | and | va | и ", str(text or "")):
        words = re.findall(r"[\w'’-]+", chunk.lower())
        if not words or len(words) > 4 or _NOISE.search(chunk):
            continue
        words = _clean_phrase(words)
        if not words:
            continue
        ph = " ".join(words)
        if len(ph) >= 3 and not any(n and n.replace(" ", "") in ph.replace(" ", "") for n in names):
            out.append(ph)
    return out


def seeds(cfg, own: list[dict[str, Any]], prev: dict[str, Any] | None) -> list[str]:
    out: list[str] = []

    def add(x: str) -> None:
        x = " ".join(str(x or "").split()[:4]).strip().lower()
        if len(x) >= 3 and x not in out:
            out.append(x)

    for s in cfg.radar_seeds:
        add(s)
    for ph in phrases_of(cfg.niche, cfg)[:4]:
        add(ph)
    for tp in ((cfg.dna or {}).get("topics") or [])[:4]:
        for ph in phrases_of(tp if isinstance(tp, str) else tp.get("name", ""), cfg)[:1]:
            add(ph)
    for v in sorted(own, key=lambda v: -v["views"])[:3]:
        for ph in phrases_of(v["title"], cfg)[:1]:
            add(" ".join(ph.split()[:3]))
    for c in ((prev or {}).get("adjacent") or [])[:3]:
        add(c)
    return out[:MAX_SEEDS]


def collect(seed_list: list[str], lang: str) -> dict[str, dict[str, Any]]:
    """phrase -> {yt_rank, web, hits, seeds}"""
    jobs = []
    for s in seed_list:
        jobs.append((s, s, "yt"))
        jobs.append((s, s, "web"))
        for m in MODIFIERS.get(lang, MODIFIERS["en"]):
            jobs.append((s, f"{s} {m}" if lang != "ru" or m != "как" else f"{m} {s}", "yt"))
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda j: (j, suggest(j[1], lang, source=j[2])), jobs))
    out: dict[str, dict[str, Any]] = {}
    for (seed, _, src), phrases in results:
        for rank, ph in enumerate(phrases[:10]):
            ph = ph.lower().strip()
            if len(ph) < 4:
                continue
            d = out.setdefault(ph, {"yt_rank": None, "web": False, "hits": 0, "seeds": []})
            d["hits"] += 1
            if seed not in d["seeds"]:
                d["seeds"].append(seed)
            if src == "web":
                d["web"] = True
            elif d["yt_rank"] is None or rank < d["yt_rank"]:
                d["yt_rank"] = rank
    return out


def demand(d: dict[str, Any]) -> float:
    rank = 1 - (d["yt_rank"] / 10) if d["yt_rank"] is not None else 0.2
    return round(min(1.0, 0.5 * rank + 0.3 * d["web"] + 0.2 * min(d["hits"] / 3, 1)), 3)


def _dedupe(phrases: dict[str, dict[str, Any]], limit: int = 40) -> list[str]:
    ranked = sorted(phrases, key=lambda p: -demand(phrases[p]))
    seen: list[frozenset[str]] = []
    out = []
    for p in ranked:
        w = topic_words(p)
        if not w or w in seen:
            continue
        seen.append(w)
        out.append(p)
        if len(out) >= limit:
            break
    return out


def own_signal(phrase: str, own: list[dict[str, Any]], med: float) -> float | None:
    """Views of our similar videos ÷ channel median (None = never made)."""
    w = topic_words(phrase)
    similar = [v for v in own if len(w & topic_words(v["title"])) >= max(1, min(2, len(w) - 1))]
    if not similar or not med:
        return None
    return round(median(v["views"] for v in similar) / med, 2)


def competition(rows: list[dict[str, Any]]) -> tuple[float, float]:
    """(growth, gap) from the top search results."""
    if not rows:
        return 0.5, 0.5
    total = sum(r["per_day"] for r in rows) or 1
    young = [r for r in rows if r["age_days"] <= 60]
    growth = min(1.0, sum(r["per_day"] for r in young) / total * 1.5) if young else 0.1
    weak = [r for r in rows if r["views"] < 10_000 or r["age_days"] > 730]
    return round(growth, 3), round(len(weak) / len(rows), 3)


# ---- classifying (niche guard, bucket, topic map) ---------------------------------------------
def rule_classify(cands: list[dict[str, Any]], cfg) -> dict[str, Any]:
    niche = topic_words(cfg.niche or "") | {
        w
        for tp in ((cfg.dna or {}).get("topics") or [])
        for w in topic_words(tp if isinstance(tp, str) else "")
    }
    out = []
    for c in cands:
        w = topic_words(c["phrase"])
        fit = 1.0 if w & niche else 0.5
        if (c.get("own") or 0) >= 1.2:
            bucket = "exploit"
        elif c.get("own") is not None or fit == 1.0:
            bucket = "adjacent" if c.get("own") is None else "exploit"
        else:
            bucket = "explore"
        head = (cfg.niche or "Kanal").split(",")[0].strip().capitalize()
        out.append(
            {
                "phrase": c["phrase"],
                "bucket": bucket,
                "fit": fit,
                "path": [head, c["phrase"].split()[0].capitalize()],
                "title": c["phrase"][:1].upper() + c["phrase"][1:],
                "why": "",
            }
        )
    return {"topics": out, "adjacent_categories": []}


def classify(cands: list[dict[str, Any]], cfg) -> dict[str, Any]:
    from factory.content.llm import run_skill_json

    ctx = {
        "channel": {"niche": cfg.niche, "language": cfg.language, "audience": cfg.audience},
        "dna_topics": (cfg.dna or {}).get("topics"),
        "candidates": [{k: c.get(k) for k in ("phrase", "demand", "own", "growth", "gap")} for c in cands],
    }
    instr = (
        "You are the channel's content strategist. Candidates are REAL search phrases (YouTube/Google "
        "autocomplete) with signals: demand 0-1, own = our similar videos' views ÷ channel median (null = "
        "never made), growth/gap 0-1 from YouTube search results. For each candidate: bucket = exploit "
        "(proven on this channel or the core niche), adjacent (a new nearby category with demand — e.g. food "
        "channel: Japanese is hot → Korean/Thai), explore (a test: new format/angle, still in niche), or "
        "reject (off-niche, would confuse the audience — the NICHE GUARD; also spam/brand/person names). "
        "path = topic map from broad to narrow, 2-4 levels, in the channel language (e.g. Ovqat > Osiyo > "
        "Yapon > Ramen). fit 0-1. title = one strong video title idea in the channel language. why = one "
        "short reason in the channel language. adjacent_categories = up to 6 nearby categories worth "
        "researching next time (short search seeds in the channel language)."
    )
    try:
        return run_skill_json(
            "trend-researcher", instr, CLASSIFY, context=ctx, fake=lambda: rule_classify(cands, cfg)
        )
    except Exception as e:  # noqa: BLE001
        log.warning("radar classify fell back to rules: %s", e)
        return rule_classify(cands, cfg)


def topic_map(topics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    root: dict[str, Any] = {}
    for tp in topics:
        node = root
        for name in tp.get("path") or ["—"]:
            node = node.setdefault(name, {"_topics": []})
        node["_topics"].append(tp["phrase"])

    def walk(d: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {"name": k, "topics": v["_topics"], "children": walk(v)} for k, v in d.items() if k != "_topics"
        ]

    return walk(root)


# ---- refresh -----------------------------------------------------------------------------------
def refresh(cid: str, use_search: bool = True, data=None) -> dict[str, Any]:
    from factory.channel_config import load_config

    cfg = load_config(cid)
    lang = cfg.language
    prev = cached(cid)
    sources: dict[str, str] = {"trends": "—"}
    own: list[dict[str, Any]] = []
    meds: dict[str, int] = {}
    try:
        from factory.analysis.library import library

        lib = library(cid, data=data)
        own, meds = [v for v in lib["videos"] if v["privacy"] == "public"], lib["median"]
        sources["own"] = f"ok ({len(own)})"
    except Exception as e:  # noqa: BLE001 - e.g. the channel token expired
        sources["own"] = f"error: {str(e)[:80]}"
    seed_list = seeds(cfg, own, prev)
    phrases = collect(seed_list, lang)
    sources["autocomplete"] = f"ok ({len(phrases)})" if phrases else "error"
    med = median([v["views"] for v in own]) if own else 0
    recent_titles = _recent_titles(cid)
    cands = []
    for p in _dedupe(phrases):
        ratio = own_signal(p, own, med)
        made = any(topic_words(p) and topic_words(p) <= topic_words(t) for t in recent_titles)
        cands.append(
            {"phrase": p, "demand": demand(phrases[p]), "own": ratio, "novelty": 0.2 if made else 1.0}
        )
    # competition for the best few (quota)
    cands.sort(key=lambda c: -(c["demand"] + (0.3 if (c["own"] or 0) >= 1.2 else 0)))
    if use_search and cands:
        try:
            from factory.youtube.data import YouTubeDataClient, search_competition

            if data is None:
                from factory.youtube.auth import get_credentials

                data = YouTubeDataClient(get_credentials(cid))
            for c in cands[:MAX_SEARCHES]:
                c["growth"], c["gap"] = competition(search_competition(data, c["phrase"], lang)["results"])
            sources["search"] = f"ok ({min(len(cands), MAX_SEARCHES)})"
        except Exception as e:  # noqa: BLE001
            sources["search"] = f"error: {str(e)[:80]}"
    else:
        sources["search"] = "skipped"
    cls = classify(cands, cfg) if cands else {"topics": [], "adjacent_categories": []}
    by_phrase = {c["phrase"]: c for c in cands}
    topics = []
    for tp in cls["topics"]:
        c = by_phrase.get(tp["phrase"].lower().strip())
        if not c or tp["bucket"] == "reject":
            continue
        growth, gap = c.get("growth"), c.get("gap")
        fit = float(tp.get("fit", 0.7))
        score = 100 * (
            0.35 * c["demand"]
            + 0.2 * (0.5 if growth is None else growth)
            + 0.2 * (0.5 if gap is None else gap)
            + 0.15 * fit
            + 0.1 * c["novelty"]
        )
        if (c["own"] or 0) >= 1.2:
            score += 5
        labels = []
        if growth is not None and growth >= 0.6:
            labels.append("growing")
        if gap is not None and gap >= 0.6:
            labels.append("gap")
        if (c["own"] or 0) >= 1.2:
            labels.append("proven")
        if tp["bucket"] == "explore":
            labels.append("test")
        topics.append(
            {
                **c,
                "bucket": tp["bucket"],
                "path": tp.get("path") or [],
                "title": tp.get("title") or c["phrase"],
                "why": tp.get("why", ""),
                "fit": fit,
                "score": round(min(score, 100)),
                "labels": labels,
                "sources": phrases[c["phrase"]]["seeds"],
                "web": phrases[c["phrase"]]["web"],
            }
        )
    topics.sort(key=lambda x: -x["score"])
    out = {
        "at": utcnow().isoformat(timespec="seconds"),
        "_ts": time.time(),
        "seeds": seed_list,
        "sources": sources,
        "topics": topics,
        "map": topic_map(topics),
        "adjacent": cls.get("adjacent_categories") or [],
        "mix": mix_stats(cid, cfg, own),
        "best_hours": _best_hours(own),
        "median": meds,
    }
    kv_set(_key(cid), json.dumps(out, ensure_ascii=False))
    return out


def _recent_titles(cid: str) -> list[str]:
    with session() as s:
        from sqlmodel import select

        rows = s.exec(
            select(PublishSlot)
            .where(PublishSlot.channel_id == cid)
            .order_by(PublishSlot.publish_at.desc())
            .limit(30)
        ).all()
    return [r.title for r in rows if r.title]


def _best_hours(own: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from factory.youtube.analytics import best_upload_hours

    try:
        return best_upload_hours(own) if own else []
    except Exception:  # noqa: BLE001
        return []


# ---- 70/20/10 strategy ----------------------------------------------------------------------
def _slot_bucket(slot_id: str) -> str | None:
    from factory.pipeline import slot_dir

    p = slot_dir(slot_id) / "idea.json"
    try:
        return json.loads(p.read_text("utf-8")).get("bucket") if p.exists() else None
    except (OSError, ValueError):
        return None


def mix_stats(cid: str, cfg, own: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Target mix vs the last 20 slots, and how each bucket performed (median views)."""
    from sqlmodel import select

    with session() as s:
        rows = s.exec(
            select(PublishSlot)
            .where(PublishSlot.channel_id == cid)
            .order_by(PublishSlot.publish_at.desc())
            .limit(20)
        ).all()
    views = {v["id"]: v["views"] for v in own or []}
    count = dict.fromkeys(BUCKETS, 0)
    perf: dict[str, list[int]] = {b: [] for b in BUCKETS}
    for r in rows:
        b = _slot_bucket(r.id)
        if b in count:
            count[b] += 1
            if r.video_id in views:
                perf[b].append(views[r.video_id])
    return {
        "target": cfg.topic_mix or DEFAULT_MIX,
        "recent": count,
        "median_views": {b: int(median(v)) if v else None for b, v in perf.items()},
    }


def pick_bucket(cid: str) -> str:
    from factory.channel_config import load_config

    st = mix_stats(cid, load_config(cid))
    total = sum(st["recent"].values()) + 1
    tgt = st["target"]
    tsum = sum(tgt.values()) or 1
    deficit = {b: tgt.get(b, 0) / tsum - st["recent"][b] / total for b in BUCKETS}
    return max(BUCKETS, key=lambda b: (deficit[b], -BUCKETS.index(b)))


def strategy_for_slot(cid: str, out_dir) -> dict[str, Any]:
    """What generate_ideas should aim at: the owner's chosen topic, or the bucket + radar topics."""
    tp = out_dir / "topic.json"
    if tp.exists():
        chosen = json.loads(tp.read_text("utf-8"))
        return {"bucket": chosen.get("bucket", "exploit"), "chosen": chosen}
    bucket = pick_bucket(cid)
    rad = cached(cid) or {}
    pool = [t for t in rad.get("topics", []) if t["bucket"] == bucket][:8]
    return {"bucket": bucket, "radar_topics": [{k: t[k] for k in ("phrase", "title", "score")} for t in pool]}


def assign(cid: str, phrase: str, fmt: str | None = None) -> PublishSlot | None:
    """ "Make a video on this topic": the next planned slot without an idea gets topic.json."""
    from sqlmodel import select

    from factory.pipeline import slot_dir

    rad = cached(cid) or {}
    tp = next(
        (t for t in rad.get("topics", []) if t["phrase"] == phrase), {"phrase": phrase, "bucket": "explore"}
    )
    with session() as s:
        q = select(PublishSlot).where(
            PublishSlot.channel_id == cid, PublishSlot.status == "planned", PublishSlot.publish_at > utcnow()
        )
        if fmt:
            q = q.where(PublishSlot.format == fmt)
        slots = s.exec(q.order_by(PublishSlot.publish_at)).all()
    for slot in slots:
        d = slot_dir(slot.id)
        if (d / "idea.json").exists() or (d / "topic.json").exists():
            continue
        d.mkdir(parents=True, exist_ok=True)
        keep = {k: tp.get(k) for k in ("phrase", "bucket", "title", "why", "score")}
        (d / "topic.json").write_text(json.dumps(keep, ensure_ascii=False, indent=2), "utf-8")
        return slot
    return None
