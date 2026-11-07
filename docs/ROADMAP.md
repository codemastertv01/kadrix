# YouTube AI Factory — Build Roadmap (master prompt)

> Claude Code: this file is the single source of truth for building the agent.
> Read it together with `docs/PLAN.md` and `.claude/skills/*/SKILL.md`.
> Work ONE stage at a time, in order. A stage is done only when every
> acceptance check passes. Then tick its boxes here, commit, and STOP to report.
> Always explain your report to the owner in Uzbek.

---

## 0. Global rules (apply to every stage)

1. **Money:** never call a paid API (Veo/Gemini, ElevenLabs, Claude API, Nano Banana) unless
   `DRY_RUN=false` AND the owner has said "ruxsat" in this session for that specific call.
   Every paid call goes through `src/factory/budget.py`, which refuses when the channel's
   monthly cap in `config/channels/<id>.yaml` would be exceeded.
2. **DRY_RUN=true is the default.** In dry-run, paid clients return realistic fake outputs
   (e.g. FFmpeg-generated test clips, placeholder images) so the whole pipeline runs end-to-end for free.
3. **YouTube:** upload only with `privacyStatus=private` (+ `publishAt` when scheduled).
   Never make a video public. Never delete anything on YouTube.
4. **Secrets:** only in `.env` (git-ignored). OAuth tokens stored encrypted (Fernet key from `.env`).
   Never print secrets in logs or chat.
5. **Files:** ask before deleting or overwriting files you did not create in this stage.
   Never modify `.claude/skills/*` without showing the diff first.
6. **Quality:** type hints, small modules, `ruff` clean, `pytest` green before finishing a stage.
   External APIs are wrapped in a client class and mocked in tests.
7. **Time:** all user-facing times are `Asia/Tashkent`; store everything in UTC.
8. **Plan first:** at the start of each stage, show a short plan (files to create, commands to run)
   and wait for "ha" before writing code.

## Tech stack (local MVP)

| Area | Choice |
| --- | --- |
| Language | Python 3.12, `uv` for env and deps |
| CLI | `typer` → command `factory` |
| Storage | SQLite (`data/factory.db`) via SQLModel; per-channel YAML in `config/channels/` |
| YouTube | `google-api-python-client`, `google-auth-oauthlib` (Data API v3 + Analytics API) |
| Video gen | `google-genai` (Veo 3.1 Fast/Lite) — behind DRY_RUN |
| Images | Pillow templates (free); Nano Banana optional — behind DRY_RUN |
| Voice | Piper TTS (free, local) by default; ElevenLabs optional — behind DRY_RUN |
| Editing | FFmpeg (subprocess, via a small wrapper) |
| Subtitles | `faster-whisper` (local, free) |
| Creative AI | Claude Code headless: `claude -p` with the project skills (uses the owner's subscription, no API bill) |
| Scheduler | systemd user timer running `factory run-due` every 10 min |
| Notifications | Telegram bot (`aiogram`) with approve / reject buttons |

## Target structure

```
youtube-ai-factory/
├── .claude/skills/...        # 11 existing skills
├── CLAUDE.md
├── docs/PLAN.md  docs/ROADMAP.md
├── config/channels/<channel>.yaml   # style, language, schedule rules, budget cap
├── src/factory/
│   ├── cli.py  settings.py  db.py  budget.py  logging.py
│   ├── youtube/   auth.py  data.py  analytics.py  upload.py
│   ├── analysis/  audit.py  competitors.py
│   ├── schedule/  rules.py  slots.py
│   ├── content/   ideas.py  script.py  storyboard.py  package.py   # call claude -p + skills
│   ├── media/     veo.py  images.py  tts.py  edit.py  subtitles.py  audio.py  qa.py
│   ├── publish/   publisher.py
│   ├── reports/   daily.py  weekly.py  monthly.py  yearly.py  alerts.py
│   ├── notify/    telegram.py
│   └── orchestrator.py
├── production/<slot_id>/     # every artifact of one video
├── reports/
├── tests/
└── deploy/systemd/
```

---

## Stage 0 — Skeleton
- [x] `git init`, `.gitignore` (.env, data/, production/, tokens), `uv` project, `ruff`, `pytest`
- [x] `settings.py` (pydantic-settings from `.env`), `.env.example` with every key documented
- [x] `factory --help` works; `factory doctor` checks: python, ffmpeg, claude CLI, `.env` keys present (without printing values)
- [x] Logging to `logs/factory.log` with secret redaction

**Accept:** `uv run factory doctor` prints a green/red checklist; `uv run pytest` passes.

## Stage 1 — Connect channels (multi-account)
- [x] Guide the owner (in Uzbek) to create a Google Cloud project, enable YouTube Data API v3 + YouTube Analytics API, create a Desktop OAuth client, download `client_secret.json` to `secrets/`
- [x] `factory channel add` → browser OAuth → stores encrypted token + channel id/title in DB
- [x] `factory channel list`, `factory channel remove <id>` (local only)
- [x] Token refresh handled; clear error + Telegram alert when refresh fails
- [x] Scopes: `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly` (minimum needed)

**Accept:** two channels can be added and listed; tokens in DB are not plaintext.
> Holat: kod + testlar tayyor (2 kanal, shifrlangan token). Real OAuth — egasi `secrets/client_secret.json` qo'ygach.

## Stage 2 — Audit & analysis
- [x] `analytics.py`: last 28/90 days views, watch time, avg view duration, CTR, subscribers, traffic sources, best upload hours
- [x] `data.py`: last 50 videos with stats; Shorts vs Long split
- [x] `competitors.py`: from `config/channels/<id>.yaml` competitor list, find outliers (views ≥ 3× channel median)
- [x] `audit.py`: saves `reports/<channel>/audit-YYYY-MM-DD.json`, then runs `claude -p` with the `channel-analyzer` skill to write `audit-YYYY-MM-DD.md`: score, top 5–10 mistakes, step-by-step action plan, recommended posting times
- [x] `factory audit <channel>`

**Accept:** a real audit report for the owner's channel, in Uzbek, with numbers taken from the JSON.
> Holat: kod tayyor. Real audit — kanal ulangach `factory audit <kanal>`.

## Stage 3 — Schedule
- [x] Rules in `config/channels/<id>.yaml`:
  ```yaml
  schedule:
    timezone: Asia/Tashkent
    approval: manual        # manual | auto
    rules:
      - format: short
        weekdays: [1,2,3,4,5,6,7]
        times: ["00:00"]
      - format: long
        weekdays: [1,3,5]
        times: ["12:00"]
      - format: long
        weekdays: [1]
        times: ["12:00", "18:00"]   # 2 videos on Monday
  ```
- [x] `slots.py` generates the next 14 days of `publish_slot` rows; regenerating keeps slots already in production
- [x] `factory schedule show|edit|regen <channel>` (edit opens `$EDITOR`, validates on save)

**Accept:** the example YAML produces exactly the expected slots in Tashkent time; tests cover multiple times per day and DST-free conversion.

## Stage 4 — Content (ideas → script → storyboard → prompts)
- [x] For a slot: `trend-researcher` + `content-strategist` → 3 scored ideas → pick best
- [x] `script-writer` → 5 hooks, best hook, full script with timing (Short: target length from channel config, e.g. 35 s)
- [x] `storyboard-creator` → scenes JSON: `{n, duration_s, visual_prompt, voiceover, on_screen_text}`
- [x] All outputs saved to `production/<slot_id>/` (`idea.json`, `script.md`, `storyboard.json`)
- [x] Each step calls `claude -p` with the right skill and validates JSON output against a schema; retries once on invalid output

**Accept:** `factory produce <slot_id> --until storyboard` creates valid files for a MoriBiteFood Short.

## Stage 5 — Media production
- [x] `veo.py`: Veo 3.1 client (9:16 or 16:9, 8 s clips); DRY_RUN → FFmpeg test clips with scene text
- [x] `tts.py`: Piper (free) default; ElevenLabs optional; output WAV + word timings
- [x] `edit.py`: concat clips to voiceover length, cuts, light zoom, background music from `assets/music/` (licensed only)
- [x] `subtitles.py`: faster-whisper word timestamps → burned-in animated captions + `.srt`
- [x] `audio.py`: `loudnorm` to −14 LUFS, music ducking under voice
- [x] `qa.py`: duration within ±2 s of target, correct resolution/aspect, audio present, no black frames > 1 s, captions spelled from script; Claude reviews 6 sampled frames + script for policy issues → `qa.json` pass/fail with reasons

**Accept:** in DRY_RUN, `factory produce <slot_id>` outputs `final.mp4` (9:16, ~35 s, captions, normalized audio) and `qa.json`, with $0 spent.

## Stage 6 — Packaging & publishing
- [x] `seo-optimizer` → 3 titles, description, tags, hashtags; `thumbnail-designer` → thumbnail (Pillow template; Nano Banana optional)
- [x] Approval: with `approval: manual`, send preview + metadata to Telegram with buttons Approve / Regenerate / Skip; wait until slot time − 1 h, then apply the channel's fallback rule
- [x] `publisher.py`: `videos.insert` (private + `publishAt`), `thumbnails.set`, set `containsSyntheticMedia` when scenes are realistic AI; store video id
- [x] Telegram message after scheduling: title, Tashkent time, link

**Accept:** one real test video uploaded to the owner's channel as **private** with a future `publishAt`, after a Telegram approval.
> Holat: kod + mock testlar tayyor. Real yuklash — egasi `YOUTUBE_UPLOAD=true` va Telegram sozlagach.

## Stage 7 — Orchestrator & automation
- [x] `orchestrator.py` state machine per slot: planned → producing → review → scheduled → published / failed; resumable after crash
- [x] `factory run-due`: starts production for slots due within 6 h (Short) / 24 h (Long); retries each step up to 3×, then alerts
- [x] `deploy/systemd/factory.service` + `factory.timer` (every 10 min) + install instructions for Fedora (`systemctl --user`)
- [x] Monthly budget cap enforced per channel; at 80% send warning, at 100% switch to economy mode (no Veo)

**Accept:** with DRY_RUN, the timer produces and "schedules" a week of slots unattended.

## Stage 8 — Reports & alerts
- [x] Daily 09:00, weekly Monday 09:00, monthly 1st, yearly Jan 1 (Tashkent) — numbers from Analytics API, text by `performance-analyst` skill, sent to Telegram (+ saved in `reports/`)
- [x] Instant alerts: new video < 50% of median after 2 h; video > 3× median; upload failed; token expired; budget thresholds
- [x] Feedback loop: weekly report updates `config/channels/<id>.yaml` → `learnings:` (what topics/hooks worked) used by Stage 4

**Accept:** `factory report daily <channel> --send` delivers a correct Uzbek report to Telegram.
> Holat: kod + testlar tayyor. Real yuborish — kanal va Telegram ulangach.

## Stage 9 — Long videos
- [x] Hybrid long format: 60–80 s Veo for key scenes + image scenes with motion + chapters
- [x] Chapters via script timing; 16:9 thumbnail A/B candidates

**Accept:** DRY_RUN long video (8–10 min) passes QA.

## Stage 10 — Hardening
- [x] Test coverage for schedule, budget, orchestrator, publisher (mocked)
- [x] `README.md` in Uzbek: setup on Fedora, every command, how to add a client channel
- [x] Backup script for `data/` and `config/`

**Accept:** fresh clone → README steps → working `factory doctor` and DRY_RUN week.

## Later (not now)
- Web panel (FastAPI + Next.js) for clients, Claude Agent SDK instead of `claude -p`, PostgreSQL, Google OAuth verification + YouTube API audit for public multi-client use.

---

## How to continue in any new session

Say: **"Read docs/ROADMAP.md and continue with the first unchecked stage."**
