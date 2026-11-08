"""UI / bot texts in several languages. Built-in defaults + admin overrides stored in the DB."""

import json
from typing import Any

from sqlmodel import select

from factory.db import Translation, kv_get, kv_set, session

# key: (uz, ru, en)
_D: dict[str, tuple[str, str, str]] = {
    "app_name": ("Kadrix", "Kadrix", "Kadrix"),
    "tagline": (
        "YouTube kanalingiz uchun AI prodyuser",
        "AI-продюсер для вашего YouTube",
        "AI producer for your YouTube",
    ),
    "loading": ("Yuklanmoqda…", "Загрузка…", "Loading…"),
    "save": ("Saqlash", "Сохранить", "Save"),
    "saved": ("Saqlandi", "Сохранено", "Saved"),
    "cancel": ("Bekor qilish", "Отмена", "Cancel"),
    "back": ("Orqaga", "Назад", "Back"),
    "error": ("Xatolik", "Ошибка", "Error"),
    "st_planned": ("Navbatda", "В очереди", "Queued"),
    "st_producing": ("Tayyorlanmoqda", "Готовится", "In production"),
    "st_review": ("Tasdiq kutmoqda", "Ждёт одобрения", "Needs review"),
    "st_awaiting": ("Flow kliplari kutilmoqda", "Ждёт клипы Flow", "Waiting for Flow clips"),
    "st_scheduled": ("Yuklandi", "Загружено", "Uploaded"),
    "st_published": ("Chiqdi", "Опубликовано", "Published"),
    "st_failed": ("Xato", "Ошибка", "Failed"),
    "st_skipped": ("O'tkazildi", "Пропущено", "Skipped"),
    "nav_channels": ("Kanallar", "Каналы", "Channels"),
    "nav_admin": ("Admin", "Админ", "Admin"),
    "nav_profile": ("Profil", "Профиль", "Profile"),
    "add_channel": ("Kanal qo'shish", "Добавить канал", "Add channel"),
    "no_channels": (
        "Hali kanal yo'q. Birinchi kanalingizni ulang — agent uni tahlil qilib, video tayyorlashni boshlaydi.",
        "Каналов пока нет. Подключите первый — агент проанализирует его и начнёт готовить видео.",
        "No channels yet. Connect your first one — the agent will analyse it and start producing videos.",
    ),
    "connected": ("YouTube ulangan", "YouTube подключён", "YouTube connected"),
    "not_connected": ("Ulanmagan", "Не подключён", "Not connected"),
    "token_bad": (
        "Ulanish eskirgan — qayta ulang",
        "Доступ истёк — переподключите",
        "Access expired — reconnect",
    ),
    "paused": ("Pauzada", "На паузе", "Paused"),
    "active": ("Faol", "Активен", "Active"),
    "need_review": ("tasdiq kutmoqda", "ждут одобрения", "need review"),
    "next_video": ("Keyingi video", "Следующее видео", "Next video"),
    "subscribers": ("obunachi", "подписчиков", "subscribers"),
    "views": ("ko'rish", "просмотров", "views"),
    "videos": ("video", "видео", "videos"),
    "spent_month": ("Bu oy sarf", "Расход за месяц", "Spent this month"),
    "tab_videos": ("Videolar", "Видео", "Videos"),
    "tab_schedule": ("Jadval", "Расписание", "Schedule"),
    "tab_reports": ("Hisobotlar", "Отчёты", "Reports"),
    "tab_settings": ("Sozlamalar", "Настройки", "Settings"),
    "no_slots": (
        "Yaqin 14 kunda video yo'q. Jadvalda kun va vaqt belgilang.",
        "На ближайшие 14 дней видео нет. Задайте дни и время в расписании.",
        "No videos in the next 14 days. Set days and times in Schedule.",
    ),
    "approve": ("Tasdiqlash", "Одобрить", "Approve"),
    "regenerate": ("Qayta yasash", "Переделать", "Regenerate"),
    "skip": ("O'tkazish", "Пропустить", "Skip"),
    "produce_now": ("Hozir tayyorlash", "Сделать сейчас", "Produce now"),
    "open_youtube": ("YouTube'da ochish", "Открыть на YouTube", "Open on YouTube"),
    "description": ("Tavsif", "Описание", "Description"),
    "tags": ("Teglar", "Теги", "Tags"),
    "script": ("Ssenariy", "Сценарий", "Script"),
    "qa": ("Sifat tekshiruvi", "Проверка качества", "Quality check"),
    "approved_toast": ("Tasdiqlandi — yuklanmoqda", "Одобрено — загружаем", "Approved — uploading"),
    "regen_toast": ("Qayta tayyorlanadi", "Будет переделано", "Will be regenerated"),
    "skipped_toast": ("O'tkazildi", "Пропущено", "Skipped"),
    "started_toast": (
        "Boshlandi, bir necha daqiqa…",
        "Запущено, несколько минут…",
        "Started, a few minutes…",
    ),
    "general": ("Umumiy", "Общее", "General"),
    "approval": ("Tasdiqlash", "Одобрение", "Approval"),
    "approval_manual": (
        "Har bir videoni men tasdiqlayman",
        "Каждое видео одобряю я",
        "I approve every video",
    ),
    "approval_auto": (
        "Avtomatik: sifat tekshiruvidan o'tsa yuklanadi",
        "Автоматически, если прошло проверку",
        "Automatic when the quality check passes",
    ),
    "fallback": (
        "Javob bo'lmasa (videodan 1 soat oldin)",
        "Если нет ответа (за 1 час)",
        "If no answer (1 h before)",
    ),
    "fallback_skip": ("O'tkazib yuborish", "Пропустить", "Skip it"),
    "fallback_auto": ("Avtomatik tasdiqlash", "Одобрить автоматически", "Approve automatically"),
    "rule_short": ("Short", "Short", "Short"),
    "rule_long": ("Long video", "Длинное видео", "Long video"),
    "days": ("Kunlar", "Дни", "Days"),
    "times": ("Vaqtlar", "Время", "Times"),
    "per_day": ("kuniga {n} ta", "{n} в день", "{n} per day"),
    "add_time": ("Vaqt qo'shish", "Добавить время", "Add time"),
    "add_rule": ("Qoida qo'shish", "Добавить правило", "Add rule"),
    "rule_need": (
        "Har bir qoidada kamida 1 kun va 1 vaqt bo'lsin",
        "В каждом правиле нужен хотя бы 1 день и 1 время",
        "Each rule needs at least one day and one time",
    ),
    "saved_regen": (
        "Saqlandi: +{a} / −{r} slot",
        "Сохранено: +{a} / −{r} слотов",
        "Saved: +{a} / −{r} slots",
    ),
    "d1": ("Du", "Пн", "Mo"),
    "d2": ("Se", "Вт", "Tu"),
    "d3": ("Ch", "Ср", "We"),
    "d4": ("Pa", "Чт", "Th"),
    "d5": ("Ju", "Пт", "Fr"),
    "d6": ("Sh", "Сб", "Sa"),
    "d7": ("Ya", "Вс", "Su"),
    "timezone_note": ("Vaqtlar Toshkent vaqtida", "Время — ташкентское", "Times are Tashkent time"),
    "new_audit": ("Yangi audit", "Новый аудит", "New audit"),
    "audit_started": (
        "Audit boshlandi, 1–2 daqiqa",
        "Аудит запущен, 1–2 минуты",
        "Audit started, 1–2 minutes",
    ),
    "no_reports": ("Hali hisobot yo'q", "Отчётов пока нет", "No reports yet"),
    "ch_name": ("Kanal nomi", "Название канала", "Channel name"),
    "niche": ("Mavzu", "Тематика", "Topic"),
    "style": ("Uslub", "Стиль", "Style"),
    "audience": ("Auditoriya", "Аудитория", "Audience"),
    # ---- guides (help) ----
    "help": ("Qo'llanmalar", "Инструкции", "Guides"),
    "help_sub": (
        "Ko'p uchraydigan savollar va yechimlar",
        "Частые вопросы и решения",
        "Common questions and fixes",
    ),
    "g_connect_t": ("Kanalni qanday ulash mumkin", "Как подключить канал", "How to connect a channel"),
    "g_connect_b": (
        "1. «Kanal qo'shish» tugmasini bosing.\n2. Kanal turgan Google akkauntini tanlang (brend kanal bo'lsa, o'sha kanalni tanlang).\n3. «Google hasn't verified this app» chiqsa: «Advanced» → «Go to … (unsafe)». Bu sizning shaxsiy ilovangiz, xavfsiz.\n4. Barcha ruxsatlarga belgi qo'ying va «Continue» bosing.\n5. Telefonda oxirida sahifa ochilmasa, brauzerdagi manzilni to'liq nusxalab, panelga qo'ying.\nKanal ro'yxatda paydo bo'ladi. Keyin Sozlamalar'da mavzu, til va ovozni belgilang.",
        "1. Нажмите «Добавить канал».\n2. Выберите Google-аккаунт, где находится канал (для бренд-канала — сам канал).\n3. Если появится «Google hasn't verified this app»: «Advanced» → «Go to … (unsafe)». Это ваше личное приложение, это безопасно.\n4. Отметьте все разрешения и нажмите «Continue».\n5. Если на телефоне в конце страница не открылась — скопируйте адрес из браузера целиком и вставьте в панель.\nКанал появится в списке. Затем в Настройках укажите тему, язык и голос.",
        "1. Tap “Add channel”.\n2. Pick the Google account that owns the channel (for a brand channel, pick the channel itself).\n3. If you see “Google hasn't verified this app”: “Advanced” → “Go to … (unsafe)”. It is your own private app, this is safe.\n4. Tick all permissions and tap “Continue”.\n5. If the last page does not open on your phone, copy the full browser address and paste it into the panel.\nThe channel appears in the list. Then set its topic, language and voice in Settings.",
    ),
    "g_testusers_t": (
        "«Error 403: access_denied» — Test users",
        "«Error 403: access_denied» — Test users",
        "“Error 403: access_denied” — Test users",
    ),
    "g_testusers_b": (
        "Ilova hali Google tekshiruvidan o'tmagan («Testing» rejimi). Bu rejimda faqat ro'yxatga qo'shilgan email'lar kira oladi.\n1. console.cloud.google.com → loyihangiz → «Google Auth Platform» → «Audience».\n2. «Test users» → «Add users» → kanal turgan email'ni yozing → «Save».\n3. Panelda qayta «Google bilan ulash» bosing.\nMijoz bo'lsangiz: email'ingizni panelga yozing, administrator qo'shib, sizga xabar beradi.\nCheklov: 100 tagacha test user. To'liq ochish uchun Google verification kerak (2–6 hafta).",
        "Приложение ещё не прошло проверку Google (режим «Testing»). Войти могут только email из списка.\n1. console.cloud.google.com → ваш проект → «Google Auth Platform» → «Audience».\n2. «Test users» → «Add users» → email канала → «Save».\n3. В панели снова нажмите «Подключить через Google».\nЕсли вы клиент: впишите email в панели — администратор добавит его и пришлёт уведомление.\nЛимит: до 100 тестовых пользователей. Для полного доступа нужна верификация Google (2–6 недель).",
        "The app has not passed Google verification yet (“Testing” mode). Only listed emails can sign in.\n1. console.cloud.google.com → your project → “Google Auth Platform” → “Audience”.\n2. “Test users” → “Add users” → the channel's email → “Save”.\n3. Tap “Connect with Google” in the panel again.\nIf you are a client: enter your email in the panel — the admin adds it and notifies you.\nLimit: up to 100 test users. Full access needs Google verification (2–6 weeks).",
    ),
    "g_token_t": (
        "Ruxsat 7 kunda tugadi — qayta ulash",
        "Доступ истёк через 7 дней — переподключение",
        "Access expired after 7 days — reconnect",
    ),
    "g_token_b": (
        "«Testing» rejimidagi ilovalarda Google ruxsatni 7 kundan keyin bekor qiladi. Bu xato emas.\n1. Panel → kanal → Sozlamalar → «Qayta ulash».\n2. Xuddi o'sha Google akkauntni tanlang.\nVideolar va jadval saqlanib qoladi. Doimiy yechim — ilovani «In production» holatiga o'tkazish (Google verification).",
        "В режиме «Testing» Google отзывает доступ через 7 дней. Это не ошибка.\n1. Панель → канал → Настройки → «Переподключить».\n2. Выберите тот же Google-аккаунт.\nВидео и расписание сохраняются. Постоянное решение — перевести приложение в «In production» (верификация Google).",
        "In “Testing” mode Google revokes access after 7 days. This is expected.\n1. Panel → channel → Settings → “Reconnect”.\n2. Pick the same Google account.\nVideos and schedule are kept. The permanent fix is moving the app to “In production” (Google verification).",
    ),
    "g_private_t": (
        "Nega video «private» bo'lib qoldi",
        "Почему видео осталось «private»",
        "Why the video stayed “private”",
    ),
    "g_private_b": (
        "Xavfsizlik uchun tizim videoni doim «private» qilib yuklaydi va chiqish vaqtini (publishAt) belgilaydi — o'sha vaqtda YouTube o'zi ochadi.\nLekin YouTube API auditidan o'tmagan loyihalarda API orqali yuklangan videolar vaqt kelsa ham private qoladi.\nHozircha: YouTube Studio → Kontent → videoni «Public» qiling (1 bosish).\nDoimiy yechim: «YouTube API Services — Audit and Quota Extension» arizasini topshirish (2–8 hafta).",
        "Для безопасности система всегда загружает видео как «private» и ставит время публикации (publishAt) — в это время YouTube открывает его сам.\nНо пока проект не прошёл аудит YouTube API, загруженные через API видео остаются private даже после этого времени.\nСейчас: YouTube Studio → Контент → сделайте видео «Открытым» (1 клик).\nПостоянно: подайте заявку «YouTube API Services — Audit and Quota Extension» (2–8 недель).",
        "For safety the system always uploads as “private” with a scheduled time (publishAt) — YouTube makes it public at that time.\nBut until the project passes the YouTube API audit, API uploads stay private even after that time.\nFor now: YouTube Studio → Content → set the video to “Public” (1 click).\nPermanent fix: submit “YouTube API Services — Audit and Quota Extension” (2–8 weeks).",
    ),
    "g_quota_t": (
        "YouTube kvotasi (kuniga nechta video)",
        "Квота YouTube (сколько видео в день)",
        "YouTube quota (videos per day)",
    ),
    "g_quota_b": (
        "Google loyihasiga kuniga 10 000 birlik beriladi. Bitta yuklash ≈ 1 600, muqova ≈ 50, statistika ≈ 1–5 birlik.\nYa'ni barcha kanallar uchun jami kuniga ~6 ta video. Kvota har kuni Tinch okeani vaqti bilan yarim tunda (Toshkent 13:00) yangilanadi.\nKo'proq kerak bo'lsa: auditdan keyin kvota oshirish arizasi.",
        "Проекту Google даётся 10 000 единиц в день. Одна загрузка ≈ 1 600, обложка ≈ 50, статистика ≈ 1–5.\nТо есть всего ~6 видео в день на все каналы. Квота обновляется в полночь по тихоокеанскому времени (13:00 Ташкент).\nНужно больше — заявка на увеличение квоты после аудита.",
        "A Google project gets 10,000 units per day. One upload ≈ 1,600, thumbnail ≈ 50, stats ≈ 1–5.\nSo about 6 videos per day across all channels. The quota resets at midnight Pacific time (13:00 Tashkent).\nNeed more — request a quota increase after the audit.",
    ),
    "g_language_t": ("Video tili, ovoz va SEO", "Язык видео, голос и SEO", "Video language, voice and SEO"),
    "g_language_b": (
        "Panel → kanal → Sozlamalar → «Til va ovoz».\n1. «Video tili» — ssenariy, ovoz, subtitr, sarlavha, tavsif va teglar shu tilda yoziladi.\n2. «Ovoz» — shu tildagi bepul neyron ovozlar; «Eshitib ko'rish» bilan tanlang.\n3. «Gapirish tezligi» — Shorts uchun «Tez» yaxshi ishlaydi.\n4. «Qo'shimcha tillar» — sarlavha va tavsif shu tillarga ham moslab tarjima qilinadi (YouTube localizations). Video o'sha tillardagi qidiruvda ham chiqadi.\nTeglar YouTube qidiruvidagi haqiqiy so'rovlardan (autocomplete) avtomatik tanlanadi.",
        "Панель → канал → Настройки → «Язык и голос».\n1. «Язык видео» — сценарий, озвучка, субтитры, заголовок, описание и теги будут на этом языке.\n2. «Голос» — бесплатные нейроголоса этого языка; выберите через «Прослушать».\n3. «Скорость речи» — для Shorts хорошо работает «Быстро».\n4. «Дополнительные языки» — заголовок и описание адаптируются и на эти языки (YouTube localizations), видео находят и в их поиске.\nТеги подбираются автоматически из реальных запросов поиска YouTube (autocomplete).",
        "Panel → channel → Settings → “Language & voice”.\n1. “Video language” — script, voice, captions, title, description and tags are written in it.\n2. “Voice” — free neural voices for that language; pick one with “Preview”.\n3. “Speaking speed” — “Fast” works well for Shorts.\n4. “Extra languages” — title and description are adapted into them too (YouTube localizations), so the video shows up in those searches.\nTags are picked automatically from real YouTube search queries (autocomplete).",
    ),
    "g_approval_t": ("Tasdiqlash qanday ishlaydi", "Как работает одобрение", "How approval works"),
    "g_approval_b": (
        "Video tayyor bo'lgach Telegram'ga keladi: ✅ Tasdiqlash, 🔁 Qayta (yangi variant), ⏭ O'tkazish. Xuddi shuni panelda ham qilish mumkin.\nJavob chiqish vaqtidan 1 soat oldingacha kutiladi. Javob bo'lmasa — Jadval sozlamasiga qarab o'tkaziladi yoki avtomatik tasdiqlanadi.\n«Avtomatik» rejimda video sizga ko'rsatilmasdan yuklanadi (baribir private).",
        "Готовое видео приходит в Telegram: ✅ Одобрить, 🔁 Заново (новый вариант), ⏭ Пропустить. То же можно сделать в панели.\nОтвет ждём до 1 часа до публикации. Без ответа — по настройке Расписания видео пропускается или одобряется автоматически.\nВ режиме «Авто» видео загружается без показа (всё равно private).",
        "A finished video arrives in Telegram: ✅ Approve, 🔁 Redo (new version), ⏭ Skip. You can do the same in the panel.\nWe wait until 1 hour before publish time. With no answer it is skipped or auto-approved, per the Schedule setting.\nIn “Auto” mode videos upload without review (still private).",
    ),
    "g_paid_t": (
        "Bepul va pullik rejimlar (Gemini, Veo)",
        "Бесплатный и платный режимы (Gemini, Veo)",
        "Free vs paid modes (Gemini, Veo)",
    ),
    "g_paid_b": (
        "Bepul rejim (standart): matn — Claude, ovoz — Microsoft neyron ovozlari, tasvir — animatsion kod/matn sahnalari. Hech qanday to'lov yo'q.\nPullik: Veo (AI video) va Gemini ovozi Google Cloud billing talab qiladi — taxminan 1 Short ≈ $1–3.\nMuhim: Gemini Pro / Google One obunasi API uchun ishlamaydi — u faqat gemini.google.com ilovasi uchun. API to'lovi alohida (aistudio.google.com → Billing).\nPullik xizmat faqat oylik limit > 0 va administrator ruxsati bilan ishlaydi.",
        "Бесплатный режим (по умолчанию): текст — Claude, голос — нейроголоса Microsoft, картинка — анимированные сцены кода/текста. Никаких платежей.\nПлатно: Veo (AI-видео) и голос Gemini требуют биллинга Google Cloud — примерно 1 Short ≈ $1–3.\nВажно: подписка Gemini Pro / Google One не работает для API — она только для приложения gemini.google.com. Оплата API отдельно (aistudio.google.com → Billing).\nПлатные функции работают только при месячном лимите > 0 и с разрешения администратора.",
        "Free mode (default): text by Claude, voice by Microsoft neural voices, visuals as animated code/text scenes. No charges.\nPaid: Veo (AI video) and Gemini voice need Google Cloud billing — roughly 1 Short ≈ $1–3.\nImportant: a Gemini Pro / Google One subscription does not cover the API — it is only for the gemini.google.com app. API billing is separate (aistudio.google.com → Billing).\nPaid features run only with a monthly cap > 0 and admin permission.",
    ),
    "g_thumb_t": ("Muqova (thumbnail) o'rnatilmadi", "Обложка не установилась", "Thumbnail was not set"),
    "g_thumb_b": (
        "YouTube maxsus muqovani faqat telefon raqami bilan tasdiqlangan kanallarga ruxsat beradi.\n1. youtube.com/verify oching (kanal akkauntida).\n2. Telefon raqamingizni kiriting va SMS kodni yozing.\nKeyingi videolarda muqova avtomatik o'rnatiladi. Hozirgisini YouTube Studio'da qo'lda qo'yishingiz mumkin — fayl panelda bor.",
        "YouTube разрешает свои обложки только каналам, подтверждённым по телефону.\n1. Откройте youtube.com/verify (в аккаунте канала).\n2. Введите номер телефона и код из SMS.\nСледующие видео получат обложку автоматически. Текущую можно поставить вручную в YouTube Studio — файл есть в панели.",
        "YouTube allows custom thumbnails only on phone-verified channels.\n1. Open youtube.com/verify (signed in as the channel).\n2. Enter your phone number and the SMS code.\nFuture videos get their thumbnail automatically. Set the current one manually in YouTube Studio — the file is in the panel.",
    ),
    # ---- event notifications (Telegram) ----
    "btn_open_panel": ("📱 Panelda ochish", "📱 Открыть в панели", "📱 Open in panel"),
    "btn_approve": ("✅ Tasdiqlash", "✅ Одобрить", "✅ Approve"),
    "btn_regen": ("🔁 Qayta", "🔁 Заново", "🔁 Redo"),
    "btn_skip": ("⏭ O'tkazish", "⏭ Пропустить", "⏭ Skip"),
    "n_review": (
        "🎬 <b>{title}</b>\n{name} · {fmt} · {when} (Toshkent)\nQA: {qa}\nJavob kutiladi: {deadline} gacha",
        "🎬 <b>{title}</b>\n{name} · {fmt} · {when} (Ташкент)\nQA: {qa}\nЖдём ответа до {deadline}",
        "🎬 <b>{title}</b>\n{name} · {fmt} · {when} (Tashkent)\nQA: {qa}\nPlease answer before {deadline}",
    ),
    "n_review_thumb": (
        "Muqova · tavsif:\n{desc}",
        "Обложка · описание:\n{desc}",
        "Thumbnail · description:\n{desc}",
    ),
    "n_scheduled": (
        "📅 <b>{title}</b>\n{name}: YouTube'ga yuklandi (private).\nChiqish vaqti: {when} (Toshkent)\n{link}",
        "📅 <b>{title}</b>\n{name}: загружено на YouTube (private).\nПубликация: {when} (Ташкент)\n{link}",
        "📅 <b>{title}</b>\n{name}: uploaded to YouTube (private).\nGoes live: {when} (Tashkent)\n{link}",
    ),
    "n_dry": (
        "🧪 <b>{title}</b>\n{name}: sinov rejimi — YouTube'ga yuklanmadi (YOUTUBE_UPLOAD=false).",
        "🧪 <b>{title}</b>\n{name}: тестовый режим — на YouTube не загружено (YOUTUBE_UPLOAD=false).",
        "🧪 <b>{title}</b>\n{name}: test mode — not uploaded to YouTube (YOUTUBE_UPLOAD=false).",
    ),
    "n_thumb_failed": (
        "⚠️ {name}: muqova o'rnatilmadi. Kanalni telefon raqami bilan tasdiqlang: youtube.com/verify",
        "⚠️ {name}: обложка не установлена. Подтвердите канал по телефону: youtube.com/verify",
        "⚠️ {name}: thumbnail was not set. Verify the channel by phone: youtube.com/verify",
    ),
    "n_token_expired": (
        "⚠️ <b>{name}</b>: Google ruxsati eskirdi. Panel → kanal → Sozlamalar → «Qayta ulash».\n"
        "(Ilova «Testing» rejimida bo'lsa, ruxsat 7 kunda tugaydi.)",
        "⚠️ <b>{name}</b>: доступ Google истёк. Панель → канал → Настройки → «Переподключить».\n"
        "(В режиме «Testing» доступ истекает через 7 дней.)",
        "⚠️ <b>{name}</b>: Google access expired. Panel → channel → Settings → “Reconnect”.\n"
        "(In “Testing” mode access expires after 7 days.)",
    ),
    "n_budget100": (
        "🛑 {name}: oylik limit tugadi (${spent}/${cap}). Endi faqat bepul rejim.",
        "🛑 {name}: месячный лимит исчерпан (${spent}/${cap}). Дальше только бесплатный режим.",
        "🛑 {name}: monthly cap reached (${spent}/${cap}). Free mode only from now on.",
    ),
    "n_budget80": (
        "⚠️ {name}: oylik limitning {pct} ishlatildi (${spent}).",
        "⚠️ {name}: использовано {pct} месячного лимита (${spent}).",
        "⚠️ {name}: {pct} of the monthly cap used (${spent}).",
    ),
    "n_limit": (
        "⛔ {name}: tarif limiti tugadi, video o'tkazildi. Profil → tarif.",
        "⛔ {name}: лимит тарифа исчерпан, видео пропущено. Профиль → тариф.",
        "⛔ {name}: plan limit reached, video skipped. Profile → plan.",
    ),
    "n_qa_failed": (
        "❌ {name}: video sifat tekshiruvidan o'tmadi ({when}).\n{reasons}",
        "❌ {name}: видео не прошло проверку качества ({when}).\n{reasons}",
        "❌ {name}: video failed the quality check ({when}).\n{reasons}",
    ),
    "n_failed": (
        "❌ {name}: video {n} urinishda ham tayyorlanmadi ({when}).\n<code>{error}</code>",
        "❌ {name}: видео не удалось сделать за {n} попытки ({when}).\n<code>{error}</code>",
        "❌ {name}: video could not be produced after {n} attempts ({when}).\n<code>{error}</code>",
    ),
    "n_upload_failed": (
        "❌ {name}: YouTube'ga yuklanmadi.\n<code>{error}</code>",
        "❌ {name}: не загрузилось на YouTube.\n<code>{error}</code>",
        "❌ {name}: YouTube upload failed.\n<code>{error}</code>",
    ),
    "n_ffmpeg_broken": (
        "⚠️ Video tayyorlash to'xtadi: ffmpeg'da H.264 (libx264) yo'q ({where}, {flatpak}).\n"
        "Panel/run-due VS Code Flatpak terminalida ishlayotgan bo'lsa — oddiy tizim terminalidan ishga tushiring "
        "yoki <code>./deploy/systemd/install.sh</code> bilan doimiy xizmat qiling. Urinishlar sarflanmadi.",
        "⚠️ Производство остановлено: в ffmpeg нет H.264 (libx264) ({where}, {flatpak}).\n"
        "Если панель/run-due запущены в терминале VS Code (Flatpak) — запустите из обычного терминала "
        "или установите службу <code>./deploy/systemd/install.sh</code>. Попытки не потрачены.",
        "⚠️ Production paused: ffmpeg has no H.264 (libx264) ({where}, {flatpak}).\n"
        "If the panel/run-due runs in the VS Code (Flatpak) terminal, start it from a normal terminal "
        "or install the service <code>./deploy/systemd/install.sh</code>. No attempts were used.",
    ),
    "n_flow_request": (
        "🎬 <b>{name}</b>: yangi video — <b>{title}</b>\nChiqish: {when} (Toshkent) · {aspect}\n\n"
        "Google Flow'da {n} ta klip yarating: har bir sahna prompti quyida (bosib nusxalang). Qahramon rasmlarini "
        "Flow'da «Ingredients» sifatida qo'shing. Tayyor kliplarni <b>shu sahna xabariga javob (reply)</b> qilib "
        "yuboring yoki panelda yuklang — qolganini (ovoz, montaj, sarlavha, muqova, yuklash) men qilaman.",
        "🎬 <b>{name}</b>: новое видео — <b>{title}</b>\nПубликация: {when} (Ташкент) · {aspect}\n\n"
        "Сделайте в Google Flow {n} клипа(ов): промпт каждой сцены ниже (нажмите, чтобы скопировать). Добавьте "
        "изображения персонажа во Flow как «Ingredients». Готовые клипы отправьте <b>ответом (reply) на сообщение "
        "сцены</b> или загрузите в панели — остальное (звук, монтаж, заголовок, обложка, загрузка) сделаю я.",
        "🎬 <b>{name}</b>: new video — <b>{title}</b>\nGoes live: {when} (Tashkent) · {aspect}\n\n"
        "Make {n} clips in Google Flow: each scene prompt is below (tap to copy). Add the character images in Flow "
        "as “Ingredients”. Send finished clips <b>as a reply to the scene message</b> or upload them in the panel — "
        "I'll do the rest (sound, edit, title, thumbnail, upload).",
    ),
    "n_flow_ref": (
        "Qahramon namunasi {i} — Flow'da Ingredients sifatida qo'shing.",
        "Образец персонажа {i} — добавьте во Flow как Ingredients.",
        "Character reference {i} — add it in Flow as an Ingredient.",
    ),
    "n_flow_scene": (
        "<b>Sahna {n}/{total}</b> · {dur} s\n<code>{prompt}</code>",
        "<b>Сцена {n}/{total}</b> · {dur} с\n<code>{prompt}</code>",
        "<b>Scene {n}/{total}</b> · {dur} s\n<code>{prompt}</code>",
    ),
    "n_flow_got": (
        "✅ {n}-sahna qabul qilindi ({have}/{total}). Keyingisi: {next}-sahna.",
        "✅ Сцена {n} принята ({have}/{total}). Следующая: сцена {next}.",
        "✅ Scene {n} received ({have}/{total}). Next: scene {next}.",
    ),
    "n_flow_done": (
        "✅ Hamma {total} ta klip keldi — video tayyorlanmoqda. Tayyor bo'lgach tasdiqlash uchun yuboraman.",
        "✅ Все {total} клипа(ов) получены — собираю видео. Пришлю на одобрение, когда будет готово.",
        "✅ All {total} clips received — building the video. I'll send it for approval when it's ready.",
    ),
    "n_flow_toobig": (
        "Fayl 20 MB dan katta — Telegram bot uni qabul qilmaydi. Panelda yuklang.",
        "Файл больше 20 МБ — бот Telegram его не принимает. Загрузите в панели.",
        "The file is over 20 MB — Telegram bots can't receive it. Upload it in the panel.",
    ),
    "n_flow_noslot": (
        "Bu klip qaysi videoga tegishli ekanini topa olmadim. Uni sahna xabariga javob (reply) qilib yuboring.",
        "Не понял, к какому видео относится клип. Отправьте его ответом (reply) на сообщение сцены.",
        "I couldn't tell which video this clip belongs to. Send it as a reply to the scene message.",
    ),
    "n_flow_timeout": (
        "⌛ {name}: Flow kliplari vaqtida kelmadi ({when}) — video o'tkazildi.",
        "⌛ {name}: клипы Flow не пришли вовремя ({when}) — видео пропущено.",
        "⌛ {name}: Flow clips did not arrive in time ({when}) — video skipped.",
    ),
    "n_dna_ready": (
        "🧬 <b>{name}</b>: kanalni o'rganib chiqdim.\n{summary}\n\nSozlamalar moslandi: tasvir — {mode}, hikoya ovozi — {voice}. Panelda o'zgartirishingiz mumkin.",
        "🧬 <b>{name}</b>: я изучил канал.\n{summary}\n\nНастройки подстроены: визуал — {mode}, закадровый голос — {voice}. Можно изменить в панели.",
        "🧬 <b>{name}</b>: I studied the channel.\n{summary}\n\nSettings adjusted: visuals — {mode}, narration — {voice}. You can change them in the panel.",
    ),
    "n_ask_character": (
        "🎭 <b>{name}</b>: qahramonni aniq takrorlashim uchun ikki narsa kerak:\n"
        "1) Qahramonning <b>rasmini</b> yuboring (old tomondan, yaxshi sifatli; 3 tagacha). Yubormasangiz, videolaringizdan olingan kadrlar ishlatiladi.\n"
        "2) Qahramon <b>ovozini</b> bir jumlada yozing (masalan: «yumshoq, quvnoq yosh ayol ovozi, inglizcha»). Gapirmasa — «gapirmaydi» deb yozing.",
        "🎭 <b>{name}</b>: чтобы точно повторять персонажа, нужно два ответа:\n"
        "1) Пришлите <b>изображение</b> персонажа (анфас, хорошего качества; до 3). Если не пришлёте — возьму кадры из ваших видео.\n"
        "2) Опишите <b>голос</b> персонажа одной фразой (например: «мягкий весёлый молодой женский голос, английский»). Если не говорит — напишите «не говорит».",
        "🎭 <b>{name}</b>: to reproduce the character exactly I need two answers:\n"
        "1) Send the character's <b>image</b> (front-facing, good quality; up to 3). Otherwise I'll use frames from your videos.\n"
        "2) Describe the character's <b>voice</b> in one sentence (e.g. “soft cheerful young female voice, English”). If silent, write “silent”.",
    ),
    "n_ref_saved": (
        "✅ Qahramon rasmi {n} saqlandi. Yana yuborishingiz yoki ovozini yozishingiz mumkin.",
        "✅ Изображение персонажа {n} сохранено. Можете прислать ещё или описать голос.",
        "✅ Character image {n} saved. Send more or describe the voice.",
    ),
    "n_voice_saved": (
        "✅ Qahramon ovozi saqlandi: «{voice}».",
        "✅ Голос персонажа сохранён: «{voice}».",
        "✅ Character voice saved: “{voice}”.",
    ),
    "n_late": (
        "⏰ {name}: video vaqtida tayyor bo'lmadi ({when}), o'tkazildi.",
        "⏰ {name}: видео не успело к сроку ({when}), пропущено.",
        "⏰ {name}: video was not ready in time ({when}), skipped.",
    ),
    "n_fallback_auto": (
        "⌛ {name}: javob bo'lmadi — video avtomatik tasdiqlandi ({when}).",
        "⌛ {name}: ответа не было — видео одобрено автоматически ({when}).",
        "⌛ {name}: no answer — video approved automatically ({when}).",
    ),
    "n_fallback_skip": (
        "⌛ {name}: javob bo'lmadi — video o'tkazildi ({when}).",
        "⌛ {name}: ответа не было — видео пропущено ({when}).",
        "⌛ {name}: no answer — video skipped ({when}).",
    ),
    "n_low_views": (
        "📉 <b>{title}</b>: {views} ko'rish — odatdagidan ({med}) 2 baravar kam. Hook va muqovani tekshiring.",
        "📉 <b>{title}</b>: {views} просмотров — вдвое меньше обычного ({med}). Проверьте хук и обложку.",
        "📉 <b>{title}</b>: {views} views — half your usual ({med}). Check the hook and thumbnail.",
    ),
    "n_high_views": (
        "🚀 <b>{title}</b>: {views} ko'rish — odatdagidan {x}× ko'p! Shu mavzuni davom ettiring.",
        "🚀 <b>{title}</b>: {views} просмотров — в {x}× больше обычного! Продолжайте эту тему.",
        "🚀 <b>{title}</b>: {views} views — {x}× your usual! Keep going with this topic.",
    ),
    "sect_lang_voice": ("Til va ovoz", "Язык и голос", "Language & voice"),
    "video_language": ("Video tili", "Язык видео", "Video language"),
    "video_language_hint": (
        "Ssenariy, ovoz, subtitr, sarlavha va teglar shu tilda bo'ladi",
        "Сценарий, озвучка, субтитры, заголовок и теги будут на этом языке",
        "Script, voice, captions, title and tags will be in this language",
    ),
    "voice": ("Ovoz", "Голос", "Voice"),
    "voice_rate": ("Gapirish tezligi", "Скорость речи", "Speaking speed"),
    "rate_slow": ("Sekin", "Медленно", "Slow"),
    "rate_normal": ("Odatiy", "Обычно", "Normal"),
    "rate_fast": ("Tez", "Быстро", "Fast"),
    "rate_vfast": ("Juda tez", "Очень быстро", "Very fast"),
    "voice_preview": ("Eshitib ko'rish", "Прослушать", "Preview"),
    "sect_editor": ("Montaj", "Монтаж", "Editing"),
    "editor": ("Montaj dasturi", "Программа монтажа", "Editor"),
    "editor_builtin": (
        "Ichki montaj (tez, barqaror)",
        "Встроенный монтаж (быстро, стабильно)",
        "Built-in (fast, stable)",
    ),
    "editor_montaj": (
        "Montaj Pro (uslubli subtitr, kamera, rang)",
        "Montaj Pro (стильные субтитры, камера, цвет)",
        "Montaj Pro (styled captions, camera, colour)",
    ),
    "editor_unavailable": (
        "Montaj Pro bu serverda o'rnatilmagan — ichki montaj ishlatiladi.",
        "Montaj Pro не установлен на этом сервере — используется встроенный монтаж.",
        "Montaj Pro is not installed on this server — the built-in editor is used.",
    ),
    "editor_motion_warn": (
        "Kod sahnalarida Montaj Pro kamerani biroz yaqinlashtiradi — chetdagi kod qisman kesilishi mumkin. Haqiqiy kadrlar (Veo, rasmlar) uchun eng yaxshi.",
        "На сценах с кодом Montaj Pro слегка приближает камеру — край кода может обрезаться. Лучше всего для реальных кадров (Veo, изображения).",
        "On code scenes Montaj Pro gently zooms the camera — code at the edges may be cropped. Best for real footage (Veo, images).",
    ),
    "editor_fallback": (
        "Montaj Pro xato bersa, video avtomatik ichki montaj bilan tayyorlanadi.",
        "Если Montaj Pro даст сбой, видео автоматически соберётся встроенным монтажом.",
        "If Montaj Pro fails, the video is automatically made with the built-in editor.",
    ),
    "m_subs": ("Subtitr uslubi", "Стиль субтитров", "Caption style"),
    "m_pack": ("Montaj uslubi", "Стиль монтажа", "Edit style"),
    "m_look": ("Rang", "Цвет", "Colour look"),
    "m_trans": ("O'tishlar", "Переходы", "Transitions"),
    "m_progress": ("Progress chiziq", "Полоса прогресса", "Progress bar"),
    "m_accent": ("Urg'u rangi", "Цвет акцента", "Accent colour"),
    "m_hook": ("Boshida katta sarlavha", "Большой заголовок в начале", "Big headline at the start"),
    "m_cta": ("Oxirida chaqiruv (CTA)", "Призыв в конце (CTA)", "Call to action at the end"),
    "m_cta_ph": ("Masalan: Obuna bo'ling!", "Например: Подпишитесь!", "e.g. Subscribe!"),
    "opt_auto": ("Avto", "Авто", "Auto"),
    "opt_none": ("Yo'q", "Нет", "None"),
    "opt_top": ("Tepada", "Сверху", "Top"),
    "opt_bottom": ("Pastda", "Снизу", "Bottom"),
    "sect_seo": ("YouTube SEO", "YouTube SEO", "YouTube SEO"),
    "seo_languages": (
        "Qo'shimcha tillar (tarjima)",
        "Дополнительные языки (перевод)",
        "Extra languages (translation)",
    ),
    "seo_languages_hint": (
        "Sarlavha va tavsif shu tillarga ham tarjima qilinadi. Video boshqa tilli qidiruvda ham chiqadi.",
        "Заголовок и описание переводятся на эти языки — видео находят и в поиске на других языках.",
        "Title and description are translated into these languages so the video shows up in their searches.",
    ),
    "category": ("YouTube kategoriya", "Категория YouTube", "YouTube category"),
    "cat_27": ("Ta'lim", "Образование", "Education"),
    "cat_28": ("Fan va texnologiya", "Наука и техника", "Science & Technology"),
    "cat_24": ("Ko'ngilochar", "Развлечения", "Entertainment"),
    "cat_22": ("Odamlar va bloglar", "Люди и блоги", "People & Blogs"),
    "cat_26": ("Uslub va maslahatlar", "Хобби и стиль", "Howto & Style"),
    "cat_1": ("Film va animatsiya", "Фильмы и анимация", "Film & Animation"),
    "cat_10": ("Musiqa", "Музыка", "Music"),
    "cat_20": ("O'yinlar", "Игры", "Gaming"),
    "seo_auto_note": (
        "Teglar YouTube qidiruvidagi haqiqiy so'rovlardan avtomatik tanlanadi.",
        "Теги подбираются автоматически из реальных запросов поиска YouTube.",
        "Tags are picked automatically from real YouTube search queries.",
    ),
    "visual_mode": ("Video turi", "Тип видео", "Video type"),
    "vm_motion": (
        "Animatsion kod va matn (bepul)",
        "Анимация кода и текста (бесплатно)",
        "Animated code & text (free)",
    ),
    "vm_veo": ("AI video — Veo (pullik)", "AI-видео — Veo (платно)", "AI video — Veo (paid)"),
    "vm_image": ("Rasmlar (bepul)", "Картинки (бесплатно)", "Images (free)"),
    "vm_flow": (
        "Google Flow — kliplarni o'zingiz yaratasiz (bepul)",
        "Google Flow — клипы делаете вы (бесплатно)",
        "Google Flow — you make the clips (free)",
    ),
    "vm_veo_hint": (
        "Byudjet ruxsat bermasa (oylik limit 0), avtomatik Google Flow rejimiga o'tadi.",
        "Если бюджет не позволяет (лимит 0), автоматически переходит в режим Google Flow.",
        "If the budget doesn't allow it (cap 0), it switches to Google Flow automatically.",
    ),
    "voiceover_on": ("Hikoya ovozi (diktor)", "Закадровый голос", "Narration (voice-over)"),
    "captions_on": ("Ekrandagi subtitr", "Субтитры на экране", "On-screen captions"),
    "scene_plan": (
        "Short ritmi (sahna soniyalari)",
        "Ритм Shorts (секунды сцен)",
        "Short rhythm (scene seconds)",
    ),
    "scene_plan_hint": (
        "Masalan 4,4,5,5,5,7 — 1-sahna hook (eng qisqa), oxirgisi natija. Bo'sh — agent o'zi tanlaydi.",
        "Например 4,4,5,5,5,7 — 1-я сцена хук (самая короткая), последняя — результат. Пусто — агент решает сам.",
        "e.g. 4,4,5,5,5,7 — scene 1 is the hook (shortest), the last one is the payoff. Empty — the agent decides.",
    ),
    "char_voice": ("Qahramon ovozi", "Голос персонажа", "Character voice"),
    "char_voice_ph": (
        "Masalan: yumshoq, quvnoq yosh ayol ovozi, inglizcha",
        "Например: мягкий весёлый женский голос, английский",
        "e.g. soft cheerful young female voice, English",
    ),
    "char_refs": ("Qahramon rasmlari", "Изображения персонажа", "Character images"),
    "char_refs_add": ("Rasm yuklash", "Загрузить изображение", "Upload image"),
    "char_refs_hint": (
        "Old tomondan, yaxshi sifatli rasm (3 tagacha). Birinchi yuklangan rasm avtomatik kadrlarni almashtiradi.",
        "Анфас, хорошего качества (до 3). Первое загруженное изображение заменит автоматические кадры.",
        "Front-facing, good quality (up to 3). The first upload replaces the auto-picked frames.",
    ),
    "veo_cost": (
        "Avtomatik Veo: 1 ta Short ≈ ${c} (oylik limit va billing kerak).",
        "Автоматический Veo: 1 Short ≈ ${c} (нужны месячный лимит и биллинг).",
        "Automatic Veo: one Short ≈ ${c} (needs a monthly cap and billing).",
    ),
    "dna_title": ("Kanal DNK", "ДНК канала", "Channel DNA"),
    "dna_none": (
        "Kanal hali o'rganilmagan. Agent videolaringizni ko'rib, qahramon, uslub, ovoz va formatni o'rganadi.",
        "Канал ещё не изучен. Агент посмотрит ваши видео и изучит персонажа, стиль, звук и формат.",
        "The channel hasn't been studied yet. The agent watches your videos and learns the character, style, sound and format.",
    ),
    "dna_run": ("Kanalni o'rganish", "Изучить канал", "Study the channel"),
    "dna_rerun": ("Qayta o'rganish", "Изучить заново", "Re-study"),
    "dna_running": ("O'rganilmoqda… (2–4 daqiqa)", "Изучаю… (2–4 минуты)", "Studying… (2–4 minutes)"),
    "dna_character": ("Qahramon", "Персонаж", "Character"),
    "dna_style": ("Uslub", "Стиль", "Style"),
    "dna_audio": ("Ovoz", "Звук", "Sound"),
    "dna_narr_yes": ("diktor ovozi bor", "есть закадровый голос", "has narration"),
    "dna_narr_no": ("diktor yo'q", "без закадрового голоса", "no narration"),
    "dna_when": ("O'rganilgan: {d}", "Изучено: {d}", "Studied: {d}"),
    "flow_title": ("Google Flow kliplari", "Клипы Google Flow", "Google Flow clips"),
    "flow_hint": (
        "Har bir prompt bilan Flow'da klip yarating (qahramon rasmlarini Ingredients sifatida qo'shing), keyin shu yerga yuklang yoki Telegram'da sahna xabariga javob qilib yuboring.",
        "Сделайте клип во Flow по каждому промпту (добавьте изображения персонажа как Ingredients), затем загрузите сюда или ответьте на сообщение сцены в Telegram.",
        "Make a clip in Flow for each prompt (add the character images as Ingredients), then upload it here or reply to the scene message in Telegram.",
    ),
    "flow_scene": ("Sahna {n} · {d} s", "Сцена {n} · {d} с", "Scene {n} · {d} s"),
    "flow_copy": ("Nusxalash", "Копировать", "Copy"),
    "flow_copied": ("Nusxalandi", "Скопировано", "Copied"),
    "flow_upload": ("Klip yuklash", "Загрузить клип", "Upload clip"),
    "flow_replace": ("Almashtirish", "Заменить", "Replace"),
    "flow_have": ("Klip bor", "Клип есть", "Clip received"),
    "flow_refs": ("Qahramon namunalari", "Образцы персонажа", "Character references"),
    "short_len": ("Short uzunligi, soniya", "Длина Short, сек", "Short length, s"),
    "long_len": ("Long uzunligi, soniya", "Длина Long, сек", "Long length, s"),
    "competitors": (
        "Raqobatchilar (@handle, vergul bilan)",
        "Конкуренты (@handle через запятую)",
        "Competitors (@handle, comma separated)",
    ),
    "cap": (
        "Oylik limit, $ (0 = pullik yopiq)",
        "Лимит в месяц, $ (0 = платное выкл.)",
        "Monthly cap, $ (0 = paid off)",
    ),
    "danger": ("Kanalni boshqarish", "Управление каналом", "Channel controls"),
    "pause_channel": ("Pauza qilish", "Поставить на паузу", "Pause"),
    "pause_hint": (
        "Yangi videolar tayyorlanmaydi va yuklanmaydi",
        "Новые видео не готовятся и не загружаются",
        "No new videos are produced or uploaded",
    ),
    "resume_channel": ("Davom ettirish", "Возобновить", "Resume"),
    "reconnect": ("Qayta ulash", "Переподключить", "Reconnect"),
    "delete": ("O'chirish", "Удалить", "Remove"),
    "delete_channel": ("Kanalni o'chirish", "Удалить канал", "Remove channel"),
    "delete_hint": (
        "Faqat bu platformadan o'chadi. YouTube'dagi kanal va videolarga tegilmaydi.",
        "Удаляется только из платформы. Канал и видео на YouTube не трогаются.",
        "Removed from this platform only. Your YouTube channel and videos are untouched.",
    ),
    "delete_confirm": (
        "{name} kanalini o'chirasizmi? Navbatdagi videolar ham o'chadi.",
        "Удалить канал {name}? Видео в очереди тоже удалятся.",
        "Remove {name}? Queued videos are removed too.",
    ),
    "paused_toast": ("Pauzaga qo'yildi", "На паузе", "Paused"),
    "resumed_toast": ("Davom etyapti", "Возобновлено", "Resumed"),
    "deleted_toast": ("O'chirildi", "Удалено", "Removed"),
    "add_title": ("YouTube kanalini ulash", "Подключение YouTube-канала", "Connect a YouTube channel"),
    "add_s1": (
        "Kanal qaysi Google akkauntda bo'lsa, o'sha email'ni yozing.",
        "Укажите email Google-аккаунта, где находится канал.",
        "Enter the email of the Google account that owns the channel.",
    ),
    "add_s2": (
        "Google sahifasida akkauntni tanlang va barcha ruxsatlarga belgi qo'ying.",
        "На странице Google выберите аккаунт и отметьте все разрешения.",
        "On the Google page pick the account and tick every permission.",
    ),
    "add_s3": (
        '"Google hasn\'t verified this app" chiqsa: Advanced → Continue. Bu xavfsiz — ilova hali Google tekshiruvida.',
        "Если видите «Google hasn't verified this app»: Advanced → Continue. Это безопасно — приложение на проверке Google.",
        "If you see “Google hasn't verified this app”: Advanced → Continue. It's safe — the app is in Google review.",
    ),
    "add_email": ("Google email", "Email Google", "Google email"),
    "add_google": ("Google bilan ulash", "Подключить через Google", "Connect with Google"),
    "add_paste": (
        'Telefonda "sahifa ochilmadi" desa — manzil qatoridagi havolani shu yerga qo\'ying',
        "Если на телефоне «страница не открывается» — вставьте сюда ссылку из адресной строки",
        "If your phone says the page can't open — paste the address-bar link here",
    ),
    "add_finish": ("Ulashni yakunlash", "Завершить подключение", "Finish connecting"),
    "add_done": ("{title} ulandi", "{title} подключён", "{title} connected"),
    "testing_note": (
        "Ilova sinov rejimida: email'ingiz admin tomonidan Google'ga qo'shilishi kerak. So'rov yuborildi — tayyor bo'lganda xabar olasiz.",
        "Приложение в тестовом режиме: администратор должен добавить ваш email в Google. Запрос отправлен — мы сообщим.",
        "The app is in testing mode: an admin must add your email in Google. Request sent — we'll notify you.",
    ),
    "access_denied_help": (
        "Google kirishni rad etdi. Sabab: email Test users ro'yxatida yo'q. Admin qo'shgandan keyin qayta urining.",
        "Google отказал в доступе: email нет в списке Test users. Повторите после того, как админ добавит.",
        "Google denied access: the email is not in Test users. Retry after the admin adds it.",
    ),
    "channel_taken": (
        "Bu kanal boshqa foydalanuvchiga ulangan",
        "Этот канал подключён другим пользователем",
        "This channel belongs to another user",
    ),
    "plan_no_veo": (
        "AI video (Veo) tarifingizga kirmaydi",
        "AI-видео (Veo) не входит в ваш тариф",
        "AI video (Veo) is not in your plan",
    ),
    "already_running": ("Bu ish allaqachon bajarilmoqda", "Уже выполняется", "Already running"),
    "not_found": ("Topilmadi", "Не найдено", "Not found"),
    "request_access": ("Ruxsat so'rash", "Запросить доступ", "Request access"),
    "oauth_mode": ("Google ilova rejimi", "Режим Google-приложения", "Google app mode"),
    "oauth_testing": (
        "Testing (email qo'lda qo'shiladi)",
        "Testing (email добавляется вручную)",
        "Testing (emails added manually)",
    ),
    "oauth_production": (
        "Production (tekshiruvdan o'tgan)",
        "Production (прошло проверку)",
        "Production (verified)",
    ),
    "overview": ("Umumiy ko'rinish", "Обзор", "Overview"),
    "role": ("Rol", "Роль", "Role"),
    "status": ("Holat", "Статус", "Status"),
    "note": ("Izoh", "Заметка", "Note"),
    "joined": ("Qo'shilgan", "Регистрация", "Joined"),
    "last_seen": ("Oxirgi faollik", "Был(а) в сети", "Last seen"),
    "plan_active": ("Sotuvda", "В продаже", "On sale"),
    "seg_all": ("Hammaga", "Всем", "Everyone"),
    "owner": ("Egasi", "Владелец", "Owner"),
    "this_month": ("bu oy", "в этом месяце", "this month"),
    "limit_channels": (
        "Tarifingizda kanal limiti tugadi",
        "Лимит каналов по тарифу исчерпан",
        "Your plan's channel limit is reached",
    ),
    "pending_title": (
        "So'rovingiz ko'rib chiqilmoqda",
        "Заявка на рассмотрении",
        "Your request is under review",
    ),
    "pending_text": (
        "Admin tasdiqlagach Telegram orqali xabar olasiz.",
        "После одобрения вы получите сообщение в Telegram.",
        "You'll get a Telegram message once an admin approves you.",
    ),
    "blocked_title": ("Kirish yopilgan", "Доступ закрыт", "Access closed"),
    "blocked_text": (
        "Savollar bo'lsa, qo'llab-quvvatlashga yozing.",
        "Если есть вопросы, напишите в поддержку.",
        "Contact support if you have questions.",
    ),
    "no_access": (
        "Panelni Telegram bot orqali oching",
        "Откройте панель через Telegram-бота",
        "Open the panel from the Telegram bot",
    ),
    "language": ("Til", "Язык", "Language"),
    "plan": ("Tarif", "Тариф", "Plan"),
    "plan_limits": (
        "{c} kanal · oyiga {v} video",
        "{c} канал(а) · {v} видео в месяц",
        "{c} channels · {v} videos/month",
    ),
    "videos_used": (
        "Bu oy: {n} / {m} video",
        "В этом месяце: {n} / {m} видео",
        "This month: {n} / {m} videos",
    ),
    "contact_email": (
        "Aloqa email (sayt va maxfiylik siyosati)",
        "Email для связи (сайт и политика)",
        "Contact email (site and privacy policy)",
    ),
    "contact_email_hint": (
        "Google verification uchun majburiy: Privacy Policy sahifasida ko'rsatiladi.",
        "Обязательно для верификации Google: показывается в политике конфиденциальности.",
        "Required for Google verification: shown on the Privacy Policy page.",
    ),
    "admin_stats": ("Statistika", "Статистика", "Statistics"),
    "st_quota_today": ("YouTube kvota bugun", "Квота YouTube сегодня", "YouTube quota today"),
    "st_quota_hint": (
        "{left} ta yuklash qoldi · {h} soatdan keyin yangilanadi",
        "Осталось загрузок: {left} · обновится через {h} ч",
        "{left} uploads left · resets in {h} h",
    ),
    "st_uploads_month": ("Bu oy yuklandi", "Загружено за месяц", "Uploaded this month"),
    "st_spend_month": ("Bu oy sarf", "Расходы за месяц", "Spend this month"),
    "st_in_queue": ("Navbatda", "В очереди", "In queue"),
    "st_quota_chart": (
        "Kunlik YouTube kvota (14 kun)",
        "Квота YouTube по дням (14 дней)",
        "Daily YouTube quota (14 days)",
    ),
    "st_quota_sub": (
        "Birlik/kun · chegara 10 000 · 1 video ≈ 1 650",
        "Единиц в день · лимит 10 000 · 1 видео ≈ 1 650",
        "Units per day · limit 10,000 · 1 video ≈ 1,650",
    ),
    "st_uploads_chart": (
        "Yuklangan videolar (14 kun)",
        "Загруженные видео (14 дней)",
        "Videos uploaded (14 days)",
    ),
    "st_limit": ("Chegara", "Лимит", "Limit"),
    "st_units": ("birlik", "ед.", "units"),
    "st_videos": ("video", "видео", "videos"),
    "st_table": ("Jadval ko'rinishi", "Таблица", "Table view"),
    "st_chart": ("Grafik", "График", "Chart"),
    "st_day": ("Kun", "День", "Day"),
    "st_by_channel": ("Kanallar bo'yicha (bu oy)", "По каналам (за месяц)", "By channel (this month)"),
    "st_spend_by": ("Sarf xizmatlar bo'yicha", "Расходы по сервисам", "Spend by service"),
    "st_no_spend": (
        "Pullik xizmatlar ishlatilmagan — hammasi bepul rejimda.",
        "Платные сервисы не использовались — всё в бесплатном режиме.",
        "No paid services used — everything runs in free mode.",
    ),
    "st_warn_quota": (
        "Kvota tugashiga yaqin: bugun yangi yuklashlar rad etilishi mumkin.",
        "Квота почти исчерпана: новые загрузки сегодня могут быть отклонены.",
        "Quota nearly used up: new uploads may be refused today.",
    ),
    "st_col_queue": ("Navbat", "Очередь", "Queue"),
    "st_col_review": ("Tasdiq", "Проверка", "Review"),
    "st_col_up": ("Yuklandi", "Загружено", "Uploaded"),
    "st_col_fail": ("Xato", "Ошибки", "Failed"),
    "admin_users": ("Foydalanuvchilar", "Пользователи", "Users"),
    "admin_plans": ("Tariflar", "Тарифы", "Plans"),
    "admin_texts": ("Matnlar va tillar", "Тексты и языки", "Texts & languages"),
    "admin_settings": ("Platforma", "Платформа", "Platform"),
    "admin_broadcast": ("Xabar yuborish", "Рассылка", "Broadcast"),
    "search": ("Qidirish", "Поиск", "Search"),
    "all": ("Hammasi", "Все", "All"),
    "u_pending": ("Kutilmoqda", "Ожидают", "Pending"),
    "u_active": ("Faol", "Активные", "Active"),
    "u_blocked": ("Bloklangan", "Заблокированы", "Blocked"),
    "activate": ("Faollashtirish", "Активировать", "Activate"),
    "block": ("Bloklash", "Заблокировать", "Block"),
    "make_admin": ("Admin qilish", "Сделать админом", "Make admin"),
    "make_client": ("Mijoz qilish", "Сделать клиентом", "Make client"),
    "reg_mode": ("Ro'yxatdan o'tish", "Регистрация", "Registration"),
    "reg_auto": ("Avtomatik faollashtirish", "Активировать сразу", "Activate automatically"),
    "reg_approval": ("Admin tasdiqlaydi", "Одобряет админ", "Admin approves"),
    "default_plan": ("Yangi foydalanuvchi tarifi", "Тариф новых пользователей", "Default plan for new users"),
    "support_contact": ("Qo'llab-quvvatlash (@username)", "Поддержка (@username)", "Support (@username)"),
    "bc_text": ("Xabar matni", "Текст сообщения", "Message"),
    "bc_segment": ("Kimga", "Кому", "To"),
    "bc_send": ("Yuborish", "Отправить", "Send"),
    "bc_sent": ("{n} ta foydalanuvchiga yuborildi", "Отправлено {n} пользователям", "Sent to {n} users"),
    "add_language": ("Til qo'shish", "Добавить язык", "Add language"),
    "lang_code": ("Kod (masalan kk)", "Код (например kk)", "Code (e.g. kk)"),
    "lang_name": ("Nomi", "Название", "Name"),
    "missing": ("tarjima yo'q", "нет перевода", "missing"),
    "price": ("Narx", "Цена", "Price"),
    "max_channels": ("Kanallar", "Каналы", "Channels"),
    "max_videos": ("Video/oy", "Видео/мес", "Videos/mo"),
    "allow_veo": ("Veo ruxsat", "Veo разрешён", "Veo allowed"),
    "users_count": ("{n} foydalanuvchi", "{n} пользователей", "{n} users"),
    "guide": ("Qo'llanma", "Инструкция", "Guide"),
    # bot
    "bot_choose_lang": ("Tilni tanlang", "Выберите язык", "Choose your language"),
    "bot_welcome": (
        "Salom, {name}! Men {app} — YouTube kanalingiz uchun AI prodyuserman: tahlil qilaman, video tayyorlayman va joylayman.",
        "Привет, {name}! Я {app} — AI-продюсер для вашего YouTube: анализирую, готовлю и публикую видео.",
        "Hi {name}! I'm {app} — an AI producer for your YouTube: I analyse, produce and publish videos.",
    ),
    "bot_open_panel": ("Panelni ochish", "Открыть панель", "Open panel"),
    "bot_pending": (
        "So'rovingiz adminga yuborildi. Tasdiqlangach xabar beraman.",
        "Заявка отправлена админу. Сообщу после одобрения.",
        "Your request was sent to the admin. I'll message you once approved.",
    ),
    "bot_activated": (
        "✅ Hisobingiz faollashtirildi! Panelni oching va kanalingizni ulang.",
        "✅ Аккаунт активирован! Откройте панель и подключите канал.",
        "✅ Your account is active! Open the panel and connect your channel.",
    ),
    "bot_blocked": ("Hisobingiz bloklangan.", "Ваш аккаунт заблокирован.", "Your account is blocked."),
    "bot_new_user": (
        "🆕 Yangi foydalanuvchi: {name} {username} (id {id})",
        "🆕 Новый пользователь: {name} {username} (id {id})",
        "🆕 New user: {name} {username} (id {id})",
    ),
    "bot_testing_email": (
        "📧 {name} kanal ulamoqchi: {email}\nGoogle Cloud → Audience → Test users ga qo'shing.",
        "📧 {name} хочет подключить канал: {email}\nДобавьте в Google Cloud → Audience → Test users.",
        "📧 {name} wants to connect a channel: {email}\nAdd it in Google Cloud → Audience → Test users.",
    ),
    "bot_email_added": (
        "✅ Email Google'ga qo'shildi. Endi panelda \"Google bilan ulash\" ni bosing.",
        "✅ Email добавлен в Google. Теперь нажмите «Подключить через Google».",
        "✅ Your email was added in Google. Now tap “Connect with Google” in the panel.",
    ),
    "bot_lang_set": ("Til o'zgartirildi", "Язык изменён", "Language changed"),
}

BASE_LANGS = [
    {"code": "uz", "name": "O'zbekcha"},
    {"code": "ru", "name": "Русский"},
    {"code": "en", "name": "English"},
]


from factory.i18n_landing import LANDING  # noqa: E402

_D.update(LANDING)


def languages() -> list[dict[str, str]]:
    extra = json.loads(kv_get("languages_extra", "[]") or "[]")
    return BASE_LANGS + [x for x in extra if x["code"] not in {b["code"] for b in BASE_LANGS}]


def add_language(code: str, name: str) -> None:
    code = code.strip().lower()
    if not code.isalpha() or not 2 <= len(code) <= 5:
        raise ValueError("code")
    extra = [x for x in json.loads(kv_get("languages_extra", "[]") or "[]") if x["code"] != code]
    extra.append({"code": code, "name": name.strip() or code})
    kv_set("languages_extra", json.dumps(extra, ensure_ascii=False))


def _default(key: str, lang: str) -> str | None:
    row = _D.get(key)
    if not row:
        return None
    idx = {"uz": 0, "ru": 1, "en": 2}.get(lang)
    return row[idx] if idx is not None else None


def overrides(lang: str | None = None) -> dict[tuple[str, str], str]:
    with session() as s:
        stmt = select(Translation)
        if lang:
            stmt = stmt.where(Translation.lang == lang)
        return {(t.key, t.lang): t.text for t in s.exec(stmt) if t.text}


def bundle(lang: str) -> dict[str, str]:
    """All texts for a language: DB override → built-in → Uzbek fallback."""
    ov = overrides(lang)
    out = {}
    for k in _D:
        out[k] = ov.get((k, lang)) or _default(k, lang) or _default(k, "uz") or k
    return out


def t(key: str, lang: str = "uz", **fmt: Any) -> str:
    text = bundle(lang).get(key, key)
    try:
        return text.format(app=bundle(lang)["app_name"], **fmt)
    except (KeyError, IndexError, ValueError):
        return text


def table() -> dict[str, Any]:
    """For the admin editor: every key × language with default and override."""
    langs = [x["code"] for x in languages()]
    ov = overrides()
    rows = []
    for k in _D:
        rows.append(
            {
                "key": k,
                "values": {lang: ov.get((k, lang)) or _default(k, lang) or "" for lang in langs},
                "custom": {lang: (k, lang) in ov for lang in langs},
            }
        )
    return {"languages": languages(), "rows": rows}


def set_text(key: str, lang: str, text: str) -> None:
    if key not in _D:
        raise KeyError(key)
    with session() as s:
        row = s.get(Translation, (key, lang))
        if not text.strip() or text == _default(key, lang):
            if row:
                s.delete(row)
        else:
            row = row or Translation(key=key, lang=lang)
            row.text = text
            s.add(row)
        s.commit()
