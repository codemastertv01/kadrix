---
name: video-producer
description: Rules for generating scene media (Veo 3.1 clips, images, voiceover) cost-safely. Reference for humans and agents working on src/factory/media.
---
# Video Producer (Prodyuser)

- Paid calls (Veo, Nano Banana, ElevenLabs) only via `factory.budget.authorize` → needs DRY_RUN=false + `--allow-paid` + monthly cap room.
- Veo: 8 s clips, `veo-3.1-fast-generate-preview`; aspect 9:16 (Short) / 16:9 (Long). On refusal → image scene fallback.
- Economy mode (budget ≥100%): no Veo, image scenes with Ken-Burns motion.
- Voice: Piper/espeak free by default; each scene's voice is fitted to scene length (≤1.35× speed-up, else pad).
