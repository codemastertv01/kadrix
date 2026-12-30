import json
from pathlib import Path
from typing import Any

from factory.content import keywords
from factory.content.llm import run_skill_json
from factory.content.schemas import IDEAS


def generate_ideas(ctx: dict[str, Any], out_dir: Path, recent_titles: list[str]) -> dict[str, Any]:
    ch = ctx["channel"]
    hints = keywords.research([ch.get("niche", "")], ch.get("language", "uz"), limit=20)
    strat = _strategy(ch.get("id", ""), out_dir)
    c = dict(ctx, recent_titles=recent_titles[:30], youtube_search_suggestions=hints, strategy=strat)
    extra = ""
    if strat.get("chosen"):
        extra = (
            " The OWNER CHOSE THIS TOPIC (strategy.chosen.phrase, a real search phrase): all 3 ideas must be "
            "about it — different angles/hooks of the same topic."
            + (" Owner's wishes (strategy.chosen.note) come first." if strat["chosen"].get("note") else "")
        )
    elif strat.get("bucket"):
        extra = (
            f" TOPIC STRATEGY: this slot is '{strat['bucket']}' (exploit = proven on this channel; "
            "adjacent = a nearby new category with demand, still in the niche; explore = a small test of a "
            "new angle or format). Prefer strategy.radar_topics (scored demand-radar topics of this "
            "bucket) when they fit."
        )
    res = run_skill_json(
        "content-strategist",
        "Also apply the `trend-researcher` skill. Propose exactly 3 video ideas for this slot, "
        "score each 0-10 (hook potential, search/trend demand, fit with channel learnings), "
        "do NOT repeat recent_titles, prefer topics matching youtube_search_suggestions (real "
        "searches people type), and set `best` to the index of the strongest idea. "
        "Write in the channel language." + extra,
        IDEAS,
        context=c,
        fake=lambda: _fake(ctx, strat),
    )
    res["bucket"] = strat.get("bucket")
    if strat.get("chosen"):
        res["topic"] = strat["chosen"].get("phrase")
    (out_dir / "idea.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), "utf-8")
    return res


def _strategy(cid: str, out_dir: Path) -> dict[str, Any]:
    from factory.analysis.radar import strategy_for_slot

    try:
        return strategy_for_slot(cid, out_dir) if cid else {}
    except Exception:  # noqa: BLE001 - strategy is a hint, never a blocker
        return {}


def _fake(ctx: dict[str, Any], strat: dict[str, Any] | None = None) -> dict[str, Any]:
    niche = ((strat or {}).get("chosen") or {}).get("phrase") or ctx["channel"].get("niche") or "ovqat"
    sid = ctx["slot"]["id"]
    return {
        "ideas": [
            {
                "title": f"{niche}: 1 daqiqada sir #{sid[:4]}",
                "angle": "tez retsept",
                "score": 8.5,
                "why": "qisqa, kuchli hook",
            },
            {
                "title": f"{niche}: 3 ta xato",
                "angle": "xatolar ro'yxati",
                "score": 7.0,
                "why": "ko'p qidiriladi",
            },
            {
                "title": f"{niche}: arzon va mazali",
                "angle": "byudjet",
                "score": 6.5,
                "why": "keng auditoriya",
            },
        ],
        "best": 0,
    }
