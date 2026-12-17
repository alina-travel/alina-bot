"""Готовые плашки для каруселей и рилсов: PNG с прозрачным фоном в стиле слайдов.

Тот же жёлтый/розовый акцент, Montserrat Bold и рукописный Caveat, что в carousel.py.
Запуск:  python3 stickers.py            → папка stickers/ + stickers.zip + превью
"""
import io, math, os, zipfile
from PIL import Image, ImageDraw, ImageFilter

from carousel import F, HAND, ACCENTS, INK, WHITE, DARK

ACC = ACCENTS["yellow"]        # (255, 208, 62)
PINK = ACCENTS["pink"]         # (255, 134, 178)
SS = 2                         # рисуем в 2 раза крупнее и уменьшаем — края гладкие
BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "stickers")


def _down(im):
    return im.resize((im.width // SS, im.height // SS), Image.LANCZOS)


def _shadow(canvas, box, radius, blur=14, dy=12, alpha=110):
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box, radius=radius, fill=(0, 0, 0, alpha))
    canvas.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur * SS)), (0, int(dy * SS)))


# ---------------------------------------------------------------- плашки-пилюли

def pill(text, bg=WHITE, fg=INK, size=58, weight=800, padx=52, pady=28, radius=None,
         shadow=True, outline=None, outline_w=0, alpha=255, upper=True, rotate=0.0):
    t = text.upper() if upper else text
    f = F(size * SS, weight)
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), t, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw, bh = tw + padx * 2 * SS, th + pady * 2 * SS
    rad = int(bh / 2) if radius is None else int(radius * SS)
    P = 36 * SS
    canvas = Image.new("RGBA", (bw + P * 2, bh + P * 2), (0, 0, 0, 0))
    box = (P, P, P + bw, P + bh)
    if shadow:
        _shadow(canvas, box, rad)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(box, radius=rad, fill=tuple(bg) + (alpha,),
                        outline=(tuple(outline) + (255,)) if outline else None,
                        width=int(outline_w * SS) if outline else 0)
    d.text((P + padx * SS - bb[0], P + pady * SS - bb[1]), t, font=f,
           fill=tuple(fg) + (255,))
    if rotate:
        canvas = canvas.rotate(rotate, resample=Image.BICUBIC, expand=True)
    return _down(canvas)


# ---------------------------------------------------------------- рукописные подписи

def hand_note(text, color=WHITE, size=104, line=None, scribble=True, rotate=0.0):
    f = HAND(size * SS)
    spacing = int(size * 0.18 * SS)
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).multiline_textbbox((0, 0), text, font=f,
                                                                      spacing=spacing)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    P = 44 * SS
    extra = int(38 * SS) if scribble else 0
    Wc, Hc = tw + P * 2, th + P * 2 + extra
    canvas = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    sh = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    ImageDraw.Draw(sh).multiline_text((P - bb[0] + 3 * SS, P - bb[1] + 5 * SS), text, font=f,
                                      fill=(0, 0, 0, 150), spacing=spacing)
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5 * SS)))
    d = ImageDraw.Draw(canvas)
    d.multiline_text((P - bb[0], P - bb[1]), text, font=f, fill=tuple(color) + (255,),
                     spacing=spacing)
    if scribble:
        y = P + th + 18 * SS
        pts = []
        n = 44
        for i in range(n + 1):
            t = i / n
            pts.append((P + tw * 0.04 + tw * 0.92 * t,
                        y + math.sin(t * math.pi * 2.4) * 5 * SS + t * 6 * SS))
        d.line(pts, fill=tuple(line or color) + (255,), width=int(9 * SS), joint="curve")
    if rotate:
        canvas = canvas.rotate(rotate, resample=Image.BICUBIC, expand=True)
    return _down(canvas)


# ---------------------------------------------------------------- бейджи

def badge_num(n, color=ACC, size=190):
    f = F(int(size * 0.56) * SS, 800)
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), str(n), font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    P = 30 * SS
    s = size * SS
    canvas = Image.new("RGBA", (s + P * 2, s + P * 2), (0, 0, 0, 0))
    box = (P, P, P + s, P + s)
    _shadow(canvas, box, s // 2, blur=12, dy=10, alpha=110)
    d = ImageDraw.Draw(canvas)
    d.ellipse(box, fill=tuple(color) + (255,))
    d.text((P + (s - tw) / 2 - bb[0], P + (s - th) / 2 - bb[1]), str(n), font=f,
           fill=tuple(INK) + (255,))
    return _down(canvas)


def badge_check(color=ACC, size=190):
    P = 30 * SS
    s = size * SS
    canvas = Image.new("RGBA", (s + P * 2, s + P * 2), (0, 0, 0, 0))
    box = (P, P, P + s, P + s)
    _shadow(canvas, box, s // 2, blur=12, dy=10, alpha=110)
    d = ImageDraw.Draw(canvas)
    d.ellipse(box, fill=tuple(color) + (255,))
    d.line([(P + s * 0.27, P + s * 0.53), (P + s * 0.44, P + s * 0.69),
            (P + s * 0.74, P + s * 0.33)], fill=tuple(INK) + (255,),
           width=int(s * 0.085), joint="curve")
    return _down(canvas)


def badge_hit(text="ХИТ", color=PINK, w=300, h=210, size=62):
    f = F(size * SS, 800)
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    P = 34 * SS
    Wc, Hc = w * SS + P * 2, h * SS + P * 2
    canvas = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    cx, cy = Wc / 2, Hc / 2
    rx, ry = w * SS / 2 * 0.86, h * SS / 2 * 0.84
    pts = []
    n = 24
    for i in range(n):
        ang = math.pi * 2 * i / n
        k = 1.0 if i % 2 == 0 else 0.78
        pts.append((cx + math.cos(ang) * rx * k, cy + math.sin(ang) * ry * k))
    _shadow(canvas, (P + 24 * SS, P + 26 * SS, Wc - P - 24 * SS, Hc - P - 26 * SS), 60,
            blur=10, dy=8, alpha=95)
    d = ImageDraw.Draw(canvas)
    d.polygon(pts, fill=tuple(color) + (255,))
    d.text((cx - tw / 2 - bb[0], cy - th / 2 - bb[1]), text, font=f, fill=tuple(INK) + (255,))
    return _down(canvas)


def badge_tag(text="ЦЕНА", color=ACC, size=56, rotate=-8.0):
    """Жёлтый ценник под наклоном — «цена», «выгодно»."""
    f = F(size * SS, 800)
    t = text.upper()
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), t, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    padx, pady = 64 * SS, 30 * SS
    bw, bh = tw + padx * 2 + 26 * SS, th + pady * 2
    P = 40 * SS
    canvas = Image.new("RGBA", (bw + P * 2, bh + P * 2), (0, 0, 0, 0))
    box = (P, P, P + bw, P + bh)
    _shadow(canvas, box, int(bh / 2), blur=14, dy=12)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(box, radius=int(bh / 2), fill=tuple(color) + (255,))
    # дырочка ценника
    hx, hy, hr = P + 30 * SS, P + bh / 2, 9 * SS
    d.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=(0, 0, 0, 0))
    d.text((P + 56 * SS - bb[0], P + pady - bb[1]), t, font=f, fill=tuple(INK) + (255,))
    canvas = canvas.rotate(rotate, resample=Image.BICUBIC, expand=True)
    return _down(canvas)


# ---------------------------------------------------------------- стрелки и декор

def _arrow(color=ACC, w=260, h=300, kind="down", width=15):
    P = 34 * SS
    Wc, Hc = w * SS + P * 2, h * SS + P * 2
    canvas = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    n = 60
    pts = []
    for i in range(n + 1):
        t = i / n
        if kind == "down":
            x = Wc / 2 + math.sin(t * math.pi * 1.1) * w * SS * 0.16
            y = P + h * SS * t
        elif kind == "right":
            x = P + w * SS * t
            y = Hc / 2 + math.sin(t * math.pi * 1.4) * h * SS * 0.24
        else:  # arc — изгиб вправо-вверх
            x = P + w * SS * t
            y = Hc - P - h * SS * (0.15 + 0.7 * math.sin(t * math.pi * 0.62))
        pts.append((x, y))
    sh = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    ImageDraw.Draw(sh).line(pts, fill=(0, 0, 0, 120), width=width * SS, joint="curve")
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5 * SS)), (0, 8 * SS))
    d = ImageDraw.Draw(canvas)
    d.line(pts, fill=tuple(color) + (255,), width=width * SS, joint="curve")
    # наконечник по направлению последнего отрезка
    (x1, y1), (x2, y2) = pts[-4], pts[-1]
    ang = math.atan2(y2 - y1, x2 - x1)
    hl = width * SS * 3.1
    for da in (2.5, -2.5):
        d.line([(x2, y2), (x2 + math.cos(ang + da) * hl, y2 + math.sin(ang + da) * hl)],
               fill=tuple(color) + (255,), width=width * SS, joint="curve")
    return _down(canvas)


def tape(color=ACC, w=420, h=96, alpha=185, rotate=-7.0):
    P = 30 * SS
    Wc, Hc = w * SS + P * 2, h * SS + P * 2
    canvas = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([P, P, P + w * SS, P + h * SS], radius=8 * SS,
                        fill=tuple(color) + (alpha,))
    # рваные края: треугольные вырезы слева и справа
    for x0 in (P, P + w * SS - 22 * SS):
        for k in range(3):
            y0 = P + h * SS * (0.16 + 0.28 * k)
            d.polygon([(x0, y0), (x0 + 22 * SS, y0 + 12 * SS), (x0, y0 + 24 * SS)],
                      fill=(0, 0, 0, 0))
    canvas = canvas.rotate(rotate, resample=Image.BICUBIC, expand=True)
    return _down(canvas)


def circle_highlight(color=ACC, w=520, h=260, width=13):
    """Рукописный овал — обвести цену или слово."""
    P = 34 * SS
    Wc, Hc = w * SS + P * 2, h * SS + P * 2
    canvas = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    box = (P, P, P + w * SS, P + h * SS)
    d.ellipse(box, outline=tuple(color) + (255,), width=width * SS)
    d.arc((P + 8 * SS, P - 6 * SS, P + w * SS - 4 * SS, P + h * SS + 8 * SS),
          start=200, end=340, fill=tuple(color) + (230,), width=int(width * 0.7) * SS)
    canvas = canvas.rotate(-3, resample=Image.BICUBIC, expand=True)
    return _down(canvas)


def quote_marks(color=ACC, size=260):
    f = F(size * SS, 800)
    ch = "“"
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), ch, font=f)
    if bb[2] - bb[0] < 20:
        ch, f = "«", F(size * SS, 800)
        bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).textbbox((0, 0), ch, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    P = 30 * SS
    canvas = Image.new("RGBA", (tw + P * 2, th + P * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((P - bb[0] + 3 * SS, P - bb[1] + 5 * SS), ch, font=f, fill=(0, 0, 0, 150))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5 * SS)))
    ImageDraw.Draw(canvas).text((P - bb[0], P - bb[1]), ch, font=f, fill=tuple(color) + (255,))
    return _down(canvas)


# ---------------------------------------------------------------- весь набор

def _specs():
    """(имя файла, как собрать, что это) — по порядку: плашки, рукописные, бейджи, стрелки."""
    sp = []
    P = lambda *a, **k: sp.append((a[0], lambda: pill(*a[1:], **k), a[0]))
    sp.append(("cta_pishi_hochu.png",
               lambda: pill("ПИШИ «ХОЧУ» В ЛИЧКУ", bg=ACC, fg=INK, size=56, padx=54, pady=30),
               "Жёлтая кнопка-призыв: главный CTA в конце карусели и на обложке рилса."))
    sp.append(("cta_hochu_takzhe.png",
               lambda: pill("ХОЧУ ТАК ЖЕ → ПИШИ В ЛИЧКУ", bg=WHITE, fg=INK, size=42, padx=46, pady=26),
               "Белая кнопка-призыв: «хочу так же» + понятно, что делать (написать в личку)."))
    sp.append(("pill_pishi_v_lichku.png",
               lambda: pill("ПИШИ В ЛИЧКУ", bg=WHITE, fg=INK, size=56, padx=56, pady=28),
               "Короткая белая плашка «ПИШИ В ЛИЧКУ» — для угла фото или поверх видео."))
    sp.append(("pill_cena_dnya.png",
               lambda: pill("ЦЕНА ДНЯ", bg=(20, 26, 36), fg=WHITE, size=56, padx=56, pady=26, alpha=215),
               "Тёмная полупрозрачная плашка «ЦЕНА ДНЯ» — триггер по цене."))
    sp.append(("pill_ceny_na_datu.png",
               lambda: pill("ЦЕНЫ НА ДАТУ", bg=(20, 26, 36), fg=WHITE, size=52, padx=52, pady=24, alpha=215),
               "Тёмная плашка «ЦЕНЫ НА ДАТУ» — для скринкаста карточки тура."))
    sp.append(("pill_vazhno.png",
               lambda: pill("ВАЖНО ЗНАТЬ", bg=PINK, fg=INK, size=52, padx=52, pady=26),
               "Розовая плашка «ВАЖНО ЗНАТЬ» — над списком советов."))
    sp.append(("pill_mest_malo.png",
               lambda: pill("МЕСТ МАЛО", bg=PINK, fg=INK, size=54, padx=54, pady=26),
               "Розовая плашка «МЕСТ МАЛО» — триггер дефицита, ставить рядом с ценой."))
    sp.append(("pill_vopros.png",
               lambda: pill("А ТЫ ЗНАЛА?", bg=(20, 26, 36), fg=WHITE, size=54, padx=54, pady=26, alpha=215),
               "Тёмная плашка-вопрос «А ТЫ ЗНАЛА?» — хук на обложку."))
    sp.append(("pill_smotri_do_konca.png",
               lambda: pill("СМОТРИ ДО КОНЦА", bg=ACC, fg=INK, size=54, padx=54, pady=26),
               "Жёлтая плашка «СМОТРИ ДО КОНЦА» — удержание в рилсе."))
    sp.append(("pill_sohrani_poteryat.png",
               lambda: pill("СОХРАНИ, ЧТОБЫ НЕ ПОТЕРЯТЬ", bg=WHITE, fg=INK, size=38, padx=42, pady=22,
                            outline=INK, outline_w=3),
               "Белая плашка с обводкой «СОХРАНИ, ЧТОБЫ НЕ ПОТЕРЯТЬ» — мягкий призыв."))
    sp.append(("pill_vklyucheno.png",
               lambda: pill("ПЕРЕЛЁТ + ОТЕЛЬ + ТРАНСФЕР + СТРАХОВКА", bg=WHITE, fg=INK, size=32,
                            padx=34, pady=20),
               "Белая длинная плашка «что входит в тур» — низ слайда или рилса."))
    sp.append(("foot_sohrani.png",
               lambda: pill("СОХРАНИ → ПРИГОДИТСЯ", bg=ACC, fg=INK, size=42, padx=46, pady=20, radius=16),
               "Жёлтая нижняя полоса «СОХРАНИ → ПРИГОДИТСЯ» — как в каруселях."))
    sp.append(("pill_ceny_ot.png",
               lambda: pill("ОТ 45 900 ₽", bg=ACC, fg=INK, size=62, padx=52, pady=28),
               "Жёлтая плашка с ценой (пример) — цифру можно перекрыть своей или взять как образец."))

    # рукописные подписи Caveat
    H = lambda name, text, color, line=None, size=104, rot=0.0, desc="": sp.append(
        (name, (lambda: hand_note(text, color=color, size=size, line=line, rotate=rot)), desc))
    H("hand_vazhno.png", "важно!", WHITE, ACC, 118, -3,
      "Рукописное «важно!» с жёлтым росчерком — ставить у ключевого совета.")
    H("hand_smotri_suda.png", "смотри сюда", WHITE, ACC, 92, -2,
      "Рукописное «смотри сюда» — рядом с фото отеля или ценой.")
    H("hand_ceny_na_datu.png", "цены на дату", ACC, None, 100, 0,
      "Рукописное жёлтое «цены на дату» — акцент на актуальности цены.")
    H("hand_vse_vklyucheno.png", "всё включено", WHITE, ACC, 100, 0,
      "Рукописное «всё включено» — над строчкой про перелёт/отель/страховку.")
    H("hand_mest_malo.png", "мест мало!", PINK, None, 108, -3,
      "Рукописное розовое «мест мало!» — триггер дефицита.")
    H("hand_sohrani.png", "сохрани себе", WHITE, ACC, 96, 0,
      "Рукописное «сохрани себе» — призыв к сохранению поста.")
    H("hand_est_vopros.png", "есть вопрос?", ACC, None, 104, 0,
      "Рукописное «есть вопрос?» — перед призывом написать в личку.")
    H("hand_chitay_do_konca.png", "читай до конца", WHITE, ACC, 88, 0,
      "Рукописное «читай до конца» — для обложки карусели.")
    H("hand_chestno.png", "честно, без воды", WHITE, None, 84, 0,
      "Рукописное «честно, без воды» — доверие к подборке.")
    H("hand_pishi_v_lichku.png", "пиши в личку", ACC, None, 110, -4,
      "Рукописное жёлтое «пиши в личку» — тёплый призыв.")

    # бейджи
    for i in range(1, 6):
        col = ACC if i % 2 else PINK
        sp.append((f"badge_{i}.png", (lambda i=i, col=col: badge_num(i, col)),
                   f"Круглый бейдж с цифрой {i} — нумерация пунктов (чередуйте жёлтый/розовый)."))
    sp.append(("badge_check.png", lambda: badge_check(ACC),
               "Жёлтый круг с галочкой — «входит в тур», «проверено»."))
    sp.append(("badge_check_pink.png", lambda: badge_check(PINK),
               "Розовый круг с галочкой — второй цвет для чередования."))
    sp.append(("badge_hit.png", lambda: badge_hit("ХИТ", PINK),
               "Розовая звезда «ХИТ» — на самый выгодный отель/тур."))
    sp.append(("badge_vygoda.png", lambda: badge_hit("ВЫГОДА", ACC, w=340, h=220, size=50),
               "Жёлтая звезда «ВЫГОДА» — под ценой или на обложке."))
    sp.append(("badge_tag_cena.png", lambda: badge_tag("ЦЕНА", ACC),
               "Жёлтый ценник под наклоном «ЦЕНА»."))
    sp.append(("badge_tag_vygodno.png", lambda: badge_tag("ВЫГОДНО", PINK, size=50),
               "Розовый ценник под наклоном «ВЫГОДНО»."))

    # стрелки и декор
    sp.append(("arrow_down.png", lambda: _arrow(ACC, 250, 300, "down"),
               "Жёлтая рисованная стрелка вниз — показать на цену или кнопку."))
    sp.append(("arrow_down_white.png", lambda: _arrow(WHITE, 250, 300, "down"),
               "Белая стрелка вниз — для тёмного фона."))
    sp.append(("arrow_right.png", lambda: _arrow(ACC, 300, 190, "right"),
               "Жёлтая изогнутая стрелка вправо — «листай дальше»."))
    sp.append(("arrow_arc.png", lambda: _arrow(WHITE, 300, 240, "arc"),
               "Белая изогнутая стрелка — «смотри следующий слайд»."))
    sp.append(("tape.png", lambda: tape(ACC),
               "Жёлтый полупрозрачный «скотч» — приклеить полароид или плашку."))
    sp.append(("tape_white.png", lambda: tape(WHITE, alpha=150),
               "Белый полупрозрачный «скотч» — для декора фото."))
    sp.append(("circle_highlight.png", lambda: circle_highlight(ACC),
               "Жёлтый рукописный овал — обвести цену или слово."))
    sp.append(("circle_highlight_pink.png", lambda: circle_highlight(PINK),
               "Розовый рукописный овал — второй цвет для обводки."))
    sp.append(("quote_marks.png", lambda: quote_marks(ACC),
               "Жёлтые кавычки — для цитаты или отзыва клиента."))
    sp.append(("quote_marks_white.png", lambda: quote_marks(WHITE),
               "Белые кавычки — для цитаты на тёмном фоне."))
    return sp


MANIFEST_HEAD = """ПЛАШКИ ДЛЯ КАРУСЕЛЕЙ И РИЛСОВ (PNG, прозрачный фон)
=====================================================
Тот же стиль, что у каруселей: жёлтый {acc}, розовый {pink}, тёмный {ink},
шрифты Montserrat Bold и рукописный Caveat.

Как пользоваться:
 • В Canva / CapCut / InShot / Picsart: «Загрузить» / «Добавить фото» → выбрать PNG.
 • Ставьте плашку на фото или видео — фон прозрачный, лишнего не видно.
 • Не ставьте всё в одно место: одна плашка слева, другая подпись справа,
   одна цифра-бейдж — и слайд не выглядит однообразным.
 • На 1080-ширинном слайде плашка в этом наборе уже нужного размера —
   не уменьшайте мельче 60%, иначе текст не прочитают с телефона.

Файлы:
"""


def _manifest_text(sp):
    lines = [MANIFEST_HEAD.format(acc="#FFD03E", pink="#FF86B2", ink="#121822")]
    for name, _, desc in sp:
        lines.append(f" • {name} — {desc}")
    return "\n".join(lines) + "\n"


def build_all(out_dir=None):
    """Собирает весь набор PNG + файл с описанием. Возвращает {'count', 'manifest', 'dir'}."""
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    sp = _specs()
    manifest = {}
    for name, fn, desc in sp:
        img = fn()
        img.save(os.path.join(out_dir, name))
        manifest[name] = desc
    with open(os.path.join(out_dir, "stickers_opisanie.txt"), "w", encoding="utf-8") as f:
        f.write(_manifest_text(sp))
    return {"count": len(sp), "manifest": manifest, "dir": out_dir}


def build_zip(src_dir, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in sorted(os.listdir(src_dir)):
            z.write(os.path.join(src_dir, fn), os.path.join("stickers", fn))
    return zip_path


def make_preview(src_dir, dest_path, bg_path=None, cell=380, cols=4, names=None):
    """Лист-превью: плашки на затемнённом фоне, чтобы сразу видеть, как они смотрятся."""
    names = list(names) if names else sorted(f for f in os.listdir(src_dir) if f.endswith(".png"))
    cols = max(1, cols)
    rows = (len(names) + cols - 1) // cols
    gap = 16
    Wc, Hc = cols * cell + gap * (cols + 1), rows * cell + gap * (rows + 1)
    sheet = Image.new("RGB", (Wc, Hc), (14, 22, 32))
    if bg_path and os.path.exists(bg_path):
        with Image.open(bg_path) as b:
            b = b.convert("RGB")
            sc = max(Wc / b.width, Hc / b.height)
            b = b.resize((int(b.width * sc), int(b.height * sc)), Image.LANCZOS)
            sheet.paste(b.crop(((b.width - Wc) // 2, (b.height - Hc) // 2,
                                (b.width - Wc) // 2 + Wc, (b.height - Hc) // 2 + Hc)))
        sheet = Image.blend(sheet, Image.new("RGB", sheet.size, (10, 18, 30)), 0.45)
    for i, fn in enumerate(names):
        r, c = divmod(i, cols)
        x = gap + c * (cell + gap)
        y = gap + r * (cell + gap)
        with Image.open(os.path.join(src_dir, fn)) as im:
            im = im.convert("RGBA")
            k = min((cell - 16) / im.width, (cell - 16) / im.height, 1.0)
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2), im)
    sheet.save(dest_path, quality=92)
    return dest_path


def make_demo(src_dir, dest_path, bg_path=None):
    """Как плашки выглядят на настоящем слайде 1080×1350 — в масштабе 1:1."""
    from carousel import backdrop, SCRIM_SOFT, W as SW, H as SH
    bg, _ = backdrop("beach", ACC, 7, 1, blur=1.2, stops=SCRIM_SOFT, bg_path=bg_path)
    bg = bg.convert("RGBA")

    def put(name, x, y, scale=1.0, anchor="lt"):
        path = os.path.join(src_dir, name)
        if not os.path.exists(path):
            return
        with Image.open(path) as im:
            im = im.convert("RGBA")
            if scale != 1.0:
                im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
            if anchor == "mt":
                x -= im.width // 2
            elif anchor == "rt":
                x -= im.width
            elif anchor == "mm":
                x -= im.width // 2
                y -= im.height // 2
            bg.alpha_composite(im, (int(x), int(y)))

    put("pill_vopros.png", 64, 80, 1.0)
    put("badge_hit.png", SW - 44, 44, 0.82, "rt")
    put("hand_chitay_do_konca.png", 70, 200, 0.95)
    put("pill_ceny_ot.png", 120, 560, 1.15)
    put("circle_highlight.png", 375, 625, 1.34, "mm")
    put("hand_ceny_na_datu.png", SW - 48, 438, 0.9, "rt")
    put("badge_1.png", 76, 760, 0.72)
    put("hand_vse_vklyucheno.png", 240, 780, 1.05)
    put("badge_check.png", 76, 930, 0.72)
    put("pill_mest_malo.png", SW - 64, 900, 0.95, "rt")
    put("cta_pishi_hochu.png", SW // 2, 1160, 0.92, "mm")
    put("foot_sohrani.png", SW // 2, SH - 140, 0.78, "mt")
    bg.convert("RGB").save(dest_path, quality=93)
    return dest_path


if __name__ == "__main__":
    res = build_all()
    print(f"Готово: {res['count']} плашек в {res['dir']}")
    zp = build_zip(res["dir"], os.path.join(BASE, "stickers.zip"))
    print("Архив:", zp)
    prev = make_preview(res["dir"], os.path.join(BASE, "stickers_preview.jpg"),
                        os.path.join(BASE, "assets", "bg", "pin_beach_01.jpg"),
                        cols=5, cell=340, names=list(res["manifest"]))
    print("Превью:", prev)
    demo = make_demo(res["dir"], os.path.join(BASE, "stickers_demo.jpg"),
                     os.path.join(BASE, "assets", "bg", "pin_beach_03.jpg"))
    print("Пример на слайде:", demo)
