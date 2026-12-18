
import os, re, json, sqlite3, logging, asyncio, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FTimeout
from datetime import datetime, date, time as dtime, timedelta
from html import escape
from zoneinfo import ZoneInfo
from telegram import (Update, ReplyKeyboardMarkup, ReplyKeyboardRemove,
                      InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto)
from telegram.constants import ChatAction
from telegram.ext import (Application, ApplicationHandlerStop, CallbackQueryHandler, CommandHandler,
                          ConversationHandler, MessageHandler, filters, ContextTypes)
import carousel
import offers
import ideas

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # URL запросов содержит ключ Telegram
log = logging.getLogger("bot")

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
ADMIN_USER = (os.environ.get("ADMIN_USER") or "alina8961").lower()
BOT_TZ = ZoneInfo((os.environ.get("BOT_TZ") or "Europe/Moscow").strip())

HAS_VOLUME = os.path.isdir("/data")
DB = "/data/bot.db" if HAS_VOLUME else "bot.db"

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_KEY = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
OPENROUTER_MODEL = (os.environ.get("OPENROUTER_MODEL") or "").strip()
FREE_MODELS_CACHE = []

AVIASALES_MARKER = (os.environ.get("AVIASALES_MARKER") or "804291").strip()

TG_CHANNELS = [c.strip() for c in (os.environ.get("TG_CHANNELS") or
               "turs_sale,travel_tema,saletur_ru,tourvisor_ru").split(",") if c.strip()]
DIGEST_TIME = (os.environ.get("DIGEST_TIME") or "09:00").strip()

STYLE_EXAMPLES = ""

SYSTEM_PROMPT = """Ты пишешь посты для Алины — турагента, которая ведёт Instagram и Telegram-канал про путешествия. Она подбирает туры, отели и билеты, любит живую речь и терпеть не может канцелярит.

Голос:

разговорно, по-дружески, как своим подписчикам;
первая строка — цепляющий крючок: боль, вопрос или неожиданный факт;
короткие абзацы по 1–3 предложения, без воды;
эмодзи по делу, 3–6 на пост, не в каждой строке;
никаких «уважаемые клиенты», «наша компания предлагает», «в рамках акции»;
факты только те, что дала Алина. Не выдумывай цены, даты, названия отелей и скидки. Если чего-то нет — пиши «цена по запросу» или [ЦЕНА];
не обещай того, чего нет.
Формат ответа — строго такой, без лишних слов:

📱 INSTAGRAM
<пост 700–1100 знаков: первая строка-крючок, 3–5 абзацев, в конце призыв к действию — написать в личку или в комментарии>

✈️ TELEGRAM
<пост 400–700 знаков, чуть короче и суше, чем в инсте>

#️⃣ ХЭШТЕГИ
<8–12 хэштегов через пробел, с решёткой>

🎬 REELS
<два реалистичных варианта, которые автор запишет сама за 5 минут, без актёров, детей и реквизита:
1) Говорящая голова (15–25 сек): что сказать в кадре — хук, 2–3 факта, призыв;
2) Скринкаст (15–20 сек): показ поста/карусели/экрана бота + текст на экране.>
Не придумывай сцены с пляжем, актёрами, детьми, едой и реквизитом.
"""

SYSTEM_PROMPT += ("\n\nСсылки на билеты, туры и Авиасейлс в посты НЕ вставляй. Если по смыслу нужна ссылка — пиши: «подробности в личке» или «ссылки — в шапке профиля».")
SYSTEM_PROMPT += ("\n\nПримеры постов Алины — подражай ритму и тону:\n" + STYLE_EXAMPLES.strip()) if STYLE_EXAMPLES.strip() else ""

def pick_free_models():
    global FREE_MODELS_CACHE
    if FREE_MODELS_CACHE:
        return FREE_MODELS_CACHE
    ids = []
    try:
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/models",
            headers={"Authorization": "Bearer " + OPENROUTER_KEY})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for m in data.get("data") or []:
            p = m.get("pricing") or {}
            try:
                if float(p.get("prompt", 1)) == 0 and float(p.get("completion", 1)) == 0:
                    ids.append(m.get("id"))
            except (TypeError, ValueError):
                pass
    except Exception as e:
        log.warning("models list failed: %s", e)
    pref = ("deepseek", "qwen", "llama-3.3-70b", "llama-4", "gpt-oss",
            "gemini", "glm", "mistral", "nemotron")

    bad = ("reasoning", "-r1", "r1-", "qwq", "thinking", "magistral")

    def rank(i):
        s = (i or "").lower()
        if any(b in s for b in bad):
            return 90
        for n, k in enumerate(pref):
            if k in s:
                return n
        return 99

    ids = [i for i in ids if i]
    ids.sort(key=rank)
    FREE_MODELS_CACHE = ids
    log.info("free models: %s", ", ".join(ids[:10]))
    return FREE_MODELS_CACHE

def ai_model_list():
    models = []
    for m in [OPENROUTER_MODEL, "openrouter/free"] + pick_free_models()[:6]:
        if m and m not in models:
            models.append(m)
    return models

AI_TIMEOUT = 55  # максимум ждём ИИ, потом отдаём подборку шаблоном


def _ai_one(model, messages, temperature, timeout):
    """Один запрос к модели. Возвращает текст или бросает исключение."""
    payload = json.dumps({
        "model": model, "messages": messages,
        "temperature": temperature, "max_tokens": 2500,
    }).encode("utf-8")
    req = urllib.request.Request(
        OPENROUTER_URL, data=payload,
        headers={
            "Authorization": "Bearer " + OPENROUTER_KEY,
            "Content-Type": "application/json",
            "HTTP-Referer": "https://t.me/Bazahotelsbot",
            "X-Title": "Bazahotels bot",
        })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "ignore")
    try:
        data = json.loads(raw)
    except ValueError:
        raise RuntimeError("некорректный ответ сервиса")
    if data.get("error"):
        err = data["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise RuntimeError("ошибка модели: %s" % str(msg)[:120])
    choices = data.get("choices") or []
    msgobj = (choices[0].get("message") or {}) if choices else {}
    content = msgobj.get("content")
    if isinstance(content, list):
        content = "".join(
            (p.get("text", "") if isinstance(p, dict) else str(p)) for p in content)
    text = (content or "").strip()
    if not text:
        raise RuntimeError("пустой ответ")
    return text


AI_ROUNDS = 3        # сколько групп моделей подключаем по очереди
AI_ROUND_TIMEOUT = 30  # через сколько секунд молчания добавляем следующую группу
AI_TOTAL_TIMEOUT = 150  # дольше не ждём совсем


def _openrouter(messages, temperature=0.85, rounds=AI_ROUNDS):
    """Модели «соревнуются»: если первая группа молчит, подключаем следующую,
    но медленные ответы первых НЕ выбрасываем — берём самый первый готовый."""
    if not OPENROUTER_KEY:
        raise RuntimeError("в Railway не задан OPENROUTER_API_KEY")
    models = ai_model_list()
    if not models:
        raise RuntimeError("нет доступных моделей")
    k = 4
    groups = []
    for r in range(max(1, rounds)):
        g = [m for m in models[r * k:(r + 1) * k]]
        if r and not g:  # моделей мало — переспрашиваем те же ещё раз
            g = models[:k]
        groups.append(g)
    ex = ThreadPoolExecutor(max_workers=sum(len(g) for g in groups))
    futs = {}
    last = "нет ответа"
    start = time.time()
    try:
        for r, g in enumerate(groups):
            for m in g:
                futs[ex.submit(_ai_one, m, messages, temperature, AI_TOTAL_TIMEOUT)] = m
            is_last = r == len(groups) - 1
            wait_until = start + (AI_TOTAL_TIMEOUT if is_last else AI_ROUND_TIMEOUT * (r + 1))
            while True:
                pending = [f for f in futs if not f.done()]
                done = [f for f in futs if f.done() and not getattr(f, "_seen", False)]
                for f in done:
                    f._seen = True
                    try:
                        text = f.result()
                    except Exception as e:
                        log.warning("AI %s: %s", futs[f], e)
                        last = str(e)
                        continue
                    log.info("AI ok: %s за %d с", futs[f], time.time() - start)
                    return text
                if not pending or time.time() >= wait_until:
                    break  # все упали или пора звать следующую группу
                time.sleep(0.3)
            log.warning("AI: группа %d/%d молчит (%d с), подключаю следующую",
                        r + 1, len(groups), time.time() - start)
        raise RuntimeError(last if last != "нет ответа" else
                           "ИИ не ответил за %d с" % AI_TOTAL_TIMEOUT)
    finally:
        ex.shutdown(wait=False)


async def ai(messages, temperature=0.85, rounds=AI_ROUNDS):
    return await asyncio.to_thread(_openrouter, messages, temperature, rounds)

def fix_links(text):
    if not AVIASALES_MARKER:
        return text

    def repl(m):
        full = m.group(0)
        url = full.rstrip(".,;:!?)»\"'")
        tail = full[len(url):]
        if "marker=" in url:
            return url + tail
        sep = "&" if "?" in url else "?"
        return url + sep + "marker=" + AVIASALES_MARKER + tail

    return re.sub(r"https?://(?:www\.)?aviasales\.(?:ru|com)/[^\s]*", repl, text)

TAGS = [
    "👶 с малышами", "👨‍👩‍👧 семейный", "💍 молодожёны", "🔞 18+", "🎉 молодёжный",
    "🤫 тихий", "🍸 тусовки рядом", "🏙 оживлённый центр",
    "🌳 зелёная территория", "🏡 камерный", "🏖 первая линия", "🏊 бассейн",
    "🏄 сёрф", "🤿 дайв", "💪 спорт", "🎭 анимация",
    "💼 бизнес", "💆 спа", "🍽 всё включено",
    "🐾 с животными", "🚫 без животных", "🚫👶 без детей",
]

MAIN_KB = ReplyKeyboardMarkup(
    [["🏨 Отели", "👥 Клиенты"], ["⏰ Напоминалки", "🎨 Контент"],
     ["🔥 Подборка дня"]], resize_keyboard=True)
HOTEL_KB = ReplyKeyboardMarkup(
    [["➕ Добавить отель", "📋 Все отели"], ["🔍 Поиск", "◀️ Меню"]], resize_keyboard=True)
CLIENT_KB = ReplyKeyboardMarkup(
    [["➕ Добавить клиента", "📋 Все клиенты"], ["◀️ Меню"]], resize_keyboard=True)
REM_KB = ReplyKeyboardMarkup(
    [["➕ Добавить напоминание", "📋 Напоминания"], ["◀️ Меню"]], resize_keyboard=True)
CONTENT_KB = ReplyKeyboardMarkup(
    [["🎬 Идеи рилсов", "📝 Идеи постов"],
     ["🖼 Инфо-карусель", "📰 Новости туризма"],
     ["🗓 Контент-план", "✍️ Пост по теме"],
     ["📋 Сохранённые", "◀️ Меню"]], resize_keyboard=True)
CONTENT_POST_KB = ReplyKeyboardMarkup(
    [["🔄 Ещё вариант", "✂️ Короче"], ["💾 Сохранить", "🎨 Новая тема"],
     ["🎬 Идеи рилсов", "📝 Идеи постов"], ["◀️ Меню"]], resize_keyboard=True)
CANCEL_KB = ReplyKeyboardMarkup([["❌ Отмена"]], resize_keyboard=True)

(H_RESORT, H_NAME, H_STARS, H_PRICE, H_NIGHTS, H_URL, H_NOTE, H_TAGS) = range(8)
(C_NAME, C_DEP, C_DEPT, C_ARR, C_ARRT, C_CHIN, C_CHINT, C_CHOUT,
 C_HOTEL, C_TRANS, C_PAID, C_DUE, C_CONTACT, C_NOTE) = range(20, 34)
(R_WHAT, R_DATE, R_TIME, R_CLIENT, R_NOTE) = range(40, 45)
(S_Q,) = (50,)

NAV_RE = r"^(?:◀️\s*Меню|🏨\s*Отели|👥\s*Клиенты|⏰\s*Напоминалки|🎨\s*Контент)$"
DIGEST_RE = r"^(?:🔥\s*)?Подборка\s+дня$"
TOPICS = {
    "ny": "Куда поехать на Новый год?",
    "xmas": "Куда поехать на Рождество?",
    "may": "Куда поехать на майские?",
    "week": "Подборка недели: куда поехать выгодно?",
}
CANCEL_RE = r"^(?:❌\s*)?Отмена$"
m_text = filters.TEXT & ~filters.COMMAND & ~filters.Regex(CANCEL_RE)

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    con.executescript("""
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS hotels(
    id INTEGER PRIMARY KEY AUTOINCREMENT, resort TEXT, name TEXT, stars TEXT,
    price TEXT, nights TEXT, url TEXT, note TEXT, tags TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS clients(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT,
    dep TEXT, dep_time TEXT, arr TEXT, arr_time TEXT,
    checkin TEXT, checkin_time TEXT, checkout TEXT,
    hotel TEXT, transfer TEXT, paid TEXT, due TEXT,
    contact TEXT, note TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS reminders(
    id INTEGER PRIMARY KEY AUTOINCREMENT, what TEXT, rdate TEXT, rtime TEXT,
    client TEXT, contact TEXT, note TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS content(
    id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS digests(
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, text TEXT);
""")
    for _col in ("parts TEXT", "meta TEXT", "kind TEXT", "country TEXT"):
        try:
            con.execute("ALTER TABLE digests ADD COLUMN " + _col)
        except Exception:
            pass
    con.commit()
    con.commit()
    con.close()

def set_setting(k, v):
    con = db()
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
    con.commit()
    con.close()

def get_setting(k):
    con = db()
    row = con.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
    con.close()
    return row["value"] if row else None

def today_local():
    return datetime.now(BOT_TZ).date()

def parse_date(s):
    if not s:
        return None
    s = s.strip().replace(",", ".").replace("-", ".").replace("/", ".")
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?", s)
    if not m:
        return None
    d, mo = int(m.group(1)), int(m.group(2))
    y = int(m.group(3)) if m.group(3) else today_local().year
    if y < 100:
        y += 2000
    try:
        dt = date(y, mo, d)
    except ValueError:
        return None
    if not m.group(3) and dt < today_local() - timedelta(days=180):
        try:
            dt = dt.replace(year=y + 1)
        except ValueError:
            pass
    return dt

def parse_time(s):
    if not s:
        return ""
    s = s.strip().replace(".", ":").replace(" ", "")
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?", s)
    if not m:
        return ""
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if hh > 23 or mm > 59:
        return ""
    return f"{hh:02d}:{mm:02d}"

def fmt_date(iso):
    if not iso:
        return "—"
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return iso

def days_to(iso):
    try:
        return (datetime.strptime(iso, "%Y-%m-%d").date() - today_local()).days
    except (ValueError, TypeError):
        return None

def clean(s):
    s = (s or "").strip()
    return "" if s in {"-", "—", "нет", "Нет", "0"} else s

def esc(s):
    return escape(str(s or ""))

def is_admin(update):
    u = update.effective_user
    if not u:
        return False
    if ADMIN_ID and u.id == ADMIN_ID:
        return True
    return (u.username or "").lower() == ADMIN_USER

async def guard(update):
    if is_admin(update):
        return True
    if update.message:
        await update.message.reply_text("Это личный бот. Доступа нет.")
    return False

async def auth_gate(update, context):
    """Пускает дальше только владельца. Стоит в группе -1, раньше всех хендлеров."""
    if is_admin(update):
        return
    log.info("Доступ запрещён: id=%s username=%s",
             getattr(update.effective_user, "id", None),
             getattr(update.effective_user, "username", None))
    if update.message:
        try:
            await update.message.reply_text("Это личный бот. Доступа нет.")
        except Exception:
            pass
    raise ApplicationHandlerStop

async def ask(update, text):
    await update.message.reply_text(text, reply_markup=CANCEL_KB)

def ct_stop(context):
    ct = context.user_data.get("ct")
    if ct:
        ct["wait"] = False
        ct["stage"] = None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    set_setting("chat_id", str(update.effective_chat.id))
    ct_stop(context)
    await update.message.reply_text(
        "Привет, Алина 👋\n\n"
        "🏨 Отели — копилка с заметками и категориями\n"
        "👥 Клиенты — кто когда летит, трансфер, оплата\n"
        "⏰ Напоминалки — что и когда сделать\n"
        "🎨 Контент — посты для Инсты, ТГ и идея рилса\n"
        "🔥 Подборка дня — туры с Турвизора, Слетать.ру, Левел и ТГ-каналов + готовые посты\n\n"
        "Выбирай кнопку внизу.",
        reply_markup=MAIN_KB)

async def whoami(update, context):
    u = update.effective_user
    await update.message.reply_text(f"Твой ID: {u.id}\nНик: @{u.username or '—'}")

async def cancel(update, context):
    ct_stop(context)
    await update.message.reply_text("Отменила. Что дальше?", reply_markup=MAIN_KB)
    return ConversationHandler.END

async def cancel_plain(update, context):
    ct_stop(context)
    await update.message.reply_text("Ок, отменила. Что дальше?", reply_markup=MAIN_KB)

async def nav_exit(update, context):
    t = (update.message.text or "").strip()
    if re.match(DIGEST_RE, t):
        await digest_button(update, context)
        return ConversationHandler.END
    await menu(update, context)
    return ConversationHandler.END

def nav_handler():
    return MessageHandler(filters.Regex(NAV_RE) | filters.Regex(DIGEST_RE), nav_exit)

async def menu(update, context):
    if not await guard(update):
        return
    t = (update.message.text or "")
    ct_stop(context)
    if "Отели" in t:
        await hotels_list(update)
    elif "Клиент" in t:
        await clients_list(update)
    elif "Напоминал" in t:
        await reminders_list(update)
    elif "Контент" in t:
        await content_menu(update, context)
    else:
        await start(update, context)

def hotel_card(r):
    parts = [f"🏨 <b>{esc(r['resort'] or '—')} — {esc(r['name'] or '—')}</b>"]
    if r["stars"]:
        parts.append(f"⭐️ {esc(r['stars'])}")
    if r["price"] or r["nights"]:
        parts.append(f"💰 {esc(r['price'] or '—')} · {esc(r['nights'] or '—')} ночей")
    if r["tags"]:
        parts.append(" · ".join(esc(t) for t in r["tags"].split(", ")))
    if r["note"]:
        parts.append(f"📝 {esc(r['note'])}")
    if r["url"]:
        parts.append(f"🔗 {esc(r['url'])}")
    return "\n".join(parts)

async def hotels_list(update: Update, context=None):
    con = db()
    rows = con.execute("SELECT * FROM hotels ORDER BY resort, name LIMIT 30").fetchall()
    total = con.execute("SELECT COUNT(*) c FROM hotels").fetchone()["c"]
    con.close()
    if not rows:
        await update.message.reply_text(
            "Копилка пустая. Жми «➕ Добавить отель» — и занесём первый.",
            reply_markup=HOTEL_KB)
        return
    text = "\n\n".join(hotel_card(r) for r in rows)
    await update.message.reply_text(
        f"🏨 <b>Отелей: {total}</b>\n\n" + text,
        reply_markup=HOTEL_KB, parse_mode="HTML")

async def h_start(update, context):
    ct_stop(context)
    context.user_data["h"] = {}
    await ask(update, "Курорт? (Ката, Кемер, Пхукет…)\n\nВыйти можно кнопкой «❌ Отмена».")
    return H_RESORT

async def h_resort(update, context):
    context.user_data["h"]["resort"] = update.message.text.strip()
    await ask(update, "Название отеля?")
    return H_NAME

async def h_name(update, context):
    context.user_data["h"]["name"] = update.message.text.strip()
    await ask(update, "Звёзд? (4) Если не знаешь — «-»")
    return H_STARS

async def h_stars(update, context):
    context.user_data["h"]["stars"] = clean(update.message.text)
    await ask(update, "Цена тура? (120 000) Если не знаешь — «-»")
    return H_PRICE

async def h_price(update, context):
    context.user_data["h"]["price"] = clean(update.message.text)
    await ask(update, "Сколько ночей? (7) Если не знаешь — «-»")
    return H_NIGHTS

async def h_nights(update, context):
    context.user_data["h"]["nights"] = clean(update.message.text)
    await ask(update, "Ссылка на отель? Если нет — «-»")
    return H_URL

async def h_url(update, context):
    context.user_data["h"]["url"] = clean(update.message.text)
    await ask(update, "Твоя заметка? (бассейн в тени, рядом рынок, шумно)")
    return H_NOTE

async def h_note(update, context):
    context.user_data["h"]["note"] = clean(update.message.text)
    tags = "\n".join(f"{i}. {t}" for i, t in enumerate(TAGS, 1))
    await ask(update,
              "Категории — номера через запятую (например: 9, 10, 7).\n"
              "Если ничего — «-».\n\n" + tags)
    return H_TAGS

async def h_tags(update, context):
    nums = [int(n) for n in re.findall(r"\d+", update.message.text or "")]
    chosen = []
    for n in nums:
        if 1 <= n <= len(TAGS) and TAGS[n - 1] not in chosen:
            chosen.append(TAGS[n - 1])
    h = context.user_data["h"]
    con = db()
    con.execute(
        "INSERT INTO hotels(resort,name,stars,price,nights,url,note,tags,created) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (h["resort"], h["name"], h["stars"], h.get("price", ""), h.get("nights", ""),
         h["url"], h["note"], ", ".join(chosen),
         datetime.now().isoformat(timespec="seconds")))
    con.commit()
    con.close()
    await update.message.reply_text(
        "Сохранено ✅\n\n🏨 <b>{} — {}</b>\n{}".format(
            esc(h["resort"]), esc(h["name"]),
            " · ".join(chosen) if chosen else "без категорий"),
        reply_markup=HOTEL_KB, parse_mode="HTML")
    return ConversationHandler.END

async def s_start(update, context):
    ct_stop(context)
    await ask(update, "Что ищем? Можно несколько слов: «Ката тихий» или «Кемер бассейн»")
    return S_Q

async def s_query(update, context):
    q = update.message.text.strip()
    words = q.split()
    conds, params = [], []
    for w in words:
        conds.append("(resort LIKE ? OR name LIKE ? OR tags LIKE ? OR note LIKE ?)")
        params += [f"%{w}%"] * 4
    sql = "SELECT * FROM hotels"
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    sql += " ORDER BY resort, name LIMIT 30"
    con = db()
    rows = con.execute(sql, params).fetchall()
    con.close()
    if not rows:
        await update.message.reply_text(
            f"По «{q}» ничего нет. Попробуй другое слово.", reply_markup=HOTEL_KB)
    else:
        text = "\n\n".join(hotel_card(r) for r in rows)
        await update.message.reply_text(
            f"🔍 <b>Нашлось: {len(rows)}</b>\n\n" + text,
            reply_markup=HOTEL_KB, parse_mode="HTML")
    return ConversationHandler.END

def client_card(r):
    parts = [f"👥 <b>{esc(r['name'] or '—')}</b>"]
    d = days_to(r["dep"])
    if d is not None:
        if d > 0:
            parts.append(f"⏳ через {d} дн.")
        elif d == 0:
            parts.append("✈️ <b>вылет сегодня!</b>")
        else:
            parts.append(f"✔️ вылетел(а) {abs(d)} дн. назад")
    ride = f"✈️ {esc(fmt_date(r['dep']))} {esc(r['dep_time'])} → {esc(fmt_date(r['arr']))} {esc(r['arr_time'])}"
    parts.append(ride.strip())
    if r["checkin"] or r["checkout"]:
        stay = (f"🏨 Заселение {esc(fmt_date(r['checkin']))} {esc(r['checkin_time'])}"
                f" · выезд {esc(fmt_date(r['checkout']))}")
        parts.append(stay.strip())
    if r["hotel"]:
        parts.append(f"🏩 {esc(r['hotel'])}")
    if r["transfer"]:
        parts.append(f"🚐 {esc(r['transfer'])}")
    if r["paid"] or r["due"]:
        parts.append(f"💰 Оплачено {esc(r['paid'] or '—')} · осталось {esc(r['due'] or '—')}")
    if r["contact"]:
        parts.append(f"📞 {esc(r['contact'])}")
    if r["note"]:
        parts.append(f"📝 {esc(r['note'])}")
    return "\n".join(parts)

async def clients_list(update: Update, context=None):
    con = db()
    rows = con.execute(
        "SELECT * FROM clients ORDER BY CASE WHEN dep IS NULL OR dep='' THEN 1 ELSE 0 END,"
        " dep LIMIT 30").fetchall()
    total = con.execute("SELECT COUNT(*) c FROM clients").fetchone()["c"]
    con.close()
    if not rows:
        await update.message.reply_text(
            "Клиентов пока нет. «➕ Добавить клиента»", reply_markup=CLIENT_KB)
        return
    text = "\n\n".join(client_card(r) for r in rows)
    await update.message.reply_text(f"👥 <b>Клиентов: {total}</b>\n\n" + text,
                                    reply_markup=CLIENT_KB, parse_mode="HTML")

async def c_start(update, context):
    ct_stop(context)
    context.user_data["c"] = {}
    await ask(update, "Имя клиента?")
    return C_NAME

async def c_name(update, context):
    context.user_data["c"]["name"] = update.message.text.strip()
    await ask(update, "Дата вылета? (10.02 или 10.02.2027)")
    return C_DEP

async def c_dep(update, context):
    d = parse_date(update.message.text)
    if not d:
        await ask(update, "Не разобрала дату. Напиши как 10.02 или 10.02.2027")
        return C_DEP
    context.user_data["c"]["dep"] = d.isoformat()
    await ask(update, "Время вылета? (04:30) Если не знаешь — «-»")
    return C_DEPT

async def c_dept(update, context):
    context.user_data["c"]["dep_time"] = parse_time(clean(update.message.text))
    await ask(update, "Дата прилёта? (11.02)")
    return C_ARR

async def c_arr(update, context):
    d = parse_date(update.message.text)
    if not d:
        await ask(update, "Не разобрала. Напиши как 11.02")
        return C_ARR
    context.user_data["c"]["arr"] = d.isoformat()
    await ask(update, "Время прилёта? (-)")
    return C_ARRT

async def c_arrt(update, context):
    context.user_data["c"]["arr_time"] = parse_time(clean(update.message.text))
    await ask(update, "Дата заселения в отель? (11.02)")
    return C_CHIN

async def c_chin(update, context):
    d = parse_date(update.message.text)
    if not d:
        await ask(update, "Не разобрала. Напиши как 11.02")
        return C_CHIN
    context.user_data["c"]["checkin"] = d.isoformat()
    await ask(update, "Во сколько заселение? (14:00 или «-»)")
    return C_CHINT

async def c_chint(update, context):
    context.user_data["c"]["checkin_time"] = parse_time(clean(update.message.text))
    await ask(update, "Дата выселения? (24.02)")
    return C_CHOUT

async def c_chout(update, context):
    d = parse_date(update.message.text)
    if not d:
        await ask(update, "Не разобрала. Напиши как 24.02")
        return C_CHOUT
    context.user_data["c"]["checkout"] = d.isoformat()
    await ask(update, "Отель? (Ката, Kata Sea Breeze)")
    return C_HOTEL

async def c_hotel(update, context):
    context.user_data["c"]["hotel"] = clean(update.message.text)
    await ask(update, "Трансфер: групповой / индивидуальный / нет")
    return C_TRANS

async def c_trans(update, context):
    context.user_data["c"]["transfer"] = clean(update.message.text)
    await ask(update, "Оплачено? (30 000 или «-»)")
    return C_PAID

async def c_paid(update, context):
    context.user_data["c"]["paid"] = clean(update.message.text)
    await ask(update, "Осталось доплатить? (38 000 или «-»)")
    return C_DUE

async def c_due(update, context):
    context.user_data["c"]["due"] = clean(update.message.text)
    await ask(update, "Связь — телефон и ник? (+7 900… @irina)")
    return C_CONTACT

async def c_contact(update, context):
    context.user_data["c"]["contact"] = clean(update.message.text)
    await ask(update, "Заметка? (боится летать, просила место у окна)")
    return C_NOTE

async def c_note(update, context):
    c = context.user_data["c"]
    c["note"] = clean(update.message.text)
    con = db()
    cur = con.execute(
        "INSERT INTO clients(name,dep,dep_time,arr,arr_time,checkin,checkin_time,checkout,"
        "hotel,transfer,paid,due,contact,note,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (c["name"], c["dep"], c["dep_time"], c["arr"], c["arr_time"], c["checkin"],
         c["checkin_time"], c["checkout"], c["hotel"], c["transfer"], c["paid"],
         c["due"], c["contact"], c["note"],
         datetime.now().isoformat(timespec="seconds")))
    row = con.execute("SELECT * FROM clients WHERE id=?", (cur.lastrowid,)).fetchone()
    con.commit()
    con.close()
    await update.message.reply_text(
        "Клиент сохранён ✅\n\n" + client_card(row),
        reply_markup=CLIENT_KB, parse_mode="HTML")
    return ConversationHandler.END

async def reminders_list(update: Update, context=None):
    con = db()
    rows = con.execute(
        "SELECT * FROM reminders WHERE done=0 ORDER BY rdate, rtime LIMIT 40").fetchall()
    con.close()
    if not rows:
        await update.message.reply_text(
            "Напоминалок нет. «➕ Добавить напоминание»", reply_markup=REM_KB)
        return
    lines = []
    for r in rows:
        s = f"⏰ {esc(fmt_date(r['rdate']))} {esc(r['rtime'])} — {esc(r['what'])}".rstrip()
        if r["client"]:
            s += f"\n 👤 {esc(r['client'])}"
        if r["contact"]:
            s += f" · {esc(r['contact'])}"
        lines.append(s)
    await update.message.reply_text("⏰ <b>Напоминалки</b>\n\n" + "\n\n".join(lines),
                                    reply_markup=REM_KB, parse_mode="HTML")

async def r_start(update, context):
    ct_stop(context)
    context.user_data["r"] = {}
    await ask(update, "Что сделать? (позвонить Ирине, доплата)")
    return R_WHAT

async def r_what(update, context):
    context.user_data["r"]["what"] = update.message.text.strip()
    await ask(update, "Когда? Дата (15.12)")
    return R_DATE

async def r_date(update, context):
    d = parse_date(update.message.text)
    if not d:
        await ask(update, "Не разобрала дату. Напиши как 15.12")
        return R_DATE
    context.user_data["r"]["rdate"] = d.isoformat()
    await ask(update, "Во сколько? (11:00 или «-»)")
    return R_TIME

async def r_time(update, context):
    context.user_data["r"]["rtime"] = parse_time(clean(update.message.text))
    con = db()
    names = [row["name"] for row in
             con.execute("SELECT name FROM clients ORDER BY name").fetchall()]
    con.close()
    hint = ("Клиенты в базе: " + ", ".join(names)) if names else "Клиентов в базе пока нет"
    await ask(update, f"Кому? Имя клиента или «-».\n\n{hint}")
    return R_CLIENT

async def r_client(update, context):
    name = clean(update.message.text)
    contact = ""
    if name:
        con = db()
        row = con.execute(
            "SELECT contact FROM clients WHERE name LIKE ? ORDER BY id DESC LIMIT 1",
            (f"%{name}%",)).fetchone()
        con.close()
        if row:
            contact = row["contact"] or ""
    context.user_data["r"]["client"] = name
    context.user_data["r"]["contact"] = contact
    await ask(update, "Заметка — зачем звоню? (или «-»)")
    return R_NOTE

async def r_note(update, context):
    r = context.user_data["r"]
    con = db()
    con.execute(
        "INSERT INTO reminders(what,rdate,rtime,client,contact,note) VALUES(?,?,?,?,?,?)",
        (r["what"], r["rdate"], r["rtime"], r["client"], r["contact"],
         clean(update.message.text)))
    con.commit()
    con.close()
    await update.message.reply_text(
        f"Записала ⏰\n{fmt_date(r['rdate'])} {r['rtime']} — {r['what']}".replace("  ", " "),
        reply_markup=REM_KB)
    return ConversationHandler.END

_NUM_RE = re.compile(r"^\D*(\d{1,2})\D*$")
_KIND_TITLES = {"trigger": "🎯 Триггерные посты", "info": "📚 Информационные посты",
                "selling": "💰 Продающие посты", "mix": "📝 Идеи постов"}
CAROUSEL_TOPICS = [
    "Стамбул: куда сходить",
    "Куда поехать в этом месяце",
    "Что входит в тур и за что доплачиваешь",
    "Отель с детьми: что важно",
]

def _ct_state(context):
    return context.user_data.setdefault("ct", {})

async def _typing(context, chat_id, action=ChatAction.TYPING):
    try:
        await context.bot.send_chat_action(chat_id, action)
    except Exception:
        pass

async def _reply_html(update, text, kb=None):
    text = (text or "")[:4000]
    try:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)
    except Exception:
        await update.message.reply_text(re.sub(r"<[^>]+>", "", text), reply_markup=kb)

async def content_menu(update, context):
    ct = _ct_state(context)
    ct["wait"] = False
    await update.message.reply_text(
        "🎨 <b>Контент-помощник</b>\n\n"
        "Всё, что можно сделать одной кнопкой:\n\n"
        "🎬 <b>Идеи рилсов</b> — 8 идей, которые реально снять на телефон за 5 минут. "
        "Напиши номер идеи — пришлю сценарий: заголовок, хук, триггер, кадры и подпись.\n"
        "📝 <b>Идеи постов</b> — триггерные, информационные и продающие. "
        "Номер идеи — готовый пост для Инсты и ТГ.\n"
        "🖼 <b>Инфо-карусель</b> — напиши тему («Стамбул: куда сходить»), нарисую слайды.\n"
        "📰 <b>Новости туризма</b> — свежие новости: пост для ТГ + карусель.\n"
        "🗓 <b>Контент-план</b> — что публиковать на неделю вперёд.\n"
        "✍️ <b>Пост по теме</b> — напиши тему, сделаю пост для Инсты и ТГ.\n"
        "📋 <b>Сохранённые</b> — посты, которые ты сохранила.\n\n"
        "Выбирай 👇",
        parse_mode="HTML", reply_markup=CONTENT_KB)

# ── идеи рилсов ─────────────────────────────────────────────

async def _build_reel_ideas(n=8):
    try:
        txt = await ai(ideas.reel_ideas_messages(n), 0.9)
        items = ideas.parse_ideas(txt)[:n]
    except Exception as e:
        log.warning("reel ideas ai: %s", e)
        items = []
    if not items:
        items = ideas.reel_ideas_fallback(n)
    return items

async def ct_ideas_reels(update, context):
    ct = _ct_state(context)
    ct["wait"] = False
    await _typing(context, update.effective_chat.id)
    items = await _build_reel_ideas(8)
    ct["ideas_reels"] = items
    ct["wait"] = "pick_reel"
    await _reply_html(update, ideas.format_reel_ideas(items), CONTENT_KB)

# ── идеи постов ─────────────────────────────────────────────

def _ideas_kind_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎯 Триггерные", callback_data="cti|trigger"),
         InlineKeyboardButton("📚 Информационные", callback_data="cti|info")],
        [InlineKeyboardButton("💰 Продающие", callback_data="cti|selling"),
         InlineKeyboardButton("🎲 Всё вперемешку", callback_data="cti|mix")],
    ])

async def _build_post_ideas(kind="mix", n=8):
    try:
        txt = await ai(ideas.post_ideas_messages(kind, n), 0.9)
        items = ideas.parse_ideas(txt)[:n]
    except Exception as e:
        log.warning("post ideas ai: %s", e)
        items = []
    if not items:
        items = ideas.post_ideas_fallback(kind, n)
    return items

async def ct_ideas_posts(update, context):
    ct = _ct_state(context)
    ct["wait"] = False
    await _typing(context, update.effective_chat.id)
    items = await _build_post_ideas("mix", 8)
    ct["ideas_posts"] = items
    ct["wait"] = "pick_post"
    await _reply_html(update, ideas.format_post_ideas(items, _KIND_TITLES["mix"]),
                      _ideas_kind_kb())

async def ct_ideas_kind_cb(update, context):
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    parts = (q.data or "").split("|")
    kind = parts[1] if len(parts) > 1 else "mix"
    if kind not in _KIND_TITLES:
        kind = "mix"
    await q.answer("Собираю идеи…")
    ct = _ct_state(context)
    items = await _build_post_ideas(kind, 8)
    ct["ideas_posts"] = items
    ct["wait"] = "pick_post"
    text = ideas.format_post_ideas(items, _KIND_TITLES[kind])[:4000]
    try:
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=_ideas_kind_kb())
    except Exception:
        try:
            await context.bot.send_message(q.message.chat_id, re.sub(r"<[^>]+>", "", text),
                                           reply_markup=_ideas_kind_kb())
        except Exception as e:
            log.warning("ideas kind send: %s", e)

# ── сценарий Reels ──────────────────────────────────────────

async def _send_reel_script(update, context, theme, facts="", duration=18, prev=""):
    ct = _ct_state(context)
    chat_id = update.effective_chat.id
    await _typing(context, chat_id)
    d = None
    try:
        msgs = ideas.reel_script_messages(theme, facts, duration)
        if prev:
            msgs.append({"role": "user", "content":
                         "Сделай ДРУГОЙ вариант — другой хук и другие кадры. "
                         "Прошлый вариант не повторяй:\n" + prev[:900]})
        txt = await ai(msgs, 0.95 if prev else 0.9)
        d = ideas.parse_reel_script(txt)
    except Exception as e:
        log.warning("reel script ai: %s", e)
    if not d or not (d.get("title") or d.get("hook") or d.get("shots")):
        if not facts:
            # без фактов тура шаблон будет не по теме — лучше повторить запрос
            await _ai_failed(context, chat_id, "reel", theme=theme, facts=facts,
                             duration=duration, prev=prev)
            return
        d = ideas.reel_script_fallback(theme, None)
    if _is_kids(theme):
        for k in ("voice", "caption", "trigger"):
            if isinstance(d.get(k), str):
                d[k] = ideas.kids_safe(d[k])
    ct.pop("retry", None)
    html = ideas.format_reel_script(d, duration)
    plain = re.sub(r"<[^>]+>", "", html)
    ct["kind"] = "reel"
    ct["topic"] = theme
    ct["duration"] = duration
    ct["text"] = plain
    ct["reel"] = d
    ct["wait"] = "reel_variant"
    try:
        await context.bot.send_message(chat_id, html[:4000], parse_mode="HTML",
                                       reply_markup=_reel_variant_kb())
    except Exception:
        await context.bot.send_message(chat_id, plain[:4000], reply_markup=_reel_variant_kb())
    await context.bot.send_message(chat_id, "👆 Выбери вариант кнопкой (или напиши 1, 2, 3).",
                                   reply_markup=CONTENT_POST_KB)


def _reel_variant_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("1️⃣ Я в кадре", callback_data="rv|1"),
         InlineKeyboardButton("2️⃣ Озвучка", callback_data="rv|2"),
         InlineKeyboardButton("3️⃣ Без лица", callback_data="rv|3")],
        [InlineKeyboardButton("🎙 Только текст озвучки", callback_data="rv|voice")]])


async def _send_reel_part(context, chat_id, d, part, duration=18):
    """Вариант 1/2/3 или только текст озвучки — из сохранённого сценария."""
    if part == "voice":
        v = (d.get("voice") or "").strip()
        if not v:
            v = " ".join(x for x in (d.get("hook"), d.get("trigger")) if x)
        await context.bot.send_message(chat_id, "🎙 Текст озвучки — читай с экрана:")
        await context.bot.send_message(chat_id, v[:4000] or "Текста озвучки нет — нажми «🔄 Ещё вариант».",
                                       reply_markup=_reel_variant_kb())
        return
    html = ideas.format_reel_variant(d, int(part), duration)
    try:
        await context.bot.send_message(chat_id, html[:4000], parse_mode="HTML",
                                       reply_markup=_reel_variant_kb())
    except Exception:
        await context.bot.send_message(chat_id, re.sub(r"<[^>]+>", "", html)[:4000],
                                       reply_markup=_reel_variant_kb())


async def reel_variant_cb(update, context):
    q = update.callback_query
    try:
        await q.answer()
    except Exception:
        pass
    ct = _ct_state(context)
    if not ct.get("reel"):
        await context.bot.send_message(q.message.chat_id,
                                       "Сценарий устарел — попроси новый рилс 🙂")
        return
    await _send_reel_part(context, q.message.chat_id, ct["reel"], q.data.split("|", 1)[1],
                          ct.get("duration") or 18)

# ── выбор идеи из списка / тема поста ───────────────────────

async def ct_prompt(update, context):
    ct = _ct_state(context)
    ct["wait"] = "topic"
    await ask(update,
              "✍️ О чём пост? Напиши тему, страну или отель.\n\n"
              "Например: «Турция в мае с детьми» или «почему Хайнань дешевле Пхукета».")

async def ct_input(update, context):
    ct = context.user_data.get("ct") or {}
    wait = ct.get("wait")
    if not wait:
        return
    text = (update.message.text or "").strip()
    if wait == "reel_variant":
        m = re.match(r"^\s*(?:вариант|формат)?\s*№?\s*([123])\s*[.!)]?\s*$", text, re.I)
        if m and ct.get("reel"):
            await _send_reel_part(context, update.effective_chat.id, ct["reel"],
                                  m.group(1), ct.get("duration") or 18)
            return
        ct["wait"] = False
        if len(text) >= 3:  # не номер — значит новая тема рилса
            await _send_reel_script(update, context, text)
        else:
            await update.message.reply_text("Напиши 1, 2 или 3 — пришлю этот вариант.",
                                            reply_markup=CONTENT_POST_KB)
            ct["wait"] = "reel_variant"
        return
    if wait == "pick_reel":
        await _reel_pick(update, context, text)
        return
    if wait == "pick_post":
        await _post_pick(update, context, text)
        return
    if wait == "carousel":
        if len(text) < 3:
            await update.message.reply_text(
                "Слишком коротко. Напиши тему карусели чуть подробнее.",
                reply_markup=CONTENT_KB)
            return
        await ct_carousel_go(update, context, text)
        return
    if len(text) < 3:
        await ask(update, "Слишком коротко. Напиши тему чуть подробнее.")
        return
    ct["wait"] = False
    ct["topic"] = text
    ct["text"] = ""
    context.user_data["ct"] = ct
    await ct_generate(update, context, text, mode="new")

async def _reel_pick(update, context, text):
    ct = _ct_state(context)
    items = ct.get("ideas_reels") or []
    m = _NUM_RE.match(text)
    if m and items:
        i = int(m.group(1))
        if not (1 <= i <= len(items)):
            await update.message.reply_text(
                f"Идеи у меня с 1 по {len(items)}. Напиши номер из списка.",
                reply_markup=CONTENT_KB)
            return
        idea, fmt, hook = items[i - 1]
        theme = idea
        if fmt:
            theme += f". Формат съёмки: {fmt}"
        if hook:
            theme += f". Хук: {hook}"
        ct["wait"] = False
        await _send_reel_script(update, context, theme)
        return
    if len(text) >= 3 and not m:
        ct["wait"] = False
        await _send_reel_script(update, context, text)
        return
    await update.message.reply_text(
        "Напиши номер идеи из списка (например 3) — пришлю сценарий. "
        "Или свою тему — например «Турция в мае».", reply_markup=CONTENT_KB)

async def _post_pick(update, context, text):
    ct = _ct_state(context)
    items = ct.get("ideas_posts") or []
    m = _NUM_RE.match(text)
    if m and items:
        i = int(m.group(1))
        if not (1 <= i <= len(items)):
            await update.message.reply_text(
                f"Идеи у меня с 1 по {len(items)}. Напиши номер из списка.",
                reply_markup=CONTENT_KB)
            return
        kind, topic, about = items[i - 1]
        theme = topic + (f" — {about}" if about else "") + (f" ({kind})" if kind else "")
        ct["wait"] = False
        ct["topic"] = theme
        await ct_generate(update, context, theme, mode="new")
        return
    if len(text) >= 3 and not m:
        ct["wait"] = False
        ct["topic"] = text
        await ct_generate(update, context, text, mode="new")
        return
    await update.message.reply_text(
        "Напиши номер идеи из списка (например 2) — сделаю готовый пост. "
        "Или свою тему — например «Турция в мае с детьми».", reply_markup=CONTENT_KB)

async def ct_more(update, context):
    ct = context.user_data.get("ct") or {}
    if ct.get("kind") == "reel" and ct.get("topic"):
        await _send_reel_script(update, context, ct["topic"],
                                duration=ct.get("duration") or 18,
                                prev=ct.get("text") or "")
        return
    if not ct.get("topic"):
        await ct_prompt(update, context)
        return
    await ct_generate(update, context, ct["topic"], mode="more", prev=ct.get("text"))

async def ct_shorter(update, context):
    ct = context.user_data.get("ct") or {}
    if ct.get("kind") == "reel" and ct.get("topic"):
        await _send_reel_script(update, context, ct["topic"], duration=12,
                                prev=ct.get("text") or "")
        return
    if not ct.get("text"):
        await ct_prompt(update, context)
        return
    await ct_generate(update, context, ct.get("topic") or "", mode="short", prev=ct["text"])

async def ct_save(update, context):
    ct = context.user_data.get("ct") or {}
    if not ct.get("text"):
        await update.message.reply_text("Пока нечего сохранять — сначала дай тему.",
                                        reply_markup=CONTENT_KB)
        return
    con = db()
    con.execute("INSERT INTO content(topic,text,created) VALUES(?,?,?)",
                (ct.get("topic") or "", ct["text"],
                 datetime.now().isoformat(timespec="seconds")))
    con.commit()
    con.close()
    await update.message.reply_text("💾 Сохранила ✅\nСмотри «📋 Сохранённые».",
                                    reply_markup=CONTENT_POST_KB)

async def content_list(update, context=None):
    con = db()
    rows = con.execute("SELECT * FROM content ORDER BY id DESC LIMIT 5").fetchall()
    con.close()
    if not rows:
        await update.message.reply_text("Сохранённых постов пока нет.",
                                        reply_markup=CONTENT_KB)
        return
    for i, r in enumerate(rows):
        head = "🗂 {} · {}\n\n".format(fmt_date((r["created"] or "")[:10]), r["topic"])
        body = (r["text"] or "")[:3400]
        kb = CONTENT_KB if i == len(rows) - 1 else None
        await update.message.reply_text(head + body, reply_markup=kb)

# ── инфо-карусель ───────────────────────────────────────────

def _carousel_topic_kb():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(t, callback_data=f"ctc|{i}")]
         for i, t in enumerate(CAROUSEL_TOPICS)])

async def _send_photos(context, chat_id, paths, caption=""):
    files, media = [], []
    for i, p in enumerate(paths):
        try:
            fh = open(p, "rb")
        except Exception as e:
            log.warning("open slide %s: %s", p, e)
            continue
        files.append(fh)
        media.append(InputMediaPhoto(media=fh, caption=caption if i == 0 else ""))
    ok = False
    if media:
        try:
            await context.bot.send_media_group(chat_id, media)
            ok = True
        except Exception as e:
            log.warning("info carousel send: %s", e)
    for fh in files:
        try:
            fh.close()
        except Exception:
            pass
    return ok

async def _make_info_carousel(context, chat_id, topic, news=None, slides=4):
    await _typing(context, chat_id, ChatAction.UPLOAD_PHOTO)
    data = None
    if news:
        try:
            txt = await ai(ideas.news_carousel_messages(news, slides), 0.8)
            data = ideas.parse_carousel(txt)
        except Exception as e:
            log.warning("news carousel ai: %s", e)
        if not data or len(data.get("slides") or []) < 2:
            data = ideas.news_carousel_fallback(news, slides)
    else:
        try:
            txt = await ai(ideas.carousel_messages(topic, slides), 0.85)
            data = ideas.parse_carousel(txt)
        except Exception as e:
            log.warning("carousel ai: %s", e)
            data = None
            fb = ideas.carousel_fallback(topic) or None
            if not fb or fb.get("kicker") == "ГИД":
                return "noai"  # общая заготовка не по теме — даём кнопку повтора
        if not data or len(data.get("slides") or []) < 2 or ideas.carousel_is_generic(data):
            fb = ideas.carousel_fallback(topic) or None
            if fb:
                data = fb
        if data and _is_kids(topic):
            data = ideas.carousel_kids_safe(data)
    if not data or not data.get("slides"):
        return False
    title = (data.get("title") or topic or "Карусель").strip()[:60]
    out_dir = f"/tmp/info_{chat_id}_{int(time.time())}"
    palettes = list(carousel.ACCENTS.keys()) or ["yellow"]
    palette = palettes[len(title) % len(palettes)]
    try:
        paths = await asyncio.to_thread(
            carousel.render_info_carousel,
            title, (data.get("subtitle") or "").strip()[:120], data["slides"], out_dir,
            palette=palette, kicker=(data.get("kicker") or "").strip()[:24],
            cta=(data.get("cta") or "Пиши в личку").strip()[:40],
            cta_head=data.get("cta_head") or None,
            cta_bullets=data.get("cta_bullets") or None)
    except Exception as e:
        log.warning("info carousel render: %s", e)
        return False
    ok = False
    if paths:
        ok = await _send_photos(context, chat_id, paths,
                                "🖼 Карусель готова — сохрани фото и выложи в Instagram")
    for p in paths or []:
        try:
            os.remove(p)
        except Exception:
            pass
    try:
        os.rmdir(out_dir)
    except Exception:
        pass
    return ok

def _retry_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Попробовать снова",
                                                       callback_data="retry|go")]])


async def _ai_failed(context, chat_id, kind, **args):
    """ИИ молчит после всех попыток: шаблон не шлём, даём кнопку повтора."""
    ct = _ct_state(context)
    ct["retry"] = {"kind": kind, **args}
    await context.bot.send_message(
        chat_id,
        "😔 ИИ сейчас не ответил — спросила несколько раз, все модели молчат.\n"
        "Шаблон не по теме присылать не буду. Нажми «🔄 Попробовать снова» через минуту.",
        reply_markup=_retry_kb())


_KIDS_WORDS = ("дет", "ребён", "ребен", "малыш", "семь", "школьник", "мама +")


def _is_kids(*texts):
    t = " ".join(str(x or "") for x in texts).lower()
    return any(k in t for k in _KIDS_WORDS)


def _post_all_text(p):
    return "\n\n".join(ideas.format_post(p))


async def _send_post_pics(context, chat_id, shift=0):
    """Картинки к посту: обложка (для ТГ и поста Instagram) + слайды карусели."""
    ct = _ct_state(context)
    p = ct.get("post")
    if not p:
        return False
    data = ideas.post_carousel_data(p, ct.get("topic") or "")
    if _is_kids(ct.get("topic"), data):
        data = ideas.carousel_kids_safe(data)
    if not data.get("slides"):
        return False
    await _typing(context, chat_id, ChatAction.UPLOAD_PHOTO)
    title = data["title"] or "Разбор"
    out_dir = f"/tmp/post_{chat_id}_{int(time.time())}"
    palettes = list(carousel.ACCENTS.keys()) or ["yellow"]
    try:
        paths = await asyncio.to_thread(
            carousel.render_info_carousel, title, "", data["slides"], out_dir,
            palette=palettes[(len(title) + shift) % len(palettes)], kicker=data["kicker"],
            cta=data["cta"], cta_head=data["cta_head"], cta_bullets=data["cta_bullets"],
            shift=shift)
    except Exception as e:
        log.warning("post pics render: %s", e)
        return False
    ok = await _send_photos(context, chat_id, paths or [],
                            "🖼 1-я картинка — обложка для Telegram и поста Instagram, "
                            "все вместе — карусель")
    for x in paths or []:
        try:
            os.remove(x)
        except Exception:
            pass
    try:
        os.rmdir(out_dir)
    except Exception:
        pass
    if ok:
        await context.bot.send_message(
            chat_id, "Не нравятся фоны или цвет? Жми 👇",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                "🖼 Другие картинки", callback_data="pics|post")]]))
    return ok


async def ct_generate(update, context, topic, mode="new", prev=None):
    chat_id = update.effective_chat.id
    await _typing(context, chat_id)
    msgs = ideas.post_messages(topic, mode, prev or "")
    msgs[0]["content"] += ("\n\nСсылки на билеты, туры и Авиасейлс НЕ вставляй."
                           + (("\n\nПримеры постов Алины — подражай ритму и тону:\n"
                               + STYLE_EXAMPLES.strip()) if STYLE_EXAMPLES.strip() else ""))
    p = None
    for attempt in range(2):  # ИИ ответил не по формату — переспрашиваем ещё раз
        try:
            txt = await ai(msgs, 0.95 if mode == "more" else (0.6 if mode == "short" else 0.85))
        except Exception as e:
            log.warning("content ai error: %s", e)
            break
        p = ideas.parse_post(_strip_aviasales(fix_links(txt)))
        if ideas.post_is_ok(p):
            break
        p = None
    if not p:
        await _ai_failed(context, chat_id, "post", topic=topic, mode=mode, prev=prev or "")
        return
    if _is_kids(topic, p.get("tg"), p.get("ig")):
        for k in ("tg", "ig", "carousel_caption"):
            p[k] = ideas.kids_safe(p.get(k) or "")
        for sl in p.get("slides") or []:
            sl["items"] = [ideas.kids_safe(x) for x in sl["items"]]
    ct = _ct_state(context)
    ct.update(kind="post", topic=topic, text=_post_all_text(p), post=p, pic_shift=0,
              wait=False)
    ct.pop("retry", None)
    parts = ideas.format_post(p)
    for i, msg in enumerate(parts):
        for chunk in _split_for_tg(msg):
            await context.bot.send_message(
                chat_id, chunk[:4000],
                reply_markup=CONTENT_POST_KB if i == len(parts) - 1 else None)
    await _send_post_pics(context, chat_id, 0)


async def pics_cb(update, context):
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    ct = _ct_state(context)
    if not ct.get("post"):
        await q.answer("Сначала сделай пост — «✍️ Пост по теме».", show_alert=True)
        return
    await q.answer("Рисую другие картинки…")
    ct["pic_shift"] = (ct.get("pic_shift") or 0) + 1
    ok = await _send_post_pics(context, q.message.chat_id, ct["pic_shift"])
    if not ok:
        await context.bot.send_message(q.message.chat_id,
                                       "😔 Не получилось нарисовать — нажми ещё раз.")


async def retry_cb(update, context):
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    r = _ct_state(context).get("retry")
    if not r:
        await q.answer("Нечего повторять — дай тему заново.", show_alert=True)
        return
    await q.answer("Пробую ещё раз…")
    chat_id = q.message.chat_id
    if r["kind"] == "post":
        await ct_generate(update, context, r["topic"], r.get("mode") or "new", r.get("prev"))
    elif r["kind"] == "reel":
        await _send_reel_script(update, context, r["theme"], r.get("facts") or "",
                                r.get("duration") or 18, r.get("prev") or "")
    elif r["kind"] == "carousel":
        await _carousel_and_reply(context, chat_id, r["topic"])


async def ct_carousel_prompt(update, context):
    ct = _ct_state(context)
    ct["wait"] = "carousel"
    await update.message.reply_text(
        "🖼 <b>Инфо-карусель</b>\n\n"
        "Напиши тему одной строкой — например «Стамбул: куда сходить» "
        "или «Куда поехать в мае с детьми».\n"
        "Или выбери готовую 👇", parse_mode="HTML", reply_markup=_carousel_topic_kb())

async def _carousel_and_reply(context, chat_id, topic):
    ok = await _make_info_carousel(context, chat_id, topic)
    if ok == "noai":
        await _ai_failed(context, chat_id, "carousel", topic=topic)
    elif ok:
        _ct_state(context).pop("retry", None)
        await context.bot.send_message(
            chat_id,
            f"🖼 Карусель «{topic[:60]}» готова ✅ Сохрани фото и выложи в Instagram.\n"
            "Следующая тема — просто напиши её текстом.", reply_markup=CONTENT_KB)
    else:
        await context.bot.send_message(
            chat_id, "😔 Не получилось нарисовать карусель. Попробуй другую формулировку.",
            reply_markup=CONTENT_KB)


async def ct_carousel_go(update, context, topic):
    chat_id = update.effective_chat.id
    ct = _ct_state(context)
    ct["wait"] = False
    await _carousel_and_reply(context, chat_id, topic)

async def ct_carousel_topic_cb(update, context):
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    try:
        i = int((q.data or "").split("|")[1])
    except (IndexError, ValueError):
        i = 0
    topic = CAROUSEL_TOPICS[i % len(CAROUSEL_TOPICS)]
    await q.answer("Рисую карусель…")
    _ct_state(context)["wait"] = False
    await _carousel_and_reply(context, q.message.chat_id, topic)

# ── новости туризма ─────────────────────────────────────────

async def ct_news(update, context):
    ct = _ct_state(context)
    ct["wait"] = False
    chat_id = update.effective_chat.id
    await update.message.reply_text("📰 Собираю свежие новости туризма — 5–10 секунд…")
    try:
        news = await asyncio.to_thread(ideas.fetch_news, 12)
    except Exception as e:
        log.warning("news fetch: %s", e)
        news = []
    if not news:
        await update.message.reply_text(
            "😔 Не смогла собрать новости (ленты не ответили). Попробуй через пару минут.",
            reply_markup=CONTENT_KB)
        return
    today = datetime.now(BOT_TZ).strftime("%d.%m")
    head = "\n".join(f"- [{n['source']}] {n['title']}: {n.get('desc', '')}"
                     for n in news[:6])
    await _typing(context, chat_id)
    post = ""
    try:
        post = await ai([
            {"role": "system", "content": ideas.VOICE},
            {"role": "user", "content": (
                f"Вот свежие новости туризма на {today}:\n{head}\n\n"
                "Напиши короткий пост для Telegram-канала турагента (400–700 знаков): "
                "3–4 главные новости простыми словами, что это значит для туристов. "
                "Каждый пункт — 1–2 предложения, эмодзи по делу, в конце вопрос подписчикам. "
                "Только факты из новостей, ничего не выдумывай. Без markdown, "
                "без заголовка «Пост» — сразу готовый текст.")}], 0.8)
    except Exception as e:
        log.warning("news post ai: %s", e)
    post = (post or "").strip()
    if not post:
        post = (f"📰 Новости туризма — {today}\n\n"
                + "\n".join(f"• {n['title']} ({n['source']})" for n in news[:5]))
    post = _strip_aviasales(fix_links(post))
    ct["kind"] = "post"
    ct["topic"] = f"Новости туризма {today}"
    ct["text"] = post
    await update.message.reply_text(post[:4000], reply_markup=CONTENT_POST_KB)
    links = "\n".join(f"• {n['source']}: {n['link']}" for n in news[:5])
    if links:
        await update.message.reply_text("🔗 Источники:\n" + links[:3800])
    ok = await _make_info_carousel(context, chat_id, "Новости туризма",
                                   news=news, slides=3)
    if ok:
        await update.message.reply_text(
            "📰 Готово: пост для ТГ + карусель ✅\n"
            "Сохранить пост — «💾 Сохранить».", reply_markup=CONTENT_POST_KB)
    else:
        await update.message.reply_text(
            "Пост готов ✅, а карусель не получилась — попробуй ещё раз чуть позже.",
            reply_markup=CONTENT_POST_KB)

# ── контент-план ────────────────────────────────────────────

async def ct_plan(update, context):
    ct = _ct_state(context)
    ct["wait"] = False
    await _typing(context, update.effective_chat.id)
    today = datetime.now(BOT_TZ)
    items = []
    try:
        txt = await ai(ideas.content_plan_messages(7, today.strftime("%d.%m")), 0.85)
        items = ideas.parse_plan(txt, 7)
    except Exception as e:
        log.warning("plan ai: %s", e)
    if len(items) < 3:
        items = ideas.plan_fallback(7, today)
    await _reply_html(update, ideas.format_plan(items), CONTENT_KB)

async def check_reminders(context: ContextTypes.DEFAULT_TYPE):
    """Запускается каждые 5 минут: шлёт напоминания, когда наступили дата и время."""
    chat = int(get_setting("chat_id") or 0)
    if not chat:
        return
    now = datetime.now(BOT_TZ)
    today_iso = now.date().isoformat()
    con = db()
    due = con.execute(
        "SELECT * FROM reminders WHERE done=0 AND rdate<=? ORDER BY rdate, rtime",
        (today_iso,)).fetchall()
    for r in due:
        if r["rdate"] == today_iso and (r["rtime"] or "").strip():
            try:
                hh, mm = [int(x) for x in r["rtime"].split(":")[:2]]
            except ValueError:
                hh, mm = 0, 0
            if (now.hour, now.minute) < (hh, mm):
                continue
        txt = f"⏰ <b>Напоминание</b>\n{esc(r['what'])}"
        if r["client"]:
            txt += f"\n👤 {esc(r['client'])}"
        if r["contact"]:
            txt += f"\n📞 {esc(r['contact'])}"
        if r["note"]:
            txt += f"\n📝 {esc(r['note'])}"
        try:
            await context.bot.send_message(chat, txt, parse_mode="HTML")
        except Exception as e:
            log.warning("reminder send failed: %s", e)
            continue
        con.execute("UPDATE reminders SET done=1 WHERE id=?", (r["id"],))
        con.commit()
    con.close()

async def daily_check(context: ContextTypes.DEFAULT_TYPE):
    """Раз в день утром: вылеты завтра и через 3 дня."""
    chat = int(get_setting("chat_id") or 0)
    if not chat:
        return
    today = today_local()
    con = db()
    tomorrow = (today + timedelta(days=1)).isoformat()
    days3 = (today + timedelta(days=3)).isoformat()
    for c in con.execute("SELECT * FROM clients WHERE dep=?", (tomorrow,)).fetchall():
        txt = (f"✈️ <b>Завтра вылет: {esc(c['name'])}</b>\n"
               f"Онлайн-регистрация и документы.\n"
               f"Вылет {fmt_date(c['dep'])} {esc(c['dep_time'])}\n"
               f"Отель: {esc(c['hotel'] or '—')}\nТрансфер: {esc(c['transfer'] or '—')}\n"
               f"Связь: {esc(c['contact'] or '—')}")
        try:
            await context.bot.send_message(chat, txt, parse_mode="HTML")
        except Exception as e:
            log.warning("departure send failed: %s", e)
    for c in con.execute("SELECT * FROM clients WHERE dep=?", (days3,)).fetchall():
        try:
            await context.bot.send_message(
                chat,
                f"⏳ Через 3 дня вылет: <b>{esc(c['name'])}</b> — проверить документы и трансфер.",
                parse_mode="HTML")
        except Exception as e:
            log.warning("dep3 send failed: %s", e)
    con.commit()
    con.close()

def _fmt_o(o, n=None, kind=None):
    bits = []
    head = (f"{o['stars']}* " if o.get("stars") else "") + (o.get("hotel") or "отель")
    bits.append(head.strip())
    loc = ", ".join(x for x in (o.get("country"), o.get("resort")) if x)
    if loc:
        bits.append(loc)
    if o.get("nights"):
        bits.append(f"{o['nights']} ноч.")
    if o.get("meal"):
        bits.append(o["meal"])
    if o.get("date_from"):
        df = str(o["date_from"])
        if len(df) == 10 and df[4] == "-":
            df = df[8:10] + "." + df[5:7]
        bits.append(df)
    e = offers.estimate(o, kind)
    price = f"{e['total']:,} ₽ {e['label']}".replace(',', ' ')
    if o.get("discount"):
        price += f" −{o['discount']}%"
    bits.append(price)
    bits.append(f"источник: {o.get('source')}")
    line = ("• " if n is not None else "") + " · ".join(bits)
    return line


def _hash_tags(o):
    base = {"Турция": "#турция #анталья", "Египет": "#египет #хургада", "ОАЭ": "#оаэ #дубай",
            "Таиланд": "#таиланд #пхукет", "Вьетнам": "#вьетнам #нячанг", "Индия": "#гоа #индия",
            "Шри-Ланка": "#шриланка", "Мальдивы": "#мальдивы", "Китай": "#хайнань #китай",
            "Сейшелы": "#сейшелы", "Маврикий": "#маврикий", "Танзания": "#занзибар"}
    tags = base.get(o.get("country") or "", "") + " #горящиепутешествия #туры #отпуск #travel"
    return " ".join(dict.fromkeys(tags.split()))


def _pick_top(a, items, kind="all", n=3):
    if kind and kind != "all":
        return [o for o, _ in offers.best_for(items, kind, n)]
    if a.get("cheapest_per_person"):
        return a["cheapest_per_person"][:n]
    return sorted(items, key=lambda x: x["per_night_person"] or 10 ** 9)[:n]


def _price_line(o, kind):
    e = offers.estimate(o, kind or "all")
    total = f"{e['total']:,} ₽".replace(",", " ")
    ppl = 2 if kind in ("family", "couple", "all", None) else 1
    return f"{total} {e['label']} ({e['per_person']:,} ₽/чел)".replace(",", " ")


def _nights_txt(n):
    try:
        n = int(n)
    except Exception:
        return "? ночей"
    if n % 10 == 1 and n % 100 != 11:
        w = "ночь"
    elif n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        w = "ночи"
    else:
        w = "ночей"
    return f"{n} {w}"


def _date_txt(d):
    d = str(d or "")[:10]
    if len(d) == 10 and d[4] == "-":
        return d[8:10] + "." + d[5:7]
    return d


def _manual_posts(a, items, kind="all", country="all"):
    """Готовые пост для TG, пост для Instagram и сценарий Reels без ИИ."""
    top = _pick_top(a, items, kind, 2)
    if not top:
        return ""
    o = top[0]
    loc = ", ".join(x for x in (o.get("country"), o.get("resort")) if x) or "море"
    stars = f"{o['stars']}* " if o.get("stars") else ""
    e = offers.estimate(o, kind or "all")
    ppl = 2 if kind in ("family", "couple", "all", None) else 1
    price_txt = f"{e['total']:,} ₽".replace(",", " ")
    who = f" ({e['label']})"
    base = (f"{stars}{o['hotel']}, {loc}\n"
            f"{_nights_txt(o.get('nights'))}, {o.get('meal') or 'питание по выбору'}, "
            f"выезд {_date_txt(o.get('date_from'))}\n"
            f"💰 {price_txt}{who}" +
            (f", скидка {o['discount']}%" if o.get("discount") else "")
            )
    ig = (f"Хочешь на море по цене кофе с собой? ☕️\n\n{base}\n\n"
          f"Мест мало — бронируй сразу, пока цена не улетела ✈️\n"
          f"Пиши «хочу» в личку — подберу под твои даты 💌\n\n{_hash_tags(o)}")
    tg = (f"🔥 {base}\n\n"
          f"Пиши в личку — подберу и забронирую 💌")
    reels_theme = f"{loc}: {stars}{o['hotel']}"
    reels_facts = ideas.facts_from_tour(
        o, price_txt=f"{price_txt}{who}", nights_txt=_nights_txt(o.get("nights")), lock_place=loc)
    reels = _reel_plain(ideas.reel_script_fallback(reels_theme, reels_facts))
    return "\n\n📱 INSTAGRAM\n" + ig + "\n\n✈️ TELEGRAM\n" + tg + "\n\n" + reels


def _manual_digest(a, items, kind="all", country="all", total=0, topic=""):
    """Детерминированная подборка, если ИИ недоступен."""
    title = offers.KIND_TITLES.get(kind or "all", "")
    where = "" if country in ("all", "top10", None) else f" · {country}"
    head_title = TOPICS.get(topic) or "🔥 ВЫГОДНО СЕГОДНЯ"
    lines = [f"{head_title} · {today_local().strftime('%d.%m.%Y')}{where}".strip(),
             "✈️ Вылет из Москвы",
             "🧳 Включено: перелёт, отель, трансфер, страховка (багаж — по тарифу авиакомпании)", ""]
    if kind and kind != "all":
        lines.append(f"👥 Подборка: {title}")
    if not items:
        lines.append("😔 По этому запросу сегодня ничего не нашлось — попробуй «Все направления».")
        return "\n".join(lines)

    if country == "top10":
        lines.append("🌍 По одной лучшей на каждую страну:")
        for c in offers.COUNTRIES:
            cand = [o for o in items if o.get("country") == c]
            if not cand:
                continue
            o = _pick_top(a, cand, kind, 1)[0]
            lines.append(f"\n{c}:")
            lines.append(_fmt_o(o, 1, kind))
    else:
        lines.append("💸 Лучшие по цене за человека:")
        for o in _pick_top(a, items, kind, 3):
            lines.append(_fmt_o(o, 1, kind))
        disc = sorted([o for o in items if o.get("discount")],
                      key=lambda o: -(o.get("discount") or 0))[:2]
        if disc:
            lines.append("\n🏷 Лучшие скидки:")
            for o in disc:
                lines.append(_fmt_o(o, 1, kind))
        by_dir = {}
        for o in items:
            by_dir.setdefault(o.get("country") or "Другое", []).append(o)
        dirs = sorted(by_dir.items(), key=lambda kv: (
            0 if kv[0] in offers.PRIORITY_COUNTRIES else 1,
            min((x.get("per_night_person") or 10 ** 9) for x in kv[1])))[:5]
        for d, lst in dirs:
            lines.append(f"\n🌍 {d}:")
            lines.append(_fmt_o(_pick_top(a, lst, kind, 1)[0], 1, kind))
        lines.append(f"\nВсего разобрала {total or len(items)} предложений.")
    return "\n".join(lines) + "\n" + _manual_posts(a, items, kind, country)


DIGEST_PROMPT = """Ты — ассистент турагента Алины. Тебе дали реальные туры, собранные из агрегаторов (Турвизор, Слетать.ру, Level.Travel) и телеграм-каналов на сегодня. Вылет из Москвы. Отели только 3–5*.
Направления Алины: ОАЭ/Дубай, Хайнань, Турция (Анталья, Стамбул, Бодрум), Египет (Хургада, Шарм), Вьетнам (Нячанг, Фукуок), Таиланд (Пхукет, Самуи, Бангкок), Гоа, Шри-Ланка, Сейшелы, Мальдивы, Маврикий, Занзибар.

Если в запросе указана страна или тип поездки (на одного / на двоих / с детьми / мама с ребёнком до 12) — подборка и посты должны быть строго про это.
Указана полная цена именно за приведённый состав. Не пересчитывай, не меняй состав, не добавляй ссылки. Не обещай услуги, которых нет в данных.
1) Подборка «🔥 ВЫГОДНО СЕГОДНЯ»: отель, курорт, даты, ночи, питание, полная цена и состав.
2) «💡 ГДЕ ВЫГОДНЕЕ»: сравни условия.
3) Пост для TELEGRAM по теме подборки без ссылок.
4) Пост для INSTAGRAM (700–1100 знаков, крючок в первой строке, 3–5 абзацев, пара эмодзи, призыв в личку/комменты, 8–10 хэштегов).
5) Сценарий REELS — только то, что автор реально запишет сама на телефон за 5 минут: селфи-видео (говорящая голова), скринкаст карточки тура, крупный текст на экране. Без актёров, детей, пляжа, бокалов, замков из песка и реквизита. Строго по блокам, каждый с новой строки:
   ЗАГОЛОВОК: короткое название ролика
   ХУК (0–3 с): первая фраза, которая останавливает скролл
   ТРИГГЕР: боль или инсайт, из-за которого досмотрят до конца
   КАДР 1 (0–3 с): что в кадре и что говоришь
   КАДР 2 (3–8 с): …
   КАДР 3 (8–14 с): …
   КАДР 4 (14–18 с): …
   ТЕКСТ НА ЭКРАНЕ: 2–3 короткие надписи через |
   ЧТО СКАЗАТЬ: связный текст озвучки, 30–50 слов
   ПОДПИСЬ: подпись под ролик 250–400 знаков с призывом написать в личку
   ХЭШТЕГИ: 6–10 хэштегов через пробел

Пиши по-русски, живо, без канцелярита. Не выдумывай отелей, цен и дат — только из данных. Разметку «###» и «**» не используй.
Формат ответа строго:

🔥 ВЫГОДНО СЕГОДНЯ
…

💡 ГДЕ ВЫГОДНЕЕ
…

📱 INSTAGRAM
…

✈️ TELEGRAM
…

🎬 REELS
…
"""


def _voice_hint():
    src = SYSTEM_PROMPT
    i = src.find("Голос:")
    j = src.find("Формат ответа")
    if i >= 0 and j > i:
        return src[i:j].strip()
    return ""


async def make_digest(kind="all", country="all", topic=""):
    """Собирает туры и генерирует подборку + посты. Возвращает (текст, инфо)."""
    offers_list, status = await asyncio.to_thread(offers.collect, TG_CHANNELS)
    sources_info = ", ".join(f"{k}: {v}" for k, v in status.items())
    if not offers_list:
        return (f"😔 Сегодня не смогла собрать туры.\nИсточники: {sources_info}", sources_info, [], {})

    items = offers.filter_offers(offers_list, country=country, kind=kind)
    items = [o for o in items if o.get("hotel") and o.get("nights") and str(o.get("date_from") or "")[:10] >= today_local().isoformat()]
    if topic == "ny":
        items = offers.new_year_tours(items, kind, today_local())
        if not items:
            return ("🎄 На ночь с 31 декабря на 1 января для этого состава туристов туров не нашлось. Попробуй другое направление.", sources_info, [], {})
    a = offers.analyse(items)
    title = offers.KIND_TITLES.get(kind or "all", "")
    where = "все направления" if country in ("all", None) else (
        "10 стран (по одной лучшей на страну)" if country == "top10" else country)
    head = f"Запрос: {where}; тип: {title}."
    if not items:
        return (f"😔 По запросу «{where} · {title}» сегодня предложений нет.\n"
                f"Источники: {sources_info}", sources_info, [], {})

    # отели, которые попадут в карусель/видео, и фото — параллельно с ИИ
    group_items = []
    if country and country not in ("all", "top10"):
        group_items = sorted(items, key=lambda x: x.get("per_night_person") or 10 ** 9)[:3]
    else:
        for arr in list((a.get("by_direction") or {}).values())[:4]:
            group_items.extend(arr[:3])
    data_lines = []
    for i, o in enumerate(group_items, 1):
        e = offers.estimate(o, kind)
        data_lines.append(
            f"{i}. {o['stars']}* {o['hotel']} | {o['country']}, {o['resort']} | "
            f"{o['nights']} ноч. | {o['meal']} | выезд {o['date_from']} | "
            f"для запроса: {e['total']} ₽ {e['label']} | "
            f"скидка {o['discount']}% | {o['source']}")
    if topic and TOPICS.get(topic):
        head = f"Тема подборки: «{TOPICS[topic]}».\n" + head
    user_prompt = (f"Сегодня {today_local().strftime('%d.%m.%Y')}. {head}\n"
                   f"Собрано предложений: {len(items)} (из {len(offers_list)} по всем направлениям).\n"
                   f"Источники: {sources_info}\n\nТуры:\n" + "\n".join(data_lines))
    enrich_task = asyncio.create_task(asyncio.to_thread(offers.enrich_photos, group_items, len(group_items)))

    voice = _voice_hint()
    sys_prompt = DIGEST_PROMPT.replace("__MARKER__", AVIASALES_MARKER)
    if voice:
        sys_prompt += "\n\nГолос канала Алины:\n" + voice[:1200]
    try:
        text = await asyncio.wait_for(ai([{"role": "system", "content": sys_prompt},
                                          {"role": "user", "content": user_prompt}],
                                         temperature=0.7), timeout=25)
        text = fix_links(text)
    except Exception as e:
        log.warning("digest ai error: %s", e)
        text = _manual_digest(a, items, kind, country, len(offers_list), topic)

    try:
        await enrich_task
    except Exception as e:
        log.warning("enrich error: %s", e)
    photos = sorted([o for o in group_items if o.get("photo")],
                    key=lambda o: -(o.get("photo_score") or 0))[:4]
    meta = _carousel_meta(a, items, kind, country, topic)
    meta["topic"] = topic
    meta["photos"] = [o["photo"] for o in photos]
    meta["photos_hd"] = [o.get("photo_hd") or o["photo"] for o in photos]
    meta["palette"] = "pink" if topic in ("xmas", "may") else "yellow"
    for i, g in enumerate(meta.get("groups") or []):
        if not g.get("photo") and meta["photos"]:
            g["photo"] = meta["photos"][i % len(meta["photos"])]
            g["photo_hd"] = meta["photos_hd"][i % len(meta["photos_hd"])]
    text = re.sub(r"https?://\S+", "", _strip_aviasales(text))
    if _is_kids(kind, topic):
        text = ideas.kids_safe(text)
    return text, sources_info, photos, meta


AVIASALES_RE = re.compile(r"https?://(?:www\.)?aviasales\.ru\S*", re.I)


def _strip_aviasales(text):
    """Убираем ссылки и упоминания Авиасейлс из подборки/постов (рефки вернём позже)."""
    text = AVIASALES_RE.sub("", text or "")
    lines = [l for l in text.splitlines() if "авиасейлс" not in l.lower()]
    text = "\n".join(lines)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _carousel_meta(a, items, kind, country, topic=""):
    """Данные для карусели: страны -> по 2-3 лучших отеля."""
    def pack(o):
        e = offers.estimate(o, kind)
        return {"stars": o.get("stars") or "", "hotel": re.sub(r"\s*\(Ex\.[^)]*$", "", o.get("hotel") or "", flags=re.I),
                "resort": o.get("resort") or "", "price": e["total"],
                "source": o["source"], "adults": o["adults"], "kids": o.get("kids") or [],
                "price_note": e["label"], "nights": o.get("nights") or 0,
                "meal": o.get("meal") or "", "date_from": o.get("date_from") or "",
                "photo": o.get("photo") or "", "photo_hd": o.get("photo_hd") or o.get("photo") or "",
                "photo_score": o.get("photo_score") or 0,
                "url": o.get("url") or ""}

    groups = []
    if country and country not in ("all", "top10"):
        c = offers.COUNTRY_ALIASES.get(country, country)
        lst = sorted(items, key=lambda x: x.get("per_night_person") or 10 ** 9)[:3]
    else:
        lst = None
        by_dir = a.get("by_direction") or {}
        for c, arr in by_dir.items():
            if len(groups) >= 4:
                break
            groups.append({"country": c, "hotels": [pack(o) for o in arr[:3]],
                           "photo": next((o.get("photo") for o in arr if o.get("photo")), ""),
                           "photo_hd": next((o.get("photo_hd") or o.get("photo") for o in arr if o.get("photo")), ""),
                           "dates_txt": _dates_txt(arr)})
        return {"kind": kind, "country": country, "groups": groups}
    photo = next((o.get("photo") for o in (lst or []) if o.get("photo")), "")
    groups.append({"country": c, "hotels": [pack(o) for o in (lst or [])],
                   "photo": photo,
                   "photo_hd": next((o.get("photo_hd") or o.get("photo") for o in (lst or []) if o.get("photo")), photo),
                   "dates_txt": _dates_txt(lst or [])})
    return {"kind": kind, "country": country, "groups": groups}


def _dates_txt(lst):
    ds = sorted(str(o.get("date_from") or "") for o in lst if o.get("date_from"))
    if not ds:
        return ""
    d1, d2 = ds[0], ds[-1]
    fmt = lambda d: (d[8:10] + "." + d[5:7]) if len(d) == 10 and d[4] == "-" else d
    return fmt(d1) if d1 == d2 else f"{fmt(d1)}–{fmt(d2)}"


def _split_for_tg(text, size=3800):
    parts, cur = [], ""
    for chunk in text.split("\n\n"):
        if len(cur) + len(chunk) + 2 > size and cur:
            parts.append(cur)
            cur = chunk
        else:
            cur = (cur + "\n\n" + chunk) if cur else chunk
    if cur:
        parts.append(cur)
    out = []
    for p in parts:
        if len(p) <= size:
            out.append(p)
            continue
        # режем по строкам, чтобы не разорвать ссылку посередине
        buf = ""
        for line in p.split("\n"):
            if buf and len(buf) + len(line) + 1 > size:
                out.append(buf)
                buf = line
            else:
                buf = (buf + "\n" + line) if buf else line
        if buf:
            if len(buf) > size:
                while len(buf) > size:
                    out.append(buf[:size])
                    buf = buf[size:]
            out.append(buf)
    return out


KIND_BTN = [("solo", "👤 На одного"), ("couple", "👫 На двоих"),
            ("family", "👨‍👩‍👧 С детьми"), ("momkid", "👩‍👧 Мама + ребёнок до 12")]
COUNTRY_BTNS = ["Турция", "Египет", "ОАЭ", "Вьетнам", "Таиланд", "Шри-Ланка",
                "Гоа", "Китай", "Мальдивы", "Сейшелы", "Маврикий"]


def _dg_sel(context):
    sel = context.user_data.get("dg_sel")
    if not isinstance(sel, dict):
        sel = {"kind": "all", "country": "all", "topic": ""}
        context.user_data["dg_sel"] = sel
    sel.setdefault("kind", "all")
    sel.setdefault("country", "all")
    sel.setdefault("topic", "")
    return sel


def digest_kb(sel=None):
    sel = sel or {"kind": "all", "country": "all", "topic": ""}
    kind, country, topic = sel.get("kind") or "all", sel.get("country") or "all", sel.get("topic") or ""

    def mark(key, val, text):
        return ("✅ " if val == key else "") + text

    rows = [
        [InlineKeyboardButton(mark("solo", kind, "👤 На одного"), callback_data="dgs|solo"),
         InlineKeyboardButton(mark("couple", kind, "👫 На двоих"), callback_data="dgs|couple")],
        [InlineKeyboardButton(mark("family", kind, "👨‍👩‍👧 С детьми"), callback_data="dgs|family"),
         InlineKeyboardButton(mark("momkid", kind, "👩‍👧 Мама + ребёнок до 12"), callback_data="dgs|momkid")],
    ]
    if kind != "all":
        rows.append([InlineKeyboardButton("Сбросить тип", callback_data="dgs|all")])
    row = []
    for c in COUNTRY_BTNS:
        row.append(InlineKeyboardButton(mark(c, country, c), callback_data=f"dgc|{c}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(mark("all", country, "🌍 Все направления"), callback_data="dgc|all"),
                 InlineKeyboardButton(mark("top10", country, "🗺 10 стран"), callback_data="dgc|top10")])
    rows.append([InlineKeyboardButton(mark("ny", topic, "🎄 Новый год"), callback_data="dgt|ny"),
                 InlineKeyboardButton(mark("xmas", topic, "🎁 Рождество"), callback_data="dgt|xmas")])
    rows.append([InlineKeyboardButton(mark("may", topic, "🌷 Майские"), callback_data="dgt|may"),
                 InlineKeyboardButton(mark("week", topic, "🗓 Неделя"), callback_data="dgt|week")])
    if topic:
        rows.append([InlineKeyboardButton("Сбросить тему", callback_data="dgt|none")])
    rows.append([InlineKeyboardButton("🚀 Показать подборку", callback_data="dggo")])
    return InlineKeyboardMarkup(rows)


def digest_menu_text(sel=None):
    sel = sel or {"kind": "all", "country": "all", "topic": ""}
    kind = sel.get("kind") or "all"
    country = sel.get("country") or "all"
    topic = sel.get("topic") or ""
    picks = []
    if kind != "all":
        picks.append("тип — " + offers.KIND_TITLES.get(kind, kind))
    if country not in ("all", None):
        picks.append("направление — " + ("10 стран" if country == "top10" else country))
    if topic and TOPICS.get(topic):
        picks.append("тема — " + TOPICS[topic])
    head = "🔥 Подборка туров\n\n"
    if picks:
        head += "Выбрано: " + " · ".join(picks) + ".\n"
    head += ("Нажимай кнопки — тип и страну можно выбрать вместе. "
             "Когда всё выбрала, жми «🚀 Показать подборку».\n\n"
             "Отели 3–5*, вылет из Москвы. Без выбора состава ищу на двоих. Показываю только цены источников на выбранный состав.")
    return head


async def ask_digest(update, context):
    """Показывает меню выбора подборки (мультивыбор: тип + страна/тема)."""
    ct_stop(context)
    context.user_data["dg_sel"] = {"kind": "all", "country": "all", "topic": ""}
    sel = context.user_data["dg_sel"]
    txt = digest_menu_text(sel)
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(txt, reply_markup=digest_kb(sel))
        except Exception:
            await context.bot.send_message(update.effective_chat.id, txt, reply_markup=digest_kb(sel))
    else:
        await update.message.reply_text(txt, reply_markup=digest_kb(sel))


def _photo_caption(o, limit=900):
    stars = f"{o['stars']}* " if o.get("stars") else ""
    loc = ", ".join(x for x in (o.get("country"), o.get("resort")) if x)
    bits = [f"{stars}{o.get('hotel') or 'отель'}"]
    if loc:
        bits.append(loc)
    if o.get("nights"):
        bits.append(f"{o['nights']} ноч.")
    if o.get("meal"):
        bits.append(o["meal"])
    if o.get("date_from"):
        bits.append(f"выезд {str(o['date_from'])[:10]}")
    line1 = " · ".join(bits)
    price = f"💰 {o['price']:,} ₽".replace(",", " ")
    price += f" · взрослых: {o['adults']}, детей: {len(o['kids'])}"
    if o.get("discount"):
        price += f" (скидка {o['discount']}%)"
    cap = f"{line1}\n{price}"
    return cap[:limit]


_PART_KW = {
    "tg": r"(?:TELEGRAM|ТЕЛЕГРАМ|ТГ|TG)\b",
    "ig": r"(?:INSTAGRAM|ИНСТАГРАМ|IG)\b",
    "reels": r"(?:REELS?|РИЛС|РЕЛС|REEL)\b",
}
_PART_TITLES = {"tg": "TELEGRAM", "ig": "INSTAGRAM", "reels": "REELS"}


def _part_header_re(key):
    """Строка-заголовок блока: эмодзи + название (+ подпись в скобках или текст после «:»)."""
    kw = _PART_KW[key]
    return re.compile(r"(?im)^[^\w\n]{0,6}\s*(?:[^\w\s]\s*)?" + kw +
                      r"[ \t]*(?:\*\*|__)?[ \t]*(?:(?:[:—–\-—(]|[.,!]).*)?$")


def _header_tail(head, key):
    """Если после названия блока в той же строке сразу пошёл текст поста — вернуть его."""
    m = re.search(_PART_KW[key], head)
    if not m:
        return ""
    rest = head[m.end():].strip().lstrip(":—–-—•.,!()[]").strip()
    if len(rest) < 40:
        return ""  # это подпись вроде «(пост для ленты)», а не пост
    return rest


def _part_fallback(what, digest_text):
    """Запасной пост из тела подборки, если ИИ не выделил блок отдельно."""
    core = (digest_text or "").strip()
    if not core:
        return ""
    core = re.sub(r"(?m)^[^\w\n]*\s*(?:🔥\s*)?(?:ВЫГОДНО\s+СЕГОДНЯ|ГДЕ\s+ВЫГОДНЕЕ)[^\n]*$", "", core).strip()
    core = re.sub(r"\n{3,}", "\n\n", core).strip()
    if not core:
        core = digest_text.strip()
    if what == "tg":
        return (core + "\n\n🧳 Включено: перелёт, отель, трансфер, страховка (багаж — по тарифу).\n"
                       "Пиши в личку — подберу и забронирую 💌")[:3900]
    if what == "ig":
        return ("Хочешь на море по цене кофе с собой? ☕️\n\n" + core +
                "\n\nМест мало — пиши «хочу» в личку, подберу под твои даты 💌\n\n"
                "#море #отпуск #горящиеТуры #путешествия #туризм #отдых #путёвки #турнаморе "
                "#кудапоехать #отпусксдетьми")[:3900]
    if what == "reels":
        theme = ""
        for ln in core.splitlines():
            t = ln.strip().lstrip("•-—–*0123456789. ").strip()
            if len(t) > 8 and "включено" not in t.lower():
                theme = t[:120]
                break
        return _reel_plain(ideas.reel_script_fallback(theme, None))[:3900]
    return ""


def _reel_plain(d, duration=18):
    """Сценарий Reels простым текстом (без HTML), с шапкой «🎬 REELS»."""
    html = ideas.format_reel_script(d, duration) or ""
    body = "\n".join(html.splitlines()[1:]).strip()
    head = f"🎬 REELS — {duration} сек"
    return (head + "\n" + re.sub(r"<[^>]+>", "", body)).strip()


def _digest_reel_brief(meta):
    """Тема и факты для сценария Reels из сохранённой подборки туров."""
    hotels = []
    for g in meta.get("groups") or []:
        c = (g.get("country") or "").strip()
        for h in (g.get("hotels") or []):
            if h.get("hotel"):
                hotels.append((c, h))
    if not hotels:
        return "", ""
    loc0 = ", ".join(x for x in (hotels[0][0], (hotels[0][1].get("resort") or "").strip()) if x)
    h0 = hotels[0][1]
    theme = f"{loc0}: {('{}* '.format(h0['stars']) if h0.get('stars') else '')}{h0['hotel']}"
    lines = []
    for c, h in hotels[:4]:
        loc = ", ".join(x for x in (c, (h.get("resort") or "").strip()) if x)
        name = f"{h.get('stars')}* {h.get('hotel')}" if h.get("stars") else h.get("hotel")
        bits = [f"{loc}: {name}" if loc else name]
        if h.get("nights"):
            bits.append(f"{h['nights']} ноч.")
        if h.get("date_from"):
            bits.append(f"выезд {h['date_from']}")
        if h.get("meal"):
            bits.append(h["meal"])
        if h.get("price"):
            note = (h.get("price_note") or "").strip()
            bits.append(f"{h['price']} ₽" + (f" {note}" if note else ""))
        lines.append("- " + " · ".join(x for x in bits if x))
    return theme, "\n".join(lines)


def _split_parts(text):
    """Делит ответ ИИ на подборку и посты. Устойчиво к вёрстке заголовков."""
    text = text or ""
    pos = []
    for key in ("tg", "ig", "reels"):
        m = _part_header_re(key).search(text)
        if m:
            pos.append((m.start(), m.end(), key, m.group(0)))
    if not pos:
        parts = {"digest": text.strip(), "tg": "", "ig": "", "reels": ""}
        for key in ("tg", "ig", "reels"):
            parts[key] = _part_fallback(key, parts["digest"])
        return parts
    pos.sort()
    parts = {"digest": text[:pos[0][0]].strip()}
    for i, (a, b, key, head) in enumerate(pos):
        stop = pos[i + 1][0] if i + 1 < len(pos) else len(text)
        tail = _header_tail(head, key)
        body = text[b:stop].strip()
        parts[key] = (tail + "\n" + body).strip() if tail and body else (tail or body)
    for key in ("tg", "ig", "reels"):
        if not parts.get(key):
            parts[key] = _part_fallback(key, parts["digest"])
    return parts


def _parts_kb(did):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✈️ Пост в Telegram", callback_data=f"dgp|tg|{did}"),
         InlineKeyboardButton("📸 Пост в Instagram", callback_data=f"dgp|ig|{did}")],
        [InlineKeyboardButton("🎬 Сценарий Reels", callback_data=f"dgp|reels|{did}"),
         InlineKeyboardButton("🖼 Карусель жёлтая", callback_data=f"dgp|carousel_y|{did}")],
        [InlineKeyboardButton("🖼 Карусель розовая", callback_data=f"dgp|carousel_p|{did}")],
        [InlineKeyboardButton("🎥 Видео из фото", callback_data=f"dgp|video|{did}")],
        [InlineKeyboardButton("🔍 Проверить цены", callback_data=f"dgp|prices|{did}")],
        [InlineKeyboardButton("📄 Всё текстом", callback_data=f"dgp|all|{did}")],
    ])


async def send_digest(context_or_update, context=None, kind="all", country="all", topic=""):
    upd = context_or_update if isinstance(context_or_update, Update) else None
    ctx = context if context is not None else context_or_update
    chat = upd.effective_chat.id if upd else int(get_setting("chat_id") or 0)
    if not chat:
        return
    where = "все направления" if country == "all" else (
        "10 стран" if country == "top10" else country)
    label = " · ".join(x for x in (where, offers.KIND_TITLES.get(kind, "")) if x)
    if upd:
        if upd.callback_query:
            await upd.callback_query.answer()
            await ctx.bot.send_message(chat, f"🔎 Собираю: {label}…")
        else:
            await upd.message.reply_text(f"🔎 Собираю: {label}…")
    job = _finish_digest(ctx, chat, kind, country, topic)
    if upd:
        ctx.application.create_task(job)
    else:
        await job


async def _finish_digest(ctx, chat, kind, country, topic):
    try:
        text, info, photos, meta = await asyncio.wait_for(
            make_digest(kind=kind, country=country, topic=topic), timeout=90)
        await _deliver_digest(ctx, chat, text, info, photos, meta)
    except Exception as exc:
        log.warning("digest failed: %s", type(exc).__name__)
        reason = ("Поиск занял больше 90 секунд." if isinstance(exc, asyncio.TimeoutError)
                  else "Не получилось отправить подборку.")
        await ctx.bot.send_message(chat, reason + " Можно повторить поиск.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                "🔄 Попробовать снова", callback_data="dggo")]]))


async def _deliver_digest(ctx, chat, text, info, photos, meta):
    if not meta.get('groups'):
        await ctx.bot.send_message(chat, text)
        return
    parts = _split_parts(text)
    parts['tg'] = _carousel_post(meta)
    parts['digest'] = '🔥 Подборка · ' + offers.KIND_TITLES[meta['kind'] or 'all'] + '\n\n' + _carousel_post(meta, summary=True)
    con = db()
    cur = con.execute(
        "INSERT INTO digests(created,text,parts,meta) VALUES(?,?,?,?)",
        (datetime.now().isoformat(timespec="seconds"), parts.get("digest", text),
         json.dumps(parts, ensure_ascii=False), json.dumps(meta, ensure_ascii=False)))
    did = cur.lastrowid
    con.commit()
    con.close()
    digest_text = parts.get("digest") or text
    for part in _split_for_tg(digest_text):
        try:
            await ctx.bot.send_message(chat, part)
        except Exception as e:
            log.warning("digest send failed: %s", e)
    if photos:
        media = [InputMediaPhoto(media=o["photo"], caption=_photo_caption(o)) for o in photos]
        try:
            await ctx.bot.send_media_group(chat, media)
        except Exception as e:
            log.warning("digest photos failed: %s", e)
            for o in photos[:2]:
                try:
                    await ctx.bot.send_photo(chat, o["photo"], caption=_photo_caption(o))
                except Exception as e2:
                    log.warning("digest photo failed: %s", e2)
    try:
        await ctx.bot.send_message(
            chat,
            "Готово! Выбери, что сделать:\n"
            "✈️ Пост в Telegram · 📸 Пост в Instagram · 🎬 Сценарий Reels · 🖼 Карусель\n\n"
            f"📡 Источники: {info}",
            reply_markup=_parts_kb(did) if did and (parts.get("tg") or parts.get("ig") or parts.get("reels") or meta) else None)
    except Exception as e:
        log.warning("digest tail failed: %s", e)


async def digest_select(update: Update, context):
    """Клик по типу поездки: отмечает/снимает, меню остаётся, поиск не запускается."""
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    parts = (q.data or "").split("|")
    val = parts[1] if len(parts) > 1 else "all"
    sel = _dg_sel(context)
    sel["kind"] = "all" if val in ("all", "") else val
    title = offers.KIND_TITLES.get(sel["kind"], "на двоих")
    await q.answer("Тип: " + title)
    try:
        await q.edit_message_text(digest_menu_text(sel), reply_markup=digest_kb(sel))
    except Exception as e:
        log.warning("digest select edit failed: %s", e)


async def digest_country(update: Update, context):
    """Клик по стране/направлению: отмечает выбранное, поиск не запускается."""
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    parts = (q.data or "").split("|")
    val = parts[1] if len(parts) > 1 else "all"
    sel = _dg_sel(context)
    sel["country"] = val or "all"
    await q.answer("Направление: " + ("10 стран" if val == "top10" else ("все" if val in ("all", "") else val)))
    try:
        await q.edit_message_text(digest_menu_text(sel), reply_markup=digest_kb(sel))
    except Exception as e:
        log.warning("digest country edit failed: %s", e)


def _carousel_post(meta, sources=False, summary=False):
    groups = meta.get("groups") or []
    ny = meta.get("topic") == "ny"
    kind = meta.get("kind") or "all"
    lines, prices = [], []
    for group in groups:
        rows = []
        for h in group.get("hotels") or []:
            if (not offers.matches_party(h, kind) or not h.get('hotel')
                    or (ny and not offers.new_year_tours([h], kind, today_local()))):
                return 'В старой подборке не подтверждены даты или состав туристов. Собери подборку заново.'
            name = h["hotel"] + (f" {h['stars']}★" if h.get("stars") else "")
            price = f"{h['price']:,} ₽".replace(",", " ")
            note = offers.estimate(h, kind)["label"]
            details = [h.get("resort"), "вылет " + _date_txt(h["date_from"]) if h.get("date_from") else "",
                       _nights_txt(h["nights"]) if h.get("nights") else "", h.get("meal")]
            rows.append(f"• {name} — {price} ({note})\n" + " · ".join(x for x in details if x))
            if sources:
                url = h.get('url') or ''
                if not re.fullmatch(r'https://(?:www\.)?(?:tourvisor|sletat)\.ru/\S*', url):
                    url = 'Прямой ссылки нет'
                rows[-1] += f"\n{h['source']} · {url}"
            prices.append((h["price"], h["hotel"], h.get("nights")))
        if rows:
            lines.append("📍 " + group.get("country", "") + "\n" + "\n\n".join(rows))
    if not lines:
        return ""
    if summary:
        return "\n\n".join(lines)
    if sources:
        return '🔍 Цены на момент подбора. Открой поиск или карточку отеля и сверь даты, состав и итоговую цену. Это не подтверждение наличия.\n\n' + '\n\n'.join(lines)
    title = ("🎄 Где встретить Новый год?" if ny else "✈️ Куда поехать в отпуск?")
    intro = ("Как не оказаться в аэропорту вместо праздничного ужина? Смотрите на дату выезда из отеля. В эту подборку я включила только туры с ночью с 31 декабря на 1 января." if ny else
             "Сравните не только цену тура, но и количество ночей и питание. Иногда доплата за более длинный отпуск совсем небольшая.")
    if len(prices) > 1 and all(n for _, _, n in prices):
        cheap = min(prices, key=lambda p:p[0])
        nightly = min(prices, key=lambda p:p[0]/p[2])
        if cheap[1] != nightly[1]:
            lines.append(f"💡 Самая низкая цена за весь тур — у {cheap[1]}, а в пересчёте на ночь — у {nightly[1]}.")
    if ny:
        lines.append("Перед оплатой уточню, входит ли праздничный ужин в цену и есть ли обязательная доплата.")
    lines.append("Напишите мне в личку, какой отель понравился, город вылета и сколько вас едет. Проверю наличие и актуальную стоимость.")
    return "\n\n".join([title, intro] + lines)


async def digest_part_cb(update: Update, context):
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    await q.answer()
    parts = (q.data or "").split("|")
    if len(parts) != 3:
        return
    _, what, did = parts
    chat = update.effective_chat.id
    con = db()
    row = con.execute("SELECT text, parts, meta FROM digests WHERE id=?", (did,)).fetchone()
    con.close()
    if not row:
        await context.bot.send_message(chat, "Подборка не найдена — собери заново через «🔥 Подборка дня».")
        return
    saved = {}
    meta = {}
    try:
        saved = json.loads(row["parts"] or "{}") if "parts" in row.keys() else {}
    except Exception:
        saved = {}
    try:
        meta = json.loads(row["meta"] or "{}") if "meta" in row.keys() else {}
    except Exception:
        meta = {}

    if what == 'prices' and update.effective_chat.type != 'private':
        await context.bot.send_message(chat, 'Проверка цен доступна только в личном чате с ботом.')
        return
    if meta.get('groups') and what in ('prices', 'tg', 'all', 'carousel', 'carousel_y', 'carousel_p', 'video', 'ig', 'reels'):
        post = _carousel_post(meta, sources=what == 'prices')
        if not post or post.startswith('В старой подборке'):
            await context.bot.send_message(chat, post or 'Нет данных об отелях. Собери подборку заново.')
            return
        if what == 'prices':
            for chunk in _split_for_tg(post):
                await context.bot.send_message(chat, chunk, disable_web_page_preview=True)
            return
        saved['tg'] = post
    elif what == 'prices' or meta.get('topic') == 'ny':
        await context.bot.send_message(chat, 'Нет данных для сверки. Собери подборку заново.')
        return
    if what == "video":
        await _send_video(context, chat, meta, did)
        return
    if what in ("carousel", "carousel_y", "carousel_p"):
        pal = {"carousel_y": "yellow", "carousel_p": "pink"}.get(what) or meta.get("palette") or "yellow"
        await _send_carousel(context, chat, meta, did, palette=pal)
        return
    if what == "all":
        blocks = [saved.get(k) for k in ("tg", "ig", "reels")]
        blocks = [b for b in blocks if b]
        txt = "\n\n".join(blocks) or (row["text"] or "")
        for chunk in _split_for_tg(txt):
            await context.bot.send_message(chat, chunk)
        return
    if what == "reels":
        theme, facts = _digest_reel_brief(meta)
        if theme:
            await _send_reel_script(update, context, theme, facts)
            return
    txt = saved.get(what) or ""
    if not txt:
        txt = _part_fallback(what, saved.get("digest") or row["text"] or "")
    if not txt:
        await context.bot.send_message(chat, "Этого блока нет в подборке — нажми «🔥 Подборка дня» и собери заново.")
        return
    for chunk in _split_for_tg(txt):
        await context.bot.send_message(chat, chunk)


def _digest_title(meta):
    groups = meta.get("groups") or []
    kind = meta.get("kind") or "all"
    country = meta.get("country") or "all"
    topic = meta.get("topic") or ""
    if topic and TOPICS.get(topic):
        title = TOPICS[topic]
    elif country not in ("all", "top10") and groups:
        title = groups[0]["country"] + ": куда поехать выгодно"
    else:
        title = "Куда поехать выгодно?"
    sub = "вылет из Москвы · " + (offers.KIND_TITLES.get(kind) or "цены на двоих")
    return title, sub


async def _send_video(context, chat, meta, did, palette=None):
    groups = meta.get("groups") or []
    if not groups:
        await context.bot.send_message(chat, "Не из чего собрать видео — в подборке нет туров.")
        return
    title, sub = _digest_title(meta)
    pal = palette or meta.get("palette") or "yellow"
    await context.bot.send_message(chat, "🎥 Собираю видео из фото отелей — займёт 1–3 минуты…")
    try:
        await context.bot.send_chat_action(chat, ChatAction.UPLOAD_VIDEO)
    except Exception:
        pass
    import video as video_mod
    out = f"/tmp/reel_{did}_{int(time.time())}.mp4"
    try:
        await asyncio.to_thread(video_mod.render_reel, groups, title, sub, out, palette=pal)
    except Exception as e:
        log.warning("reel render failed: %s", e)
        await context.bot.send_message(chat, f"😔 Не получилось собрать видео: {e}")
        return
    try:
        with open(out, "rb") as fh:
            await context.bot.send_video(chat, video=fh,
                                         caption="🎥 Видео готово! Музыку и озвучку удобно добавить в CapCut.",
                                         supports_streaming=True)
    except Exception as e:
        log.warning("reel send failed: %s", e)
        await context.bot.send_message(chat, "😔 Видео собралось, но не отправилось.")
    finally:
        try:
            os.remove(out)
        except Exception:
            pass


def _cover_photo(meta):
    """Пляжный кадр для обложки карусели: «пляж <страна>» через Яндекс.Картинки."""
    for g in meta.get("groups") or []:
        c = (g.get("country") or "").strip()
        if not c:
            continue
        try:
            u, sc = offers.beach_photo(c, "")
        except Exception as e:
            log.debug("cover photo %s: %s", c, e)
            continue
        if u and sc >= 0.6:
            return u
    return ""


async def _send_carousel(context, chat, meta, did, palette=None):
    groups = meta.get("groups") or []
    if not groups:
        await context.bot.send_message(chat, "Не для чего делать карусель — в подборке нет туров.")
        return
    title, sub = _digest_title(meta)
    try:
        await context.bot.send_chat_action(chat, ChatAction.UPLOAD_PHOTO)
    except Exception:
        pass
    out_dir = f"/tmp/car_{did}_{int(time.time())}"
    try:
        pal = palette or meta.get("palette") or "yellow"
        cover = meta.get("cover") or ""
        if not cover:
            cover = await asyncio.to_thread(_cover_photo, meta)
        paths = await asyncio.to_thread(carousel.render_carousel, title, sub, groups, out_dir,
                                        palette=pal, cover=cover)
    except Exception as e:
        log.warning("carousel render failed: %s", e)
        paths = []
    if not paths:
        await context.bot.send_message(chat, "😔 Не получилось нарисовать карусель.")
        return
    files = []
    media = []
    for i, p in enumerate(paths):
        fh = open(p, "rb")
        files.append(fh)
        cap = "🖼 Карусель: сохрани фото и выложи в Instagram" if i == 0 else ""
        media.append(InputMediaPhoto(media=fh, caption=cap))
    try:
        await context.bot.send_media_group(chat, media)
    except Exception as e:
        log.warning("carousel send failed: %s", e)
        await context.bot.send_message(chat, f"😔 Не смогла отправить карусель: {e}")
    finally:
        for fh in files:
            try:
                fh.close()
            except Exception:
                pass
        try:
            import shutil
            shutil.rmtree(out_dir, ignore_errors=True)
        except Exception:
            pass


async def digest_topic(update: Update, context):
    """Клик по теме подборки: отмечает/снимает тему, поиск не запускается."""
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    parts = (q.data or "").split("|")
    val = parts[1] if len(parts) > 1 else ""
    sel = _dg_sel(context)
    if val in ("none", "all", ""):
        sel["topic"] = ""
        await q.answer("Тема снята")
    else:
        sel["topic"] = "" if sel.get("topic") == val else val
        await q.answer("Тема: " + TOPICS.get(sel["topic"], "—"))
    try:
        await q.edit_message_text(digest_menu_text(sel), reply_markup=digest_kb(sel))
    except Exception as e:
        log.warning("digest topic edit failed: %s", e)


async def digest_go(update: Update, context):
    """Кнопка «Показать подборку»: запускает поиск с накопленным выбором."""
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    sel = _dg_sel(context)
    country = sel.get("country") or "all"
    topic = sel.get("topic") or ""
    if topic and topic != "week" and country == "all":
        country = "top10"
    await send_digest(update, context, kind=sel.get("kind") or "all",
                      country=country, topic=topic)


async def digest_daily(context: ContextTypes.DEFAULT_TYPE):
    chat = int(get_setting("chat_id") or 0)
    if not chat:
        log.warning("digest: chat_id не сохранён (напиши боту /start)")
        return
    try:
        await send_digest(context)
    except Exception:
        log.exception("digest_daily failed")


async def digest_button(update: Update, context):
    await ask_digest(update, context)


async def digest_cb(update: Update, context):
    q = update.callback_query
    if not is_admin(update):
        await q.answer("Это личный бот. Доступа нет.", show_alert=True)
        return
    await q.answer()
    parts = (q.data or "").split("|")
    if len(parts) != 3:
        return
    _, kind, country = parts
    await send_digest(update, context, kind=kind, country=country)

async def on_error(update, context):
    log.error("Ошибка: %s", context.error, exc_info=context.error)

def main():
    init_db()
    log.info("База: %s", DB)
    if not HAS_VOLUME:
        log.warning("Папка /data не найдена — база во временном файле")
    if not OPENROUTER_KEY:
        log.warning("OPENROUTER_API_KEY не задан — раздел «Контент» не будет работать")
    app = Application.builder().token(TOKEN).build()

    app.add_handler(MessageHandler(filters.ALL, auth_gate), group=-1)

    FALLBACKS = [CommandHandler("cancel", cancel),
                 MessageHandler(filters.Regex(CANCEL_RE), cancel)]

    conv_h = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^(?:➕\s*)?Добавить\s+отель$"), h_start)],
        states={
            H_RESORT: [nav_handler(), MessageHandler(m_text, h_resort)],
            H_NAME: [nav_handler(), MessageHandler(m_text, h_name)],
            H_STARS: [nav_handler(), MessageHandler(m_text, h_stars)],
            H_PRICE: [nav_handler(), MessageHandler(m_text, h_price)],
            H_NIGHTS: [nav_handler(), MessageHandler(m_text, h_nights)],
            H_URL: [nav_handler(), MessageHandler(m_text, h_url)],
            H_NOTE: [nav_handler(), MessageHandler(m_text, h_note)],
            H_TAGS: [nav_handler(), MessageHandler(m_text, h_tags)],
        },
        fallbacks=FALLBACKS,
    )
    conv_s = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^(?:🔍\s*)?Поиск$"), s_start)],
        states={S_Q: [nav_handler(), MessageHandler(m_text, s_query)]},
        fallbacks=FALLBACKS,
    )
    conv_c = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^(?:➕\s*)?Добавить\s+клиента$"), c_start)],
        states={
            C_NAME: [nav_handler(), MessageHandler(m_text, c_name)],
            C_DEP: [nav_handler(), MessageHandler(m_text, c_dep)],
            C_DEPT: [nav_handler(), MessageHandler(m_text, c_dept)],
            C_ARR: [nav_handler(), MessageHandler(m_text, c_arr)],
            C_ARRT: [nav_handler(), MessageHandler(m_text, c_arrt)],
            C_CHIN: [nav_handler(), MessageHandler(m_text, c_chin)],
            C_CHINT: [nav_handler(), MessageHandler(m_text, c_chint)],
            C_CHOUT: [nav_handler(), MessageHandler(m_text, c_chout)],
            C_HOTEL: [nav_handler(), MessageHandler(m_text, c_hotel)],
            C_TRANS: [nav_handler(), MessageHandler(m_text, c_trans)],
            C_PAID: [nav_handler(), MessageHandler(m_text, c_paid)],
            C_DUE: [nav_handler(), MessageHandler(m_text, c_due)],
            C_CONTACT: [nav_handler(), MessageHandler(m_text, c_contact)],
            C_NOTE: [nav_handler(), MessageHandler(m_text, c_note)],
        },
        fallbacks=FALLBACKS,
    )
    conv_r = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^(?:➕\s*)?Добавить\s+напоминание$"), r_start)],
        states={
            R_WHAT: [nav_handler(), MessageHandler(m_text, r_what)],
            R_DATE: [nav_handler(), MessageHandler(m_text, r_date)],
            R_TIME: [nav_handler(), MessageHandler(m_text, r_time)],
            R_CLIENT: [nav_handler(), MessageHandler(m_text, r_client)],
            R_NOTE: [nav_handler(), MessageHandler(m_text, r_note)],
        },
        fallbacks=FALLBACKS,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(conv_h)
    app.add_handler(conv_s)
    app.add_handler(conv_c)
    app.add_handler(conv_r)
    app.add_handler(MessageHandler(filters.Regex(r"^(?:📋\s*)?Все\s+отели$"), hotels_list))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:📋\s*)?Все\s+клиенты$"), clients_list))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:📋\s*)?Напоминания$"), reminders_list))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:🔄\s*)?Ещё\s+вариант$"), ct_more))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:✂️\s*)?Короче$"), ct_shorter))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:💾\s*)?Сохранить$"), ct_save))
    app.add_handler(MessageHandler(filters.Regex(DIGEST_RE), digest_button))
    app.add_handler(CallbackQueryHandler(digest_cb, pattern=r"^dg\|"))
    app.add_handler(CallbackQueryHandler(digest_select, pattern=r"^dgs\|"))
    app.add_handler(CallbackQueryHandler(digest_country, pattern=r"^dgc\|"))
    app.add_handler(CallbackQueryHandler(digest_go, pattern=r"^dggo$"))
    app.add_handler(CallbackQueryHandler(digest_part_cb, pattern=r"^dgp\|"))
    app.add_handler(CallbackQueryHandler(digest_topic, pattern=r"^dgt\|"))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:🎬\s*)?Идеи\s+рилсов$"), ct_ideas_reels))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:📝\s*)?Идеи\s+постов$"), ct_ideas_posts))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:🖼\s*)?Инфо-?карусель$"), ct_carousel_prompt))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:📰\s*)?Новости\s+туризма$"), ct_news))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:🗓\s*)?Контент-?план$"), ct_plan))
    app.add_handler(MessageHandler(
        filters.Regex(r"^(?:(?:🎨|✍️)\s*)?(?:Новая\s+тема|Пост\s+по\s+теме)$"), ct_prompt))
    app.add_handler(MessageHandler(filters.Regex(r"^(?:📋\s*)?Сохранённые$"), content_list))
    app.add_handler(CallbackQueryHandler(ct_ideas_kind_cb, pattern=r"^cti\|"))
    app.add_handler(CallbackQueryHandler(ct_carousel_topic_cb, pattern=r"^ctc\|"))
    app.add_handler(CallbackQueryHandler(retry_cb, pattern=r"^retry\|"))
    app.add_handler(CallbackQueryHandler(pics_cb, pattern=r"^pics\|"))
    app.add_handler(CallbackQueryHandler(reel_variant_cb, pattern=r"^rv\|"))
    app.add_handler(MessageHandler(filters.Regex(CANCEL_RE), cancel_plain))
    app.add_handler(MessageHandler(filters.Regex(NAV_RE), menu))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, ct_input))
    app.add_error_handler(on_error)

    if app.job_queue:
        app.job_queue.run_daily(daily_check, time=dtime(7, 0, tzinfo=BOT_TZ))
        try:
            dh, dm = [int(x) for x in DIGEST_TIME.split(":")[:2]]
        except ValueError:
            dh, dm = 9, 0
        app.job_queue.run_daily(digest_daily, time=dtime(dh, dm, tzinfo=BOT_TZ))
        log.info("Подборка туров: ежедневно %02d:%02d (%s), каналы: %s",
                 dh, dm, BOT_TZ.key, ", ".join(TG_CHANNELS) or "—")
        app.job_queue.run_repeating(check_reminders, interval=300, first=10)
        log.info("Напоминания: проверка каждые 5 мин; вылеты ежедневно 07:00 (%s)", BOT_TZ.key)
    else:
        log.warning("JobQueue не установлен — напоминания не работают")

    log.info("Бот запущен")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
