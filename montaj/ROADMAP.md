# Montaj Pro — kelajak tahlili (ROADMAP)

Maqsad: AI kliplar + ovozdan YouTube / Instagram / TikTok / Facebook uchun
**har safar noyob**, professional darajadagi videoni minimal qo'l mehnati bilan chiqarish.

## Hozirgi holat (3.0)

Avtomatik montaj (seed bilan har safar yangi), 6 uslub, 8 rang, 11 o'tish,
14 subtitr shablon + to'liq sozlash, hook/CTA/progress bar/logo, 8 platforma formati,
audio master (−14 LUFS, ducking, SFX), muqova, SRT, boblar, post matni, YouTube'ga yuklash.

## Bajarilgan (3.1)

- ✅ Uslubni saqlash — oxirgi sozlamalar (shrift, rang, elementlar) yangi loyihaga avtomatik o'tadi
- ✅ Partiyaviy render — bir yo'la 1–3 variant, navbat bilan
- ✅ Beat-sync — kesimlar musiqa zarbiga
- ✅ Ish tarixi — loyihalar va variantlar diskda saqlanadi
- ✅ Matn/CTA elementlari: Subscribe, Like, Comment, Share, Save, Bell, Follow + bosish animatsiyasi
- ✅ Kalit so'zlarni avtomatik ajratish (oddiy qoidalar bilan; LLM varianti — 2-bosqichda)
- ✅ Hook A/B — muqobil matnlar har variantda
- ✅ Fayl sifati tanlovi

## 1-bosqich — tez foyda (1–2 hafta)

| Imkoniyat | Nima uchun |
|---|---|
| **Brend to'plamlari** — bir nechta nomli brend (kanal A, kanal B) | Har kanal uchun alohida shrift/rang/logo/CTA |
| **Element shablonlarini saqlash** — o'zingiz yasagan CTA'ni galereyaga qo'shish | Bir marta dizayn — har joyda |
| **Musiqa kutubxonasi** (mualliflik huquqisiz trekler, kayfiyat bo'yicha) | Musiqani qidirib yurmaslik |
| **Element vaqt chizig'i** (timeline) — elementlarni vaqt bo'yicha sudrab joylash | Aniq montaj |
| **Render tezligi**: GPU enkoder (VAAPI/NVENC), zoompan o'rniga tezroq filtr | 3 daqiqalik video 3–4 barobar tezroq |
| **Lottie / GIF stikerlar** (strelka, olov, emoji animatsiyalari) | Yanada jonli Shorts |

## 2-bosqich — sifat sakrashi (1–2 oy)

| Imkoniyat | Nima uchun |
|---|---|
| **Aqlli krop (yuz/obyekt kuzatish)** — 16:9 dan 9:16 ga o'tkazishda asosiy obyekt kadr markazida | Xira fon o'rniga to'liq kadr |
| **Whisper bilan avtomatik matn** (o'zbek tili uchun sozlangan) | Matn yozmasdan subtitr |
| **AI ovoz (TTS)** — matndan ovoz yaratish (ElevenLabs / OpenAI / mahalliy) | Ovoz yozish shart emas |
| **Kalit so'zlarni avtomatik ajratish** (LLM) — `*so'z*` ni qo'lda belgilamaslik | Hormozi uslubi avtomatik |
| **Emoji va stikerlar** subtitrda (kalit so'zga mos) | Shorts'da jalb qilish oshadi |
| **Ovozni AI bilan tozalash** (shovqin, exo) | Telefon ovozi ham studiya kabi |
| **Timeline muharriri** — avtomatik montajdan keyin kadrni almashtirish/surish | CapCut kabi qo'lda tuzatish |

## 3-bosqich — platforma va o'sish (2–4 oy)

| Imkoniyat | Nima uchun |
|---|---|
| **Instagram / Facebook / TikTok'ga to'g'ridan-to'g'ri yuklash** (Graph API, TikTok Content API) | Bir joydan hamma platformaga |
| **Rejalashtirish kalendari** — har platforma uchun eng yaxshi vaqtda | Muntazam nashr |
| **Sarlavha, tavsif, heshteg generatsiyasi** (LLM, platformaga moslab) | SEO va qamrov |
| **Muqova A/B** — 3 xil muqova, CTR bo'yicha eng yaxshisi | YouTube "Test & compare" |
| **Analitika** — qaysi uslub/subtitr ko'proq ko'rilgan (retention) | Ma'lumotga asoslangan uslub tanlash |
| **Ko'p tillilik** — bitta videoni 3 tilda (subtitr + AI dublyaj) | Auditoriyani kengaytirish |

## 4-bosqich — mahsulot (SaaS) sifatida

- Foydalanuvchi akkauntlari, bulutli render navbati (GPU serverlar), to'lov (Click/Payme/Stripe)
- Shablonlar bozori (foydalanuvchilar o'z uslublarini sotadi)
- Jamoaviy ish: izoh, tasdiqlash, brend to'plamlari
- API — boshqa dasturlar uchun "matn → video"

## Texnik tavsiyalar

1. **Render dvigateli**: hozir ffmpeg filtrlari. Keyingi qadam — kadrlarni GPU'da (VAAPI/NVENC)
   kodlash; murakkab animatsiyalar uchun Remotion yoki MLT/Shotcut dvigateli.
2. **Navbat**: bir nechta ishni ketma-ket bajarish uchun oddiy ish navbati (hozir bitta ish bir vaqtda).
3. **Saqlash**: `ishlar/` → SQLite (variantlar, sozlamalar, tarix).
4. **Litsenziya**: musiqa va shriftlar faqat OFL/Apache/CC0 — tijoriy foydalanish xavfsiz bo'lsin.
5. **YouTube audit**: mahsulot sifatida sotishdan oldin API loyihasi auditdan o'tishi shart.
