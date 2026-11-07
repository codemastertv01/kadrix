"""Privacy Policy and Terms of Service (uz / ru / en), rendered as standalone pages.

Written for Google OAuth verification and the YouTube API Services Terms: what Google user data is
accessed, why, how it is stored, who it is shared with, the Limited Use statement, and how to revoke."""

# ruff: noqa: E501
import html

UPDATED = "2026-11-08"
SCOPES = [
    ("youtube.upload", "https://www.googleapis.com/auth/youtube.upload"),
    ("youtube.readonly", "https://www.googleapis.com/auth/youtube.readonly"),
    ("yt-analytics.readonly", "https://www.googleapis.com/auth/yt-analytics.readonly"),
]
YT_TERMS = "https://www.youtube.com/t/terms"
G_PRIVACY = "https://policies.google.com/privacy"
G_PERMS = "https://myaccount.google.com/permissions"
G_POLICY = "https://developers.google.com/terms/api-services-user-data-policy"

# Each document: title, intro, list of (heading, [paragraph | ("ul", [items])]).
# {contact}, {scopes}, links are filled at render time.
PRIVACY: dict[str, dict] = {
    "en": {
        "title": "Privacy Policy",
        "intro": "This policy explains what information Kadrix (“we”, “the service”) collects when you use the Kadrix Telegram bot, web panel and website, how we use it, and the choices you have. Kadrix is an AI production service that prepares videos for YouTube channels you connect and uploads them only after your approval.",
        "sections": [
            (
                "Information we collect",
                [
                    (
                        "ul",
                        [
                            "<b>Telegram account data</b>: your Telegram user ID, first name, username and interface language, received when you start the bot or open the panel.",
                            "<b>Google account email</b>, if you enter it so that an administrator can grant you access.",
                            "<b>YouTube channel data</b> (through Google OAuth, only for channels you connect): channel ID, title, handle, avatar, public statistics, the list and metadata of your videos, and YouTube Analytics metrics such as views, watch time, retention and subscribers.",
                            "<b>OAuth tokens</b> that let the service act on the connected channel within the permissions you granted.",
                            "<b>Channel settings and content</b> you provide or approve: topic, style, audience, schedule, language and voice settings, and the scripts, videos, thumbnails and metadata the service produces for you.",
                            "<b>Technical logs</b> needed to run and secure the service (errors, timestamps, quota usage).",
                        ],
                    ),
                ],
            ),
            (
                "Google user data and YouTube permissions",
                [
                    "When you connect a channel, Google asks you to grant these permissions:",
                    "{scopes}",
                    (
                        "ul",
                        [
                            "<b>youtube.upload</b> — to upload videos that you have approved. Uploads are always set to <i>private</i>, optionally with a scheduled publish time you chose. We never make a video public by any other means and never delete videos or channels.",
                            "<b>youtube.readonly</b> — to read your channel profile and video list for the channel audit, reports, scheduling and to avoid uploading duplicates.",
                            "<b>yt-analytics.readonly</b> — to prepare performance reports and to learn which topics work for your channel.",
                        ],
                    ),
                    "We request only these permissions and use them only to provide the features you see in Kadrix.",
                ],
            ),
            (
                "Limited Use",
                [
                    'Kadrix’s use and transfer of information received from Google APIs to any other app will adhere to the <a href="{g_policy}">Google API Services User Data Policy</a>, including the Limited Use requirements.',
                    (
                        "ul",
                        [
                            "We use Google user data only to provide and improve the user-facing features of Kadrix described here.",
                            "We do not sell Google user data and do not use it for advertising, credit-worthiness or lending decisions.",
                            "We do not use Google user data to develop, improve or train generalized artificial-intelligence or machine-learning models.",
                            "People at Kadrix do not read Google user data, except with your explicit consent, for security purposes, to comply with law, or when the data is aggregated and anonymized for internal operations.",
                        ],
                    ),
                ],
            ),
            (
                "YouTube API Services",
                [
                    'Kadrix uses YouTube API Services. By connecting a YouTube channel you agree to be bound by the <a href="{yt_terms}">YouTube Terms of Service</a>. Google’s handling of your data is described in the <a href="{g_privacy}">Google Privacy Policy</a>.',
                ],
            ),
            (
                "How we use information",
                [
                    (
                        "ul",
                        [
                            "Plan, produce, check and upload videos for the channels you connect, and send them to you for approval.",
                            "Write titles, descriptions and tags, using public YouTube search suggestions for your topic.",
                            "Send notifications and reports in Telegram.",
                            "Enforce plan limits, keep the service secure and fix errors.",
                        ],
                    ),
                ],
            ),
            (
                "Service providers",
                [
                    "To produce your videos we send the minimum necessary content to these processors:",
                    (
                        "ul",
                        [
                            "<b>Anthropic</b> (text generation): channel topic, style, audience, recent video titles and summarized statistics to write ideas, scripts and metadata.",
                            "<b>Microsoft</b> text-to-speech: the voice-over text of each scene.",
                            "<b>Google</b>: YouTube Data and Analytics APIs; YouTube search suggestions for keywords; optionally Gemini/Veo when paid AI footage is enabled within your budget.",
                            "<b>Telegram</b>: delivery of messages, previews and approval buttons.",
                        ],
                    ),
                    "We do not sell personal information and do not share it with anyone else, except when required by law.",
                ],
            ),
            (
                "Storage and security",
                [
                    "Data is stored on servers controlled by the service operator. OAuth tokens are encrypted at rest (Fernet / AES). Access to the panel is protected by Telegram’s signed login data. Working files of produced videos are kept only as long as needed to publish and report on them.",
                ],
            ),
            (
                "Retention and deletion",
                [
                    (
                        "ul",
                        [
                            "<b>Disconnect a channel</b> in the panel (Channel → Settings → Delete): the OAuth token is revoked with Google and deleted, queued videos are removed, and the channel settings are archived. Nothing on YouTube is deleted.",
                            'You can also revoke access at any time at <a href="{g_perms}">myaccount.google.com/permissions</a>.',
                            "To delete your account and all associated data, contact us (below). We complete deletion within 30 days.",
                        ],
                    ),
                ],
            ),
            (
                "Children",
                [
                    "Kadrix is not intended for people under 13 (or the minimum age required in your country to use YouTube)."
                ],
            ),
            (
                "Changes",
                [
                    "We may update this policy. The date below shows the latest version; material changes are announced in the Telegram bot."
                ],
            ),
            ("Contact", ["{contact}"]),
        ],
    },
    "ru": {
        "title": "Политика конфиденциальности",
        "intro": "Эта политика объясняет, какую информацию собирает Kadrix («мы», «сервис»), когда вы пользуетесь Telegram-ботом, веб-панелью и сайтом Kadrix, как мы её используем и какой у вас выбор. Kadrix — сервис AI-производства, который готовит видео для подключённых вами YouTube-каналов и загружает их только после вашего одобрения.",
        "sections": [
            (
                "Какие данные мы собираем",
                [
                    (
                        "ul",
                        [
                            "<b>Данные Telegram</b>: ID пользователя, имя, username и язык интерфейса — при запуске бота или открытии панели.",
                            "<b>Email Google-аккаунта</b>, если вы укажете его, чтобы администратор открыл вам доступ.",
                            "<b>Данные YouTube-канала</b> (через Google OAuth, только для подключённых каналов): ID, название, handle, аватар, публичная статистика, список и метаданные видео, метрики YouTube Analytics — просмотры, время просмотра, удержание, подписчики.",
                            "<b>OAuth-токены</b>, позволяющие сервису действовать от имени канала в пределах выданных разрешений.",
                            "<b>Настройки и контент канала</b>: тема, стиль, аудитория, расписание, язык и голос, а также сценарии, видео, обложки и метаданные, которые сервис готовит для вас.",
                            "<b>Технические журналы</b>, нужные для работы и безопасности (ошибки, время, расход квоты).",
                        ],
                    ),
                ],
            ),
            (
                "Данные Google и разрешения YouTube",
                [
                    "При подключении канала Google просит выдать разрешения:",
                    "{scopes}",
                    (
                        "ul",
                        [
                            "<b>youtube.upload</b> — загрузка одобренных вами видео. Загрузка всегда <i>private</i>, при желании с выбранным вами временем публикации. Мы никогда не делаем видео публичным иным способом и никогда не удаляем видео или каналы.",
                            "<b>youtube.readonly</b> — чтение профиля канала и списка видео для аудита, отчётов, расписания и защиты от дублей.",
                            "<b>yt-analytics.readonly</b> — отчёты об эффективности и понимание, какие темы работают на вашем канале.",
                        ],
                    ),
                    "Мы запрашиваем только эти разрешения и используем их только для функций, которые вы видите в Kadrix.",
                ],
            ),
            (
                "Ограниченное использование (Limited Use)",
                [
                    'Использование и передача Kadrix информации, полученной из Google API, в любые другие приложения соответствует <a href="{g_policy}">Google API Services User Data Policy</a>, включая требования Limited Use.',
                    (
                        "ul",
                        [
                            "Данные Google используются только для работы и улучшения пользовательских функций Kadrix, описанных здесь.",
                            "Мы не продаём данные Google и не используем их для рекламы, оценки кредитоспособности или кредитования.",
                            "Мы не используем данные Google для разработки, улучшения или обучения обобщённых моделей искусственного интеллекта и машинного обучения.",
                            "Сотрудники не читают данные Google, кроме случаев вашего явного согласия, обеспечения безопасности, требований закона или агрегированных обезличенных данных для внутренних операций.",
                        ],
                    ),
                ],
            ),
            (
                "Сервисы YouTube API",
                [
                    'Kadrix использует YouTube API Services. Подключая YouTube-канал, вы соглашаетесь с <a href="{yt_terms}">Условиями использования YouTube</a>. Обработка данных Google описана в <a href="{g_privacy}">Политике конфиденциальности Google</a>.',
                ],
            ),
            (
                "Как мы используем данные",
                [
                    (
                        "ul",
                        [
                            "Планирование, производство, проверка и загрузка видео для подключённых каналов и отправка их вам на одобрение.",
                            "Заголовки, описания и теги с использованием публичных поисковых подсказок YouTube по вашей теме.",
                            "Уведомления и отчёты в Telegram.",
                            "Соблюдение лимитов тарифа, безопасность и исправление ошибок.",
                        ],
                    ),
                ],
            ),
            (
                "Обработчики данных",
                [
                    "Для производства видео мы передаём минимально необходимый контент:",
                    (
                        "ul",
                        [
                            "<b>Anthropic</b> (генерация текста): тема, стиль, аудитория канала, недавние названия видео и сводная статистика — для идей, сценариев и метаданных.",
                            "<b>Microsoft</b> (синтез речи): текст озвучки каждой сцены.",
                            "<b>Google</b>: YouTube Data и Analytics API; поисковые подсказки YouTube; при включении платного AI-видео в пределах бюджета — Gemini/Veo.",
                            "<b>Telegram</b>: доставка сообщений, превью и кнопок одобрения.",
                        ],
                    ),
                    "Мы не продаём персональные данные и не передаём их никому другому, кроме случаев, предусмотренных законом.",
                ],
            ),
            (
                "Хранение и безопасность",
                [
                    "Данные хранятся на серверах оператора сервиса. OAuth-токены зашифрованы (Fernet / AES). Доступ к панели защищён подписанными данными входа Telegram. Рабочие файлы видео хранятся только пока нужны для публикации и отчётов.",
                ],
            ),
            (
                "Срок хранения и удаление",
                [
                    (
                        "ul",
                        [
                            "<b>Отключите канал</b> в панели (Канал → Настройки → Удалить): токен отзывается в Google и удаляется, видео в очереди удаляются, настройки архивируются. На YouTube ничего не удаляется.",
                            'Доступ можно отозвать в любой момент на <a href="{g_perms}">myaccount.google.com/permissions</a>.',
                            "Чтобы удалить аккаунт и все связанные данные, свяжитесь с нами (ниже). Удаление выполняется в течение 30 дней.",
                        ],
                    ),
                ],
            ),
            (
                "Дети",
                [
                    "Kadrix не предназначен для лиц младше 13 лет (или минимального возраста для YouTube в вашей стране)."
                ],
            ),
            (
                "Изменения",
                [
                    "Мы можем обновлять политику. Дата ниже — последняя версия; существенные изменения объявляются в Telegram-боте."
                ],
            ),
            ("Контакты", ["{contact}"]),
        ],
    },
    "uz": {
        "title": "Maxfiylik siyosati",
        "intro": "Ushbu siyosat Kadrix («biz», «xizmat») Telegram boti, veb-panel va saytidan foydalanganingizda qanday ma'lumot to'plashini, undan qanday foydalanishini va sizda qanday tanlov borligini tushuntiradi. Kadrix — siz ulagan YouTube kanallari uchun video tayyorlaydigan va ularni faqat sizning tasdig'ingizdan keyin yuklaydigan AI xizmati.",
        "sections": [
            (
                "Qanday ma'lumot to'playmiz",
                [
                    (
                        "ul",
                        [
                            "<b>Telegram ma'lumotlari</b>: foydalanuvchi ID, ism, username va interfeys tili — botni ishga tushirganingizda yoki panelni ochganingizda.",
                            "<b>Google akkaunt email'i</b>, agar administrator sizga ruxsat berishi uchun uni kiritsangiz.",
                            "<b>YouTube kanal ma'lumotlari</b> (Google OAuth orqali, faqat siz ulagan kanallar uchun): kanal ID, nomi, handle, avatar, ommaviy statistika, videolar ro'yxati va metama'lumotlari, YouTube Analytics ko'rsatkichlari — ko'rishlar, tomosha vaqti, ushlab qolish, obunachilar.",
                            "<b>OAuth tokenlar</b> — xizmatga siz bergan ruxsatlar doirasida kanal nomidan ishlash imkonini beradi.",
                            "<b>Kanal sozlamalari va kontent</b>: mavzu, uslub, auditoriya, jadval, til va ovoz, shuningdek xizmat siz uchun tayyorlagan ssenariy, video, muqova va metama'lumotlar.",
                            "<b>Texnik jurnallar</b> — xizmat ishlashi va xavfsizligi uchun (xatolar, vaqt, kvota sarfi).",
                        ],
                    ),
                ],
            ),
            (
                "Google ma'lumotlari va YouTube ruxsatlari",
                [
                    "Kanalni ulaganingizda Google quyidagi ruxsatlarni so'raydi:",
                    "{scopes}",
                    (
                        "ul",
                        [
                            "<b>youtube.upload</b> — siz tasdiqlagan videolarni yuklash. Yuklash doim <i>private</i>, xohlasangiz siz tanlagan chiqish vaqti bilan. Biz videoni boshqa yo'l bilan hech qachon ommaviy qilmaymiz va video yoki kanallarni hech qachon o'chirmaymiz.",
                            "<b>youtube.readonly</b> — audit, hisobot, jadval va takroriy yuklashning oldini olish uchun kanal profili va videolar ro'yxatini o'qish.",
                            "<b>yt-analytics.readonly</b> — samaradorlik hisobotlari va kanalingizda qaysi mavzular ishlashini bilish.",
                        ],
                    ),
                    "Biz faqat shu ruxsatlarni so'raymiz va ulardan faqat Kadrix'da ko'radigan funksiyalaringiz uchun foydalanamiz.",
                ],
            ),
            (
                "Cheklangan foydalanish (Limited Use)",
                [
                    "Kadrix'ning Google API'dan olingan ma'lumotlardan foydalanishi va ularni boshqa ilovalarga uzatishi <a href=\"{g_policy}\">Google API Services User Data Policy</a> talablariga, jumladan Limited Use talablariga mos keladi.",
                    (
                        "ul",
                        [
                            "Google ma'lumotlari faqat bu yerda tasvirlangan Kadrix funksiyalarini ta'minlash va yaxshilash uchun ishlatiladi.",
                            "Biz Google ma'lumotlarini sotmaymiz, reklama, kredit qobiliyatini baholash yoki kreditlash uchun ishlatmaymiz.",
                            "Biz Google ma'lumotlaridan umumiy sun'iy intellekt yoki mashinali o'qitish modellarini yaratish, yaxshilash yoki o'qitish uchun foydalanmaymiz.",
                            "Xodimlar Google ma'lumotlarini o'qimaydi — sizning aniq roziligingiz, xavfsizlik, qonun talabi yoki ichki ish uchun umumlashtirilgan va anonim ma'lumotlar bundan mustasno.",
                        ],
                    ),
                ],
            ),
            (
                "YouTube API xizmatlari",
                [
                    'Kadrix YouTube API Services\'dan foydalanadi. YouTube kanalini ulash orqali siz <a href="{yt_terms}">YouTube foydalanish shartlariga</a> rozilik bildirasiz. Google ma\'lumotlaringizga qanday ishlov berishi <a href="{g_privacy}">Google maxfiylik siyosatida</a> yozilgan.',
                ],
            ),
            (
                "Ma'lumotlardan qanday foydalanamiz",
                [
                    (
                        "ul",
                        [
                            "Ulangan kanallar uchun videolarni rejalashtirish, tayyorlash, tekshirish, yuklash va sizga tasdiqlashga yuborish.",
                            "Mavzungiz bo'yicha YouTube'ning ommaviy qidiruv takliflaridan foydalanib sarlavha, tavsif va teglar yozish.",
                            "Telegram'da bildirishnoma va hisobotlar yuborish.",
                            "Tarif limitlari, xavfsizlik va xatolarni tuzatish.",
                        ],
                    ),
                ],
            ),
            (
                "Xizmat ko'rsatuvchilar",
                [
                    "Video tayyorlash uchun quyidagilarga faqat zarur minimal kontentni yuboramiz:",
                    (
                        "ul",
                        [
                            "<b>Anthropic</b> (matn yaratish): kanal mavzusi, uslubi, auditoriyasi, so'nggi video nomlari va umumlashtirilgan statistika — g'oya, ssenariy va metama'lumotlar uchun.",
                            "<b>Microsoft</b> (nutq sintezi): har bir sahnaning ovoz matni.",
                            "<b>Google</b>: YouTube Data va Analytics API; YouTube qidiruv takliflari; byudjet doirasida pullik AI video yoqilsa — Gemini/Veo.",
                            "<b>Telegram</b>: xabarlar, ko'rinishlar va tasdiq tugmalarini yetkazish.",
                        ],
                    ),
                    "Biz shaxsiy ma'lumotlarni sotmaymiz va qonunda nazarda tutilgan holatlardan tashqari hech kimga bermaymiz.",
                ],
            ),
            (
                "Saqlash va xavfsizlik",
                [
                    "Ma'lumotlar xizmat operatori nazoratidagi serverlarda saqlanadi. OAuth tokenlar shifrlangan (Fernet / AES). Panelga kirish Telegram'ning imzolangan kirish ma'lumotlari bilan himoyalangan. Videolarning ishchi fayllari faqat chiqarish va hisobot uchun kerak bo'lgan muddat saqlanadi.",
                ],
            ),
            (
                "Saqlash muddati va o'chirish",
                [
                    (
                        "ul",
                        [
                            "<b>Kanalni uzing</b> — panelda (Kanal → Sozlamalar → O'chirish): token Google'da bekor qilinadi va o'chiriladi, navbatdagi videolar o'chiriladi, sozlamalar arxivlanadi. YouTube'da hech narsa o'chirilmaydi.",
                            'Ruxsatni istalgan vaqtda <a href="{g_perms}">myaccount.google.com/permissions</a> sahifasida bekor qilishingiz mumkin.',
                            "Akkaunt va unga bog'liq barcha ma'lumotlarni o'chirish uchun biz bilan bog'laning (pastda). O'chirish 30 kun ichida bajariladi.",
                        ],
                    ),
                ],
            ),
            (
                "Bolalar",
                [
                    "Kadrix 13 yoshdan kichiklar (yoki mamlakatingizda YouTube uchun belgilangan eng kichik yoshdan kichiklar) uchun mo'ljallanmagan."
                ],
            ),
            (
                "O'zgarishlar",
                [
                    "Siyosat yangilanishi mumkin. Pastdagi sana — so'nggi versiya; muhim o'zgarishlar Telegram botda e'lon qilinadi."
                ],
            ),
            ("Aloqa", ["{contact}"]),
        ],
    },
}

TERMS: dict[str, dict] = {
    "en": {
        "title": "Terms of Service",
        "intro": "These terms govern your use of Kadrix — the Telegram bot, web panel and website. By using Kadrix you accept them.",
        "sections": [
            (
                "The service",
                [
                    "Kadrix plans and produces videos with AI for YouTube channels you connect (ideas, scripts, voice-over, editing, captions, titles, descriptions, tags, thumbnails), sends each video to you for approval and uploads approved videos to YouTube as private with the publish time you set."
                ],
            ),
            (
                "Your account",
                [
                    (
                        "ul",
                        [
                            "You must be at least 13 years old (or the minimum age to use YouTube in your country) and able to accept these terms.",
                            "You may connect only channels you own or are authorized to manage.",
                            "Keep access to your Telegram and Google accounts secure. Accounts may require administrator approval.",
                        ],
                    )
                ],
            ),
            (
                "YouTube",
                [
                    'Kadrix uses YouTube API Services. By connecting a channel you agree to the <a href="{yt_terms}">YouTube Terms of Service</a> and acknowledge the <a href="{g_privacy}">Google Privacy Policy</a>. You remain the publisher of everything on your channel and are responsible for complying with YouTube’s Community Guidelines and policies.'
                ],
            ),
            (
                "Approval and AI content",
                [
                    (
                        "ul",
                        [
                            "Videos are generated with AI. Review every video before approving it; approval (or an automatic approval mode you enable) authorizes the upload.",
                            "When realistic AI footage is used, the upload is marked as altered or synthetic content as YouTube requires.",
                            "The service checks length, audio, captions and policy risks, but cannot guarantee that content will never be restricted, demonetized or removed by YouTube.",
                        ],
                    )
                ],
            ),
            (
                "Plans, limits and paid features",
                [
                    (
                        "ul",
                        [
                            "Plans limit the number of channels and videos per month. Free mode does not incur third-party costs.",
                            "Paid AI features (for example AI footage) run only within the monthly cap configured for your channel and with administrator permission.",
                            "YouTube’s daily API quota may delay uploads.",
                        ],
                    )
                ],
            ),
            (
                "Acceptable use",
                [
                    "Do not use Kadrix to create content that is illegal, deceptive, hateful, infringing, sexually explicit involving minors, or that violates YouTube policies; to impersonate real people; or to spam. We may suspend accounts that do."
                ],
            ),
            (
                "Intellectual property",
                [
                    "You own the content produced for your channel, subject to the rights of third parties (for example licensed music you add). The Kadrix software, brand and design remain ours."
                ],
            ),
            (
                "Availability",
                [
                    "The service is provided “as is”. We work to keep it running but do not guarantee uninterrupted availability or specific channel results (views, subscribers or income)."
                ],
            ),
            (
                "Liability",
                [
                    "To the maximum extent permitted by law, Kadrix is not liable for indirect or consequential damages, lost profits or channel penalties resulting from content you approved."
                ],
            ),
            (
                "Ending the service",
                [
                    "You can disconnect channels and stop using Kadrix at any time; disconnecting revokes our access. We may suspend or end access for violations of these terms."
                ],
            ),
            (
                "Changes and law",
                [
                    "We may update these terms; the date below shows the current version. These terms are governed by the laws of the Republic of Uzbekistan."
                ],
            ),
            ("Contact", ["{contact}"]),
        ],
    },
    "ru": {
        "title": "Условия использования",
        "intro": "Эти условия регулируют использование Kadrix — Telegram-бота, веб-панели и сайта. Пользуясь Kadrix, вы их принимаете.",
        "sections": [
            (
                "Сервис",
                [
                    "Kadrix с помощью AI планирует и производит видео для подключённых вами YouTube-каналов (идеи, сценарии, озвучка, монтаж, субтитры, заголовки, описания, теги, обложки), отправляет каждое видео вам на одобрение и загружает одобренные видео на YouTube как private с выбранным вами временем публикации."
                ],
            ),
            (
                "Аккаунт",
                [
                    (
                        "ul",
                        [
                            "Вам должно быть не меньше 13 лет (или минимального возраста для YouTube в вашей стране).",
                            "Подключайте только каналы, которыми владеете или которыми уполномочены управлять.",
                            "Обеспечьте безопасность своих аккаунтов Telegram и Google. Аккаунт может требовать одобрения администратора.",
                        ],
                    )
                ],
            ),
            (
                "YouTube",
                [
                    'Kadrix использует YouTube API Services. Подключая канал, вы соглашаетесь с <a href="{yt_terms}">Условиями использования YouTube</a> и принимаете к сведению <a href="{g_privacy}">Политику конфиденциальности Google</a>. Вы остаётесь издателем всего, что выходит на вашем канале, и отвечаете за соблюдение правил YouTube.'
                ],
            ),
            (
                "Одобрение и AI-контент",
                [
                    (
                        "ul",
                        [
                            "Видео создаются с помощью AI. Проверяйте каждое видео перед одобрением; одобрение (или включённый вами режим автоодобрения) разрешает загрузку.",
                            "Если используется реалистичное AI-видео, загрузка помечается как изменённый или синтетический контент, как требует YouTube.",
                            "Сервис проверяет длину, звук, субтитры и риски нарушений, но не может гарантировать, что YouTube никогда не ограничит, не демонетизирует или не удалит контент.",
                        ],
                    )
                ],
            ),
            (
                "Тарифы, лимиты и платные функции",
                [
                    (
                        "ul",
                        [
                            "Тарифы ограничивают число каналов и видео в месяц. Бесплатный режим не влечёт расходов на сторонние сервисы.",
                            "Платные AI-функции (например AI-видео) работают только в пределах месячного лимита канала и с разрешения администратора.",
                            "Дневная квота YouTube API может задерживать загрузки.",
                        ],
                    )
                ],
            ),
            (
                "Допустимое использование",
                [
                    "Запрещено использовать Kadrix для незаконного, вводящего в заблуждение, разжигающего ненависть, нарушающего права контента, для выдачи себя за реальных людей, спама и нарушения правил YouTube. Такие аккаунты могут быть заблокированы."
                ],
            ),
            (
                "Интеллектуальная собственность",
                [
                    "Контент, созданный для вашего канала, принадлежит вам с учётом прав третьих лиц (например, добавленной вами лицензионной музыки). Программное обеспечение, бренд и дизайн Kadrix принадлежат нам."
                ],
            ),
            (
                "Доступность",
                [
                    "Сервис предоставляется «как есть». Мы стараемся обеспечить его работу, но не гарантируем бесперебойность или конкретные результаты канала (просмотры, подписчики, доход)."
                ],
            ),
            (
                "Ответственность",
                [
                    "В максимальной степени, разрешённой законом, Kadrix не несёт ответственности за косвенные убытки, упущенную выгоду или санкции к каналу из-за одобренного вами контента."
                ],
            ),
            (
                "Прекращение",
                [
                    "Вы можете отключить каналы и прекратить пользоваться Kadrix в любой момент; отключение отзывает наш доступ. Мы можем приостановить доступ за нарушение условий."
                ],
            ),
            (
                "Изменения и право",
                [
                    "Мы можем обновлять условия; дата ниже — текущая версия. Условия регулируются законодательством Республики Узбекистан."
                ],
            ),
            ("Контакты", ["{contact}"]),
        ],
    },
    "uz": {
        "title": "Foydalanish shartlari",
        "intro": "Ushbu shartlar Kadrix — Telegram boti, veb-panel va saytidan foydalanishni tartibga soladi. Kadrix'dan foydalanib, siz ularni qabul qilasiz.",
        "sections": [
            (
                "Xizmat",
                [
                    "Kadrix siz ulagan YouTube kanallari uchun AI yordamida videolarni rejalashtiradi va tayyorlaydi (g'oya, ssenariy, ovoz, montaj, subtitr, sarlavha, tavsif, teglar, muqova), har bir videoni sizga tasdiqlashga yuboradi va tasdiqlangan videolarni YouTube'ga siz belgilagan chiqish vaqti bilan private holda yuklaydi."
                ],
            ),
            (
                "Akkaunt",
                [
                    (
                        "ul",
                        [
                            "Kamida 13 yoshda (yoki mamlakatingizda YouTube uchun belgilangan eng kichik yoshda) bo'lishingiz kerak.",
                            "Faqat o'zingizga tegishli yoki boshqarishga vakolatingiz bor kanallarni ulang.",
                            "Telegram va Google akkauntlaringiz xavfsizligini ta'minlang. Akkaunt administrator tasdig'ini talab qilishi mumkin.",
                        ],
                    )
                ],
            ),
            (
                "YouTube",
                [
                    'Kadrix YouTube API Services\'dan foydalanadi. Kanalni ulash orqali siz <a href="{yt_terms}">YouTube foydalanish shartlariga</a> rozilik bildirasiz va <a href="{g_privacy}">Google maxfiylik siyosati</a> bilan tanishasiz. Kanalingizdagi hamma narsaning noshiri siz bo\'lib qolasiz va YouTube qoidalariga rioya qilish uchun javobgarsiz.'
                ],
            ),
            (
                "Tasdiq va AI kontent",
                [
                    (
                        "ul",
                        [
                            "Videolar AI yordamida yaratiladi. Har bir videoni tasdiqlashdan oldin ko'rib chiqing; tasdiq (yoki siz yoqqan avtomatik tasdiq rejimi) yuklashga ruxsat beradi.",
                            "Haqiqiyga o'xshash AI video ishlatilsa, YouTube talabiga ko'ra yuklama o'zgartirilgan yoki sintetik kontent deb belgilanadi.",
                            "Xizmat uzunlik, ovoz, subtitr va qoidabuzarlik xavfini tekshiradi, lekin YouTube kontentni hech qachon cheklamasligi, monetizatsiyadan chiqarmasligi yoki o'chirmasligini kafolatlay olmaydi.",
                        ],
                    )
                ],
            ),
            (
                "Tariflar, limitlar va pullik funksiyalar",
                [
                    (
                        "ul",
                        [
                            "Tariflar kanallar va oylik videolar sonini cheklaydi. Bepul rejim uchinchi tomon xarajatlarini keltirib chiqarmaydi.",
                            "Pullik AI funksiyalari (masalan, AI video) faqat kanal uchun belgilangan oylik limit doirasida va administrator ruxsati bilan ishlaydi.",
                            "YouTube API'ning kunlik kvotasi yuklashlarni kechiktirishi mumkin.",
                        ],
                    )
                ],
            ),
            (
                "Ruxsat etilgan foydalanish",
                [
                    "Kadrix'dan noqonuniy, aldamchi, nafratni qo'zg'atuvchi, huquqlarni buzuvchi kontent yaratish, haqiqiy odamlar nomidan chiqish, spam va YouTube qoidalarini buzish uchun foydalanish taqiqlanadi. Bunday akkauntlar bloklanishi mumkin."
                ],
            ),
            (
                "Intellektual mulk",
                [
                    "Kanalingiz uchun yaratilgan kontent uchinchi shaxslar huquqlarini (masalan, siz qo'shgan litsenziyali musiqa) hisobga olgan holda sizga tegishli. Kadrix dasturi, brendi va dizayni bizga tegishli."
                ],
            ),
            (
                "Mavjudlik",
                [
                    "Xizmat «boricha» taqdim etiladi. Biz uning ishlashini ta'minlashga harakat qilamiz, lekin uzluksizlik yoki kanal natijalarini (ko'rishlar, obunachilar, daromad) kafolatlamaymiz."
                ],
            ),
            (
                "Javobgarlik",
                [
                    "Qonun ruxsat bergan eng yuqori darajada Kadrix siz tasdiqlagan kontent tufayli yuzaga kelgan bilvosita zarar, boy berilgan foyda yoki kanalga nisbatan sanksiyalar uchun javobgar emas."
                ],
            ),
            (
                "Xizmatni to'xtatish",
                [
                    "Kanallarni istalgan vaqtda uzishingiz va Kadrix'dan foydalanishni to'xtatishingiz mumkin; uzish ruxsatimizni bekor qiladi. Shartlar buzilsa, kirishni to'xtatishimiz mumkin."
                ],
            ),
            (
                "O'zgarishlar va huquq",
                [
                    "Shartlar yangilanishi mumkin; pastdagi sana — joriy versiya. Ushbu shartlar O'zbekiston Respublikasi qonunchiligi bilan tartibga solinadi."
                ],
            ),
            ("Aloqa", ["{contact}"]),
        ],
    },
}

LABELS = {
    "uz": {
        "updated": "Yangilangan",
        "back": "Bosh sahifa",
        "email": "Email",
        "telegram": "Telegram",
        "other": "Foydalanish shartlari",
        "other_p": "Maxfiylik siyosati",
        "toc": "Mundarija",
    },
    "ru": {
        "updated": "Обновлено",
        "back": "Главная",
        "email": "Email",
        "telegram": "Telegram",
        "other": "Условия использования",
        "other_p": "Политика конфиденциальности",
        "toc": "Содержание",
    },
    "en": {
        "updated": "Last updated",
        "back": "Home",
        "email": "Email",
        "telegram": "Telegram",
        "other": "Terms of Service",
        "other_p": "Privacy Policy",
        "toc": "Contents",
    },
}


def _contact_html(lang: str, email: str, telegram: str) -> str:
    lb = LABELS[lang]
    parts = []
    if email:
        e = html.escape(email)
        parts.append(f'{lb["email"]}: <a href="mailto:{e}">{e}</a>')
    if telegram:
        tgh = html.escape(telegram.lstrip("@"))
        parts.append(f'{lb["telegram"]}: <a href="https://t.me/{tgh}">@{tgh}</a>')
    return " · ".join(parts) or "Kadrix"


def render(kind: str, lang: str, *, email: str = "", telegram: str = "") -> str:
    lang = lang if lang in PRIVACY else "en"
    doc = (PRIVACY if kind == "privacy" else TERMS)[lang]
    lb = LABELS[lang]
    fill = {
        "contact": _contact_html(lang, email, telegram),
        "scopes": '<ul class="scopes">'
        + "".join(f"<li><code>{html.escape(u)}</code></li>" for _, u in SCOPES)
        + "</ul>",
        "yt_terms": YT_TERMS,
        "g_privacy": G_PRIVACY,
        "g_perms": G_PERMS,
        "g_policy": G_POLICY,
    }

    def f(text: str) -> str:
        for k, v in fill.items():
            text = text.replace("{" + k + "}", v)
        return text

    toc, body = [], []
    for i, (h, blocks) in enumerate(doc["sections"], 1):
        sid = f"s{i}"
        toc.append(f'<li><a href="#{sid}">{html.escape(h)}</a></li>')
        out = [f'<h2 id="{sid}">{html.escape(h)}</h2>']
        for b in blocks:
            if isinstance(b, tuple):
                out.append("<ul>" + "".join(f"<li>{f(x)}</li>" for x in b[1]) + "</ul>")
            elif b.startswith("{") and b.endswith("}"):
                out.append(f(b) if b == "{scopes}" else f"<p>{f(b)}</p>")
            else:
                out.append(f"<p>{f(b)}</p>")
        body.append(f"<section>{''.join(out)}</section>")
    other = "terms" if kind == "privacy" else "privacy"
    other_label = lb["other"] if kind == "privacy" else lb["other_p"]
    langs = "".join(
        f'<a href="/{kind}?lang={c}"{' aria-current="true"' if c == lang else ""}>{c.upper()}</a>'
        for c in ("uz", "ru", "en")
    )
    return PAGE.format(
        lang=lang,
        title=html.escape(doc["title"]),
        intro=html.escape(doc["intro"]),
        updated=f"{lb['updated']}: {UPDATED}",
        toc_label=lb["toc"],
        toc="".join(toc),
        body="".join(body),
        langs=langs,
        back=lb["back"],
        other=other,
        other_label=other_label,
    )


PAGE = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Kadrix</title><meta name="description" content="{intro}"><link rel="icon" href="/static/logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/fonts.css"><meta name="theme-color" content="#0B1220">
<style>
:root {{ --bg:#0B1220; --surface:#121C2E; --line:rgba(150,175,210,.14); --text:#EEF3F9; --muted:#9AABC2; --dim:#6F819B; --accent:#1FB6C1; --gold:#F4B740; color-scheme:dark; }}
* {{ box-sizing:border-box; }} html {{ -webkit-text-size-adjust:100%; scrollbar-color:#19253B var(--bg); }}
body {{ margin:0; background:var(--bg); color:var(--text); font:400 17px/1.7 "Onest",system-ui,sans-serif; -webkit-font-smoothing:antialiased; }}
::selection {{ background:var(--gold); color:#1A1204; }} :focus-visible {{ outline:2px solid var(--gold); outline-offset:3px; border-radius:4px; }}
a {{ color:var(--accent); text-underline-offset:3px; text-decoration-thickness:1px; }}
header {{ position:sticky; top:0; background:color-mix(in oklab,var(--bg) 88%,transparent); backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px); border-bottom:1px solid var(--line); z-index:2; }}
header .w {{ display:flex; align-items:center; gap:14px; height:60px; }}
.brand {{ display:flex; gap:10px; align-items:center; color:var(--text); text-decoration:none; font:700 17px/1 "Unbounded",sans-serif; }} .brand img {{ width:28px; height:28px; border-radius:7px; }}
.langs {{ margin-left:auto; display:flex; gap:2px; padding:3px; border-radius:999px; background:var(--surface); border:1px solid var(--line); }}
.langs a {{ color:var(--muted); text-decoration:none; font-size:12.5px; font-weight:600; padding:4px 9px; border-radius:999px; }} .langs a[aria-current="true"] {{ background:#19253B; color:var(--text); }}
.w {{ max-width:1080px; margin:0 auto; padding:0 clamp(16px,4vw,40px); }}
.doc {{ display:grid; grid-template-columns:240px minmax(0,1fr); gap:56px; padding:48px 0 80px; }}
nav.toc {{ position:sticky; top:84px; align-self:start; font-size:14px; }}
nav.toc b {{ display:block; font:600 12px/1 "Unbounded",sans-serif; letter-spacing:.04em; text-transform:uppercase; color:var(--dim); margin-bottom:12px; }}
nav.toc ol {{ margin:0; padding-left:18px; color:var(--dim); display:grid; gap:7px; }} nav.toc a {{ color:var(--muted); text-decoration:none; }} nav.toc a:hover {{ color:var(--text); }}
h1 {{ font:700 clamp(30px,4.4vw,46px)/1.08 "Unbounded",sans-serif; letter-spacing:-.03em; margin:0 0 14px; }}
.intro {{ color:var(--muted); font-size:18.5px; max-width:40em; margin:0 0 8px; }} .upd {{ color:var(--dim); font-size:14px; margin:0 0 28px; }}
article {{ max-width:44em; }}
h2 {{ font:600 21px/1.3 "Unbounded",sans-serif; letter-spacing:-.015em; margin:44px 0 12px; scroll-margin-top:80px; }}
p {{ margin:0 0 14px; }} ul {{ margin:0 0 16px; padding-left:22px; }} li {{ margin:0 0 9px; }} li::marker {{ color:var(--accent); }}
b {{ font-weight:600; }} code {{ font:500 14px/1.5 ui-monospace,Menlo,Consolas,monospace; background:var(--surface); border:1px solid var(--line); padding:2px 7px; border-radius:6px; word-break:break-all; }}
ul.scopes {{ list-style:none; padding:0; display:grid; gap:8px; }}
footer {{ border-top:1px solid var(--line); padding:28px 0 40px; color:var(--dim); font-size:14px; }} footer .w {{ display:flex; gap:20px; flex-wrap:wrap; }} footer a {{ color:var(--muted); text-decoration:none; }}
@media (max-width:860px) {{ .doc {{ grid-template-columns:1fr; gap:24px; padding-top:32px; }} nav.toc {{ position:static; }} }}
</style></head>
<body>
<header><div class="w"><a class="brand" href="/?lang={lang}"><img src="/static/logo.svg" alt="">Kadrix</a><div class="langs">{langs}</div></div></header>
<main class="w doc">
<nav class="toc" aria-label="{toc_label}"><b>{toc_label}</b><ol>{toc}</ol></nav>
<article><h1>{title}</h1><p class="intro">{intro}</p><p class="upd">{updated}</p>{body}</article>
</main>
<footer><div class="w"><a href="/?lang={lang}">{back}</a><a href="/{other}?lang={lang}">{other_label}</a><span style="margin-left:auto">© 2026 Kadrix</span></div></footer>
</body></html>"""
