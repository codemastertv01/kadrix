# YouTube AI Factory — CLAUDE.md

Read `docs/ROADMAP.md` (single source of truth) and `docs/PLAN.md`. Reply to the owner in **Uzbek**.

## Hard rules
- Never call paid APIs (Veo/Gemini, Nano Banana, ElevenLabs, Claude API) unless `DRY_RUN=false` AND the owner said "ruxsat" for that call (`--allow-paid`). All paid calls go through `src/factory/budget.py`.
- YouTube: upload only private (+publishAt). Never make public, never delete anything on YouTube.
- Secrets only in `.env` (git-ignored); never print them. OAuth tokens are Fernet-encrypted in SQLite.
- Ask before deleting/overwriting files you did not create. Show a diff before changing `.claude/skills/*`.
- Times: user-facing Asia/Tashkent, stored UTC (naive).

## Dev
- `uv run pytest`, `uv run ruff check .` must pass. External APIs are wrapped in client classes and mocked in tests.
- `LLM_MODE=fake` = offline templates instead of `claude -p` (tests, fast dry runs).
- Layout: `src/factory/{youtube,analysis,schedule,content,media,publish,reports,notify}`, `orchestrator.py`, `pipeline.py`.
