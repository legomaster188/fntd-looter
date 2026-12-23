"""Windows of every shape: the end screen, the night picker and Roblox's own pop-up have to be recognized in all of them, and
nothing else may be taken for them. The first tester played in a small window, where Play Again was never pressed."""
import sys
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
from looter import bot as B  # noqa: E402
from looter.vision import Templates  # noqa: E402

T = Templates()
SHAPES = pytest.mark.parametrize("size", shapes.WINDOWS, ids=lambda s: "%dx%d" % s)
TEXTS = ("width", "height")                 # what holds the size of a text back isn't known, so it has to work with both


def _at_yes(hit, size):
    x, y = hit.center
    return abs(x / size[0] - 0.425) < 0.02 and abs(y / size[1] - 0.84) < 0.02


@SHAPES
@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
def test_the_end_screen(size, won):
    for how in TEXTS:
        screen, hits = B.classify(shapes.end(*size, how, won=won), T)
        assert screen == "end" and _at_yes(hits["yes"], size), how
        assert ("you_lost" in hits) is not won, how


@pytest.mark.parametrize("missing", ["title", "again", "yes"])
def test_the_end_screen_with_a_part_that_looks_different(missing):
    """What it looks like after a win isn't known for sure: any two of the three have to do."""
    shown = [p for p in ("title", "again", "yes") if p != missing]
    for size in shapes.WINDOWS[::3]:
        screen, hits = B.classify(shapes.end(*size, shown=shown), T)
        assert screen == "end" and _at_yes(hits["yes"], size), size


@SHAPES
def test_the_night_picker(size):
    for how in TEXTS:
        assert B.classify(shapes.choose(*size, how), T)[0] == "choose", how
        assert B.classify(shapes.votes(*size, how), T)[0] == "votes", how


@pytest.mark.parametrize("path", sorted((ROOT / "tests").glob("*/match_*.*")) + sorted((ROOT / "tests" / "screens").glob("lo*.jpg")),
                         ids=lambda p: p.stem)
def test_nothing_else_is_taken_for_them(path):
    img = cv2.imread(str(path))
    for size in shapes.WINDOWS[::4] + [(1920, 1017)]:
        assert B.classify(cv2.resize(img, size, interpolation=cv2.INTER_AREA), T)[0] not in ("end", "choose", "votes"), size


@SHAPES
def test_the_popup_has_the_same_size_in_every_window(size):
    match = cv2.resize(cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg")), size)
    assert "join_event" not in B.classify(match, T)[1]
    for scale in (1, 1.25, 1.5):                                    # Windows can show everything bigger
        if 426 * scale < size[1]:
            hit = B.classify(shapes.popup(match, size=scale), T)[1].get("join_event")
            assert hit, scale
            assert abs(hit.center[0] - size[0] / 2) < 8 and abs(hit.scale - scale) < 0.1, scale


def test_the_popup_in_a_real_small_window():
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_2dd06fa.png"))
    hit = B.classify(img, T)[1]["join_event"]
    assert abs(hit.center[0] - 400) < 5 and abs(hit.scale - 1) < 0.05
