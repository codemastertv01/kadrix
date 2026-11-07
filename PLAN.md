# YouTube AI Agent — Texnik reja (Claude Code uchun)

Bu fayl claude.ai chatida tuzilgan rejaning qisqa varianti. Claude Code shu reja asosida agentni bosqichma-bosqich quradi.

## Maqsad

Mijoz YouTube kanalini ulaydi. Agent kanalni tahlil qiladi, xatolarni topadi va reja beradi. Mijoz kiritgan jadval bo'yicha Short/Long videolarni o'zi tayyorlaydi, tekshiradi va YouTube'ga joylaydi. Kunlik, haftalik, oylik va yillik hisobot yuboradi.

## Asosiy cheklovlar

1. **Google Flow'ning ochiq API'si yo'q.** Video Veo 3.1 orqali Gemini API'da yaratiladi (`veo-3.1-fast` / `veo-3.1-lite`). Bu pullik: 1 soniyasi $0.05–0.10.
2. **YouTube API audit.** Audit o'tmaguncha API orqali joylangan videolar "Private" bo'lib qoladi. OAuth ilovasi "Testing" rejimida bo'lsa, tokenlar 7 kunda o'chadi.
3. **YouTube "inauthentic content" siyosati.** Ommaviy, bir xil shablonda yasalgan AI videolar monetizatsiyadan chiqariladi. Agent standart holatda **inson tasdiqlaydigan** rejimda ishlaydi.

## Modullar

| # | Modul | Vazifasi |
| --- | --- | --- |
| 1 | Kanal ulash | Google OAuth (YouTube Data + Analytics), bir nechta kanal |
| 2 | Audit va tahlil | Kanal, videolar, retention, CTR, raqobatchilar; xatolar va bosqichma-bosqich reja |
| 3 | Jadval | Short/Long, kunlar, vaqt (Asia/Tashkent), kuniga bir nechta slot; istalgan payt o'zgartiriladi |
| 4 | Multi-account | Bitta foydalanuvchida bir nechta kanal, har biriga alohida jadval va uslub |
| 5 | Video ishlab chiqarish | G'oya → hook → ssenariy → prompt → Veo → ovoz → montaj → subtitr → QA |
| 6 | Joylash | Title, description, tags, thumbnail; `privacyStatus=private` + `publishAt` bilan oldindan yuklash |
| 7 | Hisobot va ogohlantirish | Kunlik 09:00, haftalik dushanba, oylik, yillik; keskin o'zgarishda darhol xabar (Telegram) |

## 11 ta skill → 4 ta agent

| Agent | Skill'lar |
| --- | --- |
| Tahlilchi | channel-analyzer, trend-researcher, performance-analyst |
| Ssenarist | content-strategist, script-writer, storyboard-creator |
| Prodyuser | video-producer, video-editor |
| Nashriyotchi | thumbnail-designer, seo-optimizer, publishing-manager |

## Jadval modeli

Bitta slot = bitta video, bitta kun va bitta vaqt. Kuniga 2 ta video kerak bo'lsa, o'sha kunga 2 ta slot qo'shiladi.

```sql
CREATE TABLE schedule_rule (
  id           uuid PRIMARY KEY,
  channel_id   uuid REFERENCES channel(id),
  format       text CHECK (format IN ('short','long')),
  weekdays     int[],          -- 1=Dush ... 7=Yak
  times        time[],         -- ['12:00','18:00'] = kuniga 2 ta
  timezone     text DEFAULT 'Asia/Tashkent',
  active       boolean DEFAULT true,
  approval     text DEFAULT 'manual'  -- 'manual' | 'auto'
);

CREATE TABLE publish_slot (
  id           uuid PRIMARY KEY,
  rule_id      uuid REFERENCES schedule_rule(id),
  publish_at   timestamptz,    -- UTC'da saqlanadi
  status       text            -- planned|producing|review|scheduled|published|failed
);
```

Local MVP uchun PostgreSQL o'rniga SQLite yoki `config/schedule.json` yetarli.

## Pipeline (har bir slot uchun)

1. G'oya tanlash: 3 ta g'oya, har biri ball bilan.
2. Hook: 5 ta variant, eng kuchlisi tanlanadi.
3. Ssenariy: matn va sahnalar ro'yxati.
4. Har sahna uchun Veo prompt.
5. Veo 3.1 bilan 8 soniyalik kliplar. **Pullik, faqat egasi ruxsat bersa yoqiladi.**
6. Ovoz: ElevenLabs. Local test uchun bepul TTS (Piper).
7. Montaj: FFmpeg.
8. Subtitr: faster-whisper.
9. Ovoz sozlash: FFmpeg `loudnorm` (−14 LUFS).
10. QA: davomiylik, 9:16 format, matn va siyosat tekshiruvi.
11. Paket: title, description, tags, thumbnail.
12. Joylash: `videos.insert` + `publishAt`, keyin mijozga xabar.

## Texnologiyalar

- **AI va agent:** Claude Code (hozir); keyinroq ko'p mijozli servis uchun Claude Agent SDK.
- **Video:** Veo 3.1 (Gemini API, `google-genai` Python paketi).
- **YouTube:** Data API v3 + Analytics API (`google-api-python-client`, `google-auth-oauthlib`).
- **Montaj:** FFmpeg; subtitr uchun faster-whisper.
- **Jadval:** local uchun cron yoki systemd timer + `claude -p "..."` (headless rejim); production uchun Temporal yoki Celery.
- **Xabarlar:** Telegram bot (aiogram).

## Yo'l xaritasi

1. **Asos (1–3-hafta):** OAuth, kanal ulash, audit va tahlil, jadval konfiguratsiyasi.
2. **Short pipeline (4–7-hafta):** ssenariy, Veo, ovoz, montaj, subtitr, QA, `publishAt` bilan joylash, Telegram orqali tasdiqlash. 6–7-haftada YouTube audit topshiriladi.
3. **Long video va hisobotlar (8–10-hafta):** gibrid Long video (Veo + rasmlar), thumbnail, SEO, hisobotlar.
4. **Beta → Production (11–13-hafta):** 3–5 sinov mijozi, narx va limitlar.

## Xarajatlar (qisqacha)

- **Bitta kanal, AI xarajati:** oyiga $273–452 (30 ta Short + 17 ta Long).
- **"Ekonom" rejim:** oyiga ~$200.
- **Bitta video:** Short (40 s) $3.32–6.32; Long $9.88–15.13.

## Claude Code uchun qoidalar

- Pullik API'larni (Veo, ElevenLabs, Claude API) egasining aniq ruxsatisiz chaqirma; har birini `DRY_RUN=true` bayrog'i ortida yoz.
- Videolarni faqat `private` holatda yukla, `public` qilishni egasi hal qiladi.
- API kalitlarini faqat `.env` fayliga yoz va `.env` ni `.gitignore`ga qo'sh.
- Mavjud fayllarni o'chirishdan yoki ustidan yozishdan oldin so'ra.
