"""Сбор туров из открытых источников и их анализ."""
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
import io
from concurrent.futures import ThreadPoolExecutor, as_completed

from PIL import Image
from datetime import datetime, date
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
        year = int(d.group(3)) if d.group(3) else (date.today().year + (mon < date.today().month))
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
        return datetime(date.today().year + (mon < date.today().month),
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
         "price": 0, "old_price": 0, "discount": 0, "nights": 0, "adults": 0,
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
            if not adults_m or re.search(r"реб[её]н|дет[ие]|за чел|на чел", opts, re.I):
                continue
            params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            if params.get('s_adults', [adults_m[1]]) != [adults_m[1]] or params.get('s_child', ['0']) != ['0']:
                continue
            meal = [x.strip() for x in opts.split(",") if x.strip()]
            meal = meal[2] if len(meal) > 2 else ""
            stars_m = re.match(r"(\d)\*", name)
            loc_parts = [x.strip() for x in loc.split(",")]
            out.append(_norm(
                name, "Tourvisor", country=loc_parts[0] if loc_parts else cname,
                resort=loc_parts[1] if len(loc_parts) > 1 else "",
                hotel=re.sub(r"^\d\*?\s*", "", name), stars=(stars_m.group(1) if stars_m else ""),
                price=price, old_price=old, discount=pct, nights=int(nights_m.group(1)) if nights_m else 0,
                adults=int(adults_m.group(1)), meal=meal,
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
        if not t.get('adultsCount') or 'kidsAges' not in t or t.get('hotelsIsInStop') or t.get('fullPriceSuccessCalculate') is False:
            continue
        kids = t.get("kidsAges") or []
        if isinstance(kids, str):
            kids = [int(x) for x in re.findall(r"\d+", kids)]
        out.append(_norm(
            t.get("hotelName") or "", "Слетать.ру",
            country=t.get("countryName") or "", resort=t.get("resortName") or "",
            hotel=t.get("hotelName") or "", stars=re.sub(r"\D", "", t.get("categoryName") or ""),
            price=int(t.get("newPrice") or 0), old_price=int(t.get("oldPrice") or 0),
            nights=int(t.get("nights") or 0), adults=int(t["adultsCount"]),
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


def _img_stats(data):
    """Размер + оценка красоты кадра: вода/зелень/песок/небо/сочность, минус серые стены и интерьер."""
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        w, h = im.size
        if w < 500 or h < 300:
            return w, h, 0.0
        small = im.resize((96, 96)).convert("HSV")
        px = list(small.getdata())
        n = len(px) or 1
        water = green = sand = sky = bright = vivid = urban = dark = 0
        for hh, ss, vv in px:
            hue, sat, val = hh / 255.0, ss / 255.0, vv / 255.0
            if 0.45 <= hue <= 0.72 and sat > 0.22 and val > 0.25:
                water += 1
            if 0.18 <= hue < 0.45 and sat > 0.18 and val > 0.18:
                green += 1
            if 0.05 <= hue < 0.16 and 0.10 < sat < 0.42 and val > 0.62:
                sand += 1
            if 0.50 <= hue <= 0.68 and sat <= 0.35 and val > 0.62:
                sky += 1
            if val > 0.55:
                bright += 1
            if sat > 0.30 and val > 0.35:
                vivid += 1
            # серые стены/бетон/мебель: низкая насыщенность, средняя яркость
            if sat < 0.14 and 0.25 < val < 0.86:
                urban += 1
            if val < 0.22:
                dark += 1
        score = (1.50 * water + 1.15 * green + 0.75 * sand + 0.35 * sky
                 + 0.35 * vivid + 0.20 * bright - 1.15 * urban - 0.90 * dark) / n
        score = max(0.0, min(1.0, score))
        # ночной кадр: больше половины пикселей тёмные — почти не берём
        night = dark / n
        if night > 0.45:
            score *= max(0.30, 1.0 - 1.4 * night)
        # карта/схема/скриншот/инфографика: почти белый фон + много мелких штрихов и подписей
        mv = sum(vv for _hh, _ss, vv in px) / (255.0 * n)
        ed = 0
        for y in range(95):
            for x in range(95):
                v0 = px[y * 96 + x][2]
                if abs(v0 - px[y * 96 + x + 1][2]) > 45 or abs(v0 - px[(y + 1) * 96 + x][2]) > 45:
                    ed += 1
        if mv > 0.87 and ed / 9025.0 > 0.04:
            return w, h, 0.0
        # крупный план фасада/интерьера: почти нет воды, зелени и неба
        if (water + green) / n < 0.06:
            score *= 0.55
        # бонус за разрешение, штраф за маленький кадр
        res = 0.55 + 0.45 * min(1.0, w / 1280.0)
        if w < 700:
            res *= 0.45
        return w, h, round(score * res, 3)
    except Exception:
        return 0, 0, 0.0


def _score_img(data):
    return _img_stats(data)[2]


# --- поиск красивых кадров (Яндекс.Картинки) ---------------------------------

HAS_VOLUME = os.path.isdir("/data")
PHOTO_CACHE = "/data/photo_cache.json" if HAS_VOLUME else "photo_cache.json"
_photo_cache = None
PHOTO_TTL = 14 * 86400
EMPTY_TTL = 6 * 3600
GOOD_PHOTO = 0.7
YANDEX_Q = "https://yandex.ru/images/search?isize=large&text="
CACHE_VER = "q4:"  # поднимаем версию, когда меняется логика отбора

# откуда кадр: туроператорские/отельные CDN — хорошо, соцсети и мусорные сайты — плохо
GOOD_HOSTS = ("tez-tour", "sletat.ru", "level.travel", "tripcdn", "agoda", "tripadvisor",
              "onlinetours", "tourvisor", "hotel", "tophotels", "booking.com", "ostrovok",
              "intourist", "pegast", "coral", "tui", "otpusk", "sanatory", "pac.ru",
              "b2b.hotelbook", "tourister", "1001tur", "sunnivillage", "otdohni")
BAD_HOSTS = ("ytimg", "youtube", "pinterest", "vk.com", "ok.ru", "facebook", "instagram",
             "tiktok", "dzen", "zen.yandex", "avito", "wildberries", "ozon", "wikipedia",
             "wikimedia", "stihi", "yapokupayu", "aliexpress", "livejournal")


# карты, схемы, скриншоты и инфографика — не фото отеля, даже если красивые
BAD_URL_RE = re.compile(
    r"(?:^|[/_.-])(?:karta|karty|map|maps|sxema|shem|schema|screenshot|snimok|ekrana|infograf\w*|plan)(?:[/_.-]|$)",
    re.I)


def _url_trust(url):
    """Поправка к оценке кадра по источнику: + за отельные CDN, - за соцсети/мусор, None — бан."""
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if any(b in host for b in BAD_HOSTS):
        return None
    if BAD_URL_RE.search(parsed.path or ""):
        return None
    if any(g in host for g in GOOD_HOSTS):
        return 0.16
    return 0.0


def _cache_load():
    global _photo_cache
    if _photo_cache is None:
        try:
            with open(PHOTO_CACHE, encoding="utf-8") as f:
                _photo_cache = json.load(f)
        except Exception:
            _photo_cache = {}
    return _photo_cache


def _cache_save():
    try:
        tmp = PHOTO_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_photo_cache or {}, f, ensure_ascii=False)
        os.replace(tmp, PHOTO_CACHE)
    except Exception as e:
        log.debug("photo cache save: %s", e)


def _yandex_images(query, limit=24):
    """Ссылки на крупные картинки из выдачи Яндекса по запросу."""
    try:
        h = unescape(fetch(YANDEX_Q + urllib.parse.quote(query), timeout=12))
    except Exception as e:
        log.debug("yandex images %s: %s", query, e)
        return []
    out, seen = [], set()
    for u in re.findall(r'"origUrl":"(https?://[^"]+)"', h):
        u = u.replace("\\/", "/")
        if u in seen or not re.search(r"\.(?:jpe?g|png|webp)(?:\?|$)|/(?:ori|orig)(?:\?|$)", u, re.I):
            continue
        seen.add(u)
        out.append(u)
        if len(out) >= limit:
            break
    return out


def _landscape_ok(w, h):
    return w >= 900 and h >= 450 and 1.15 <= (w / max(1, h)) <= 2.3


def _pick_best_photo(urls, want=1, min_score=0.55, floor=0.45):
    """Скачивает кандидатов и возвращает лучшие по оценке красоты кадра.

    Если ни один кадр не дотянул до min_score, берём лучший, но не ниже floor —
    он всё равно лучше мелкого превью 400px.
    """
    if not urls:
        return []

    def probe(u):
        trust = _url_trust(u)
        if trust is None:
            return (0.0, u, 0, 0)
        try:
            d = fetch_bytes(u, timeout=8)
        except Exception:
            return (0.0, u, 0, 0)
        w, h, sc = _img_stats(d)
        if not _landscape_ok(w, h):
            return (0.0, u, w, h)
        return (round(min(1.0, sc + trust), 3), u, w, h)

    # сначала кадры с отельных CDN, потом всё остальное — экономит трафик и время
    urls = sorted(urls, key=lambda u: -(_url_trust(u) or 0.0))[:10]
    scored = []
    with ThreadPoolExecutor(max_workers=min(10, len(urls))) as ex:
        for r in ex.map(probe, urls):
            if r[0] >= floor:
                scored.append(r)
    scored.sort(key=lambda x: -x[0])
    good = [r for r in scored if r[0] >= min_score]
    pick = good if good else scored[:1]
    return [(u, sc) for sc, u, _w, _h in pick[:want]]


def _search_photo(query, min_score=0.55, fresh=False):
    """Лучшее фото по запросу (с кэшем на диске). Возвращает (url, оценка)."""
    cache = _cache_load()
    key = CACHE_VER + query.lower()
    hit = cache.get(key)
    if hit and not fresh:
        ttl = PHOTO_TTL if hit.get("url") else EMPTY_TTL
        if time.time() - (hit.get("ts") or 0) < ttl:
            return hit.get("url") or "", hit.get("score") or 0.0
    urls = _yandex_images(query)[:18]
    if not urls:  # Яндекс изредка отдаёт пустую выдачу — пробуем ещё раз
        time.sleep(1.5)
        urls = _yandex_images(query)[:18]
    best = _pick_best_photo(urls, want=1, min_score=min_score)
    url, sc = best[0] if best else ("", 0.0)
    cache[key] = {"url": url, "score": sc, "ts": time.time()}
    _cache_save()
    return url, sc


def beach_photo(resort, country=""):
    """Красивый пляжный кадр курорта/страны (для обложки карусели и видео)."""
    place = " ".join(x for x in (resort or "", country or "") if x).strip()
    if not place:
        return "", 0.0
    url, sc = _search_photo("пляж " + place, min_score=0.62)
    if not url and resort:
        url, sc = _search_photo("пляж " + (country or resort), min_score=0.62)
    return url, sc


def hotel_photo(o):
    """Красивое фото отеля (пляж/бассейн/вид), а не серый фасад."""
    name = (o.get("hotel") or "").strip()
    if not name:
        return "", 0.0
    place = " ".join(x for x in (o.get("resort") or "", o.get("country") or "") if x)
    base = (name + " " + place).strip()
    # сначала ищем именно пляж/бассейн отеля — так в кадр реже попадают интерьеры и фасады
    url, sc = _search_photo(base + " пляж", min_score=0.7)
    if not url:
        url, sc = _search_photo(base, min_score=0.7)
    return url, sc


def _sletat_photos(url):
    """Ищет лучший кадр отеля на Слетать.ру: возвращает (1280-превью, hd, оценка)."""
    p = _page_photo(url)
    m = re.match(r"https?://hotels\.sletat\.ru/i/f/(\d+)_0\.jpg", p or "")
    if not m:
        return "", "", 0.0
    hid = m.group(1)
    best = (0.0, "", "")
    for idx in range(0, 10):
        im_url = f"https://hotels.sletat.ru/i/im/{hid}_{idx}_1280_720_1.jpg"
        try:
            d = fetch_bytes(im_url, timeout=8)
        except Exception:
            continue
        w, h, sc = _img_stats(d)
        if sc > best[0] and w >= 900:
            best = (sc, im_url, f"https://hotels.sletat.ru/i/f/{hid}_{idx}.jpg")
    if not best[1]:
        try:
            d = fetch_bytes(p, timeout=8)
            w, h, sc = _img_stats(d)
            if w >= 500:
                best = (sc, p, p)
        except Exception:
            pass
    return best[1], best[2], best[0]


def _one_photo(o):
    url = o.get("url") or ""
    if "sletat.ru" in url:
        return _sletat_photos(url)
    p = _page_photo(url)
    return (p, p, 0.0) if p else ("", "", 0.0)


def _photo_score_url(url):
    """Оценка уже прикреплённого фото (например, превью Tourvisor 400px)."""
    try:
        d = fetch_bytes(url, timeout=8)
        return _img_stats(d)[2]
    except Exception:
        return 0.0


def enrich_photos(items, limit=4):
    """Подбирает красивое фото каждому туру: пляж/бассейн, а не серый фасад.

    1) оценивает уже прикреплённые превью;
    2) для слабых/отсутствующих кадров ищет фото отеля через Яндекс.Картинки;
    3) если не нашлось — добирает кадр со страницы отеля (как раньше).
    """
    low = []
    for o in items:
        if o.get("photo") and not o.get("photo_hd"):
            o["photo_hd"] = o["photo"]
        if o.get("photo") and not o.get("photo_score"):
            low.append(o)
    if low:
        with ThreadPoolExecutor(max_workers=min(6, len(low))) as ex:
            futs = {ex.submit(_photo_score_url, o["photo"]): o for o in low}
            for fut in as_completed(futs):
                try:
                    futs[fut]["photo_score"] = fut.result()
                except Exception:
                    futs[fut]["photo_score"] = 0.0

    weak = [o for o in items[:limit] if not (o.get("photo_score") or 0) >= GOOD_PHOTO]
    if weak:
        with ThreadPoolExecutor(max_workers=min(6, len(weak))) as ex:
            futs = {ex.submit(hotel_photo, o): o for o in weak}
            for fut in as_completed(futs):
                try:
                    u, sc = fut.result()
                except Exception:
                    u, sc = "", 0.0
                o = futs[fut]
                if u and sc > (o.get("photo_score") or 0):
                    o["photo"], o["photo_hd"], o["photo_score"] = u, u, sc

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
        key = (o["hotel"].lower(), o["country"].lower(), o["price"],
               o["date_from"], o["nights"], o["adults"], tuple(o["kids"]), o["meal"])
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
    # её направления — первыми, остальные (Турция, Египет) — следом
    bd = result["by_direction"]
    ordered = {c: bd[c] for c in PRIORITY_COUNTRIES if c in bd}
    ordered.update({c: v for c, v in bd.items() if c not in ordered})
    result["by_direction"] = ordered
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

# Направления, которые Алина просила показывать в первую очередь
PRIORITY_COUNTRIES = ["Вьетнам", "Таиланд", "Шри-Ланка", "Индия", "Китай",
                      "ОАЭ", "Мальдивы", "Сейшелы", "Маврикий"]

KIND_TITLES = {
    "all": "на двоих",
    "couple": "на двоих",
    "solo": "на одного",
    "family": "с детьми (2 взрослых + ребёнок до 12)",
    "momkid": "мама с ребёнком до 12 лет",
}


PARTIES = {
    'couple': (2, 0, 'на двоих'), 'solo': (1, 0, '1 взрослый'),
    'family': (2, 1, '2 взр. + ребёнок'), 'momkid': (1, 1, 'мама + ребёнок'),
}


def matches_party(o, kind):
    party = PARTIES.get('couple' if kind in (None, 'all') else kind)
    kids = o.get('kids')
    if not party or not isinstance(kids, list) or o.get('source') not in ('Tourvisor', 'Слетать.ру'):
        return False
    return (o.get('adults') == party[0] and len(kids) == party[1]
            and all(str(age).isdigit() and 0 <= int(age) < 12 for age in kids)
            and (o.get('price') or 0) > 0)


def filter_offers(items, country=None, kind=None):
    if country and country not in ("all", "top10"):
        c = COUNTRY_ALIASES.get(country, country)
        items = [o for o in items if (o.get("country") or "") == c]
    return [o for o in items if matches_party(o, kind)]


def new_year_tours(items, kind, today):
    holiday = date(today.year, 12, 31)
    result = []
    for o in items:
        try:
            raw = str(o.get("date_from") or "")[:10]
            start = datetime.strptime(raw, "%d.%m.%Y" if "." in raw else "%Y-%m-%d").date()
            nights = int(o.get("nights") or 0)
            if not (today <= start <= holiday and nights > (holiday - start).days):
                continue
            if not matches_party(o, kind):
                continue
        except (ValueError, TypeError):
            continue
        result.append(o)
    return result


def estimate(o, kind):
    """Только полная цена источника для запрошенного состава."""
    if not matches_party(o, kind):
        raise ValueError('Нет цены на этот состав туристов')
    adults, children, label = PARTIES['couple' if kind in (None, 'all') else kind]
    if children:
        label += f" (возраст: {o['kids'][0]} г.)"
    return {'total': o['price'], 'label': label, 'estimate': False,
            'per_person': round(o['price'] / (adults + children))}


def best_for(items, kind=None, n=5):
    scored = []
    for o in filter_offers(items, kind=kind):
        e = estimate(o, kind)
        scored.append((e["per_person"] or 10 ** 9, o, e))
    scored.sort(key=lambda x: x[0])
    return [(o, e) for _, o, e in scored[:n]]
