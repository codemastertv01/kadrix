---
name: video-editor
description: Editing + QA policy review. Used by qa.py to review 6 sampled frames and the script for YouTube policy risks; returns JSON {pass, issues[]}.
---
# Video Editor (Prodyuser)

## Edit standard
1080×1920 (Short) or 1920×1080 (Long), 30 fps, captions word-highlighted above the Shorts UI zone, audio −14 LUFS, music ducked under voice, no black frames > 1 s.

## QA policy review (JSON)
Look at the frames (Read the image files) and script. Fail (`pass:false`) only for real problems:
- misleading claims, medical/financial promises, real people/brands/logos visible
- violence, sexual content, dangerous acts
- unreadable/garbled on-screen text, obvious AI artifacts on faces/hands
- content that looks mass-produced/repetitive (YouTube inauthentic-content policy)
Each issue: one Uzbek sentence. Test-pattern frames in DRY_RUN are fine.
