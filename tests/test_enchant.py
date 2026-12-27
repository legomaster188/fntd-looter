"""The game's Enchant page (looter/enchant.py), drawn like the real one (enchant_page.py). An enchant that is rolled away there is gone, and right
beside it Souls cost Robux, so the app has to leave it alone."""
import sys
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from enchant_page import Enchants  # noqa: E402
from looter import bot as B, config, enchant  # noqa: E402

SIZES = [(1280, 720), (1024, 576), (1920, 1009), (816, 638), (3440, 1377), (683, 705), (1561, 720), (2340, 1080)]
of_size = pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
PICTURES = sorted(path for folder in ("screens", "frames", "phone", "nights", "boxes", "open_cards") for path in (ROOT / "tests" / folder).glob("*.*g"))


@pytest.mark.parametrize("path", PICTURES, ids=lambda p: f"{p.parent.name} {p.stem}")
def test_no_other_page_is_that_one(path):
    assert not enchant.is_open(cv2.imread(str(path)))


@of_size
def test_the_page_is_a_screen_of_its_own(size):
    """It lies over the lobby, and the lobby's button can still be seen beside it. By that it would walk to an elevator."""
    page = Enchants(size)
    assert B.classify(page.image(), B.Templates())[0] == "enchant"
    img = page.image()                                 # the game has made another page of it before
    (x0, y0), (x1, y1) = (tuple(round(v) for v in page.to(x, y)) for x, y in ((20, -10), (200, 60)))
    img[y0:y1, x0:x1] = 90
    assert B.classify(img, B.Templates())[0] == "enchant"


@of_size
@pytest.mark.parametrize("has", ["Shadow", "Puppet's Nightmare"])
def test_the_question_is_no_end_screen(size, has):
    """Its YES is green, as the one for Play Again is. That gets pressed at any time, and here it would roll a rare one away."""
    page = Enchants(size, has)
    page.asks_at = 0.0
    screen, hits = B.classify(page.image(), B.Templates())
    assert screen == "enchant" and "yes" not in hits


class Win:
    hwnd = 7

    def __init__(self, page):
        self.page = page

    def client_rect(self):
        return 0, 0, *self.page.size

    def minimized(self):
        return False


class Hands:
    """Whatever it does there is too much."""

    def __init__(self):
        self.did = []

    def focus(self, hwnd):
        return True

    def covered(self, x, y):
        return False

    def __getattr__(self, name):
        return lambda *a, **more: self.did.append((name, *a))


def goes_on(monkeypatch, page, seconds=60.0):
    """An account that plays, and walks to the elevator if it can, while that page is open. (what it says about itself, what it has done there)"""
    monkeypatch.setattr(B.system, "grab", lambda win: page.image())
    monkeypatch.setattr(B.time, "sleep", lambda s: setattr(page, "now", page.now + s))
    monkeypatch.setattr(B.time, "monotonic", lambda: page.now)
    monkeypatch.setattr(B, "KEEP_AWAKE_S", 1e9)        # a key now and then, so that the game doesn't throw you out
    page.now = max(page.now, 100.0)
    bot, hands = B.Bot(Win(page), {**config.DEFAULTS, "elevator": True, "lift": "night"}, lambda who, text: None), Hands()
    end = page.now + seconds
    while page.now < end:
        bot.observe()
        if bot.wants_hands(page.now):
            bot.act(hands, page.now)
        page.now += 0.3
    return bot.state(), hands.did


def test_leaves_it_alone(monkeypatch):
    page = Enchants(has="Shadow")
    assert goes_on(monkeypatch, page) == ("On the Enchant page", []) and not page.did


def test_what_you_press_yourself_stays_up_to_you(monkeypatch):
    """You press ENCHANT, and think about the question for a while."""
    page = Enchants(has="Shadow")
    page.now = 100.0
    page.click(*page.to(*page.ENCHANT[:2]))
    assert goes_on(monkeypatch, page) == ("On the Enchant page", [])
    assert [what for _, what in page.did] == ["ENCHANT"] and page.has == "Shadow" and page.asks_at is not None
