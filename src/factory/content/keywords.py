"""Free keyword research: YouTube search autocomplete (what people actually type), per language.

No API key, no quota. Failures return [] so production never blocks on it."""

import json
import logging
import re
import urllib.parse
import urllib.request

from factory.settings import get_settings

log = logging.getLogger("factory")
URL = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl={hl}&q={q}"
WEB_URL = "https://suggestqueries.google.com/complete/search?client=firefox&hl={hl}&q={q}"


def suggest(query: str, lang: str, timeout: float = 6.0, source: str = "yt") -> list[str]:
    """source="yt": YouTube search autocomplete; "web": Google search autocomplete."""
    tpl = WEB_URL if source == "web" else URL
    url = tpl.format(hl=urllib.parse.quote(lang), q=urllib.parse.quote(query))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return [s for s in data[1] if isinstance(s, str)]
    except Exception as e:  # noqa: BLE001 - network / format change -> no hints
        log.info("autocomplete '%s': %s", query, e)
        return []


def _seeds(text: str) -> list[str]:
    """2-, 3- and 4-word prefixes of a title, without punctuation/emoji."""
    words = re.findall(r"[\w'’\-\[\]:.]+", text)
    words = [w.strip(".:") for w in words if w.strip(".:")]
    return [" ".join(words[:n]) for n in (2, 3, 4) if len(words) >= n] or words[:1]


def research(topics: list[str], lang: str, limit: int = 25) -> list[str]:
    """Real search phrases related to `topics` (idea title, niche ...), deduplicated."""
    if get_settings().llm_mode == "fake":
        return []
    seen: dict[str, None] = {}
    for t in topics:
        for seed in _seeds(t or ""):
            for s in suggest(seed, lang):
                seen.setdefault(s.lower().strip(), None)
            if len(seen) >= limit:
                return list(seen)[:limit]
    return list(seen)[:limit]
