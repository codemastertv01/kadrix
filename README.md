# YouTube AI Factory

Kanalni tahlil qiladigan, jadval bo'yicha Short va Long videolarni tayyorlaydigan, tekshiradigan va YouTube'ga **private + publishAt** holatda joylaydigan agent. Kunlik, haftalik, oylik va yillik hisobotlar Telegram orqali keladi.

> Xavfsizlik standarti: `DRY_RUN=true` va `YOUTUBE_UPLOAD=false`. Bu rejimda hech qanday pul sarflanmaydi va kanalga hech narsa yuklanmaydi.

---

## 1. O'rnatish (Fedora)

```bash
sudo dnf install ffmpeg espeak-ng git          # ffmpeg RPM Fusion'dan (libass, freetype bilan)
curl -LsSf https://astral.sh/uv/install.sh | sh
npm install -g @anthropic-ai/claude-code       # `claude` CLI, obunangiz bilan login qiling

git clone https://github.com/codemastertv01/kadrix.git && cd kadrix
uv sync                     # Python 3.12 va kutubxonalar
uv sync --extra media       # (ixtiyoriy) faster-whisper: aniqroq subtitr vaqtlari
cp .env.example .env
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
#  -> chiqqan kalitni .env dagi FERNET_KEY= ga qo'ying
uv run factory doctor
```

`factory doctor` yashil, sariq va qizil ro'yxat chiqaradi. Qizil belgilar tuzatilishi shart, sariqlari ixtiyoriy.

## 2. Google Cloud sozlash (bir marta)

1. https://console.cloud.google.com → yangi loyiha yarating.
2. **APIs & Services → Library** bo'limida **YouTube Data API v3** va **YouTube Analytics API** ni yoqing.
3. **OAuth consent screen**: User type = External. O'zingizni **Test users** ro'yxatiga qo'shing.
4. **Credentials → Create credentials → OAuth client ID → Desktop app** ni tanlang.
5. JSON faylni yuklab, `secrets/client_secret.json` nomi bilan saqlang.

⚠️ Ilova "Testing" rejimida bo'lsa, token **7 kunda** o'chadi. Agent bu haqda Telegramga xabar yuboradi, keyin `factory channel add` ni qayta bajarasiz. Doimiy ishlash uchun ilovani "In production" holatiga o'tkazing.
⚠️ YouTube API audit o'tmaguncha API orqali yuklangan videolar **private** bo'lib qoladi.

## 3. Telegram

1. @BotFather → `/newbot` → olingan tokenni `.env` dagi `TELEGRAM_BOT_TOKEN` ga yozing.
2. Botga `/start` yozing. @userinfobot dan o'z ID raqamingizni olib, `TELEGRAM_CHAT_ID` ga yozing.

## 4. Kanal ulash (bir nechta kanal ham bo'ladi)

```bash
uv run factory channel add                 # brauzer ochiladi -> Google akkaunt -> ruxsat
uv run factory channel add --id ikkinchi   # ikkinchi kanal
uv run factory channel list
uv run factory channel remove <id>         # faqat lokal bazadan o'chiradi
```

Har bir kanal uchun `config/channels/<id>.yaml` fayli yaratiladi. Unda uslub, til, raqobatchilar, oylik limit va jadval turadi. Namuna uchun `config/channels/_example.yaml` ga qarang.

### Mijoz kanalini qo'shish
1. Mijozni Google Cloud'dagi **Test users** ro'yxatiga qo'shing (yoki ilovani production holatiga o'tkazing).
2. Mijoz o'z kompyuterida `factory channel add --id mijoz1` ni bajaradi, yoki siz ekranni ulashib bajarasiz.
3. `config/channels/mijoz1.yaml` faylida `niche`, `style`, `competitors`, `budget` va `schedule` ni to'ldiring.
4. `uv run factory audit mijoz1`, keyin `uv run factory schedule regen mijoz1`.

## 5. Buyruqlar

| Buyruq | Vazifasi |
| --- | --- |
| `factory doctor` | Muhitni tekshirish |
| `factory audit <kanal>` | Audit: `reports/<kanal>/audit-SANA.json` va `.md` (o'zbekcha) |
| `factory schedule show <kanal>` | Qoidalar va keyingi 14 kunlik slotlar (Toshkent vaqti) |
| `factory schedule edit <kanal>` | YAML ni `$EDITOR` da ochadi, saqlashda tekshiradi va slotlarni yangilaydi |
| `factory schedule regen <kanal>` | Slotlarni qayta hisoblash (ishlab chiqarishdagilar saqlanadi) |
| `factory slot create <kanal> --at "2026-11-08 18:00" --format short` | Qo'lda slot qo'shish (sinov uchun) |
| `factory slot list` | Barcha slotlar va holatlari |
| `factory produce <slot> [--until storyboard]` | Bitta videoni tayyorlash |
| `factory review <slot>` | Telegramga tasdiqlash uchun yuborish |
| `factory approve <slot> --decision approved\|regenerate\|skipped` | Telegramsiz qaror qabul qilish |
| `factory publish <slot>` | Yuklash (private + publishAt) |
| `factory run-due` | Jadval bo'yicha bitta "tick" (timer har 10 daqiqada chaqiradi) |
| `factory report daily\|weekly\|monthly\|yearly <kanal> [--send]` | Hisobot |
| `factory budget <kanal>` | Shu oydagi sarf va limit |
| `factory --allow-paid ...` | Pullik API'ga **ruxsat** (faqat `DRY_RUN=false` bilan ishlaydi) |

## 6. Bitta video qanday tayyorlanadi

`production/<slot_id>/` papkasida quyidagi bosqichlar ketma-ket bajariladi:

`idea.json` → `script.md` (5 ta hook) → `storyboard.json` → `clips/` (Veo yoki rasm) → `voice.wav` → `video_raw.mp4` → `captions.srt/.ass` → `audio.wav` (−14 LUFS, musiqa ovoz ostida pasayadi) → `final.mp4` → `qa.json` → `package.json` (sarlavha, tavsif, teglar) → `thumbnail.jpg` (Long uchun A/B/C variantlar)

Har bir qadam qayta ishga tushirilsa, tayyor qadamlar o'tkazib yuboriladi. Agar jarayon uzilsa, keyingi `run-due` uni davom ettiradi.

Musiqa: litsenziyali treklarni `assets/music/` ga qo'ying. Papka bo'sh bo'lsa, video musiqasiz chiqadi.

## 7. Tasdiqlash va joylash

- `approval: manual` bo'lsa, Telegramga video va **✅ Tasdiqlash / 🔁 Qayta / ⏭ O'tkazish** tugmalari keladi.
- Slot vaqtidan 1 soat oldingacha javob bo'lmasa, `approval_fallback` qoidasi ishlaydi: `skip` slotni o'tkazadi, `auto` avtomatik tasdiqlaydi.
- `approval: auto` bo'lsa, QA dan o'tgan video darhol joylanadi.
- Real yuklash faqat `YOUTUBE_UPLOAD=true` bo'lganda bo'ladi. Video har doim **private** holatda, `publishAt` bilan yuklanadi. Realistik AI sahnalar bo'lsa, `containsSyntheticMedia=true` belgilanadi.

## 8. Pul va limit

- Pullik chaqiruv uchun **hamma uchta shart** bajarilishi kerak: `DRY_RUN=false`, buyruqda `--allow-paid`, va kanal oylik limitida joy bo'lishi (`budget.monthly_cap_usd`).
- Limitning 80% iga yetganda Telegram ogohlantirish keladi. 100% da **ekonom rejim** yoqiladi: Veo o'rniga rasm va harakatli sahnalar ishlatiladi.
- Veo rad etilsa (ruxsat yo'q yoki limit tugagan), sahna avtomatik ravishda rasmga almashtiriladi.

## 9. Avtomatik ishga tushirish (systemd timer)

```bash
./deploy/systemd/install.sh
journalctl --user -u factory.service -f
```

Timer har 10 daqiqada `factory run-due` ni chaqiradi. U quyidagilarni bajaradi:
- Telegram tugmalarini o'qiydi.
- Slotlarni yangilaydi.
- Short uchun 6 soat, Long uchun 24 soat qolgan slotlarni tayyorlaydi.
- Joylaydi.
- Soat 09:00 dan keyin hisobotlarni yuboradi: kunlik har kuni, haftalik dushanba, oylik har oyning 1-kuni, yillik 1-yanvar.
- Har soat ogohlantirishlarni tekshiradi: 2 soatdan keyin mediananing 50% idan past yoki 3 baravaridan yuqori natija.

Haftalik hisobot `config/channels/<id>.yaml` dagi `learnings:` ro'yxatini yangilaydi. G'oya bosqichi shu ro'yxatdan foydalanadi.

O'rnatuvchi loyiha turgan papkani o'zi aniqlaydi. Papkani ko'chirsangiz, `install.sh` ni qayta ishga tushiring.

### Productionga chiqish tartibi

1. `uv run factory doctor`: qizil belgi qolmasin. `chmod 600 .env`.
2. Doimiy manzil: `.env` da `PUBLIC_URL` va `CLOUDFLARE_TUNNEL_TOKEN` (10-bo'lim). Vaqtinchalik `trycloudflare.com` manzili har safar o'zgaradi.
3. Google Cloud ilovasini "In production" holatiga o'tkazing, aks holda token 7 kunda tugaydi.
4. `claude setup-token`: xizmat uchun uzoq muddatli login (oddiy login muddati tugasa, AI bosqichlari to'xtaydi).
5. `./deploy/systemd/install.sh`, keyin `systemctl --user restart factory-panel.service`.
6. Tekshirish: `curl http://127.0.0.1:8000/healthz` javobi `{"ok":true}`. Shu manzilni uptime monitoringga ham bering.
7. `./scripts/backup.sh` ni muntazam ishga tushiring.

Yangilash: `git pull && uv sync --locked --extra media && systemctl --user restart factory-panel.service`.

Loglar: `logs/factory.log` (5 MB dan aylanadi, 5 ta eski nusxa saqlanadi).

## 10. Boshqaruv paneli va Telegram Mini App

```bash
uv run factory panel            # kompyuterda: chiqqan http://127.0.0.1:8000/?key=... havolani oching
uv run factory panel --tunnel   # + Telegram ichida: botdagi "📱 Panel" tugmasi
```

Panelda: kanallar, har bir video (player, ssenariy, QA), ✅/🔁/⏭ tugmalari, "Hozir tayyorlash",
jadval muharriri (Short/Long, kunlar, kuniga bir nechta vaqt), sozlamalar (mavzu, uslub, video turi, limit),
audit va hisobotlar.

Telegram Mini App uchun HTTPS kerak — bepul `cloudflared` (bir marta o'rnatiladi):

```bash
curl -fsSL -o ~/.local/bin/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
chmod +x ~/.local/bin/cloudflared
```

Xavfsizlik: panelga faqat `TELEGRAM_CHAT_ID` dagi akkaunt (Telegram imzosi tekshiriladi) yoki `PANEL_KEY`
bilan kirish mumkin. Qo'shimcha odamlar: `.env` → `PANEL_ALLOWED_IDS=123,456`.
Quick tunnel manzili har qayta ishga tushganda o'zgaradi — panel uni botga avtomatik qayta o'rnatadi.

## 11. Sinov: pulsiz bir hafta

```bash
# .env: DRY_RUN=true, YOUTUBE_UPLOAD=false. Tez sinov uchun: LLM_MODE=fake
# config/channels/<id>.yaml: approval: auto
uv run factory run-due --lead-hours 168      # 7 kunlik slotlarni tayyorlab "joylaydi"
uv run factory slot list
```

## 12. Zaxira

```bash
./scripts/backup.sh               # backups/factory-SANA.tar.gz (data/ + config/), oxirgi 30 tasi saqlanadi
```

`.env` faylini (ayniqsa `FERNET_KEY` ni) alohida, xavfsiz joyda saqlang. Bu kalitsiz tokenlarni ochib bo'lmaydi.

## 13. Dasturchi uchun

```bash
uv run pytest        # testlar (tashqi API'lar mock qilingan)
uv run ruff check .
```

Asosiy hujjatlar: `docs/ROADMAP.md` (bosqichlar), `docs/PLAN.md`, `CLAUDE.md`, `.claude/skills/*/SKILL.md` (11 ta skill, 4 ta agent rolida).
