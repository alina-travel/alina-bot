"""Сбор туров из открытых источников и их анализ."""
import json
import logging
import re
import urllib.request
import io
from concurrent.futures import ThreadPoolExecutor, as_completed

from PIL import Image
from datetime import datetime
from html import unescape

log = logging.getLogger("offers")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# Направления, с которыми работает Алина
DIRECTIONS = [
    "ОАЭ", "Эмираты", "Дубай", "Абу-Даби", "Хайнань", "Китай", "Турция", "Анталья",
    "Стамбул", "Бодрум", "Египет", "Хургада", "Шарм", "Вьетнам", "Нячанг", "Фукуок",
    "Таиланд", "Пхукет", "Бангкок", "Паттайя", "Самуи", "Гоа", "Индия", "Шри-Ланка",
    "Сейшелы", "Мальдивы", "Маврикий", "Занзибар", "Танзания",
]

TV_COUNTRIES = {1: "Египет", 2: "Таиланд", 4: "Турция", 8: "Мальдивы",
                9: "ОАЭ", 12: "Шри-Ланка", 13: "Китай", 16: "Вьетнам", 28: "Сейшелы"}

MONTHS = {"янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5, "июн": 6,
          "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12}


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.5",
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def _int(s):
    s = re.sub(r"[^\d]", "", s or "")
    return int(s) if s else 0


def _month(date_str):
    date_str = date_str or ""
    d = re.search(r"(?<!\d)(\d{1,2})[.](\d{1,2})(?:[.](\d{2,4}))?", date_str)
    if d:
        day, mon = int(d.group(1)), int(d.group(2))
        year = int(d.group(3)) if d.group(3) else (2027 if mon < datetime.now().month else 2026)
        if year < 100:
            year += 2000
        try:
            return datetime(year, mon, day).date().isoformat()
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s*([а-яА-Я]{3,})", date_str)
    if not m:
        return None
    mon = MONTHS.get(m.group(2).lower()[:3])
    if not mon:
        return None
    try:
        return datetime(2027 if mon < datetime.now().month else datetime.now().year,
                        mon, int(m.group(1))).date().isoformat()
    except ValueError:
        return None


ALLOWED_STARS = {"3", "4", "5"}


def detect_direction(text):
    """Возвращает (страна, курорт) по тексту или None."""
    t = (text or "").lower()
    pairs = [("ОАЭ", ("оаэ", "эмираты", "дубай", "абу-даби", "абу даби")),
             ("Китай", ("хайнань", "санья")),
             ("Турция", ("турция", "анталья", "анталия", "стамбул", "бодрум", "кемер", "сиде", "алания")),
             ("Египет", ("египет", "хургада", "шарм", "марса алам")),
             ("Вьетнам", ("вьетнам", "нячанг", "фукуок", "фантхиет")),
             ("Таиланд", ("таиланд", "пхукет", "бангкок", "паттайя", "самуи")),
             ("Индия", ("гоа", "индия")),
             ("Шри-Ланка", ("шри-ланка", "шри ланка", "коломбо")),
             ("Сейшелы", ("сейшелы", "сейшел")),
             ("Мальдивы", ("мальдивы", "мальдив")),
             ("Маврикий", ("маврикий",)),
             ("Танзания", ("занзибар",))]
    for country, keys in pairs:
        for k in keys:
            if k in t:
                return country
    return None


def _relevant(o):
    price = o.get("price") or 0
    if not price or price < 10000 or price > 1500000:
        return False
    if o.get("nights") and price / o["nights"] > 100000:
        return False
    if str(o.get("stars") or "") not in ALLOWED_STARS:
        return False
    hay = " ".join(str(o.get(k) or "") for k in ("country", "resort", "hotel", "text"))
    if not detect_direction(hay):
        return False
    if not o.get("country"):
        found = detect_direction(hay)
        if found:
            o["country"] = found
    return True


def _norm(name, source, **kw):
    o = {"source": source, "country": "", "resort": "", "hotel": "", "stars": "",
         "price": 0, "old_price": 0, "discount": 0, "nights": 0, "adults": 2,
         "kids": [], "meal": "", "date_from": "", "date_to": "", "url": "", "text": "",
         "photo": ""}
    o.update(kw)
    if o["nights"] and o["price"]:
        people = max(1, o["adults"] + len(o["kids"]))
        o["per_night"] = round(o["price"] / o["nights"])
        o["per_person"] = round(o["price"] / people)
        o["per_night_person"] = round(o["price"] / o["nights"] / people)
    else:
        o["per_night"] = o["per_person"] = o["per_night_person"] = 0
    if not o["discount"] and o["old_price"] and o["old_price"] > o["price"]:
        o["discount"] = round(100 * (o["old_price"] - o["price"]) / o["old_price"])
    return o


# ---------------- Tourvisor ----------------
def _tv_country(cid):
    try:
        return cid, fetch(f"https://www.tourvisor.ru/goryashchie-tury?departure=1&country={cid}&sort=0&nights=0")
    except Exception as e:
        log.warning("tourvisor %s: %s", TV_COUNTRIES.get(cid, cid), e)
        return cid, ""


def tourvisor_hot(limit=60):
    out = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        pages = list(ex.map(_tv_country, TV_COUNTRIES.keys()))
    for cid, h in pages:
        cname = TV_COUNTRIES.get(cid, "")
        if not h:
            continue
        for b in re.split(r'<a href="', h)[1:]:
            if "trv-hot-tours-2__item" not in b[:400] or "trv-hot-tours-2__item-price" not in b:
                continue

            def g(cls):
                m = re.search(r"trv-hot-tours-2__item-" + cls + r'[^>]*>(.*?)</div>', b, re.S)
                return unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip() if m else ""

            url = unescape(b.split('"')[0])
            pm = re.search(r"background-image:\s*url\(['\"]?(https?://[^)'\"]+)", b)
            photo = pm.group(1) if pm else ""
            price = _int(g("price"))
            old = _int(g("old-price"))
            pct = _int(g("percent"))
            name = g("name")
            loc = g("location")
            opts = g("options")
            nights_m = re.search(r"(\d+)\s*нч", opts)
            adults_m = re.search(r"(\d+)\s*взр", opts)
            meal = [x.strip() for x in opts.split(",") if x.strip()]
            meal = meal[2] if len(meal) > 2 else ""
            stars_m = re.match(r"(\d)\*", name)
            loc_parts = [x.strip() for x in loc.split(",")]
            out.append(_norm(
                name, "Tourvisor", country=loc_parts[0] if loc_parts else cname,
                resort=loc_parts[1] if len(loc_parts) > 1 else "",
                hotel=re.sub(r"^\d\*?\s*", "", name), stars=(stars_m.group(1) if stars_m else ""),
                price=price, old_price=old, discount=pct, nights=int(nights_m.group(1)) if nights_m else 0,
                adults=int(adults_m.group(1)) if adults_m else 2, meal=meal,
                date_from=_month(opts) or "", url=url, photo=photo, text=loc + " " + opts))
    # не отрезаем страны целиком: берём не больше limit предложений на страну
    per_country = {}
    kept = []
    for o in out:
        c = o.get("country") or ""
        per_country[c] = per_country.get(c, 0) + 1
        if per_country[c] <= max(6, limit // 4):
            kept.append(o)
    return kept


# ---------------- Sletat.ru ----------------
def sletat_hot():
    out = []
    try:
        h = fetch("https://sletat.ru/hot-tours/")
    except Exception as e:
        log.warning("sletat: %s", e)
        return out
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
    if not m:
        log.warning("sletat: нет __NEXT_DATA__")
        return out
    try:
        data = json.loads(m.group(1))
        tours = data["props"]["hydrationData"]["searchStore"]["tours"]
    except Exception as e:
        log.warning("sletat parse: %s", e)
        return out
    for t in tours:
        kids = t.get("kidsAges") or []
        if isinstance(kids, str):
            kids = [int(x) for x in re.findall(r"\d+", kids)]
        out.append(_norm(
            t.get("hotelName") or "", "Слетать.ру",
            country=t.get("countryName") or "", resort=t.get("resortName") or "",
            hotel=t.get("hotelName") or "", stars=re.sub(r"\D", "", t.get("categoryName") or ""),
            price=int(t.get("newPrice") or 0), old_price=int(t.get("oldPrice") or 0),
            nights=int(t.get("nights") or 0), adults=int(t.get("adultsCount") or 2),
            kids=list(kids), meal=t.get("mealName") or "",
            date_from=t.get("departFrom") or "", date_to=t.get("departTo") or "",
            url=t.get("hotelSitePath") or "", text=" ".join(
                str(x) for x in (t.get("countryName"), t.get("resortName"), t.get("hotelName")))))
    return out


# ---------------- Level.Travel ----------------
def level_travel_hot():
    """Level.Travel закрыт JS-проверкой (Anubis). Пробуем, при блоке — пусто."""
    out = []
    try:
        h = fetch("https://level.travel/hot", timeout=15)
    except Exception as e:
        log.warning("level.travel: %s", e)
        return out
    if "не бот" in h or "anubis" in h.lower():
        log.info("level.travel: защита от ботов, пропускаем")
        return out
    for m in re.finditer(r'data-price="(\d+)"[^>]*data-hotel="([^"]+)"', h):
        out.append(_norm(m.group(2), "Level.Travel", hotel=unescape(m.group(2)),
                         price=int(m.group(1)), url="https://level.travel"))
    return out


# ---------------- Telegram-каналы ----------------
def tg_channels(channels):
    out = []
    names = [c.strip().lstrip("@") for c in channels if c.strip().lstrip("@")]
    pages = {}
    if names:
        with ThreadPoolExecutor(max_workers=len(names)) as ex:
            futs = {ex.submit(fetch, f"https://t.me/s/{ch}", 8): ch for ch in names}
            for fut in as_completed(futs):
                ch = futs[fut]
                try:
                    pages[ch] = fut.result()
                except Exception as e:
                    log.warning("tg @%s: %s", ch, e)
    for ch in names:
        h = pages.get(ch)
        if not h:
            continue
        msgs = re.findall(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', h, re.S)
        for raw in msgs[-30:]:
            txt = unescape(re.sub(r"<br\s*/?>", "\n", raw))
            txt = unescape(re.sub(r"<[^>]+>", "", txt)).strip()
            if len(txt) < 20:
                continue
            stars_m = re.search(r"(\d)\s*(?:\*|★|звезд)", txt)
            if not stars_m or stars_m.group(1) not in ALLOWED_STARS:
                continue
            direction = detect_direction(txt)
            if not direction:
                continue
            raw_prices = re.findall(r"(\d[\d\s]{3,})\s*(?:₽|руб\.?|р\.)", txt)
            prices = [_int(p) for p in raw_prices]
            prices = [p for p in prices if 10000 <= p <= 2000000]
            price = min(prices) if prices else 0
            if not price:
                continue
            nights_m = re.search(r"(\d+)\s*(?:ноч|ночей|нч)", txt)
            hm = re.search(r"(?:отель|hotel|отеля)\s+([A-ZА-ЯЁ][^\n,.]{2,45})", txt)
            hotel = hm.group(1).strip() if hm else (txt.split("\n")[0][:60])
            out.append(_norm(
                hotel, f"TG @{ch}", country=direction, hotel=hotel,
                stars=stars_m.group(1), price=price,
                nights=int(nights_m.group(1)) if nights_m else 0,
                date_from=_month(txt), url=f"https://t.me/{ch}", text=txt[:900]))
    return out



def _page_photo(url):
    try:
        h = fetch(url, timeout=10)
    except Exception:
        return ""
    m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', h)
    if not m:
        m = re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', h)
    return m.group(1) if m else ""


def fetch_bytes(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _score_img(data):
    """Оценка красоты фото: вода/небо/зелень/светлые тона (0..1)."""
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB").resize((64, 64))
        px = list(im.getdata())
        n = len(px) or 1
        blue = sum(1 for r, g, b in px if b > 90 and b > r * 1.12)
        green = sum(1 for r, g, b in px if g > 90 and g > r * 1.08 and g > b * 0.95)
        bright = sum(1 for r, g, b in px if r + g + b > 430)
        return round((blue * 1.2 + green * 0.8 + bright * 0.3) / n, 3)
    except Exception:
        return 0.0


def _sletat_photos(url):
    """Ищет лучший кадр отеля на Слетать.ру: возвращает (1280-превью, hd, оценка)."""
    p = _page_photo(url)
    m = re.match(r"https?://hotels\.sletat\.ru/i/f/(\d+)_0\.jpg", p or "")
    if not m:
        return "", "", 0.0
    hid = m.group(1)
    best = (0.0, f"https://hotels.sletat.ru/i/im/{hid}_0_1280_720_1.jpg",
            f"https://hotels.sletat.ru/i/f/{hid}_0.jpg")
    for idx in range(0, 5):
        im_url = f"https://hotels.sletat.ru/i/im/{hid}_{idx}_1280_720_1.jpg"
        try:
            d = fetch_bytes(im_url, timeout=8)
        except Exception:
            continue
        sc = _score_img(d)
        if sc > best[0]:
            best = (sc, im_url, f"https://hotels.sletat.ru/i/f/{hid}_{idx}.jpg")
    return best[1], best[2], best[0]


def _one_photo(o):
    url = o.get("url") or ""
    if "sletat.ru" in url:
        return _sletat_photos(url)
    p = _page_photo(url)
    return (p, p, 0.0) if p else ("", "", 0.0)


def enrich_photos(items, limit=4):
    """Добирает лучшее фото отеля: Слетать.ру — выбирает кадр по воде/зелени, HD для видео."""
    for o in items:
        if o.get("photo") and not o.get("photo_hd"):
            o["photo_hd"] = o["photo"]
            o.setdefault("photo_score", 0.2 if "tourvisor" in o["photo"] else 0.0)
    need = [o for o in items[:limit] if not o.get("photo") and o.get("url")]
    if not need:
        return items
    with ThreadPoolExecutor(max_workers=min(4, len(need))) as ex:
        futs = {ex.submit(_one_photo, o): o for o in need}
        for fut in as_completed(futs):
            try:
                p, hd, sc = fut.result()
            except Exception:
                p, hd, sc = "", "", 0.0
            o = futs[fut]
            if p:
                o["photo"], o["photo_hd"], o["photo_score"] = p, hd or p, sc
    return items

SOURCES = [
    ("Tourvisor", lambda cfg: tourvisor_hot()),
    ("Слетать.ру", lambda cfg: sletat_hot()),
    ("Level.Travel", lambda cfg: level_travel_hot()),
    ("Telegram", lambda cfg: tg_channels(cfg.get("channels") or [])),
]


def collect(channels=None):
    channels = channels if channels is not None else []
    raw = []
    status = {}

    def run(item):
        name, fn = item
        try:
            return name, fn({"channels": channels}), None
        except Exception as e:
            log.exception("source %s failed", name)
            return name, [], str(e)

    with ThreadPoolExecutor(max_workers=len(SOURCES)) as ex:
        for name, items, err in ex.map(run, SOURCES):
            status[name] = f"ошибка: {err}" if err else len(items)
            raw.extend(items)
    # фильтр направлений + дедуп
    seen = set()
    good = []
    for o in raw:
        if not _relevant(o):
            continue
        key = (o["hotel"].lower(), o["country"].lower(), o["price"])
        if key in seen:
            continue
        seen.add(key)
        good.append(o)
    return good, status


def analyse(offers):
    """Отбираем лучшее: по направлению, по скидке, по цене за ночь, семья/1/2."""
    result = {"by_direction": {}, "best_discount": [], "cheapest_per_person": [],
              "family": [], "solo": [], "couple": [], "count": len(offers)}
    if not offers:
        return result
    for o in sorted(offers, key=lambda x: x["per_night_person"] or 10 ** 9):
        d = (o["country"] or o["resort"] or "Другое").strip()
        lst = result["by_direction"].setdefault(d, [])
        if len(lst) < 2:
            lst.append(o)
    result["best_discount"] = sorted(
        [o for o in offers if o["discount"]], key=lambda x: -x["discount"])[:5]
    result["cheapest_per_person"] = sorted(
        [o for o in offers if o["per_person"]], key=lambda x: x["per_person"])[:5]
    result["family"] = sorted([o for o in offers if o["kids"] or "дет" in o["text"].lower()],
                              key=lambda x: x["per_person"] or 10 ** 9)[:3]
    result["solo"] = sorted([o for o in offers if o["adults"] == 1],
                            key=lambda x: x["price"])[:3]
    result["couple"] = sorted([o for o in offers if o["adults"] == 2 and not o["kids"]],
                              key=lambda x: x["per_person"] or 10 ** 9)[:3]
    return result


def short_line(o):
    bits = [f"{o['hotel'] or 'отель'}"]
    if o["stars"]:
        bits[0] = f"{o['stars']}* {bits[0]}"
    loc = ", ".join(x for x in (o["country"], o["resort"]) if x)
    if loc:
        bits.append(loc)
    if o["nights"]:
        bits.append(f"{o['nights']} ноч.")
    if o["meal"]:
        bits.append(o["meal"])
    if o["date_from"]:
        bits.append(f"выезд {o['date_from']}")
    people = o["adults"] + len(o["kids"])
    bits.append(f"{o['price']:,} ₽".replace(",", " ") + (f" на {people}" if people > 1 else "") +
                (f" ({o['discount']}%)" if o["discount"] else ""))
    bits.append(f"[{o['source']}]")
    return " · ".join(bits)


COUNTRIES = ["Турция", "Египет", "ОАЭ", "Вьетнам", "Таиланд", "Шри-Ланка",
             "Индия", "Китай", "Мальдивы", "Сейшелы", "Маврикий"]
COUNTRY_ALIASES = {"Гоа": "Индия", "Эмираты": "ОАЭ", "Хайнань": "Китай"}

KIND_TITLES = {
    "all": "все варианты",
    "couple": "на двоих",
    "solo": "на одного",
    "family": "с детьми (2 взрослых + ребёнок до 12)",
    "momkid": "мама с ребёнком до 12 лет",
}


def filter_offers(items, country=None, kind=None):
    if country and country not in ("all", "top10"):
        c = COUNTRY_ALIASES.get(country, country)
        items = [o for o in items if (o.get("country") or "") == c]
    return items


def estimate(o, kind):
    """Цена под запрос. base — стоимость тура на 2 взрослых.

    Для одного / семьи точных цен в открытых лентах нет — даём оценку
    по стандартной логике туроператоров (одноместное размещение дороже,
    ребёнок дешевле взрослого) и помечаем как «≈ оценка».
    """
    adults = o.get("adults") or 2
    kids = o.get("kids") or []
    people = max(1, adults + len(kids))
    base2 = round(o["price"] * 2 / people) if people != 2 else o["price"]

    if kind == "solo":
        total = round(base2 * 0.68)
        label = "≈ оценка: 1 взрослый"
        est = True
    elif kind == "family":
        total = round(base2 * 1.25)
        label = "≈ оценка: 2 взр. + ребёнок до 12"
        est = True
    elif kind == "momkid":
        total = round(base2 * 0.8)
        label = "≈ оценка: мама + ребёнок до 12"
        est = True
    else:
        total = base2
        label = "на двоих"
        est = False
    return {"total": total, "per_person": round(total / (2 if kind in ("family", "couple", "all", None) else 1)),
            "label": label, "estimate": est}


def best_for(items, kind=None, n=5):
    scored = []
    for o in items:
        e = estimate(o, kind)
        scored.append((e["per_person"] or 10 ** 9, o, e))
    scored.sort(key=lambda x: x[0])
    return [(o, e) for _, o, e in scored[:n]]
