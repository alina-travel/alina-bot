import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)

import ideas, json, re

t = ("ЗАГОЛОВОК: Турция\nХУК: «привет»\nТРИГГЕР: боль\n"
     "КАДР 1 (0-3 с): селфи\nКАДР 2 (3-8 с): скринкаст\nКАДР 3 (8-14 с): снова селфи\nКАДР 4 (14-18 с): призыв\n"
     "ТЕКСТ НА ЭКРАНЕ: цена | отель\nЧТО СКАЗАТЬ: текст озвучки\n"
     "ПОДПИСЬ: подпись тут\nХЭШТЕГИ: #море #тур\n")
d = ideas.parse_reel_script(t)
assert d["title"] == "Турция", d
assert d["hook"] == "«привет»", d
assert d["trigger"] == "боль", d
assert len(d["shots"]) == 4 and d["shots"][0]["dur"] == "0-3 с", d["shots"]
assert d["onscreen"] == "цена | отель"
assert d["voice"] == "текст озвучки"
assert d["caption"] == "подпись тут"
assert d["hashtags"] == "#море #тур"
print("parse_reel_script OK")

# markdown-вариант
t2 = ("**ЗАГОЛОВОК:** Турция 2025\n\n**ХУК (0–3 с):** «стоп-кадр»\n- **ТРИГГЕР:** жаба душит\n"
      "**КАДР 1 (0–3 с):** селфи\n**ЧТО СКАЗАТЬ:** раз два три\n")
d2 = ideas.parse_reel_script(t2)
assert d2["title"].startswith("Турция"), d2
assert d2["hook"] == "«стоп-кадр»", d2
assert d2["trigger"] == "жаба душит", d2
assert d2["shots"] and d2["shots"][0]["dur"] == "0–3 с", d2
assert d2["voice"] == "раз два три", d2
print("markdown script OK")

# многострочные значения
t3 = "ЗАГОЛОВОК: Тест\nПОДПИСЬ: строка один\nстрока два\nХЭШТЕГИ: #a\n"
d3 = ideas.parse_reel_script(t3)
assert d3["caption"] == "строка один строка два", d3
print("multiline OK")

# пустой / мусорный вход
assert ideas.parse_reel_script("")["title"] == ""
assert ideas.parse_reel_script("просто текст без меток")["shots"] == []
print("empty OK")

# формат
s = ideas.format_reel_script(d)
assert "<b>" in s and "СЦЕНАРИЙ REELS" in s and "Турция" in s
assert ideas.format_reel_script({}) == "" or "СЦЕНАРИЙ" in ideas.format_reel_script({})
print(s[:400])

# fallback
fb = ideas.reel_script_fallback("Турция", {"loc": "Анталья", "hotel": "Rixos", "price": "48 000 ₽", "nights": "7 ночей", "meal": "всё включено"})
for k in ("title","hook","trigger","onscreen","voice","caption","hashtags"):
    assert fb[k], k
assert len(fb["shots"]) == 4
junk = "замок из песка, мама на фоне на берегу пьет чай"
txt = json.dumps(fb, ensure_ascii=False)
assert "пес" not in txt.lower() or "пес" not in txt, txt
assert "чай" not in txt
print("fallback OK")

# карусель
ct = ("ЗАГОЛОВОК: Стамбул\nПОДЗАГОЛОВОК: 4 места\nПЛАШКА: ГИД\n"
      "СЛАЙД 1: Султанахмет\n- Айя-София\n- Голубая мечеть\n"
      "СЛАЙД 2: Еда\n- Симит\n- Балык-экмек\n"
      "CTA: ХОЧУ В СТАМБУЛ\nCTA-ПУНКТ: подберу отель\nCTA-ПУНКТ: маршрут\n")
c = ideas.parse_carousel(ct)
assert c["title"] == "Стамбул" and c["subtitle"] == "4 места" and c["kicker"] == "ГИД", c
assert len(c["slides"]) == 2 and c["slides"][0]["items"] == ["Айя-София", "Голубая мечеть"], c["slides"]
assert c["cta"] == "ХОЧУ В СТАМБУЛ" and c["cta_bullets"] == ["подберу отель", "маршрут"], c
print("parse_carousel OK")

# готовая карусель Стамбула
ist = ideas.carousel_fallback("Стамбул, куда сходить")
assert ist and len(ist["slides"]) == 5 and ist["cta"]
gen = ideas.carousel_fallback("Алматы")
assert gen["title"] == "Алматы" and len(gen["slides"]) == 3 and gen["cta"]
assert ideas.carousel_fallback("") == {}
print("carousel_fallback OK")

# план
pt = "Вот план:\nДень 1 | Reels | цена дня | селфи\nДень 2 | Пост | что входит в тур\n"
p = ideas.parse_plan(pt)
assert len(p) == 2 and p[0][0] == "День 1" and p[0][2] == "цена дня", p
pf = ideas.plan_fallback(7)
assert len(pf) == 7
assert "Контент-план" in ideas.format_plan(pf)
print("plan OK")
assert ideas.parse_plan(pt, days=1).__len__() == 1
print("ALL OK")