"""Карусель для Instagram: 5–8 слайдов 1080×1350 в стиле Алины (белый + жёлтый/розовый)."""
import os, io, urllib.request, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

W, H = 1080, 1350
BASE = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = os.path.join(BASE, "assets", "fonts", "Montserrat.ttf")
ACCENTS = {"yellow": (255, 208, 62), "pink": (255, 134, 178)}
DARK = (20, 26, 36)
INK = (18, 24, 34)
WHITE = (255, 255, 255)
GREY = (112, 120, 134)
LIGHT = (235, 238, 243)
INCLUDED = "ПЕРЕЛЁТ + ОТЕЛЬ + ТРАНСФЕР + СТРАХОВКА"

_cache = {}


def F(size, weight=700):
    ft = ImageFont.truetype(FONT_BOLD, size)
    try:
        ft.set_variation_by_axes([weight])
    except Exception:
        pass
    return ft


def wrap(text, font, max_w, draw):
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def fit_lines(draw, text, max_w, max_lines, start, min_size, weight=800):
    size = start
    while size > min_size:
        f = F(size, weight)
        lines = wrap(text, f, max_w, draw)
        if len(lines) <= max_lines and all(draw.textlength(ln, font=f) <= max_w for ln in lines):
            return f, size, lines
        size -= 4
    f = F(min_size, weight)
    return f, min_size, wrap(text, f, max_w, draw)[:max_lines]


def cover(img, w, h):
    iw, ih = img.size
    sc = max(w / iw, h / ih)
    img = img.resize((max(1, int(iw * sc)), max(1, int(ih * sc))), Image.LANCZOS)
    iw, ih = img.size
    left, top = (iw - w) // 2, (ih - h) // 2
    return img.crop((left, top, left + w, top + h))


def load_image(url, timeout=15):
    if not url:
        return None
    if url in _cache:
        return _cache[url]
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(req, timeout=timeout).read()
        img = Image.open(io.BytesIO(data)).convert("RGB")
        # у Level.Travel в левом нижнем углу логотип — подрезаем низ кадра
        if "level.travel" in url:
            img = img.crop((0, 0, img.width, int(img.height * 0.9)))
        if img.width < 320:
            img = None
    except Exception:
        img = None
    _cache[url] = img
    return img


def is_hd(img):
    return img is not None and img.width >= 760


def gradient(w, h, c1, c2):
    base = Image.new("RGB", (w, h), c1)
    d = ImageDraw.Draw(base)
    for y in range(h):
        t = y / max(1, h - 1)
        col = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
        d.line([(0, y), (w, y)], fill=col)
    return base


def shade(img, top=90, bottom=210):
    w, h = img.size
    ov = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(ov)
    for y in range(h):
        a = int(top + (bottom - top) * (y / h))
        d.line([(0, y), (w, y)], fill=a)
    dark = Image.new("RGB", (w, h), (8, 12, 20))
    return Image.composite(dark, img, ov)


def soft_backdrop(photo, accent, blur=14, dim=178):
    """Фон слайда: HD-фото в размытии, иначе тёмный градиент с акцентами."""
    img = load_image(photo)
    if is_hd(img):
        bg = cover(img, W, H).filter(ImageFilter.GaussianBlur(blur))
        bg = shade(bg, dim - 30, dim + 20)
    else:
        bg = gradient(W, H, (14, 20, 30), tuple(int(c * 0.28) for c in accent))
    d = ImageDraw.Draw(bg, "RGBA")
    d.ellipse([W - 340, -160, W + 160, 340], fill=accent + (36,))
    d.ellipse([-180, H - 360, 240, H + 60], fill=WHITE + (14,))
    return bg, ImageDraw.Draw(bg)


def rounded_photo(img, size, radius=28):
    """Фото-карточка: обрезает по центру и скругляет углы."""
    w, h = size
    pic = cover(img, w, h)
    if pic.width < w * 1.4:
        pic = pic.filter(ImageFilter.UnsharpMask(radius=2, percent=110, threshold=3))
    pic = ImageEnhance.Color(pic).enhance(1.06)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w, h], radius=radius, fill=255)
    out = Image.new("RGB", (w, h), DARK)
    out.paste(pic, (0, 0), mask)
    return out


def pill(draw, x, y, text, font, bg=WHITE, fg=DARK, padx=30, pady=16, radius=22):
    tw = draw.textlength(text, font=font)
    bb = font.getbbox("Й")
    th = bb[3] - bb[1]
    box = [x, y, x + tw + padx * 2, y + th + pady * 2 + 8]
    draw.rounded_rectangle(box, radius=radius, fill=bg)
    draw.text((x + padx, y + pady), text, font=font, fill=fg)
    return box[3]


def footer_strip(draw, accent):
    y = H - 98
    draw.rounded_rectangle([46, y, W - 46, y + 62], radius=20, fill=accent)
    txt = "ВКЛЮЧЕНО: " + INCLUDED
    size = 25
    while draw.textlength(txt, font=F(size, 800)) > W - 140 and size > 17:
        size -= 1
    f = F(size, 800)
    draw.text(((W - draw.textlength(txt, font=f)) / 2, y + 30 - size * 0.68), txt, font=f, fill=INK)


def norm(s):
    """Montserrat не содержит ★ — заменяем на * в обычном тексте."""
    return str(s or "").replace("★", "*")


def doi(o):
    return (o.get("date_from") or "")[8:10] + "." + (o.get("date_from") or "")[5:7] \
        if len(str(o.get("date_from") or "")) == 10 and str(o.get("date_from"))[4] == "-" \
        else str(o.get("date_from") or "")


def money(n):
    return f"{int(n):,} ₽".replace(",", " ")


# ---------------- векторные иконки (в Montserrat нет ★ и ✈) ----------------
def star_points(cx, cy, r, inner=0.42, n=5):
    pts = []
    for i in range(n * 2):
        rr = r if i % 2 == 0 else r * inner
        a = -math.pi / 2 + i * math.pi / n
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def draw_star(d, cx, cy, r, fill):
    d.polygon(star_points(cx, cy, r), fill=fill)


def measure_stars(d, text, font, gap=3):
    """Ширина строки, где ★ заменяется векторной звездой."""
    x = 0.0
    parts = text.split("★")
    bb = d.textbbox((0, 0), "5", font=font)
    r = max(7, (bb[3] - bb[1]) * 0.33)
    for i, part in enumerate(parts):
        x += d.textlength(part, font=font)
        if i < len(parts) - 1:
            x += gap + 2 * r + gap
    return x


def text_stars(d, xy, text, font, fill, gap=3):
    """Рисует строку; символ ★ превращается в нарисованную звезду."""
    x, y = xy
    parts = text.split("★")
    bb = d.textbbox((0, 0), "5", font=font)
    h = bb[3] - bb[1]
    r = max(7, h * 0.33)
    for i, part in enumerate(parts):
        if part:
            d.text((x, y), part, font=font, fill=fill)
            x += d.textlength(part, font=font)
        if i < len(parts) - 1:
            x += gap
            draw_star(d, x + r, y + bb[1] + h / 2, r, fill)
            x += 2 * r + gap
    return x


def icon_plane(d, cx, cy, s, fill):
    """Самолётик носом вверх."""
    d.ellipse([cx - s * 0.13, cy - s, cx + s * 0.13, cy + s * 0.92], fill=fill)
    d.polygon([(cx, cy - s * 0.12), (cx - s, cy + s * 0.34), (cx - s, cy + s * 0.56),
               (cx, cy + s * 0.3)], fill=fill)
    d.polygon([(cx, cy - s * 0.12), (cx + s, cy + s * 0.34), (cx + s, cy + s * 0.56),
               (cx, cy + s * 0.3)], fill=fill)
    d.polygon([(cx, cy + s * 0.5), (cx - s * 0.44, cy + s * 0.86),
               (cx - s * 0.44, cy + s), (cx, cy + s * 0.84),
               (cx + s * 0.44, cy + s), (cx + s * 0.44, cy + s * 0.86),
               (cx, cy + s * 0.5)], fill=fill)


def icon_hotel(d, cx, cy, s, fill, cut):
    """Домик-отель с окнами."""
    d.rounded_rectangle([cx - s * 0.72, cy - s * 0.78, cx + s * 0.72, cy + s * 0.86],
                        radius=int(s * 0.16), fill=fill)
    d.rectangle([cx - s * 0.5, cy + s * 0.46, cx + s * 0.5, cy + s * 0.86], fill=fill)
    for r in range(3):
        for c in range(2):
            wx = cx + (-s * 0.42 if c == 0 else s * 0.12)
            wy = cy - s * 0.54 + r * s * 0.36
            d.rounded_rectangle([wx, wy, wx + s * 0.3, wy + s * 0.22], radius=4, fill=cut)
    d.rounded_rectangle([cx - s * 0.14, cy + s * 0.5, cx + s * 0.14, cy + s * 0.86],
                        radius=4, fill=cut)


def icon_transfer(d, cx, cy, s, fill, cut):
    """Автобус-трансфер."""
    d.rounded_rectangle([cx - s * 0.82, cy - s * 0.62, cx + s * 0.82, cy + s * 0.42],
                        radius=int(s * 0.24), fill=fill)
    d.rounded_rectangle([cx - s * 0.62, cy - s * 0.44, cx - s * 0.06, cy + s * 0.02],
                        radius=6, fill=cut)
    d.rounded_rectangle([cx + s * 0.06, cy - s * 0.44, cx + s * 0.62, cy + s * 0.02],
                        radius=6, fill=cut)
    d.ellipse([cx - s * 0.66, cy + s * 0.22, cx - s * 0.26, cy + s * 0.62], fill=fill)
    d.ellipse([cx + s * 0.26, cy + s * 0.22, cx + s * 0.66, cy + s * 0.62], fill=fill)


def icon_shield(d, cx, cy, s, fill, cut):
    """Щит со страховым крестиком."""
    pts = [(cx, cy - s * 0.92), (cx + s * 0.74, cy - s * 0.6), (cx + s * 0.74, cy + s * 0.12),
           (cx, cy + s * 0.94), (cx - s * 0.74, cy + s * 0.12), (cx - s * 0.74, cy - s * 0.6)]
    d.polygon(pts, fill=fill)
    w, h = s * 0.2, s * 0.62
    d.rounded_rectangle([cx - w, cy - h * 0.55, cx + w, cy + h * 0.55], radius=4, fill=cut)
    d.rounded_rectangle([cx - h * 0.55, cy - w, cx + h * 0.55, cy + w], radius=4, fill=cut)


# ---------------- слайды ----------------
def slide_cover(title, subtitle, meta_lines, photo, out_path, accent):
    img = load_image(photo)
    if is_hd(img):
        bg = shade(cover(img, W, H), 95, 225)
        d = ImageDraw.Draw(bg)
        y = 130
        f, size, lines = fit_lines(d, title.upper(), W - 120, 3, 118, 56)
        for ln in lines:
            d.text((60, y), ln, font=f, fill=WHITE)
            y += int(size * 1.04)
        y += 18
        d.rounded_rectangle([60, y, 60 + 150, y + 12], radius=6, fill=accent)
        y += 44
        sub = subtitle.upper()
        ssize = 34
        while ssize > 22 and d.textlength(sub, font=F(ssize, 700)) > W - 230:
            ssize -= 2
        y = pill(d, 60, y, sub, F(ssize, 700), bg=WHITE, fg=INK) + 28
        for ln in meta_lines[:2]:
            text_stars(d, (60, y), ln.upper(), F(30, 700), accent)
            y += 44
    else:
        bg = gradient(W, H, (15, 21, 32), tuple(int(c * 0.35) for c in accent))
        d = ImageDraw.Draw(bg, "RGBA")
        d.ellipse([W - 420, -220, W + 220, 420], fill=accent + (44,))
        d.ellipse([-220, 600, 300, 1120], fill=accent + (26,))
        y = 96
        f, size, lines = fit_lines(d, title.upper(), W - 120, 3, 104, 52)
        for ln in lines:
            d.text((60, y), ln, font=f, fill=WHITE)
            y += int(size * 1.04)
        y += 14
        d.rounded_rectangle([60, y, 60 + 140, y + 12], radius=6, fill=accent)
        y += 34
        # фото-карточка в рамке — не растягиваем маленький кадр на весь экран
        card_top = y + 54
        card_h = 520
        if img is not None:
            d.rounded_rectangle([52, card_top - 10, W - 52, card_top + card_h + 10], radius=42, fill=accent)
            pic = rounded_photo(img, (W - 124, card_h), radius=34)
            bg.paste(pic, (62, card_top))
        else:
            d.rounded_rectangle([62, card_top, W - 62, card_top + card_h], radius=34, fill=(255, 255, 255, 26))
        y = card_top + card_h + 44
        sub = subtitle.upper()
        ssize = 32
        while ssize > 20 and d.textlength(sub, font=F(ssize, 700)) > W - 200:
            ssize -= 2
        y = pill(d, 60, y, sub, F(ssize, 700), bg=WHITE, fg=INK) + 22
        for ln in meta_lines[:1]:
            text_stars(d, (60, y), ln.upper(), F(28, 700), accent)
    d = ImageDraw.Draw(bg)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def hotel_row(draw, base, h, x0, y0, x1, y1, accent):
    """Белая карточка отеля с фото, названием и ценой."""
    draw.rounded_rectangle([x0, y0, x1, y1], radius=34, fill=WHITE)
    thumb_w = 300
    thumb_h = y1 - y0 - 48
    pad = 24
    img = load_image(h.get("photo_hd") or h.get("photo"))
    if img is not None:
        pic = rounded_photo(img, (thumb_w, thumb_h), radius=24)
        base.paste(pic, (x0 + pad, y0 + pad))
    else:
        draw.rounded_rectangle([x0 + pad, y0 + pad, x0 + pad + thumb_w, y0 + pad + thumb_h],
                               radius=24, fill=tuple(int(c * 0.3) for c in accent))
    tx = x0 + pad + thumb_w + 26
    tw = x1 - tx - 26
    y = y0 + 28
    if h.get("stars"):
        st = f"{h['stars']}★"
        stf = F(24, 800)
        sw = measure_stars(draw, st, stf) + 30
        draw.rounded_rectangle([tx, y, tx + sw, y + 42], radius=21, fill=accent)
        text_stars(draw, (tx + 15, y + 7), st, stf, INK)
        y += 54
    name = norm(h.get("hotel") or "Отель").strip()
    f, size, lines = fit_lines(draw, name, tw, 3, 38, 26)
    for ln in lines:
        draw.text((tx, y), ln, font=f, fill=INK)
        y += int(size * 1.06)
    y += 4
    bits = []
    if h.get("resort"):
        bits.append(str(h["resort"]))
    if h.get("nights"):
        bits.append(f"{h['nights']} ноч.")
    if h.get("meal"):
        bits.append(str(h["meal"]))
    if h.get("date_from"):
        bits.append(doi(h))
    for ln in wrap(" · ".join(bits), F(23, 500), tw, draw)[:2]:
        draw.text((tx, y), ln, font=F(23, 500), fill=GREY)
        y += 30
    # цена — акцентный бейдж внизу справа
    price = money(h.get("price") or 0)
    pnote = h.get("price_note") or "на двоих"
    pf = F(36, 800)
    nf = F(20, 600)
    pw = draw.textlength(price, font=pf)
    nw = draw.textlength(pnote, font=nf)
    bw = max(pw, nw) + 36
    bx = x1 - 26 - bw
    by = y1 - 106
    draw.rounded_rectangle([bx, by, bx + bw, by + 82], radius=22, fill=accent)
    draw.text((bx + 18, by + 8), price, font=pf, fill=INK)
    draw.text((bx + 18, by + 52), pnote, font=nf, fill=INK)


def price_words(groups):
    """Подпись к цене по типу поездки: НА ДВОИХ / МАМА + РЕБЁНОК / 2 ВЗР + РЕБЁНОК / 1 ВЗРОСЛЫЙ."""
    for g in groups or []:
        for h in (g.get("hotels") or []):
            pn = (h.get("price_note") or "").lower()
            est = "≈ " if "оценка" in pn else ""
            if "мама" in pn:
                return est + "МАМА + РЕБЁНОК"
            if "ребёнок" in pn or "ребенок" in pn:
                return est + "2 ВЗР + РЕБЁНОК"
            if "взрослый" in pn:
                return est + "1 ВЗРОСЛЫЙ"
    return "НА ДВОИХ"


def slide_hotels(group, part, parts, photo, out_path, accent, words="НА ДВОИХ"):
    bg, d = soft_backdrop(photo, accent)
    country = (group.get("country") or "ТУР").upper()
    f, size, lines = fit_lines(d, country, W - 120, 1, 92, 48)
    d.text((60, 78), lines[0], font=f, fill=WHITE)
    hotels = group.get("hotels") or []
    if hotels:
        mn = min(h.get("price") or 0 for h in hotels)
        d.text((62, 74 + int(size * 1.16)), f"ОТ {money(mn)} {words}", font=F(34, 800), fill=accent)
    if parts > 1:
        tag = f"{part}/{parts}"
        tw = d.textlength(tag, font=F(26, 800)) + 34
        d.rounded_rectangle([W - 60 - tw, 88, W - 60, 140], radius=26, fill=accent)
        d.text((W - 60 - tw + 17, 98), tag, font=F(26, 800), fill=INK)
    top = 246
    bottom_limit = H - 128
    n = len(hotels)
    gap = 24
    row_h = int((bottom_limit - top - gap * (n - 1)) / max(1, n))
    row_h = min(row_h, 780 if n == 1 else 500)
    y = top
    for h in hotels:
        hotel_row(d, bg, h, 44, y, W - 44, y + row_h, accent)
        y += row_h + gap
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def slide_included(photo, out_path, accent):
    bg, d = soft_backdrop(photo, accent, blur=18, dim=170)
    d.text((60, 96), "ЧТО ВХОДИТ", font=F(84, 800), fill=WHITE)
    d.text((60, 196), "В СТОИМОСТЬ ТУРА", font=F(84, 800), fill=accent)
    items = [
        (icon_plane, "ПЕРЕЛЁТ", "вылет из Москвы, туда-обратно"),
        (icon_hotel, "ОТЕЛЬ 3–5★", "питание по выбранному тарифу"),
        (icon_transfer, "ТРАНСФЕР", "аэропорт — отель — аэропорт"),
        (icon_shield, "СТРАХОВКА", "медицинская, на весь срок тура"),
    ]
    y = 340
    step = 200
    for fn, head, sub in items:
        d.rounded_rectangle([50, y, W - 50, y + 168], radius=32, fill=WHITE)
        cx, cy = 128, y + 84
        d.ellipse([78, y + 34, 178, y + 134], fill=accent)
        if fn is icon_plane:
            fn(d, cx, cy, 34, INK)
        elif fn is icon_transfer:
            fn(d, cx, cy, 32, INK, accent)
        elif fn is icon_hotel:
            fn(d, cx, cy, 34, INK, accent)
        else:
            fn(d, cx, cy, 34, INK, accent)
        text_stars(d, (210, y + 34), head, F(44, 800), INK)
        d.text((210, y + 100), sub, font=F(26, 500), fill=GREY)
        y += step
    d.text((60, H - 190), "Багаж — по тарифу авиакомпании", font=F(28, 600), fill=WHITE)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def slide_prices(hotels, out_path, accent, words="НА ДВОИХ"):
    bg, d = soft_backdrop(hotels[0].get("photo") if hotels else "", accent, blur=18, dim=172)
    d.text((60, 96), "ЦЕНЫ", font=F(112, 800), fill=WHITE)
    d.text((60, 214), f"{words} · ВЫЛЕТ ИЗ МОСКВЫ", font=F(34, 800), fill=accent)
    rows = [h for h in hotels if h.get("price")]
    rows = sorted(rows, key=lambda h: h["price"])[:5]
    if not rows:
        bg.save(out_path, quality=94)
        return out_path
    mx = max(h["price"] for h in rows)
    y0 = 320
    card_h = 150
    gap = 20
    panel_h = 56 + len(rows) * (card_h + gap)
    d.rounded_rectangle([44, y0 - 44, W - 44, min(H - 130, y0 - 44 + panel_h)], radius=34, fill=WHITE)
    y = y0
    for i, h in enumerate(rows):
        name = norm(h.get("hotel") or "Отель").strip()
        f = F(28, 700)
        nm = name if d.textlength(name, font=f) <= W - 220 else name[:34].rstrip() + "…"
        d.text((78, y), nm, font=f, fill=INK)
        d.text((W - 78 - d.textlength(money(h["price"]), font=F(32, 800)), y - 2),
               money(h["price"]), font=F(34, 800), fill=INK)
        bar_w = int((W - 156) * (h["price"] / mx))
        d.rounded_rectangle([78, y + 56, W - 78, y + 104], radius=24, fill=LIGHT)
        col = accent if (i == 0 or h["price"] == rows[0]["price"]) else tuple(int(c * 0.55 + 255 * 0.45) for c in accent)
        d.rounded_rectangle([78, y + 56, 78 + max(90, bar_w), y + 104], radius=24, fill=col)
        note = " · ".join(x for x in ((h.get("resort") or ""), (h.get("meal") or "")) if x)
        if note:
            d.text((98, y + 68), note[:36], font=F(21, 700), fill=INK)
        y += card_h + gap
    d.text((60, H - 176), "Цены — на дату подборки, дальше могут вырасти", font=F(26, 600), fill=WHITE)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def slide_final(photo, bullets, cta, out_path, accent):
    bg = gradient(W, H, accent, tuple(max(0, c - 40) for c in accent))
    d = ImageDraw.Draw(bg, "RGBA")
    d.ellipse([W - 360, -180, W + 200, 380], fill=WHITE + (70,))
    d.ellipse([-200, H - 420, 280, H + 60], fill=WHITE + (46,))
    d.rounded_rectangle([60, 96, 230, 112], radius=8, fill=INK)
    d.text((60, 140), "ПОЧЕМУ", font=F(104, 800), fill=INK)
    d.text((60, 250), "БРОНИРОВАТЬ СЕЙЧАС", font=F(56, 800), fill=INK)
    top = 390
    row_h = 118
    bottom = min(H - 300, top + 48 + row_h * len(bullets))
    d.rounded_rectangle([50, top, W - 50, bottom], radius=34, fill=WHITE)
    y = top + 48
    for b in bullets:
        cx, cy = 94, y + 26
        d.ellipse([cx - 21, cy - 21, cx + 21, cy + 21], fill=accent)
        d.line([(cx - 10, cy + 1), (cx - 2, cy + 9), (cx + 11, cy - 8)], fill=INK, width=5, joint="curve")
        for ln in wrap(b.upper(), F(31, 700), W - 310, d)[:2]:
            d.text((160, y), ln, font=F(31, 700), fill=INK)
            y += 38
        y = max(y, cy + 26) + 12
        y += row_h - 76
    cta = cta.upper()
    f2 = F(38, 800)
    tw = d.textlength(cta, font=f2)
    while tw > W - 220 and f2.size > 24:
        f2 = F(f2.size - 2, 800)
        tw = d.textlength(cta, font=f2)
    bw = min(W - 120, tw + 90)
    cy = H - 186
    d.rounded_rectangle([60, cy, 60 + bw, cy + 92], radius=46, fill=INK)
    d.text((60 + (bw - tw) / 2, cy + 25), cta, font=f2, fill=WHITE)
    bg.save(out_path, quality=94)
    return out_path


def _hotel_slides(groups, accent):
    """Пары отелей по странам: [(country, [h1, h2], part, parts, group_photo)]."""
    out = []
    for g in groups:
        hotels = [h for h in (g.get("hotels") or []) if h]
        if not hotels:
            continue
        chunks = [hotels[i:i + 2] for i in range(0, len(hotels), 2)]
        for i, ch in enumerate(chunks):
            out.append((g.get("country") or "ТУР", ch, i + 1, len(chunks),
                        g.get("photo") or next((h.get("photo") for h in ch if h.get("photo")), "")))
    return out[:4]


def render_carousel(title, subtitle, groups, out_dir, palette="yellow", cta=None, cover=""):
    os.makedirs(out_dir, exist_ok=True)
    accent = ACCENTS.get(palette, ACCENTS["yellow"])
    paths = []
    all_hotels = []
    for g in groups:
        for h in g.get("hotels") or []:
            if h:
                if not h.get("photo"):
                    h["photo"] = g.get("photo") or ""
                all_hotels.append(h)
    best_photo = ""
    best_hd = False
    cands = []
    for h in all_hotels:
        sc = h.get("photo_score") or 0
        for p in (h.get("photo_hd"), h.get("photo")):
            if p:
                cands.append((sc, p))
    for g in groups:
        sc = g.get("photo_score") or 0
        for p in (g.get("photo_hd"), g.get("photo")):
            if p:
                cands.append((sc, p))
    seen_p = set()
    uniq = []
    for sc, p in sorted(cands, key=lambda x: -x[0]):
        if p in seen_p:
            continue
        seen_p.add(p)
        uniq.append((sc, p))
    if uniq:
        best_photo = uniq[0][1]
        for sc, p in uniq[:6]:
            img = load_image(p)
            if is_hd(img):
                best_photo, best_hd = p, True
                break
    cover_photo = cover or best_photo or next((g.get("photo") for g in groups if g.get("photo")), "")
    meta_lines = ["ТУРЫ 3–5★", "ОТЕЛИ, КОТОРЫЕ СТОИТ ЗАБРАТЬ СЕЙЧАС"]
    p = os.path.join(out_dir, "slide1.jpg")
    paths.append(slide_cover(title, subtitle, meta_lines, cover_photo, p, accent))

    words = price_words(groups)
    hs = _hotel_slides(groups, accent)
    for (country, hotels, part, parts, gphoto) in hs:
        g = {"country": country, "hotels": hotels}
        p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
        paths.append(slide_hotels(g, part, parts, gphoto or cover_photo, p, accent, words))

    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_included(cover_photo if best_hd else "", p, accent))

    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_prices(all_hotels, p, accent, words))

    bullets = [
        "Цены растут ближе к дате вылета",
        "Лучшие отели разбирают первыми",
        "Бронь сейчас = фиксация цены",
    ]
    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_final(cover_photo, bullets, cta or "Пиши «хочу» в личку", p, accent))
    return paths
