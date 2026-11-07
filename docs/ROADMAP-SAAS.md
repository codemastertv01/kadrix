# YouTube AI Factory → SaaS platforma (2-bosqich rejasi)

Hozirgi holat (tayyor): bitta egasi uchun ishlaydigan agent. Kanal ulash (har qanday Google akkaunt), audit,
jadval, video ishlab chiqarish (bepul motion rejim yoki Veo), QA, YouTube'ga yuklash, Telegram bot,
hisobotlar, boshqaruv paneli va Telegram Mini App, kanalni pauza qilish, qayta ulash va o'chirish.

Maqsad: mijozlar o'zlari ro'yxatdan o'tadigan, to'lov qiladigan va kanallarini ulaydigan platforma.
Admin hamma narsani boshqaradi. Interfeys 3 tilda (uz/ru/en), tarjimalar admin paneldan tahrirlanadi.

## Tashqi to'siqlar (koddan tashqari, vaqt talab qiladi — erta boshlash kerak)

| To'siq | Nima uchun | Muddat |
| --- | --- | --- |
| Domen va doimiy server (VPS) | Quick tunnel manzili har safar o'zgaradi; mijozlar uchun doimiy HTTPS manzil kerak | 1 kun |
| Google OAuth verification | "Testing" rejimida faqat 100 ta test user qo'shiladi. Har bir mijoz emailini qo'lda qo'shish kerak bo'ladi. Verification uchun maxfiylik siyosati, foydalanish shartlari, domen tasdig'i va demo video kerak | 2–6 hafta |
| YouTube API audit | Audit o'tmaguncha API orqali yuklangan videolar private bo'lib qoladi | 2–8 hafta |
| YouTube API kvotasi | 10 000 birlik/kun, bitta yuklash 1 600 birlik oladi, ya'ni ~6 video/kun. Ko'p mijoz uchun kvota oshirish arizasi kerak | auditdan keyin |
| To'lov tizimi shartnomasi | Click/Payme uchun YaTT yoki MChJ va merchant shartnoma kerak | 1–3 hafta |
| Telegram qoidasi | Telegram ichida raqamli xizmat sotilsa, Telegram Stars talab qilinishi mumkin | — |

## Bosqichlar

**S1. Ko'p foydalanuvchili yadro** — ✅ tayyor (2026-11-07)
- `User` jadvali: Telegram ID, ism, til, rol (admin/client), holat (pending/active/blocked), tarif.
- Kanallar foydalanuvchiga biriktiriladi. Mijoz faqat o'z kanallarini ko'radi.
- Ro'yxatdan o'tish botda `/start` orqali, Mini App'da onboarding bilan.
- Admin tasdiqlashi yoki avtomatik faollashtirish sozlanadi.
- Tarif limitlari: kanallar soni, oyiga videolar soni, Veo ruxsati.

**S2. Ko'p tillilik (uz / ru / en)** — ✅ tayyor (panel, bot, bildirishnomalar)
- Video tili kanal bo'yicha tanlanadi (uz, ru, en, tr, kk, de, es, fr): ssenariy, ovoz, subtitr, SEO shu tilda.
- Har bir til uchun bepul neyron ovozlar, eshitib ko'rish, gapirish tezligi.
- SEO: YouTube autocomplete'dan haqiqiy qidiruv so'rovlari, qo'shimcha tillarga sarlavha/tavsif (localizations).
- Panel, bot xabarlari va hisobotlar foydalanuvchi tilida.
- Tarjimalar bazada saqlanadi, admin paneldan tahrirlanadi, yangi til qo'shish mumkin.
- Claude hisobot va ssenariy matnini kanal tilida yozadi.

**S3. Admin panel** — ✅ tayyor (sarf/kvota grafigi hali yo'q)
- Foydalanuvchilar: qidirish, faollashtirish, bloklash, tarif berish.
- Barcha kanallar, videolar va xatolar.
- Sarf: API xarajatlari, YouTube kvota ishlatilishi.
- Tariflar va narxlar, tarjimalar muharriri, tizim sozlamalari.
- Ommaviy bildirishnoma (barcha foydalanuvchilarga yoki segmentga).

**S4. To'lovlar** — ⏸ hozircha kerak emas (egasi o'z kanallarini sinamoqda)
- Tariflar va obuna, invoys, to'lov tarixi.
- Provayderlar: Click, Payme, Telegram Stars. Webhook orqali avtomatik faollashtirish.
- Muddati tugaganda eslatma, keyin pauza.

**S5. Bildirishnomalar va qo'llanmalar** — ✅ tayyor (to'lov xabarlari S4 bilan)
- Har bir hodisa uchun xabar: video tayyor, yuklandi, xato, to'lov, token eskirdi, limit.
- Qadam-baqadam qo'llanmalar (3 tilda):
  - kanal ulash;
  - "Google verification" va "Test users" ogohlantirishi nimani anglatadi;
  - nega video private qoldi (YouTube audit);
  - kvota;
  - Veo/Gemini billing.
- Kanal ulanmasa, aniq sababi va yechimi ko'rsatiladi.

**S6. Brend va dizayn** — 🟡 boshlandi: Kadrix nomi, logo, panel dizayni; landing sahifa va to'liq dizayn tizimi qoldi
- Nom, logo, ranglar, shrift, harakat (motion) tili.
- Panel, Mini App va bot xabarlarining yagona dizayni.
- Landing sahifa (mijozlarni jalb qilish uchun).

**S7. Production**
- VPS, domen, doimiy HTTPS.
- PostgreSQL.
- Video render uchun navbat (Celery/RQ), bir nechta worker.
- Zaxira nusxa, monitoring, loglar.
- Google verification va YouTube audit topshirish.

**S8. montaj_pro integratsiyasi** (keyinroq) — dastur alohida ishga tushadi: `cd ~/PROJECTS/montaj_pro && python3 app.py` → http://localhost:8001
- Mavjud montaj dasturini pipeline'ning montaj bosqichiga ulash.
