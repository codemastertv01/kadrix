"""Channel library + per-video analytics for the bot and the Mini App.

library(): every video of the channel (Data API, cached 1 h). report(): one video — views by day,
retention curve (where viewers leave, which parts are re-watched), traffic sources, search terms,
compared with the channel median, plus 2–4 plain-language takeaways (claude -p, rules offline).
All reads are free (API quota only); results are cached in kv so the bot stays fast."""

from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from sqlmodel import select

from factory.db import PublishSlot, kv_get, kv_set, session
from factory.i18n import t

log = logging.getLogger("factory")
LIB_TTL = 3600
REPORT_TTL = 6 * 3600
TAKEAWAYS = {
    "type": "object",
    "required": ["takeaways"],
    "properties": {"takeaways": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4}},
}


def _clients(cid: str):
    from factory.youtube.analytics import YouTubeAnalyticsClient
    from factory.youtube.auth import get_credentials
    from factory.youtube.data import YouTubeDataClient

    creds = get_credentials(cid)
    return YouTubeDataClient(creds), YouTubeAnalyticsClient(creds)


def _cached(key: str, ttl: int) -> Any | None:
    raw = kv_get(key)
    if not raw:
        return None
    obj = json.loads(raw)
    return obj if time.time() - obj.get("_at", 0) < ttl else None


def _store(key: str, obj: dict[str, Any]) -> dict[str, Any]:
    obj["_at"] = time.time()
    kv_set(key, json.dumps(obj, ensure_ascii=False, default=str))
    return obj


# ---- library ------------------------------------------------------------------
def library(cid: str, refresh: bool = False, data=None) -> dict[str, Any]:
    key = f"library:{cid}"
    if not refresh and (hit := _cached(key, LIB_TTL)):
        return hit
    data = data or _clients(cid)[0]
    videos = data.recent_videos(data.my_channel(), limit=200)
    with session() as s:
        rows = s.exec(select(PublishSlot).where(PublishSlot.channel_id == cid)).all()
        made = {x.video_id: x.id for x in rows if x.video_id}
    for v in videos:
        v["thumb"] = f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg"
        v["slot"] = made.get(v["id"])
    meds = {}
    for fmt in ("short", "long"):
        vs = [v["views"] for v in videos if v["format"] == fmt and v["privacy"] == "public"]
        meds[fmt] = int(median(vs)) if vs else 0
    return _store(key, {"videos": videos, "median": meds})


def filtered(lib: dict[str, Any], fmt: str = "all", sort: str = "new", q: str = "") -> list[dict[str, Any]]:
    vs = [v for v in lib["videos"] if fmt == "all" or v["format"] == fmt]
    if q:
        vs = [v for v in vs if q.lower() in v["title"].lower()]
    key = {"views": lambda v: v["views"], "likes": lambda v: v["likes"]}.get(
        sort, lambda v: v["published_at"]
    )
    return sorted(vs, key=key, reverse=True)


# ---- one video ------------------------------------------------------------------
def _f(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _at(curve: list[tuple[float, float]], x: float) -> float | None:
    """Linear interpolation of the retention curve at elapsed ratio x."""
    if not curve:
        return None
    if x <= curve[0][0]:
        return curve[0][1]
    for (x0, y0), (x1, y1) in zip(curve, curve[1:], strict=False):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / ((x1 - x0) or 1)
    return curve[-1][1]


def compute(
    video: dict[str, Any], totals: dict, daily: list, retention: list, traffic: list, med: int
) -> dict:
    dur = max(int(video.get("duration_s") or 0), 1)
    curve = [(_f(r["elapsedVideoTimeRatio"]), _f(r["audienceWatchRatio"])) for r in retention]
    rel = [
        _f(r.get("relativeRetentionPerformance")) for r in retention if "relativeRetentionPerformance" in r
    ]
    out: dict[str, Any] = {"duration_s": dur, "curve": [[round(x * dur, 2), round(y, 4)] for x, y in curve]}
    if curve:
        start = curve[0][1] or 1.0
        out["kept_3s"] = round(min((_at(curve, min(3 / dur, 1.0)) or 0) / start, 1.5), 3)
        win = max(1, len(curve) // 20)  # ~5% windows
        drops = [  # after the hook (first 3 s are reported as kept_3s)
            (curve[i - win][1] - curve[i][1], curve[i - win][0])
            for i in range(win, len(curve))
            if curve[i - win][0] * dur >= 3
        ]
        if drops:
            d, x = max(drops)
            out["drop"] = {"at_s": round(x * dur, 1), "pct": round(d / start * 100, 1)}
        out["rewatch_s"] = sorted(
            {round(curve[i][0] * dur) for i in range(1, len(curve)) if curve[i][1] - curve[i - 1][1] > 0.03}
        )[:5]
        out["end_ratio"] = round(curve[-1][1], 3)
    if rel:
        out["relative"] = round(sum(rel) / len(rel), 3)  # 0.5 = typical for videos of this length
    views = int(_f(totals.get("views")) or video.get("views", 0))
    out["views"] = views
    out["avg_view_pct"] = round(_f(totals.get("averageViewPercentage")), 1)
    out["avg_view_s"] = round(_f(totals.get("averageViewDuration")), 1)
    out["subs"] = int(_f(totals.get("subscribersGained")) - _f(totals.get("subscribersLost")))
    out["likes"], out["comments"], out["shares"] = (
        int(_f(totals.get(k))) for k in ("likes", "comments", "shares")
    )
    out["first48h"] = int(sum(_f(r.get("views")) for r in daily[:2]))
    out["daily"] = [[r["day"], int(_f(r.get("views")))] for r in daily]
    tv = sum(_f(r.get("views")) for r in traffic) or 1
    out["traffic"] = [
        {"type": r["insightTrafficSourceType"], "pct": round(_f(r.get("views")) / tv * 100, 1)}
        for r in traffic[:6]
    ]
    out["vs_median"] = round(views / med, 2) if med else None
    if daily:
        best = max(daily, key=lambda r: _f(r.get("views")))
        out["best_day"] = best["day"]
    return out


def rule_takeaways(f: dict[str, Any], fmt: str, lang: str) -> list[str]:
    out = []
    k3 = f.get("kept_3s")
    if k3 is not None:
        weak = 0.65 if fmt == "short" else 0.75
        if k3 < weak:
            out.append(t("va_hook_weak", lang, lost=round((1 - k3) * 100)))
        elif k3 >= 0.85:
            out.append(t("va_hook_strong", lang, kept=round(min(k3, 1) * 100)))
    if (d := f.get("drop")) and d["pct"] >= 8:
        out.append(t("va_drop", lang, s=d["at_s"], pct=d["pct"]))
    if f.get("avg_view_pct", 0) > 100 or (f.get("end_ratio") or 0) >= 1:
        out.append(t("va_loops", lang, pct=f.get("avg_view_pct")))
    elif f.get("rewatch_s"):
        out.append(t("va_rewatch", lang, s=", ".join(map(str, f["rewatch_s"]))))
    vm = f.get("vs_median")
    if vm is not None and vm >= 2:
        out.append(t("va_above", lang, x=vm))
    elif vm is not None and vm <= 0.5 and f.get("views", 0) >= 0:
        out.append(t("va_below", lang))
    if f.get("traffic"):
        top = f["traffic"][0]
        out.append(t("va_traffic", lang, src=source_name(top["type"], lang), pct=top["pct"]))
    return out[:4] or [t("va_little_data", lang)]


def source_name(kind: str, lang: str) -> str:
    name = t(f"ts_{kind}", lang)
    return kind.replace("_", " ").title() if name == f"ts_{kind}" else name


def takeaways(f: dict[str, Any], video: dict[str, Any], lang: str) -> list[str]:
    from factory.content.llm import run_skill_json

    def fake() -> dict[str, Any]:
        return {"takeaways": rule_takeaways(f, video["format"], lang)}

    ctx = {k: v for k, v in f.items() if k not in ("curve", "daily")}
    ctx["video"] = {k: video.get(k) for k in ("title", "format", "duration_s", "published_at")}
    ctx["curve_sample"] = f.get("curve", [])[:: max(1, len(f.get("curve", [])) // 25)]
    instr = (
        "Analyse ONE video's own YouTube Analytics (retention curve as [second, audienceWatchRatio], "
        "kept_3s = share still watching at 3 s, drop = sharpest fall, rewatch_s = re-watched seconds, "
        "vs_median = views ÷ channel median for this format, traffic = sources). Write 2–4 short, concrete "
        f"takeaways in language '{lang}' (uz = Uzbek latin): what worked, what to fix next time, each "
        "with the number that proves it and one action (e.g. '3-soniyada 40% ketdi — keyingi videoni "
        "natijadan boshlang'). No fluff, no emojis at the start."
    )
    try:
        return run_skill_json("performance-analyst", instr, TAKEAWAYS, context=ctx, fake=fake)["takeaways"]
    except Exception as e:  # noqa: BLE001
        log.warning("video takeaways fell back to rules: %s", e)
        return fake()["takeaways"]


def report(cid: str, video_id: str, lang: str = "uz", refresh: bool = False, clients=None) -> dict[str, Any]:
    key = f"vreport:{cid}:{video_id}:{lang}"
    if not refresh and (hit := _cached(key, REPORT_TTL)):
        return hit
    data, an = clients or _clients(cid)
    lib = library(cid, data=data)
    video = next((v for v in lib["videos"] if v["id"] == video_id), None)
    if not video:
        found = data.videos([video_id])
        if not found:
            raise KeyError(video_id)
        video = found[0]
    start = datetime.fromisoformat(video["published_at"].replace("Z", "+00:00")).date()
    end = date.today()
    start = min(start, end - timedelta(days=1))
    totals = an.video_totals(video_id, start, end)
    daily = an.video_daily(video_id, start, end)
    ret = an.video_retention(video_id, start, end)
    traffic = an.video_traffic(video_id, start, end)
    search = an.video_search_terms(video_id, start, end)
    f = compute(video, totals, daily, ret, traffic, lib["median"].get(video["format"], 0))
    f["search_terms"] = [
        {"term": r["insightTrafficSourceDetail"], "views": int(_f(r["views"]))} for r in search
    ]
    out = {"video": video, "stats": f, "takeaways": takeaways(f, video, lang), "median": lib["median"]}
    return _store(key, out)


# ---- chart for Telegram -----------------------------------------------------------
def chart_png(rep: dict[str, Any], out: Path, lang: str = "uz") -> Path:
    """Retention curve (top) + views by day (bottom) as one PNG for the bot."""
    from PIL import Image, ImageDraw, ImageFont

    W, H, pad = 1200, 820, 70
    im = Image.new("RGB", (W, H), (16, 18, 24))
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 24)
        small = ImageFont.truetype("DejaVuSans.ttf", 19)
    except OSError:
        font = small = ImageFont.load_default()
    st = rep["stats"]
    accent, grid, txt = (255, 196, 0), (48, 52, 62), (220, 224, 232)

    def panel(y0: int, y1: int, title: str) -> None:
        dr.text((pad, y0 - 40), title, fill=txt, font=font)
        for i in range(5):
            y = y0 + (y1 - y0) * i / 4
            dr.line([(pad, y), (W - pad, y)], fill=grid, width=1)

    # retention
    y0, y1 = 80, 440
    panel(y0, y1, t("va_chart_ret", lang))
    curve = st.get("curve") or []
    if curve:
        dur = st["duration_s"]
        top = max(1.0, max(y for _, y in curve))
        pts = [(pad + (W - 2 * pad) * x / dur, y1 - (y1 - y0) * y / top) for x, y in curve]
        dr.polygon([(pts[0][0], y1), *pts, (pts[-1][0], y1)], fill=(60, 50, 10))
        dr.line(pts, fill=accent, width=4)
        for s in (3, st.get("drop", {}).get("at_s")):
            if s and s < dur:
                x = pad + (W - 2 * pad) * s / dur
                dr.line([(x, y0), (x, y1)], fill=(255, 90, 90) if s != 3 else (120, 200, 255), width=2)
                dr.text((x + 6, y0 + 4), f"{s:g}s", fill=txt, font=small)
        dr.text((pad, y1 + 8), "0s", fill=txt, font=small)
        dr.text((W - pad - 50, y1 + 8), f"{dur}s", fill=txt, font=small)
        dr.text((pad - 60, y0 - 10), f"{round(top * 100)}%", fill=txt, font=small)
    else:
        dr.text((pad, (y0 + y1) // 2), t("va_no_retention", lang), fill=txt, font=font)
    # views by day
    y0, y1 = 540, 770
    panel(y0, y1, t("va_chart_daily", lang))
    daily = st.get("daily") or []
    if daily:
        mx = max(v for _, v in daily) or 1
        bw = (W - 2 * pad) / len(daily)
        for i, (_, v) in enumerate(daily):
            x = pad + i * bw
            dr.rectangle([x + 1, y1 - (y1 - y0) * v / mx, x + max(bw - 2, 2), y1], fill=accent)
        dr.text((pad, y1 + 8), daily[0][0], fill=txt, font=small)
        dr.text((W - pad - 120, y1 + 8), daily[-1][0], fill=txt, font=small)
        dr.text((pad - 60, y0 - 10), f"{mx:,}".replace(",", " "), fill=txt, font=small)
    im.save(out)
    return out
