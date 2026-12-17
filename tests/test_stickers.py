"""Проверки набора готовых плашек (PNG с прозрачным фоном) и субтитров для рилса.

Запуск: python3 tests/test_stickers.py
"""
import os as _os, sys as _sys, re, tempfile
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT not in _sys.path:
    _sys.path.insert(0, ROOT)

from PIL import Image
import stickers, reel_subs, ideas


def test_stickers_set_transparent_and_sharp():
    with tempfile.TemporaryDirectory() as tmp:
        res = stickers.build_all(tmp)
        files = sorted(f for f in _os.listdir(tmp) if f.endswith(".png"))
        assert len(files) >= 20, files
        assert res["count"] == len(files)
        for fn in files:
            p = _os.path.join(tmp, fn)
            with Image.open(p) as im:
                assert im.mode == "RGBA", (fn, im.mode)
                assert max(im.size) >= 240, (fn, im.size)
                alpha = im.getchannel("A")
                lo, hi = alpha.getextrema()
                assert lo == 0 and hi >= 140, (fn, lo, hi)
                corners = [alpha.getpixel((0, 0)), alpha.getpixel((im.width - 1, 0)),
                           alpha.getpixel((0, im.height - 1)),
                           alpha.getpixel((im.width - 1, im.height - 1))]
                assert max(corners) <= 8, (fn, corners)
                # фон реально прозрачный: плашка с тенью занимает меньше половины кадра,
                # а не заливает прямоугольник целиком
                hist = alpha.histogram()
                see_through = sum(hist[:25])
                assert see_through > 0.25 * im.width * im.height, (fn, see_through)
        # манифест описывает каждый файл
        man = res["manifest"]
        for fn in files:
            assert fn in man, fn
        assert "пиши" in " ".join(man.values()).lower()


def test_stickers_text_key_files_present():
    with tempfile.TemporaryDirectory() as tmp:
        stickers.build_all(tmp)
        names = set(_os.listdir(tmp))
        for need in ("cta_pishi_hochu.png", "foot_sohrani.png", "hand_vazhno.png",
                     "badge_1.png", "badge_5.png", "arrow_down.png", "badge_check.png"):
            assert need in names, need


def test_reel_srt_valid_and_within_duration():
    d = ideas.reel_script_fallback()
    srt = reel_subs.build_srt(d["voice"], duration=18)
    cues = reel_subs.parse_srt(srt)
    assert len(cues) >= 5, cues
    prev_end = 0
    for i, c in enumerate(cues, 1):
        assert c["idx"] == i
        assert c["start"] >= prev_end - 1e-6, c
        assert c["end"] > c["start"], c
        assert c["text"].strip()
        assert len(c["text"]) <= 42, c["text"]
        prev_end = c["end"]
    assert cues[0]["start"] == 0
    assert 17.0 <= cues[-1]["end"] <= 18.01
    assert re.search(r"\d\d:\d\d:\d\d,\d\d\d --> \d\d:\d\d:\d\d,\d\d\d", srt)


def test_reel_srt_short_phrases_and_no_empty():
    srt = reel_subs.build_srt("Раз. Два три. Четыре пять шесть семь восемь девять десять!", duration=10)
    cues = reel_subs.parse_srt(srt)
    assert len(cues) >= 2
    assert all(len(c["text"]) <= 42 for c in cues)
    # пустой текст не должен ломать генерацию
    assert reel_subs.parse_srt(reel_subs.build_srt("", duration=5)) == []


def test_reel_deliverables_written():
    with tempfile.TemporaryDirectory() as tmp:
        out = reel_subs.build_files(tmp, duration=18)
        srt = open(out["srt"], encoding="utf-8").read()
        assert "-->" in srt
        assert _os.path.basename(out["srt"]).endswith(".srt")
        txt = open(out["txt"], encoding="utf-8").read()
        assert "CapCut" in txt or "InShot" in txt
        assert out["cues"] >= 5


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("ok:", t.__name__)
    print(f"все проверки прошли ({len(tests)})")
