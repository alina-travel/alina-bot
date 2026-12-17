"""Субтитры (SRT) для рилса: крупные короткие фразы, которые вставляются в CapCut / InShot.

Сценарий берётся из ideas.reel_script_fallback() — тот самый рилс «на телефон за 5 минут».
"""
import os, re

MAX_WORDS = 5      # слов в одной плашке субтитров
MAX_CHARS = 34     # символов в одной плашке
MIN_CUE = 0.45     # минимальная длительность плашки, сек


def _split_sentences(text):
    parts = re.split(r"(?<=[.!?…])\s+|\n+", (text or "").strip())
    return [p.strip() for p in parts if p and p.strip(" .,!?…-")]


def _split_clauses(sent):
    """Режем предложение по запятым/тире — там, где человек и так делает паузу.

    Знаки остаются в тексте: запятая — в конце фразы, тире — в начале следующей.
    """
    out, prev, dash = [], 0, False
    for m in re.finditer(r",\s+|\s+[—–]\s+|;\s+", sent):
        piece = sent[prev:m.start()].strip()
        sep = m.group()
        if piece:
            if dash:
                piece = "— " + piece
            if sep.lstrip().startswith(","):
                piece += ","
            out.append(piece)
        dash = "—" in sep or "–" in sep
        prev = m.end()
    tail = sent[prev:].strip()
    if tail:
        out.append(("— " + tail) if dash else tail)
    return out


def _chunk(words, max_words=MAX_WORDS, max_chars=MAX_CHARS):
    """Делим слова на максимально ровные куски — без хвоста из одного слова."""
    full = " ".join(words)
    if len(words) <= max_words and len(full) <= max_chars:
        return [full]
    n = len(words)
    k = max(1, -(-n // max_words), -(-len(full) // max_chars))
    out, i = [], 0
    for j in range(k):
        left_chunks = k - j
        size = -(-(n - i) // left_chunks)
        out.append(" ".join(words[i:i + size]))
        i += size
    return [o for o in out if o]


def split_phrases(text, max_words=MAX_WORDS, max_chars=MAX_CHARS):
    """Режем текст на короткие фразы по 2–5 слов — как читают субтитры в рилсах."""
    out = []
    for sent in _split_sentences(text):
        clauses = _split_clauses(sent)
        # короткие обрывки («Море», «и всё») приклеиваем к соседней части
        merged = []
        for cl in clauses:
            if merged and len((merged[-1] + " " + cl).split()) <= max_words \
                    and len(merged[-1] + " " + cl) <= max_chars:
                merged[-1] = merged[-1] + " " + cl
            else:
                merged.append(cl)
        for cl in merged:
            out.extend(_chunk(cl.split(), max_words, max_chars))
    return out


def _ts(sec):
    sec = max(0.0, sec)
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def time_cues(phrases, duration=18.0):
    """Раскладываем фразы по времени пропорционально длине, с одинаковым «дыханием»."""
    if not phrases:
        return []
    weights = [max(1.0, len(p)) for p in phrases]
    total = sum(weights)
    # оставляем по 0.12 с паузы в конце каждой фразы, чтобы плашки не липли друг к другу
    gap = min(0.12, 0.35 * duration / len(phrases)) if len(phrases) > 1 else 0.0
    usable = duration - gap * (len(phrases) - 1)
    cues, t = [], 0.0
    for i, (ph, w) in enumerate(zip(phrases, weights)):
        dur = max(MIN_CUE, usable * w / total)
        start, end = t, t + dur
        cues.append({"start": start, "end": end, "text": ph})
        t = end + gap
    # подгоняем конец последней фразы ровно под длительность ролика
    last = cues[-1]
    if last["end"] > duration or last["end"] < duration - 0.6:
        scale = duration / cues[-1]["end"]
        for c in cues:
            c["start"] *= scale
            c["end"] *= scale
    return cues


def build_srt(text, duration=18.0, phrases=None):
    """Готовый SRT-текст. Пустой текст → пустая строка (не ошибка)."""
    ph = phrases if phrases is not None else split_phrases(text)
    cues = time_cues(ph, duration)
    blocks = []
    for i, c in enumerate(cues, 1):
        blocks.append(f"{i}\n{_ts(c['start'])} --> {_ts(c['end'])}\n{c['text']}\n")
    return "\n".join(blocks)


def parse_srt(srt):
    cues = []
    for block in (srt or "").strip().split("\n\n"):
        lines = [l for l in block.strip().splitlines() if l.strip()]
        if len(lines) < 3:
            continue
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[1])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        cues.append({"idx": int(lines[0]), "start": start, "end": end,
                     "text": "\n".join(lines[2:]).strip()})
    return cues


TEMPLATE_VOICE = (
    "Смотри, что нашла на сегодня. Море, отель у самого пляжа, перелёт и страховка — "
    "всё включено. Цена такая не каждый день. Мест по ней мало — пиши «хочу» в личку, "
    "подберу под твои даты."
)

TEMPLATE_CAPTION = (
    "Если собиралась на море в этом сезоне — посмотри цену 👀\n\n"
    "Включено: перелёт, отель, трансфер, страховка (багаж — по тарифу).\n"
    "Мест по этой цене немного. Пиши «хочу» в личку — подберу под твои даты 💌"
)

TEMPLATE_TAGS = "#море #горящиеТуры #отпуск #путешествия #туризм #отдых #кудапоехать #путёвки"

HELP_TXT = """КАК ВСТАВИТЬ СУБТИТРЫ В РИЛС (телефон, 5 минут)
====================================================

Файл субтитров: reels_nadpisi.srt — фразы уже короткие (2–4 слова) и со временем.

CAPCUT (бесплатно, iPhone и Android)
 1. «Новый проект» → выбери видео с телефона.
 2. Внизу «Текст» → «Импорт субтитров» (в некоторых версиях: «Субтитры» → «Импорт SRT»).
 3. Выбери reels_nadpisi.srt — плашки встанут на свои секунды сами.
 4. Нажми на любую плашку → стиль: белый жирный шрифт, чёрная обводка 8–10,
    размер 60–70, положение ниже центра (чтобы не закрывать лицо).
 5. «Применить ко всем» → экспорт 1080p.

INSHOT (бесплатно)
 1. Новый проект → видео → «Текст» → «Субтитры» → «Импорт SRT» → выбрать файл.
 2. Стиль: белый жирный, чёрная обводка, размер ~65, внизу кадра.
 3. Экспорт 1080p.

ЕСЛИ В ТВОЕЙ ВЕРСИИ ПРИЛОЖЕНИЯ НЕТ ИМПОРТА SRT
 Открой reels_nadpisi.srt в заметках или блокноте — там каждая фраза со своим временем
 (00:00:01,812 --> 00:00:02,779). Добавляй текст вручную по этим секундам.

ЧТО ГОВОРИТЬ И СНИМАТЬ (селфи + скринкаст карточки тура, всё на телефон)
 0–3 с   Селфи крупно, лицо в кадре: «Смотри, что нашла на сегодня».
 3–8 с   Скринкаст карточки тура: зажми экран, покажи отель и цену.
 8–14 с  Селфи: «Море, отель у пляжа, перелёт и страховка — всё включено».
 14–18 с Селфи: «Мест по этой цене мало — пиши "хочу" в личку, подберу под твои даты».

ТЕКСТ НА ЭКРАНЕ (если без субтитров — одной строкой вверху кадра)
 МОРЕ | ЦЕНА ДНЯ | ПИШИ «ХОЧУ» В ЛИЧКУ

ПОДПИСЬ К РОЛИКУ (скопируй в описание)
 {caption}

 {hashtags}

ПЛАШКИ ПОВЕРХ ВИДЕО
 В папке stickers/ лежат готовые PNG с прозрачным фоном: «ЦЕНА ДНЯ», «МЕСТ МАЛО»,
 «ПИШИ В ЛИЧКУ» и рукописные подписи. В CapCut/InShot: «Наложение» → «Добавить фото» →
 выбрать PNG → поставить на 3–5 секунд.
"""


def build_files(out_dir, duration=18.0, script=None, prefix="reels"):
    """Пишем рядом SRT и шпаргалку «как вставить». Возвращает пути."""
    os.makedirs(out_dir, exist_ok=True)
    voice = (script or {}).get("voice") or TEMPLATE_VOICE
    srt_path = os.path.join(out_dir, f"{prefix}_nadpisi.srt")
    txt_path = os.path.join(out_dir, f"{prefix}_kak_vstavit.txt")
    srt = build_srt(voice, duration)
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write(srt)
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(HELP_TXT.format(caption=TEMPLATE_CAPTION, hashtags=TEMPLATE_TAGS))
    return {"srt": srt_path, "txt": txt_path, "cues": len(parse_srt(srt))}


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    res = build_files(out)
    print("SRT:", res["srt"], "| фраз:", res["cues"])
    print("Шпаргалка:", res["txt"])
