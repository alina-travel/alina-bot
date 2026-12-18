"""Карусель для Instagram: 5–8 слайдов 1080×1350 в стиле Алины (белый + жёлтый/розовый).

Фоны — морские/пляжные фото из assets/bg (pin_beach_*, pin_pool_*, pin_sunset_* — Pinterest, day_/sunset_ — запас), фото отелей — HD-кадры из подборки.
"""
import os, io, math, zlib, urllib.request, glob
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

W, H = 1080, 1350
BASE = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = os.path.join(BASE, "assets", "fonts", "Montserrat.ttf")
FONT_HAND = os.path.join(BASE, "assets", "fonts", "Caveat.ttf")
BG_DIR = os.path.join(BASE, "assets", "bg")
ACCENTS = {"yellow": (255, 208, 62), "pink": (255, 134, 178)}
DARK = (20, 26, 36)
INK = (18, 24, 34)
WHITE = (255, 255, 255)
GREY = (112, 120, 134)
LIGHT = (235, 238, 243)
INCLUDED = "ПЕРЕЛЁТ + ОТЕЛЬ + ТРАНСФЕР + СТРАХОВКА"

_cache = {}


def _bg_files(prefix):
    try:
        return sorted(glob.glob(os.path.join(BG_DIR, prefix + "_*.jpg")))
    except Exception:
        return []


# фоны по настроению: пляж / бассейн-отель / закат (пин-подборка + старые day_/sunset_)
BG_MOODS = {
    "beach": _bg_files("pin_beach"),
    "pool": _bg_files("pin_pool"),
    "sunset": _bg_files("pin_sunset") + _bg_files("sunset"),
}
BG_ALL = [p for k in ("beach", "pool", "sunset") for p in BG_MOODS[k]] + _bg_files("day")


def F(size, weight=700):
    ft = ImageFont.truetype(FONT_BOLD, size)
    try:
        ft.set_variation_by_axes([weight])
    except Exception:
        pass
    return ft


def HAND(size):
    try:
        return ImageFont.truetype(FONT_HAND, size)
    except Exception:
        return F(int(size * 0.6), 600)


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


def load_bg(path):
    if not path:
        return None
    if path in _cache:
        return _cache[path]
    try:
        img = Image.open(path).convert("RGB")
    except Exception:
        img = None
    _cache[path] = img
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


def scrim(img, stops, tint=(10, 22, 40)):
    """Затемнение фото по вертикали с несколькими опорными точками (t, alpha)."""
    w, h = img.size
    ss = sorted(stops)
    col = Image.new("L", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        a = ss[-1][1]
        for i in range(len(ss) - 1):
            t0, a0 = ss[i]
            t1, a1 = ss[i + 1]
            if t0 <= t <= t1:
                k = (t - t0) / max(1e-6, t1 - t0)
                a = a0 + (a1 - a0) * k
                break
        px[0, y] = int(max(0, min(255, a)))
    mask = col.resize((w, h), Image.BILINEAR)
    return Image.composite(Image.new("RGB", (w, h), tint), img, mask)


def shade(img, top=90, bottom=210):
    return scrim(img, [(0, top), (1, bottom)])


def vignette(img, strength=120):
    w, h = img.size
    sw, sh = 48, 60
    small = Image.new("L", (sw, sh), 0)
    px = small.load()
    cx, cy = (sw - 1) / 2, (sh - 1) / 2
    for y in range(sh):
        for x in range(sw):
            d = math.hypot((x - cx) / cx, (y - cy) / cy) / math.sqrt(2)
            px[x, y] = int(min(255, strength * (d ** 2.1)))
    mask = small.resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(35))
    return Image.composite(Image.new("RGB", (w, h), (8, 16, 30)), img, mask)


def grain(img, amount=6):
    try:
        import numpy as np
        arr = np.asarray(img).astype(np.int16)
        noise = np.random.normal(0, amount, (arr.shape[0], arr.shape[1], 1)).astype(np.int16)
        return Image.fromarray(np.clip(arr + noise, 0, 255).astype("uint8"))
    except Exception:
        return img


def _crc(*parts):
    return zlib.crc32("|".join(str(p) for p in parts).encode("utf-8")) & 0xFFFFFFFF


_bg_pools = {}


def _hd_pool(pool):
    """Фоны по убыванию размера: крупные фото на 1080×1350 не мылятся."""
    key = tuple(pool)
    if key in _bg_pools:
        return _bg_pools[key]
    scored = []
    for p in pool:
        try:
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            continue
        scored.append((min(w, h), p))
    scored.sort(reverse=True)
    top = [p for _, p in scored]
    res = top[:max(4, (len(top) + 1) // 2)] or list(pool)
    _bg_pools[key] = res
    return res


def choose_bg(kind, seed, idx, used=None):
    """Фон по настроению слайда (beach / pool / sunset), по возможности не повторяя уже взятые."""
    pool = _hd_pool(BG_MOODS.get(kind) or [])
    if not pool:
        pool = _hd_pool(BG_MOODS.get("beach") or BG_MOODS.get("sunset") or BG_ALL)
    if not pool:
        return ""
    start = (seed * 7 + idx * 5 + 3) % len(pool)
    for k in range(len(pool)):
        p = pool[(start + k) % len(pool)]
        if used is None or p not in used:
            return p
    return pool[start]


def pick_bg(kind, seed, idx, avoid=None):
    """Фон по настроению слайда: beach / pool / sunset, иначе — любой из коллекции."""
    return choose_bg(kind, seed, idx, avoid)


# затемнение под заголовок сверху и плашку снизу, середина остаётся «морем»
SCRIM_TEXT = [(0.0, 168), (0.14, 112), (0.30, 52), (0.62, 34), (0.84, 72), (1.0, 178)]
# для слайдов с карточками: середина почти не тронута, чтобы фон читался как фото
SCRIM_CARDS = [(0.0, 156), (0.16, 102), (0.30, 40), (0.66, 24), (0.86, 54), (1.0, 140)]
# мягкий вариант (финальный слайд / что входит)
SCRIM_SOFT = [(0.0, 144), (0.20, 94), (0.42, 40), (0.72, 30), (0.90, 72), (1.0, 168)]


def backdrop(kind, accent, seed=0, idx=0, blur=1.2, stops=None, tint=(10, 22, 40),
             sharpen=150, bg_path=None):
    """Фон слайда: фото из assets/bg — чёткое (лёгкое размытие + резкость), затемнение, зерно."""
    path = bg_path if bg_path is not None else pick_bg(kind, seed, idx)
    img = load_bg(path)
    if img is not None:
        bg = cover(img, W, H)
        if blur:
            bg = bg.filter(ImageFilter.GaussianBlur(blur))
        bg = ImageEnhance.Color(bg).enhance(1.12)
        bg = ImageEnhance.Contrast(bg).enhance(1.07)
        bg = ImageEnhance.Brightness(bg).enhance(1.10)
        if sharpen:
            bg = bg.filter(ImageFilter.UnsharpMask(radius=2.0, percent=sharpen, threshold=2))
        bg = scrim(bg, stops or SCRIM_TEXT, tint=tint)
        bg = vignette(bg, 62)
        bg = grain(bg, 3)
    else:
        bg = gradient(W, H, (18, 38, 64), tuple(int(c * 0.45) for c in accent))
        bg = scrim(bg, stops or SCRIM_TEXT, tint=(8, 16, 30))
        bg = grain(bg, 3)
    return bg, ImageDraw.Draw(bg, "RGBA")


def drop_shadow(base, box, radius=34, blur=22, dy=14, alpha=120):
    """Мягкая тень под карточкой — чтобы слайд не выглядел плоским."""
    x0, y0, x1, y1 = [int(v) for v in box]
    pad = int(blur * 2) + 4
    lw, lh = x1 - x0 + pad * 2, y1 - y0 + pad * 2
    layer = Image.new("RGBA", (max(1, lw), max(1, lh)), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(
        [pad, pad, pad + (x1 - x0), pad + (y1 - y0)], radius=radius, fill=(0, 0, 0, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    base.paste(layer, (x0 - pad, y0 - pad + dy), layer)


def scribble(base, x, y, w, color, width=9, amp=4, phase=0.0, alpha=255):
    """Рукописное подчёркивание/росчерк."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    n = 32
    pts = []
    for i in range(n + 1):
        t = i / n
        # слегка «нажимаем»: толще в середине
        px = x + w * t
        py = y + math.sin(t * math.pi * 2.3 + phase) * amp + t * 6
        pts.append((px, py))
    d.line(pts, fill=color + (alpha,), width=width, joint="curve")
    d.line(pts[-6:], fill=color + (alpha,), width=max(3, width // 2), joint="curve")
    base.paste(layer, (0, 0), layer)


def hand(base, xy, text, size, fill=WHITE, angle=0.0, alpha=255):
    """Рукописная подпись Caveat, при желании под наклоном."""
    font = HAND(size)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bb = tmp.multiline_textbbox((0, 0), text, font=font, spacing=int(size * 0.22))
    pad = 26
    w = int(bb[2] - bb[0]) + pad * 2
    h = int(bb[3] - bb[1]) + pad * 2
    canvas = Image.new("RGBA", (max(1, w), max(1, h)), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).multiline_text(
        (pad - bb[0], pad - bb[1]), text, font=font, fill=tuple(fill) + (alpha,),
        spacing=int(size * 0.22), align="left")
    if angle:
        canvas = canvas.rotate(angle, resample=Image.BICUBIC, expand=True)
        pad_x = (canvas.width - (w - pad * 2)) // 2 - pad
        pad_y = (canvas.height - (h - pad * 2)) // 2 - pad
        base.paste(canvas, (int(xy[0]) - pad_x, int(xy[1]) - pad_y), canvas)
    else:
        base.paste(canvas, (int(xy[0]) - pad, int(xy[1]) - pad), canvas)


def hand_bbox(text, size):
    f = HAND(size)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    return tmp.textbbox((0, 0), text, font=f)


def hand_right(base, right_x, y, text, size, fill=WHITE, angle=0.0, alpha=255):
    """Рукописная подпись, прижатая к правому краю, — не улетает за границу слайда."""
    bb = hand_bbox(text, size)
    hand(base, (right_x - bb[2], y), text, size, fill, angle=angle, alpha=alpha)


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


def photo_card(base, img, box, radius=26, shadow=False):
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = x1 - x0, y1 - y0
    if shadow:
        drop_shadow(base, box, radius, blur=16, dy=10, alpha=120)
    if img is not None:
        base.paste(rounded_photo(img, (w, h), radius=radius), (x0, y0))
    else:
        ImageDraw.Draw(base).rounded_rectangle(box, radius=radius, fill=(40, 50, 64))


def note_short(note):
    """Короткая подпись к цене: «на двоих», «мама + ребёнок», «2 взр + ребёнок», «1 взрослый»."""
    n = (note or "").lower()
    est = "≈ " if "оценка" in n else ""
    if "мама" in n:
        return est + "мама + ребёнок"
    if "ребёнок" in n or "ребенок" in n:
        return est + "2 взр + ребёнок"
    if "взрослый" in n:
        return est + "1 взрослый"
    return est + "на двоих"


def chips_row(d, x, y, max_w, items, font, bg=LIGHT, fg=INK, padx=18, pady=9,
              gap=10, row_gap=10, max_rows=2, radius=18):
    """Ряд плашек-чипсов с переносом по строкам. Возвращает y после последней строки."""
    bb = font.getbbox("Й")
    th = bb[3] - bb[1]
    cx = x
    row = 1
    for it in items:
        tw = d.textlength(it, font=font)
        w = tw + padx * 2
        if cx > x and cx + w > x + max_w:
            if row >= max_rows:
                break
            row += 1
            cx = x
            y += th + pady * 2 + 4 + row_gap
        d.rounded_rectangle([cx, y, cx + w, y + th + pady * 2 + 4], radius=radius, fill=bg)
        d.text((cx + padx, y + pady), it, font=font, fill=fg)
        cx += w + gap
    return y + th + pady * 2 + 4


def shadow_text(base, xy, text, font, fill, off=3, alpha=150):
    """Текст с мягкой тенью — читается на любом фоне."""
    d = ImageDraw.Draw(base, "RGBA")
    d.text((xy[0] + off, xy[1] + off), text, font=font, fill=(6, 12, 22, alpha))
    d.text(xy, text, font=font, fill=fill)


def polaroid(base, img, xy, w, h, caption="", angle=0.0):
    """Кадр в белой рамке, слегка под наклоном — как фото, приклеенное рукой."""
    pad = 18
    cap_h = 76 if caption else 0
    fw, fh = w + pad * 2, h + pad * 2 + cap_h
    margin = 46
    cw, ch = fw + margin * 2, fh + margin * 2
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sh = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle([margin + 6, margin + 14, margin + fw - 6, margin + fh + 14],
                                 fill=(0, 0, 0, 140))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    card = Image.alpha_composite(card, sh)
    d = ImageDraw.Draw(card)
    d.rectangle([margin, margin, margin + fw, margin + fh], fill=WHITE)
    if img is not None:
        pic = cover(img, w, h)
        pic = ImageEnhance.Color(pic).enhance(1.07)
        card.paste(pic, (margin + pad, margin + pad))
    else:
        d.rectangle([margin + pad, margin + pad, margin + pad + w, margin + pad + h],
                    fill=(58, 68, 84))
    if caption:
        f = HAND(50)
        tw = d.textlength(caption, font=f)
        d.text((margin + (fw - tw) / 2, margin + pad * 2 + h - 6), caption, font=f, fill=INK)
    if angle:
        card = card.rotate(angle, resample=Image.BICUBIC, expand=True)
    base.paste(card, (int(xy[0] - (card.width - fw) / 2), int(xy[1] - (card.height - fh) / 2)), card)


def note_pill(base, xy, text, font, fg=WHITE, alpha=125, padx=22, pady=12, radius=18):
    """Сноска на полупрозрачной плашке — читается на светлом фоне."""
    d = ImageDraw.Draw(base, "RGBA")
    tw = d.textlength(text, font=font)
    bb = font.getbbox("Й")
    th = bb[3] - bb[1]
    box = [xy[0], xy[1], xy[0] + tw + padx * 2, xy[1] + th + pady * 2 + 4]
    d.rounded_rectangle(box, radius=radius, fill=(8, 14, 26, alpha))
    d.text((xy[0] + padx, xy[1] + pady), text, font=font, fill=fg)


def pill(draw, x, y, text, font, bg=WHITE, fg=DARK, padx=30, pady=16, radius=22):
    tw = draw.textlength(text, font=font)
    bb = font.getbbox("Й")
    th = bb[3] - bb[1]
    box = [x, y, x + tw + padx * 2, y + th + pady * 2 + 8]
    draw.rounded_rectangle(box, radius=radius, fill=bg)
    draw.text((x + padx, y + pady), text, font=font, fill=fg)
    return box[3]


def pill_shadowed(base, x, y, text, font, bg=WHITE, fg=INK, padx=30, pady=16, radius=24):
    d = ImageDraw.Draw(base)
    tw = d.textlength(text, font=font)
    bb = font.getbbox("Й")
    th = bb[3] - bb[1]
    box = [x, y, x + tw + padx * 2, y + th + pady * 2 + 8]
    drop_shadow(base, box, radius, blur=14, dy=8, alpha=110)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle(box, radius=radius, fill=bg)
    d.text((x + padx, y + pady), text, font=font, fill=fg)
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
    """Montserrat не содержит ★ — заменяем на *; режем обрывки «(Ex. ...» из фидов."""
    t = str(s or "").replace("★", "*").strip()
    low = t.lower()
    i = low.find("(ex")
    if i > 0 and ")" not in low[i:]:
        t = t[:i].rstrip(" -–—(")
    return t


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
def slide_cover(title, subtitle, meta_lines, photo, out_path, accent, seed=0, thumbs=None):
    img = load_image(photo)
    if is_hd(img):
        bg = cover(img, W, H)
        bg = ImageEnhance.Contrast(bg).enhance(1.03)
        bg = shade(bg, 95, 228)
        bg = vignette(bg, 110)
        bg = grain(bg, 5)
    else:
        bg, _ = backdrop("sunset", accent, seed, 1, blur=1.4,
                         stops=[(0.0, 120), (0.28, 82), (0.6, 66), (1.0, 205)])
        bg = ImageEnhance.Color(bg).enhance(1.05)
    d = ImageDraw.Draw(bg)
    y = 130
    f, size, lines = fit_lines(d, title.upper(), W - 120, 3, 118, 56)
    for ln in lines:
        d.text((60, y), ln, font=f, fill=WHITE)
        y += int(size * 1.04)
    y += 18
    scribble(bg, 56, y + 4, 170, accent, width=12, amp=3, phase=seed % 7)
    y += 44
    sub = subtitle.upper()
    ssize = 34
    while ssize > 22 and d.textlength(sub, font=F(ssize, 700)) > W - 230:
        ssize -= 2
    y = pill_shadowed(bg, 60, y, sub, F(ssize, 700), bg=WHITE, fg=INK) + 30
    d = ImageDraw.Draw(bg)
    for ln in meta_lines[:2]:
        dm = ImageDraw.Draw(bg, "RGBA")
        text_stars(dm, (63, y + 3), ln.upper(), F(30, 700), (6, 12, 22, 170))
        text_stars(dm, (60, y), ln.upper(), F(30, 700), accent)
        d = ImageDraw.Draw(bg)
        y += 44
    # два «полароида» с отелями — как фото, приклеенные рукой
    thumbs = [t for t in (thumbs or []) if t and t.get("photo")][:2]
    if thumbs and y < H - 560:
        slots = [(52, H - 494, 306, 212, -3.4), (410, H - 458, 306, 212, 3.0)]
        for t, (px, py, pw, ph, ang) in zip(thumbs, slots):
            cap = ("от " + money(t.get("price") or 0)) if t.get("price") else ""
            polaroid(bg, load_image(t["photo"]), (px, py), pw, ph, caption=cap, angle=ang)
        hand(bg, (784, H - 340), "цены\nна дату", 50, WHITE, angle=-5, alpha=235)
    else:
        hand_right(bg, W - 66, H - 262, "цены на дату подборки", 46, WHITE, angle=-4, alpha=230)
    d = ImageDraw.Draw(bg)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def hotel_card(base, h, box, accent):
    """Белая карточка отеля: фото слева, справа — звёзды, название, чипсы и цена-наклейка."""
    x0, y0, x1, y1 = [int(v) for v in box]
    drop_shadow(base, box, 34, blur=24, dy=16, alpha=125)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle(box, radius=34, fill=WHITE)
    ch = y1 - y0
    pad = 20
    ph = ch - pad * 2
    pw = min(470, int(ph * 1.22))
    img = load_image(h.get("photo_hd") or h.get("photo"))
    px0, py0 = x0 + pad, y0 + pad
    if img is not None:
        photo_card(base, img, (px0, py0, px0 + pw, py0 + ph), radius=24)
    else:
        ImageDraw.Draw(base).rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=24,
                                               fill=tuple(int(c * 0.4 + 30) for c in accent))
    tx = px0 + pw + 28
    tw = x1 - 28 - tx
    d = ImageDraw.Draw(base)
    y = y0 + 26
    if h.get("stars"):
        st = f"{h['stars']}★"
        stf = F(24, 800)
        sw = measure_stars(d, st, stf) + 30
        d.rounded_rectangle([tx, y, tx + sw, y + 42], radius=21, fill=accent)
        text_stars(d, (tx + 15, y + 7), st, stf, INK)
        y += 54
    name = norm(h.get("hotel") or "Отель").strip()
    f, size, lines = fit_lines(d, name, tw, 3, 40, 26)
    for ln in lines:
        d.text((tx, y), ln, font=f, fill=INK)
        y += int(size * 1.1)
    y += 14
    chips = [str(h.get("resort") or "").strip(),
             (f"{h['nights']} ночей" if h.get("nights") else ""),
             str(h.get("meal") or "").strip(),
             doi(h)]
    py = y1 - 28 - 106
    chips_row(d, tx, y, tw, [c for c in chips if c], F(23, 600), max_rows=2)
    # цена: маркер-подложка + крупная сумма, подпись под ней
    price = money(h.get("price") or 0)
    pf = F(50, 800)
    ptxt_w = d.textlength(price, font=pf)
    mark = Image.new("RGBA", (int(min(ptxt_w, tw - 20)) + 46, 26), (0, 0, 0, 0))
    ImageDraw.Draw(mark).rounded_rectangle([0, 0, mark.width, mark.height], radius=12,
                                           fill=accent + (225,))
    mark = mark.rotate(1.2, resample=Image.BICUBIC, expand=True)
    base.paste(mark, (tx - 14, py + 46), mark)
    d = ImageDraw.Draw(base)
    d.text((tx, py), price, font=pf, fill=INK)
    d.text((tx + 2, py + 74), note_short(h.get("price_note")), font=F(22, 600), fill=GREY)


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


def slide_hotels(group, part, parts, photo, out_path, accent, words="НА ДВОИХ", seed=0, idx=0):
    bg, d = backdrop("pool", accent, seed, idx, blur=1.3, stops=SCRIM_CARDS)
    country = (group.get("country") or "ТУР").upper()
    f, size, lines = fit_lines(d, country, W - 320, 1, 92, 48)
    d.text((60, 74), lines[0], font=f, fill=WHITE)
    scribble(bg, 58, 74 + int(size * 1.16), min(W - 420, int(d.textlength(lines[0], font=f)) + 20),
             accent, width=9, amp=3, phase=seed % 5)
    d = ImageDraw.Draw(bg)
    hotels = group.get("hotels") or []
    if hotels:
        mn = min(h.get("price") or 0 for h in hotels)
        pill_shadowed(bg, 60, 74 + int(size * 1.3), f"ОТ {money(mn)} · {words}",
                      F(32, 800), bg=accent, fg=INK, padx=26, pady=12, radius=22)
    d = ImageDraw.Draw(bg)
    if parts > 1:
        tag = f"{part}/{parts}"
        tw = d.textlength(tag, font=F(26, 800)) + 34
        drop_shadow(bg, (W - 60 - tw, 88, W - 60, 140), 26, blur=10, dy=5, alpha=100)
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle([W - 60 - tw, 88, W - 60, 140], radius=26, fill=accent)
        d.text((W - 60 - tw + 17, 98), tag, font=F(26, 800), fill=INK)
    hand_right(bg, W - 70, 152, "цены на двоих" if "ДВОИХ" in words else "цена на дату",
               44, WHITE, angle=-4, alpha=235)
    top = 250
    bottom_limit = H - 128
    n = len(hotels)
    gap = 22
    row_h = int((bottom_limit - top - gap * (n - 1)) / max(1, n))
    row_h = min(row_h, 620 if n == 1 else 470)
    y = top
    for h in hotels:
        hotel_card(bg, h, (44, y, W - 44, y + row_h), accent)
        y += row_h + gap
    d = ImageDraw.Draw(bg)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def slide_included(photo, out_path, accent, seed=0, idx=0):
    bg, d = backdrop("beach", accent, seed, idx,
                     blur=1.3, stops=SCRIM_SOFT)
    d.text((60, 88), "ЧТО ВХОДИТ", font=F(84, 800), fill=WHITE)
    d.text((60, 188), "В СТОИМОСТЬ ТУРА", font=F(84, 800), fill=accent)
    scribble(bg, 58, 292, 520, WHITE, width=8, amp=3, phase=seed % 9, alpha=200)
    hand(bg, (690, 96), "всё уже в цене", 50, WHITE, angle=-5, alpha=240)
    items = [
        (icon_plane, "ПЕРЕЛЁТ", "вылет из Москвы, туда-обратно"),
        (icon_hotel, "ОТЕЛЬ 3–5★", "питание по выбранному тарифу"),
        (icon_transfer, "ТРАНСФЕР", "аэропорт — отель — аэропорт"),
        (icon_shield, "СТРАХОВКА", "медицинская, на весь срок тура"),
    ]
    y = 344
    step = 196
    for i, (fn, head, sub) in enumerate(items):
        box = (50, y, W - 50, y + 164)
        drop_shadow(bg, box, 32, blur=22, dy=14, alpha=120)
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle(box, radius=32, fill=WHITE)
        cx, cy = 128, y + 82
        d.ellipse([78, y + 32, 178, y + 132], fill=accent)
        if fn is icon_plane:
            fn(d, cx, cy, 34, INK)
        elif fn is icon_transfer:
            fn(d, cx, cy, 32, INK, accent)
        elif fn is icon_hotel:
            fn(d, cx, cy, 34, INK, accent)
        else:
            fn(d, cx, cy, 34, INK, accent)
        text_stars(d, (210, y + 32), head, F(44, 800), INK)
        d.text((210, y + 98), sub, font=F(26, 500), fill=GREY)
        y += step
    note_pill(bg, (56, H - 196), "Багаж — по тарифу авиакомпании", F(28, 600))
    d = ImageDraw.Draw(bg)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def slide_prices(hotels, out_path, accent, words="НА ДВОИХ", seed=0, idx=0):
    bg, d = backdrop("beach", accent, seed, idx, blur=1.3, stops=SCRIM_SOFT)
    d.text((60, 88), "ЦЕНЫ", font=F(112, 800), fill=WHITE)
    scribble(bg, 58, 214, 230, accent, width=11, amp=3, phase=seed % 6)
    d = ImageDraw.Draw(bg)
    d.text((60, 232), f"{words} · ВЫЛЕТ ИЗ МОСКВЫ", font=F(34, 800), fill=accent)
    hand_right(bg, W - 70, 150, "на сегодня", 54, WHITE, angle=-6, alpha=235)
    d = ImageDraw.Draw(bg)
    rows = [h for h in hotels if h.get("price")]
    rows = sorted(rows, key=lambda h: h["price"])[:5]
    if not rows:
        bg.save(out_path, quality=94)
        return out_path
    mx = max(h["price"] for h in rows)
    area_top = 300
    area_bottom = H - 210
    gap = 20
    n = len(rows)
    card_h = int(max(150, min(205, (area_bottom - area_top - 74 - gap * (n - 1)) / n)))
    panel_h = 44 + n * card_h + (n - 1) * gap + 32
    top = area_top + max(0, (area_bottom - area_top - panel_h) // 2)
    panel = (44, top, W - 44, top + panel_h)
    drop_shadow(bg, panel, 36, blur=26, dy=16, alpha=135)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle(panel, radius=36, fill=WHITE)
    y = top + 44
    for i, h in enumerate(rows):
        img = load_image(h.get("photo_hd") or h.get("photo"))
        thumb_s = min(150, card_h - 40)
        tx0 = 76
        ty0 = y + (card_h - thumb_s) // 2
        if img is not None:
            bg.paste(rounded_photo(img, (thumb_s, thumb_s), radius=30), (tx0, ty0))
        else:
            d.ellipse([tx0, ty0, tx0 + thumb_s, ty0 + thumb_s],
                      fill=tuple(int(c * 0.4 + 30) for c in accent))
        d = ImageDraw.Draw(bg)
        nx = tx0 + thumb_s + 24
        right = W - 78
        price_txt = money(h["price"])
        pf = F(38, 800)
        pw = d.textlength(price_txt, font=pf)
        name = norm(h.get("hotel") or "Отель").strip()
        nf = F(29, 700)
        avail = right - nx - pw - 24
        if d.textlength(name, font=nf) > avail:
            while name and d.textlength(name + "…", font=nf) > avail:
                name = name[:-1]
            name = name.rstrip() + "…"
        d.text((nx, y + 12), name, font=nf, fill=INK)
        d.text((right - pw, y + 6), price_txt, font=pf, fill=INK)
        meta = " · ".join(x for x in (
            (f"{h['stars']}★" if h.get("stars") else ""), (h.get("resort") or ""),
            (h.get("meal") or ""), (f"{h['nights']} ноч." if h.get("nights") else "")) if x)
        if meta:
            text_stars(d, (nx + 2, y + 56), meta, F(22, 600), GREY)
        bar_h = 52
        bar_y1 = y + card_h - 12
        bar_y0 = bar_y1 - bar_h
        bar_x0, bar_x1 = nx, right
        bar_w = int((bar_x1 - bar_x0) * (h["price"] / mx))
        d.rounded_rectangle([bar_x0, bar_y0, bar_x1, bar_y1], radius=26, fill=LIGHT)
        col = accent if (i == 0 or h["price"] == rows[0]["price"]) else \
            tuple(int(c * 0.5 + 255 * 0.5) for c in accent)
        d.rounded_rectangle([bar_x0, bar_y0, bar_x0 + max(120, bar_w), bar_y1], radius=26, fill=col)
        tag = "самый выгодный" if h["price"] == rows[0]["price"] else ""
        if tag and bar_w > 260:
            d.text((bar_x0 + 24, bar_y0 + 14), tag, font=F(21, 700), fill=INK)
        elif bar_w > 140:
            d.text((bar_x0 + 24, bar_y0 + 14), note_short(h.get("price_note")),
                   font=F(21, 700), fill=INK)
        y += card_h + gap
    note_pill(bg, (56, H - 186), "Цены — на дату подборки, дальше могут вырасти", F(26, 600))
    d = ImageDraw.Draw(bg)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def slide_final(photo, bullets, cta, out_path, accent, seed=0, idx=0):
    bg, d = backdrop("sunset", accent, seed, idx,
                     blur=1.3, stops=SCRIM_SOFT)
    d.rounded_rectangle([60, 96, 230, 112], radius=8, fill=accent)
    d.text((60, 140), "ПОЧЕМУ", font=F(104, 800), fill=WHITE)
    d.text((60, 250), "БРОНИРОВАТЬ СЕЙЧАС", font=F(56, 800), fill=accent)
    scribble(bg, 58, 330, 560, accent, width=9, amp=3, phase=seed % 8)
    hand(bg, (620, 150), "мест всё меньше", 50, WHITE, angle=-6, alpha=235)
    d = ImageDraw.Draw(bg)
    top = 396
    row_h = 118
    bottom = min(H - 320, top + 44 + row_h * len(bullets))
    box = (50, top, W - 50, bottom)
    drop_shadow(bg, box, 36, blur=26, dy=16, alpha=135)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle(box, radius=36, fill=WHITE)
    y = top + 40
    for b in bullets:
        cx, cy = 100, y + 26
        d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=accent)
        d.line([(cx - 10, cy + 1), (cx - 2, cy + 9), (cx + 11, cy - 8)], fill=INK, width=5, joint="curve")
        for ln in wrap(b.upper(), F(31, 700), W - 320, d)[:2]:
            d.text((166, y), ln, font=F(31, 700), fill=INK)
            y += 38
        y = max(y, cy + 26) + 12
        y += row_h - 76
    cta = cta.upper()
    f2 = F(38, 800)
    tw = d.textlength(cta, font=f2)
    while tw > W - 240 and f2.size > 24:
        f2 = F(f2.size - 2, 800)
        tw = d.textlength(cta, font=f2)
    bw = min(W - 120, tw + 96)
    bx0 = (W - bw) // 2
    cy = H - 206
    drop_shadow(bg, (bx0, cy, bx0 + bw, cy + 92), 46, blur=18, dy=10, alpha=130)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle([bx0, cy, bx0 + bw, cy + 92], radius=46, fill=accent)
    d.text((bx0 + (bw - tw) / 2, cy + 24), cta, font=f2, fill=INK)
    footer_strip(d, accent)
    bg.save(out_path, quality=94)
    return out_path


def _hotel_slides(groups, accent):
    """Отели по странам: [(country, [h1, h2, h3], part, parts, group_photo)]."""
    out = []
    for g in groups:
        hotels = [h for h in (g.get("hotels") or []) if h]
        if not hotels:
            continue
        chunks = [hotels[i:i + 3] for i in range(0, len(hotels), 3)]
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
    seed = _crc(title, subtitle, ",".join(g.get("country") or "" for g in groups))
    meta_lines = ["ТУРЫ 3–5★", "ОТЕЛИ, КОТОРЫЕ СТОИТ ЗАБРАТЬ СЕЙЧАС"]
    thumbs = []
    for g in groups:
        hs_g = sorted([h for h in (g.get("hotels") or []) if h and (h.get("photo") or h.get("photo_hd"))],
                      key=lambda h: h.get("price") or 0)
        if hs_g:
            t = hs_g[0]
            thumbs.append({"photo": t.get("photo_hd") or t.get("photo"), "price": t.get("price") or 0})
        if len(thumbs) >= 2:
            break
    p = os.path.join(out_dir, "slide1.jpg")
    paths.append(slide_cover(title, subtitle, meta_lines, cover_photo, p, accent, seed, thumbs))

    words = price_words(groups)
    hs = _hotel_slides(groups, accent)
    for i, (country, hotels, part, parts, gphoto) in enumerate(hs):
        g = {"country": country, "hotels": hotels}
        p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
        paths.append(slide_hotels(g, part, parts, gphoto or cover_photo, p, accent, words,
                                  seed, i + 1))

    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_included(cover_photo if best_hd else "", p, accent, seed, 1))

    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_prices(all_hotels, p, accent, words, seed, 2))

    bullets = [
        "Цены растут ближе к дате вылета",
        "Лучшие отели разбирают первыми",
        "Бронь сейчас = фиксация цены",
    ]
    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_final(cover_photo, bullets, cta or "Пиши «хочу» в личку", p, accent, seed, 2))
    return paths


# ── информационные карусели (Стамбул, новости туризма и т.п.) ─────────────────

def _foot_strip(draw, accent, text):
    """Нижняя плашка с произвольным текстом (для инфо-каруселей)."""
    y = H - 98
    draw.rounded_rectangle([46, y, W - 46, y + 62], radius=20, fill=accent)
    size = 26
    while draw.textlength(text, font=F(size, 800)) > W - 140 and size > 17:
        size -= 1
    f = F(size, 800)
    draw.text(((W - draw.textlength(text, font=f)) / 2, y + 30 - size * 0.68), text, font=f, fill=INK)


def _note_callout(bg, note, accent, right=False, y=None):
    """Плашка-подсказка: жёлтая/розовая полоса с советом-триггером, слева или справа."""
    d = ImageDraw.Draw(bg)
    size = 31
    text = note
    while size > 23 and d.textlength(text, font=F(size, 700)) > W - 220:
        size -= 2
    f = F(size, 700)
    while d.textlength(text, font=f) > W - 220 and len(text) > 12:
        text = text[:-2].rstrip() + "…"
    tw = d.textlength(text, font=f)
    bb = f.getbbox("Й")
    th = bb[3] - bb[1]
    pw = tw + 76
    x0 = (W - 60 - pw) if right else 60
    y0 = H - 196 if y is None else y
    box = (x0, y0, x0 + pw, y0 + th + 42)
    drop_shadow(bg, box, 24, blur=12, dy=8, alpha=120)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle(box, radius=24, fill=accent)
    # кружок со стрелкой влево-вправо — плашка читается как «подсказка»
    cx, cy = x0 + 38, y0 + 21 + th / 2 + 2
    d.ellipse([cx - 15, cy - 15, cx + 15, cy + 15], fill=INK)
    d.line([(cx - 6, cy), (cx + 6, cy)], fill=accent, width=4)
    d.line([(cx + 1, cy - 6), (cx + 7, cy)], fill=accent, width=4)
    d.line([(cx + 1, cy + 6), (cx + 7, cy)], fill=accent, width=4)
    d.text((x0 + 62, y0 + 19), text, font=f, fill=INK)


def slide_info_cover(title, subtitle, kicker, out_path, accent, seed=0, mood="sunset",
                     bg_path=None):
    bg, d = backdrop(mood, accent, seed, 1, blur=1.4, bg_path=bg_path,
                     stops=[(0.0, 126), (0.3, 88), (0.62, 70), (1.0, 206)])
    y = 150
    if kicker:
        d.rounded_rectangle([60, y, 60 + max(120, int(d.textlength(kicker.upper(), font=F(30, 800))) + 44), y + 54],
                            radius=18, fill=accent)
        d.text((82, y + 12), kicker.upper(), font=F(30, 800), fill=INK)
        y += 84
    f, size, lines = fit_lines(d, title.upper(), W - 120, 3, 124, 58)
    for ln in lines:
        d.text((63, y + 4), ln, font=f, fill=(6, 12, 22, 140))
        d.text((60, y), ln, font=f, fill=WHITE)
        y += int(size * 1.04)
    y += 14
    scribble(bg, 56, y + 4, min(W - 300, 190 + size), accent, width=12, amp=3, phase=seed % 7)
    y += 50
    d = ImageDraw.Draw(bg)
    sub = (subtitle or "").upper()
    if sub:
        ssize = 38
        while ssize > 24:
            sf = F(ssize, 700)
            sub_lines = wrap(sub, sf, W - 240, d)
            if len(sub_lines) <= 2 and all(d.textlength(l, font=sf) <= W - 240 for l in sub_lines):
                break
            ssize -= 2
        sf = F(ssize, 700)
        sub_lines = wrap(sub, sf, W - 240, d)[:2]
        bw = max(d.textlength(l, font=sf) for l in sub_lines) + 60
        bh = int(ssize * 1.34) * len(sub_lines) + 36
        box = (60, y, 60 + bw, y + bh)
        drop_shadow(bg, box, 26, blur=14, dy=8, alpha=115)
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle(box, radius=26, fill=WHITE)
        ty = y + 17
        for l in sub_lines:
            d.text((90, ty), l, font=sf, fill=INK)
            ty += int(ssize * 1.34)
        y += bh + 18
    hand_right(bg, W - 76, H - 268, "сохрани, чтобы не потерять", 44, WHITE, angle=-3, alpha=236)
    d = ImageDraw.Draw(bg)
    _foot_strip(d, accent, "ЛИСТАЙ →")
    bg.save(out_path, quality=95)
    return out_path


def slide_info(slide, out_path, accent, seed=0, idx=0, part=1, parts=1, mood="beach",
               bg_path=None):
    """Слайд-список: заголовок + белая карточка с пунктами 1, 2, 3…
    Сторона заголовка, счётчик и плашка-подсказка чередуются от слайда к слайду."""
    head = norm(slide.get("head") or "ГЛАВНОЕ").upper()
    items = [norm(x) for x in (slide.get("items") or []) if str(x or "").strip()][:5]
    note = norm(slide.get("note") or "")
    right = (idx % 2 == 0)
    bg, d = backdrop(mood, accent, seed, idx, blur=1.2, stops=SCRIM_CARDS, bg_path=bg_path)
    f, size, lines = fit_lines(d, head, W - 340, 2, 86, 48)
    y = 84
    for ln in lines:
        tw = d.textlength(ln, font=f)
        x = (W - 60 - tw) if right else 60
        d.text((x + 3, y + 4), ln, font=f, fill=(6, 12, 22, 140))
        d.text((x, y), ln, font=f, fill=WHITE)
        y += int(size * 1.08)
    lw = int(d.textlength(lines[-1], font=f))
    sx = (W - 60 - lw) if right else 58
    scribble(bg, sx, y + 2, min(W - 300, lw + 22), accent, width=9, amp=3, phase=seed % 5)
    d = ImageDraw.Draw(bg)
    if parts > 1:
        tag = f"{part}/{parts}"
        tw = d.textlength(tag, font=F(26, 800)) + 34
        bx = 60 if right else (W - 60 - tw)
        drop_shadow(bg, (bx, 88, bx + tw, 140), 26, blur=10, dy=5, alpha=100)
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle([bx, 88, bx + tw, 140], radius=26, fill=accent)
        d.text((bx + 17, 98), tag, font=F(26, 800), fill=INK)
    top = y + 40
    bottom_limit = H - (242 if note else 150)
    if not items:
        bg.save(out_path, quality=95)
        return out_path
    # подбираем размер шрифта так, чтобы всё влезло в карточку
    tsize = 36
    while True:
        tf = F(tsize, 600)
        wrapped = [wrap(it, tf, W - 320, d) for it in items]
        total = sum(len(w) * int(tsize * 1.32) + 26 for w in wrapped) + 30
        if top + total <= bottom_limit or tsize <= 24:
            break
        tsize -= 2
    card_h = min(total + 24, bottom_limit - top)
    # карточка по центру свободной зоны — слайд не выглядит пустым
    free = bottom_limit - top - card_h
    card_top = top + max(0, free // 2)
    card = (44, card_top, W - 44, min(bottom_limit, card_top + card_h))
    drop_shadow(bg, card, 34, blur=24, dy=14, alpha=130)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle(card, radius=34, fill=WHITE)
    cy = card_top + 42
    for i, lines_i in enumerate(wrapped):
        r = 24
        cx = 100
        d.ellipse([cx - r, cy - r + 4, cx + r, cy + r + 4], fill=accent)
        nf = F(30, 800)
        nw = d.textlength(str(i + 1), font=nf)
        d.text((cx - nw / 2, cy - 18), str(i + 1), font=nf, fill=INK)
        ty = cy - 22
        for ln in lines_i:
            d.text((150, ty), ln, font=tf, fill=INK)
            ty += int(tsize * 1.32)
        cy += len(lines_i) * int(tsize * 1.32) + 26
    if note:
        _note_callout(bg, note, accent, right=not right)
    d = ImageDraw.Draw(bg)
    _foot_strip(d, accent, "СОХРАНИ → ПОКАЖИ В ЛИЧКУ")
    bg.save(out_path, quality=95)
    return out_path


def slide_info_cta(head, bullets, cta, out_path, accent, seed=0, idx=0, mood="sunset",
                   bg_path=None):
    bg, d = backdrop(mood, accent, seed, idx, blur=1.4, stops=SCRIM_SOFT, bg_path=bg_path)
    d.rounded_rectangle([60, 96, 230, 112], radius=8, fill=accent)
    f, size, lines = fit_lines(d, head.upper(), W - 120, 2, 96, 54)
    y = 140
    for ln in lines:
        d.text((63, y + 4), ln, font=f, fill=(6, 12, 22, 140))
        d.text((60, y), ln, font=f, fill=WHITE)
        y += int(size * 1.06)
    scribble(bg, 58, y + 4, 460, accent, width=9, amp=3, phase=seed % 8)
    d = ImageDraw.Draw(bg)
    bullets = [norm(b) for b in bullets if str(b or "").strip()][:4]
    top = y + 60
    row_h = 112
    rows = [wrap(b, F(32, 700), W - 320, d)[:2] for b in bullets] or [["Напиши в личку"]]
    bottom = min(H - 330, top + 46 + row_h * len(rows))
    box = (50, top, W - 50, bottom)
    drop_shadow(bg, box, 36, blur=26, dy=16, alpha=135)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle(box, radius=36, fill=WHITE)
    cy = top + 58
    for ls in rows:
        d.ellipse([78, cy - 24, 122, cy + 20], fill=accent)
        d.line([(88, cy - 2), (96, cy + 6), (109, cy - 11)], fill=INK, width=5, joint="curve")
        ty = cy - 24
        for ln in ls:
            d.text((150, ty), ln, font=F(32, 700), fill=INK)
            ty += 40
        cy += row_h
    # призыв: большая кнопка + подпись «напиши в личку»
    cta_up = cta.upper()
    f2 = F(40, 800)
    tw = d.textlength(cta_up, font=f2)
    while tw > W - 200 and f2.size > 26:
        f2 = F(f2.size - 2, 800)
        tw = d.textlength(cta_up, font=f2)
    bw = min(W - 120, tw + 100)
    bx0 = (W - bw) // 2
    cy = H - 236
    drop_shadow(bg, (bx0, cy, bx0 + bw, cy + 96), 48, blur=18, dy=10, alpha=135)
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle([bx0, cy, bx0 + bw, cy + 96], radius=48, fill=accent)
    d.text((bx0 + (bw - tw) / 2, cy + 25), cta_up, font=f2, fill=INK)
    _foot_strip(d, accent, "СОХРАНИ → ПРИГОДИТСЯ")
    bg.save(out_path, quality=95)
    return out_path


def render_info_carousel(title, subtitle, slides, out_dir, palette="yellow",
                         kicker="", cta="Пиши в личку", cta_head=None,
                         cta_bullets=None, moods=None, shift=0):
    """Инфо-карусель без отелей: обложка → слайды-списки → призыв.
    shift — сдвиг подбора фонов (кнопка «Другие картинки»)."""
    os.makedirs(out_dir, exist_ok=True)
    accent = ACCENTS.get(palette, ACCENTS["yellow"])
    seed = _crc(title, subtitle, "info") + shift * 11
    paths = []
    used = set()
    # для каждого слайда свой фон — фото не повторяются внутри одной карусели
    cover_bg = choose_bg("sunset", seed, 0, used)
    if cover_bg:
        used.add(cover_bg)
    p = os.path.join(out_dir, "slide1.jpg")
    paths.append(slide_info_cover(title, subtitle, kicker, p, accent, seed, mood="sunset",
                                  bg_path=cover_bg or None))
    for i, s in enumerate(slides):
        mood = (moods or ["beach", "pool"])[i % len(moods or ["beach", "pool"])]
        bg_path = choose_bg(mood, seed, i + 1, used)
        if bg_path:
            used.add(bg_path)
        p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
        paths.append(slide_info(s, p, accent, seed, i + 1, i + 1, len(slides), mood=mood,
                                bg_path=bg_path or None))
    cta_bg = choose_bg("sunset", seed, 2, used)
    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_info_cta(cta_head or "ЗАБИРАЙ В КОПИЛКУ",
                                cta_bullets or ["Напиши в личку — подберу тур",
                                                "Сравню отели и цены под тебя",
                                                "Пришлю варианты на выбор"],
                                cta, p, accent, seed, 2, bg_path=cta_bg or None))
    return paths
