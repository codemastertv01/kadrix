"""Deterministic audit analytics: every number in the audit report comes from here, never from the LLM.

Input is the audit payload collected from the YouTube Data + Analytics APIs (see audit.collect).
Output is a plain dict (JSON-safe) consumed by audit_md (charts/tables) and by the LLM (narrative).
"""

import re
from collections import defaultdict
from datetime import date, datetime
from statistics import median
from typing import Any

from factory.timeutil import TASHKENT

WEEKDAYS_UZ = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
LENGTH_BUCKETS = [
    (0, 20, "≤20 s"),
    (21, 30, "21–30 s"),
    (31, 45, "31–45 s"),
    (46, 60, "46–60 s"),
    (61, 180, "61–180 s"),
]
LONG_BUCKETS = [
    (0, 300, "≤5 daq"),
    (301, 600, "5–10 daq"),
    (601, 1200, "10–20 daq"),
    (1201, 10**7, "20+ daq"),
]
# Words that describe a dish/topic but don't identify it ("spicy ramen" == "ramen" for repetition).
_FILLER = {
    "the",
    "a",
    "an",
    "and",
    "with",
    "of",
    "in",
    "to",
    "for",
    "my",
    "your",
    "how",
    "make",
    "recipe",
    "easy",
    "best",
    "perfect",
    "homemade",
    "authentic",
    "classic",
    "quick",
    "simple",
    "super",
    "ultimate",
    "real",
    "spicy",
    "crispy",
    "creamy",
    "fluffy",
    "juicy",
    "cheesy",
    "soft",
    "sweet",
    "hot",
    "mini",
    "giant",
    "insane",
    "japanese",
    "korean",
    "chinese",
    "thai",
    "italian",
    "american",
    "french",
    "indian",
    "anime",
    "cooking",
    "shorts",
    "short",
    "asmr",
    "food",
    "style",
    "jiggly",
    "delicious",
    "tasty",
    "yummy",
    "so",
    "very",
    "new",
}
STOP_TOPIC = 0.5  # Jaccard similarity of topic words that counts as the same topic


def _dt(v: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(v["published_at"].replace("Z", "+00:00")).astimezone(TASHKENT)


def _med(xs: list[float]) -> float:
    return float(median(xs)) if xs else 0.0


def n(x: Any) -> str:
    """Uzbek number format: 9 486, 44,02."""
    if x is None:
        return "—"
    if isinstance(x, float) and not x.is_integer():
        return f"{x:,.2f}".replace(",", " ").replace(".", ",").rstrip("0").rstrip(",")
    return f"{int(x):,}".replace(",", " ")


def topic_list(title: str) -> list[str]:
    """Words that identify the topic, in title order ("Spicy Chicken Ramen | ..." -> chicken, ramen)."""
    head = re.split(r"[|#\-–—:]", title, maxsplit=1)[0]
    words = re.findall(r"[a-zA-ZÀ-ÿа-яА-ЯёЁʻʼ'’]+", head.lower())
    return list(dict.fromkeys(w for w in words if len(w) > 2 and w not in _FILLER))


def topic_words(title: str) -> frozenset[str]:
    return frozenset(topic_list(title))


def weighted(b: dict[str, Any]) -> float:
    """Median views shrunk for thin evidence: one lucky video must not decide the posting hour."""
    return b["median_views"] * min(b["videos"], 3) / 3


def _same_topic(a: frozenset[str], b: frozenset[str]) -> bool:
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= STOP_TOPIC


def tag_status(tags: list[str]) -> str:
    if not tags:
        return "none"
    if any("," in t for t in tags) or (len(tags) == 1 and len(tags[0]) > 60):
        return "glued"
    return "ok"


def _bucket(d: int, buckets) -> str:
    return next((lab for lo, hi, lab in buckets if lo <= d <= hi), buckets[-1][2])


def _group_stats(
    rows: list[dict[str, Any]], key: str, order: list[str] | None = None
) -> list[dict[str, Any]]:
    by: dict[Any, list[int]] = defaultdict(list)
    for r in rows:
        by[r[key]].append(r["views"])
    keys = order if order else sorted(by)
    return [
        {"label": k, "videos": len(by[k]), "median_views": round(_med(by[k])), "total_views": sum(by[k])}
        for k in keys
        if by.get(k)
    ]


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def video_rows(payload: dict[str, Any], today: date) -> list[dict[str, Any]]:
    per_video = {r.get("video"): r for r in payload.get("video_analytics") or []}
    rows = []
    for v in payload.get("videos", []):
        dt = _dt(v)
        age = max(1, (today - dt.date()).days)
        a = per_video.get(v["id"], {})
        rows.append(
            {
                "id": v["id"],
                "title": v["title"],
                "format": v["format"],
                "privacy": v.get("privacy", ""),
                "published": dt.strftime("%Y-%m-%d %H:%M"),
                "date": dt.date().isoformat(),
                "hour": dt.hour,
                "weekday": WEEKDAYS_UZ[dt.weekday()],
                "age_days": age,
                "duration_s": v["duration_s"],
                "views": v["views"],
                "views_per_day": round(v["views"] / age, 1),
                "likes": v["likes"],
                "comments": v["comments"],
                "engagement_pct": round((v["likes"] + v["comments"]) / v["views"] * 100, 2)
                if v["views"]
                else 0.0,
                "avg_view_pct": a.get("averageViewPercentage"),
                "avg_view_s": a.get("averageViewDuration"),
                "tags": tag_status(v.get("tags") or []),
                "topic": topic_list(v["title"]),
            }
        )
    return rows


def _label(r: dict[str, Any], med: float) -> str:
    if r["privacy"] and r["privacy"] != "public":
        return "private"
    if r["age_days"] < 2:
        return "new"
    if med and r["views"] >= 2 * med:
        return "growing"
    if med and r["views"] < 0.5 * med:
        return "weak"
    return "normal"


def repeated_topics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Groups of public videos on the same topic, oldest first, with how the repeats performed."""
    pub = sorted((r for r in rows if r["privacy"] in ("public", "")), key=lambda r: r["published"])
    groups: list[list[dict[str, Any]]] = []
    for r in pub:
        tw = frozenset(r["topic"])
        for g in groups:
            if _same_topic(tw, frozenset(g[0]["topic"])):
                g.append(r)
                break
        else:
            groups.append([r])
    out = []
    for g in groups:
        if len(g) < 2:
            continue
        first, rest = g[0], g[1:]
        best_rest = max(x["views"] for x in rest)
        out.append(
            {
                "topic": " ".join(first["topic"]) or first["title"][:30],
                "first": {"title": first["title"], "views": first["views"], "date": first["date"]},
                "repeats": [{"title": x["title"], "views": x["views"], "date": x["date"]} for x in rest],
                "change_pct": round((best_rest - first["views"]) / first["views"] * 100)
                if first["views"]
                else None,
            }
        )
    return sorted(out, key=lambda x: x["change_pct"] if x["change_pct"] is not None else 0)


def crowded_days(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pub = [r for r in rows if r["privacy"] in ("public", "")]
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in pub:
        by_day[r["date"]].append(r)
    days = []
    for d, rs in sorted(by_day.items()):
        if len(rs) >= 3:
            rs = sorted(rs, key=lambda r: r["published"])
            days.append({"date": d, "videos": len(rs), "views_in_order": [r["views"] for r in rs]})
    minute: dict[str, int] = defaultdict(int)
    for r in pub:
        minute[r["published"]] += 1
    same_minute = [{"at": k, "videos": n} for k, n in sorted(minute.items()) if n > 1]
    per_day = [len(v) for v in by_day.values()]
    return {
        "crowded": days,
        "same_minute": same_minute,
        "max_per_day": max(per_day) if per_day else 0,
        "active_days": len(by_day),
    }


def score(ins: dict[str, Any]) -> dict[str, Any]:
    """0-100 with fixed weights (growth 25, retention 25, consistency 20, packaging 15, format 15).
    Formula is fixed so the daily audits are comparable day to day."""
    t = ins["totals"]
    trend = ins["trend"]
    ratio = trend["last7"] / trend["prev7"] if trend["prev7"] else (1.0 if trend["last7"] else 0.0)
    growth = 13 * _clamp((ratio - 0.5) / 1.0) + 12 * _clamp(t["subs_per_1k"] / 4)
    avp = t["avg_view_pct"] or 0
    retention = 25 * _clamp((avp - 25) / 45)  # 25% -> 0, 70% -> full
    cd = ins["cadence"]
    weeks = max(1.0, ins["span_days"] / 7)
    per_week = ins["public_count"] / weeks
    consistency = (
        10 * _clamp(per_week / 7)
        + 6 * _clamp(1 - len(cd["crowded"]) / max(1, cd["active_days"]) * 2)
        + 4 * (0 if cd["same_minute"] else 1)
    )
    tags_ok = ins["tags"]["ok"] / max(1, ins["tags"]["total"])
    eng = t["engagement_pct"]
    packaging = 8 * tags_ok + 7 * _clamp(eng / 4)
    reps = ins["repeats"]
    rep_share = sum(len(r["repeats"]) for r in reps) / max(1, ins["public_count"])
    format_fit = 9 * _clamp(1 - rep_share * 2) + 6 * _clamp(ins["length_fit"])
    parts = {
        "growth": round(growth),
        "retention": round(retention),
        "consistency": round(consistency),
        "packaging": round(packaging),
        "format": round(format_fit),
    }
    return {
        "total": sum(parts.values()),
        "parts": parts,
        "max": {"growth": 25, "retention": 25, "consistency": 20, "packaging": 15, "format": 15},
    }


def analyze(payload: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    today = date.fromisoformat(payload["date"])
    rows = video_rows(payload, today)
    pub = [r for r in rows if r["privacy"] in ("public", "")]
    shorts = [r for r in pub if r["format"] == "short"]
    longs = [r for r in pub if r["format"] == "long"]
    main = shorts if len(shorts) >= len(longs) else longs
    med = _med([r["views"] for r in main])
    for r in rows:
        same = shorts if r["format"] == "short" else longs
        m = _med([x["views"] for x in same])
        r["vs_median"] = round(r["views"] / m, 2) if m and r["privacy"] in ("public", "") else None
        r["status"] = _label(r, m)

    a28 = payload.get("analytics_28d", {}).get("totals", {}) or {}
    views28 = a28.get("views") or 0
    gained, lost = a28.get("subscribersGained") or 0, a28.get("subscribersLost") or 0
    totals = {
        "subscribers": payload["channel"]["subscribers"],
        "total_views": payload["channel"]["total_views"],
        "views_28d": views28,
        "watch_minutes_28d": a28.get("estimatedMinutesWatched") or 0,
        "avg_view_s": a28.get("averageViewDuration") or 0,
        "avg_view_pct": a28.get("averageViewPercentage"),
        "subs_gained": gained,
        "subs_lost": lost,
        "net_subs": gained - lost,
        "subs_per_1k": round(gained / views28 * 1000, 2) if views28 else 0.0,
        "churn_pct": round(lost / gained * 100) if gained else 0,
        "likes": a28.get("likes") or 0,
        "comments": a28.get("comments") or 0,
        "shares": a28.get("shares") or 0,
        "engagement_pct": round(((a28.get("likes") or 0) + (a28.get("comments") or 0)) / views28 * 100, 2)
        if views28
        else 0.0,
        "ctr": a28.get("impressionClickThroughRate"),
    }

    daily = [
        {"day": d.get("day"), "views": d.get("views", 0), "subs": d.get("subscribersGained", 0)}
        for d in payload.get("daily_28d") or []
    ]
    last7 = sum(d["views"] for d in daily[-7:])
    prev7 = sum(d["views"] for d in daily[-14:-7])
    trend = {
        "last7": last7,
        "prev7": prev7,
        "change_pct": round((last7 - prev7) / prev7 * 100) if prev7 else None,
    }

    traffic = payload.get("analytics_28d", {}).get("traffic_sources") or []
    tsum = sum(x.get("views", 0) for x in traffic) or 1
    traffic_rows = [
        {
            "source": x.get("insightTrafficSourceType"),
            "views": x.get("views", 0),
            "share_pct": round(x.get("views", 0) / tsum * 100, 1),
        }
        for x in traffic
    ]

    length_buckets = LENGTH_BUCKETS if main is shorts else LONG_BUCKETS
    for r in rows:
        r["length_bucket"] = _bucket(r["duration_s"], length_buckets)
    by_length = _group_stats(main, "length_bucket", [b[2] for b in length_buckets])
    by_hour = _group_stats(main, "hour")
    for h in by_hour:
        h["label"] = f"{h['label']:02d}:00"
    by_weekday = _group_stats(main, "weekday", WEEKDAYS_UZ)
    best_len = max(by_length, key=weighted) if by_length else None
    length_fit = sum(1 for r in main[-8:] if best_len and r["length_bucket"] == best_len["label"]) / max(
        1, len(main[-8:])
    )

    tag_counts = {"total": len(pub), "none": 0, "glued": 0, "ok": 0}
    for r in pub:
        tag_counts[r["tags"]] += 1

    first = min((r["date"] for r in pub), default=payload["date"])
    span = max(1, (today - date.fromisoformat(first)).days)

    outliers = sorted((r for r in main if med and r["views"] >= 3 * med), key=lambda r: -r["views"])
    ins: dict[str, Any] = {
        "date": payload["date"],
        "channel": payload["channel"]["title"],
        "main_format": "short" if main is shorts else "long",
        "public_count": len(pub),
        "private_count": len(rows) - len(pub),
        "shorts": len(shorts),
        "longs": len(longs),
        "median_views": round(med),
        "span_days": span,
        "first_upload": first,
        "totals": totals,
        "trend": trend,
        "daily": daily,
        "traffic": traffic_rows,
        "by_length": by_length,
        "best_length": best_len,
        "length_fit": round(length_fit, 2),
        "by_hour": by_hour,
        "by_weekday": by_weekday,
        "tags": tag_counts,
        "repeats": repeated_topics(rows),
        "cadence": crowded_days(rows),
        "outliers": [
            {
                "title": r["title"],
                "views": r["views"],
                "duration_s": r["duration_s"],
                "x": r["vs_median"],
                "hour": r["hour"],
                "date": r["date"],
            }
            for r in outliers[:8]
        ],
        "status_counts": {
            k: sum(1 for r in rows if r["status"] == k)
            for k in ("growing", "normal", "weak", "new", "private")
        },
        "videos": sorted(rows, key=lambda r: r["published"], reverse=True),
        "competitors": payload.get("competitors") or [],
    }
    ins["score"] = score(ins)
    ins["delta"] = _delta(ins, previous)
    ins["findings"] = findings(ins)
    return ins


def _delta(ins: dict[str, Any], prev: dict[str, Any] | None) -> dict[str, Any] | None:
    if not prev:
        return None
    pt = prev.get("totals", {})
    t = ins["totals"]
    return {
        "since": prev.get("date"),
        "score": ins["score"]["total"] - (prev.get("score") or {}).get("total", ins["score"]["total"]),
        "subscribers": t["subscribers"] - pt.get("subscribers", t["subscribers"]),
        "total_views": t["total_views"] - pt.get("total_views", t["total_views"]),
        "videos": ins["public_count"] - prev.get("public_count", ins["public_count"]),
    }


def findings(ins: dict[str, Any]) -> list[dict[str, Any]]:
    """Rule-based problems with the proving number; the LLM may rephrase but not invent."""
    out: list[dict[str, Any]] = []
    t = ins["totals"]

    def add(key: str, severity: str, text: str, fix: str) -> None:
        out.append({"key": key, "severity": severity, "text": text, "fix": fix})

    for r in ins["repeats"][:3]:
        if r["change_pct"] is not None and r["change_pct"] < -30:
            best = max(x["views"] for x in r["repeats"])
            add(
                "repeat",
                "high",
                f"«{r['topic']}» mavzusi takrorlangan: birinchisi {n(r['first']['views'])} ko'rish, "
                f"takrori {n(best)} ({r['change_pct']}%).",
                "Bir mavzuni kamida 30 kun takrorlamang; takrorlasangiz yangi burchakdan.",
            )
    for d in ins["cadence"]["crowded"][:2]:
        seq = " → ".join(str(v) for v in d["views_in_order"])
        add(
            "crowded",
            "high",
            f"{d['date']} kuni {d['videos']} ta video chiqdi: {seq} ko'rish.",
            "Kuniga 2 tadan ko'p chiqarmang, orasida kamida 6 soat bo'lsin.",
        )
    if ins["cadence"]["same_minute"]:
        x = ins["cadence"]["same_minute"][0]
        add(
            "same_minute",
            "medium",
            f"{x['at']} da {x['videos']} ta video bir daqiqada chiqqan.",
            "Bir vaqtda ikki video qo'ymang — ular bir-birining ko'rishini oladi.",
        )
    if t["avg_view_pct"] is not None and t["avg_view_pct"] < 55:
        add(
            "retention",
            "high",
            f"O'rtacha tomosha {t['avg_view_s']} s ({n(t['avg_view_pct'])}%) — "
            "tomoshabinning yarmi oxirigacha ko'rmaydi.",
            "Birinchi 1–2 soniyada eng kuchli kadrni ko'rsating, oxirgi kadrni birinchisiga ulang (loop).",
        )
    if t["views_28d"] and t["subs_per_1k"] < 3:
        add(
            "conversion",
            "high",
            f"1 000 ko'rishga {n(t['subs_per_1k'])} obuna "
            f"(28 kunda +{t['subs_gained']} / −{t['subs_lost']}).",
            "Oxirida savol/CTA qo'ying, seriyalar qiling (1-qism, 2-qism), profilni to'ldiring.",
        )
    if t["views_28d"] and t["engagement_pct"] < 2:
        add(
            "engagement",
            "medium",
            f"Like+izoh ko'rishlarning {n(t['engagement_pct'])}% i "
            f"(like {t['likes']}, izoh {t['comments']}, ulashish {t['shares']}).",
            "Izohga savol bering («Keyingisi: ramen yoki katsu?»), birinchi izohni o'zingiz qoldiring.",
        )
    tg = ins["tags"]
    if tg["none"] or tg["glued"]:
        add(
            "tags",
            "medium",
            f"{tg['total']} ta videodan {tg['none']} tasida teg yo'q, "
            f"{tg['glued']} tasida teglar bitta qatorga yopishgan.",
            "Har videoga 10–20 ta alohida teg; vergul bilan bitta qator yozmang.",
        )
    solid = [h for h in ins["by_hour"] if h["videos"] >= 2]
    if len(solid) >= 2:
        best = max(solid, key=weighted)
        worst = min(solid, key=lambda h: h["median_views"])
        if best["median_views"] >= 2 * max(1, worst["median_views"]):
            add(
                "hours",
                "medium",
                f"{worst['label']} da chiqqan {worst['videos']} ta video "
                f"medianasi {n(worst['median_views'])}, "
                f"{best['label']} da chiqqan {best['videos']} tasiniki {n(best['median_views'])}.",
                f"Asosiy vaqtni {best['label']} ga o'tkazing, {worst['label']} dan voz keching.",
            )
    bl = ins["best_length"]
    if bl and ins["length_fit"] < 0.5 and bl["videos"] >= 2:
        add(
            "length",
            "medium",
            f"Eng yaxshi uzunlik {bl['label']} (median {n(bl['median_views'])}), lekin oxirgi videolarning "
            f"{round(ins['length_fit'] * 100)}% i shu oraliqda.",
            f"Keyingi videolarni {bl['label']} oralig'ida qiling va 7 kundan keyin solishtiring.",
        )
    top = max(ins["traffic"], key=lambda x: x["share_pct"], default=None)
    if top and top["share_pct"] > 85:
        add(
            "traffic",
            "low",
            f"Trafikning {n(top['share_pct'])}% i bitta manbadan: {top['source']}.",
            "Qidiruv uchun sarlavhada aniq taom/mavzu nomi; playlistlar va 1 ta uzun kompilyatsiya.",
        )
    if ins["private_count"]:
        add(
            "private",
            "low",
            f"{ins['private_count']} ta video private holatda qolgan.",
            "Ularni ko'rib chiqing: takror bo'lmaganini vaqt jadvaliga qo'ying.",
        )
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(out, key=lambda f: order[f["severity"]])
