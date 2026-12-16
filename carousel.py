"""Генератор карточек-карусели для Instagram в стиле Алины."""
import io
import os
import textwrap
import urllib.request

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1350
DIR = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(DIR, "assets", "fonts")


def _font(name, size, weight=None):
    path = os.path.join(FONTS, name)
    if not os.path.exists(path):
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    f = ImageFont.truetype(path, size)
    if weight is not None:
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    return f


def sans(size, weight=500):
    return _font("Montserrat.ttf", size, weight)


def hand(size, weight=700):
    return _font("Caveat.ttf", size, weight)


def script(size):
    return _font("Pacifico.ttf", size)


def load_image(url, timeout=20):
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            img = Image.open(io.BytesIO(r.read()))
            return img.convert("RGB")
    except Exception:
        return None


def cover(img, w=W, h=H):
    if img is None:
        return None
    iw, ih = img.size
    k = max(w / iw, h / ih)
    img = img.resize((int(iw * k + 0.5), int(ih * k + 0.5)), Image.LANCZOS)
    x = (img.width - w) // 2
    y = (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def darken(img, top=0.35, bottom=0.75):
    w, h = img.size
    grad = Image.new("L", (1, h))
    px = grad.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = int(255 * (top + (bottom - top) * t))
    grad = grad.resize((w, h))
    black = Image.new("RGB", (w, h), (10, 16, 26))
    return Image.composite(black, img, grad)


def rounded_panel(img, box, radius=44, color=(255, 255, 255), alpha=245):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box, radius=radius, fill=color + (alpha,))
    img.paste(Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB"), (0, 0))


def center_text(d, y, text, font, fill, width=W, stroke=0, stroke_fill=None):
    bbox = d.textbbox((0, 0), text, font=font, stroke_width=stroke)
    x = (width - (bbox[2] - bbox[0])) // 2 - bbox[0]
    d.text((x, y), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    return bbox[3] - bbox[1]


def wrap(text, font, max_width, draw):
    words = str(text).split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def cover_slide(title, subtitle, photo, out_path, label="ПОДБОРКА ТУРОВ · ВЫЛЕТ ИЗ МОСКВЫ"):
    img = cover(load_image(photo)) if photo else None
    if img is None:
        img = Image.new("RGB", (W, H), (24, 48, 74))
    img = darken(img, 0.25, 0.8)
    d = ImageDraw.Draw(img)
    d.text((60, 70), label, font=sans(26, 600), fill=(255, 255, 255))
    y = 420
    for line in wrap(title, script(118), W - 140, d)[:4]:
        hgt = center_text(d, y, line, script(118), (255, 255, 255), stroke=2,
                          stroke_fill=(10, 25, 40))
        y += hgt + 36
    if subtitle:
        y += 30
        for line in wrap(subtitle, sans(34, 500), W - 180, d)[:3]:
            hgt = center_text(d, y, line, sans(34, 500), (240, 246, 252))
            y += hgt + 20
    d.text((60, H - 90), "цены за двоих · отели 3–5*", font=sans(28, 500),
           fill=(230, 238, 246))
    img.save(out_path, "JPEG", quality=92)
    return out_path
COUNTRY_SUB = {
    "Турция": "море, всё включено и перелёт 3–4 часа",
    "Египет": "тёплое море и подводный мир зимой",
    "ОАЭ": "солнце и лучшее время для поездки",
    "Вьетнам": "долгий сезон и экзотика без визы",
    "Таиланд": "зимой — идеальная погода",
    "Шри-Ланка": "океан, чай и слоны",
    "Китай": "Хайнань: море и восточный колорит",
    "Мальдивы": "виллы над водой и бирюза",
    "Сейшелы": "уединённые пляжи и гранитные скалы",
    "Гоа": "йога, океан и ярмарки",
    "Маврикий": "лагуны и романтические закаты",
}


def fmt_price(p):
    return f"{int(p):,}".replace(",", " ") + " ₽"


def country_slide(country, hotels, photo, out_path, subtitle=None, budget=None, dates_txt=""):
    img = cover(load_image(photo)) if photo else None
    if img is None:
        img = Image.new("RGB", (W, H), (30, 64, 92))
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    img = darken(img, 0.15, 0.55)
    n = max(1, len(hotels[:4]))
    panel_top = 296
    row_h = min(190, (H - 70 - panel_top - 60) // n)
    panel_bottom = min(H - 60, panel_top + n * row_h + 56)
    rounded_panel(img, (44, panel_top, W - 44, panel_bottom), radius=46,
                  color=(255, 255, 255), alpha=250)
    d = ImageDraw.Draw(img)
    d.text((80, 84), country, font=hand(132, 700), fill=(255, 255, 255), stroke_width=2,
           stroke_fill=(12, 28, 46))
    sub = subtitle or COUNTRY_SUB.get(country, "вылет из Москвы")
    if dates_txt:
        sub = f"{sub} · {dates_txt}"
    d.text((84, 232), sub[:70], font=sans(28, 500), fill=(240, 246, 252))
    y = panel_top + 40
    if budget:
        d.text((96, y), budget, font=sans(26, 600), fill=(232, 122, 38))
        y += 46
    for i, o in enumerate(hotels[:4]):
        top = y + i * row_h
        if i:
            d.line((96, top - 16, W - 96, top - 16), fill=(228, 233, 240), width=2)
        name = f"{o.get('stars') or ''}{'* ' if o.get('stars') else ''}{o.get('hotel') or 'Отель'}"
        lines = wrap(name, sans(36, 700), W - 96 - 96 - 300, d)[:2]
        d.text((96, top), lines[0], font=sans(36, 700), fill=(20, 34, 52))
        yy = top + 44
        if len(lines) > 1:
            d.text((96, yy), lines[1], font=sans(36, 700), fill=(20, 34, 52))
            yy += 44
        sub_bits = []
        if o.get("resort"):
            sub_bits.append(o["resort"])
        if o.get("nights"):
            sub_bits.append(f"{o['nights']} ноч.")
        if o.get("meal"):
            sub_bits.append(o["meal"])
        if o.get("date_from"):
            sub_bits.append(f"выезд {o['date_from']}")
        d.text((96, yy), " · ".join(sub_bits)[:58], font=sans(25, 500), fill=(104, 116, 132))
        price_txt = fmt_price(o.get("price") or 0)
        pw = d.textlength(price_txt, font=sans(40, 700))
        d.text((W - 96 - pw, top), price_txt, font=sans(40, 700), fill=(232, 122, 38))
        pw2 = d.textlength("на двоих", font=sans(24, 500))
        d.text((W - 96 - pw2, top + 46), "на двоих", font=sans(24, 500), fill=(104, 116, 132))
        if o.get("family_note"):
            d.text((96, yy + 36), o["family_note"], font=sans(25, 600), fill=(38, 140, 90))
    img.save(out_path, "JPEG", quality=92)
    return out_path


def final_slide(out_path, bullets=None, cta="Пиши «хочу» в личку",
                contacts="Telegram · WhatsApp · +7", title="Почему бронировать сейчас?"):
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 30), fill=(232, 122, 38))
    ty = 130
    for line in wrap(title, hand(104, 700), W - 140, d)[:2]:
        d.text((70, ty), line, font=hand(104, 700), fill=(20, 34, 52))
        ty += 110
    bullets = bullets or [
        "Цены растут ближе к вылету — сейчас дешевле",
        "Лучшие отели разбирают первыми",
        "Бронь сейчас — оплата частями",
        "Подберу и забронирую бесплатно",
    ]
    y = max(380, ty + 30)
    for b in bullets:
        d.ellipse((70, y, 118, y + 48), fill=(38, 160, 100))
        d.line((84, y + 24, 94, y + 35), fill=(255, 255, 255), width=6)
        d.line((94, y + 35, 106, y + 13), fill=(255, 255, 255), width=6)
        for line in wrap(b, sans(36, 600), W - 230, d)[:2]:
            d.text((140, y), line, font=sans(36, 600), fill=(20, 34, 52))
            y += 46
        y += 58
    d.rounded_rectangle((70, H - 330, W - 70, H - 190), radius=70, fill=(20, 34, 52))
    cw = d.textlength(cta, font=sans(44, 700))
    d.text(((W - cw) / 2, H - 288), cta, font=sans(44, 700), fill=(255, 255, 255))
    cw2 = d.textlength(contacts, font=sans(28, 500))
    d.text(((W - cw2) / 2, H - 140), contacts, font=sans(28, 500), fill=(104, 116, 132))
    img.save(out_path, "JPEG", quality=92)
    return out_path

def render_carousel(title, subtitle, groups, out_dir, contacts=None, bullets=None):
    """groups: [{"country": ..., "photo": url, "hotels": [offer,...], "dates_txt": ...}]"""
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    cover_photo = ""
    for g in groups:
        if g.get("photo"):
            cover_photo = g["photo"]
            break
    if not cover_photo:
        for g in groups:
            for h in g.get("hotels") or []:
                if h.get("photo"):
                    cover_photo = h["photo"]
                    break
            if cover_photo:
                break
    p = os.path.join(out_dir, "slide1.jpg")
    cover_slide(title, subtitle, cover_photo, p)
    paths.append(p)
    for i, g in enumerate(groups[:4], 2):
        photo = g.get("photo")
        if not photo:
            for h in g.get("hotels") or []:
                if h.get("photo"):
                    photo = h["photo"]
                    break
        hotels = []
        for h in (g.get("hotels") or [])[:3]:
            item = dict(h)
            if h.get("price"):
                item["family_note"] = f"семье 2+1 ≈ {fmt_price(h['price'] * 1.25)}"
            hotels.append(item)
        p = os.path.join(out_dir, f"slide{i}.jpg")
        country_slide(g.get("country") or "Турция", hotels, photo, p,
                      dates_txt=g.get("dates_txt") or "")
        paths.append(p)
    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    final_slide(p, bullets=bullets, contacts=contacts or "Telegram · @Bazahotelsbot")
    paths.append(p)
    return paths
