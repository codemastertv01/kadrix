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
    "nav_studio": ("Montaj", "Монтаж", "Editing"),
    "nav_plan": ("Reja", "План", "Plan"),
    "nav_create": ("Yaratish", "Создать", "Create"),
    "offline_title": ("Server bilan aloqa yo'q", "Нет связи с сервером", "No connection to the server"),
    "offline_text": (
        "Server qayta ishga tushgan va manzil o'zgargan bo'lishi mumkin. Ilovani yoping va botdagi «📱 Panel» tugmasi orqali qayta oching.",
        "Сервер мог перезапуститься и сменить адрес. Закройте приложение и откройте его снова кнопкой «📱 Панель» в боте.",
        "The server may have restarted and changed its address. Close the app and reopen it with the bot's «📱 Panel» button.",
    ),
    "offline_retry": ("Qayta urinish", "Повторить", "Retry"),
    "nav_montage": ("AI Montaj", "AI монтаж", "AI Edit"),
    "cr_title": ("Kontent yaratish", "Создание контента", "Create content"),
    "cr_new": ("Yangi", "Новый", "New"),
    "cr_hint": (
        "Mavzuni yozing yoki radardagi talabdagi mavzulardan birini tanlang. AI g'oya, hook, ssenariy, sahnalar (rasm va video promptlari), title, description, teglar va muqova yozuvini tayyorlaydi. Keyin fabrika uni navbatdagi slotda o'zi ishlab chiqaradi.",
        "Напишите тему или выберите востребованную тему из радара. AI подготовит идею, хук, сценарий, сцены (промпты для картинок и видео), title, описание, теги и текст обложки. Затем фабрика сама произведёт ролик в ближайшем слоте.",
        "Write a topic or pick an in-demand one from the radar. AI prepares the idea, hook, script, scenes (image and video prompts), title, description, tags and thumbnail text. The factory then produces it in the next slot.",
    ),
    "cr_topic": ("Mavzu", "Тема", "Topic"),
    "cr_topic_ph": ("masalan: uyda bubble tea tayyorlash", "например: бабл ти дома", "e.g. homemade bubble tea"),
    "cr_format": ("Format", "Формат", "Format"),
    "cr_note": ("Qo'shimcha istaklar (ixtiyoriy)", "Пожелания (необязательно)", "Wishes (optional)"),
    "cr_note_ph": (
        "masalan: kulgili ohang, oxirida savol, qahramon ishtirok etsin",
        "например: весёлый тон, вопрос в конце, с персонажем",
        "e.g. funny tone, a question at the end, with the character",
    ),
    "cr_go": ("Kontent yaratish", "Создать контент", "Create content"),
    "cr_started": (
        "Boshlandi — 2–6 daqiqada tayyor bo'ladi",
        "Запущено — будет готово через 2–6 минут",
        "Started — ready in 2–6 minutes",
    ),
    "cr_need_topic": ("Mavzuni yozing", "Напишите тему", "Write a topic"),
    "cr_recent": ("Yaratilganlar", "Созданное", "Created"),
    "cr_failed": ("xato", "ошибка", "failed"),
    "cr_retry": ("Qayta urinish", "Повторить", "Retry"),
    "cr_scenes": ("sahna", "сцен", "scenes"),
    "nav_stats": ("Statistika", "Статистика", "Stats"),
    "plan_title": ("Kontent reja", "Контент-план", "Content plan"),
    "plan_topics": ("Mavzular", "Темы", "Topics"),
    "plan_queue": ("Navbat", "Очередь", "Queue"),
    "plan_queue_hint": (
        "Rejadagi videolar: har biriga bosib g'oya, ssenariy va tayyor paketni ko'ring.",
        "Запланированные видео: нажмите, чтобы увидеть идею, сценарий и готовый пакет.",
        "Planned videos: tap one to see its idea, script and ready package.",
    ),
    "stats_views": ("Ko'rishlar", "Просмотры", "Views"),
    "bot_panel_moved": (
        "🔄 Kadrix qayta ishga tushdi. Panel va Studio'ni shu tugmalar orqali oching (eski xabarlardagi tugmalar endi ishlamaydi).",
        "🔄 Kadrix перезапущен. Открывайте панель и Studio этими кнопками (кнопки в старых сообщениях больше не работают).",
        "🔄 Kadrix restarted. Open the panel and Studio with these buttons (buttons in older messages no longer work).",
    ),
    "oauth_wait": ("Google'da ruxsat kutilmoqda…", "Ждём разрешения в Google…", "Waiting for Google…"),
    "oauth_wait_sub": (
        "Ochilgan oynada akkauntni tanlang va ruxsat bering — panel o'zi yangilanadi.",
        "Выберите аккаунт в открывшемся окне и разрешите доступ — панель обновится сама.",
        "Pick the account in the opened window and allow access — the panel updates by itself.",
    ),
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
    "audit_last": ("Oxirgi audit", "Последний аудит", "Latest audit"),
    "audit_open": ("To'liq auditni ochish", "Открыть полный аудит", "Open full audit"),
    "audit_auto": (
        "Har kuni 08:00 da (Toshkent) avtomatik yangilanadi va Telegram'ga qisqa xulosa keladi.",
        "Обновляется автоматически каждый день в 08:00 (Ташкент), краткий итог приходит в Telegram.",
        "Refreshed automatically every day at 08:00 (Tashkent); a short summary goes to Telegram.",
    ),
    "audit_first": (
        "Hali audit yo'q. Birinchi auditni boshlang — keyin u har kuni o'zi yangilanadi.",
        "Аудита пока нет. Запустите первый — дальше он будет обновляться каждый день сам.",
        "No audit yet. Run the first one — after that it refreshes itself every day.",
    ),
    "audit_running": (
        "Audit tayyorlanmoqda… (1–3 daqiqa)",
        "Готовлю аудит… (1–3 минуты)",
        "Preparing the audit… (1–3 min)",
    ),
    "audit_failed": ("Audit tayyorlanmadi", "Аудит не получился", "Audit failed"),
    "download_md": ("Yuklab olish (.md)", "Скачать (.md)", "Download (.md)"),
    "rep_audits": ("Auditlar", "Аудиты", "Audits"),
    "rep_other": ("Hisobotlar va tahlillar", "Отчёты и анализы", "Reports and analyses"),
    "rep_audit": ("Kanal auditi", "Аудит канала", "Channel audit"),
    "rep_daily": ("Kunlik hisobot", "Ежедневный отчёт", "Daily report"),
    "rep_weekly": ("Haftalik hisobot", "Недельный отчёт", "Weekly report"),
    "rep_monthly": ("Oylik hisobot", "Месячный отчёт", "Monthly report"),
    "rep_yearly": ("Yillik hisobot", "Годовой отчёт", "Yearly report"),
    "rep_dna": ("Kanal DNK", "ДНК канала", "Channel DNA"),
    "rep_other_kind": ("Hisobot", "Отчёт", "Report"),
    "rep_views28": ("Ko'rish (28 kun)", "Просмотры (28 дн.)", "Views (28 d)"),
    "rep_subs": ("Obunachilar", "Подписчики", "Subscribers"),
    "rep_total": ("Jami", "Всего", "Total"),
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
        "✅ {n}-sahna qabul qilindi — <b>{have}/{total}</b>. Qolgan sahnalar: {missing}.",
        "✅ Сцена {n} принята — <b>{have}/{total}</b>. Осталось: {missing}.",
        "✅ Scene {n} received — <b>{have}/{total}</b>. Still needed: {missing}.",
    ),
    "n_flow_done": (
        "✅ Hamma {total} ta klip keldi — video tayyorlanmoqda. Tayyor bo'lgach tasdiqlash uchun yuboraman.",
        "✅ Все {total} клипа(ов) получены — собираю видео. Пришлю на одобрение, когда будет готово.",
        "✅ All {total} clips received — building the video. I'll send it for approval when it's ready.",
    ),
    "n_pack_hint": (
        "💡 Prompt yoqmasa: <b>🔄</b> bosing — kuchliroq versiya yozaman. Yoki sahna xabariga nima o'zgarishini "
        "yozib <b>reply</b> qiling (masalan: «kamera tepadan, yorug'lik iliqroq»). Rasm promptiga izoh — «rasm: …» "
        "bilan boshlang. 👍/👎 ni eslab qolaman. Kliplar nomida sahna raqami bo'lsa (3.mp4), o'zim joylayman.",
        "💡 Промпт не нравится: нажмите <b>🔄</b> — напишу сильнее. Или ответьте (<b>reply</b>) на сообщение "
        "сцены, что изменить (например: «камера сверху, свет теплее»). Для промпта картинки начните с "
        "«картинка: …». 👍/👎 запоминаю. Если в имени клипа есть номер сцены (3.mp4), разложу сам.",
        "💡 Don't like a prompt? Tap <b>🔄</b> and I'll write a stronger one. Or <b>reply</b> to the scene message "
        "with what to change (e.g. “top-down camera, warmer light”). For the image prompt start with “image: …”. "
        "I remember 👍/👎. Clips named with the scene number (3.mp4) are placed automatically.",
    ),
    "n_pack_brief": (
        "📋 <b>Video qanday bo'lishi kerak</b>\n🪝 <b>Hook:</b> {hook}\n🎞 <b>Ketma-ketlik:</b> {story}\n"
        "🎨 <b>Ko'rinish:</b> {look}\n🔊 <b>Ovoz:</b> {sound}\n🏁 <b>Yakun:</b> {ending}\n💡 <b>Nega ko'rishadi:</b> {why}",
        "📋 <b>Каким должно быть видео</b>\n🪝 <b>Хук:</b> {hook}\n🎞 <b>Сюжет:</b> {story}\n"
        "🎨 <b>Визуал:</b> {look}\n🔊 <b>Звук:</b> {sound}\n🏁 <b>Финал:</b> {ending}\n💡 <b>Почему досмотрят:</b> {why}",
        "📋 <b>What the video must be</b>\n🪝 <b>Hook:</b> {hook}\n🎞 <b>Story:</b> {story}\n"
        "🎨 <b>Look:</b> {look}\n🔊 <b>Sound:</b> {sound}\n🏁 <b>Ending:</b> {ending}\n💡 <b>Why they'll watch:</b> {why}",
    ),
    "n_pack_scene": (
        "<b>Sahna {n}/{total}</b> · {dur} s\n{action}\n🎬 <b>Video prompt</b> · v{vv}\n<code>{video}</code>\n\n"
        "🖼 <b>Rasm (start-kadr) prompt</b> · v{iv}\n<code>{image}</code>",
        "<b>Сцена {n}/{total}</b> · {dur} с\n{action}\n🎬 <b>Видео-промпт</b> · v{vv}\n<code>{video}</code>\n\n"
        "🖼 <b>Промпт картинки (стартовый кадр)</b> · v{iv}\n<code>{image}</code>",
        "<b>Scene {n}/{total}</b> · {dur} s\n{action}\n🎬 <b>Video prompt</b> · v{vv}\n<code>{video}</code>\n\n"
        "🖼 <b>Image (start frame) prompt</b> · v{iv}\n<code>{image}</code>",
    ),
    "n_pack_thumb": (
        "🖼 <b>Muqova (thumbnail) prompti</b> · v{v}\n<code>{prompt}</code>",
        "🖼 <b>Промпт обложки</b> · v{v}\n<code>{prompt}</code>",
        "🖼 <b>Thumbnail prompt</b> · v{v}\n<code>{prompt}</code>",
    ),
    "n_pack_failed": (
        "⚠️ Promptni qayta yoza olmadim, birozdan keyin yana urinib ko'ring.",
        "⚠️ Не удалось переписать промпт, попробуйте чуть позже.",
        "⚠️ Couldn't rewrite the prompt, please try again shortly.",
    ),
    "pack_working": (
        "⏳ Kuchliroq versiya yozilmoqda…",
        "⏳ Пишу более сильную версию…",
        "⏳ Writing a stronger version…",
    ),
    "pack_liked": ("👍 Eslab qoldim", "👍 Запомнил", "👍 Noted"),
    "pack_disliked": (
        "👎 Eslab qoldim — keyingilari boshqacha bo'ladi",
        "👎 Запомнил — дальше будет иначе",
        "👎 Noted — next ones will be different",
    ),
    "btn_revise": ("✏️ Tuzatish (yozing)", "✏️ Исправить (напишите)", "✏️ Revise (just write)"),
    "n_revise_ask": (
        "✏️ Nimani o'zgartiray? Oddiy yozing — masalan: <i>«yozuvlar chapdan kirsin»</i>, <i>«musiqa baland»</i>, "
        "<i>«2-sahnani boshiga qo'y»</i>, <i>«hook kuchsiz»</i>. Yoki tayyor tuzatishni bosing:",
        "✏️ Что изменить? Просто напишите — например: <i>«текст пусть выезжает слева»</i>, <i>«музыка громкая»</i>, "
        "<i>«сцену 2 в начало»</i>, <i>«хук слабый»</i>. Или нажмите готовую правку:",
        "✏️ What should change? Just write — e.g. <i>“captions slide in from the left”</i>, <i>“music too loud”</i>, "
        "<i>“scene 2 first”</i>, <i>“weak hook”</i>. Or tap a ready fix:",
    ),
    "n_revise_working": (
        "⏳ Tushundim: <i>{text}</i>\nFaqat o'zgargan qismlar qayta tayyorlanmoqda…",
        "⏳ Понял: <i>{text}</i>\nПеределываю только изменённые части…",
        "⏳ Got it: <i>{text}</i>\nRedoing only the parts that change…",
    ),
    "n_revise_done": (
        "✅ <b>Tuzatildi — nimalar o'zgardi:</b>\n{changes}\n\nYangi variant pastda 👇",
        "✅ <b>Исправлено — что изменилось:</b>\n{changes}\n\nНовый вариант ниже 👇",
        "✅ <b>Revised — what changed:</b>\n{changes}\n\nNew version below 👇",
    ),
    "n_revise_unclear": (
        "Aniq tushunmadim. Qaysi qismini o'zgartiray — yozuvlar, musiqa, hook yoki sahnalar tartibi?",
        "Не совсем понял. Что поменять — текст, музыку, хук или порядок сцен?",
        "I didn't quite get it. What should change — captions, music, hook or scene order?",
    ),
    "n_revise_failed": (
        "⚠️ Tuzatib bo'lmadi: <code>{error}</code>",
        "⚠️ Не удалось исправить: <code>{error}</code>",
        "⚠️ Couldn't revise: <code>{error}</code>",
    ),
    "rv_p_left": ("⬅️ Yozuvlar chapdan", "⬅️ Текст слева", "⬅️ Captions from left"),
    "rv_p_pop": ("💥 Yozuvlar sakrab", "💥 Текст с «попом»", "💥 Pop-in captions"),
    "rv_p_music_down": ("🔉 Musiqa pastroq", "🔉 Музыка тише", "🔉 Music quieter"),
    "rv_p_music_up": ("🔊 Musiqa balandroq", "🔊 Музыка громче", "🔊 Music louder"),
    "rv_p_hook": ("🪝 Natija boshida (hook)", "🪝 Результат в начале (хук)", "🪝 Payoff first (hook)"),
    "rv_p_nocap": ("🚫 Yozuvsiz", "🚫 Без субтитров", "🚫 No captions"),
    "rv_caption_anim": ("Yozuvlar kirishi: {v}", "Появление текста: {v}", "Caption entrance: {v}"),
    "rv_caption_pos": ("Yozuvlar joyi: {v}", "Положение текста: {v}", "Caption position: {v}"),
    "rv_caption_size": ("Yozuv o'lchami ×{v}", "Размер текста ×{v}", "Caption size ×{v}"),
    "rv_caption_color": ("Yozuv rangi: {v}", "Цвет текста: {v}", "Caption colour: {v}"),
    "rv_captions": ("Subtitrlar: {v}", "Субтитры: {v}", "Captions: {v}"),
    "rv_music_vol": ("Musiqa ovozi {v}", "Громкость музыки {v}", "Music volume {v}"),
    "rv_clip_vol": ("Kliplar ovozi {v}", "Звук клипов {v}", "Clip sound {v}"),
    "rv_voice_vol": ("Diktor ovozi {v}", "Голос диктора {v}", "Voiceover {v}"),
    "rv_reorder": ("Sahnalar tartibi: {v}", "Порядок сцен: {v}", "Scene order: {v}"),
    "rv_drop": ("{n}-sahna olib tashlandi", "Сцена {n} удалена", "Scene {n} removed"),
    "rv_trim": ("{n}-sahna {v} s ga qisqardi", "Сцена {n} сокращена до {v} с", "Scene {n} trimmed to {v} s"),
    "rv_voiceover": ("{n}-sahna matni: «{text}»", "Текст сцены {n}: «{text}»", "Scene {n} line: “{text}”"),
    "rv_cover_intro": ("Boshidagi muqova: {v}", "Обложка в начале: {v}", "Cover at start: {v}"),
    "rv_caption_anim_fade": ("yumshoq paydo bo'lish", "плавное появление", "soft fade"),
    "rv_caption_anim_pop": ("sakrab chiqish", "«поп»", "pop"),
    "rv_caption_anim_left": ("chapdan", "слева", "from the left"),
    "rv_caption_anim_right": ("o'ngdan", "справа", "from the right"),
    "rv_caption_anim_down": ("tepadan", "сверху", "from the top"),
    "rv_caption_anim_up": ("pastdan", "снизу", "from below"),
    "rv_caption_anim_none": ("animatsiyasiz", "без анимации", "no animation"),
    "rv_caption_pos_bottom": ("pastda", "внизу", "bottom"),
    "rv_caption_pos_middle": ("o'rtada", "по центру", "middle"),
    "rv_caption_pos_top": ("tepada", "вверху", "top"),
    "btn_intro_on": ("🖼 Muqova boshida ✅", "🖼 Обложка в начале ✅", "🖼 Cover at start ✅"),
    "btn_intro_off": ("🖼 Boshiga muqova qo'sh", "🖼 Добавить обложку в начало", "🖼 Add cover at start"),
    "btn_open_studio": ("🎬 Studio'da tahrirlash", "🎬 Редактировать в Studio", "🎬 Edit in Studio"),
    "intro_working": ("⏳ Video yangilanmoqda…", "⏳ Обновляю видео…", "⏳ Updating the video…"),
    "intro_locked": (
        "Video tasdiqlangan yoki yuklangan — endi o'zgartirib bo'lmaydi.",
        "Видео уже одобрено или загружено — изменить нельзя.",
        "The video is already approved or uploaded — it can't be changed now.",
    ),
    "n_studio_ready": (
        "🎬 <b>{title}</b> Studio'da ochildi: sahnalar ketma-ket, muqova va tayyor ovoz media bo'limida.",
        "🎬 <b>{title}</b> открыт в Studio: сцены по порядку, обложка и готовый звук в медиа.",
        "🎬 <b>{title}</b> is open in Studio: scenes in order, cover and finished sound in the media bin.",
    ),
    "btn_pv": ("🔄 Video kuchliroq", "🔄 Видео сильнее", "🔄 Stronger video"),
    "btn_pi": ("🔄 Rasm kuchliroq", "🔄 Картинка сильнее", "🔄 Stronger image"),
    "btn_pt": ("🔄 Muqova kuchliroq", "🔄 Обложка сильнее", "🔄 Stronger thumbnail"),
    "btn_like": ("👍", "👍", "👍"),
    "btn_dislike": ("👎", "👎", "👎"),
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
    "n_audit_ready": (
        "📊 <b>{name}</b>: bugungi audit tayyor — ball <b>{score}/100</b>{delta}.\n28 kun: {views} ko'rish · {subs} obunachi.\n\nAsosiy muammolar:\n{issues}",
        "📊 <b>{name}</b>: сегодняшний аудит готов — балл <b>{score}/100</b>{delta}.\n28 дней: {views} просмотров · {subs} подписчиков.\n\nГлавные проблемы:\n{issues}",
        "📊 <b>{name}</b>: today's audit is ready — score <b>{score}/100</b>{delta}.\n28 days: {views} views · {subs} subscribers.\n\nTop issues:\n{issues}",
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
    "n_radar_head": (
        "📡 <b>{name}</b> — hozir eng yaxshi mavzular ({at} UTC). 🔥 o'sayotgan · 💎 raqobat kam · ♻️ bizda isbotlangan · 🧪 sinov.\n"
        "«🎬 N» — mavzu keyingi rejalashtirilgan videoga biriktiriladi.",
        "📡 <b>{name}</b> — лучшие темы сейчас ({at} UTC). 🔥 растёт · 💎 мало конкуренции · ♻️ доказано у нас · 🧪 тест.\n"
        "«🎬 N» — тема назначается на следующее запланированное видео.",
        "📡 <b>{name}</b> — best topics now ({at} UTC). 🔥 growing · 💎 low competition · ♻️ proven here · 🧪 test.\n"
        "“🎬 N” puts the topic on the next planned video.",
    ),
    "n_radar_empty": (
        "📡 <b>{name}</b>: radar hali ishlamagan — «🔄 Yangilash»ni bosing (≈1–2 daqiqa).",
        "📡 <b>{name}</b>: радар ещё не запускался — нажмите «🔄 Обновить» (≈1–2 мин).",
        "📡 <b>{name}</b>: the radar hasn't run yet — tap “🔄 Refresh” (≈1–2 min).",
    ),
    "tab_radar": ("Radar", "Радар", "Radar"),
    "rd_title": ("Talab radari", "Радар спроса", "Demand radar"),
    "rd_hint": (
        "Odamlar YouTube va Google'da aynan nima yozayotganini, mavzu o'syaptimi, raqobat qanday va kanalingizga mosmi — "
        "bitta ball (0–100). Manbalar va yangilangan vaqt ko'rsatiladi; Google Trends'ning rasmiy API'si yo'q, ishlatilmaydi.",
        "Что люди реально набирают в YouTube и Google, растёт ли тема, какая конкуренция и подходит ли каналу — "
        "один балл (0–100). Показаны источники и время обновления; у Google Trends нет официального API, он не используется.",
        "What people actually type on YouTube and Google, whether the topic grows, how strong the competition is and "
        "whether it fits the channel — one score (0–100). Sources and update time are shown; Google Trends has no "
        "official API and is not used.",
    ),
    "rd_run": ("Radarni ishga tushirish", "Запустить радар", "Run the radar"),
    "rd_refresh": ("Yangilash", "Обновить", "Refresh"),
    "rd_running": (
        "Qidiruvlar yig'ilmoqda (≈1–2 daqiqa)…",
        "Собираю поисковые запросы (≈1–2 мин)…",
        "Collecting searches (≈1–2 min)…",
    ),
    "rd_updated": ("Yangilangan", "Обновлено", "Updated"),
    "rd_src_trends": ("Google Trends", "Google Trends", "Google Trends"),
    "rd_src_own": ("Kanal natijalari", "Результаты канала", "Channel results"),
    "rd_src_autocomplete": ("Qidiruv takliflari", "Подсказки поиска", "Search suggestions"),
    "rd_src_search": ("YouTube raqobati", "Конкуренция на YouTube", "YouTube competition"),
    "rd_src_off": ("rasmiy API yo'q, ishlatilmaydi", "нет официального API, не используется", "no official API, not used"),
    "rd_src_token": (
        "Google ulanishi eskirgan — Panel → kanal → Sozlamalar → «Qayta ulash»",
        "Подключение Google устарело — Панель → канал → Настройки → «Переподключить»",
        "Google connection expired — Panel → channel → Settings → “Reconnect”",
    ),
    "rd_growing": ("O'sayotgan", "Растёт", "Growing"),
    "rd_gap": ("Raqobat kam", "Мало конкуренции", "Low competition"),
    "rd_proven": ("Bizda isbotlangan", "Доказано у нас", "Proven here"),
    "rd_test": ("Sinov", "Тест", "Test"),
    "rd_exploit": ("Isbotlangan", "Проверенное", "Exploit"),
    "rd_adjacent": ("Qo'shni", "Соседнее", "Adjacent"),
    "rd_explore": ("Sinov", "Тест", "Explore"),
    "rd_mix": ("Mavzu strategiyasi", "Стратегия тем", "Topic strategy"),
    "rd_mix_hint": (
        "Slotlar shu ulushda taqsimlanadi: isbotlangan mavzular, kanal ichidagi qo'shni yangi kategoriya va kichik sinov.",
        "Слоты распределяются в этой пропорции: проверенные темы, соседняя новая категория внутри ниши и небольшой тест.",
        "Slots follow this mix: proven topics, a nearby new category within the niche, and small tests.",
    ),
    "rd_recent": ("oxirgi 20 tada:", "из последних 20:", "last 20:"),
    "rd_seeds": ("Qo'shimcha izlanadigan mavzular", "Доп. темы для поиска", "Extra topics to research"),
    "rd_seeds_ph": (
        "masalan: yapon taomlari, koreys taomlari",
        "например: японская кухня, корейская кухня",
        "e.g. japanese food, korean food",
    ),
    "rd_hours": (
        "Eng yaxshi chiqish soatlari (Toshkent)",
        "Лучшие часы публикации (Ташкент)",
        "Best publish hours (Tashkent)",
    ),
    "rd_hours_hint": (
        "Kanalingizdagi videolarning chiqish soati bo'yicha mediana ko'rishlar — «Jadval»da shu soatlarni qo'ying.",
        "Медиана просмотров по часу публикации ваших видео — поставьте эти часы в «Расписании».",
        "Median views by publish hour of your videos — use these hours in “Schedule”.",
    ),
    "rd_signals": ("Signallar", "Сигналы", "Signals"),
    "rd_own": ("bizda", "у нас", "ours"),
    "rd_make": ("Shu mavzuda video qil", "Сделать видео на эту тему", "Make a video on this"),
    "rd_map": ("Mavzu xaritasi", "Карта тем", "Topic map"),
    "rd_assigned": (
        "✅ Mavzu {when} dagi videoga biriktirildi",
        "✅ Тема назначена на видео {when}",
        "✅ Topic set for the video at {when}",
    ),
    "no_free_slot": (
        "Bo'sh rejalashtirilgan slot yo'q — «Jadval»da slot qo'shing.",
        "Нет свободного запланированного слота — добавьте в «Расписании».",
        "No free planned slot — add one in “Schedule”.",
    ),
    "chr_title": ("Personajlar", "Персонажи", "Characters"),
    "chr_add": ("Qo'shish", "Добавить", "Add"),
    "chr_hint": (
        "Har personaj: ism, rol, xarakter, gapirish uslubi, iboralari, tashqi ko'rinishi (inglizcha, promptga "
        "aynan qo'shiladi), 1–6 rasm (old, yon, butun bo'y) va ovoz. Sahnada kim bo'lsa — o'shaning ko'rinishi "
        "va rasmlari Veo/Flow'ga beriladi.",
        "Каждый персонаж: имя, роль, характер, манера речи, фразы, внешность (на английском, добавляется в "
        "промпт дословно), 1–6 фото (анфас, профиль, в полный рост) и голос. Кто в сцене — того внешность и "
        "фото уходят в Veo/Flow.",
        "Each character: name, role, personality, way of speaking, catch-phrases, look (English, added to "
        "prompts verbatim), 1–6 images (front, side, full body) and voice. Whoever is in a scene — their look "
        "and images go to Veo/Flow.",
    ),
    "chr_extract": (
        "Kanal videolaridan ajratib olish",
        "Извлечь из видео канала",
        "Extract from the channel's videos",
    ),
    "chr_none": ("Hali personaj yo'q.", "Персонажей пока нет.", "No characters yet."),
    "chr_draft": ("qoralama", "черновик", "draft"),
    "chr_approve": (
        "Tasdiqlash — videolarda ishlatilsin",
        "Утвердить — использовать в видео",
        "Approve — use in videos",
    ),
    "chr_name": ("Ism", "Имя", "Name"),
    "chr_role": (
        "Rol (masalan: oshpaz, hikoyachi)",
        "Роль (например: повар, рассказчик)",
        "Role (e.g. chef, narrator)",
    ),
    "chr_persona": ("Xarakter", "Характер", "Personality"),
    "chr_speech": ("Gapirish uslubi", "Манера речи", "Way of speaking"),
    "chr_phrases": (
        "Iboralari (har qatorda bittadan)",
        "Фразы (по одной в строке)",
        "Catch-phrases (one per line)",
    ),
    "chr_look": (
        "Tashqi ko'rinishi — inglizcha, aniq (yosh, soch, kiyim, rang…)",
        "Внешность — на английском, точно (возраст, волосы, одежда, цвета…)",
        "Look — English, precise (age, hair, clothes, colours…)",
    ),
    "chr_voice": (
        "Ovoz (tasvir: masalan, iliq past bariton)",
        "Голос (описание: тёплый низкий баритон)",
        "Voice (e.g. warm low baritone)",
    ),
    "chr_outfits": ("Kiyim to'plamlari (har qatorda)", "Наборы одежды (по строке)", "Outfits (one per line)"),
    "chr_img": ("Rasm", "Фото", "Image"),
    "chr_voice_up": ("Ovoz namunasi", "Образец голоса", "Voice sample"),
    "chr_voice_replace": ("Ovozni almashtirish", "Заменить голос", "Replace voice"),
    "chr_del_confirm": ("«{name}» o'chirilsinmi?", "Удалить «{name}»?", "Delete “{name}”?"),
    "chr_ex_running": (
        "Kanal videolari o'rganilmoqda (2–5 daqiqa) — tugagach qoralama karta paydo bo'ladi.",
        "Изучаю видео канала (2–5 мин) — потом появится черновик карточки.",
        "Studying the channel's videos (2–5 min) — a draft card will appear.",
    ),
    "chr_ex_none": (
        "Kanal videolarida takrorlanuvchi personaj topilmadi.",
        "В видео канала не найден постоянный персонаж.",
        "No recurring character found in the channel's videos.",
    ),
    "chr_ex_done": (
        "✅ Qoralama karta tayyor — tekshirib tasdiqlang.",
        "✅ Черновик готов — проверьте и утвердите.",
        "✅ Draft ready — check and approve.",
    ),
    "lib_btn": ("Videolarim va analitika", "Мои видео и аналитика", "My videos & analytics"),
    "lib_all": ("Hammasi", "Все", "All"),
    "lib_long": ("Uzun", "Длинные", "Long"),
    "lib_new": ("Yangi", "Новые", "Newest"),
    "lib_top": ("Ko'p ko'rilgan", "Популярные", "Most viewed"),
    "lib_open_app": ("Mini App'da ochish", "Открыть в Mini App", "Open in Mini App"),
    "lib_refresh": ("Yangilash", "Обновить", "Refresh"),
    "lib_back": ("Ro'yxat", "Список", "List"),
    "lib_loading": ("Analitika yuklanmoqda…", "Загружаю аналитику…", "Loading analytics…"),
    "n_lib_head": (
        "📚 <b>{name}</b> — {n} ta video (Shorts {s} · uzun {l}).\nVideoni bosing — retention, trafik va AI xulosa.",
        "📚 <b>{name}</b> — {n} видео (Shorts {s} · длинных {l}).\nНажмите на видео — удержание, трафик и выводы ИИ.",
        "📚 <b>{name}</b> — {n} videos (Shorts {s} · long {l}).\nTap a video for retention, traffic and AI takeaways.",
    ),
    "n_lib_empty": ("Bu filtrda video yo'q.", "Нет видео с этим фильтром.", "No videos for this filter."),
    "n_lib_pick": ("Qaysi kanal?", "Какой канал?", "Which channel?"),
    "n_lib_nochan": (
        "Hali ulangan kanal yo'q — Panel orqali kanal ulang.",
        "Пока нет подключённых каналов — подключите канал в Панели.",
        "No connected channel yet — connect one in the Panel.",
    ),
    "n_lib_failed": (
        "⚠️ YouTube'dan ma'lumot olinmadi: <code>{error}</code>",
        "⚠️ Не удалось получить данные YouTube: <code>{error}</code>",
        "⚠️ Couldn't load YouTube data: <code>{error}</code>",
    ),
    "va_avg": (
        "⏱ O'rtacha {pct:g}% ({sec:g} s) ko'rildi",
        "⏱ В среднем {pct:g}% ({sec:g} с)",
        "⏱ Avg {pct:g}% ({sec:g} s) viewed",
    ),
    "va_kept3": ("3-soniyada {pct}% qoldi", "на 3-й секунде {pct}%", "{pct}% at 3 s"),
    "va_48h": ("🚀 Birinchi 48 soat: {n}", "🚀 Первые 48 ч: {n}", "🚀 First 48 h: {n}"),
    "va_vs_med": ("kanal medianasiga nisbatan ×{x}", "к медиане канала ×{x}", "×{x} vs channel median"),
    "va_takeaways": ("Xulosalar", "Выводы", "Takeaways"),
    "va_hook_weak": (
        "3-soniyagacha {lost}% tomoshabin ketdi — hook sekin. Keyingi videoni natija/eng qiziq kadrdan boshlang.",
        "За 3 секунды ушло {lost}% зрителей — хук медленный. Начните следующее видео с результата/самого яркого кадра.",
        "{lost}% left within 3 seconds — the hook is slow. Open the next video on the result / most striking shot.",
    ),
    "va_hook_strong": (
        "Hook kuchli: 3-soniyada {kept}% hali ko'ryapti — shu boshlanish uslubini saqlang.",
        "Сильный хук: на 3-й секунде смотрят {kept}% — сохраните такой старт.",
        "Strong hook: {kept}% still watching at 3 s — keep this kind of opening.",
    ),
    "va_drop": (
        "{s}-soniyada keskin tushish (−{pct}%) — shu joyni qisqartiring yoki tezroq kadr qo'ying.",
        "Резкий спад на {s}-й секунде (−{pct}%) — сократите это место или ускорьте монтаж.",
        "Sharp drop at {s} s (−{pct}%) — trim that part or cut faster there.",
    ),
    "va_loops": (
        "Tomoshabinlar videoni qayta aylantiryapti (o'rtacha {pct}% ko'rildi) — algoritm uchun juda yaxshi signal.",
        "Зрители пересматривают видео по кругу (в среднем {pct}%) — отличный сигнал для алгоритма.",
        "Viewers loop the video (average {pct}% viewed) — a great signal for the algorithm.",
    ),
    "va_rewatch": (
        "{s}-soniyalar qayta ko'rilyapti — o'sha kadr uslubini keyingi videolarda ko'paytiring.",
        "Секунды {s} пересматривают — используйте такие кадры чаще.",
        "Seconds {s} get re-watched — use more shots like that.",
    ),
    "va_above": (
        "Kanal medianasidan {x}× ko'p ko'rildi — mavzuni seriya qilib davom ettiring.",
        "В {x}× больше медианы канала — продолжите тему серией.",
        "{x}× the channel median — continue this topic as a series.",
    ),
    "va_below": (
        "Kanal medianasidan past — sarlavha va muqovani almashtirib ko'ring yoki mavzuni o'zgartiring.",
        "Ниже медианы канала — попробуйте другой заголовок и обложку или смените тему.",
        "Below the channel median — try a new title and thumbnail, or change the topic.",
    ),
    "va_traffic": (
        "Asosiy trafik: {src} ({pct}%).",
        "Основной трафик: {src} ({pct}%).",
        "Main traffic: {src} ({pct}%).",
    ),
    "va_little_data": (
        "Ma'lumot hali kam — 2–3 kundan keyin qayta qarang.",
        "Данных пока мало — загляните через 2–3 дня.",
        "Not enough data yet — check again in 2–3 days.",
    ),
    "va_chart_ret": (
        "Retention: har soniyada qancha tomoshabin ko'ryapti",
        "Удержание: сколько зрителей смотрят на каждой секунде",
        "Retention: share of viewers at each second",
    ),
    "va_chart_daily": ("Kunlik ko'rishlar", "Просмотры по дням", "Views by day"),
    "va_no_retention": (
        "Retention ma'lumoti hali yo'q (YouTube 1–2 kunda beradi)",
        "Данных удержания пока нет (YouTube даёт через 1–2 дня)",
        "No retention data yet (YouTube provides it after 1–2 days)",
    ),
    "ts_SHORTS": ("Shorts lentasi", "Лента Shorts", "Shorts feed"),
    "ts_YT_SEARCH": ("YouTube qidiruv", "Поиск YouTube", "YouTube search"),
    "ts_RELATED_VIDEO": ("Tavsiya etilgan videolar", "Похожие видео", "Suggested videos"),
    "ts_SUBSCRIBER": ("Obunachilar lentasi", "Лента подписок", "Subscriptions"),
    "ts_BROWSE": ("Bosh sahifa", "Главная", "Browse / home"),
    "ts_YT_CHANNEL": ("Kanal sahifasi", "Страница канала", "Channel page"),
    "ts_EXT_URL": ("Tashqi saytlar", "Внешние сайты", "External"),
    "ts_NO_LINK_OTHER": ("To'g'ridan-to'g'ri / boshqa", "Прямые / другое", "Direct / other"),
    "ts_PLAYLIST": ("Pleylistlar", "Плейлисты", "Playlists"),
    "ts_NOTIFICATION": ("Bildirishnomalar", "Уведомления", "Notifications"),
    "ts_END_SCREEN": ("Yakuniy ekran", "Конечная заставка", "End screens"),
    "ts_HASHTAGS": ("Xeshteglar", "Хештеги", "Hashtags"),
    "ts_YT_OTHER_PAGE": ("Boshqa YouTube sahifalari", "Другие страницы YouTube", "Other YouTube pages"),
    "rev_title": ("Tuzatish — oddiy yozing", "Правки — просто напишите", "Revise — just write"),
    "rev_hint": (
        "Faqat o'zgargan qismlar qayta tayyorlanadi; yangi variant botga ham keladi.",
        "Переделываются только изменённые части; новый вариант придёт и в бот.",
        "Only the changed parts are redone; the new version also arrives in the bot.",
    ),
    "rev_ph": (
        "masalan: yozuvlar chapdan kirsin, musiqa pastroq, 2-sahnani boshiga qo'y",
        "например: текст слева, музыка тише, сцену 2 в начало",
        "e.g. captions from the left, music quieter, scene 2 first",
    ),
    "rev_go": ("Tuzat", "Исправить", "Revise"),
    "rev_working": ("Qayta tayyorlanmoqda… (1–3 daqiqa)", "Переделываю… (1–3 мин)", "Redoing… (1–3 min)"),
    "rev_done": ("✅ Tuzatildi", "✅ Исправлено", "✅ Revised"),
    "flow_brief": ("Video qanday bo'lishi kerak", "Каким должно быть видео", "What the video must be"),
    "flow_video_prompt": ("Video prompt", "Видео-промпт", "Video prompt"),
    "flow_image_prompt": (
        "Rasm (start-kadr) prompti",
        "Промпт картинки (стартовый кадр)",
        "Image (start frame) prompt",
    ),
    "flow_thumb_prompt": ("Muqova (thumbnail) prompti", "Промпт обложки", "Thumbnail prompt"),
    "flow_stronger": ("Kuchliroq", "Сильнее", "Stronger"),
    "flow_note_ph": (
        "Nima o'zgarsin? (ixtiyoriy) — masalan: kamera tepadan, yorug'lik iliqroq",
        "Что изменить? (необязательно) — например: камера сверху, свет теплее",
        "What to change? (optional) — e.g. top-down camera, warmer light",
    ),
    "flow_rewriting": (
        "⏳ Kuchliroq versiya yozilmoqda (≈1 daqiqa)…",
        "⏳ Пишу более сильную версию (≈1 мин)…",
        "⏳ Writing a stronger version (≈1 min)…",
    ),
    "flow_rewrite_slow": (
        "Hali tayyor emas — sahifani birozdan keyin yangilang.",
        "Ещё не готово — обновите страницу чуть позже.",
        "Not ready yet — refresh the page in a moment.",
    ),
    "flow_bulk": (
        "Kliplarni yuklash — bir yo'la ({n}/{total} kerak)",
        "Загрузить клипы — сразу все (нужно {n}/{total})",
        "Upload clips — all at once ({n}/{total} needed)",
    ),
    "flow_bulk_done": ("✅ {n} ta klip qabul qilindi", "✅ Принято клипов: {n}", "✅ {n} clips received"),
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
    # ---- G: dubbing, long -> shorts, AI montage ----------------------------------------------
    "btn_dub": ("🌐 Dublyaj", "🌐 Дубляж", "🌐 Dub"),
    "btn_shorts": ("✂️ Shorts qil", "✂️ Сделать Shorts", "✂️ Make Shorts"),
    "n_dub_pick": (
        "🌐 Qaysi tilga dublyaj qilay? Kliplar va musiqa qoladi; ovoz, subtitr, sarlavha va tavsif tarjima qilinadi (bepul ovoz).",
        "🌐 На какой язык дублировать? Клипы и музыка остаются; голос, субтитры, заголовок и описание переводятся (бесплатный голос).",
        "🌐 Which language? Clips and music stay; voice, captions, title and description are translated (free voice).",
    ),
    "dub_working": ("🌐 Dublyaj boshlandi…", "🌐 Дубляж начат…", "🌐 Dubbing started…"),
    "dub_busy": ("⏳ Bu ish allaqachon bajarilmoqda", "⏳ Уже выполняется", "⏳ Already running"),
    "n_dub_done": (
        "🌐 <b>{lang_name}</b> dublyaj tayyor\n<b>{title}</b>\nSarlavha va tavsif tarjimasi YouTube'ga yuklashda qo'shiladi.",
        "🌐 Дубляж <b>{lang_name}</b> готов\n<b>{title}</b>\nПеревод заголовка и описания добавится при загрузке на YouTube.",
        "🌐 <b>{lang_name}</b> dub ready\n<b>{title}</b>\nThe translated title and description are added on the YouTube upload.",
    ),
    "n_dub_failed": ("⚠️ Dublyaj bo'lmadi: <code>{err}</code>", "⚠️ Дубляж не удался: <code>{err}</code>", "⚠️ Dubbing failed: <code>{err}</code>"),
    "shorts_working": ("✂️ Shorts tayyorlanmoqda (bir necha daqiqa)…", "✂️ Готовлю Shorts (несколько минут)…", "✂️ Making Shorts (a few minutes)…"),
    "n_short_item": ("✂️ <b>#{n}</b> · {s} s\n🪝 {hook}\n{title}", "✂️ <b>#{n}</b> · {s} с\n🪝 {hook}\n{title}", "✂️ <b>#{n}</b> · {s} s\n🪝 {hook}\n{title}"),
    "n_shorts_done": (
        "✅ {n} ta Shorts tayyor. Studio'da ochib, xohlasangiz tuzating.",
        "✅ Готово Shorts: {n}. Откройте в Studio и поправьте при желании.",
        "✅ {n} Shorts ready. Open them in Studio to polish.",
    ),
    "n_shorts_failed": ("⚠️ Shorts bo'lmadi: <code>{err}</code>", "⚠️ Shorts не получились: <code>{err}</code>", "⚠️ Shorts failed: <code>{err}</code>"),
    "dub_title": ("Dublyaj", "Дубляж", "Dubbing"),
    "dub_hint": (
        "Tayyor videoni boshqa tilga: kliplar va musiqa qoladi, ovoz (bepul), subtitr va sarlavha tarjima qilinadi.",
        "Готовое видео на другом языке: клипы и музыка остаются, голос (бесплатно), субтитры и заголовок переводятся.",
        "The finished video in another language: clips and music stay; voice (free), captions and title are translated.",
    ),
    "dub_ready": ("Tayyor", "Готово", "Ready"),
    "dub_running": ("Tayyorlanmoqda…", "Готовится…", "Working…"),
    # ---- H: paid generation from Telegram ------------------------------------------------------
    "btn_pd_veo": ("💰 Veo bilan yaratish (≈${usd})", "💰 Создать в Veo (≈${usd})", "💰 Make with Veo (≈${usd})"),
    "btn_pd_img": ("🖼 Start kadrlar (≈${usd})", "🖼 Стартовые кадры (≈${usd})", "🖼 Start frames (≈${usd})"),
    "btn_pd_vo": ("🎙 ElevenLabs ovoz (≈${usd})", "🎙 Голос ElevenLabs (≈${usd})", "🎙 ElevenLabs voice (≈${usd})"),
    "btn_cancel": ("❌ Bekor qilish", "❌ Отмена", "❌ Cancel"),
    "pd_veo": ("Veo bilan sahna kliplari", "Клипы сцен в Veo", "Scene clips with Veo"),
    "pd_img": ("Nano Banana start kadrlari", "Стартовые кадры Nano Banana", "Nano Banana start frames"),
    "pd_vo": ("ElevenLabs ovozi", "Голос ElevenLabs", "ElevenLabs voice"),
    "pd_offer": (
        "💰 <b>{what}</b> — {n} ta\nTaxminiy narx: <b>${usd}</b>\nBu oy sarflangan: ${spent} / ${cap}\n\n"
        "Tasdiqlash uchun <b>ruxsat</b> deb yozing (10 daqiqa amal qiladi). Ruxsat faqat shu bitta ish va shu summaga beriladi.",
        "💰 <b>{what}</b> — {n} шт.\nПримерная цена: <b>${usd}</b>\nПотрачено в этом месяце: ${spent} / ${cap}\n\n"
        "Для подтверждения напишите <b>ruxsat</b> (действует 10 минут). Разрешение только на эту задачу и эту сумму.",
        "💰 <b>{what}</b> — {n}\nEstimated price: <b>${usd}</b>\nSpent this month: ${spent} / ${cap}\n\n"
        "To confirm, reply <b>ruxsat</b> (valid 10 minutes). It covers only this one job and this amount.",
    ),
    "pd_wait_word": ("«ruxsat» deb yozing", "Напишите «ruxsat»", "Reply «ruxsat»"),
    "pd_blocked": ("⛔ <b>{what}</b> hozir mumkin emas:", "⛔ <b>{what}</b> сейчас невозможно:", "⛔ <b>{what}</b> is not possible now:"),
    "pd_why_dry": (
        "• DRY_RUN=true — pullik chaqiruvlar o'chiq. .env da DRY_RUN=false qilib, xizmatni qayta ishga tushiring.",
        "• DRY_RUN=true — платные вызовы выключены. Поставьте DRY_RUN=false в .env и перезапустите сервис.",
        "• DRY_RUN=true — paid calls are off. Set DRY_RUN=false in .env and restart the service.",
    ),
    "pd_why_key": ("• .env da {name} yo'q", "• В .env нет {name}", "• {name} is missing in .env"),
    "pd_why_nothing": ("• bu video uchun bajariladigan ish yo'q", "• для этого видео нечего делать", "• nothing to make for this video"),
    "pd_why_budget": (
        "• oylik limit yetmaydi: qoldi ${left}, kerak ${usd}",
        "• не хватает месячного лимита: осталось ${left}, нужно ${usd}",
        "• the monthly cap is not enough: ${left} left, ${usd} needed",
    ),
    "pd_why_changed": ("• narx o'zgardi (${usd}) — tugmani qayta bosing", "• цена изменилась (${usd}) — нажмите кнопку снова", "• the price changed (${usd}) — tap the button again"),
    "pd_owner_only": ("Faqat kanal egasi ruxsat bera oladi", "Разрешить может только владелец канала", "Only the channel owner can allow this"),
    "pd_cancelled": ("Bekor qilindi", "Отменено", "Cancelled"),
    "pd_expired": ("⌛ Taklif muddati o'tdi — tugmani qayta bosing.", "⌛ Предложение истекло — нажмите кнопку снова.", "⌛ The offer expired — tap the button again."),
    "pd_started": ("✅ Ruxsat qabul qilindi (${usd} gacha). {what} boshlandi…", "✅ Разрешение принято (до ${usd}). {what}: начинаю…", "✅ Allowed (up to ${usd}). {what} started…"),
    "pd_done": ("✅ Tayyor: {what}. Sarflandi: ${spent}.", "✅ Готово: {what}. Потрачено: ${spent}.", "✅ Done: {what}. Spent: ${spent}."),
    "pd_failed": ("⚠️ {what} to'xtadi: <code>{err}</code>\nSarflandi: ${spent}.", "⚠️ {what} остановлено: <code>{err}</code>\nПотрачено: ${spent}.", "⚠️ {what} stopped: <code>{err}</code>\nSpent: ${spent}."),
    "pd_clip_saved": ("🎬 {n}-sahna klipi tayyor. Qolgan: {left}", "🎬 Клип сцены {n} готов. Осталось: {left}", "🎬 Scene {n} clip ready. Left: {left}"),
    "pd_frame_caption": ("🖼 {n}-sahna start kadri", "🖼 Стартовый кадр сцены {n}", "🖼 Scene {n} start frame"),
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
