import os, io, re, urllib.request, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1350
BASE = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = os.path.join(BASE, "assets", "fonts", "Montserrat.ttf")
ACCENTS = {"yellow": (255, 208, 62), "pink": (255, 134, 178)}
DARK = (20, 26, 36)
WHITE = (255, 255, 255)
INCLUDED = "ПЕРЕЛЁТ + ОТЕЛЬ + ТРАНСФЕР + СТРАХОВКА"


def F(size, weight=700):
    ft = ImageFont.truetype(FONT_BOLD, size)
    try:
        ft.set_variation_by_axes([weight])
    except Exception:
        pass
    return ft


def load_photo(url, w=W, h=H):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(req, timeout=15).read()
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        img = Image.new("RGB", (w, h), (30, 60, 95))
    return cover(img, w, h)


def cover(img, w, h):
    iw, ih = img.size
    sc = max(w / iw, h / ih)
    img = img.resize((max(1, int(iw * sc)), max(1, int(ih * sc))), Image.LANCZOS)
    iw, ih = img.size
    left, top = (iw - w) // 2, (ih - h) // 2
    return img.crop((left, top, left + w, top + h))


def shade(img, top=90, bottom=200):
    ov = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(ov)
    for y in range(H):
        a = int(top + (bottom - top) * (y / H))
        d.line([(0, y), (W, y)], fill=a)
    dark = Image.new("RGB", (W, H), (8, 12, 20))
    return Image.composite(dark, img, ov)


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


def draw_lines(draw, lines, x, y, font, fill, lh):
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill)
        y += lh
    return y


def pill(draw, x, y, text, font, bg=WHITE, fg=DARK, padx=34, pady=18, radius=26):
    tw = draw.textlength(text, font=font)
    bb = font.getbbox("Й")
    th = bb[3] - bb[1]
    box = [x, y, x + tw + padx * 2, y + th + pady * 2 + 8]
    draw.rounded_rectangle(box, radius=radius, fill=bg)
    draw.text((x + padx, y + pady), text, font=font, fill=fg)
    return box[3]


def fit_title(draw, text, max_w, start=112, min_size=58, weight=800, max_lines=3):
    size = start
    while size > min_size:
        f = F(size, weight)
        lines = wrap(text, f, max_w, draw)
        if len(lines) <= max_lines and all(draw.textlength(ln, font=f) <= max_w for ln in lines):
            return f, size
        size -= 4
    return F(min_size, weight), min_size
def slide_cover(title, subtitle, meta_lines, photo, out_path, accent):
    img = load_photo(photo)
    img = shade(img, 110, 215)
    d = ImageDraw.Draw(img)
    y = 150
    f, size = fit_title(d, title.upper(), W - 120)
    lines = wrap(title.upper(), f, W - 120, d)
    y = draw_lines(d, lines, 60, y, f, WHITE, int(size * 1.06))
    y += 30
    sub_txt = subtitle.upper()
    sub_size = 38
    while sub_size > 24 and d.textlength(sub_txt, font=F(sub_size, 700)) > W - 190:
        sub_size -= 2
    y = pill(d, 60, y, sub_txt, F(sub_size, 700), bg=WHITE, fg=DARK) + 34
    for ln in meta_lines:
        d.text((60, y), ln.upper(), font=F(32, 600), fill=accent)
        y += 46
    img.save(out_path, quality=92)
    return out_path


def slide_country(group, idx, out_path, accent):
    photo = group.get("photo") or ""
    img = load_photo(photo)
    img = img.filter(ImageFilter.GaussianBlur(2))
    img = shade(img, 150, 210)
    d = ImageDraw.Draw(img)
    country = (group.get("country") or "ТУРЦИЯ").upper()
    f, size = fit_title(d, country, W - 120, start=104, min_size=64)
    d.text((60, 110), country, font=f, fill=WHITE)
    hotels = (group.get("hotels") or [])[:2]
    if hotels:
        mn = min(h["price"] for h in hotels)
        d.text((60, 110 + size + 22), f"ОТ {mn:,} ₽ НА ДВОИХ".replace(",", " "),
               font=F(38, 700), fill=accent)
    top = 340
    if not hotels:
        img.save(out_path, quality=92)
        return out_path
    row_h = 168
    panel_bottom = top + 30 + row_h * len(hotels) + 92
    panel_bottom = min(H - 70, panel_bottom)
    d.rounded_rectangle([50, top, W - 50, panel_bottom], radius=34, fill=WHITE)
    y = top + 36
    for n, h in enumerate(hotels):
        x0, x1 = 92, W - 92
        star = (h.get("stars") or "") and f"{h.get('stars')}* " or ""
        name = f"{star}{h.get('hotel', '')}".strip()
        nf = F(36, 800)
        nl = wrap(name, nf, 620, d)[:2]
        yy = y
        for ln in nl:
            d.text((x0, yy), ln, font=nf, fill=DARK)
            yy += 42
        sub = []
        if h.get("nights"):
            sub.append(f"{h['nights']} ноч.")
        if h.get("meal"):
            sub.append(str(h["meal"]))
        if h.get("date_from"):
            sub.append(str(h["date_from"]))
        if h.get("resort"):
            sub.append(str(h["resort"]))
        d.text((x0, yy + 6), " · ".join(sub)[:64], font=F(25, 500), fill=(95, 102, 115))
        price = f"{h['price']:,} ₽".replace(",", " ")
        pf = F(38, 800)
        pw = d.textlength(price, font=pf)
        d.text((x1 - pw, y + 2), price, font=pf, fill=DARK)
        d.text((x1 - pw, y + 48), "на двоих", font=F(22, 500), fill=(110, 116, 128))
        if h.get("family_note"):
            d.text((x1 - d.textlength(h["family_note"], font=F(22, 600)), yy + 44), h["family_note"],
                   font=F(22, 600), fill=accent_dark(accent))
        if n < len(hotels) - 1:
            d.line([(x0, y + row_h - 26), (x1, y + row_h - 26)], fill=(232, 235, 240), width=2)
        y += row_h
    # accent strip "что включено"
    strip_y = panel_bottom - 74
    d.rounded_rectangle([50, strip_y, W - 50, strip_y + 62], radius=22, fill=accent)
    txt = "ВКЛЮЧЕНО: " + INCLUDED
    d.text(((W - d.textlength(txt, font=F(25, 800))) / 2, strip_y + 15), txt, font=F(25, 800), fill=DARK)
    img.save(out_path, quality=92)
    return out_path


def accent_dark(accent):
    return tuple(max(0, c - 90) for c in accent)
def slide_final(photo, bullets, cta, out_path, accent):
    img = load_photo(photo)
    img = img.filter(ImageFilter.GaussianBlur(2))
    img = shade(img, 160, 215)
    d = ImageDraw.Draw(img)
    f = F(128, 800)
    d.text((60, 120), "ВЫВОД", font=f, fill=WHITE)
    d.text((60, 262), "ПОЧЕМУ БРОНИРОВАТЬ СЕЙЧАС", font=F(46, 800), fill=accent)
    top = 380
    row_h = 112
    bottom = min(H - 250, top + 44 + row_h * len(bullets))
    d.rounded_rectangle([50, top, W - 50, bottom], radius=34, fill=WHITE)
    y = top + 44
    for b in bullets:
        cx, cy = 86, y + 30
        d.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], fill=accent)
        d.line([(cx - 9, cy + 1), (cx - 2, cy + 9), (cx + 11, cy - 8)], fill=DARK, width=5, joint="curve")
        lines = wrap(b.upper(), F(32, 700), W - 300, d)[:2]
        yy = y
        for ln in lines:
            d.text((154, yy), ln, font=F(32, 700), fill=DARK)
            yy += 40
        y += row_h
    cy = H - 170
    f2 = F(40, 800)
    tw = d.textlength(cta.upper(), font=f2)
    d.rounded_rectangle([60, cy, 60 + tw + 70, cy + 86], radius=43, fill=accent)
    d.text((95, cy + 20), cta.upper(), font=f2, fill=DARK)
    img.save(out_path, quality=92)
    return out_path


def render_carousel(title, subtitle, groups, out_dir, palette="yellow", cta=None):
    os.makedirs(out_dir, exist_ok=True)
    accent = ACCENTS.get(palette, ACCENTS["yellow"])
    paths = []
    first_photo = ""
    for g in groups:
        if g.get("photo"):
            first_photo = g["photo"]
            break
    meta_lines = ["ТУРЫ 3–5*", "ВКЛЮЧЕНО: ПЕРЕЛЁТ, ОТЕЛЬ, ТРАНСФЕР, СТРАХОВКА"]
    p = os.path.join(out_dir, "slide1.jpg")
    paths.append(slide_cover(title, subtitle, meta_lines, first_photo, p, accent))
    for i, g in enumerate(groups[:4], 2):
        p = os.path.join(out_dir, f"slide{i}.jpg")
        g = dict(g)
        if not g.get("photo"):
            g["photo"] = first_photo
        paths.append(slide_country(g, i, p, accent))
    bullets = [
        "Цены растут ближе к дате вылета",
        "Лучшие отели разбирают первыми",
        "Бронь сейчас = фиксация цены",
    ]
    p = os.path.join(out_dir, f"slide{len(paths) + 1}.jpg")
    paths.append(slide_final(first_photo, bullets, cta or "Пиши «хочу» в личку — подберу тур", p, accent))
    return paths
