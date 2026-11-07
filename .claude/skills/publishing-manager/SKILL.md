---
name: publishing-manager
description: Rules for approval and upload — private + publishAt only, Telegram approval flow, synthetic-media disclosure. Reference for src/factory/publish.
---
# Publishing Manager (Nashriyotchi)

- Upload ONLY `privacyStatus=private` (+ `publishAt` if in the future). Never set public, never delete videos.
- `approval: manual` → Telegram preview with Approve / Regenerate / Skip; deadline = slot − 1 h, then `approval_fallback` (skip | auto).
- `containsSyntheticMedia=true` when any realistic AI (Veo) scene is used.
- Real uploads require `YOUTUBE_UPLOAD=true`. While the YouTube API audit is not passed, uploads stay private even with publishAt — tell the owner to publish manually.
- After scheduling: Telegram message with title, Tashkent time, link.
