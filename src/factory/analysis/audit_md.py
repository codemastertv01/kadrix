"""Audit report as Markdown: deterministic numbers/charts/tables (insights) + LLM narrative.

Charts are fenced blocks that read fine as plain Markdown and are drawn as SVG by the panel:

    ```chart
    type: column | bar
    title: ...
    unit: ko'rish
    label | 123
    ```
    ```kpi            label | value | note
    ```score          label | value | max
"""

from typing import Any

from factory.analysis.insights import n, weighted

SEV = {"high": "🔴 Yuqori", "medium": "🟠 O'rta", "low": "🟡 Past"}
STATUS = {
    "growing": "🚀 O'smoqda",
    "normal": "✅ Normal",
    "weak": "📉 Sust",
    "new": "🆕 Yangi",
    "private": "🔒 Private",
}
PART_UZ = {
    "growth": "O'sish",
    "retention": "Retention",
    "consistency": "Muntazamlik",
    "packaging": "Qadoqlash",
    "format": "Formatga moslik",
}
SOURCE_UZ = {
    "SHORTS": "Shorts lentasi",
    "YT_SEARCH": "YouTube qidiruv",
    "SUBSCRIBER": "Obunachilar",
    "PLAYLIST": "Playlist",
    "YT_CHANNEL": "Kanal sahifasi",
    "EXT_URL": "Tashqi saytlar",
    "RELATED_VIDEO": "Tavsiya etilgan",
    "YT_OTHER_PAGE": "Boshqa YouTube sahifalari",
    "NO_LINK_OTHER": "To'g'ridan-to'g'ri",
    "NOTIFICATION": "Bildirishnoma",
    "BROWSE": "Bosh sahifa",
    "END_SCREEN": "Yakuniy ekran",
    "HASHTAGS": "Heshteglar",
    "SOUND_PAGE": "Ovoz sahifasi",
}

NARRATIVE_SCHEMA = {
    "type": "object",
    "required": ["summary", "growth", "problems", "plan", "ideas"],
    "properties": {
        "summary": {"type": "string"},
        "growth": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "problems": {
            "type": "array",
            "maxItems": 10,
            "items": {
                "type": "object",
                "required": ["title", "why", "fix"],
                "properties": {
                    "title": {"type": "string"},
                    "why": {"type": "string"},
                    "fix": {"type": "string"},
                },
            },
        },
        "plan": {
            "type": "object",
            "required": ["today", "week", "month"],
            "properties": {
                k: {"type": "array", "items": {"type": "string"}, "maxItems": 6}
                for k in ("today", "week", "month")
            },
        },
        "ideas": {
            "type": "array",
            "maxItems": 7,
            "items": {
                "type": "object",
                "required": ["title", "hook", "why"],
                "properties": {
                    "title": {"type": "string"},
                    "hook": {"type": "string"},
                    "length_s": {"type": "integer"},
                    "why": {"type": "string"},
                },
            },
        },
    },
}


def signed(x: float | int | None, suffix: str = "") -> str:
    if x is None:
        return "—"
    return ("+" if x > 0 else "") + n(x) + suffix


def cell(s: Any) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def table(head: list[str], rows: list[list[Any]], right: set[int] | None = None) -> str:
    right = right or set()
    out = [
        "| " + " | ".join(head) + " |",
        "|" + "|".join("---:" if i in right else "---" for i in range(len(head))) + "|",
    ]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def chart(kind: str, title: str, unit: str, rows: list[tuple[str, float]], total: bool = True) -> str:
    """`total: no` for medians, where a sum means nothing."""
    body = "\n".join(f"{cell(lab)} | {v:g}" for lab, v in rows)
    extra = "" if total else "total: no\n"
    return f"```chart\ntype: {kind}\ntitle: {title}\nunit: {unit}\n{extra}{body}\n```"


def fallback_narrative(ins: dict[str, Any]) -> dict[str, Any]:
    """Offline/LLM-failure narrative built only from rule findings."""
    t = ins["totals"]
    growing = [v for v in ins["videos"] if v["status"] == "growing"][:3]
    bl, bh = ins["best_length"], max(ins["by_hour"], key=weighted, default=None)

    def fixes(sev: str, k: int) -> list[str]:
        return list(dict.fromkeys(f["fix"] for f in ins["findings"] if f["severity"] == sev))[:k]

    return {
        "summary": (
            f"{ins['channel']}: 28 kunda {n(t['views_28d'])} ko'rish, sof {signed(t['net_subs'])} obunachi. "
            f"Umumiy ball {ins['score']['total']}/100. "
            + (
                f"Asosiy muammo: {ins['findings'][0]['text']}"
                if ins["findings"]
                else "Jiddiy muammo topilmadi."
            )
        ),
        "growth": [
            f"«{v['title']}» — {n(v['views'])} ko'rish (median ×{n(v['vs_median'])})" for v in growing
        ],
        "problems": [],  # the findings table already lists them
        "plan": {"today": fixes("high", 4), "week": fixes("medium", 4), "month": fixes("low", 3)},
        "ideas": [
            {
                "title": f"{o['title'].split('|')[0].strip()} — yangi burchak",
                "length_s": o["duration_s"],
                "hook": "Birinchi soniyada tayyor natija",
                "why": f"Asl video {n(o['views'])} ko'rish (×{n(o['x'])})",
            }
            for o in ins["outliers"][:3]
        ]
        + (
            [
                {
                    "title": f"{bl['label']} uzunlikdagi video, {bh['label']} da",
                    "hook": "Natija bilan boshlash",
                    "why": f"Shu uzunlik medianasi {n(bl['median_views'])}, shu soat {n(bh['median_views'])}",
                }
            ]
            if bl and bh
            else []
        ),
    }


def narrative_prompt() -> str:
    return (
        "Bu kanalning KUNLIK avto-auditi. CONTEXT dagi `insights` — hisoblangan raqamlar "
        "(jadval va grafiklar "
        "avtomatik chiziladi, sen ularni yozma). Sen faqat izoh yoz, o'zbek tilida, oddiy va aniq:\n"
        "- summary: 3–4 gap — kanal hozir qayerda, eng katta imkoniyat va eng katta muammo (raqam bilan).\n"
        "- growth: qayerda o'sish bor — qaysi videolar/mavzular/soatlar/uzunliklar ishlayapti va nega.\n"
        "- problems: nimaga o'smayapti — `findings` dan boshlab, har biri: title (raqam bilan), why (nega "
        "zarar), fix (aniq harakat). Yangi raqam o'ylab topma; faqat CONTEXT dagilar.\n"
        "- plan: today (bugun), week (shu hafta), month (shu oy) — aniq, tekshiriladigan qadamlar.\n"
        "- ideas: keyingi 5–7 ta video: aniq sarlavha (kanal tilida, kanal sarlavha uslubida), birinchi "
        "soniyadagi hook, uzunlik (s), nega ishlaydi (qaysi raqamga tayanadi). Takrorlangan mavzularni "
        "ishlatma, outlier naqshlaridan foydalan.\n"
        "Markdown, jadval, emoji-spam yozma."
    )


def render(ins: dict[str, Any], nar: dict[str, Any]) -> str:
    t, sc, d = ins["totals"], ins["score"], ins["delta"]
    L: list[str] = [f"# Kanal auditi — {ins['channel']} · {ins['date']}", ""]
    meta = f"Har kuni avtomatik yangilanadi · {ins['public_count']} ta ommaviy video"
    if ins["private_count"]:
        meta += f" (+{ins['private_count']} private)"
    if d:
        meta += (
            f" · {d['since']} dan beri: ball {signed(d['score'])}, obunachi {signed(d['subscribers'])}, "
            f"ko'rish {signed(d['total_views'])}"
        )
    L += [f"> {meta}", ""]

    L += [
        "```kpi",
        f"Umumiy ball | {sc['total']}/100 | {('kechagiga ' + signed(d['score'])) if d else 'birinchi audit'}",
        f"Obunachilar | {n(t['subscribers'])} | 28 kun: +{n(t['subs_gained'])} / −{n(t['subs_lost'])}",
        f"Ko'rish (28 kun) | {n(t['views_28d'])} | "
        f"7 kun: {signed(ins['trend']['change_pct'], '%')} oldingi 7 kunga",
        f"O'rtacha tomosha | {n(t['avg_view_s'])} s | {n(t['avg_view_pct'])}% video",
        f"Obuna / 1000 ko'rish | {n(t['subs_per_1k'])} | maqsad 3+",
        f"Faollik | {n(t['engagement_pct'])}% | "
        f"like {n(t['likes'])} · izoh {n(t['comments'])} · ulashish {n(t['shares'])}",
        "```",
        "",
    ]

    L += ["## Xulosa", "", nar["summary"].strip(), ""]

    L += ["## Ball tarkibi", "", "```score"]
    L += [f"{PART_UZ[k]} | {v} | {sc['max'][k]}" for k, v in sc["parts"].items()]
    L += ["```", "", "*Formula har kuni bir xil — kunlar orasida solishtirsa bo'ladi.*", ""]

    L += ["## Ko'rishlar dinamikasi", ""]
    if ins["daily"]:
        L += [
            chart(
                "column",
                "Kunlik ko'rishlar (28 kun)",
                "ko'rish",
                [(x["day"], x["views"]) for x in ins["daily"]],
            ),
            "",
        ]
        tr = ins["trend"]
        L += [
            f"Oxirgi 7 kun: **{n(tr['last7'])}** ko'rish, oldingi 7 kun: {n(tr['prev7'])} "
            f"({signed(tr['change_pct'], '%')}).",
            "",
        ]
    else:
        L += ["Kunlik ma'lumot hali yo'q.", ""]
    sc_ = ins["status_counts"]
    L += [chart("bar", "Videolar holati", "video", [(STATUS[k], v) for k, v in sc_.items() if v]), ""]

    L += ["## Qayerda o'sish bor", ""]
    L += [f"- {g}" for g in nar["growth"]] or ["- Hali aniq o'sish nuqtasi yo'q."]
    L.append("")
    if ins["outliers"]:
        L += [f"**Outlier videolar** (median {n(ins['median_views'])} dan ≥3×):", ""]
        L += [
            table(
                ["Video", "Ko'rish", "×median", "Uzunlik", "Soat", "Sana"],
                [
                    [
                        o["title"],
                        n(o["views"]),
                        f"×{n(o['x'])}",
                        f"{o['duration_s']} s",
                        f"{o['hour']:02d}:00",
                        o["date"],
                    ]
                    for o in ins["outliers"]
                ],
                right={1, 2, 3},
            ),
            "",
        ]

    L += ["## Nimaga o'smayapti", ""]
    if ins["findings"]:
        L += [
            table(
                ["Daraja", "Muammo (raqam bilan)"], [[SEV[f["severity"]], f["text"]] for f in ins["findings"]]
            ),
            "",
        ]
    if not nar["problems"]:  # offline narrative: say what to do for each finding
        nar = dict(nar, problems=[{"title": f["text"], "why": "", "fix": f["fix"]} for f in ins["findings"]])
    for i, p in enumerate(nar["problems"], 1):
        line = f"{i}. **{p['title'].strip()}**"
        if p.get("why"):
            line += f" — {p['why'].strip()}"
        if p.get("fix"):
            line += f"\n   ➜ {p['fix'].strip()}"
        L.append(line)
    L.append("")

    if ins["traffic"]:
        L += [
            "## Trafik manbalari",
            "",
            chart(
                "bar",
                "Ko'rish manbalari (28 kun)",
                "ko'rish",
                [(SOURCE_UZ.get(x["source"], x["source"]), x["views"]) for x in ins["traffic"][:8]],
            ),
            "",
        ]

    L += ["## Nima ishlayapti: soat, uzunlik, kun", ""]
    if ins["by_hour"]:
        L += [
            chart(
                "bar",
                "Median ko'rish — chiqish soati (Toshkent)",
                "ko'rish",
                [(f"{h['label']} · {h['videos']} ta", h["median_views"]) for h in ins["by_hour"]],
                total=False,
            ),
            "",
        ]
    if ins["by_length"]:
        L += [
            chart(
                "bar",
                "Median ko'rish — video uzunligi",
                "ko'rish",
                [(f"{b['label']} · {b['videos']} ta", b["median_views"]) for b in ins["by_length"]],
                total=False,
            ),
            "",
        ]
    if ins["by_weekday"]:
        L += [
            chart(
                "column",
                "Median ko'rish — hafta kuni",
                "ko'rish",
                [(w["label"], w["median_views"]) for w in ins["by_weekday"]],
            ),
            "",
        ]

    if ins["by_hour"]:
        med = ins["median_views"] or 1

        def bad(h: dict[str, Any]) -> bool:
            return h["median_views"] < med * (0.6 if h["videos"] >= 2 else 0.3)

        good = sorted((h for h in ins["by_hour"] if not bad(h)), key=weighted, reverse=True)[:4]
        worst = sorted((h for h in ins["by_hour"] if bad(h)), key=lambda h: h["median_views"])
        rows = []
        for i, h in enumerate(good):
            rec = "Asosiy slot" if i == 0 else "Ikkinchi slot" if i == 1 else "Sinov"
            rows.append(
                [
                    h["label"],
                    h["videos"],
                    n(h["median_views"]),
                    rec + (" (dalil kuchsiz)" if h["videos"] < 2 else ""),
                ]
            )
        rows += [[h["label"], h["videos"], n(h["median_views"]), "Ishlatmang"] for h in worst]
        L += [
            "### Tavsiya etilgan joylash vaqtlari (Asia/Tashkent)",
            "",
            table(["Vaqt", "Video", "Median", "Tavsiya"], rows, right={1, 2}),
            "",
        ]

    if ins["repeats"]:
        L += [
            "## Takrorlangan mavzular",
            "",
            table(
                ["Mavzu", "Birinchisi", "Takrori", "O'zgarish"],
                [
                    [
                        r["topic"],
                        n(r["first"]["views"]),
                        ", ".join(n(x["views"]) for x in r["repeats"]),
                        signed(r["change_pct"], "%"),
                    ]
                    for r in ins["repeats"]
                ],
                right={1, 2, 3},
            ),
            "",
        ]
    cd = ins["cadence"]
    if cd["crowded"] or cd["same_minute"]:
        L += ["## Bir kunda juda ko'p video", ""]
        if cd["crowded"]:
            L += [
                table(
                    ["Sana", "Video", "Ko'rish (chiqish tartibida)"],
                    [
                        [x["date"], x["videos"], " → ".join(n(v) for v in x["views_in_order"])]
                        for x in cd["crowded"]
                    ],
                    right={1},
                ),
                "",
            ]
        for x in cd["same_minute"]:
            L.append(f"- {x['at']}: {x['videos']} ta video bir daqiqada")
        L.append("")
    tg = ins["tags"]
    if tg["total"]:
        L += [
            "## Teglar",
            "",
            chart(
                "bar",
                "Teg holati",
                "video",
                [("To'g'ri", tg["ok"]), ("Teg yo'q", tg["none"]), ("Bitta qatorga yopishgan", tg["glued"])],
            ),
            "",
        ]

    L += ["## Nima qilish kerak", ""]
    for key, head in (("today", "Bugun"), ("week", "Shu hafta"), ("month", "Shu oy")):
        items = nar["plan"].get(key) or []
        if items:
            L += [f"**{head}**", ""] + [f"- [ ] {x}" for x in items] + [""]

    if nar["ideas"]:
        L += [
            "## Qanday videolar chiqarish kerak",
            "",
            table(
                ["#", "Sarlavha", "Hook (1-soniya)", "Uzunlik", "Nega"],
                [
                    [i, x["title"], x["hook"], f"{x['length_s']} s" if x.get("length_s") else "—", x["why"]]
                    for i, x in enumerate(nar["ideas"], 1)
                ],
                right={3},
            ),
            "",
        ]

    if ins["competitors"]:
        L += ["## Raqobatchilar", ""]
        rows = []
        for c in ins["competitors"]:
            for o in (c.get("outliers") or [])[:3]:
                rows.append([c.get("title") or c.get("handle", ""), o.get("title", ""), n(o.get("views"))])
        if rows:
            L += [table(["Kanal", "Outlier video", "Ko'rish"], rows, right={2}), ""]

    L += ["## Barcha videolar", ""]
    L += [
        table(
            ["Holat", "Video", "Sana", "Uzunlik", "Ko'rish", "Kuniga", "×median", "Tomosha %", "Teg"],
            [
                [
                    STATUS[v["status"]],
                    v["title"],
                    v["published"],
                    f"{v['duration_s']} s",
                    n(v["views"]),
                    n(v["views_per_day"]),
                    f"×{n(v['vs_median'])}" if v["vs_median"] is not None else "—",
                    f"{n(v['avg_view_pct'])}%" if v["avg_view_pct"] is not None else "—",
                    {"ok": "✅", "none": "❌ yo'q", "glued": "⚠️ yopishgan"}[v["tags"]],
                ]
                for v in ins["videos"]
            ],
            right={3, 4, 5, 6, 7},
        ),
        "",
    ]

    L += [
        "---",
        "",
        f"*Manba: YouTube Data API + Analytics API ({ins['date']}). CTR: "
        f"{'API bermaydi' if t['ctr'] is None else n(t['ctr']) + '%'}. Raqamlar avtomatik hisoblangan; "
        "izohlar AI tomonidan shu raqamlar asosida yozilgan.*",
        "",
    ]
    return "\n".join(L)
