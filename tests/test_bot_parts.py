"""Тесты парсинга блоков подборки (bot._split_parts) без зависимости от telegram."""
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)

import ast
import re
import sys

SRC = open(_os.path.join(ROOT, "bot.py"), encoding="utf-8").read()
TREE = ast.parse(SRC)
WANT = {"_split_parts", "_part_header_re", "_header_tail", "_part_fallback", "_reel_plain", "_digest_reel_brief"}
pass
import ideas
NS = {"re": re, "ideas": ideas}
_bodies = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in WANT]
_bodies += [n for n in TREE.body if isinstance(n, ast.Assign) and
            any(getattr(t, "id", "") == "_PART_KW" for t in n.targets)]
exec(compile(ast.Module(body=_bodies, type_ignores=[]), "bot.py", "exec"), NS)
_split_parts = NS["_split_parts"]
_part_fallback = NS["_part_fallback"]

DIGEST_BODY = ("🔥 ВЫГОДНО СЕГОДНЯ\n1. 4* Rixos Sun 7 ноч. 55 000 ₽\n\n"
               "💡 ГДЕ ВЫГОДНЕЕ\nНа двоих дешевле.")

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + ((" :: " + str(extra)) if not cond else ""))
    if not cond:
        fails.append(name)


# 1. нормальный формат — заголовки отдельными строками
text = (DIGEST_BODY + "\n\n📱 INSTAGRAM\nХочешь на море? ☕️\nПост для ленты\n\n"
        "✈️ TELEGRAM\nПост в канал\n\n🎬 REELS\nА. Говорящая голова\n")
p = _split_parts(text)
check("1 digest отделён", "INSTAGRAM" not in p["digest"] and "Rixos" in p["digest"], p)
check("1 ig", p["ig"] == "Хочешь на море? ☕️\nПост для ленты", p["ig"])
check("1 tg", p["tg"] == "Пост в канал", p["tg"])
check("1 reels", p["reels"].startswith("А. Говорящая голова"), p["reels"])

# 2. заголовок и текст в одной строке
text2 = (DIGEST_BODY + "\n\n📱 INSTAGRAM: Хочешь на море по цене кофе? Вот подборка, "
         "цены на двоих, пиши в личку 💌\n\n✈️ TELEGRAM: Лучший тур дня — 4* Rixos, 55 000 ₽ на двоих, "
         "пиши в личку\n\n🎬 REELS: А. Говорящая голова — 20 сек, хук про цену\n")
p2 = _split_parts(text2)
check("2 ig из строки заголовка", p2["ig"].startswith("Хочешь на море"), p2.get("ig"))
check("2 tg из строки заголовка", p2["tg"].startswith("Лучший тур дня"), p2.get("tg"))
check("2 reels из строки заголовка", p2["reels"].startswith("А. Говорящая голова"), p2.get("reels"))

# 3. русские названия и markdown-жирный
text3 = (DIGEST_BODY + "\n\n**ИНСТАГРАМ**\nТекст для инсты, длинный и живой\n\n"
         "**ТЕЛЕГРАМ**\nТекст для канала\n\n**РИЛС**\nСценарий рилса\n")
p3 = _split_parts(text3)
check("3 ig рус", p3["ig"] == "Текст для инсты, длинный и живой", p3.get("ig"))
check("3 tg рус", p3["tg"] == "Текст для канала", p3.get("tg"))
check("3 reels рус", p3["reels"] == "Сценарий рилса", p3.get("reels"))

# 4. подписи-ярлыки в скобках не считаются текстом поста
text4 = (DIGEST_BODY + "\n\n📱 INSTAGRAM (пост для ленты)\nНастоящий текст поста для инсты, "
         "длинный, с призывом писать в личку 💌\n\n✈️ TELEGRAM (400-700 знаков)\nПост в канал\n")
p4 = _split_parts(text4)
check("4 ярлык не съеден", p4["ig"].startswith("Настоящий текст поста"), p4.get("ig"))

# 5. заголовков нет вообще — текст должен лечь в блоки через фолбэк, а не остаться пустым
text5 = DIGEST_BODY + "\n\nВот тебе посты:\nПост в телегу и в инсту про Египет."
p5 = _split_parts(text5)
check("5 digest есть", "Rixos" in p5["digest"], p5)
check("5 ig не пуст", len(p5.get("ig") or "") > 40, p5.get("ig"))
check("5 tg не пуст", len(p5.get("tg") or "") > 40, p5.get("tg"))
check("5 reels не пуст", len(p5.get("reels") or "") > 40, p5.get("reels"))

# 6. есть только часть заголовков — остальные добираются фолбэком
text6 = DIGEST_BODY + "\n\n✈️ TELEGRAM\nПост в канал с ценами"
p6 = _split_parts(text6)
check("6 tg из текста", p6["tg"] == "Пост в канал с ценами", p6.get("tg"))
check("6 ig добит фолбэком", len(p6.get("ig") or "") > 40, p6.get("ig"))
check("6 reels добит фолбэком", len(p6.get("reels") or "") > 40, p6.get("reels"))

# 7. пустой ввод не падает
p7 = _split_parts("")
check("7 пусто не падает", p7.get("digest") == "" and isinstance(p7.get("tg"), str), p7)
p7b = _split_parts("просто текст без ничего")
check("7b без заголовков фолбэк", len(p7b["tg"]) > 20, p7b)

# 8. фолбэк-тексты осмысленные
for what in ("tg", "ig", "reels"):
    fb = _part_fallback(what, DIGEST_BODY)
    check("8 фолбэк " + what, len(fb) > 40 and "Rixos" in fb, fb[:80])
check("8 фолбэк ig с хэштегами", bool(re.search(r"#\w+", _part_fallback("ig", DIGEST_BODY))))
check("8 фолбэк на пустом", _part_fallback("tg", "") == "")

# 9. обычное слово в середине строки не рвёт блок
text9 = (DIGEST_BODY + "\n\n✈️ TELEGRAM\nВ инстаграм и телеграм запостим позже, "
         "а пока ссылка на тур\n\n🎬 REELS\nСценарий\n")
p9 = _split_parts(text9)
check("9 не рвёт по слову в строке", "запостим" in p9["tg"] and "Сценарий" in p9["reels"], p9)

# 10. блок «всё текстом» в дб-части не теряет digest
check("10 digest — часть до первого заголовка",
      _split_parts(text)["digest"].strip() == DIGEST_BODY.strip())

print("\nИТОГ:", "все тесты прошли" if not fails else f"провалено {len(fails)}: {fails}")
sys.exit(1 if fails else 0)