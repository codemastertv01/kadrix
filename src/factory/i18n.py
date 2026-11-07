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
    "visual_mode": ("Video turi", "Тип видео", "Video type"),
    "vm_motion": (
        "Animatsion kod va matn (bepul)",
        "Анимация кода и текста (бесплатно)",
        "Animated code & text (free)",
    ),
    "vm_veo": ("AI video — Veo (pullik)", "AI-видео — Veo (платно)", "AI video — Veo (paid)"),
    "vm_image": ("Rasmlar (bepul)", "Картинки (бесплатно)", "Images (free)"),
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
    "channel_taken": ("Bu kanal boshqa foydalanuvchiga ulangan", "Этот канал подключён другим пользователем", "This channel belongs to another user"),
    "plan_no_veo": ("AI video (Veo) tarifingizga kirmaydi", "AI-видео (Veo) не входит в ваш тариф", "AI video (Veo) is not in your plan"),
    "already_running": ("Bu ish allaqachon bajarilmoqda", "Уже выполняется", "Already running"),
    "not_found": ("Topilmadi", "Не найдено", "Not found"),
    "request_access": ("Ruxsat so'rash", "Запросить доступ", "Request access"),
    "oauth_mode": ("Google ilova rejimi", "Режим Google-приложения", "Google app mode"),
    "oauth_testing": ("Testing (email qo'lda qo'shiladi)", "Testing (email добавляется вручную)", "Testing (emails added manually)"),
    "oauth_production": ("Production (tekshiruvdan o'tgan)", "Production (прошло проверку)", "Production (verified)"),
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
