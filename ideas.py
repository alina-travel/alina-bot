# -*- coding: utf-8 -*-
"""Контент-помощник: сценарии Reels, идеи рилсов/постов, инфо-карусели,
новости туризма и контент-план.

Здесь только «чистые» функции: промпты, разбор ответов ИИ, шаблоны-заглушки
и сбор новостей из RSS. Вызов ИИ и отправка в Telegram — в bot.py.
"""
import os
import re
import json
import logging
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

log = logging.getLogger("ideas")

# --------------------------------------------------------------------------
# Голос и правила съёмки
# --------------------------------------------------------------------------

VOICE = """Ты — контент-помощник Алины, турагента из Москвы. Она ведёт Instagram и Telegram-канал про путешествия, подбирает туры и отели. Пишешь живой разговорной речью, как своим подписчикам, без канцелярита («в рамках акции», «уважаемые клиенты» — нельзя). Эмодзи по делу.

Главное правило — Алина снимает всё САМА на телефон за 5 минут:
можно: говорящая голова (селфи-видео), скринкаст экрана (бот, карусель, карточка тура, переписка, сайт), текст на экране под музыку, закадровый голос поверх фото отеля/пляжа/города из интернета, фото из галереи.
нельзя: актёры, дети, реквизит, съёмки в отеле и на пляже, замки из песка, мама с чаем на берегу, поездки на локацию, «сними, как ты идёшь по набережной».
Факты не выдумывай: если цены/дат нет — пиши без них или «цена по запросу»."""


def _clean(text):
    """Убираем markdown-звёздочки, решётки и нумерацию заголовков."""
    t = (text or "").replace("**", "").replace("__", "")
    t = re.sub(r"(?m)^\s*[#>]{1,3}\s*", "", t)
    t = re.sub(r"(?m)^\s*\*\s+", "- ", t)
    return t.strip()


# --------------------------------------------------------------------------
# 1. Сценарий Reels: заголовок, хук, триггер, кадры
# --------------------------------------------------------------------------

REEL_LABELS = [
    ("title", r"заголовок"),
    ("hook", r"хук"),
    ("trigger", r"триггер"),
    ("shot", r"кадр"),
    ("onscreen", r"текст\s+на\s+экране"),
    ("voice", r"(?:что\s+сказать|голос|озвучка)"),
    ("caption", r"подпись"),
    ("hashtags", r"хэштеги|хештеги"),
]

_LABEL_RE = re.compile(
    r"^\s*(?:[🔹•\-–—]|\d+\.)?\s*"
    r"(?P<key>заголовок|хук|триггер|кадр\s*\d*|текст\s+на\s+экране|"
    r"что\s+сказать|голос|озвучка|подпись|хэштеги|хештеги)"
    r"\s*(?:\((?P<dur>[^)]*)\))?\s*[:—\-]\s*(?P<val>.*)$",
    re.IGNORECASE)


def reel_script_messages(theme, facts="", duration=18):
    user = ["Сделай сценарий Reels на 15–25 секунд, который Алина запишет сама за 5 минут."]
    if theme:
        user.append(f"Тема / тур: {theme}")
    if facts:
        user.append(f"Факты (только из них бери цены, даты, отели):\n{facts}")
    user.append(
        "Структура ответа строго по блокам, каждый блок с новой строки, без markdown:\n"
        "ЗАГОЛОВОК: короткое название ролика (как в шапке)\n"
        "ХУК (0–3 с): первая фраза, которая останавливает скролл\n"
        "ТРИГГЕР: боль/эмоция/инсайт, из-за которого досмотрят до конца\n"
        "КАДР 1 (0–3 с): что в кадре и что говоришь\n"
        "КАДР 2 (3–8 с): ...\n"
        "КАДР 3 (8–14 с): ...\n"
        "КАДР 4 (14–18 с): ...\n"
        "ТЕКСТ НА ЭКРАНЕ: 2–3 короткие надписи (через |)\n"
        "ЧТО СКАЗАТЬ: полный текст озвучки связно, 30–50 слов\n"
        "ПОДПИСЬ: подпись под ролик 250–400 знаков с призывом написать в личку\n"
        "ХЭШТЕГИ: 6–10 хэштегов через пробел\n"
        "Кадры — только перечисленные выше простые форматы. Никаких актёров, детей, реквизита, "
        "съёмок в отеле и на пляже.")
    return [{"role": "system", "content": VOICE},
            {"role": "user", "content": "\n".join(user)}]


def parse_reel_script(text):
    """Разбирает ответ ИИ в словарь: title, hook, trigger, shots[{dur, text}], ..."""
    out = {"title": "", "hook": "", "trigger": "", "shots": [], "onscreen": "",
           "voice": "", "caption": "", "hashtags": ""}
    cur = None
    buf = {}

    def flush():
        nonlocal cur, buf
        if cur is None:
            return
        val = " ".join(x.strip() for x in buf.get("lines", []) if x and x.strip()).strip()
        key = buf.get("key")
        if not val:
            return
        if key == "shot":
            out["shots"].append({"dur": buf.get("dur", ""), "text": val})
        elif key in out:
            out[key] = val
        cur = None
        buf = {}

    for raw in _clean(text).splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = _LABEL_RE.match(line)
        if m:
            flush()
            key = m.group("key").lower()
            if key.startswith("кадр"):
                key = "shot"
            elif key.startswith("заголов"):
                key = "title"
            elif key.startswith("хук"):
                key = "hook"
            elif key.startswith("триггер"):
                key = "trigger"
            elif key.startswith("подпис"):
                key = "caption"
            elif key.startswith("текст"):
                key = "onscreen"
            elif key in ("голос", "озвучка") or key.startswith("что"):
                key = "voice"
            elif key.startswith(("хэшт", "хешт")):
                key = "hashtags"
            cur = key
            buf = {"key": key, "dur": (m.group("dur") or "").strip(),
                   "lines": [m.group("val") or ""]}
        elif cur is not None:
            buf["lines"].append(line)
    flush()
    return out


def reel_script_fallback(theme="", facts=None):
    """Сценарий-заглушка — если ИИ не ответил. Всё снимается на телефон за 5 минут."""
    f = facts or {}
    loc = (f.get("loc") or theme or "море").strip()
    hotel = (f.get("hotel") or "").strip()
    price = (f.get("price") or "").strip()
    nights = (f.get("nights") or "").strip()
    meal = (f.get("meal") or "").strip()
    short = f"{hotel}, {loc}" if hotel else loc
    price_ph = price or "цена по запросу"
    cooked = " · ".join(x for x in (f"{short}", nights, meal, price_ph) if x)
    return {
        "title": f"{loc}: сколько это стоит на самом деле",
        "hook": f"«{loc} — {price_ph}. Это не опечатка».",
        "trigger": "Устала от цен «от 30 тысяч» и мелкого шрифта в описании — вот честная цена на сегодня.",
        "shots": [
            {"dur": "0–3 с", "text": "Селфи-видео, лицо крупно, говоришь хук. Ничего снимать вокруг не нужно."},
            {"dur": "3–8 с", "text": f"Скринкаст карточки тура: {cooked}. Зажми экран и покажи цену и отель."},
            {"dur": "8–14 с", "text": "Снова селфи: что включено — перелёт, отель, трансфер, страховка, багаж по тарифу."},
            {"dur": "14–18 с", "text": "Селфи: «Мест по этой цене мало — пиши „хочу“ в личку, подберу под твои даты»."},
        ],
        "onscreen": f"{loc} | {price_ph} | пиши «хочу» в личку",
        "voice": (f"{loc} — {price_ph}. {short}. {nights} {meal}. Включено: перелёт, отель, "
                  f"трансфер и страховка. Цена такая не каждый день — пиши «хочу» в личку, "
                  f"подберу под твои даты."),
        "caption": (f"Если собиралась на море в этом сезоне — посмотри цену 👀\n\n"
                    f"{cooked}\n\nВключено: перелёт, отель, трансфер, страховка (багаж — по тарифу).\n"
                    f"Мест по этой цене немного. Пиши «хочу» в личку — подберу под твои даты 💌"),
        "hashtags": "#море #горящиеТуры #отпуск #путешествия #туризм #отдых #кудапоехать #путёвки",
    }


def format_reel_script(d, duration=18):
    """Красивый текст сценария для Telegram."""
    if not d:
        return ""
    for k in ("title", "hook", "trigger"):
        if not d.get(k):
            fb = reel_script_fallback()
            d[k] = fb[k]
    if not d.get("shots"):
        d["shots"] = reel_script_fallback()["shots"]
    lines = [f"🎬 <b>СЦЕНАРИЙ REELS · {duration} сек</b>",
             f"📌 <b>Заголовок:</b> {d.get('title', '')}",
             f"⚡️ <b>Хук (0–3 с):</b> {d.get('hook', '')}",
             f"🔥 <b>Триггер:</b> {d.get('trigger', '')}",
             "",
             "<b>🎥 Кадры</b>"]
    for i, s in enumerate(d.get("shots") or [], 1):
        dur = (s.get("dur") or "").strip()
        lines.append(f"{i}. " + (f"<b>{dur}</b> " if dur else "")
                     + (s.get("text") or "").strip())
    if d.get("onscreen"):
        lines += ["", f"💬 <b>Текст на экране:</b> {d['onscreen']}"]
    if d.get("voice"):
        lines += [f"🎙 <b>Что сказать:</b> {d['voice']}"]
    if d.get("caption"):
        lines += ["", f"📝 <b>Подпись к ролику</b>\n{d['caption']}"]
    if d.get("hashtags"):
        lines += ["", d["hashtags"]]
    lines += ["", "📲 Снимаешь на телефон: селфи-видео + скринкаст. Никаких съёмок в отеле."]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 2. Идеи рилсов и постов
# --------------------------------------------------------------------------

# Банк простых идей рилсов: (идея, формат съёмки, хук)
REEL_IDEAS_BANK = [
    ("Цена дня: один тур, одна цифра", "селфи + скринкаст карточки тура",
     "«Смотри, что нашла на сегодня»"),
    ("3 ошибки, из-за которых тур дорожает", "текст на экране под музыку",
     "«Ты платишь за тур на 20% больше, если делаешь так»"),
    ("Куда полететь в этом месяце за адекватные деньги", "говорящая голова",
     "«Месяц только начался, а цены уже выросли»"),
    ("Ответ на вопрос подписчицы", "скринкаст переписки + селфи",
     "«Мне вчера написали: „А правда, что…“»"),
    ("Что входит в тур и за что доплачиваешь отдельно", "скринкаст + закадровый голос",
     "«Багаж не входит — и это не самое обидное»"),
    ("Отель за те же деньги, но лучше", "скринкаст двух карточек рядом",
     "«Один и тот же бюджет — а разница огромная»"),
    ("Миф про горящие туры", "говорящая голова",
     "«Горящие туры — это не то, что ты думаешь»"),
    ("Сколько стоит неделя на море сейчас", "селфи + цифра на экране",
     "«Сколько стоит неделя на море в этом месяце — честно»"),
    ("Одна страна — три разных отдыха", "скринкаст карусели",
     "«Один и тот же курорт может быть раем и адом»"),
    ("Чек-лист перед вылетом", "текст на экране под музыку",
     "«Проверь это до вылета — иначе платить в аэропорту»"),
    ("Неочевидное направление дешевле Турции", "селфи + фото из интернета",
     "«Турция — не самое дешёвое море. Правда»"),
    ("Разбор подборки: что бы я взяла сама", "скринкаст подборки + голос",
     "«Из десяти туров я бы взяла этот»"),
    ("Виза/документы: коротко и без паники", "говорящая голова",
     "«Собираешься заграницу — послушай 15 секунд»"),
    ("Сравнение: отель 3* и 5* за одну цену", "скринкаст двух карточек",
     "«Одна цена — а разница как между небом и землёй»"),
]

POST_IDEAS_BANK = {
    "trigger": [
        ("Ты платишь за тур больше, чем нужно", "боль про переплату → 5 причин → «пришли даты, посчитаю»"),
        ("Отпуск кончился, а денег уже нет", "про бюджет в отпуске → как считать → «подберу в твой бюджет»"),
        ("«Потом забронирую» — самая дорогая фраза", "цены растут → пример → «пиши сейчас»"),
        ("Не бери тур, пока не проверишь эти 3 пункта", "чек-лист → «пришлю проверенный вариант»"),
        ("Отель на фото и в жизни", "разочарование → как читать отзывы → «подберу проверенный»"),
    ],
    "info": [
        ("Куда поехать в этом месяце: 5 направлений", "короткий список с ценой и погодой"),
        ("Что входит в тур: разбор по пунктам", "перелёт, отель, трансфер, страховка, багаж"),
        ("Как выбрать отель по отзывам", "3 признака хорошего отеля"),
        ("Стамбул за 2 дня: маршрут", "что успеть, где жить, что попробовать"),
        ("Виза в ОАЭ: что нужно в этом году", "документы, сроки, нюансы"),
        ("С детьми на море: что важно в отеле", "питание, бассейн, анимация, пляж"),
    ],
    "selling": [
        ("Тур дня: цена и что входит", "карточка тура + призыв в личку"),
        ("Отель недели: почему именно он", "3 причины + цена"),
        ("Сравнение: два отеля за одни деньги", "что лучше и для кого"),
        ("Последние места по акции", "цена + дата + дедлайн"),
    ],
}

def reel_ideas_messages(n=8, theme=""):
    user = (f"Придумай {n} идей Reels для Алины"
            + (f" на тему «{theme}»" if theme else " (туры, отели, отпуск, море)") + ".\n"
            "Каждая идея — то, что она реально снимет сама за 5 минут на телефон.\n"
            "Формат каждой строки строго такой, одна идея — одна строка:\n"
            "1. ИДЕЯ | формат съёмки (селфи / скринкаст / текст на экране) | хук одной фразой\n"
            f"Ровно {n} строк, нумерация с 1, без пояснений и без пустых строк.")
    return [{"role": "system", "content": VOICE},
            {"role": "user", "content": user}]


def parse_ideas(text):
    """Строки вида «1. идея | формат | хук» → список (идея, формат, хук)."""
    out = []
    for raw in _clean(text).splitlines():
        line = raw.strip()
        if not re.match(r"^\d+[\.\)]\s+", line):
            continue
        line = re.sub(r"^\d+[\.\)]\s+", "", line)
        parts = [p.strip() for p in re.split(r"\s*[|—–]\s*", line, maxsplit=2)]
        if not parts or not parts[0]:
            continue
        while len(parts) < 3:
            parts.append("")
        out.append((parts[0], parts[1], parts[2]))
    return out


def reel_ideas_fallback(n=8, seed=None):
    n = max(1, min(n, len(REEL_IDEAS_BANK)))
    start = (seed or datetime.now().toordinal()) % len(REEL_IDEAS_BANK)
    return [REEL_IDEAS_BANK[(start + i) % len(REEL_IDEAS_BANK)] for i in range(n)]


def format_reel_ideas(items, title="🎬 Идеи рилсов"):
    if not items:
        return ""
    lines = [f"<b>{title}</b>", "Всё снимается на телефон за 5 минут 👇", ""]
    for i, (idea, fmt, hook) in enumerate(items, 1):
        lines.append(f"{i}. <b>{idea}</b>")
        if fmt:
            lines.append(f"   🎥 {fmt}")
        if hook:
            lines.append(f"   ⚡️ {hook}")
    lines += ["", "Понравилась идея — напиши её <b>номер</b> (например <b>3</b>), и я пришлю полный сценарий: заголовок, хук, триггер и кадры 👇"]
    return "\n".join(lines)


def post_ideas_messages(kind="mix", n=8):
    kinds = {
        "trigger": "триггерные посты (задевают боль, эмоцию, страхи)",
        "info": "информационные и полезные посты",
        "selling": "продающие посты с ценами",
        "mix": "смесь: триггерные, информационные и продающие",
    }
    user = (f"Придумай {n} идей постов для Алины: {kinds.get(kind, kinds['mix'])}.\n"
            "Формат каждой строки строго такой, одна идея — одна строка:\n"
            "1. ТИП (триггерный / информационный / продающий) | тема и крючок | о чём пост в 2–3 фразах\n"
            f"Ровно {n} строк, нумерация с 1, без пояснений.")
    return [{"role": "system", "content": VOICE},
            {"role": "user", "content": user}]


def post_ideas_fallback(kind="mix", n=8, seed=None):
    if kind in POST_IDEAS_BANK:
        pool = [(f"Триггерный пост", t, s) if kind == "trigger" else
                (f"Информационный пост" if kind == "info" else "Продающий пост", t, s)
                for t, s in POST_IDEAS_BANK[kind]]
    else:
        pool = []
        names = {"trigger": "Триггерный пост", "info": "Информационный пост",
                 "selling": "Продающий пост"}
        for k in ("trigger", "info", "selling"):
            pool += [(names[k], t, s) for t, s in POST_IDEAS_BANK[k]]
    start = (seed or datetime.now().toordinal()) % len(pool)
    out = []
    for i in range(min(n, len(pool))):
        out.append(pool[(start + i) % len(pool)])
    return out


def format_post_ideas(items, title="📝 Идеи постов"):
    if not items:
        return ""
    lines = [f"<b>{title}</b>", ""]
    for i, (kind, topic, about) in enumerate(items, 1):
        lines.append(f"{i}. <b>{topic}</b>")
        if kind:
            lines.append(f"   🏷 {kind}" + (f" · {about}" if about else ""))
        elif about:
            lines.append(f"   {about}")
    lines += ["", "Напиши <b>номер</b> идеи (например <b>2</b>) — сделаю готовый пост для Instagram и Telegram 📱"]
    return "\n".join(lines)


def post_fallback(topic=""):
    """Готовый пост, если ИИ недоступен: без выдуманных цен, только факты/призыв."""
    t = _clean(topic) or "Отпуск"
    head = t[:60]
    return (
        "📱 INSTAGRAM\n\n"
        f"{head} — разбираю по делу.\n\n"
        "Цены на туры меняются каждый день: то, что вчера стоило одну сумму, "
        "сегодня может уйти вверх. Поэтому не откладывай проверку на «потом».\n\n"
        "Напиши «хочу» в личку — подберу варианты под твои даты и бюджет.\n\n"
        "✈️ TELEGRAM\n\n"
        f"{head}: коротко о главном.\n\n"
        "• Проверяю цены перед тем, как назвать\n"
        "• Подберу отель под бюджет и даты\n"
        "• Расскажу, что входит в тур, а за что доплачивать\n\n"
        "Пиши в личку 💌\n\n"
        "#путешествия #отпуск #туры #море #отдых #турист"
    )


def content_plan_messages(days=7, today=""):
    user = (f"Составь контент-план для Алины на {days} дней"
            + (f" с {today}" if today else "") + ".\n"
            "Чередуй: продающий пост, триггерный пост, информационный пост, Reels, инфо-карусель, "
            "история/опрос, личный пост. Каждый день — одна строка.\n"
            "Формат: ДЕНЬ (дата) | формат | тема | идея в одну фразу.\n"
            "Без пояснений и пустых строк.")
    return [{"role": "system", "content": VOICE},
            {"role": "user", "content": user}]


PLAN_ROTATION = [
    ("Продающий пост", "Тур дня: цена, отель, что входит"),
    ("Reels", "Селфи-видео: «сколько стоит неделя на море сейчас»"),
    ("Информационный пост", "Что входит в тур — разбор по пунктам"),
    ("Инфо-карусель", "Гид по городу: куда сходить (Стамбул, Дубай, Анталья)"),
    ("Триггерный пост", "«Потом забронирую» — самая дорогая фраза"),
    ("Идеи рилсов", "Текст на экране: 3 ошибки, из-за которых тур дорожает"),
    ("Опрос / история", "Вопрос подписчикам: море или горы? Собираю запросы на сезон"),
]


def plan_fallback(days=7, start=None):
    start = start or datetime.now()
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        fmt, topic = PLAN_ROTATION[i % len(PLAN_ROTATION)]
        out.append((d.strftime("%d.%m"), fmt, topic, ""))
    return out


def parse_plan(text, days=None):
    out = []
    for raw in _clean(text).splitlines():
        line = raw.strip()
        if not line or line.startswith(("Вот", "План", "Контент-план")):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 3:
            out.append((parts[0], parts[1], parts[2], parts[3] if len(parts) > 3 else ""))
    return out[:days] if days else out


def format_plan(items, title="🗓 Контент-план"):
    if not items:
        return ""
    lines = [f"<b>{title}</b>", ""]
    for day, fmt, topic, idea in items:
        day = re.sub(r"^[^\w]*?(?:день\s*)?", "", day, flags=re.IGNORECASE).strip() or day
        lines.append(f"📅 <b>{day}</b> · {fmt}")
        lines.append(f"   {topic}" + (f" — {idea}" if idea else ""))
    lines += ["", "Нажми нужную кнопку — сделаю пост, сценарий или карусель 💪"]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 3. Инфо-карусели
# --------------------------------------------------------------------------

def carousel_messages(topic, slides=4):
    slide_skel = "\n".join(
        f"СЛАЙД {i}: заголовок слайда\n- пункт\n- пункт\n- пункт\nПРИМЕЧАНИЕ: короткий совет-триггер"
        for i in range(1, slides + 1))
    user = (f"Сделай инфо-карусель для Instagram на тему: «{topic}».\n"
            "Карусель должна быть ПОЛЕЗНОЙ: человек сохраняет её, чтобы потом по ней сделать. "
            "Если пункт подходит к любой стране и любому отелю — он не годится, переписывай.\n"
            "Правила:\n"
            "1. Пункт = конкретный совет, который можно применить сразу: цифра, название, действие "
            "(«Пляж: песок или вход по колено», «Согласие второго родителя — у нотариуса»).\n"
            "2. Запрещены общие рубрики и вода: «Сезон и погода по месяцам», «Виза и документы», "
            "«Язык, деньги, связь», «Что важно знать», «Сколько стоит», «Когда ехать», «Коротко и по делу».\n"
            "3. Каждый пункт — 4–8 слов. В слайде 3–4 пункта. Заголовок слайда — короткая польза "
            "(«Отель: смотри 3 вещи»), а не общая рубрика.\n"
            "4. ПОДЗАГОЛОВОК — обещание-хук с цифрой или выгодой: «5 вещей, из-за которых портится "
            "отпуск с ребёнком».\n"
            "5. ПРИМЕЧАНИЕ — короткий триггер-совет, 4–8 слов: «Спроси у отеля фото детской зоны».\n"
            "6. CTA — конкретное действие с ключевым словом для лички: «Напиши «ребёнок» в личку». "
            "«Хочу так же» и «пиши мне» — нельзя.\n"
            "7. CTA-ПУНКТ — что именно ты сделаешь после сообщения: 3 пункта по 4–7 слов.\n"
            "Факты общеизвестные и аккуратные, цены не выдумывай. Формат строго такой (без markdown):\n"
            "ЗАГОЛОВОК: ...\n"
            "ПОДЗАГОЛОВОК: ...\n"
            "ПЛАШКА: одно слово (например ГИД, РАЗБОР, МАРШРУТ)\n"
            f"{slide_skel}\n"
            "CTA: ...\n"
            "CTA-ПУНКТ: ...\n"
            "CTA-ПУНКТ: ...\n"
            "CTA-ПУНКТ: ...")
    return [{"role": "system", "content": VOICE},
            {"role": "user", "content": user}]


_SLIDE_RE = re.compile(r"^\s*слайд\s*(\d+)\s*[:.\-—]\s*(.*)$", re.IGNORECASE)
_CTA_RE = re.compile(r"^\s*cta(?:\s*[-–—]\s*пункт)?\s*[:.\-—]\s*(.*)$", re.IGNORECASE)


def parse_carousel(text):
    """Ответ ИИ → {title, subtitle, kicker, slides:[{head, items, note}], cta, cta_head, cta_bullets}."""
    res = {"title": "", "subtitle": "", "kicker": "", "slides": [], "cta": "",
           "cta_head": "ЗАБИРАЙ В КОПИЛКУ", "cta_bullets": []}
    cur_slide = None
    for raw in _clean(text).splitlines():
        line = raw.strip()
        if not line:
            continue
        bare = line.lstrip("-•–—* ").strip()
        low = bare.lower()
        if low.startswith("заголовок:"):
            res["title"] = bare.split(":", 1)[1].strip()
        elif low.startswith("подзаголовок:"):
            res["subtitle"] = bare.split(":", 1)[1].strip()
        elif low.startswith(("плашка:", "кикер:")):
            res["kicker"] = bare.split(":", 1)[1].strip()
        elif _SLIDE_RE.match(line):
            m = _SLIDE_RE.match(line)
            cur_slide = {"head": m.group(2).strip(), "items": [], "note": ""}
            res["slides"].append(cur_slide)
        elif _CTA_RE.match(bare):
            cur_slide = None
            val = _CTA_RE.match(bare).group(1).strip()
            if re.match(r"^\s*cta\s*[-–—]\s*пункт", bare, re.IGNORECASE):
                if val:
                    res["cta_bullets"].append(val)
            elif val:
                res["cta"] = val
        elif low.startswith(("примечание:", "note:")):
            if cur_slide is not None:
                cur_slide["note"] = bare.split(":", 1)[1].strip()
        elif cur_slide is not None:
            if line.startswith(("-", "•", "–", "—", "*")):
                item = line.lstrip("-•–— ").strip()
                if item:
                    cur_slide["items"].append(item)
            elif not cur_slide["items"] and not cur_slide["head"]:
                cur_slide["head"] = line
    res["slides"] = [s for s in res["slides"] if s["head"] or s["items"]]
    return res


# Готовая карусель про Стамбул — если ИИ молчит
ISTANBUL = {
    "title": "Стамбул: куда сходить",
    "subtitle": "5 мест, которые успеешь за день",
    "kicker": "ГИД",
    "slides": [
        {"head": "Султанахмет", "items": [
            "Айя-София — 1,5–2 часа",
            "Голубая мечеть — напротив, бесплатно",
            "Цистерна Базилика — прохладно в жару"], "note": "Начни с утра, пока нет очередей"},
        {"head": "Дворец Топкапы", "items": [
            "Гарем — брать отдельный билет",
            "Вид на Босфор с террасы",
            "Закладывай 2–3 часа"], "note": ""},
        {"head": "Гранд-базар", "items": [
            "Заходи через ворота Беязит",
            "Кешбэк — только цена в лирах",
            "Полезно: не бери первое предложение"], "note": "Выходной — воскресенье"},
        {"head": "Галатский мост и Каракёй", "items": [
            "Стамбульская рыба идёт с лодок",
            "Подъём на Галатскую башню — заранее",
            "Закат — лучшее время"], "note": ""},
        {"head": "Как добраться", "items": [
            "Istanbulkart — в автоматах",
            "Трамвай Т1 — главный транспорт",
            "Такси — только через приложение"], "note": ""},
    ],
    "cta_head": "ХОЧУ В ТУРЦИЮ",
    "cta_bullets": ["Стамбул + Анталья — соберу маршрут",
                    "Подберу отель в центре",
                    "Подскажу, что успеть за 3 дня"],
    "cta": "Пиши «Стамбул» в личку",
}


# Отель с детьми — готовая карусель, если ИИ молчит (или выдал общие слова)
FAMILY = {
    "title": "Отель с детьми: что важно",
    "subtitle": "5 вещей, из-за которых портится отпуск",
    "kicker": "РОДИТЕЛЯМ",
    "slides": [
        {"head": "Отель: смотри 3 вещи", "items": [
            "Пляж: песок, а не вход по колено",
            "Детский клуб — с какого возраста",
            "Лифт есть? С коляской важно"], "note": "Спроси у отеля фото детской зоны"},
        {"head": "Номер: что просить", "items": [
            "Две кровати или доп. место",
            "Не первый этаж — у бассейна шумно",
            "Балкон с замком — безопасность"], "note": "Пиши в брони: «с ребёнком, тихий номер»"},
        {"head": "Самолёт: чем занять", "items": [
            "Мультики скачай заранее, без сети",
            "Наклейки, книжка, детские наушники",
            "Леденцы на взлёт — чтобы не заложило уши",
            "Планшет достаём только в полёте"], "note": "Вода и перекус — в ручную кладь"},
        {"head": "Что взять с собой", "items": [
            "Аптечка: жаропонижающее, антигистаминное",
            "Крем SPF 50, панама, сменная футболка",
            "Кружка, ложка, влажные салфетки",
            "Второй купальник — сохнет долго"], "note": "Лекарства — в ручную кладь, не в чемодан"},
        {"head": "Документы на ребёнка", "items": [
            "Загранпаспорт у ребёнка свой",
            "Согласие второго родителя, если едет с одним",
            "Свидетельство о рождении — копия",
            "Страховка с покрытием для детей"], "note": "Согласие делает нотариус, 1–2 дня"},
    ],
    "cta_head": "ХОЧУ ОТЕЛЬ ДЛЯ ДЕТЕЙ",
    "cta_bullets": ["Напиши «ребёнок» в личку",
                    "Подберу отели с детским клубом",
                    "Проверю пляж и вход в море",
                    "Напомню про согласие и документы"],
    "cta": "Напиши «ребёнок» в личку",
}


def carousel_fallback(topic=""):
    t = (topic or "").lower()
    if "стамбул" in t or "турц" in t:
        return json.loads(json.dumps(ISTANBUL))
    if any(k in t for k in ("дет", "ребён", "ребен", "малыш", "семь", "школьник")):
        return json.loads(json.dumps(FAMILY))
    topic = (topic or "").strip()
    if not topic:
        return {}
    head = topic[:40]
    return {
        "title": head,
        "subtitle": "3 шага, чтобы не переплатить",
        "kicker": "ГИД",
        "slides": [
            {"head": "С чего начать", "items": [
                "Сначала даты — от них зависит цена",
                "Вылет из своего города дешевле",
                "Сравнивай цену за ночь, а не за тур"], "note": "Напиши даты — сравню за 10 минут"},
            {"head": "На что смотреть в отеле", "items": [
                "Отзывы только за последние 3 месяца",
                "Пляж: песок или вход по колено",
                "Питание: что реально входит в тариф"], "note": "Пришлю 3 отеля под твой бюджет"},
            {"head": "Что проверить до оплаты", "items": [
                "Багаж: сколько кг и что входит",
                "Трансфер: групповой или личный",
                "Страховка: что покрывает на деле"], "note": "Проверю всё до брони"},
        ],
        "cta_head": "ХОЧУ ПОДБОР",
        "cta_bullets": ["Напиши даты и город вылета",
                        "Сравню отели и цены",
                        "Пришлю 3 варианта на выбор"],
        "cta": "Напиши «подбор» в личку",
    }


# Общие фразы, из-за которых карусель выглядит «лишь бы что написать»
GENERIC_PHRASES = (
    "сезон и погода", "по месяцам", "виза и документы", "язык, деньги",
    "что важно знать", "коротко и по делу", "подберу тур под твои даты",
    "сравню отели и цены", "что успеть за пару дней", "хочу так же",
    "перелёт туда-обратно", "как добраться из аэропорта", "праздники и высокий сезон",
    "отель и завтрак", "трансфер и страховка", "цены — по запросу",
)


def carousel_is_generic(data):
    """True, если карусель — вода из общих рубрик: её никто не сохранит."""
    slides = (data or {}).get("slides") or []
    texts = [str(it).lower() for s in slides for it in (s.get("items") or [])]
    texts += [str(s.get("head") or "").lower() for s in slides]
    texts += [str(x).lower() for x in (data or {}).get("cta_bullets") or []]
    texts += [str((data or {}).get("cta") or "").lower(),
              str((data or {}).get("subtitle") or "").lower()]
    texts = [x for x in texts if x.strip()]
    if len(texts) < 4:
        return True
    bad = sum(1 for x in texts if any(p in x for p in GENERIC_PHRASES))
    return bad / len(texts) >= 0.34


# --------------------------------------------------------------------------
# 4. Новости туризма (RSS)
# --------------------------------------------------------------------------

NEWS_FEEDS = [
    ("Турдом", "https://www.tourdom.ru/rss/"),
    ("АТОР", "https://www.atorus.ru/news/rss.xml"),
    ("ТАСС", "https://tass.ru/rss/v2.xml"),
]

NEWS_KW = ("турист", "туризм", "туризм", "туроператор", "отдых", "отпуск", "курорт",
           "отель", "авиа", "рейс", "перевоз", "виза", "аэропорт", "пассажир",
           "билет", "путёвк", "путевк", "гостиниц", "путешеств", "стран", "курорт")
BAD_KW = ("криминал", "убий", "дтп", "пожар", "мошеннич", "уголовн", "суд ")


def _fetch(url, timeout=12):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; AlinaTourBot/1.0)",
        "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _feed_items(xml_bytes, source, limit):
    out = []
    try:
        root = ET.fromstring(xml_bytes)
    except Exception as e:
        log.warning("rss parse %s: %s", source, e)
        return out
    # RSS 2.0: //item ; Atom: //entry
    for it in root.iter():
        tag = it.tag.split("}")[-1].lower()
        if tag not in ("item", "entry"):
            continue
        title = link = desc = ""
        for ch in it:
            ct = ch.tag.split("}")[-1].lower()
            if ct == "title":
                title = _strip_html(ch.text or "")
            elif ct == "link":
                link = (ch.text or "").strip() or (ch.attrib.get("href") or "").strip()
            elif ct in ("description", "summary"):
                desc = _strip_html(ch.text or "")[:220]
        if title and link:
            out.append({"title": title, "link": link, "desc": desc, "source": source})
        if len(out) >= limit:
            break
    return out


def fetch_news(limit=12):
    """Собирает свежие новости туризма из RSS. Возвращает список словарей."""
    items, seen = [], set()
    for source, url in NEWS_FEEDS:
        try:
            data = _fetch(url)
        except Exception as e:
            log.warning("news fetch %s: %s", source, e)
            continue
        for it in _feed_items(data, source, limit):
            key = re.sub(r"\W+", "", it["title"].lower())[:60]
            if not key or key in seen:
                continue
            text = (it["title"] + " " + it["desc"]).lower()
            if source != "ТАСС" and not any(k in text for k in NEWS_KW):
                continue
            if source == "ТАСС" and not any(k in it["title"].lower() for k in NEWS_KW):
                continue
            if any(k in text for k in BAD_KW):
                continue
            seen.add(key)
            items.append(it)
    return items[:limit]


def news_carousel_messages(news, slides=3):
    head = "\n".join(f"- [{n['source']}] {n['title']}: {n.get('desc', '')}"
                     for n in news[:10])
    user = (f"Вот свежие новости туризма за сегодня:\n{head}\n\n"
            f"Сделай новостную карусель для Telegram-канала Алины: {slides} слайда по 3–4 пункта. "
            "Пиши простым языком, что это значит для туристов и что делать. Только факты из новостей, "
            "ничего не выдумывай. Короткие пункты — 3–6 слов.\n"
            "Формат строго такой (без markdown):\n"
            "ЗАГОЛОВОК: ...\n"
            "ПОДЗАГОЛОВОК: ...\n"
            "ПЛАШКА: НОВОСТИ\n"
            "СЛАЙД 1: заголовок\n- пункт\n- пункт\n- пункт\n"
            "СЛАЙД 2: ...\n"
            "CTA: ЧИТАЙ КАНАЛ\n"
            "CTA-ПУНКТ: ...\n")
    return [{"role": "system", "content": VOICE},
            {"role": "user", "content": user}]


def _short_title(t, n=62):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[:n - 1].rstrip(" ,.:") + "…"


def news_carousel_fallback(news, slides=3, today=""):
    """Новостная карусель из реальных заголовков — если ИИ не ответил."""
    if not news:
        return {}
    per = max(2, (len(news) + slides - 1) // slides)
    chunks = [news[i:i + per] for i in range(0, len(news), per)][:slides]
    heads = ["Главное в туризме", "Цены и направления", "Что ещё важно"]
    out_slides = []
    for i, ch in enumerate(chunks):
        out_slides.append({
            "head": heads[i % len(heads)],
            "items": [_short_title(n["title"], 64) for n in ch][:4],
            "note": (ch[0].get("source") or "")[:70],
        })
    return {
        "title": "Новости туризма",
        "subtitle": today or datetime.now().strftime("%d.%m"),
        "kicker": "НОВОСТИ",
        "slides": out_slides,
        "cta_head": "ОБСУДИТЬ В ЛИЧКЕ",
        "cta_bullets": ["Новости → что это значит для твоего отпуска",
                        "Подберу тур с учётом изменений",
                        "Пиши «хочу» — проверю твои даты"],
        "cta": "Пиши в личку",
    }


# --------------------------------------------------------------------------
# 5. Пакет идеи → готовый контент без ИИ (для dgp|reels|{did})
# --------------------------------------------------------------------------

def facts_from_tour(o, price_txt="", nights_txt="", lock_place=""):
    loc = lock_place or ", ".join(x for x in (o.get("country"), o.get("resort")) if x)
    return {"loc": loc, "hotel": o.get("hotel") or "", "price": price_txt,
            "nights": nights_txt, "meal": o.get("meal") or ""}
