"""Пост по теме: 3 части + картинки; ИИ молчит -> кнопка «Попробовать снова»."""
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)
import ast, asyncio, re, time, os
import ideas, carousel

SRC = open(_os.path.join(ROOT, "bot.py"), encoding="utf-8").read()
TREE = ast.parse(SRC)
NAMES = {"ct_generate", "_send_post_pics", "_ai_failed", "_retry_kb", "_is_kids", "_post_all_text",
         "pics_cb", "retry_cb", "_ct_state", "_send_photos", "_strip_aviasales", "fix_links",
         "_split_for_tg"}
nodes = [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in NAMES]
nodes += [n for n in TREE.body if isinstance(n, ast.Assign)
          and any(getattr(t, "id", "") in ("_KIDS_WORDS", "AVIASALES_RE") for t in n.targets)]

SENT, PHOTOS = [], []


class FakeBot:
    async def send_message(self, chat, text, reply_markup=None, **kw):
        SENT.append((text, reply_markup))

    async def send_media_group(self, chat, media):
        PHOTOS.append(len(media))


class Ctx:
    bot = FakeBot()
    user_data = {}


class Upd:
    effective_chat = type("C", (), {"id": 7})()
    message = None
    callback_query = None


async def _noop(*a, **k):
    pass

TG = "Крючок про детей\n" + "Вход в море пологий, песок. Есть детское меню и тихий номер на первом этаже. " * 5
IG = "Инста крючок\n" + "Детский клуб с 4 лет, анимация, няня платно, тень и зонтики. " * 6
ANSWER = (f"✈️ TELEGRAM\n{TG}\n\n📱 INSTAGRAM — ПОСТ\n{IG}\n\n🖼 INSTAGRAM — КАРУСЕЛЬ\n"
          "СЛАЙД 1: Отель с детьми без ошибок\n"
          "СЛАЙД 2: Море\n- Пологий вход\n- Песок\n"
          "СЛАЙД 3: Питание\n- Всё включено\n- Детское меню всегда есть\n"
          "СЛАЙД 4: Финал — что сделать\n- Напиши «море» и даты\n"
          "ПОДПИСЬ: Сохрани, чтобы не потерять.\n\n#️⃣ ХЭШТЕГИ\n#a #b #c #d #e")
MODE = {"ai": "ok"}


async def fake_ai(msgs, temp=0.8, **k):
    if MODE["ai"] == "down":
        raise RuntimeError("down")
    return ANSWER

NS = {"re": re, "os": os, "time": time, "asyncio": asyncio, "ideas": ideas, "carousel": carousel,
      "ai": fake_ai, "_typing": _noop, "is_admin": lambda u: True, "STYLE_EXAMPLES": "",
      "AVIASALES_MARKER": "", "CONTENT_POST_KB": "KB", "CONTENT_KB": "KB",
      "ChatAction": type("A", (), {"UPLOAD_PHOTO": "p"}),
      "InputMediaPhoto": lambda media, caption="": media,
      "InlineKeyboardMarkup": lambda rows: ("IKM", rows),
      "InlineKeyboardButton": lambda text, callback_data=None: (text, callback_data),
      "log": type("L", (), {"warning": staticmethod(lambda *a: None)})()}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "bot.py", "exec"), NS)


def flat(x):
    return str(x)


async def main():
    ctx = Ctx()
    await NS["ct_generate"](Upd(), ctx, "Отель с детьми")
    texts = [t for t, _ in SENT]
    assert any(t.startswith("✈️ TELEGRAM") for t in texts), texts
    assert any(t.startswith("📱 INSTAGRAM — ПОСТ") for t in texts)
    assert any("КАРУСЕЛЬ (текст по слайдам)" in t for t in texts)
    allt = "\n".join(texts).lower()
    assert "детское меню — уточню у туроператора" in allt, allt[:500]
    assert "детское меню всегда" not in allt
    assert PHOTOS and PHOTOS[0] >= 3, PHOTOS
    assert "pics|post" in flat(SENT[-1][1])
    print("OK 1 пост: 3 части, картинки, без обещаний про меню")

    PHOTOS.clear()
    class Q:
        data = "pics|post"
        message = type("M", (), {"chat_id": 7})()
        async def answer(self, *a, **k): pass
    u = Upd(); u.callback_query = Q()
    await NS["pics_cb"](u, ctx)
    assert PHOTOS, "другие картинки не пришли"
    print("OK 2 «Другие картинки»")

    SENT.clear(); MODE["ai"] = "down"
    await NS["ct_generate"](Upd(), ctx, "Вьетнам зимой")
    assert len(SENT) == 1 and "не ответил" in SENT[0][0] and "retry|go" in flat(SENT[0][1])
    assert "INSTAGRAM" not in SENT[0][0]
    print("OK 3 ИИ молчит: без шаблона, кнопка повтора")

    SENT.clear(); MODE["ai"] = "ok"
    Q.data = "retry|go"
    await NS["retry_cb"](u, ctx)
    assert any(t.startswith("✈️ TELEGRAM") for t, _ in SENT)
    assert "retry" not in ctx.user_data["ct"]
    print("OK 4 «Попробовать снова» делает пост")
    print("\nИТОГ: все тесты прошли")

asyncio.run(main())
