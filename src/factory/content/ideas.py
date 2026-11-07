import json
from pathlib import Path
from typing import Any

from factory.content import keywords
from factory.content.llm import run_skill_json
from factory.content.schemas import IDEAS


def generate_ideas(ctx: dict[str, Any], out_dir: Path, recent_titles: list[str]) -> dict[str, Any]:
    ch = ctx["channel"]
    hints = keywords.research([ch.get("niche", "")], ch.get("language", "uz"), limit=20)
    c = dict(ctx, recent_titles=recent_titles[:30], youtube_search_suggestions=hints)
    res = run_skill_json(
        "content-strategist",
        "Also apply the `trend-researcher` skill. Propose exactly 3 video ideas for this slot, "
        "score each 0-10 (hook potential, search/trend demand, fit with channel learnings), "
        "do NOT repeat recent_titles, prefer topics matching youtube_search_suggestions (real "
        "searches people type), and set `best` to the index of the strongest idea. "
        "Write in the channel language.",
        IDEAS,
        context=c,
        fake=lambda: _fake(ctx),
    )
    (out_dir / "idea.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), "utf-8")
    return res


def _fake(ctx: dict[str, Any]) -> dict[str, Any]:
    niche = ctx["channel"].get("niche") or "ovqat"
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
