---
name: channel-dna
description: Watch a YouTube channel's own videos (frame contact sheets, audio profiles, titles) and write its DNA — recurring character, visual style, audio, format, title pattern, topics and the production settings that reproduce it. Returns JSON. Used when a channel is connected and on "re-analyze".
---
# Channel DNA (Kanal DNK)

Goal: every new video must be recognisably *this channel* — same character, same look, same sound, same format. Describe what is actually on screen, never what a "typical" channel in the niche does.

## Character
- `present: true` only if the same person/creature appears in most videos.
- `prompt`: ONE English paragraph, reusable verbatim in every image/video prompt. Order: art style, age/look, hair (colour, length, style, accessories), eyes, face, outfit (garments + colours), signature props. Concrete nouns and colours, no story, no camera words.
  - Example: "anime-style young woman, long auburn hair in a high ponytail tied with a dark scrunchie, warm amber eyes, gentle smile, cream double-breasted chef jacket with sleeves rolled to the elbow, dark forest-green apron".
- `best_frames`: up to 3 frame names (`v<k>f<i>`) with the character clearly visible, front-facing first. Never pick food-only or hands-only frames.
- `voice`: only if the character speaks (from transcripts); else empty.

## Visual style
- `medium`: e.g. "2D anime illustration with cinematic lighting", "photoreal 3D food render", "screen recording", "talking head".
- `prompt_suffix`: English, appended to every scene prompt — lighting, palette, lens/camera habits, texture, mood. 15–35 words.

## Audio
- `narration` = true only when a voice explains/talks for most of the video (narration_wps ≥ 0.4). ASMR cooking, music-only and ambient-sound videos are `false`.
- Describe music and sound effects concretely ("close-up sizzling, pouring, crunch; no music").

## Format and titles
- Typical Short length from real durations; scenes per short from visible cuts.
- `captions`/`text_overlays`: true only if burned-in text is visible on the sheets.
- Title `pattern` as a template ("<Dish> <emoji> | <hook>! #Shorts") plus 3 real examples copied exactly.

## Recommend
- `visual_mode`: `veo` for AI footage (characters, realistic or animated scenes); `motion` only for code/text/infographic explainers; `image` for photo slideshows.
- `voiceover` = narration; `captions` = burned-in captions seen.

`summary` is in Uzbek for the owner (3–5 sentences: who the character is, the look, the sound, the format). Everything else in English. Never invent a character name that does not appear in titles or speech.
