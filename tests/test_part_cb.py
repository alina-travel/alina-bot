"""Тест digest_part_cb: старые подборки в БД без блока «tg» больше не дают ошибку."""
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)

import ast
import asyncio
import json
import re

SRC = open(_os.path.join(ROOT, "bot.py"), encoding="utf-8").read()
TREE = ast.parse(SRC)
names = {"_split_parts", "_part_header_re", "_header_tail", "_part_fallback", "digest_part_cb",
         "_reel_plain", "_digest_reel_brief"}
nodes = [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
nodes += [n for n in TREE.body if isinstance(n, ast.Assign) and
          any(getattr(t, "id", "") == "_PART_KW" for t in n.targets)]

SENT = []
ROW = {}


class FakeBot:
    async def send_message(self, chat, text, **kw):
        SENT.append(text)


class FakeCon:
    def execute(self, *a):
        return self

    def fetchone(self):
        return ROW

    def close(self):
        pass


import sys
pass
import ideas
NS = {"re": re, "ideas": ideas, "Update": object, "ContextTypes": type("CT", (), {"DEFAULT_TYPE": object}), "json": json, "is_admin": lambda u: True, "db": lambda: FakeCon(),
      "log": type("L", (), {"warning": staticmethod(lambda *a: None),
                            "debug": staticmethod(lambda *a: None)})()}


def _split_for_tg(t):
    return [t]


NS["_split_for_tg"] = _split_for_tg
exec(compile(ast.Module(body=nodes, type_ignores=[]), "bot.py", "exec"), NS)


class Q:
    def __init__(self, data):
        self.data = data

    async def answer(self, *a, **kw):
        pass


class Upd:
    def __init__(self, data):
        self.callback_query = Q(data)
        self.effective_chat = type("C", (), {"id": 1})()


class Ctx:
    bot = FakeBot()


async def main():
    global ROW
    # 1. старая подборка: parts без tg, digest есть -> приходит пост, а не ошибка
    ROW = {"text": "🔥 ВЫГОДНО СЕГОДНЯ\n1. Rixos 55 000 ₽", "parts": json.dumps(
        {"digest": "🔥 ВЫГОДНО СЕГОДНЯ\n1. Rixos 55 000 ₽", "tg": "", "ig": "", "reels": ""}), "meta": "{}"}
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|tg|1"), Ctx())
    ok = SENT and "нет в подборке" not in SENT[0] and "Rixos" in SENT[0]
    print(("OK   " if ok else "FAIL ") + "1 старый диджест: tg собирается фолбэком", SENT)
    assert ok

    # 2. ig тоже
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|ig|1"), Ctx())
    ok = SENT and "нет в подборке" not in SENT[0] and bool(re.search(r"#\w+", SENT[0]))
    print(("OK   " if ok else "FAIL ") + "2 ig фолбэк с хэштегами", SENT[0][:60] if SENT else "")
    assert ok

    # 3. reels
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|reels|1"), Ctx())
    ok = SENT and "REELS" in SENT[0]
    print(("OK   " if ok else "FAIL ") + "3 reels фолбэк", SENT[0][:60] if SENT else "")
    assert ok

    # 4. реально пустая подборка -> честная ошибка остаётся
    ROW = {"text": "", "parts": "{}", "meta": "{}"}
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|tg|1"), Ctx())
    ok = SENT and "нет в подборке" in SENT[0]
    print(("OK   " if ok else "FAIL ") + "4 пустая подборка: ошибка на месте", SENT)
    assert ok

    # 5. digest в parts заполнен, text пуст
    ROW = {"text": "", "parts": json.dumps({"digest": "🔥 ВЫГОДНО СЕГОДНЯ\nТур в Египет 40 000 ₽"}),
           "meta": "{}"}
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|tg|1"), Ctx())
    ok = SENT and "Египет" in SENT[0]
    print(("OK   " if ok else "FAIL ") + "5 digest из parts", SENT)
    assert ok

    print("\nИТОГ: все тесты прошли")


asyncio.run(main())