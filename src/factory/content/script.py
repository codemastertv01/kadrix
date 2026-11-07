import json
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.content.schemas import SCRIPT


def write_script(ctx: dict[str, Any], idea: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    res = run_skill_json(
        "script-writer",
        "Write 5 hook variants for the chosen idea, pick the strongest (`best_hook`), then a full "
        "voiceover script that opens with that hook and fits slot.target_s seconds (~2.5 words/s). "
        "`sections` are timed parts covering 0..target_s (for long videos these become chapters). "
        "Write in the channel language.",
        SCRIPT,
        context=dict(ctx, idea=idea),
        fake=lambda: _fake(ctx, idea),
    )
    md = [f"# {idea['title']}", "", "## Hooks"]
    md += [
        f"{'**' if i == res['best_hook'] else ''}{i + 1}. {h}{'**' if i == res['best_hook'] else ''}"
        for i, h in enumerate(res["hooks"])
    ]
    md += ["", "## Script", res["script"], "", "## Sections"]
    md += [f"- {s['start_s']:.0f}-{s['end_s']:.0f}s **{s['title']}**: {s['text']}" for s in res["sections"]]
    (out_dir / "script.md").write_text("\n".join(md), "utf-8")
    (out_dir / "script.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), "utf-8")
    return res


def _fake(ctx: dict[str, Any], idea: dict[str, Any]) -> dict[str, Any]:
    target = float(ctx["slot"]["target_s"])
    n = 5 if ctx["slot"]["format"] == "short" else max(8, -(-int(target) // 30))
    seg = target / n
    sentence = (
        "Bu bosqichda eng muhim narsa sabr va to'g'ri olov. "
        "Ko'pchilik shu yerda xato qiladi, siz esa endi bilasiz."
    )
    words_needed = int(seg * 2.5)
    base = sentence.split()
    text = " ".join((base * (words_needed // len(base) + 1))[:words_needed])
    sections = [
        {
            "start_s": round(i * seg, 1),
            "end_s": round((i + 1) * seg, 1),
            "title": f"Qism {i + 1}",
            "text": text,
        }
        for i in range(n)
    ]
    return {
        "hooks": [f"Hook {i + 1}: {idea['title']}?" for i in range(5)],
        "best_hook": 0,
        "script": " ".join(s["text"] for s in sections),
        "target_s": target,
        "sections": sections,
    }
