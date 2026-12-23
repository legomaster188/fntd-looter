"""Vision checks on real FNTD Legacy frames (tests/frames, tests/money). Run: python -m pytest tests"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter.vision import (MoneyReader, PathHeat, WaveReader, _glyph_boxes, _lines, green_text,  # noqa: E402
                           preview_verdict, sell_button)

MONEY = sorted((ROOT / "tests" / "money").glob("*.png"))
FRAMES = sorted((ROOT / "tests" / "frames").glob("match_*.png"))
SCREENS = ROOT / "tests" / "screens"
WAVES = json.loads((ROOT / "tests" / "frames" / "waves.json").read_text(encoding="utf-8"))      # read by eye
reader, waves = MoneyReader(), WaveReader()


def _read_crop(path):
    img = cv2.imread(str(path))
    mask = green_text(img)
    lines = [ln for ln in _lines(_glyph_boxes(mask, 1.0)) if len(ln) >= 2]
    line = max(lines, key=len)
    return "".join(reader.classify(mask, b)[0] for b in line)


@pytest.mark.parametrize("path", MONEY[1::2], ids=lambda p: p.stem)
def test_money_held_out(path):
    """Crops the glyphs were not built from."""
    assert _read_crop(path) == "$" + path.stem.split("_")[0]


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
def test_money_in_full_frame(path):
    """Every saved match frame has money on screen: it is found and read as a number."""
    img = cv2.imread(str(path))
    got = reader.read(img)
    assert got is not None and got >= 0


def test_money_small_window():
    """The 800x600 window (UI at ~0.62 scale) still reads."""
    small = [p for p in FRAMES if cv2.imread(str(p)).shape[1] < 1000]
    if not small:
        pytest.skip("no small frame saved")
    assert reader.read(cv2.imread(str(small[0]))) is not None


def _money_in(path, size, blur):
    """That money on the HUD of a window of this size, squashed and blurred the way a picture can get."""
    top = np.zeros((300, 1280, 3), np.uint8)
    top[140:190, 510:770] = cv2.imread(str(path))
    if blur:
        top = cv2.GaussianBlur(top, (0, 0), blur)
    img = np.zeros((size[1], size[0], 3), np.uint8)
    img[:size[1] * 300 // 720] = cv2.resize(top, (size[0], size[1] * 300 // 720), interpolation=cv2.INTER_AREA)
    return img


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 720), (1024, 768), (960, 540), (800, 600)], ids=str)
def test_money_is_never_read_as_another_number(size):
    """Digits that touch or fade may make it unreadable, but a part of the number must not pass for all of it."""
    read = {(path.stem, blur): reader.read(_money_in(path, size, blur)) for path in MONEY for blur in (0, 0.8, 1.1)}
    assert {k: got for k, got in read.items() if got not in (None, int(k[0].split("_")[0]))} == {}
    clear = [got for (_, blur), got in read.items() if not blur]
    assert clear.count(None) <= len(clear) * (0 if size[0] >= 960 else 0.5)


def test_money_none_on_black():
    assert reader.read(np.zeros((720, 1280, 3), np.uint8)) is None


def _counter(text):
    wave, total = text.split("/")
    return int(wave), None if total == "∞" else int(total)


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
@pytest.mark.parametrize("width", [None, 960, 1600, 2560], ids=lambda w: f"{w or 'own'} wide")
def test_wave_counter(path, width):
    img = cv2.imread(str(path))
    if width:
        k = width / img.shape[1]
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    assert waves.read(img) == _counter(WAVES[path.stem.split("_")[1]])


def test_wave_counter_on_a_night():
    assert waves.read(cv2.imread(str(SCREENS / "match_night_15x.jpg"))) == (4, 15)
    assert waves.read(cv2.imread(str(SCREENS / "match_night_1x.jpg"))) == (0, 15)


@pytest.mark.parametrize("path", [p for p in sorted(SCREENS.glob("*.jpg")) if "night" not in p.stem], ids=lambda p: p.stem)
def test_no_wave_counter_on_other_screens(path):
    assert waves.read(cv2.imread(str(path))) is None


CARDS = {"17609d4": (911, 205), "950882": (916, 205), "1cd053a": (845, 161), "2dd06fa": (446, 158),       # by eye
         "2770a74": (1089, 176), "1c90a22": (1039, 203), "2f70978": (1012, 230), "6b09e8": (1090, 206)}


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
def test_sell_button_of_an_open_unit_card(path):
    """Eight of the saved frames have a unit's card open."""
    got, want = sell_button(cv2.imread(str(path))), CARDS.get(path.stem.split("_")[1])
    if want is None:
        assert got is None
    else:
        assert abs(got[0] - want[0]) <= 3 and abs(got[1] - want[1]) <= 2


@pytest.mark.parametrize("path", sorted(SCREENS.glob("*.jpg")), ids=lambda p: p.stem)
def test_no_sell_button_on_other_screens(path):
    assert sell_button(cv2.imread(str(path))) is None


@pytest.mark.parametrize("size", [0.75, 1.5, 3])
@pytest.mark.parametrize("name", sorted(set(CARDS) - {"2dd06fa"}))
def test_sell_button_at_other_sizes(name, size):
    """The card is bigger the closer the camera is."""
    x, y = CARDS[name]
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))[y - 40:y + 10, x - 75:x + 25]
    scene = np.full((720, 1280, 3), 70, np.uint8)
    card = cv2.resize(img, None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_LINEAR)
    scene[100:100 + card.shape[0], 300:300 + card.shape[1]] = card
    x, y = sell_button(scene)
    assert abs(x - (300 + 75 * size)) <= 3 * size and abs(y - (100 + 40 * size)) <= 2 * size


def test_preview_verdict_tints():
    rng = np.random.default_rng(1)
    before = rng.integers(40, 90, (720, 1280, 3)).astype(np.uint8)
    green = before.copy()
    green[300:420, 580:700, 1] = np.clip(green[300:420, 580:700, 1].astype(int) + 60, 0, 255)
    red = before.copy()
    red[300:420, 580:700, 2] = np.clip(red[300:420, 580:700, 2].astype(int) + 60, 0, 255)
    assert preview_verdict(before, green, 640, 360, 50) == "green"
    assert preview_verdict(before, red, 640, 360, 50) == "red"
    assert preview_verdict(before, before, 640, 360, 50) is None


def test_path_heat_prefers_motion():
    heat = PathHeat()
    base = np.full((720, 1280, 3), 60, np.uint8)
    for i in range(10):
        f = base.copy()
        x = 100 + i * 100
        f[500:540, x:x + 40] = 220          # something walking along y ~ 0.72
        heat.add(f)
    assert heat.score(0.5, 0.72) > heat.score(0.5, 0.2)
