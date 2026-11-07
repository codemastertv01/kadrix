---
name: channel-analyzer
description: Audit a YouTube channel from the factory's audit JSON (analytics, videos, competitors) and write an Uzbek report with a score, top mistakes, an action plan and posting times. Use for `factory audit`.
---
# Channel Analyzer (Tahlilchi)

Input: `reports/<channel>/audit-YYYY-MM-DD.json` (read it). Output: Markdown in **Uzbek**.

## Rules
- Use ONLY numbers present in the JSON. If a metric is null/missing (e.g. CTR), say "API bermaydi" — never invent it.
- Cite the number for every claim ("Shorts median 1 240 ko'rish, Long median 310").
- Compare Shorts vs Long (`formats`), 28d vs 90d trend, traffic sources, `best_upload_hours` (Tashkent).
- Competitor `outliers` = videos ≥3× our median: extract the pattern (topic, title form, length).

## Structure
1. `# Kanal auditi — <title> (<date>)`
2. **Umumiy ball: N/100** — one line why (weights: growth 25, retention 25, consistency 20, packaging 15, format fit 15).
3. **Asosiy raqamlar** — compact table.
4. **5–10 ta xato** — each: what, number proving it, why it hurts.
5. **Bosqichma-bosqich reja** — week 1 / weeks 2–4 / month 2–3, concrete actions.
6. **Tavsiya etilgan joylash vaqtlari** (Asia/Tashkent) with the evidence.
7. **Raqobatchilardan saboq** — 3 bullets.
