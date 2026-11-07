import json
from pathlib import Path
from typing import Any

from factory.content import keywords
from factory.content.llm import run_skill_json
from factory.content.schemas import PACKAGE


def chapters_text(sections: list[dict[str, Any]]) -> str:
    lines = []
    for s in sections:
        t = int(s["start_s"])
        lines.append(f"{t // 60}:{t % 60:02d} {s['title']}")
    if lines:
        lines[0] = "0:00" + lines[0][lines[0].index(" ") :]
    return "\n".join(lines)


def make_package(
    ctx: dict[str, Any], idea: dict[str, Any], script: dict[str, Any], out_dir: Path
) -> dict[str, Any]:
    ch = ctx["channel"]
    lang = ch.get("language", "uz")
    extra = [x for x in ch.get("seo_languages") or [] if x and x != lang]
    hints = keywords.research([idea.get("title", ""), ch.get("niche", "")], lang)
    loc_rule = (
        f" Also fill `localizations` with a translated, SEO-adapted title and description for each of "
        f"{extra} (keys = those language codes; adapt keywords to how people search in that language, "
        "do not translate word-for-word; keep hashtags out of these)."
        if extra
        else " Leave `localizations` out."
    )
    res = run_skill_json(
        "seo-optimizer",
        f"Create the YouTube package in language '{lang}': exactly 3 title options (<= 70 chars ideal, "
        "hard max 100) with the main search phrase in the first 40 chars, pick best_title, a description "
        "(first 2 lines = hook + main search phrases, then value lines; no fake claims), 15-25 tags "
        "(exact search phrases from youtube_search_suggestions first, then broad + specific + spelling "
        "variants), 3-5 hashtags (include #shorts for short format), thumbnail_text (<= 4 words)." + loc_rule,
        PACKAGE,
        context=dict(ctx, idea=idea, script=script, youtube_search_suggestions=hints),
        fake=lambda: _fake(ctx, idea),
    )
    meta = {
        "title": res["titles"][res["best_title"]],
        "description": res["description"].strip(),
        "tags": _fit_tags(res["tags"]),
        "language": lang,
        "category_id": ch.get("category_id") or ctx.get("category_id") or "27",
    }
    locs = {k: v for k, v in (res.get("localizations") or {}).items() if k in extra}
    if locs:
        meta["localizations"] = locs
    if ctx["slot"]["format"] == "long" and len(script["sections"]) >= 3:
        chapters = "\n\n" + chapters_text(script["sections"])
        meta["description"] += chapters
        for v in locs.values():
            v["description"] = v["description"].strip() + chapters
    meta["description"] += "\n\n" + " ".join(res["hashtags"])
    out = {"package": res, "metadata": meta, "search_suggestions": hints}
    (out_dir / "package.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf-8")
    return out


def _fit_tags(tags: list[str], limit: int = 480) -> list[str]:
    """YouTube rejects tags over 500 chars total (multi-word tags count their quotes)."""
    out, total, seen = [], 0, set()
    for t in tags:
        t = t.strip().lstrip("#")
        if not t or t.lower() in seen:
            continue
        cost = len(t) + (2 if " " in t else 0) + 1
        if total + cost > limit:
            break
        out.append(t)
        seen.add(t.lower())
        total += cost
    return out


def _fake(ctx: dict[str, Any], idea: dict[str, Any]) -> dict[str, Any]:
    t = idea["title"][:90]
    tags = ["shorts"] if ctx["slot"]["format"] == "short" else []
    return {
        "titles": [t, t + " (oson)", t + " | sir"],
        "best_title": 0,
        "description": f"{t}\nBatafsil videoda.",
        "tags": tags + ["retsept", "ovqat"],
        "hashtags": ["#shorts"] if tags else ["#retsept"],
        "thumbnail_text": "SIR!",
    }
