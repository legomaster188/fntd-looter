"""Vision checks on real FNTD Legacy frames (tests/frames, tests/money). Run: python -m pytest tests"""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter.vision import MoneyReader, PathHeat, _glyph_boxes, _lines, green_text, preview_verdict  # noqa: E402

MONEY = sorted((ROOT / "tests" / "money").glob("*.png"))
FRAMES = sorted((ROOT / "tests" / "frames").glob("match_*.png"))
reader = MoneyReader()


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


def test_money_none_on_black():
    assert reader.read(np.zeros((720, 1280, 3), np.uint8)) is None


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
