"""Screen classification on real frames, and the match logic against a fake window and fake hands."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import bot as B  # noqa: E402
from looter.vision import Templates  # noqa: E402

SCREENS = sorted((ROOT / "tests" / "screens").glob("*.jpg"))
FRAMES = sorted((ROOT / "tests" / "frames").glob("match_*.png"))
T = Templates()


@pytest.mark.parametrize("path", SCREENS, ids=lambda p: p.stem)
def test_classify_screens(path):
    want = path.stem.split("_")[0]
    got, hits = B.classify(cv2.imread(str(path)), T)
    assert got == want
    if want == "end":
        assert "yes" in hits and "you_lost" in hits


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
def test_classify_live_matches(path):
    """All 22 windows were mid-match (most with Roblox's Join Event pop-up up)."""
    got, hits = B.classify(cv2.imread(str(path)), T)
    assert got == "match"
    assert hits["speed"][0] == "1.5x"


def test_speed_reads_1x():
    _, hits = B.classify(cv2.imread(str(ROOT / "tests" / "screens" / "match_night_1x.jpg")), T)
    assert hits["speed"][0] == "1x"


def test_popup_found_over_end_screen():
    _, hits = B.classify(cv2.imread(str(ROOT / "tests" / "screens" / "match_popup_over_end.jpg")), T)
    assert "join_event" in hits


def test_map_signature_tells_maps_apart():
    a = B.map_signature(cv2.imread(str(FRAMES[0])))
    b = B.map_signature(cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg")))
    assert B.same_map(a, a) < 1
    assert B.same_map(a, b) > B.MAP_MATCH


# ---------------------------------------------------------------- the match, simulated

class FakeWin:
    hwnd = 0x1234

    def client_rect(self):
        return 0, 0, 1280, 720


class FakeHands:
    def __init__(self, world):
        self.world, self.events = world, []

    def focus(self, hwnd):
        return True

    def move(self, x, y):
        self.world.cursor = (x, y)

    def click(self, x=None, y=None):
        if x is not None:
            self.move(x, y)
        self.events.append(("click", self.world.cursor))
        self.world.on_click()

    def key(self, k):
        assert k != "X"
        self.events.append(("key", k))
        self.world.on_key(k)


class World:
    """A 1280x720 map: spots left of x=500 are red, the rest green; slot prices fixed;
    upgrades cost $300 on a selected unit."""
    PRICES = {"1": 200, "2": 800}

    def __init__(self, money):
        self.money, self.cursor, self.holding, self.selected = money, (0, 0), None, False
        self.base = np.full((720, 1280, 3), 70, np.uint8)
        self.cap = {"1": 3, "2": 9}
        self.down = {"1": 0, "2": 0}

    def frame(self):
        img = self.base.copy()
        if self.holding and self.money >= self.PRICES[self.holding]:
            x, y = self.cursor
            ch = 2 if x < 500 else 1
            img[max(0, y - 60):y + 60, max(0, x - 60):x + 60, ch] += 60
        return img

    def on_key(self, k):
        if k in self.PRICES:
            self.holding = k
        elif k == "Q":
            self.holding, self.selected = None, False
        elif k == "E" and self.selected and self.money >= 300:
            self.money -= 300

    def on_click(self):
        k = self.holding
        if k and self.money >= self.PRICES[k] and self.cursor[0] >= 500 and self.down[k] < self.cap[k]:
            self.money -= self.PRICES[k]
            self.down[k] += 1
            self.holding = None
        elif not k:
            self.selected = True


@pytest.fixture
def sim(monkeypatch):
    world = World(money=1000)
    monkeypatch.setattr(B.capture, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": ["1", "2"], "upgrade": True, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    return bot, world, FakeHands(world)


def test_places_only_on_green_and_learns_prices(sim):
    bot, world, hands = sim
    for _ in range(4):
        bot._play(hands, now=0.0)
        bot.frame = world.frame()
    assert world.down["2"] >= 1                     # the dearer affordable unit first, once its price is known
    assert all(u.fx * 1280 >= 500 for u in bot.match.units)    # never on a red spot
    assert bot.match.slots["2"].price == 800 or bot.match.slots["1"].price == 200
    assert ("key", "X") not in hands.events


def test_slot_cap_is_noticed(sim):
    bot, world, hands = sim
    world.money = 100000
    world.cap["2"] = 1
    for i in range(12):
        bot._play(hands, now=float(i * 10))
        bot.frame = world.frame()
    assert bot.match.slots["2"].capped
    assert world.down["1"] == 3                      # the other slot keeps going to its own cap


def test_upgrade_counts_only_when_money_drops(sim):
    bot, world, hands = sim
    u = B.Unit(0.6, 0.4, "1", last_cost=200)
    bot._upgrade(hands, u, world.money, now=0.0)
    assert u.level == 2 and u.last_cost == 300
    world.money = 50
    bot._upgrade(hands, u, 50, now=1.0)
    assert u.level == 2 and u.short_at == 50


def test_end_screen_presses_yes(sim):
    bot, world, hands = sim
    hit = B.__dict__  # noqa: F841
    from looter.vision import Hit
    bot.screen, bot.hits = "end", {"yes": Hit(474, 589, 140, 32, 1.0), "you_lost": Hit(0, 0, 1, 1, 1.0)}
    bot._end(hands, now=0.0)
    assert hands.events[-1] == ("click", (544, 605))
    assert bot.stats["losses"] == 1


def test_places_even_when_the_tint_cannot_be_seen(sim, monkeypatch):
    """If the real game's range ball is too faint to read, clicks still place and the money drop decides."""
    bot, world, hands = sim
    monkeypatch.setattr(B, "preview_verdict", lambda *a, **k: None)
    for i in range(3):
        bot._play(hands, now=float(i * 10))
        bot.frame = world.frame()
    assert sum(world.down.values()) >= 1
    assert sum(1 for e in hands.events if e[0] == "click") <= 3 * (B.BLIND_TRIES + 1)
