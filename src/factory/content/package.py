import json
from pathlib import Path
from typing import Any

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
    res = run_skill_json(
        "seo-optimizer",
        "Create the YouTube package: exactly 3 title options (<= 70 chars ideal, hard max 100), "
        "pick best_title, a description (first 2 lines hook + keywords; no fake claims), 10-20 "
        "tags, 3-5 hashtags (include #shorts for short format), thumbnail_text (<= 4 words, "
        "for thumbnail-designer). Write in the channel language.",
        PACKAGE,
        context=dict(ctx, idea=idea, script=script),
        fake=lambda: _fake(ctx, idea),
    )
    meta = {
        "title": res["titles"][res["best_title"]],
        "description": res["description"].strip(),
        "tags": res["tags"],
        "language": ctx["channel"].get("language", "uz"),
    }
    if ctx["slot"]["format"] == "long" and len(script["sections"]) >= 3:
        meta["description"] += "\n\n" + chapters_text(script["sections"])
    meta["description"] += "\n\n" + " ".join(res["hashtags"])
    out = {"package": res, "metadata": meta}
    (out_dir / "package.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf-8")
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
