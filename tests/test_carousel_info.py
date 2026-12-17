import os as _os, sys as _sys, shutil, tempfile
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)

from PIL import Image
import carousel, ideas

# 1) семейная фолбэк-карусель: конкретные советы, а не «вода»
fam = ideas.carousel_fallback("отель с детьми")
assert fam["title"] == "Отель с детьми: что важно", fam["title"]
assert not ideas.carousel_is_generic(fam), "семейная карусель не должна считаться «водой»"
text = " ".join([s["head"] for s in fam["slides"]] + [it for s in fam["slides"] for it in s["items"]]).lower()
assert "детск" in text and "согласие" in text and "самолёт" in text, text
assert fam["cta"] and "хочу так же" not in fam["cta"].lower()

# 2) рендер: обложка → слайды → призыв, у каждого свой фон и чередуются плашки
out = tempfile.mkdtemp(prefix="info_test_")
try:
    paths = carousel.render_info_carousel(
        fam["title"], fam["subtitle"], fam["slides"], out,
        kicker=fam["kicker"], cta=fam["cta"],
        cta_head=fam["cta_head"], cta_bullets=fam["cta_bullets"])
    assert len(paths) == len(fam["slides"]) + 2, paths
    for p in paths:
        assert _os.path.exists(p), p
        with Image.open(p) as im:
            assert im.size == (carousel.W, carousel.H), im.size
    # фон не мылится: берём файл покрупнее
    pool = carousel.choose_bg("beach", 1, 0)
    assert pool, "нет фонов beach"
    with Image.open(pool) as im:
        assert min(im.size) >= 1200, im.size
    # разные фоны на соседних слайдах
    used = set()
    picked = []
    for i in range(3):
        b = carousel.choose_bg("beach", 7, i, used)
        used.add(b)
        picked.append(b)
    assert len(set(picked)) == 3, picked

    # 3) крайние случаи: пустой подзаголовок/пункты, длинный заголовок и призыв
    edge = tempfile.mkdtemp(prefix="info_edge_")
    try:
        p1 = carousel.slide_info_cover("Очень длинный заголовок карусели, который не должен улетать за край",
                                       "", "", _os.path.join(edge, "c.jpg"),
                                       carousel.ACCENTS["yellow"], 3,
                                       bg_path=carousel.choose_bg("sunset", 3, 0))
        p2 = carousel.slide_info({"head": "Пусто", "items": [], "note": ""},
                                 _os.path.join(edge, "s.jpg"),
                                 carousel.ACCENTS["yellow"], 5, 1, 1, 1, mood="pool")
        p3 = carousel.slide_info_cta("ХОЧУ ОТЕЛЬ ДЛЯ ДЕТЕЙ С ПЛЯЖЕМ И БАССЕЙНОМ",
                                     ["Очень длинный пункт призыва, который переносится"],
                                     "Напиши «ребёнок» в личку и я подберу отель",
                                     _os.path.join(edge, "cta.jpg"),
                                     carousel.ACCENTS["yellow"], 5, 2)
        for p in (p1, p2, p3):
            assert _os.path.exists(p), p
    finally:
        shutil.rmtree(edge, ignore_errors=True)
finally:
    shutil.rmtree(out, ignore_errors=True)

print("info carousel OK")
