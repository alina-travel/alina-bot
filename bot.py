import os, re, json, sqlite3, logging, asyncio, urllib.request, urllib.error
from datetime import datetime, date, time as dtime, timedelta, timezone

from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.constants import ChatAction
from telegram.ext import (Application, CommandHandler, ConversationHandler,
                          MessageHandler, filters, ContextTypes)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
ADMIN_USER = (os.environ.get("ADMIN_USER") or "alina8961").lower()

HAS_VOLUME = os.path.isdir("/data")
DB = "/data/bot.db" if HAS_VOLUME else "bot.db"

# ---------- ИИ ----------
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_KEY = (os.environ.get("OPENROUTER_API_KEY") or "").strip()

# если в Railway задать OPENROUTER_MODEL — берётся он, иначе перебираем бесплатные
AI_MODELS = []
for _m in [
    (os.environ.get("OPENROUTER_MODEL") or "").strip(),
    "openrouter/free",
    "deepseek/deepseek-chat-v3-0324:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "qwen/qwen-2.5-72b-instruct:free",
    "google/gemini-2.0-flash-exp:free",
]:
    if _m and _m not in AI_MODELS:
        AI_MODELS.append(_m)

# рефка Авиасейлс (если положишь в Railway переменную AVIASALES_REF — бот будет её вставлять)
AVIASALES_REF = (os.environ.get("AVIASALES_REF") or "").strip()

# сюда можно вписать 2–3 своих поста (между тройными кавычками), чтобы бот подражал тону
STYLE_EXAMPLES = """
"""

SYSTEM_PROMPT = """Ты пишешь посты для Алины — турагента, которая ведёт Instagram и Telegram-канал про путешествия. Она подбирает туры, отели и билеты, любит живую речь и терпеть не может канцелярит.

Голос:
- разговорно, по-дружески, как своим подписчикам;
- первая строка — цепляющий крючок: боль, вопрос или неожиданный факт (например: «Пять ночей в Турции дешевле, чем неделя в Сочи — и это не шутка»);
- короткие абзацы по 1–3 предложения, без воды;
- эмодзи по делу, 3–6 на пост, не в каждой строке;
- никаких «уважаемые клиенты», «наша компания предлагает», «в рамках акции»;
- факты только те, что дала Алина. Не выдумывай цены, даты, названия отелей и скидки. Если чего-то нет — пиши «цена по запросу» или [ЦЕНА];
- не обещай того, чего нет.

Формат ответа — строго такой, без лишних слов:

📱 INSTAGRAM
<пост 700–1100 знаков: первая строка-крючок, 3–5 абзацев, в конце призыв к действию — написать в личку или в комментарии>

✈️ TELEGRAM
<пост 400–700 знаков, чуть короче и суше, чем в инсте>

#️⃣ ХЭШТЕГИ
<8–12 хэштегов через пробел, с решёткой>

🎬 REELS
<идея ролика: 3–4 кадра и что написать на экране>
"""
if AVIASALES_REF:
    SYSTEM_PROMPT += ("\n\nРеферальная ссылка Авиасейлс: " + AVIASALES_REF +
                      "\nВставляй её, когда в посте речь про билеты: в Telegram — обязательно, в Instagram — если уместно.")
else:
    SYSTEM_PROMPT += ("\n\nСсылки на билеты не вставляй. Если по смыслу нужна ссылка — пиши: "
                      "«ссылки на билеты и туры — в шапке профиля».")
if STYLE_EXAMPLES.strip():
    SYSTEM_PROMPT += "\n\nПримеры постов Алины — подражай ритму и тону:\n" + STYLE_EXAMPLES.strip()


def _openrouter(messages, temperature=0.85):
    if not OPENROUTER_KEY:
        raise RuntimeError("в Railway не задан OPENROUTER_API_KEY")
    last = "нет ответа"
    for model in AI_MODELS:
        payload = json.dumps({
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": 1500,
        }).encode("utf-8")
        req = urllib.request.Request(
            OPENROUTER_URL, data=payload,
            headers={
                "Authorization": "Bearer " + OPENROUTER_KEY,
                "Content-Type": "application/json",
                "HTTP-Referer": "https://t.me/Bazahotelsbot",
                "X-Title": "Bazahotels bot",
            })
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
            if text:
                log.info("AI ok: %s", model)
                return text
            last = "пустой ответ"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "ignore")[:200]
            except Exception:
                pass
            log.warning("AI %s HTTP %s: %s", model, e.code, body)
            last = "HTTP %s" % e.code
            if e.code in (401, 402):
                break
        except Exception as e:
            log.warning("AI %s error: %s", model, e)
            last = str(e)
    raise RuntimeError(last)


async def ai(messages, temperature=0.85):
    return await asyncio.to_thread(_openrouter, messages, temperature)


TAGS = [
    "👶 с малышами", "👨👩👧 семейный", "💍 молодожёны", "🔞 18+", "🎉 молодёжный",
    "🤫 тихий", "🍸 тусовки рядом", "🏙 оживлённый центр",
    "🌳 зелёная территория", "🏡 камерный", "🏖 первая линия", "🏊 бассейн",
    "🏄 сёрф", "🤿 дайв", "💪 спорт", "🎭 анимация",
    "💼 бизнес", "💆 спа", "🍽 всё включено",
    "🐾 с животными", "🚫 без животных", "🚫👶 без детей",
]

MAIN_KB = ReplyKeyboardMarkup(
    [["🏨 Отели", "👥 Клиенты"], ["⏰ Напоминалки", "🎨 Контент"]], resize_keyboard=True)
HOTEL_KB = ReplyKeyboardMarkup(
    [["➕ Добавить отель", "📋 Все отели"], ["🔍 Поиск", "◀️ Меню"]], resize_keyboard=True)
CLIENT_KB = ReplyKeyboardMarkup(
    [["➕ Добавить клиента", "📋 Все клиенты"], ["◀️ Меню"]], resize_keyboard=True)
REM_KB = ReplyKeyboardMarkup(
    [["➕ Добавить напоминание", "📋 Напоминания"], ["◀️ Меню"]], resize_keyboard=True)
CONTENT_KB = ReplyKeyboardMarkup(
    [["🔄 Ещё вариант", "✂️ Короче"], ["💾 Сохранить", "🎨 Новая тема"],
     ["📋 Сохранённые", "◀️ Меню"]], resize_keyboard=True)
CANCEL_KB = ReplyKeyboardMarkup([["❌ Отмена"]], resize_keyboard=True)

(H_RESORT, H_NAME, H_STARS, H_PRICE, H_NIGHTS, H_URL, H_NOTE, H_TAGS) = range(8)
(C_NAME, C_DEP, C_DEPT, C_ARR, C_ARRT, C_CHIN, C_CHINT, C_CHOUT,
 C_HOTEL, C_TRANS, C_PAID, C_DUE, C_CONTACT, C_NOTE) = range(20, 34)
(R_WHAT, R_DATE, R_TIME, R_CLIENT, R_NOTE) = range(40, 45)
(S_Q,) = (50,)

# ловим кнопки по словам, без эмодзи — тогда смена эмодзи ничего не ломает
NAV_RE = r"(Меню|Отели|Клиенты|Напоминалки|Контент)"
m_text = filters.TEXT & ~filters.COMMAND & ~filters.Regex(r"Отмена")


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
    """)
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


def parse_date(s):
    if not s:
        return None
    s = s.strip().replace(",", ".").replace("-", ".").replace("/", ".")
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?", s)
    if not m:
        return None
    d, mo = int(m.group(1)), int(m.group(2))
    y = int(m.group(3)) if m.group(3) else date.today().year
    if y < 100:
        y += 2000
    try:
        dt = date(y, mo, d)
    except ValueError:
        return None
    if not m.group(3) and dt < date.today() - timedelta(days=180):
        try:
            dt = dt.replace(year=y + 1)
        except ValueError:
            pass
    return dt


def parse_time(s):
    if not s:
        return ""
    s = s.strip().replace(".", ":").replace(" ", "")
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})?", s)
    if not m:
        return s
    return f"{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}"


def fmt_date(iso):
    if not iso:
        return "—"
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return iso


def days_to(iso):
    try:
        return (datetime.strptime(iso, "%Y-%m-%d").date() - date.today()).days
    except (ValueError, TypeError):
        return None


def clean(s):
    s = (s or "").strip()
    return "" if s in {"-", "—", "нет", "Нет", "0"} else s


async def guard(update):
    u = update.effective_user
    if not u:
        return False
    if (ADMIN_ID and u.id == ADMIN_ID) or (u.username or "").lower() == ADMIN_USER:
        return True
    await update.message.reply_text("Это личный бот. Доступа нет.")
    return False


async def ask(update, text):
    await update.message.reply_text(text, reply_markup=CANCEL_KB)


def ct_stop(context):
    ct = context.user_data.get("ct")
    if ct:
        ct["wait"] = False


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
        "🎨 Контент — посты для Инсты, ТГ и идея рилса\n\n"
        "Выбирай кнопку внизу.",
        reply_markup=MAIN_KB)


async def whoami(update, context):
    u = update.effective_user
    await update.message.reply_text(f"Твой ID: {u.id}\nНик: @{u.username or '—'}")


async def cancel(update, context):
    ct_stop(context)
    await update.message.reply_text("Отменила. Что дальше?", reply_markup=MAIN_KB)
    return ConversationHandler.END


async def nav_exit(update, context):
    await menu(update, context)
    return ConversationHandler.END


def nav_handler():
    return MessageHandler(filters.Regex(NAV_RE), nav_exit)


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
        await ct_prompt(update, context)
    else:
        await start(update, context)


# ---------- ОТЕЛИ ----------

def hotel_card(r):
    parts = [f"🏨 <b>{r['resort'] or '—'} — {r['name'] or '—'}</b>"]
    if r["stars"]:
        parts.append(f"⭐️ {r['stars']}")
    if r["price"] or r["nights"]:
        parts.append(f"💰 {r['price'] or '—'} · {r['nights'] or '—'} ночей")
    if r["tags"]:
        parts.append(" · ".join(r["tags"].split(", ")))
    if r["note"]:
        parts.append(f"📝 {r['note']}")
    if r["url"]:
        parts.append(f"🔗 {r['url']}")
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
            h["resort"], h["name"],
            " · ".join(chosen) if chosen else "без категорий"),
        reply_markup=HOTEL_KB, parse_mode="HTML")
    return ConversationHandler.END


# ---------- ПОИСК ----------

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


# ---------- КЛИЕНТЫ ----------

def client_card(r):
    parts = [f"👥 <b>{r['name'] or '—'}</b>"]
    d = days_to(r["dep"])
    if d is not None:
        if d > 0:
            parts.append(f"⏳ через {d} дн.")
        elif d == 0:
            parts.append("✈️ <b>вылет сегодня!</b>")
        else:
            parts.append(f"✔️ вылетел(а) {abs(d)} дн. назад")
    ride = f"✈️ {fmt_date(r['dep'])} {r['dep_time'] or ''} → {fmt_date(r['arr'])} {r['arr_time'] or ''}"
    parts.append(ride.replace("  ", " ").strip())
    if r["checkin"] or r["checkout"]:
        stay = (f"🏨 Заселение {fmt_date(r['checkin'])} {r['checkin_time'] or ''}"
                f" · выезд {fmt_date(r['checkout'])}")
        parts.append(stay.replace("  ", " ").strip())
    if r["hotel"]:
        parts.append(f"🏩 {r['hotel']}")
    if r["transfer"]:
        parts.append(f"🚐 {r['transfer']}")
    if r["paid"] or r["due"]:
        parts.append(f"💰 Оплачено {r['paid'] or '—'} · осталось {r['due'] or '—'}")
    if r["contact"]:
        parts.append(f"📞 {r['contact']}")
    if r["note"]:
        parts.append(f"📝 {r['note']}")
    return "\n".join(parts)


async def clients_list(update: Update, context=None):
    con = db()
    rows = con.execute(
        "SELECT * FROM clients ORDER BY CASE WHEN dep IS NULL OR dep='' THEN 1 ELSE 0 END,"
        " dep LIMIT 30").fetchall()
    con.close()
    if not rows:
        await update.message.reply_text(
            "Клиентов пока нет. «➕ Добавить клиента»", reply_markup=CLIENT_KB)
        return
    text = "\n\n".join(client_card(r) for r in rows)
    await update.message.reply_text(f"👥 <b>Клиентов: {len(rows)}</b>\n\n" + text,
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


# ---------- НАПОМИНАЛКИ ----------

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
        s = f"⏰ {fmt_date(r['rdate'])} {r['rtime'] or ''} — {r['what']}".rstrip()
        if r["client"]:
            s += f"\n   👤 {r['client']}"
        if r["contact"]:
            s += f" · {r['contact']}"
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
        f"Записала ⏰\n{fmt_date(r['rdate'])} {r['rtime']} — {r['what']}",
        reply_markup=REM_KB)
    return ConversationHandler.END


# ---------- КОНТЕНТ ----------

async def ct_prompt(update, context):
    context.user_data.setdefault("ct", {})["wait"] = True
    await ask(update,
              "🎨 О чём пост? Напиши тему, страну или отель.\n\n"
              "Например: «Турция в мае с детьми» или «почему Хайнань дешевле Пхукета».")


async def ct_input(update, context):
    ct = context.user_data.get("ct") or {}
    if not ct.get("wait"):
        return
    topic = (update.message.text or "").strip()
    if len(topic) < 3:
        await ask(update, "Слишком коротко. Напиши тему чуть подробнее.")
        return
    ct["wait"] = False
    ct["topic"] = topic
    ct["text"] = ""
    context.user_data["ct"] = ct
    await ct_generate(update, context, topic, mode="new")


async def ct_generate(update, context, topic, mode="new", prev=None):
    try:
        await update.message.chat.send_action(ChatAction.TYPING)
    except Exception:
        pass
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    if mode == "more":
        user = (f"Тема поста: {topic}\n\nСделай ДРУГОЙ вариант: другой заголовок-крючок, "
                f"другая подача. Прошлый не повторяй.")
        temp = 0.95
    elif mode == "short":
        user = (f"Тема поста: {topic}\n\nВот прошлый текст:\n{prev}\n\n"
                f"Сократи: Instagram до 450–550 знаков, Telegram до 250–350 знаков. "
                f"Крючок оставь, смысл не теряй. Формат тот же.")
        temp = 0.6
    else:
        user = f"Тема поста: {topic}"
        temp = 0.85
    msgs.append({"role": "user", "content": user})
    try:
        text = await ai(msgs, temp)
    except Exception as e:
        log.warning("content ai error: %s", e)
        await update.message.reply_text(
            f"😔 ИИ не ответил ({e}).\nПопробуй «🔄 Ещё вариант» или новую тему.",
            reply_markup=CONTENT_KB)
        return
    context.user_data.setdefault("ct", {})["text"] = text
    await update.message.reply_text(text[:4000], reply_markup=CONTENT_KB)


async def ct_more(update, context):
    ct = context.user_data.get("ct") or {}
    if not ct.get("topic"):
        await ct_prompt(update, context)
        return
    await ct_generate(update, context, ct["topic"], mode="more")


async def ct_shorter(update, context):
    ct = context.user_data.get("ct") or {}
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
    await update.message.reply_text("💾 Сохранила ✅\nНовый пост — кнопка «🎨 Новая тема».",
                                    reply_markup=CONTENT_KB)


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


# ---------- РАССЫЛКИ ----------

async def daily_check(context: ContextTypes.DEFAULT_TYPE):
    chat = int(get_setting("chat_id") or 0)
    if not chat:
        return
    today = date.today()
    con = db()
    due = con.execute("SELECT * FROM reminders WHERE done=0 AND rdate<=?",
                      (today.isoformat(),)).fetchall()
    for r in due:
        txt = f"⏰ <b>Напоминание</b>\n{r['what']}"
        if r["client"]:
            txt += f"\n👤 {r['client']}"
        if r["contact"]:
            txt += f"\n📞 {r['contact']}"
        if r["note"]:
            txt += f"\n📝 {r['note']}"
        try:
            await context.bot.send_message(chat, txt, parse_mode="HTML")
        except Exception as e:
            log.warning("reminder send failed: %s", e)
        con.execute("UPDATE reminders SET done=1 WHERE id=?", (r["id"],))

    tomorrow = (today + timedelta(days=1)).isoformat()
    days3 = (today + timedelta(days=3)).isoformat()
    for c in con.execute("SELECT * FROM clients WHERE dep=?", (tomorrow,)).fetchall():
        txt = (f"✈️ <b>Завтра вылет: {c['name']}</b>\n"
               f"Онлайн-регистрация и документы.\n"
               f"Вылет {fmt_date(c['dep'])} {c['dep_time'] or ''}\n"
               f"Отель: {c['hotel'] or '—'}\nТрансфер: {c['transfer'] or '—'}\n"
               f"Связь: {c['contact'] or '—'}")
        try:
            await context.bot.send_message(chat, txt, parse_mode="HTML")
        except Exception as e:
            log.warning("departure send failed: %s", e)
    for c in con.execute("SELECT * FROM clients WHERE dep=?", (days3,)).fetchall():
        try:
            await context.bot.send_message(
                chat,
                f"⏳ Через 3 дня вылет: <b>{c['name']}</b> — проверить документы и трансфер.",
                parse_mode="HTML")
        except Exception as e:
            log.warning("dep3 send failed: %s", e)
    con.commit()
    con.close()


def main():
    init_db()
    log.info("База: %s", DB)
    if not HAS_VOLUME:
        log.warning("Папка /data не найдена — база во временном файле, "
                    "при пересборке может стереться")
    if not OPENROUTER_KEY:
        log.warning("OPENROUTER_API_KEY не задан — раздел «Контент» не будет работать")
    app = Application.builder().token(TOKEN).build()

    FALLBACKS = [CommandHandler("cancel", cancel),
                 MessageHandler(filters.Regex(r"Отмена"), cancel)]

    conv_h = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"Добавить\s+отель"), h_start)],
        states={
            H_RESORT: [nav_handler(), MessageHandler(m_text, h_resort)],
            H_NAME: [nav_handler(), MessageHandler(m_text, h_name)],
            H_STARS: [nav_handler(), MessageHandler(m_text, h_stars)],
            H_URL: [nav_handler(), MessageHandler(m_text, h_url)],
            H_NOTE: [nav_handler(), MessageHandler(m_text, h_note)],
            H_TAGS: [nav_handler(), MessageHandler(m_text, h_tags)],
        },
        fallbacks=FALLBACKS,
    )
    conv_s = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"Поиск"), s_start)],
        states={S_Q: [nav_handler(), MessageHandler(m_text, s_query)]},
        fallbacks=FALLBACKS,
    )
    conv_c = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"Добавить\s+клиента"), c_start)],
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
        entry_points=[MessageHandler(filters.Regex(r"Добавить\s+напоминание"), r_start)],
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
    app.add_handler(CommandHandler("id", whoami))
    app.add_handler(conv_h)
    app.add_handler(conv_s)
    app.add_handler(conv_c)
    app.add_handler(conv_r)
    app.add_handler(MessageHandler(filters.Regex(r"Все\s+отели"), hotels_list))
    app.add_handler(MessageHandler(filters.Regex(r"Все\s+клиенты"), clients_list))
    app.add_handler(MessageHandler(filters.Regex(r"Напоминани"), reminders_list))
    app.add_handler(MessageHandler(filters.Regex(r"Сохранённые"), content_list))
    app.add_handler(MessageHandler(filters.Regex(r"Ещё\s+вариант"), ct_more))
    app.add_handler(MessageHandler(filters.Regex(r"Короче"), ct_shorter))
    app.add_handler(MessageHandler(filters.Regex(r"Сохранить"), ct_save))
    app.add_handler(MessageHandler(filters.Regex(r"Новая\s+тема"), ct_prompt))
    app.add_handler(MessageHandler(filters.Regex(NAV_RE), menu))
    app.add_handler(MessageHandler(m_text, ct_input))

    if app.job_queue:
        app.job_queue.run_daily(daily_check,
                                time=dtime(hour=7, minute=0, tzinfo=timezone.utc))
    log.info("Бот запущен")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
