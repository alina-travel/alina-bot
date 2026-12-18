import io
import os
import subprocess
import urllib.request

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageFilter

BASE = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = os.path.join(BASE, "assets", "fonts", "Montserrat.ttf")
ACCENTS = {"yellow": (255, 209, 62), "pink": (255, 138, 181)}
DARK = (18, 24, 34)
WHITE = (255, 255, 255)
W, H = 720, 1280
FPS = 20


def F(size, weight=700):
    f = ImageFont.truetype(FONT_BOLD, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def wrap(text, font, max_w, draw):
    words = str(text).split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fetch_photo(url, timeout=12):
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            img = Image.open(io.BytesIO(r.read())).convert("RGB")
        if "level.travel" in url:  # логотип в левом нижнем углу — подрезаем
            img = img.crop((0, 0, img.width, int(img.height * 0.9)))
        return img
    except Exception:
        return None


def cover(img, size=(W, H)):
    tw, th = size
    w, h = img.size
    small = w < 700
    k = max(tw / w, th / h)
    img = img.resize((max(tw, int(w * k + 0.5)), max(th, int(h * k + 0.5))), Image.LANCZOS)
    w, h = img.size
    left, top = (w - tw) // 2, (h - th) // 2
    out = img.crop((left, top, left + tw, top + th))
    if small:
        out = out.filter(ImageFilter.GaussianBlur(1.1))
    return out


def darken(img, alpha=150):
    ov = Image.new("RGBA", img.size, (10, 14, 22, alpha))
    return Image.alpha_composite(img.convert("RGBA"), ov)

def _pill(d, x, y, text, font, accent, pad_x=24, pad_y=14):
    tw = d.textlength(text, font=font)
    box = [x, y, x + tw + pad_x * 2, y + font.size + pad_y * 2]
    d.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=WHITE)
    d.text((x + pad_x, y + pad_y - 2), text, font=font, fill=DARK)
    return box[3]


def overlay_cover(title, subtitle, accent, date_txt="", price=0):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle([0, 0, W, H], fill=(8, 12, 20, 110))
    size = 74
    lines = wrap(title.upper(), F(size, 800), W - 80, d)
    while (len(lines) > 3 or any(d.textlength(l, font=F(size, 800)) > W - 80 for l in lines)) and size > 40:
        size -= 4
        lines = wrap(title.upper(), F(size, 800), W - 80, d)
    lines = lines[:3]
    y = 170
    for line in lines:
        d.text((40, y), line, font=F(size, 800), fill=WHITE)
        y += int(size * 1.06)
    sub_f = 30
    sub = subtitle.upper()
    while d.textlength(sub, font=F(sub_f, 700)) > W - 140 and sub_f > 18:
        sub_f -= 2
    y = _pill(d, 40, y + 24, sub, F(sub_f, 700), accent) + 26
    if price:
        pt = f"ОТ {price:,} ₽".replace(",", " ")
        pf = 72
        while d.textlength(pt, font=F(pf, 800)) > W - 80 and pf > 40:
            pf -= 4
        d.text((40, y), pt, font=F(pf, 800), fill=accent)
        y += int(pf * 1.1)
        d.text((40, y), "НА ДВОИХ", font=F(26, 700), fill=WHITE)
        y += 50
    for line in ["ТУРЫ 3–5*", "ПЕРЕЛЁТ + ОТЕЛЬ + ТРАНСФЕР", "СТРАХОВКА ВКЛЮЧЕНА"]:
        d.text((40, y), line, font=F(24, 600), fill=WHITE)
        y += 36
    if date_txt:
        d.text((40, H - 70), date_txt.upper(), font=F(22, 600), fill=WHITE)
    return ov


def overlay_country(country, hotels, accent):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle([0, 0, W, H], fill=(8, 12, 20, 120))
    d.text((40, 110), country.upper(), font=F(72, 800), fill=WHITE)
    if hotels:
        cheapest = min(hotels, key=lambda h: h['price'])
        label = cheapest['price_note'].split(' (')[0]
        amount = f"{cheapest['price']:,}".replace(',', ' ')
        d.text((40, 200), f"от {amount} ₽ {label}", font=F(34, 700), fill=accent)
    top = 280
    n = max(1, len(hotels))
    row_h = min(170, (H - 330 - top) // n)
    bottom = top + 24 + row_h * n + 76
    d.rounded_rectangle([36, top, W - 36, bottom], radius=30, fill=WHITE)
    y = top + 24
    for h in hotels:
        nm = f"{h.get('stars', '')}* {h.get('hotel', '')}".strip()
        nl = wrap(nm, F(28, 800), W - 260, d)[:2]
        yy = y + 4
        for l in nl:
            d.text((64, yy), l, font=F(28, 800), fill=DARK)
            yy += 32
        sub = " · ".join(x for x in [h.get("resort"), (f"{h['nights']} ноч." if h.get("nights") else ""),
                                      h.get("meal"), h.get("date_from")] if x)
        d.text((64, yy + 2), sub[:46], font=F(19, 600), fill=(90, 100, 115))
        pr = f"{h['price']:,}".replace(",", " ") + " ₽"
        d.text((W - 64 - d.textlength(pr, font=F(30, 800)), y + 10), pr, font=F(30, 800), fill=DARK)
        label = h["price_note"].split(" (")[0]
        d.text((W - 64 - d.textlength(label, font=F(18, 600)), y + 48), label, font=F(18, 600), fill=(90, 100, 115))
        y += row_h
    strip = "ВКЛЮЧЕНО: ПЕРЕЛЁТ + ОТЕЛЬ + ТРАНСФЕР + СТРАХОВКА"
    d.rounded_rectangle([36, bottom - 60, W - 36, bottom], radius=30, fill=accent)
    d.text((56, bottom - 44), strip, font=F(19, 800), fill=DARK)
    return ov

def overlay_final(accent, cta="Пиши «хочу» в личку"):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle([0, 0, W, H], fill=(8, 12, 20, 140))
    d.text((40, 140), "ВЫВОД", font=F(92, 800), fill=WHITE)
    d.text((40, 250), "почему бронировать сейчас", font=F(30, 700), fill=accent)
    bullets = ["Цены растут ближе к дате", "Лучшие отели разбирают первыми", "Бронь сейчас = фиксация цены"]
    top = 340
    d.rounded_rectangle([36, top, W - 36, top + 60 + 86 * len(bullets)], radius=30, fill=WHITE)
    y = top + 30
    for b in bullets:
        d.ellipse([64, y + 4, 100, y + 40], fill=accent)
        d.line([(73, y + 22), (80, y + 30), (92, y + 13)], fill=DARK, width=5, joint="curve")
        d.text((118, y + 6), b, font=F(24, 700), fill=DARK)
        y += 86
    d.rounded_rectangle([40, H - 200, W - 40, H - 110], radius=45, fill=accent)
    d.text((72, H - 176), cta.upper(), font=F(30, 800), fill=DARK)
    return ov


def plan_slides(groups, title, subtitle, accent, date_txt=""):
    groups = [g for g in (groups or []) if g.get("hotels")][:3]
    slides = []
    first_photo = ((groups[0].get("photo_hd") or groups[0].get("photo")) if groups else "") or ""
    prices = [h.get("price") or 0 for g in groups for h in (g.get("hotels") or [])]
    prices = [int(x) for x in prices if isinstance(x, (int, float)) and x > 0]
    slides.append({"kind": "cover", "photo": first_photo, "dur": 3.5,
                   "overlay": overlay_cover(title, subtitle, accent, date_txt,
                                            min(prices) if prices else 0)})
    for i, g in enumerate(groups):
        photo = g.get("photo_hd") or g.get("photo") or first_photo
        slides.append({"kind": "country", "photo": photo, "dur": 4.0,
                       "overlay": overlay_country(g.get("country", ""), g.get("hotels") or [], accent)})
    slides.append({"kind": "final", "photo": first_photo, "dur": 3.0, "overlay": overlay_final(accent)})
    return slides


def _ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    import shutil
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg не установлен")
    return exe


def render_reel(groups, title, subtitle, out_path, palette="yellow", date_txt=""):
    accent = ACCENTS.get(palette, ACCENTS["yellow"])
    slides = plan_slides(groups, title, subtitle, accent, date_txt)
    photos = {}
    for s in slides:
        u = s.get("photo") or ""
        if u and u not in photos:
            photos[u] = fetch_photo(u)
    exe = _ffmpeg_exe()
    cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-vcodec", "rawvideo",
           "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for s in slides:
            img = photos.get(s.get("photo") or "")
            if img is None:
                img = Image.new("RGB", (W, H), (30, 44, 66))
            big = cover(img, (int(W * 1.15), int(H * 1.15)))
            bw, bh = big.size
            ov = s["overlay"]
            nframes = int(s["dur"] * FPS)
            for k in range(nframes):
                t = k / max(1, nframes - 1)
                z = 1.0 + 0.12 * t
                cw, ch = int(bw / z), int(bh / z)
                left = (bw - cw) // 2
                top = (bh - ch) // 2
                frame = big.crop((left, top, left + cw, top + ch)).resize((W, H), Image.BILINEAR)
                frame = Image.alpha_composite(frame.convert("RGBA"), ov).convert("RGB")
                proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        rc = proc.wait(timeout=600)
    finally:
        if proc.poll() is None:
            proc.kill()
    if rc != 0:
        raise RuntimeError(f"ffmpeg вернул код {rc}")
    return out_path
