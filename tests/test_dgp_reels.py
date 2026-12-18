"""Кнопка «🎬 Сценарий Reels» в подборке дня должна давать настоящий сценарий."""
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)

import ast, asyncio, json, re, sys

pass
import ideas

SRC = open(_os.path.join(ROOT, "bot.py"), encoding="utf-8").read()
TREE = ast.parse(SRC)
NAMES = {"digest_part_cb", "_digest_reel_brief", "_send_reel_script", "_reel_plain", "_is_kids", "_ai_failed", "_retry_kb", "_reel_variant_kb", "_send_reel_part", "reel_variant_cb",
         "_ct_state", "_split_parts", "_part_header_re", "_header_tail", "_part_fallback"}
nodes = [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
         and n.name in NAMES]
nodes += [n for n in TREE.body if isinstance(n, ast.Assign)
          and any(getattr(t, "id", "") in ("_PART_KW", "_PART_TITLES", "_KIDS_WORDS") for t in n.targets)]

SENT = []
ROW = {}
AI_CALLS = []


class FakeBot:
    async def send_message(self, chat, text, **kw):
        SENT.append((text, kw))


class FakeCon:
    def execute(self, *a):
        return self

    def fetchone(self):
        return ROW

    def close(self):
        pass


async def fake_ai(msgs, temp=0.7, **kw):
    AI_CALLS.append(msgs)
    return ("ЗАГОЛОВОК: Турция дешевле, чем кажется\n"
            "ХУК (0–3 с): Смотри, сколько стоит неделя в Турции\n"
            "ТРИГГЕР: Цены растут ближе к дате\n"
            "КАДР 1 (0–3 с): Селфи, говоришь хук\n"
            "КАДР 2 (3–8 с): Скринкаст карточки тура\n"
            "КАДР 3 (8–14 с): Селфи: что включено\n"
            "КАДР 4 (14–18 с): Призыв в личку\n"
            "ТЕКСТ НА ЭКРАНЕ: Турция | 55 000 ₽ | пиши «хочу»\n"
            "ЧТО СКАЗАТЬ: Неделя в Турции стоит как кофе с собой. Пиши в личку.\n"
            "ПОДПИСЬ: Если собиралась на море — посмотри цену. Пиши «хочу» в личку.\n"
            "ХЭШТЕГИ: #турция #море #отпуск")


class Ctx:
    bot = FakeBot()
    user_data = {}
    args = []


async def _noop(*a, **kw):
    pass


NS = {"InlineKeyboardMarkup": lambda rows: rows, "InlineKeyboardButton": lambda *a, **k: a,
      "re": re, "Update": object, "ideas": ideas, "json": json, "ai": fake_ai, "is_admin": lambda u: True,
      "db": lambda: FakeCon(), "CONTENT_POST_KB": "KB", "_typing": _noop,
      "_split_for_tg": lambda t: [t],
      "log": type("L", (), {"warning": staticmethod(lambda *a: None),
                            "debug": staticmethod(lambda *a: None)})()}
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
        self.message = None


META = {"kind": "all", "country": "all", "groups": [
    {"country": "Турция", "hotels": [
        {"stars": 4, "hotel": "Rixos Sun", "resort": "Анталья", "price": 55000,
         "price_note": "на двоих", "nights": 7, "meal": "всё включено",
         "date_from": "2026-05-12"}]}]}


async def main():
    global ROW
    # 1) обычная подборка: кнопка reels -> структурный сценарий по фактам
    ROW = {"text": "🔥 ВЫГОДНО СЕГОДНЯ", "parts": json.dumps({"digest": "x"}), "meta": json.dumps(META)}
    SENT.clear(); AI_CALLS.clear()
    await NS["digest_part_cb"](Upd("dgp|reels|1"), Ctx())
    txt = SENT[0][0] if SENT else ""
    flat = re.sub(r"<[^>]+>", "", txt)
    fl = flat.lower()
    ok = all(k in fl for k in ("заголовок", "хук", "триггер", "кадры", "текст на экране",
                               "что сказать", "подпись", "#турция"))
    print(("OK   " if ok else "FAIL ") + "1 структурный сценарий", flat[:120].replace("\n", " | "))
    assert ok
    ok = AI_CALLS and "Rixos Sun" in AI_CALLS[0][1]["content"] and "55000" in AI_CALLS[0][1]["content"]
    print(("OK   " if ok else "FAIL ") + "2 факты тура ушли в промпт", AI_CALLS[0][1]["content"][:120].replace("\n", " | ") if AI_CALLS else "")
    assert ok

    # 3) ИИ упал -> фолбэк по фактам, тоже структурный
    async def down(*a, **kw):
        raise RuntimeError("ai down")
    NS["ai"] = down
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|reels|1"), Ctx())
    flat = re.sub(r"<[^>]+>", "", SENT[0][0])
    fl3 = flat.lower()
    ok = all(k in fl3 for k in ("заголовок", "хук", "триггер", "кадры", "текст на экране",
                                "что сказать", "подпись")) and bool(re.search(r"#\w+", flat)) and "rixos sun" in fl3
    print(("OK   " if ok else "FAIL ") + "3 ИИ упал: фолбэк-сценарий", flat[:100].replace("\n", " | "))
    assert ok

    # 4) в сценарии нет «замков из песка» и прочего реквизита
    ok = not any(w in flat.lower() for w in ("замок", "замк", "на берегу", "актёр", "актер", "реквизит"))
    print(("OK   " if ok else "FAIL ") + "4 без сложных съёмок")
    assert ok

    # 5) подборка без туров -> старый фолбэк, не падаем
    NS["ai"] = fake_ai
    ROW = {"text": "🔥 ВЫГОДНО СЕГОДНЯ\n1. Rixos 55 000 ₽", "parts": "{}", "meta": "{}"}
    SENT.clear()
    await NS["digest_part_cb"](Upd("dgp|reels|1"), Ctx())
    ok = SENT and "REELS" in SENT[0][0] and "Rixos" in SENT[0][0]
    print(("OK   " if ok else "FAIL ") + "5 без туров в мете — фолбэк", SENT[0][0][:60].replace("\n", " | ") if SENT else "")
    assert ok

    print("\nИТОГ: все тесты прошли")


asyncio.run(main())