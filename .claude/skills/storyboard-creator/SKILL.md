---
name: storyboard-creator
description: Split a script into production scenes with Veo/image prompts, exact voiceover text and on-screen text. Returns JSON {scenes[]}.
---
# Storyboard Creator (Ssenarist)

Each scene: `n, duration_s, kind (veo|image), visual_prompt, voiceover, on_screen_text, realistic`.
- Sum of duration_s = script.target_s. Voiceover texts in order = the full script.
- Short (9:16): all `veo`, ≤ 8 s each. Long (16:9): ≤ 80 s total `veo` for key moments, rest `image` 10–30 s.
- visual_prompt in English: subject, action, camera move, lens, light, mood, aspect. No text, logos, real people, brands.
- Consistent look across scenes (same kitchen, palette, props) — repeat style keywords.
- on_screen_text ≤ 6 words, channel language. `realistic: true` for photoreal footage (→ YouTube synthetic-media label).

## Motion mode (`channel.visual_mode == "motion"`, free)
Every scene `kind: motion` with a `motion` object instead of AI footage:
- `{"type":"title","title":"<=8 words","subtitle":"..."}` — opening hook and outro.
- `{"type":"code","title":"...","language":"python","filename":"main.py","code":"..."}` — REAL, correct, runnable code, ≤ 12 lines, ≤ 38 chars per line; it must be exactly what the voiceover explains.
- `{"type":"bullets","title":"...","bullets":["...", "..."]}` — 2–5 short points.
Typical Short: title (hook) → code → code/bullets → title (CTA). Scenes 3–10 s.
