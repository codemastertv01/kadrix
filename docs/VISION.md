# Kadrix AI Agent — mahsulot rejasi (VISION)

> 2026-12-16. Egasining talablari + menejer, marketolog, rejissyor, montajchi va YouTube mutaxassisi
> sifatidagi tahlil. Texnik bajarish ro'yxati — `docs/ROADMAP.md` (Stage 12+).
> Belgilar: ✅ bor · 🟡 qisman bor · ⬜ yo'q (qilish kerak) · 💰 pullik API (faqat `--allow-paid` + "ruxsat").

---

## 0. Agentning vazifasi bir gapda

**Kanal uchun nimani, qachon va qanday qilish kerakligini ma'lumotga qarab o'zi hal qiladi, tayyor
"ishlab chiqarish paketi"ni beradi (promptlar, matn, muqova, SEO), kliplarni qabul qilib videoni yig'adi,
egasi bir bosish bilan tasdiqlaydi — va natijadan o'rganib, keyingisini yaxshiroq qiladi.**

Asosiy tamoyil: **kam savol, ko'p natija.** Agent faqat to'xtab qoladigan joyda so'raydi; qolganida
o'zi qaror qilib, "nima qildim va nega" deb qisqa yozadi. Har qanday qarorni bitta tugma bilan qaytarish mumkin.

---

## 1. Mavzu tanlash va kontent jadvali

### 1.1 Jadval (kuniga necha marta, qaysi soatda)
- ✅ Slotlar: kanal sozlamasida kunlar, soatlar, Short/Long formatlari, 14 kunlik reja (`schedule/slots.py`).
- 🟡 Panelda sozlash: hozir YAML. ⬜ **Panel/bot sahifasi**: "Kuniga 2 ta Short (09:00, 19:00) + haftasiga 1 ta Long (Shanba 15:00)"
  — tugmalar bilan, Toshkent vaqtida. Agent auditorianing faol soatlarini (Analytics) ko'rib **soat taklif qiladi**.

### 1.2 Mavzu strategiyasi — "70 / 20 / 10" (tavsiya)
Egasi aytgan misol (ovqat → yapon taomlari ko'p ko'rilyapti → osiyo taomlari) — bu **qo'shni kategoriyaga kengayish**.
Uni tizimli qilamiz. Har slot uchun mavzu turi:

| Ulush | Turi | Ma'nosi | Misol (ovqat kanali) |
|---|---|---|---|
| 70% | **Exploit** | kanalda va bozorda isbotlangan mavzu | Yapon taomlari → ramen, sushi |
| 20% | **Adjacent** | yaqin, talabi o'sayotgan yangi kategoriya | Koreys, Tailand, Xitoy taomlari |
| 10% | **Explore** | sinov: yangi format/mavzu | "5$ ga yapon nonushtasi", ASMR |

- Ulushlar panelda o'zgartiriladi (masalan, 80/15/5).
- **Kanal mavzusidan chiqmaydi:** "niche guard" — yangi kategoriya kanal DNA'siga (ovqat) mos bo'lishi shart,
  aks holda YouTube auditoriyani chalkashtiradi.
- Natija qaytsa (Explore yaxshi ishladi) → avtomatik Adjacent/Exploit'ga ko'tariladi (o'rganish halqasi ✅ `learnings`).

### 1.3 Mavzu xaritasi (Topic Map)
⬜ Har kanal uchun daraxt: `Ovqat → Osiyo → Yapon → Ramen → "Tonkotsu ramen uyda"`.
Har tugunda: kanal natijasi, bozor talabi, raqobat, oxirgi marta qachon qilingan (takrorlanmaslik uchun).

---

## 2. "Talab radari" sahifasi (qidiruv va trendlar)

Maqsad: **mavzu haqiqatan qidirilyaptimi, o'syaptimi, raqobat qanday** — bir sahifada.

| Manba | Nimani beradi | Holat | Narx |
|---|---|---|---|
| YouTube autocomplete | odamlar aynan nima yozyapti (tilga qarab) | ✅ `content/keywords.py` | bepul |
| Google autocomplete | Google'dagi qidiruvlar | ⬜ (xuddi shu usul, `ds` siz) | bepul |
| Google Trends | 12 oy/7 kun dinamikasi, mintaqa, o'sayotgan so'rovlar | ⬜ (rasmiy API yo'q — beqaror; keshlash shart) | bepul |
| YouTube qidiruv natijalari | top videolarning yoshi va ko'rishlar tezligi (views/soat) → raqobat bo'shlig'i | ⬜ (Data API `search` = 100 kvota birligi; kuniga ~20–40 so'rov) | bepul kvota |
| Raqobatchi outlier'lar | raqobatchida median×3 dan oshgan videolar | ✅ `competitors.py` | bepul |
| Kanal o'z analitikasi | qaysi mavzu bizda ishladi | ✅ | bepul |
| TikTok/Reels trendlar | erta signal (YouTube'dan 1–3 hafta oldin) | ⬜ keyinroq (vidIQ kabi xizmat orqali) | 💰 ixtiyoriy |

**Mavzu bali (0–100):** `talab × o'sish × raqobat bo'shlig'i × kanalga moslik × yangilik`.
Sahifada: kartalar ro'yxati — "🔥 O'sayotgan", "💎 Raqobat kam", "♻️ Bizda isbotlangan", "🧪 Sinov".
Har kartada: "Shu mavzuda video qil" tugmasi → slotga biriktiriladi.

**Zaif joy:** Trends rasmiy API emas, bloklanishi mumkin → har doim autocomplete + o'z analitikamiz zaxira bo'ladi,
sahifa "ma'lumot manbasi va yangilangan vaqti"ni ko'rsatadi (taxminni fakt deb ko'rsatmaymiz).

---

## 3. Ishlab chiqarish paketi (masalan: "Pepperoni pizza")

### 3.1 Formatlar
| | Short | Long |
|---|---|---|
| Davomiylik | 30 s – 1 min | 1 – 5 min |
| Kadr | 9:16, 1080×1920 | 16:9, 1920×1080 |
| Klip | 8 s × 4–7 | 8 s × 8–30 + rasm sahnalar (gibrid ✅) |

### 3.2 Paket tarkibi (bot tanlangan tilida)
1. **Brif — "video qanday bo'lishi kerak"** ⬜: g'oya, kimga, nega ko'rishadi, hook (birinchi 1–2 s),
   sahnalar ketma-ketligi, kayfiyat, rang, musiqa, oxiri (CTA/loop). Qisqa — 6–10 qator.
2. **Sahnalar** ✅ (`storyboard`): har sahna uchun
   - 🖼 **Rasm prompti** (boshlang'ich kadr / Nano Banana) — ⬜ alohida maydon
   - 🎬 **Video prompti** (Veo 3.1, 8 s) — ✅ tuzilma: kadr turi, kamera harakati, yorug'lik, harakat, ovoz/SFX, "qilmaslik kerak"
   - 🗣 ovoz matni, 🔤 ekrandagi yozuv — ✅
3. **YouTube paketi** ✅: 3 ta sarlavha, tavsif (taymkodlar bilan), teglar, heshteglar.
4. **Muqova** ✅ (Pillow shablon) + ⬜ **muqova prompti** (Nano Banana / boshqa generator uchun) + 2–3 variant.

### 3.3 "🔄 Qayta yarat — kuchliroq" tugmasi (har element ostida) ⬜
- Har promptda: `🔄 Kuchliroq` · `✏️ Izoh bilan` · `👍` · `👎`.
- `Kuchliroq` bosilganda agent avvalgi versiyani **tanqid qiladi** (nimasi zaif: noaniq kamera? umumiy so'zlar?
  yorug'lik yo'q? personaj izchil emas?) va v2 yozadi. Versiyalar saqlanadi: v1 → v2 → v3, xohlaganiga qaytish mumkin.
- Tez sabablar (bir bosish): "Juda oddiy" · "Kinematografik emas" · "Personaj boshqacha" · "Mavzuga mos emas".
- **O'rganish:** 👎 va izohlar kanal xotirasiga yoziladi → keyingi promptlar boshidan shunga moslashadi
  ("bu egasi doim makro kadr va iliq yorug'likni yoqtiradi").

---

## 4. Klip qabul qilish → bitta video

Egasi odatda Google Flow/Veo'da o'zi yaratadi (8 s × 7 ≈ 56 s).

- ✅ **Flow hand-off**: bot har sahna promptini alohida yuboradi, kliplarni Telegram/panel orqali qabul qiladi.
- 🟡 Kengaytirish ⬜:
  - **"N ta prompt → N ta klip" hisoblagichi**: "5/7 qabul qilindi, 3 va 6 kerak". Klipni sahnaga reply yoki
    fayl nomidagi raqam (`3.mp4`, `scene_03`) bo'yicha biriktirish; Telegram 20 MB chegarasi oshsa → panel havolasi.
  - Hammasi kelgach **avtomatik yig'ish**: ketma-ketlik, o'tishlar (galichka/xfade, sahna kayfiyatiga qarab),
    subtitr, musiqa, −14 LUFS, eksport 1080p/2K (✅ Studio dvigateli).
  - **Muqova boshida (0,5 s) — ixtiyoriy tugma**, standart 0,4 s, hech qachon 0,5 s dan oshmaydi.
    Tavsiya: statik emas, yengil zoom + birinchi sahnaga silliq o'tish (retention tushmasligi uchun).
    Sabab: Shorts'da muqovani API orqali qo'yish cheklangan, boshidagi kadr esa tanlanadigan kadr bo'lib xizmat qiladi.
  - **Izchillik (rejissyor nuqtai nazari):** 8 s kliplar orasida personaj/yorug'lik "sakrab" qolmasligi uchun —
    personaj kartasi (ref rasmlar) har promptga, oldingi klipning oxirgi kadri keyingisiga start-kadr sifatida
    (Flow "Extend/Frames to video"), bir xil rang/linza tavsifi.
  - **Ovoz izchilligi:** Veo har klipga o'z ovozini beradi → yig'ishda bitta ovoz (TTS/personaj) + bitta musiqa,
    klip ovozlari faqat SFX sifatida pasaytiriladi.

---

## 5. Montaj — ikki yo'l

1. **Qo'lda (Studio)** ✅: timeline, ustiga rasm/video, o'tishlar, upscale. ⬜ "Ishlab chiqarishdan import" tugmasi —
   tayyorlangan 6–7 klip bir bosishda timeline'ga tushadi.
2. **AI Montaj** ⬜ (siz ko'rsatgan videodagi kabi): referens + footage + SFX + assets → storyboard →
   tasdiq → subtitr, animatsiya, SFX, musiqa → o'zi tekshirib tuzatadi. (`claude -p` + Studio dvigateli + HyperFrames/Remotion.)

### 5.1 Matn bilan tuzatish (savol-javobsiz) ⬜
Egasi oddiy yozadi: *"tepadan tushadigan yozuvlar yoqmadi, chapdan kirsin"*, *"hook kuchsiz, 2-sahnani boshiga qo'y"*,
*"musiqa baland"*. Agent buni timeline o'zgarishiga aylantiradi (diff), faqat o'zgargan qismlarni qayta render qiladi,
natijani "nimalar o'zgardi" ro'yxati bilan yuboradi. Tushunarsiz bo'lsa — **bitta** aniq savol, variantli tugmalar bilan.

### 5.2 Savollarni kamaytirish qoidalari
- Standart qiymatlar bor joyda so'ramaydi (format, davomiylik, til, ovoz — kanal sozlamasidan).
- Savollar bitta xabarga yig'iladi, har biri tugma (yozish shart emas).
- **Avtopilot darajasi** (kanal sozlamasi): `To'liq avto` · `Faqat yakuniy tasdiq` (tavsiya) · `Har bosqichda tasdiq`.
- Javob kelmasa — belgilangan vaqtdan keyin xavfsiz standart bilan davom etadi (✅ fallback qoidasi).

---

## 6. Personajlar kutubxonasi

🟡 Hozir: kanal DNA'si personajni aniqlaydi, Veo uchun ref kadrlar bor. ⬜ To'liq kutubxona:
- Har personaj: **ism, rol, xarakter, gapirish uslubi, iboralari, tashqi ko'rinishi (3–6 ref rasm: old, yon, butun bo'y),
  ovoz (namuna fayl yoki ovoz ID), kiyim to'plamlari.**
- Bir kanalda bir nechta personaj; sahnada kim borligi promptga avtomatik qo'shiladi.
- **YouTube'dan o'zi ajratib olish:** kanal videolarini ko'rib (✅ DNA), takrorlanadigan yuzlar/qahramonlar kadrlarini
  yig'ib, ovoz bo'laklarini ajratib, "personaj kartasi" qoralamasini taklif qiladi — egasi tasdiqlaydi.
- Ovoz: Piper (bepul, ✅) yoki 💰 ElevenLabs ovoz klonlash (faqat egasining roziligi bo'lgan ovozlar).

---

## 7. Tasdiqlash va YouTube'ga yuklash

- ✅ Telegram: oldindan ko'rish + Tasdiqlash / Qayta / O'tkazib yuborish.
- ✅ Yuklash **faqat private + publishAt** (jadvaldagi vaqtda o'zi chiqadi), muqova, AI-kontent belgisi.
- ⬜ Yuklashdan oldin "paket kartasi": sarlavha, tavsif, teglar, muqova, chiqish vaqti — har birini tugma bilan almashtirish.
- ⬜ Pleylist, end screen eslatmasi, pin-komment matni.

---

## 8. Kanal kutubxonasi va analitika botda / Mini App'da

⬜ **Barcha videolar** ro'yxati (Short/Long filtr, qidiruv, saralash: ko'rishlar, yangi, eng yaxshi retention).
Har video uchun karta:
- Ko'rishlar dinamikasi (soat/kun), birinchi 48 soat vs kanal medianasi ✅ (alertlar bor)
- **Retention egri chizig'i** — qaysi soniyada tomoshabin ketyapti, qaysi qism qayta ko'rilyapti (Analytics API, o'z videolari uchun)
- Trafik manbalari (Shorts feed, qidiruv, tavsiya, tashqi), qidiruv so'zlari
- O'rtacha ko'rish davomiyligi, like/komment/obuna, CTR (API bergan darajada)
- Eng faol soatlar va kunlar
- **AI xulosa:** "3-soniyada 40% ketdi — hook sekin; keyingi videoda birinchi kadrni natijadan boshlang"
- Grafiklar: botda rasm sifatida, Mini App'da interaktiv.

---

## 9. Qo'shimcha takliflar (dunyo tajribasidan)

**Marketing va o'sish**
1. **Hook laboratoriyasi**: har videoga 3 hook; retention ma'lumotidan qaysi hook turi ishlashini o'rganadi.
2. **Muqova/sarlavha A/B**: YouTube Studio "Test & Compare" uchun 3 variant tayyorlab beradi (API buni qo'llamaydi — qo'lda).
3. **Seriyalar**: "Osiyo taomlari: 1/10" — pleylist va qaytib kelish; Short'dan Long'ga "related video" havolasi.
4. **Mavsumiy kalendar**: Navro'z, Ramazon, Yangi yil, maktab mavsumi — 2–3 hafta oldin taklif.
5. **Kommentlardan g'oya**: tomoshabin so'ragan narsalar → mavzu kartalari; javob qoralamalari.
6. **Ko'p tilli tarqatish**: bitta video → uz/ru/en ovoz va subtitr (YouTube ko'p tilli audio treklar) — auditoriya ×3.
7. **Repurpose**: Long'dan 3–5 ta Short avtomatik kesish.

**Rejissyor / montaj sifati**
8. **Brend to'plami** (kanal bo'yicha): shrift, ranglar, intro/outro, watermark, subtitr uslubi.
9. **Sifat darvozasi (QA)**: qora kadr, ovoz balandligi, subtitr xatosi, yuz yopilishi ✅ + ⬜ "birinchi 2 soniya kuchlimi" tekshiruvi.
10. **Loop tugash** Short'larda (oxiri boshiga ulanadi → qayta ko'rishlar).

**Menejment va biznes**
11. **Xarajat paneli**: har video taxminiy narxi (Veo soniyasi, rasm, ovoz) ✅ `budget.py` + ⬜ ko'rinish.
12. **Mijozlar rejimi** ✅ (ko'p kanal, limitlar) + ⬜ mijozga oylik hisobot PDF.
13. **"Bugun nima qilish kerak"** ertalabki xabari: 3 ta ish, eng muhim birinchi.

### 9.1 Eng katta xavf — va himoya
YouTube 2025-yildan **"ommaviy, takroriy, sifatsiz AI kontent"**ni monetizatsiyadan chiqaradi (inauthentic/mass-produced).
To'liq avtomat bir xil shablonli videolar kanalni xavf ostiga qo'yadi. Himoya:
- har video o'ziga xos qiymat (ma'lumot, hikoya, personaj), shablonlar aylanib turadi;
- inson ishtiroki: egasining tasdig'i, ovozi/personaji, izohlari;
- AI-kontent belgisi to'g'ri qo'yiladi ✅; musiqa faqat litsenziyali ✅;
- kuniga ko'p video emas — **sifatli va izchil** (agent "bugun yaxshi mavzu yo'q, o'tkazib yuboramiz" deyishga haqli).

---

## 10. API ulanganda (keyinroq, 💰)

| API | Nima qiladi | Qayerda |
|---|---|---|
| Veo 3.1 (Gemini API) | 8 s kliplarni o'zi yaratadi (ref rasm, start/end kadr) | ✅ klient bor, DRY_RUN |
| Nano Banana (Gemini image) | sahna start-kadrlari, muqova | 🟡 ixtiyoriy |
| ElevenLabs | personaj ovozi, ko'p tilli dublyaj | 🟡 ixtiyoriy |
| Kling / Seedance / MiniMax | Veo'ga muqobil, arzonroq yoki uzunroq klip | ⬜ |
| Lip-sync modeli | personaj gapirganda lab harakati | ⬜ |
| Real-ESRGAN (lokal, bepul) | rasm/kadr sifatini oshirish | 🟡 rasmlar |

Telegram'da: "🎬 Shu sahnani yarat" → narx ko'rsatiladi → tasdiq → klip chatga keladi → "👍 / 🔄 boshqa variant".
Hammasi oylik byudjet chegarasi bilan (80% ogohlantirish, 100% to'xtash ✅).

---

## 11. Bosqichlar (tavsiya qilingan tartib)

| Bosqich | Nima | Nega birinchi |
|---|---|---|
| **A** | Ishlab chiqarish paketi: brif + rasm/video/muqova promptlari, `🔄 Kuchliroq` tugmalari, versiyalar, bot tilida | har kuni ishlatasiz, bepul |
| **B** | N klip qabul qilish hisoblagichi → avtomatik yig'ish → 0,4 s muqova (ixtiyoriy) → tasdiq → private yuklash | Flow ish oqimingizni yopadi |
| **C** | Matn bilan tuzatish (qayta render), savollarni kamaytirish, avtopilot darajasi | mijoz qulayligi |
| **D** | Kanal kutubxonasi + video analitika (retention, manbalar, AI xulosa) botda va Mini App'da | o'rganish halqasi |
| **E** | Talab radari + 70/20/10 strategiya + jadval sahifasi | mavzu sifati |
| **F** | Personajlar kutubxonasi + YouTube'dan ajratish | izchil qahramonlar |
| **G** | AI Montaj (`claude -p`), ko'p tilli dublyaj, repurpose | eng murakkab |
| **H** | Pullik generatsiya Telegram ichida (Veo / Nano Banana / ElevenLabs) | API kalit + ruxsat kerak |
