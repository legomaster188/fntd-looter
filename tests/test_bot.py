"""Screen classification on real frames, and the match logic against a fake window and fake hands."""
import ast
import itertools
import math
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import night_page  # noqa: E402
import shapes  # noqa: E402
from looter import bot as B, camera, config, inputs, layout, vision  # noqa: E402
from looter.vision import Card, Hit, Templates, unit_card  # noqa: E402

SCREENS = sorted((ROOT / "tests" / "screens").glob("*.jpg"))
FRAMES = sorted((ROOT / "tests" / "frames").glob("match_*.png"))
T = Templates()


@pytest.mark.parametrize("path", SCREENS, ids=lambda p: p.stem)
def test_classify_screens(path):
    want = path.stem.split("_")[0]
    got, hits = B.classify(cv2.imread(str(path)), T)
    assert got == want
    if want == "end":
        assert "yes" in hits and ("you_lost" in hits) is ("won" not in path.stem)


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
    assert "popup" in hits


def test_map_signature_tells_maps_apart():
    a = B.map_signature(cv2.imread(str(FRAMES[0])))
    b = B.map_signature(cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg")))
    assert B.same_map(a, a) < 1
    assert B.same_map(a, b) > B.MAP_MATCH


# ---------------------------------------------------------------- the match, simulated

class FakeWin:
    hwnd, hidden = 0x1234, False

    def client_rect(self):
        return 0, 0, 1280, 720

    def minimized(self):
        return self.hidden


def turn(bot, hands, now):
    """What the runner does each round: the mouse goes to the bot only when it has something to do."""
    if bot.wants_hands(now):
        bot.act(hands, now)
        return True
    return False


class FakeHands:
    def __init__(self, world):
        self.world, self.events = world, []

    def focus(self, hwnd):
        self.focused = getattr(self, "focused", 0) + 1
        return True

    def move(self, x, y):
        self.world.cursor = (x, y)

    def click(self, x=None, y=None):
        if x is not None:
            self.move(x, y)
        self.events.append(("click", self.world.cursor))
        self.world.on_click()

    def covered(self, x, y):
        return False

    def notices(self):
        pass

    def key(self, k, hold=0.05):
        assert k != "X"
        self.events.append(("key", k))
        self.world.held = hold
        self.world.on_key(k)

    def sell(self, is_open):
        """X. Without a card only what looks for those that are out of sight may press it, and then mostly nothing comes of it."""
        if is_open():
            self.events.append(("key", "X" if getattr(self.world, "open", True) else "X in vain"))
            self.world.on_key("X")
            return True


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
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": ["1", "2"], "upgrade": True, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    return bot, world, FakeHands(world)


def test_places_only_on_green_and_learns_prices(sim):
    """Until two units stand, one that it knows it can pay for comes first: the other one could cost too much, and to find that out takes
    time in which nothing gets placed. Once it knows both, the dearer one that it can pay for comes first."""
    bot, world, hands = sim
    world.money, order = 1600, []
    for i in range(6):
        before = dict(world.down)
        turn(bot, hands, float(i))
        order += [k for k in world.down if world.down[k] > before[k]]
        bot.frame = world.frame()
        world.money = 1000 if len(order) == 3 else world.money
    assert order[:4] == ["1", "1", "2", "2"]
    assert all(u.fx * 1280 >= 500 for u in bot.match.units)    # never on a red spot
    assert bot.match.slots["2"].price == 800 and bot.match.slots["1"].price == 200
    assert ("key", "X") not in hands.events


@pytest.mark.parametrize("nth", range(1, 7))
def test_a_step_ends_when_the_window_gets_another_shape_meanwhile(sim, monkeypatch, nth):
    """A phone was turned upright while it placed a unit, and that ended in an error: it looked for what was at a place that is no longer there."""
    bot, world, hands = sim
    seen, turned = [], []

    def grab(win):
        seen.append(world.frame())
        turned.append(len(seen) >= nth)
        return cv2.resize(seen[-1], (331, 720)) if turned[-1] else seen[-1]
    monkeypatch.setattr(B.system, "grab", grab)
    try:
        turn(bot, hands, 0.0)
        stopped = False
    except inputs.HandsOff:
        stopped = True
    assert stopped == any(turned) and sum(turned) < 3, turned


@pytest.mark.parametrize("cost, price", [(0, ""), (1200, " for $1,200")], ids=["it couldn't be read", "it could"])
def test_says_what_a_unit_cost_only_when_it_knows_that(sim, monkeypatch, cost, price):
    """"For $0" stood in the reports, and that looks as if it had gone wrong."""
    bot, world, hands = sim
    said, bot.cfg["slots"] = [], ["1"]
    bot.log = lambda name, text: said.append(text)
    monkeypatch.setattr(bot, "_placed", lambda *args: (cost, True, False))
    assert turn(bot, hands, 0.0) and said == [f"placed a unit from slot 1{price}, 1 down now"]


def test_leaves_an_empty_slot_alone(sim):
    """What the others cost is on their cards, so it takes no unit that it can't afford either."""
    bot, world, hands = sim
    bot.cfg["slots"], world.PRICES, world.money = ["1", "2", "3", "4"], {"1": 200, "3": 700, "4": 25000}, 1000
    world.cap, world.down = {"1": 3, "3": 1, "4": 2}, {"1": 0, "3": 0, "4": 0}
    bot.prices.read = lambda img: dict(world.PRICES)
    for i in range(12):
        turn(bot, hands, float(i))
        bot.frame = world.frame()
    assert world.down == {"1": 1, "3": 1, "4": 0} and {k for what, k in hands.events if what == "key"} <= {"1", "3", "Q", "E"}


def test_a_slot_that_only_looked_as_if_there_was_a_unit_is_empty_again(sim):
    """Something was in front of it when it looked first. That counted as a unit without a price until the end of the match, and it pressed that key."""
    bot, world, hands = sim
    bot.cfg["slots"], world.PRICES, world.money, looks = ["1", "2"], {"1": 200, "2": 800}, 5000, []
    world.cap, world.down = {"1": 9, "2": 0}, {"1": 0, "2": 0}
    bot.prices.read = lambda img: looks.append(1) or ({"1": 200, "2": None} if len(looks) == 1 else {} if len(looks) in (3, 5) else {"1": 200})
    for i in range(8):
        bot.frame = world.frame()
        bot._read_prices(float(i))
    assert bot.match.cards == {"1"} and [s.key for s in bot._left()] == ["1"]
    turn(bot, hands, 9.0)
    assert ("key", "2") not in hands.events and world.down["1"] == 1


def test_a_unit_whose_price_is_covered_all_the_time_stays_one(sim):
    bot, world, hands = sim
    bot.prices.read = lambda img: {"1": 200, "2": None}
    for i in range(8):
        bot._read_prices(float(i))
    assert bot.match.cards == {"1", "2"} and [s.key for s in bot._left()] == ["1", "2"]


@pytest.mark.parametrize("price", [0, 800], ids=["no price", "a price"])
@pytest.mark.parametrize("money", [1000, 1200, None], ids=["the money stays", "some comes in", "it can't read the money"])
def test_an_enemy_that_walks_by_is_no_unit_as_long_as_the_money_stays(sim, monkeypatch, price, money):
    """Without a price it was down as soon as something stood there. So it had placed a unit from an empty slot, "for $0". And with one, too, when
    enemies that all look the same came in there one behind the other. Only new money can hide what a unit has cost."""
    bot, world, hands = sim
    before, body = world.frame(), np.argwhere(np.ones((80, 40))) + (300, 700)
    after = before.copy()
    after[300:380, 700:740] = 200, 120, 210
    monkeypatch.setattr(B.system, "grab", lambda win: after)
    bot.money.read = lambda img: money
    assert bot._placed(1000, before, before, body, price) == (0, money is None or bool(price) and money > 1000, False)


@pytest.mark.parametrize("money, down", [(1000, False), (1200, False), (None, True)], ids=["the money stays", "some comes in", "it can't read the money"])
@pytest.mark.parametrize("row", [False, True], ids=["one", "many in a row"])
def test_an_enemy_that_walks_on_is_no_unit(sim, monkeypatch, money, down, row):
    """The game takes no more units from that slot, and says so in a language that it can't read. Somebody walks by there in that moment. It
    counted one more unit then, tried to open that one again and again, and left its place free for the others."""
    bot, world, hands = sim
    before, body, looks = world.frame(), np.argwhere(np.ones((80, 40))) + (300, 700), []

    def grab(win):
        looks.append(1)
        img = before.copy()
        if len(looks) <= 10 or row:
            img[300:380, 700:740] = [(200, 120, 210), (30, 160, 250)][len(looks) // 7 % 2]
        return img
    monkeypatch.setattr(B.system, "grab", grab)
    bot.money.read = lambda img: money
    assert bot._placed(1000, before, before, body, 800) == (0, down, False)


def test_cards_can_come_up_one_after_the_other(sim):
    """The first look finds slot 3 still black. That doesn't make it an empty one."""
    bot, world, hands = sim
    bot.cfg["slots"], world.PRICES, world.money = ["1", "2", "3"], {"1": 200, "3": 700}, 5000
    world.cap, world.down, looks = {"1": 1, "3": 1}, {"1": 0, "3": 0}, []
    bot.prices.read = lambda img: looks.append(1) or ({"1": 200} if len(looks) < 2 else {"1": 200, "3": None} if len(looks) < 4 else dict(world.PRICES))
    for i in range(20):
        turn(bot, hands, i / 2)
        bot.frame = world.frame()
    assert world.down == {"1": 1, "3": 1} and ("key", "2") not in hands.events and len(looks) <= 6


def test_spots_are_clear_of_you_and_of_the_hotbar():
    """The lower ones are needed: on some maps the enemies only walk down there."""
    spots = B._grid(0.5, 0.5)
    assert max(y for _, y in spots) > 0.75 and all(y < 0.79 for _, y in spots)
    assert not [p for p in spots if p[1] > 0.6 and 0.4 < p[0] < 0.6]


class Around(World):
    """You stand in the middle of it, and the picture shows 102 of 360 degrees. Enemies walk by between two directions, from
    the first wave on. A unit can stand everywhere."""

    def __init__(self, walk, turns=True):
        super().__init__(money=900)
        rng = np.random.default_rng(3)
        self.wide = cv2.resize(rng.integers(40, 160, (6, 40), np.uint8), (4500, 720), interpolation=cv2.INTER_NEAREST)
        self.walk, self.turns, self.facing, self.now, self.held = walk, turns, 0.0, 0.0, 0.0
        self.wave = 0

    def frame(self):
        img = np.dstack([np.roll(self.wide, round(640 - self.facing * 12.5), axis=1)[:, :1280]] * 3)
        for k in range(5):
            at = self.walk[0] + (self.now * 9 + k * 11) % (self.walk[1] - self.walk[0])
            x = round(640 + ((at - self.facing + 180) % 360 - 180) * 12.5)
            if self.wave and 20 < x < 1260:
                img[470:560, x - 14:x + 14] = 20, 230, 250
        if self.holding:
            x, y = self.cursor
            img[max(0, y - 60):y + 60, max(0, x - 60):x + 60, 1] += 60
        return img

    def on_key(self, k):
        if k in ("LEFT", "RIGHT"):
            self.facing += self.turns * (self.held * 120 * (1 if k == "RIGHT" else -1))
        else:
            super().on_key(k)

    def on_click(self):
        self.where = (self.cursor[0] - 640) / 12.5 + self.facing
        self.cursor = 900, 0                                   # the place is never a wrong one here
        super().on_click()


def _first_unit(monkeypatch, world, christmas=True, seconds=60, marked=()):
    """Plays until the first unit is down. Gives back when that was and which keys turned the camera after the first enemies were
    out. No path is drawn here, so before that it has gone round once in vain."""
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    monkeypatch.setattr(B.time, "monotonic", lambda: world.now)
    monkeypatch.setattr(B, "classify", lambda img, T, games=(): ("match", {"speed": ("1.5x", None)}))
    bot, hands = B.Bot(FakeWin(), {"slots": ["1", "2"], "maps": []}, lambda *a: None), FakeHands(world)
    bot.money.read, bot.waves.read, bot.christmas = lambda img: world.money, lambda img: (world.wave, 15), christmas
    monkeypatch.setattr(B.Bot, "_marked_spots", lambda self: list(marked))
    while world.now < seconds and not sum(world.down.values()):
        world.now += 0.25
        if world.now > 6 and not world.wave:
            assert abs((world.facing + 180) % 360 - 180) < 20
            world.wave, world.facing, hands.events = 1, 0.0, []
        bot.observe()
        turn(bot, hands, world.now)
    return world.now, [k for what, k in hands.events if what == "key" and k in ("LEFT", "RIGHT")]


@pytest.mark.parametrize("walk", [(-25, 25), (20, 40), (-40, 0)])
def test_the_first_unit_goes_down_as_soon_as_the_path_is_clear(monkeypatch, walk):
    world = Around(walk)
    at, turned = _first_unit(monkeypatch, world)
    assert not turned and at < 10 and walk[0] - 12 < world.where < walk[1] + 12


@pytest.mark.parametrize("walk, key", [((38, 75), "RIGHT"), ((-80, -38), "LEFT")])
def test_turns_to_enemies_that_walk_out_of_the_picture(monkeypatch, walk, key):
    world = Around(walk)
    at, turned = _first_unit(monkeypatch, world)
    assert turned == [key] and at < 13 and walk[0] - 12 < world.where < walk[1] + 12


@pytest.mark.parametrize("walk", [(70, 110), (150, 210), (-120, -80)])
def test_turns_round_until_it_sees_the_enemies(monkeypatch, walk):
    world = Around(walk)
    at, turned = _first_unit(monkeypatch, world)
    assert turned and at < 34 and walk[0] - 12 < (world.where + 180) % 360 - 180 < walk[1] + 12 or walk[0] - 12 < world.where < walk[1] + 12


def test_a_camera_that_does_not_turn(monkeypatch):
    at, turned = _first_unit(monkeypatch, Around((70, 110), turns=False))
    assert not turned and at < 20                    # it has tried that before


def test_does_not_turn_the_camera_when_you_marked_the_spots(monkeypatch):
    at, turned = _first_unit(monkeypatch, Around((70, 110)), marked=[(0.6, 0.4)])
    assert not turned and at < 3


def test_slot_cap_is_noticed(sim):
    bot, world, hands = sim
    world.money = 100000
    world.cap["2"] = 1
    for i in range(12):
        turn(bot, hands, float(i * 10))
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
    assert u.level == 2 and u.needs == 57


def test_end_screen_presses_yes_and_counts_the_match_once(sim):
    bot, world, hands = sim
    bot.screen, bot.hits = "end", {"yes": Hit(474, 589, 140, 32, 1.0), "you_lost": Hit(0, 0, 1, 1, 1.0)}
    assert turn(bot, hands, 0.0) and turn(bot, hands, 10.0)         # the first click didn't take
    assert hands.events == [("click", (544, 605))] * 2
    assert (bot.stats["wins"], bot.stats["losses"]) == (0, 1)


@pytest.mark.parametrize("wave, units, lost, counted", [(None, 0, False, (0, 0)), (None, 0, True, (0, 1)), (3, 0, False, (1, 0)),
                                                         (None, 1, False, (1, 0))],
                         ids=["saw nothing of it", "but the page says lost", "saw a wave", "placed a unit"])
def test_a_win_of_a_match_it_has_seen_nothing_of_does_not_count(sim, wave, units, lost, counted):
    """An account lost its connection on the way to the next server. That page had passed for a match, and so the end screen of the
    night before counted once more, as a win."""
    bot, _, hands = sim
    bot.last, bot.match = B.Match(0.0, wave=wave, total=15 if wave else None, units=[B.Unit(.4, .5, "1")] * units), None
    bot.screen, bot.hits = "end", {"yes": Hit(474, 589, 140, 32, 1.0), "you_lost": Hit(0, 0, 1, 1, 1.0) if lost else None}
    assert turn(bot, hands, 0.0) and hands.events == [("click", (544, 605))]     # it goes on either way
    assert (bot.stats["wins"], bot.stats["losses"]) == counted and not bot.uncounted


def test_says_what_stays_in_front_of_the_game(sim, monkeypatch):
    """For eleven minutes the window of a tester didn't come to the front, and nothing told what kept it from there."""
    bot, _, hands = sim
    said, clock, comes = [], [1000.0], [False]
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(B.system, "front_program", lambda: "taskmgr.exe")
    bot.log, hands.focus, bot.todo = lambda who, text: said.append(text), lambda hwnd: comes[0], lambda hands, now: None

    def tries(seconds):
        for _ in range(0, seconds, 3):
            clock[0] += 3
            bot.act(hands, clock[0])
        return bot.problem()
    assert tries(30) is None                                                     # you may only be typing something
    assert tries(60) == "can't bring the window to the front"
    assert said == ["couldn't bring the window to the front: taskmgr.exe stays there, so it keeps trying"]
    said.clear(), bot.said.clear()
    monkeypatch.setattr(B.system, "front_program", lambda: "")
    tries(3)
    assert said == ["couldn't bring the window to the front: the lock screen or a question from the system stays there, so it keeps trying"]
    clock[0] += 100
    assert bot.problem() is None and tries(3) is None                            # nothing to do there for a while, and then one more
    comes[0] = True
    assert tries(3) is None and bot.behind_at is None and hands.events[-1:] == []


def test_counts_how_many_nights_in_a_row_are_lost(sim):
    bot, world, hands = sim
    bot.screen, now, rows = "end", 0.0, []
    for lost in (True, True, False, True):
        bot.hits = {"yes": Hit(474, 589, 140, 32, 1.0), "you_lost": Hit(0, 0, 1, 1, 1.0) if lost else None}
        bot.uncounted, now = True, now + 100
        assert turn(bot, hands, now)
        rows.append(bot.stats["lost_in_a_row"])
    assert rows == [1, 2, 0, 1] and bot.stats["losses"] == 3


@pytest.mark.parametrize("ups, lost, says", [(False, True, True), (False, False, False), (True, True, False)], ids=["off and lost", "off and won", "on"])
def test_a_lost_night_says_that_upgrading_is_off(sim, ups, lost, says):
    """One tester lost six of them with 16 units at level 1 and up to $121,000 left, and never found out why."""
    (bot, world, hands), said = sim, []
    bot.log = lambda who, text: said.append(text)
    bot.cfg["upgrade"], bot.screen = ups, "end"
    bot.last = B.Match(0.0, wave=15, total=15, money=93007, units=[B.Unit(0.5, 0.5, "1")])
    bot.hits = {"yes": Hit(474, 589, 140, 32, 1.0), "you_lost": Hit(0, 0, 1, 1, 1.0) if lost else None}
    bot.uncounted = True
    assert turn(bot, hands, 100.0)
    line = next(text for text in said if "$93,007 left" in text)
    assert ('"Upgrade units" is off' in line) == says, line


def test_learns_the_right_prices_while_money_keeps_coming_in(sim, monkeypatch):
    """Late in an Endless run every second pays hundreds: that must not hide what a unit cost."""
    bot, world, hands = sim
    grab = B.system.grab

    def paying(win):
        world.money += 70
        return grab(win)
    monkeypatch.setattr(B.system, "grab", paying)
    for i in range(70):
        bot.frame = B.system.grab(None)
        turn(bot, hands, float(i * 10))
    slots = bot.match.slots
    assert 130 <= slots["1"].price <= 200 and 640 <= slots["2"].price <= 800
    assert len(bot.match.units) == world.down["1"] + world.down["2"] == 12       # every unit is known, up to both limits
    assert all(u.last_cost >= 200 for u in bot.match.units if u.level > 1)


def test_waits_for_the_money_to_stop_counting_down(sim, monkeypatch):
    """Should the game count the money down bit by bit, the price is the whole way down."""
    bot, world, hands = sim
    shown = iter([1000, 1000, 950, 700, 420, 400, 400, 400])
    bot.money.read = lambda img: next(shown)
    assert bot._paid(1000, 0.8) == 600


def test_places_even_when_the_tint_cannot_be_seen(sim, monkeypatch):
    """If the real game's range ball is too faint to read, clicks still place and the money drop decides."""
    bot, world, hands = sim
    monkeypatch.setattr(B, "in_hand", lambda *a, **k: (None, ()))
    for i in range(3):
        turn(bot, hands, float(i * 10))
        bot.frame = world.frame()
    assert sum(world.down.values()) >= 1
    assert sum(1 for e in hands.events if e[0] == "click") <= 3 * (B.BLIND_TRIES + 1)


# ---------------------------------------------------------------- upgrades: every unit gets maxed

class Placed(World):
    """Units already on the map. Each one only opens when the click lands on its body, which can
    sit away from the spot it was placed on; three upgrades each, like every unit in the game."""
    COSTS = (1200, 1600, 2200)

    def __init__(self, money, bodies):
        super().__init__(money)
        self.bodies, self.levels, self.open = bodies, [1] * len(bodies), None

    def on_click(self):
        self.open = next((i for i, (x, y) in enumerate(self.bodies)
                          if abs(self.cursor[0] - x) < 14 and abs(self.cursor[1] - y) < 14), None)

    def on_key(self, k):
        i = self.open
        if k == "Q":
            self.open = None
        elif k == "E" and i is not None and self.levels[i] < 4 and self.money >= self.COSTS[self.levels[i] - 1]:
            self.money -= self.COSTS[self.levels[i] - 1]
            self.levels[i] += 1


def _upgrade_run(monkeypatch, bodies, plays, money=50000, world=None, levels=None, costs=None, places=None, aims=(), paid=600):
    """Plays `plays` turns with units placed at (768, 288), (960, 288)...; `bodies` is where each can be clicked."""
    world = (world or Placed)(money, bodies)
    world.levels, world.COSTS = levels or world.levels, costs or world.COSTS
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": [], "upgrade": True, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.match.units = [B.Unit(*(places[i] if places else (0.6 + 0.15 * i, 0.4)), "1", last_cost=paid, costs=bot.match.costs) for i in range(len(bodies))]
    for unit, where in zip(bot.match.units, aims):
        unit.aims = where
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    hands = FakeHands(world)
    for i in range(plays):
        bot.frame = world.frame()
        turn(bot, hands, float(i * 2))
    return world, bot, hands


class UnderTheChat(Placed):
    """Roblox's chat lies open over the top left corner. A click on its box puts the keys into it: there they are letters, the game
    gets none of them, and as soon as one stands there its round blue button comes up. A click on that sends them to everybody."""
    BOX, SEND = (10, 300, 470, 340), (448, 320)

    def __init__(self, money, bodies):
        super().__init__(money, bodies)
        self.typing, self.typed, self.sent = False, "", []

    def on_click(self):
        (x, y), (x0, y0, x1, y1) = self.cursor, self.BOX
        if self.typed and abs(x - self.SEND[0]) < 14 and abs(y - self.SEND[1]) < 14:
            self.sent, self.typed = [*self.sent, self.typed], ""
        self.typing = x0 <= x < x1 and y0 <= y < y1
        if not self.typing:
            super().on_click()

    def on_key(self, k):
        if self.typing:
            self.typed += k.lower()
        else:
            super().on_key(k)

    def frame(self):
        return _send_button(super().frame(), self.SEND, 27) if self.typed else super().frame()


def _send_button(img, at, across, colour=(194, 80, 50)):
    """The chat's button as a tester's picture has it."""
    cv2.circle(img, at, round(across / 2), colour, -1, cv2.LINE_AA)
    cv2.arrowedLine(img, (at[0], at[1] + round(across / 4)), (at[0], at[1] - round(across / 4)), (255, 255, 255),
                    max(1, round(across / 13)), tipLength=0.5)
    return img


def test_keys_that_went_into_the_chat_are_taken_back(monkeypatch):
    """A tester had the chat open over a unit. Each try to upgrade that one typed E and Q into the chat, and the next click on it
    could have been one on the button that sends them."""
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    spots = [(300, 322), UnderTheChat.SEND, (768, 288)]
    world, bot, hands = _upgrade_run(monkeypatch, spots, plays=120, world=UnderTheChat, places=[(x / 1280, y / 720) for x, y in spots])
    assert world.typed == "e" and world.sent == [] and not world.typing
    assert world.levels == [1, 1, 4] and bot.chat_open and "chat" in bot.said
    clicks = [at for what, at in hands.events if what == "click"]
    assert sum(x < 500 and y < 350 for x, y in clicks) == 1                      # the one that went into it


@pytest.mark.parametrize("zoom", [1.0, 1.25, 1.5])
def test_knows_the_button_of_the_chat_that_sends_a_letter(zoom):
    """In the tester's picture it is 34 pixels across at (568, 397): Windows is set to 125% there."""
    empty = np.full((981, 1624, 3), 60, np.uint8)
    cv2.rectangle(empty, (476, 222), (773, 247), (255, 170, 60), -1)              # the game's own blue bar is no such button
    at = round(454 * zoom), round(318 * zoom)
    typed = _send_button(empty.copy(), at, 27 * zoom)
    assert B.typed_in_chat(empty, typed, zoom) and B.typed_in_chat(None, typed, zoom)
    assert not B.typed_in_chat(empty, empty, zoom) and not B.typed_in_chat(None, empty, zoom)
    assert not B.typed_in_chat(typed, typed, zoom)                               # there before the key: you are writing something
    assert not B.typed_in_chat(empty, _send_button(empty.copy(), (1200, 600), 27 * zoom), zoom)             # not in that corner
    assert not B.typed_in_chat(empty, _send_button(empty.copy(), at, 12 * zoom), zoom)                      # too small for it
    assert not B.typed_in_chat(empty, _send_button(empty.copy(), at, 27 * zoom, (60, 200, 60)), zoom)       # and a green one
    plain = cv2.circle(empty.copy(), at, round(27 * zoom / 2), (194, 80, 50), -1, cv2.LINE_AA)
    assert not B.typed_in_chat(empty, plain, zoom)                               # nor one without the arrow
    tall = cv2.resize(typed[at[1] - 25:at[1] + 25, at[0] - 25:at[0] + 25], (36, 50))
    longer = empty.copy()
    longer[at[1] - 25:at[1] + 25, at[0] - 18:at[0] + 18] = tall
    assert not B.typed_in_chat(empty, longer, zoom)                              # nor one that isn't round


@pytest.mark.parametrize("name, x, y", [("1cd053a", 113, 113), ("2900a70", 82, 169), ("4740aac", 190, 122), ("4740aac", 5, 125),
                                        ("84005e", 35, 173), ("84005e", 210, 174), ("df0bd0", 115, 174)])
def test_a_sign_on_a_door_of_endless_is_not_the_button_of_the_chat(name, x, y):
    """It is round, blue and as large. When an enemy that was in front of it has gone on, it comes up just like that button."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
    before = img.copy()
    before[y - 4:y + 38, x - 4:x + 34] = 40
    b, g, r = img[y + 15, x + 12].tolist()
    assert b > 200 and b - r > 90 and b - g > 70                                 # the sign is there
    assert not B.typed_in_chat(before, img) and not B.typed_in_chat(None, img)


class BehindTheList(Placed):
    """Roblox's list of players lies open over the top right corner, as a tester had it. A click on a name in it opens a menu, the next one
    the page of that player. Then there is a button on the screen that buys things, and nobody can read the money. stays: how many clicks
    on its X do nothing."""
    stays, size, w = 0, 1.0, 1280

    def __init__(self, money, bodies):
        super().__init__(money, bodies)
        self.open_list, self.names, self.closes = True, 0, 0

    def on_click(self):
        right, down = (self.w - self.cursor[0]) / self.size, self.cursor[1] / self.size
        if not self.open_list or right > 324 or not 62 <= down < 269:
            return super().on_click()
        if abs(right - 313) < 7 and abs(down - 73) < 7:
            self.closes += 1
            self.open_list = self.closes <= self.stays
        elif down > 100:
            self.names += 1

    def frame(self):
        return shapes.people(super().frame(), size=self.size) if self.open_list else super().frame()


@pytest.mark.parametrize("size", [1.0, 1.25, 1.5])
def test_closes_the_list_of_players_and_reaches_the_units_behind_it(monkeypatch, size):
    monkeypatch.setattr(B.system, "zoom", lambda win: size)
    monkeypatch.setattr(BehindTheList, "size", size)
    spots = [(1160, 168), (600, 400), (1010, 230)]
    world, bot, hands = _upgrade_run(monkeypatch, spots, plays=60, world=BehindTheList, places=[(x / 1280, y / 720) for x, y in spots])
    assert world.closes == 1 and not world.open_list and world.names == 0
    assert world.levels == [4, 4, 4] and "list" in bot.said and "list stays" not in bot.said


def test_clicks_on_no_name_in_the_list_of_players_when_that_stays_open(monkeypatch):
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    monkeypatch.setattr(BehindTheList, "stays", 99)
    spots = [(1160, 168), (600, 400), (1010, 230)]
    world, bot, hands = _upgrade_run(monkeypatch, spots, plays=60, world=BehindTheList, places=[(x / 1280, y / 720) for x, y in spots])
    assert world.names == 0 and world.levels == [1, 4, 1]
    assert world.closes == B.SHUTS and "list stays" in bot.said          # and then it lets it be, for a while
    assert bot._covered((0.8, 0.2)) and not bot._covered((0.5, 0.2))     # no unit goes behind it either
    turn(bot, hands, 120 + B.LATER_S)
    assert world.closes == B.SHUTS + 1


def test_a_list_of_players_that_closes_late_is_not_clicked_again_at_once(monkeypatch):
    """A slow computer shows it for a while after the click."""
    world, now = BehindTheList(50000, []), 0.0
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    monkeypatch.setattr(BehindTheList, "stays", 99)
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    bot = B.Bot(FakeWin(), {"slots": [], "upgrade": True, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read, bot.match = (lambda img: world.money), B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.screen, bot.hits, hands = "match", {"speed": ("1.5x", None)}, FakeHands(world)
    while now < B.SHUT_S:
        bot.frame, now = world.frame(), now + 0.3
        turn(bot, hands, now)
    assert world.closes == 1


def test_clicks_on_no_night_behind_the_list_of_players(monkeypatch):
    """In a small window it can lie over the nights, and they shine through."""
    bot = B.Bot(FakeWin(), {**config.DEFAULTS, "night": {"game": 1, "night": 1}}, lambda *a: None)
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    bot.screen, bot.frame, bot.hits = "choose", shapes.people(np.full((720, 1280, 3), 20, np.uint8)), {"choose_game": None}
    places = [(1000, 200)]
    monkeypatch.setattr(B, "Picker", lambda *a: SimpleNamespace(want=dict(bot.wanted()), failed=None, games={}, page=SimpleNamespace(nights=[]), clicks={},
                                                               next=lambda *a: places[0], clicked=lambda now: None))
    bot.listed = 1
    assert bot._pick(0.0) is None
    places[0] = 600, 300
    assert bot._pick(0.0) == bot._click_on_page
    places[0], bot.listed = (1000, 200), 0
    assert bot._pick(0.0) == bot._click_on_page


@pytest.mark.parametrize("picks, closes", [({"night": {"game": 1, "night": 1}}, True), ({"night": False, "vote_steps": [[0.8, 0.2], [0.5, 0.9]]}, True),
                                           ({"night": False}, False)], ids=["a chosen night", "your last clicks", "you pick yourself"])
def test_closes_the_list_of_players_before_it_picks_a_night(monkeypatch, picks, closes):
    bot, clicks = B.Bot(FakeWin(), {**config.DEFAULTS, **picks}, lambda *a: None), []
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    monkeypatch.setattr(bot, "_pick", lambda now: bot._click_on_page)
    monkeypatch.setattr(bot, "_click", lambda hands, x, y: clicks.append((x, y)))
    page, hands = np.full((720, 1280, 3), 20, np.uint8), FakeHands(None)
    bot.screen, bot.frame, bot.hits = "choose", shapes.people(page), {"choose_game": None}
    for now in (100.0, 100.4):
        step = bot._next(now)
    assert (step == bot._shut_list) == closes
    if closes:
        step(hands, now)
        bot.frame = page
        for now in (100.8, 101.2, 101.6):
            step = bot._next(now)
        assert clicks == [(1280 - 313, 73)] and step == (bot._click_on_page if picks["night"] else bot._vote)


@pytest.mark.parametrize("walks", [True, False], ids=["it walks", "you walk yourself"])
def test_closes_the_list_of_players_before_it_walks_to_the_elevator(monkeypatch, walks):
    """In the lobby it can go down to the end of the window. With so much of a small one hidden it never found its way."""
    bot = B.Bot(FakeWin(), {**config.DEFAULTS, "elevator": walks}, lambda *a: None)
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    bot.screen, bot.hits, bot.frame = "lobby", {}, shapes.people(np.full((600, 800, 3), 90, np.uint8), 12)
    assert ([bot._next(now) for now in (100.0, 100.4)][1] == bot._shut_list) == walks


def _with_manager(sim, closes):
    """A match with the Unit Manager open. closes: whether the key F closes it. Returns (bot, hands, what is said)."""
    bot, world, hands = sim
    said, bare, key = [], world.frame(), hands.key
    bot.log = lambda name, text: said.append(text)
    bot.frame = shapes.manager(bare)

    def press(name, *hold):
        key(name, *hold)
        if name == "F":
            bot.frame = bare if closes else bot.frame
    hands.key = press
    return bot, hands, said


def test_closes_the_unit_manager(sim):
    """SELL ALL is in it, and it covers a third of the map."""
    bot, hands, said = _with_manager(sim, True)
    for i in range(12):
        step = bot._next(100.0 + i)
        if step:
            step(hands, 100.0 + i)
        assert hands.events.count(("key", "F")) == 1 and (i or not [e for e in hands.events if e[0] == "click"]), i
    assert len([text for text in said if "Unit Manager" in text]) == 1


def test_clicks_on_nothing_behind_a_unit_manager_that_stays_open(sim):
    bot, hands, said = _with_manager(sim, False)
    for i in range(60):
        step = bot._next(100.0 + i)
        if step:
            step(hands, 100.0 + i)
    assert hands.events.count(("key", "F")) == B.SHUTS and any("F key" in text for text in said)
    assert bot._in_the_way(hands, 1160, 560) and bot._in_the_way(hands, 950, 300) and not bot._in_the_way(hands, 600, 300)
    clicks = [e[1] for e in hands.events if e[0] == "click"]
    assert clicks and not [x for x, y in clicks if x > 895 and 140 < y < 640]


def test_leaves_the_unit_manager_alone_while_no_match_is_played(sim):
    bot, hands, _ = _with_manager(sim, True)
    for screen in "loading", "end", "votes":
        bot.screen = screen
        assert not bot._manager_in_front(screen, 100.0), screen


def test_looks_anew_in_the_next_match_whether_the_chat_is_open(sim):
    """You may have closed it meanwhile, and what lies there is left alone for as long as it is thought to be open."""
    bot, _, _ = sim
    bot.chat_open = True
    bot._start(np.zeros((720, 1280, 3), np.uint8))
    assert not bot.chat_open


def test_the_chat_is_larger_where_windows_shows_everything_larger(sim, monkeypatch):
    bot, _, _ = sim
    spot = 568 / 1280, 405 / 720
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.0)
    assert not bot._by_the_chat(spot)
    monkeypatch.setattr(B.system, "zoom", lambda win: 1.25)
    assert bot._by_the_chat(spot)


def test_upgrade_finds_a_unit_that_stands_above_its_spot(monkeypatch):
    world, _, _ = _upgrade_run(monkeypatch, [(768, 288 - 30)], plays=12)
    assert world.levels == [4]


def test_maxed_unit_is_not_clicked_again(monkeypatch):
    world, _, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=12)
    assert world.levels == [4]
    assert sum(1 for e in hands.events if e[0] == "click") == 3


def test_unit_that_cannot_be_opened_does_not_hold_up_the_others(monkeypatch):
    world, bot, _ = _upgrade_run(monkeypatch, [(100, 100), (960, 288)], plays=14)
    assert world.levels == [1, 4]
    assert not bot.match.units[0].maxed                 # it gets another go later


def test_a_unit_that_never_opens_is_tried_less_and_less(monkeypatch):
    """Every try pulls the window to the front, and with several accounts the others wait for it."""
    _, _, hands = _upgrade_run(monkeypatch, [(100, 100)], plays=900)          # half an hour, a turn every 2 s
    assert 6 <= hands.focused <= 40


class Carded(Placed):
    """The same, and you see the card of the unit that is open, with what its next upgrade costs."""
    CARDS = {name: cv2.imread(str(ROOT / "tests" / "unit_cards" / f"{name}.png")) for name in ("1800", "10000", "max")}

    def frame(self):
        img = self.base.copy()
        if self.open is not None:
            (x, y), level = self.bodies[self.open], self.levels[self.open]
            card = self.CARDS["max" if level == 4 else "10000" if self.COSTS[level - 1] >= 10000 else "1800"]
            h, w = card.shape[:2]
            img[y - 30 - h:y - 30, x - w // 2:x - w // 2 + w] = card
        return img


class Hidden(Carded):
    """The second unit stands behind the first one: only its head sticks out, below that you click the first one."""

    def on_click(self):
        x, y = self.cursor
        self.open = 0 if abs(x - 768) < 14 or y > 270 else 1


class AtTheSide(Carded):
    """Its card is at the side of the screen: the game's settings can put it there."""
    CARDS = {name: shapes.side_card(1280, 720, price) for name, price in (("1800", "$ 1800"), ("10000", "$ 10000"), ("max", "MAX"))}

    def frame(self):
        img = self.base.copy()
        if self.open is not None:
            level = self.levels[self.open]
            card, (x, y), _ = self.CARDS["max" if level == 4 else "10000" if self.COSTS[level - 1] >= 10000 else "1800"]
            img[y:y + card.shape[0], x:x + card.shape[1]] = card
        return img


class InOneLine(AtTheSide):
    """The larger the window, the more often the $ stands beside the price and not above it."""
    CARDS = {name: shapes.side_card(1280, 720, price, many=1) for name, price in (("1800", "$ 1800"), ("10000", "$ 10000"), ("max", "MAX"))}


def _e(hands):
    return hands.events.count(("key", "E"))


WHERE = pytest.mark.parametrize("world", [Carded, AtTheSide, InOneLine], ids=["above the unit", "at the side", "there in one line"])


@WHERE
def test_a_unit_at_its_highest_level_is_left_alone(monkeypatch, world):
    """It got there without the bot noticing: E would be in vain, and so would be all the clicks. It tries once, to be sure."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=300, world=world, levels=[4])
    assert _e(hands) == 1 and hands.focused <= len(B.AIMS) and bot.match.units[0].maxed


class BehindTheSpeedButton(AtTheSide):
    """Its card is on the left, where the game's round button for the speed lies over the lower left corner of the green one."""
    size, off, light = (1280, 720), 0, 1

    def __init__(self, money, bodies):
        super().__init__(money, bodies)
        self.base, self.pictures = cv2.resize(self.base, self.size), {}

    def frame(self):
        level = None if self.open is None else self.levels[self.open]
        if level not in self.pictures:
            self.pictures[level] = self.base if level is None else self.drawn("MAX" if level == 4 else f"$ {self.COSTS[level - 1]}")
        return self.pictures[level].copy()

    def drawn(self, price):
        (w, h), img = self.size, self.base.copy()
        card, _, _ = shapes.side_card(w, h, price, left=True)
        green = unit_card(np.pad(card, ((9, 9), (9, w), (0, 0)))).buttons      # as wide as a window: a card is only a small part of it
        x, y = round(0.038 * h) - (green[0] - 9), round(0.677 * h) + self.off - (green[3] - 9)     # where the green one is in the game
        img[y:y + card.shape[0], max(0, x):x + card.shape[1]] = card[:, max(0, -x):] * self.light
        real = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))[540:614, 9:83]       # the round one, from a window 720 high
        shape = np.zeros(real.shape[:2], np.uint8)
        cv2.fillConvexPoly(shape, np.array([(22, 1), (51, 1), (72, 22), (72, 51), (51, 72), (22, 72), (1, 51), (1, 22)]), 255)
        real, shape = (cv2.resize(part, None, fx=h / 720, fy=h / 720, interpolation=cv2.INTER_AREA) for part in (real, shape))
        x, y = round(9 * h / 720), round(543 * h / 720)
        img[y:y + len(real), x:x + real.shape[1]][shape > 127] = real[shape > 127]
        return img


@pytest.mark.parametrize("off", [0, 2, 4])
@pytest.mark.parametrize("size", [(1366, 697), (1920, 1080)], ids=str)
def test_the_speed_button_over_a_corner_of_the_card_holds_no_upgrade_up(monkeypatch, size, off):
    """What was left of the covered frame was taken for a price with a dozen digits and more, and E waited for that much money. The
    game puts the card there when its setting for that says left. How much is covered depends on the window, so it tries a few."""
    monkeypatch.setattr(BehindTheSpeedButton, "size", size), monkeypatch.setattr(BehindTheSpeedButton, "off", off)
    where = [(round(0.6 * size[0]), round(0.4 * size[1]))]
    world, bot, hands = _upgrade_run(monkeypatch, where, plays=20, world=BehindTheSpeedButton)
    assert world.levels == [4] and _e(hands) == 3 and bot.match.units[0].maxed and not bot.match.odd


@pytest.mark.parametrize("size", [(1366, 697), (1920, 1080)], ids=str)
def test_max_is_read_with_the_speed_button_over_a_corner_of_the_card(monkeypatch, size):
    """Read as a price it would be tried again and again. So E is pressed once, to be sure, and then the unit is left alone."""
    monkeypatch.setattr(BehindTheSpeedButton, "size", size)
    where = [(round(0.6 * size[0]), round(0.4 * size[1]))]
    world, bot, hands = _upgrade_run(monkeypatch, where, plays=60, world=BehindTheSpeedButton, levels=[4])
    assert _e(hands) == 1 and bot.match.units[0].maxed


@pytest.mark.parametrize("price, most, digits", [("MAX", True, 0), ("$ 900", False, 3), ("$ 1800", False, 4), ("$ 10000", False, 5)])
@pytest.mark.parametrize("light", [1, 0.4, 0.2], ids=["as bright as ever", "half", "still dark"])
def test_a_card_that_is_still_dark_is_read_behind_the_bright_speed_button(price, most, digits, light):
    """A card comes up out of the dark. A tester's said MAX, and beside the corner of that button nothing on it seemed to be lit."""
    world = BehindTheSpeedButton(0, [])
    world.light = light
    card = unit_card(world.drawn(price))
    assert card and (card.most, card.digits) == (most, digits), card


class Rich(BehindTheSpeedButton):
    """Late in a night as much money comes in as a level costs, before the next picture."""

    def on_key(self, k):
        had = self.money
        super().on_key(k)
        self.money = had


def test_sees_on_the_card_that_a_level_was_bought_when_the_money_does_not_tell(monkeypatch):
    """$2,000 came in every second, so after a level for $800 there was no less than before. A tester's units got eight levels like that.
    To the app those clicks were in vain, and it clicked the same units again, at other places."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=20, world=Rich)
    assert world.levels == [4] and _e(hands) == 3 and bot.match.units[0].maxed, (world.levels, hands.events)
    assert bot.match.ups == 3 and not bot.match.vain and not bot.misread


@pytest.mark.parametrize("theirs", [False, True], ids=["E buys nothing", "another player's"])
def test_a_card_that_says_the_same_as_before_got_no_level(monkeypatch, theirs):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=0, world=Rich)
    monkeypatch.setattr(world, "on_key", lambda k: None if k == "E" else Rich.on_key(world, k))
    monkeypatch.setattr(bot, "_whose", lambda letters: not theirs)
    for i in range(10):
        bot.frame = world.frame()
        turn(bot, hands, 100.0 + 2 * i)
    assert world.levels == [1] and bot.match.ups == 0 and bot.match.units[0].level == 1 and _e(hands) >= 1


@pytest.mark.parametrize("world, learns", [(BehindTheSpeedButton, True), (Rich, False)], ids=["the money went down", "only the card tells"])
def test_learns_its_name_only_from_what_it_has_paid_for(monkeypatch, world, learns):
    """A level that only the card tells of can be one that another player has bought right then for a unit of their own."""
    monkeypatch.setattr(B, "owner", lambda img, card: "the letters on it")
    monkeypatch.setattr(B, "is_name", lambda letters, name: name == "Somebody" if letters else None)
    monkeypatch.setattr(B, "name_in", lambda letters, *_: letters and "Somebody")
    _, bot, _ = _upgrade_run(monkeypatch, [(768, 288), (960, 288)], plays=20, world=world)
    assert bot.match.ups > 3 and (bot.mine == "Somebody") == learns


class LaidOver(Rich):
    """E buys nothing here, and from then on something lies over the green button of the card."""
    over, pictures_since = "", 0

    def on_key(self, k):
        if k == "E":
            self.pictures_since = 1
        else:
            super().on_key(k)

    def frame(self):
        img = super().frame()
        if self.open is not None and self.pictures_since:
            x, _, _, y, w, h = unit_card(self.drawn("$ 1200")).buttons
            self.pictures_since += 1
            if self.over == "red letters":
                cv2.putText(img, "need", (x + 14, y + h // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 10, 245), 4)
            else:
                x += 20 if self.over == "a green bar that stays" else 7 * (self.pictures_since % 10)
                cv2.rectangle(img, (x, y + h // 2 - 12), (x + 24, y + h // 2 - 8), (60, 230, 60), -1)
        return img


@pytest.mark.parametrize("over, money", [("red letters", 1300), ("red letters", 50000), ("the green bar above an enemy that walks by", 50000),
                                         ("a green bar that stays", 1300)])
def test_what_lies_over_a_card_is_no_new_price(monkeypatch, over, money):
    """With too little money the game says so in red across the picture. That covered some of the price on a card behind it, and the app
    counted a level that nobody had bought: the next one seemed to cost more than it did, and the unit waited for that."""
    monkeypatch.setattr(LaidOver, "over", over)
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=10, world=LaidOver, money=money)
    assert _e(hands) >= 1 and unit_card(world.frame() if world.open is not None else world.drawn("$ 1200"))
    assert bot.match.ups == 0 and bot.match.units[0].level == 1 and bot.match.units[0].last_cost == 600


@pytest.mark.parametrize("money, level, presses", [(50000, 4, 3), (3000, 3, 2), (2500, 2, 1)],
                         ids=["enough for all", "enough for two", "most likely not enough for a second one"])
@WHERE
def test_goes_on_with_the_unit_that_is_open_while_there_is_money(monkeypatch, money, level, presses, world):
    """Opening it anew for every level takes longer than the level itself. Its card only tells how many digits the next price has."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=1, world=world, money=money)
    unit = bot.match.units[0]
    assert world.levels == [level] and _e(hands) == presses and hands.focused == 1 and world.open is None
    assert unit.level == level and unit.maxed == (level == 4) and bot.stats["upgrades"] == level - 1


def test_stops_when_the_card_says_max(monkeypatch):
    """It was at level 3 already, and the bot didn't know."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=1, world=Carded, levels=[3])
    assert world.levels == [4] and _e(hands) == 1 and bot.match.units[0].maxed


class Covered(Carded):
    """As soon as the unit has gone up, something is in front of its card."""

    def frame(self):
        return super().frame() if self.levels == [1] else self.base.copy()


def test_presses_nothing_a_second_time_without_a_card(monkeypatch):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=1, world=Covered)
    assert world.levels == [2] and _e(hands) == 1 and bot.match.units[0].level == 2


class Lossy(Carded):
    """The second time E is pressed, the game doesn't notice."""
    presses = 0

    def on_key(self, k):
        self.presses += k == "E"
        if k != "E" or self.presses != 2:
            super().on_key(k)


def test_a_key_that_gets_lost_does_not_mean_that_it_missed_the_unit(monkeypatch):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=1, world=Lossy)
    unit = bot.match.units[0]
    assert world.levels == [2] and _e(hands) == 2 and (unit.level, unit.aim, unit.misses) == (2, 0, 0)
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=2, world=Lossy)
    assert world.levels == [4] and hands.focused == 2


class Slow(Carded):
    """After a card was closed, it is still in the next three pictures."""
    late, last = 0, None

    def on_key(self, k):
        if k == "Q" and self.open is not None:
            self.last, self.late = self.frame(), 3
        super().on_key(k)

    def frame(self):
        if self.late:
            self.late -= 1
            return self.last
        return super().frame()


def test_the_next_step_does_not_see_the_card_of_the_unit_before(monkeypatch):
    """It says MAX, and the next unit has all its upgrades to come."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 288)], plays=2, world=Slow)
    assert world.levels == [4, 4] and hands.focused == 2
    assert B.unit_card(world.frame()) is None


def test_waits_for_the_money_an_upgrade_costs_at_least(monkeypatch):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=100, world=Carded, costs=(12000, 14000, 16000), money=8000,
                                     paid=5000)
    assert _e(hands) == 0 and hands.focused == 1 and bot.match.units[0].needs == 10000
    world.money = 13000
    for i in range(20):
        turn(bot, hands, 300.0 + 2 * i)
    assert world.levels == [2] and _e(hands) == 1


def _to_the_dollar(monkeypatch, money, bodies):
    """Units whose cards can be read well enough to know what the next level costs."""
    world, real = Carded(money, bodies), B.unit_card

    def card(img, but=()):
        got = real(img, but)
        return got if got is None or got.most else replace(got, price=world.COSTS[world.levels[world.open] - 1], exact=True)
    monkeypatch.setattr(B, "unit_card", card)
    return lambda *_: world


def test_waits_for_exactly_what_the_next_level_costs(monkeypatch):
    """The first level of a tester's Endo 02 costs $1,200. The app only saw that this has four digits, so it pressed E as soon as there was
    $1,000, and then again and again with 15% more."""
    bodies = [(768, 288)]
    world, bot, hands = _upgrade_run(monkeypatch, bodies, plays=30, world=_to_the_dollar(monkeypatch, 900, bodies))
    assert _e(hands) == 0 and hands.focused == 1 and bot.match.units[0].next_cost == 1200
    for i, world.money in enumerate((1000, 1150, 1199)):
        for k in range(5):
            turn(bot, hands, 100.0 + 20 * i + 2 * k)
    assert _e(hands) == 0 and hands.focused == 1, "it knows the price, so it needn't look at the card again"
    world.money = 2800
    for i in range(3):
        turn(bot, hands, 300.0 + 2 * i)
    assert world.levels == [3] and _e(hands) == 2 and world.money == 0, "and the next one, for $1,600, comes at once"


def test_a_price_read_wrong_does_not_stop_the_upgrades(monkeypatch):
    """There is enough for it by what it has read, and E does nothing. Then it goes on as if it knew only how many digits that has."""
    bodies = [(768, 288)]
    world, bot, hands = _upgrade_run(monkeypatch, bodies, plays=0, world=_to_the_dollar(monkeypatch, 1200, bodies), costs=(1900, 2500, 3000))
    say = B.unit_card
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): (got := say(img, but)) and (got if got.most else replace(got, price=1200)))
    for i, world.money in enumerate(range(1200, 2500, 100)):
        for k in range(3):
            turn(bot, hands, 100.0 + 20 * i + 6 * k)
    assert world.levels == [2] and _e(hands) <= 10


def test_clicks_somewhere_else_when_only_a_dearer_unit_can_cost_that(monkeypatch):
    """That one stands in front of it. It waited for more money then, and with that it opened the same card again."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 258)], plays=0, world=Hidden, money=1300)
    real, (front, behind) = B.unit_card, bot.match.units
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): (got := real(img, but)) and replace(got, price=(12000, 1200)[world.open], exact=True))
    front.last_cost = 7000
    for i in range(4):
        turn(bot, hands, 2.0 * i)
    assert world.levels == [1, 2] and _e(hands) == 1 and bot.match.costs == {("1", 1): (True, 1200)}, (world.levels, hands.events, bot.match.costs)


def test_exact_prices_count_after_a_card_was_misread(monkeypatch):
    """An enemy's health bar lay over a price once. For the rest of that match it went by no card any more, and tried again and again."""
    bodies = [(768, 288)]
    world, bot, hands = _upgrade_run(monkeypatch, bodies, plays=0, world=_to_the_dollar(monkeypatch, 1200, bodies), costs=(1200, 1600, 2200))
    bot.misread, world.money = True, 1100
    for i in range(6):
        turn(bot, hands, 100.0 * i)
    assert world.levels == [1] and _e(hands) == 0
    world.money = 1250
    turn(bot, hands, 1000.0)
    assert world.levels == [2] and _e(hands) == 1


@pytest.mark.parametrize("unsure", [True, False], ids=["no money went for it", "it was paid"])
def test_forgets_a_unit_that_was_somebody_who_walked_by(monkeypatch, unsure):
    """It had counted three, and the game had taken only two. No card ever opened for the third one, but it kept its place and its turns."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=0, money=5000)
    there, nobody, said = bot.match.units[0], B.Unit(0.75, 0.7, "1", last_cost=200, unsure=3 * unsure), []
    there.unsure, bot.log = 3, lambda name, text: said.append(text)
    bot.match.units.append(nobody)
    for i in range(12):
        turn(bot, hands, 30.0 * i)
    assert there in bot.match.units and (nobody in bot.match.units) == (not unsure)
    assert not there.unsure and any("walked by" in line for line in said) == unsure


def test_the_others_from_that_slot_wait_for_the_same_price(monkeypatch):
    """They cost the same, so it needn't open their cards to find out. But one with another level doesn't wait for that."""
    bodies = [(768, 288), (960, 288)]
    world, bot, hands = _upgrade_run(monkeypatch, bodies, plays=20, world=_to_the_dollar(monkeypatch, 1100, bodies))
    assert _e(hands) == 0 and hands.focused == 1 and [u.next_cost for u in bot.match.units] == [1200, 1200]
    second = bot.match.units[1]
    second.level, second.last_cost, second.paid = 3, 1600, (1200, 1600)
    assert second.next_cost == 2240
    bot.match.costs["1", 3] = False, 2150
    bot._slot("1").price = 600
    assert "slot 1: $600, its levels: $1,200, ?, about $2,150" in bot.story()[0].split("\n")
    bot.match.costs["1", 2] = True, 1700
    assert "slot 1: $600, its levels: $1,200, $1,700 in a match before, about $2,150" in bot.story()[0].split("\n")


def test_what_a_level_has_cost_tells_what_it_costs_the_others(monkeypatch):
    """In a small window the price is too small to be read. The first one is tried too early, the second one isn't any more."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 288)], plays=1, money=1250)
    assert sorted(world.levels) == [1, 2] and world.money == 50
    before = _e(hands)
    for i, world.money in enumerate((900, 1000, 1150)):
        for k in range(5):
            turn(bot, hands, 100.0 + 20 * i + 2 * k)
    assert _e(hands) == before and sorted(world.levels) == [1, 2]
    world.money = 1200
    for i in range(5):
        turn(bot, hands, 300.0 + 2 * i)
    assert world.levels == [2, 2]


class SaysTooMuch(AtTheSide):
    """The card says $ 10000 whatever the next level costs: read wrong, or the one of a dearer unit."""

    def frame(self):
        img = self.base.copy()
        if self.open is not None:
            card, (x, y), _ = self.CARDS["max" if self.levels[self.open] == 4 else "10000"]
            img[y:y + card.shape[0], x:x + card.shape[1]] = card
        return img


def test_a_price_that_the_unit_cannot_have_does_not_stop_its_upgrades(monkeypatch):
    """For two testers no unit went up in whole matches. A card that says more than there is kept E from being pressed, and no
    upgrade costs that many times what the unit cost."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=60, world=SaysTooMuch, money=6000)
    assert world.levels == [4] and bot.misread


def test_a_price_that_the_unit_cannot_have_is_not_waited_for(monkeypatch):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=10, world=SaysTooMuch, money=1000)
    assert world.levels == [1] and _e(hands) == 1 and bot.match.units[0].needs == round(1000 * B.MORE_MONEY)
    world.money = 6000
    for i in range(60):
        turn(bot, hands, 300.0 + 2 * i)
    assert world.levels == [4]


def test_buys_an_upgrade_as_soon_as_it_can_be_paid_when_its_price_is_read_far_too_high(monkeypatch):
    """Read off the button it may be a number that no upgrade costs, and 1400 are enough for this one."""
    real = B.unit_card
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): real(img) and replace(real(img), price=0 if real(img).most else 10 ** 100))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=10, world=SaysTooMuch, costs=(1400, 2000, 3000), money=1400)
    assert world.levels == [2] and bot.match.units[0].needs < 10 ** 5


def test_the_log_says_it_when_no_unit_gets_better_with_enough_money(monkeypatch):
    """With 5 of 12 testers whole matches went by like that without a word."""
    world, bot, hands = _upgrade_run(monkeypatch, [(100, 100)], plays=0)                # no click opens this one
    lines, bot.log = [], lambda name, text: lines.append(text)
    for i in range(300):
        turn(bot, hands, 2.0 * i)
    said = [line for line in lines if line.startswith("no unit got better in this match")]
    assert len(said) == 1 and said[0].endswith(f"saw: {B.NO_UPGRADES} x no card, E took nothing")


@pytest.mark.parametrize("digits", [6, 104])
@pytest.mark.parametrize("paid", [0, 300])
def test_a_price_read_with_far_too_many_digits_holds_no_upgrade_up(monkeypatch, digits, paid):
    """Since the price on a card at the side is read, five testers got no upgrade in whole matches: E waited for that much money."""
    real = vision._says_aside
    monkeypatch.setattr(vision, "_says_aside", lambda button: (True, 0) if real(button)[0] else (False, digits))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 288)], plays=20, world=AtTheSide, costs=(600, 900, 1300), money=20000,
                                     paid=paid)
    assert world.levels == [4, 4]
    lines = bot.story()[0].split("\n")
    if paid:
        assert any(line.startswith("prices that can't be right: ") and f" x {digits} digits" in line for line in lines)
        png = next(line for line in lines if line.startswith("the button of the last one")).split(": ")[1]
        picture = cv2.imdecode(np.frombuffer(bytes.fromhex(png), np.uint8), 1)
        assert picture.shape == bot.match.odd_button.shape and (picture == bot.match.odd_button).all()


def test_a_report_shows_no_button_when_no_price_was_odd(monkeypatch):
    _, bot, _ = _upgrade_run(monkeypatch, [(768, 288)], plays=4)
    assert not [line for line in bot.story()[0].split("\n") if "button" in line]


@pytest.mark.parametrize("world", [Carded, AtTheSide], ids=["above the unit", "at the side"])
def test_goes_on_when_the_money_can_not_be_read_right_after_an_upgrade(monkeypatch, world):
    """In the picture right after it something may lie on the money, and the card still tells the next price."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=0, world=world)
    real, blind = bot._went_up, []

    def went_up(*what):
        blind.append(True)
        try:
            return real(*what)
        finally:
            blind.clear()
    bot._went_up, bot.money.read = went_up, lambda img: None if blind else world.money
    for i in range(20):
        bot.frame = world.frame()
        turn(bot, hands, float(i * 2))
    assert world.levels == [4]


def test_a_unit_whose_price_is_not_known_is_upgraded_as_well(monkeypatch):
    """Then nothing tells that the price on its card can't be right."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=20, world=SaysTooMuch, money=6000, paid=0)
    assert world.levels == [4]


class DeafToE(Carded):
    """E buys nothing here, as for a player who has that on another key. A click on the green button of the card does."""
    deaf, clicked = True, 0

    def on_key(self, k):
        if k != "E" or not self.deaf:
            super().on_key(k)

    def on_click(self):
        card = B.unit_card(self.frame()) if self.open is not None else None
        x, _, _, y, w, h = card.buttons if card is not None else (0, 0, 0, 0, 0, 0)
        if not (0 <= self.cursor[0] - x < w and 0 <= self.cursor[1] - y < h):
            return super().on_click()
        self.clicked += 1
        Placed.on_key(self, "E")


class DeafAtTheSide(DeafToE, AtTheSide):
    pass


@pytest.mark.parametrize("world", [DeafToE, DeafAtTheSide], ids=["above the unit", "at the side"])
def test_clicks_the_button_on_the_card_when_e_buys_nothing(monkeypatch, world):
    """E comes first every time: that one is known to work in the game, and a click on the button is not."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=60, world=world)
    assert world.levels == [4] and world.clicked == 3 and _e(hands) == 3


@pytest.mark.parametrize("price", [0, 10 ** 6], ids=["no price", "a price that no upgrade has"])
def test_clicks_the_button_also_when_the_price_on_the_card_is_not_read(monkeypatch, price):
    """The money is enough for any next level of that unit, so there is no need to know what it says."""
    real = B.unit_card
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): real(img) and replace(real(img), price=0 if real(img).most else price))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=60, world=DeafAtTheSide)
    assert world.levels == [4] and world.clicked == 3


class NowAndThenDeaf(DeafToE):
    """Every other click on that button does nothing."""

    def on_click(self):
        money, levels, clicked = self.money, self.levels[:], self.clicked
        super().on_click()
        if self.clicked > clicked and self.clicked % 2:
            self.money, self.levels = money, levels


def test_goes_on_with_the_button_as_long_as_it_works_now_and_then(monkeypatch):
    """Three clicks in vain were enough for the whole match, however many had worked in between."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 288)], plays=200, world=NowAndThenDeaf)
    assert world.levels == [4, 4] and world.clicked == 12, (world.levels, world.clicked, bot.match.pushed)


def test_gives_up_the_button_after_a_few_clicks_in_vain(monkeypatch):
    """Each one takes a second in which nothing else is done."""
    monkeypatch.setattr(DeafAtTheSide, "on_click", lambda self: setattr(self, "open", 0) if self.cursor[0] < 900 else None)
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=300, world=DeafAtTheSide)
    assert world.levels == [1] and bot.match.pushed == B.PUSHES


def test_never_clicks_a_button_beside_the_window(monkeypatch):
    """The card of a unit at the edge is partly out of the picture, and there is another window."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=0)
    monkeypatch.setattr(bot, "_is_open", lambda card: True)
    bot.frame = world.frame()
    for buttons in ((-60, 5, 70, 300, 50, 20), (20, 90, 160, -30, 50, 20), (20, 90, 160, 705, 50, 40)):
        assert not bot._buy(hands, Card((200, 300), False, 100, buttons=buttons), True)
    assert not hands.events


@pytest.mark.parametrize("money, went", [(50000, [4]), (1500, [1])], ids=["enough", "short"])
def test_leaves_the_button_alone_where_e_works_or_the_money_is_short(monkeypatch, money, went):
    monkeypatch.setattr(DeafToE, "deaf", False)
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=20, world=DeafToE, costs=(1800, 2400, 3000), money=money,
                                     paid=1000)
    assert world.levels == went and world.clicked == 0


def test_a_report_says_what_the_tries_to_upgrade_in_vain_saw(monkeypatch):
    _, bot, hands = _upgrade_run(monkeypatch, [(100, 100)], plays=14)                    # no click opens this one
    line = next(line for line in bot.story()[0].split("\n") if line.startswith("upgrades in vain: "))
    assert line == f"upgrades in vain: {_e(hands)} x no card, E took nothing" and _e(hands) >= len(B.AIMS)


def test_a_report_says_what_a_card_said_that_kept_it_from_an_upgrade(monkeypatch):
    _, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=10, world=SaysTooMuch, money=1000)
    assert "upgrades in vain: 1 x a card that said $10,000 or more, E took nothing" in bot.story()[0].split("\n")
    row = bot.match.row                              # its three buttons, as they were, for the report
    assert row is not None and row.shape[1] > 250 and unit_card(np.pad(row, ((200, 200), (200, 200), (0, 0)))) is not None


def test_a_unit_behind_another_one_is_upgraded_as_well(monkeypatch):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 258)], plays=60, world=Hidden)
    assert world.levels == [4, 4] and _e(hands) <= 6 + 2 and all(u.maxed for u in bot.match.units)
    assert hands.focused <= 6 + 2 * len(B.AIMS)


class Foreign(Hidden):
    """The one in front belongs to another player. Its card opens as well, but E does nothing there."""

    def on_key(self, k):
        if k != "E" or self.open != 0:
            super().on_key(k)


def test_a_unit_behind_one_of_another_player_is_upgraded_as_well(monkeypatch):
    """That card says four digits, so it could just as well be too dear yet. But no unit's next level costs so much more than the
    one before."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 258)], plays=0, world=Foreign, money=3000)
    del bot.match.units[0]
    for i in range(30):
        world.money += 100
        turn(bot, hands, 2.0 * i)
    assert world.levels == [1, 4] and bot.match.units[0].maxed, (world.levels, bot.match.units)


class Owned(Placed):
    """The cards are at the side of the screen, and above them stands whose unit it is. The last one belongs to somebody else, and stands
    in front of the others: E does nothing on its card."""

    def __init__(self, money, bodies):
        super().__init__(money, bodies)
        self.pictures, self.wasted, self.theirs = {}, 0, len(bodies) - 1

    def on_click(self):
        super().on_click()
        x, y = self.bodies[self.theirs]
        if abs(self.cursor[0] - x) < 14 and abs(self.cursor[1] - y) < 30:
            self.open = self.theirs

    def on_key(self, k):
        if k == "E" and self.open == self.theirs:
            self.wasted += 1
        else:
            super().on_key(k)

    def frame(self):
        if self.open is None:
            return self.base.copy()
        what = self.open == self.theirs, self.levels[self.open]
        if what not in self.pictures:
            img = self.pictures[what] = self.base.copy()
            shapes.owned(img, "SomebodyElse" if what[0] else "TestFox_12", "MAX" if what[1] == 4 else f"$ {self.COSTS[what[1] - 1]}")
        return self.pictures[what]


@pytest.mark.parametrize("name", ["TestFox_12", "Account 1", "OtherFox_7"], ids=["known", "unknown", "wrong in the log"])
def test_a_unit_beside_one_of_another_player_is_upgraded_as_well(monkeypatch, name):
    """On a card with another name E is only pressed once. Two units that it has paid for tell what its own name is, if the log doesn't."""
    places = [(0.3, 0.4), (0.45, 0.4), (0.75, 0.4), (0.76, 0.4)]
    world, bot, hands = _upgrade_run(monkeypatch, [(384, 288), (576, 288), (944, 288), (971, 288)], plays=0, world=Owned, places=places)
    said, bot.name, bot.log = [], name, lambda who, text: said.append(text)
    del bot.match.units[-1]
    for i in range(150):
        bot.frame = world.frame()
        turn(bot, hands, 2.0 * i)
    assert world.levels == [4, 4, 4, 1] and world.wasted == 1 and bot.mine == "TestFox_12"
    assert any("can't open one of the slot 1 units" in line for line in said) and len([e for e in hands.events if e[0] == "click"]) <= 24
    world.open = 3                                       # and it knows from now on whose that one is
    assert bot._whose(B.owner(world.frame(), B.unit_card(world.frame()))) is False


class Told(Placed):
    """The hotbar is there, and the open card says what the unit does, and whose it is."""
    CARDS = {name: cv2.imread(str(ROOT / "tests" / "open_cards" / f"{name}.png")) for name in ("booster", "hits")}
    does, whose = "booster", "TestFox_12"

    def on_key(self, k):
        if k != "E" or self.whose == "TestFox_12":
            super().on_key(k)

    def frame(self):
        img = self.base.copy()
        img[468:] = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))[468:]
        if self.open is not None:
            card, (x, y) = self.CARDS[self.does], self.bodies[self.open]
            x, y = x - 91, y - 212                       # right above the unit
            img[y:y + card.shape[0], x:x + card.shape[1]] = card
            shapes.owner(img, self.whose, x + 107, y - 16, 8.25)
        return img


def _told_by_its_card(monkeypatch, folder, does, slot, whose="TestFox_12", beside=None):
    """Two units from that slot are upgraded, and their cards say what they do: (the bot, its picture of the hotbar, what it said)."""
    monkeypatch.setattr(B.config, "FILE", folder / "settings.json")
    monkeypatch.setattr(Told, "does", does), monkeypatch.setattr(Told, "whose", whose)
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 432), (960, 432)], plays=0, world=Told, places=[(0.6, 0.6), (0.75, 0.6)])
    said, bot.name, bot.log = [], "TestFox_12", lambda who, text: said.append(text)
    for unit in bot.match.units:
        unit.slot = slot
    if beside:
        bot.match.units += [replace(unit, slot=beside, level=4, sure=True) for unit in bot.match.units]
    bot._slot(slot).booster = bot.prices.boosters(world.frame())[slot]
    for i in range(10):
        bot.frame = world.frame()
        turn(bot, hands, 2.0 * i)
    return bot, world.frame(), said


def test_a_unit_whose_card_says_that_it_only_makes_others_stronger_is_one_from_then_on(monkeypatch, tmp_path):
    """The picture on its hotbar card is a new one. After that it is known, also the next time the app is started."""
    bot, img, said = _told_by_its_card(monkeypatch, tmp_path, "booster", "1")
    assert bot._slot("1").booster and len([line for line in said if "slot 1 only makes others stronger" in line]) == 1
    assert bot.prices.boosters(img)["1"] and len(list((tmp_path / "boosters").iterdir())) == 1
    after = B.Bot(FakeWin(), {"slots": ["1"]}, lambda *a: said.append(a[1]))
    after.match, after.frame = B.Match(started=0.0), img
    after._read_prices(100.0)
    assert after._slot("1").booster and "slot 1 only makes others stronger" in " ".join(said[-2:])


def test_a_unit_whose_card_says_that_it_hits_is_no_longer_taken_for_one_that_does_not(monkeypatch, tmp_path):
    """Its picture had been learned by mistake."""
    img = Told(0, []).frame()
    assert B.PriceReader(tmp_path / "boosters").learn(img, "1")
    bot, img, said = _told_by_its_card(monkeypatch, tmp_path, "hits", "1")
    assert bot._slot("1").booster is False and bot.prices.boosters(img)["1"] is False and not list((tmp_path / "boosters").iterdir())
    assert len([line for line in said if "slot 1 doesn't only make others stronger" in line]) == 1


@pytest.mark.parametrize("whose, beside", [("SomebodyElse", None), ("TestFox_12", "3")], ids=["of another player", "from another slot"])
def test_a_card_that_may_be_the_one_of_another_unit_says_nothing_about_a_slot(monkeypatch, tmp_path, whose, beside):
    bot, img, said = _told_by_its_card(monkeypatch, tmp_path, "booster", "1", whose, beside)
    assert bot._slot("1").booster is False and not (tmp_path / "boosters").exists() and not any("stronger" in line for line in said)
    assert bot.cards                                     # it did see them


def _above(x, y, stud=20.0, **says):
    """A card as it is above a unit at that place in the picture, in pixels."""
    wide, high = 2.85 * stud, 0.8 * stud
    left, top = x + 0.7 * stud - wide / 2, y - 5.4 * stud - high / 2
    return Card(**{"sell": (round(left + 1.5 * wide), round(top + high / 2)), "most": False, "price": 0, **says},
                buttons=(left - 1.05 * wide, left, left + 1.05 * wide, top, wide, high))


@pytest.fixture
def learns(monkeypatch, tmp_path):
    """learns(says, ...) opens the card of a unit from slot 1 in the middle of the picture, in a new match. learns.reads: how often one was
    read, learns.saved(): the pictures on the disk."""
    monkeypatch.setattr(B.config, "FILE", tmp_path / "settings.json")
    bot = B.Bot(FakeWin(), {"slots": ["1"]}, lambda *a: None)
    bot._whose = lambda *a: True

    def learns(says, others=(), aside=False, off=(0, 0), hotbar=None, times=1):
        """others: (slot, studs to the right, studs nearer to the camera). off: how far beside the unit the card is, in studs."""
        monkeypatch.setattr(B, "only_boosts", lambda img, card: learns.reads.append(1) or says)
        bot.frame = Told(0, []).frame() if hotbar is None else hotbar
        shape, m = bot.frame.shape, B.Match(started=0.0)
        (h, w), eye, bot.match = shape[:2], m.eye, m
        right, ahead = eye.ground(0.5, 0.5, shape)
        m.units = [B.Unit(0.5, 0.5, "1")] + [B.Unit(*eye.on_screen(right + x, ahead - z, shape), slot) for slot, x, z in others]
        slot, stud = bot._slot("1"), float(eye.stud(0.5)) * h
        slot.price, slot.booster = 600, bot.prices.boosters(bot.frame).get("1")
        card = replace(_above(w / 2 + off[0] * stud, h / 2 + off[1] * stud, stud), aside=aside)
        for _ in range(times):
            bot._learn(m.units[0], card, bot.frame, None, (w // 2, h // 2 - round(5 * stud)))
        return slot.booster
    learns.bot, learns.reads, learns.saved = bot, [], lambda: sorted((tmp_path / "boosters").glob("*.png"))
    return learns


@pytest.mark.parametrize("aside", [False, True], ids=["above it", "at the side"])
@pytest.mark.parametrize("beside", [(3, 2), (-3, 2), (3.8, 0), (0, 2)], ids=str)
def test_a_card_teaches_nothing_when_that_click_may_have_opened_a_unit_from_another_slot(learns, beside, aside):
    """A click opens the one in front, also up to 4 studs beside it. What it learned from that stayed on the disk."""
    off = (0, 0) if aside else beside
    assert learns(True, [("3", *beside)], aside, off) is False and learns.saved() == []
    assert learns(True, [("3", *beside)], aside) is False and learns.saved() == []          # above the right one it may be both of theirs
    assert learns.bot.prices.learn(learns.bot.frame, "1")
    kept = learns.saved()
    assert learns(False, [("3", *beside)], aside, off) is True and learns.saved() == kept and len(kept) == 1
    assert learns(False, [("3", 6, 2), ("1", *beside)], aside) is False and learns.saved() == []               # those can't have been it


def test_a_card_above_another_place_teaches_nothing(learns):
    """It can be the one of a unit you have placed yourself, so it knows nothing about it."""
    assert learns(True, off=(3, 1.5)) is False and learns.saved() == []
    assert learns(True, off=(0.4, 0.2)) is True and len(learns.saved()) == 1
    assert learns(False, off=(3, 1.5)) is True and len(learns.saved()) == 1


@pytest.mark.parametrize("says", [True, False, None])
def test_what_a_card_said_is_remembered_for_the_next_matches(learns, says):
    """Reading one takes up to half a second, and nobody else has the mouse then."""
    for _ in range(3):
        assert learns(says, times=5) is bool(says)
    assert len(learns.reads) == (B.ASKS if says is None else 1)
    larger = cv2.resize(learns.bot.frame, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    before = len(learns.reads)
    learns(says, hotbar=larger)                          # there it may be readable
    assert len(learns.reads) == before + 1


def test_what_a_card_said_does_not_count_for_another_unit_in_that_slot(learns):
    """At the same price, so only the picture on its hotbar card tells."""
    learns(False)
    other = learns.bot.frame.copy()
    low, row = learns.bot.prices.cards(other)
    x, y, w, _ = row["1"]
    y += other.shape[0] - low.shape[0]
    other[y - round(0.68 * w):y - round(0.04 * w), x:x + w] = other[y - round(0.68 * w):y - round(0.04 * w), x:x + w][::-1, ::-1].copy()
    assert learns(True, hotbar=other) is True and len(learns.reads) == 2


def test_a_picture_counts_more_than_what_a_card_said_in_a_match_before(learns):
    learns(False)
    assert learns.bot.prices.learn(learns.bot.frame, "1")
    assert learns(None) is True and len(learns.reads) == 2 and len(learns.saved()) == 1    # so it reads it once more


def test_a_card_that_cannot_be_read_is_not_read_again_and_again(monkeypatch, tmp_path):
    """In a small window its letters are too small. Reading takes a moment, and that would be spent at every upgrade."""
    reads, opened, learn = [], [], B.Bot._learn
    monkeypatch.setattr(B, "only_boosts", lambda img, card: reads.append(1))
    monkeypatch.setattr(B.Bot, "_learn", lambda self, *a: (opened.append(1), learn(self, *a))[1])
    bot, img, said = _told_by_its_card(monkeypatch, tmp_path, "booster", "1")
    assert len(opened) > B.ASKS == len(reads) and bot._slot("1").booster is False


def test_one_card_does_not_count_more_than_a_picture_that_came_with_the_app(monkeypatch, tmp_path):
    """The card of a unit that stands in front of it may have opened instead."""
    endo = next(key for key, yes in B.PriceReader().boosters(Told(0, []).frame()).items() if yes)
    bot, img, said = _told_by_its_card(monkeypatch, tmp_path, "hits", endo)
    assert bot._slot(endo).booster and not any("doesn't only make" in line for line in said)


@pytest.mark.parametrize("always", [False, True], ids=["until it learns that name", "whatever it learns"])
def test_a_name_that_is_read_wrong_does_not_stop_the_upgrades(monkeypatch, always):
    """All of its own cards seem to belong to somebody else. In one version a price was taken for MAX on every card, and a match was
    lost with $42,000 left and all units at level 1."""
    img = np.full((720, 1280, 3), 70, np.uint8)
    shapes.owned(img, "SomebodyElse")
    letters, said = B.owner(img, B.unit_card(img)), []
    monkeypatch.setattr(B, "owner", lambda img, card: letters)
    if always:
        monkeypatch.setattr(B, "is_name", lambda letters, name: letters is not None and False)
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 288), (1152, 288)], plays=0, world=AtTheSide, money=1300)
    bot.name = bot.mine = "TestFox_12"
    bot.log = lambda who, text: said.append(text)
    for i in range(250):
        world.money += 150
        bot.frame = world.frame()
        turn(bot, hands, 2.0 * i)
    assert world.levels == [4, 4, 4] and bot.stats["upgrades"] == 9 and all(u.maxed for u in bot.match.units)
    assert len([line for line in said if "seemed to belong to another player" in line]) == 1


class Swapping(Placed):
    """Both can go up. But after the first level, the card of the other one is open."""
    price = 1600

    def on_key(self, k):
        super().on_key(k)
        if k == "E":
            self.open = 1

    def card(self):
        return None if self.open is None else _above(*self.bodies[self.open], most=self.open and not self.price, price=self.price)


@pytest.mark.parametrize("price", [1600, 0], ids=["with a price", "MAX"])
def test_presses_nothing_more_when_the_card_of_another_unit_is_open_after_a_level(monkeypatch, price):
    monkeypatch.setattr(Swapping, "price", price)
    places = [(0.6, 0.4), (0.64, 0.45)]
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (819, 324)], plays=0, world=Swapping, places=places)
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): world.card())
    bot.match.fits.add("1")
    bot._upgrade(hands, bot.match.units[0], world.money, 0.0)
    assert world.levels == [2, 1] and _e(hands) == 1 and bot.match.units[0].level == 2


class InFront(Swapping):
    """Only its right half can be clicked, everywhere else that opens the one in front of it."""

    def on_click(self):
        self.open = 0 if self.cursor[0] > 768 + 6 else 1

    def on_key(self, k):
        Placed.on_key(self, k)


@pytest.mark.parametrize("most", [0, len(B.AIMS)], ids=["", "after cards that said MAX"])
def test_a_unit_behind_one_of_its_own_is_soon_clicked_at_its_left_and_right(monkeypatch, most):
    """The pause grew after every few clicks, or it always clicked where units usually are."""
    aims = tuple((0, -up / 720) for up in (10, 30, 50))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (768, 330)], plays=0, world=InFront, places=[(0.6, 0.4), (0.6, 330 / 720)], aims=[aims])
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): world.card())
    unit = bot.match.units[0]
    unit.most, bot.match.units[1].level = most, 4
    bot.match.fits.add("1")
    for i in range(55):
        turn(bot, hands, 2.0 * i)
    assert world.levels[0] > 1 and world.levels[1] == 1 and bot.match.fronts, (world.levels, unit)


def test_a_unit_that_seems_to_be_at_its_highest_level_is_clicked_where_units_usually_are(monkeypatch):
    """Before it believes that, also when clicks have missed it before."""
    aims = tuple((0.03, -up / 720) for up in (10, 30, 50))
    world, bot, hands = _upgrade_run(monkeypatch, [(100, 100)], plays=0, places=[(0.6, 0.4)], aims=[aims])
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): _above(768, 288, most=True))
    unit = bot.match.units[0]
    unit.most, unit.misses = len(B.AIMS) - 1, 10
    for i in range(4):
        bot._upgrade(hands, unit, world.money, 2.0 * i)
    clicks = [at for what, at in hands.events if what == "click"]
    assert sorted(clicks[1:]) == [(768, 240), (768, 260), (768, 288)] and unit.maxed, clicks


class Close(Carded):
    """Two units, and one of them hides the other one up to its head."""
    near = 0

    def on_click(self):
        self.open = self.near if self.cursor[1] > 250 else 1 - self.near


@pytest.mark.parametrize("near", [0, 1], ids=["the one in front first", "the one behind first"])
def test_a_unit_gets_its_levels_when_they_went_to_the_one_in_front_of_it(monkeypatch, near):
    """The first clicks on it open the other one."""
    monkeypatch.setattr(Close, "near", near)
    places = [(0.6, 0.45), (0.61, 0.4)]
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 324), (781, 288)], plays=60, world=Close, places=places[::-1] if near else places)
    assert world.levels == [4, 4] and _e(hands) <= 6 + 2 and all(u.maxed for u in bot.match.units)
    assert hands.focused <= 2 + 3 * len(B.AIMS)


def test_a_unit_whose_body_was_seen_at_its_neighbour_is_upgraded_as_well(monkeypatch):
    """Every click on that body opens the neighbour, and that one is at its highest level already."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (832, 288)], plays=60, world=Carded, levels=[4, 1],
                                     places=[(0.6, 0.4), (0.65, 0.4)], aims=[B.AIMS, ((-0.05, 0), (-0.05, -0.01), (-0.05, 0.01))])
    assert world.levels == [4, 4] and _e(hands) <= 3 + 2 and all(u.maxed for u in bot.match.units)


def test_does_not_look_for_lost_levels_for_ever(monkeypatch):
    """Both are at their highest level already, or one can't be opened at all."""
    monkeypatch.setattr(Close, "on_click", lambda self: setattr(self, "open", 0))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 324), (781, 288)], plays=60, world=Close, places=[(0.6, 0.45), (0.61, 0.4)])
    assert world.levels == [4, 1] and all(u.maxed for u in bot.match.units) and hands.focused <= 2 + 2 * len(B.AIMS)


def test_a_card_whose_price_cannot_be_read_changes_nothing(monkeypatch):
    real = B.unit_card
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): real(img) and replace(real(img), most=False, price=0))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=60, world=Carded)
    assert world.levels == [4] and _e(hands) == 3 and hands.focused == 3 and bot.match.units[0].maxed


def test_a_card_that_says_max_by_mistake_does_not_stop_the_upgrades(monkeypatch):
    """It was read wrong in one kind of window, so there was a night with six units at level 1 and $42,000 left."""
    real = B.unit_card
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): real(img) and replace(real(img), most=True, price=0))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 288)], plays=60, world=AtTheSide)
    assert world.levels == [4, 4] and _e(hands) == 6 and all(u.maxed for u in bot.match.units)


def test_goes_by_the_cards_again_in_the_next_match(thinks):
    """Money that went away for another reason is enough to think that a card was wrong. After that it didn't believe any of them until
    the app was started anew."""
    img = np.full((720, 1280, 3), 70, np.uint8)
    shapes.owned(img, "TestFox_12", "MAX")
    assert thinks._read_card(img).most
    thinks.misread = True
    assert not thinks._read_card(img).most
    thinks._start(img)
    assert thinks._read_card(img).most


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (1366, 705), (816, 638), (958, 599), (960, 1017), (3440, 1369)], ids=str)
def test_no_click_on_a_unit_hits_the_speed_button(size):
    """That is at the bottom left, near the first units there, and a click changes the speed. So they aren't clicked on their left half."""
    (w, h), leans = size, tuple((-0.02, down) for _, down in B.AIMS)
    for tilt in np.arange(18, 30.5, 0.5):
        eye = camera.Eye(float(tilt))
        for x, y in B._free(eye.on_floor(B.layout.now.play, (h, w), B.APART, B.LEAST)):
            for aims, way, i in ((aims, way, i) for aims in (B.AIMS, leans) for way in range(5) for i in range(len(B.AIMS))):
                right, down = B.Unit(x, y, "1", aims=aims).aimed(i, way, float(eye.stud(y)) * h / w)
                away = math.dist(((x + right) * w, (y + down) * h), (46 / 1280 * w, 575 / 720 * h))
                assert away > 34 / 1280 * w, (tilt, x, y, aims, way, i)
    for x, y in (0.3, 0.8), (0.09, 0.6):
        assert B.Unit(x, y, "1").aimed(0, 3, 0.02) == pytest.approx((-0.02 * B.HALF, 0))


@pytest.mark.parametrize("size", [*shapes.WINDOWS, (1916, 547)], ids=str)
def test_no_unit_goes_under_the_button_of_the_unit_manager(size):
    """That one is at the right edge, halfway down, since January 2, 2027. A click on it opens a list that covers a third of the map, with a button that
    sells every unit."""
    (w, h), half = size, 0.033 * size[0]
    left, top, right, low = 0.9375 * w - half, h / 2 + 18 - half, 0.9375 * w + half, h / 2 + 29 + half + 0.013 * w
    for x, y in itertools.product(np.linspace(left, right, 9) / w, np.linspace(top, low, 9) / h):
        x, y = float(x), float(y)
        assert not B._free([(x, y)]) and not B._in_reach(B.Unit(x, y, "1")), (x, y)
        assert not B._clickable(np.array([x]), np.array([y]), x, y)[0], (x, y)
    assert len(B._free([(0.88, 0.5), (0.92, 0.3), (0.92, 0.75)])) == 3                    # around it there is still room


@pytest.mark.parametrize("which, at, gone", [("PC", (0.93, 0.53), False), ("PHONE", (0.87, 0.57), False), ("OPEN", (0.87, 0.55), False),
                                             ("PHONE", (0.92, 0.57), True), ("PHONE", (0.5, 0.2), True)])
def test_an_enemy_that_walks_past_behind_that_button_is_not_out_of_sight(monkeypatch, which, at, gone):
    """It is a small one. Enemies there counted as some that nobody sees from where the units are, and so it went to another side for them."""
    monkeypatch.setattr(layout, "now", getattr(layout, which))
    assert B._is_shown(at) is not gone and not B._free([at])


@pytest.mark.parametrize("seen", [True, False], ids=["cards can be seen", "cards can't be seen"])
def test_a_click_beside_a_unit_is_not_taken_for_too_little_money(monkeypatch, seen):
    """There is enough for the upgrade, but not so much that this is certain. No card opened, so the click missed."""
    world = (Carded if seen else Placed)(1300, [(768, 288), (960, 288 - 30)])
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": [], "upgrade": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    first, second = B.Unit(0.6, 0.4, "1", last_cost=600), B.Unit(0.75, 0.4, "1", last_cost=600)
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)), units=[first, second])
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    hands = FakeHands(world)
    bot._upgrade(hands, first, 1300, 0.0)
    for t in range(2):
        world.money = 1300
        bot._upgrade(hands, second, 1300, 1.0 + t)
    assert world.levels == ([2, 2] if seen else [2, 1])
    assert second.needs == (1000 if seen else 1495)              # four digits, says the card


# ---------------------------------------------------------------- only taking the mouse when there is something to do

def _nothing_to_do(bot, world):
    world.money = 10
    bot.match.slots = {k: B.Slot(k, price=p) for k, p in world.PRICES.items()}


def test_leaves_the_window_where_it_is_when_there_is_nothing_to_do(sim):
    bot, world, hands = sim
    _nothing_to_do(bot, world)
    assert not any(turn(bot, hands, float(t)) for t in range(0, 60, 2))
    assert hands.events == [] and not hasattr(hands, "focused")


def test_presses_q_every_ten_minutes_so_roblox_stays_connected(sim):
    """Roblox closes a window that got no input for 20 minutes. With every unit maxed there is nothing else to press."""
    bot, world, hands = sim
    _nothing_to_do(bot, world)
    bot.touched = 0.0
    pressed = [t for t in range(0, 3600, 5) if turn(bot, hands, float(t))]
    assert pressed == [600, 1200, 1800, 2400, 3000]
    assert set(hands.events) == {("key", "Q")}


@pytest.mark.parametrize("under", [True, False], ids=["another one lies over it", "nobody knows why"])
def test_says_when_a_window_gives_no_picture(sim, monkeypatch, under):
    """With "Stop white flashes" on the picture comes from the screen, and a window that lies under another program's has none.
    A tester's second account never pressed Play Again like that, and nothing told them why."""
    bot, world, hands = sim
    said, clock, there = [], [500.0], [True]
    bot.log = lambda name, text: said.append(text)
    bot.cfg["from_screen"] = True
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame() if there[0] else None)
    monkeypatch.setattr(B.system, "under", lambda hwnd: under)
    bot.win = FakeWin()
    bot.observe()
    was, there[0] = bot.state(), False
    for clock[0] in (505.0, 515.0):                     # a moment without one is nothing
        bot.observe()
    assert not said and bot.state() == was
    clock[0] = 500.0 + B.UNSEEN_S + 6
    bot.observe()
    bot.observe()
    assert len(said) == 1 and "can't see this window" in said[0] and ("Stop white flashes" in said[0]) is under, said
    assert bot.state() == "Can't see it"                # the app marks a line that begins like this
    there[0] = True
    bot.observe()
    assert bot.state() == was and len(said) == 1
    there[0] = False
    bot.observe()
    clock[0] += B.UNSEEN_S + 1
    bot.observe()
    assert len(said) == 2                               # the next time it says so again
    bot.win.hidden = True                               # a minimized one has its own words
    bot.observe()
    assert bot.state() == "Minimized"


@pytest.mark.parametrize("wave, units, waits", [((3, 15), 1, B.UNDER_S), ((15, 15), 1, B.HIDDEN_S), ((0, 15), 0, B.HIDDEN_S)],
                         ids=["in the middle", "in the last wave", "nothing stands there yet"])
def test_comes_to_the_front_to_be_seen(sim, monkeypatch, wave, units, waits):
    """Others lie over it and there is no picture. That isn't any input for Roblox, which closes a window without one after a while."""
    bot, world, hands = sim
    clock, front, there = [500.0], [8], [True]
    monkeypatch.setattr(bot, "_next_in_match", lambda now: None)               # there is nothing to do
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame() if there[0] else None)
    monkeypatch.setattr(B.system, "under", lambda hwnd: not there[0])
    monkeypatch.setattr(B.system, "front", lambda: front[0])
    bot.win, bot.touched = FakeWin(), 499.0
    bot.observe()
    bot.screen = "match"
    bot.match = B.Match(500.0, units=[B.Unit(0.5, 0.5, "1")] * units)
    (bot.match.wave, bot.match.total), bot.match.wave_at = wave, 500.0

    def comes(after):
        clock[0] += after
        bot.observe()
        assert (bot.frame is None) is (clock[0] >= 500 + B.KEPT_S) and bot.win.soon is (wave == (15, 15))
        return bot.wants_hands(clock[0])
    there[0] = False
    assert not comes(0.1) and not comes(waits - 0.2) and comes(0.3)
    bot.act(hands, clock[0])
    assert hands.events == [] and bot.touched == 499.0
    for times in 2, 4, 4:                                    # there was nothing to do, so it lets you be for longer, but not for too long
        assert not comes(times * waits - 0.2) and comes(0.3)
        bot.act(hands, clock[0])
    front[0] = bot.win.hwnd                                  # and when it is in front that is no use at all
    assert not comes(30)


def test_nothing_gets_a_picture_for_itself(sim, monkeypatch):
    """A window that can be seen in part gives a new one only now and then. The runner looked whether another account needed the mouse, saw
    Play Again there, and then the look that was to press it got no picture: a tester's account stood in the lobby every few nights."""
    bot, world, hands = sim
    clock, front, new = [500.0], [8], [cv2.imread(str(ROOT / "tests" / "screens" / "end_lost_1.jpg"))]
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(B.system, "grab", lambda win: new.pop() if new else None)
    monkeypatch.setattr(B.system, "under", lambda hwnd: front[0] != hwnd)
    monkeypatch.setattr(B.system, "front", lambda: front[0])
    bot.win, end = FakeWin(), new[0]
    assert bot.cannot_wait() and not new
    for clock[0] in 500.2, 502.9:
        bot.observe()
        assert bot.screen == "end" and bot.wants_hands(clock[0])
        assert hands.events == [] and bot.todo == bot._come_forward      # it is an old one, so it looks again before it clicks
    clock[0] = 503.1
    bot.observe()
    assert bot.frame is None
    front[0], new[:] = bot.win.hwnd, [end]
    bot.observe()
    assert bot.wants_hands(clock[0]) and bot.todo == bot._end
    bot.act(hands, clock[0])
    front[0], clock[0] = 8, 503.3
    bot.observe()
    assert [what for what, _ in hands.events] == ["click"] and bot.frame is None        # that one is from before the click


def test_makes_up_its_mind_once_about_a_picture(sim, monkeypatch):
    """What counts its looks would run out while there is nothing new to see."""
    bot, world, hands = sim
    clock, front, new, asked = [500.0], [8], [1], []
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(B.system, "grab", lambda win: new.pop() and world.frame() if new else None)
    monkeypatch.setattr(B.system, "under", lambda hwnd: True)
    monkeypatch.setattr(B.system, "front", lambda: front[0])
    monkeypatch.setattr(bot, "_next", lambda now: asked.append(now) or bot._stay_connected)
    bot.win = FakeWin()
    for clock[0] in 500.0, 500.5, 501.0:
        bot.observe()
        assert bot.wants_hands(clock[0]) and (bot.todo == bot._come_forward) is (clock[0] > 500)
    front[0] = bot.win.hwnd                              # something small on top of it: there it can't be seen any better
    bot.observe()
    assert bot.wants_hands(501.0) and bot.todo == bot._stay_connected and asked == [500.0]
    new.append(1)
    bot.observe()
    assert bot.wants_hands(501.0) and asked == [500.0, 501.0]


def test_a_night_it_cannot_see_may_be_over(sim, monkeypatch):
    """Then it counts the waves on, with the shortest ones there are. Endless has no end that would go by."""
    bot, _, _ = sim
    bot.screen, bot.match, bot.dark = "match", B.Match(900.0), 1000.0
    assert not bot._may_be_over(1e6)
    bot.match.wave, bot.match.total, bot.match.wave_at = 12, 15, 950.0
    assert not bot._may_be_over(1000 + 3 * B.WAVE_S - 1) and bot._may_be_over(1000 + 3 * B.WAVE_S)
    bot.dark = None                                          # it sees that it is still at that wave
    assert not bot._may_be_over(1e6)
    bot.match.wave = 15
    assert bot._may_be_over(0.0)
    bot.dark = 1000.0
    bot.match.total = None
    assert not bot._may_be_over(1e6)
    bot.screen = "end"
    assert bot._may_be_over(0.0)
    bot.screen = "lobby"
    assert not bot._may_be_over(1e6)


def test_opens_a_minimized_window_again(sim, monkeypatch):
    """A minimized window has no picture: nothing may be done from the last one it had."""
    bot, world, hands = sim
    monkeypatch.setattr(B.system, "grab", lambda win: None)
    bot.win = FakeWin()
    bot.win.hidden = True
    bot.observe()
    assert bot.screen == "hidden" and bot.frame is None
    assert turn(bot, hands, 0.0) and hands.focused == 1 and hands.events == []
    assert not turn(bot, hands, 5.0)                    # not again and again


def test_does_nothing_from_an_old_picture(sim, monkeypatch):
    bot, world, hands = sim
    there = [cv2.imread(str(ROOT / "tests" / "screens" / "end_lost_1.jpg"))]
    monkeypatch.setattr(B.system, "grab", lambda win: there.pop() if there else None)       # black while the game loads
    monkeypatch.setattr(B.system, "under", lambda hwnd: False)
    monkeypatch.setattr(B.system, "front", lambda: bot.win.hwnd)
    bot.observe()
    now = B.time.monotonic()
    assert bot.wants_hands(now)
    bot.observe()
    assert not turn(bot, hands, now) and hands.events == []


# ---------------------------------------------------------------- which match, which wave

@pytest.fixture
def watch(monkeypatch):
    """A bot that looks at saved pictures: watch("name", ...) shows it each one four times."""
    now = {"img": None}
    monkeypatch.setattr(B.system, "grab", lambda win: now["img"])
    said = []
    bot = B.Bot(FakeWin(), {"vote_steps": [], "endless_end": 150, "elevator": True}, lambda who, text: said.append(text))

    def show(*names):
        for name in names:
            path = next(ROOT.glob(f"tests/*/{name}.*"))
            now["img"] = cv2.imread(str(path))
            for _ in range(4):
                bot.observe()
        return bot
    show.said = said
    return show


def test_keeps_the_last_picture_of_the_match_itself(watch):
    """Not the black one after it, on which only the speed button is left. It is what a report shows."""
    bot = watch("match_night_15x")
    match = bot.played
    assert watch("match_teleport_hud").played is match is not None


def test_follows_the_wave(watch):
    bot = watch("match_2770a74")
    assert (bot.match.wave, bot.match.total, bot.match.endless) == (149, None, True)
    first = bot.match
    assert watch("match_35208b0").match is first and first.wave == 150
    bot = watch("choose_1", "match_night_15x")
    assert (bot.match.wave, bot.match.total, bot.match.endless) == (4, 15, False)


def test_a_wave_counts_only_after_three_looks(watch, monkeypatch):
    bot = watch("match_2770a74")
    monkeypatch.setattr(B.system, "grab", lambda win: cv2.imread(str(ROOT / "tests" / "frames" / "match_35208b0.png")))
    bot.observe(), bot.observe()
    assert bot.match.wave == 149
    bot.observe()
    assert bot.match.wave == 150


def test_the_wave_going_back_is_a_new_match(watch):
    first = watch("match_2770a74").match
    second = watch("match_21d051a").match
    assert second is not first and second.wave == 3 and second.units == []


def test_the_teleport_screen_is_not_a_match(watch):
    bot = watch("match_2770a74", "end_lost_1", "match_teleport_hud", "loading_grey", "loading_waiting")
    assert bot.match is None


def test_a_match_without_a_readable_wave_still_starts(watch, monkeypatch):
    """On a screen where the counter can't be read it plays the way it did before it could read waves."""
    clock = [1000.0]
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    bot = watch("match_night_15x")
    bot.match = None
    bot.waves.read = lambda img: None
    watch("match_night_15x")
    assert bot.match is None
    clock[0] += 30
    assert watch("match_night_15x").match is not None and not bot.match.endless


@pytest.fixture
def clock(watch, monkeypatch):
    """Looks at saved pictures as well, or at others, but so many seconds apart: clock(bot, name, seconds, looks). Something moves in them all
    the time, as in a game."""
    now = [1000.0]
    monkeypatch.setattr(B.time, "monotonic", lambda: now[0])

    def look(bot, name, seconds, looks=1, covered=False, moves=True):
        img = cv2.imread(str(next(ROOT.glob(f"tests/*/{name}.*")))) if isinstance(name, str) else name.copy()
        if covered:                                     # by Roblox's network statistics, for example
            img[img.shape[0] // 20:round(0.145 * img.shape[0]), img.shape[1] // 3:-img.shape[1] // 3] = 45
        monkeypatch.setattr(B.system, "grab", lambda win: img.copy())
        for i in range(looks):
            if moves:
                img[-8:, :8] = 40 + 20 * (i % 2)
            now[0] += seconds
            bot.observe()
        return bot.match
    return look


def test_a_match_starts_soon_when_something_is_over_the_counter(watch, clock):
    """It has money and cards all the same. Each match began 15 seconds late. A wave that is read later doesn't start it again."""
    bot = watch()
    assert clock(bot, "match_night_15x", 0.5, 7, covered=True) is None
    match = clock(bot, "match_night_15x", 0.5, 5, covered=True)
    assert match is not None and match.wave is None
    assert clock(bot, "match_night_15x", 0.5, 4) is match and (match.wave, match.total) == (4, 15)


@pytest.mark.parametrize("between", ["loading_grey", "error"])
def test_a_wave_only_stands_still_while_it_can_be_seen(watch, clock, between):
    """A tester's account had no connection for twenty minutes, and at the first look at its next match the app reported that the wave hadn't
    changed for five."""
    bot = watch()
    clock(bot, "match_night_15x", 0.5, 8)
    clock(bot, shapes.error(cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg")), 277) if between == "error" else between, 5.0, 80)
    clock(bot, "loading_grey", 0.5, 2)
    clock(bot, "match_night_15x", 0.5, 3, covered=True)
    assert bot.screen == "match" and bot.match.wave == 4 and bot.problem() is None
    clock(bot, "match_night_15x", 5.0, 62, covered=True)
    assert bot.problem() == "the wave hasn't changed for 5 minutes"


def test_says_so_when_the_game_is_frozen(watch, clock):
    """In a tester's window not a single point changed for four hours, and all the app said was that the wave hadn't changed. It looks the same
    for a while between two waves, too. And while there was no connection nobody has seen whether it moved."""
    bot, frozen = watch(), "the game's picture hasn't moved for 5 minutes, so Roblox is frozen here. Close Roblox and join again"
    clock(bot, "match_night_15x", 5.0, 50, moves=False)
    assert bot.screen == "match" and bot.problem() is None and bot.state() == "Wave 4 of 15"
    clock(bot, "match_night_15x", 5.0, 15, moves=False)
    assert bot.problem() == "the game is frozen" and bot.state() == "Roblox is frozen" and watch.said.count(frozen) == 1
    clock(bot, "match_night_15x", 5.0, 2)
    assert bot.problem() != "the game is frozen" and bot.state() == "Wave 4 of 15"
    clock(bot, "loading_grey", 5.0, 100, moves=False), clock(bot, "match_night_15x", 0.5, 8, moves=False)
    assert bot.screen == "match" and bot.problem() is None
    clock(bot, "match_night_15x", 5.0, 62, moves=False)
    assert bot.problem() == "the game is frozen" and watch.said.count(frozen) == 2


@pytest.fixture
def two(watch):
    """Two accounts on the same server. Something lies over the wave counter in the window of the first one."""
    first, second = watch(), B.Bot(FakeWin(), {"vote_steps": [], "endless_end": 150}, lambda who, text: None)
    first.others, second.others, first.server, second.server = lambda: [second], lambda: [first], "one", "one"
    return first, second


def test_an_account_that_cannot_see_the_wave_asks_the_others(two, clock):
    """Roblox's list of players lay over the counter of a tester's second account all night. So that one never knew it was playing Endless, and
    each run counted as a lost night."""
    first, second = two
    for _ in range(14):
        clock(second, "match_2770a74", 0.3), clock(first, "match_2770a74", 0.3, covered=True)
    match = first.match
    assert match is not None and match.wave is None                            # Roblox's log can be a few seconds behind
    for wave, name in (149, "match_2770a74"), (150, "match_35208b0"):
        for _ in range(9):
            clock(second, name, 0.3), clock(first, name, 0.3, covered=True)
        assert first.match is match and (match.wave, match.endless) == (wave, True)
    first.last, first.match = match, None
    first._count("losses")
    assert first.stats["runs"] == 1 and first.stats["losses"] == 0


def test_the_wave_of_another_account_begins_no_match(two, clock):
    """The other one can be in the next match already, or on another server, and what it saw a while ago says nothing."""
    first, second = two
    for _ in range(24):
        clock(second, "match_2770a74", 0.3), clock(first, "match_2770a74", 0.3, covered=True)
    match, units = first.match, [B.Unit(.4, .5, "1")]
    match.units = units
    assert match.wave == 149
    for _ in range(9):
        clock(second, "match_night_15x", 0.3), clock(first, "match_2770a74", 0.3, covered=True)
    assert second.match.wave == 4 and first.match is match and (match.wave, match.total, match.units) == (149, None, units)
    second.server = "two"
    for _ in range(9):
        clock(second, "match_35208b0", 0.3), clock(first, "match_2770a74", 0.3, covered=True)
    assert second.match.wave == 150 and match.wave == 149
    second.server = "one"
    clock(first, "match_2770a74", 5.0, 9, covered=True)
    assert match.wave == 149


def test_a_wave_that_nobody_reads_any_more_stands_still_for_nobody(two, clock):
    """The account that could see it has lost its connection. That says nothing about the match of the other one."""
    first, second = two
    for _ in range(26):
        clock(second, "match_2770a74", 0.3), clock(first, "match_2770a74", 0.3, covered=True)
    assert first.match.wave == 149
    clock(second, "loading_grey", 0.3, 4), clock(first, "match_2770a74", 5.0, 70, covered=True)
    assert first.screen == "match" and first.match.wave == 149 and first.problem() is None
    clock(first, "match_2770a74", 1.0, 4), clock(first, "match_2770a74", 5.0, 70, covered=True)          # but now it has read that itself
    assert first.problem() == "the wave hasn't changed for 5 minutes"


def test_an_account_goes_by_its_own_wave_first(two, clock):
    first, second = two
    for _ in range(24):
        clock(second, "match_35208b0", 0.3), clock(first, "match_2770a74", 0.3)
    assert (first.match.wave, second.match.wave) == (149, 150)


@pytest.mark.parametrize("known", [False, True], ids=["nobody sees it", "another account does"])
def test_says_so_when_the_wave_cannot_be_seen(two, clock, watch, known):
    first, second = two
    for _ in range(20):                                 # that is 40 seconds
        clock(second, "match_2770a74", 1.0, covered=not known), clock(first, "match_2770a74", 1.0, covered=True)
    assert not any("the wave" in text for text in watch.said)
    for _ in range(30):
        clock(second, "match_2770a74", 1.0, covered=not known), clock(first, "match_2770a74", 1.0, covered=True)
    assert sum("can't see the wave" in text and "Tab" in text for text in watch.said) == (not known)
    assert ("the wave: " in first.story()[0]) and not ("the wave: " in second.story()[0]) == known


@pytest.mark.parametrize("before", ["match_night_15x", "match_2770a74", None], ids=["after a night", "after Endless", "first"])
@pytest.mark.parametrize("name", [
    "choose_1", "choose_2", "choose_wide", "votes_1", "votes_endless", "loading_grey", "loading_waiting", "lobby_1", "lobby_2",
    "lobby_3", "end_lost_1", "end_lost_2", "match_teleport_hud", "match_popup_over_end"])
def test_no_match_starts_on_the_screens_between_two(watch, clock, name, before):
    bot = watch()
    if before:
        clock(bot, before, 0.5, 4), clock(bot, "end_lost_1", 0.5, 4)
    assert clock(bot, name, 0.5, 28) is None


@pytest.mark.parametrize("before, ended", [("match_night_15x", False), ("match_night_15x", True), (None, False)],
                         ids=["the end was not seen", "after the end", "first"])
def test_the_black_page_between_two_servers_is_nothing_else(watch, clock, before, ended):
    """It has the speed button of the match before. That made it an end screen it doesn't know, and when it stayed, a match."""
    bot = watch()
    bot.touched = B.time.monotonic()                    # it was made before this clock: else a computer that was just switched on
    if before:                                          # would have it press a key to stay connected, ten minutes too soon
        clock(bot, before, 0.5, 8)
    if ended:
        clock(bot, "end_lost_1", 0.5, 4)
    match = bot.match
    said = len(watch.said)
    assert clock(bot, "match_teleport_hud", 0.5, 80) is match and bot.screen == "loading" and watch.said[said:] == []
    assert bot.problem() is None and not turn(bot, FakeHands(World(0)), B.time.monotonic())
    clock(bot, "match_teleport_hud", 10, 16)             # and when it never goes away, it says so
    assert bot.problem() == "stuck on a screen it doesn't know" and bot.state() == "Stuck? Have a look"


def test_the_time_only_counts_from_when_there_are_money_and_cards(watch, clock):
    """The speed button is there before them, on a black picture. A match without a wave is one with enemies, so it wouldn't
    have looked for the path before they come."""
    bot = watch()
    assert clock(bot, "match_teleport_hud", 0.5, 28) is None
    assert clock(bot, "match_night_15x", 0.5, 3, covered=True) is None
    assert clock(bot, "match_night_15x", 0.5, 3).wave == 4


@pytest.mark.parametrize("seconds, shown, known", [
    (7, [0, 0, 1, 1, 2, 2, 3], [None, 0, 0, 0, 1, 1, 2]), (10, [0, 1, 2, 2, 3, 4, 5], [None, 0, 1, 1, 2, 3, 4]),
    (30, [2, 4, 7, 9, 11, 14, 15], [None, 2, 4, 7, 9, 11, 14])])
@pytest.mark.parametrize("total", [15, None], ids=["night", "Endless"])
def test_a_match_also_starts_on_a_very_slow_computer(watch, clock, seconds, shown, known, total):
    """With four windows there it can be ten seconds from one look to the next. The counter never showed the same wave three
    times, so the match never began."""
    bot, waves = watch(), []
    for wave in shown:
        bot.waves.read = lambda img: (wave, total)
        match = clock(bot, "match_night_15x", seconds)
        waves.append(match and match.wave)
    assert waves == known and match.total == total and sum("match started" in text for text in watch.said) == 1


@pytest.mark.parametrize("page, christmas, endless", [
    (night_page.votes(800, 5, "Hard"), True, False), (night_page.votes(801, 2, "Nightmare"), True, False),
    (night_page.votes(800, 3, "Easy", words="{} Gece"), True, False), (night_page.votes(1, 3, "Easy"), False, False),
    (night_page.endless_votes(2), False, True)], ids=["Christmas", "its second game", "in Turkish", "another night", "Endless"])
@pytest.mark.parametrize("foreign", [False, True], ids=["English", "another language"])
def test_knows_by_the_votes_what_gets_played(watch, clock, page, christmas, endless, foreign):
    """In a match of Christmas it looks for the path on the floor. The page has another title in every language."""
    bot = watch()
    clock(bot, night_page.foreign(page.copy()) if foreign else page, 0.5)
    assert (bot.state(), bot.christmas, bot.endless) == ("About to start", christmas, endless)
    clock(bot, "loading_grey", 0.5, 4), clock(bot, "match_night_15x", 0.5, 2)
    assert (bot.christmas, bot.endless) == (christmas, endless)


@pytest.mark.parametrize("w, h", [(1002, 1051), (1088, 1000), (858, 1000), (700, 1000), (800, 599), (1280, 720), (1920, 1009)], ids=str)
def test_knows_the_lobby_in_a_window_of_any_shape(watch, clock, w, h):
    """How far down its button is goes by the width of the window. In one as high as it is wide it was too far up to be seen, so two testers' accounts
    stood in the lobby for hours, on a screen the app didn't know."""
    lobby = cv2.imread(str(ROOT / "tests" / "screens" / "lobby_1.jpg"))
    img, button = cv2.resize(lobby[:, 200:900], (w, h)), cv2.resize(lobby[438:534, 1160:1260], None, fx=w / 1280, fy=w / 1280, interpolation=cv2.INTER_AREA)
    y, x = round(58 + 0.334 * w) - button.shape[0] // 2, round(0.945 * w) - button.shape[1] // 2
    img[y:y + button.shape[0], x:x + button.shape[1]] = button
    bot = watch()
    clock(bot, img, 0.5, 4)
    assert bot.screen == "lobby"


def test_closes_the_popup_in_a_small_window(watch):
    """Roblox's pop-ups have the same size in every window, so the X is just as far from the title."""
    bot = watch("match_2dd06fa")                                    # a real one, 800x599
    hands = FakeHands(World(0))
    assert turn(bot, hands, 0.0)
    (_, (x, y)), = hands.events
    assert abs(x - 242) < 8 and abs(y - 216) < 8


def test_a_popup_over_the_end_screen_is_closed_first(watch, monkeypatch):
    """In a small window it covers YES, and where YES would be is the pop-up's own button."""
    clock = [1000.0]
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    bot = watch("match_night_15x")
    over = shapes.popup(shapes.end(816, 638, won=True))
    monkeypatch.setattr(B.system, "grab", lambda win: over)
    for _ in range(20):
        clock[0] += 0.5
        bot.observe()
    hands = FakeHands(World(0))
    assert turn(bot, hands, clock[0])
    (_, (x, y)), = hands.events
    assert abs(x - 250) < 5 and abs(y - 162) < 5


def test_aims_higher_by_the_height_of_the_window(sim):
    """How big things in the 3D world look depends on that alone."""
    bot, world, hands = sim
    bot.frame = np.full((638, 816, 3), 70, np.uint8)
    bot._grab = lambda: bot.frame                       # its window has that size all the time
    unit = B.Unit(0.5, 0.5, "1", last_cost=600, aim=2)
    bot._upgrade(hands, unit, 1000, 0.0)
    assert hands.events[0] == ("click", (408, int(319 - 48 * 638 / 720)))


@pytest.mark.parametrize("size", [(800, 600), (1280, 720), (1920, 1080)], ids=str)
@pytest.mark.parametrize("x, y", [(0.07, 0.75), (0.93, 0.75), (0.07, 0.2), (0.93, 0.8), (0.045, 0.5), (0.955, 0.5)])
@pytest.mark.parametrize("placed", ["there", "in the middle"])
def test_never_clicks_beside_the_map_to_open_a_unit(sim, size, x, y, placed):
    """Out there are buttons, or another window. A camera that has turned can move a unit to the edge."""
    bot, (w, h) = sim[0], size
    bot.frame = np.zeros((h, w, 3), np.uint8)
    unit = B.Unit(x, y, "1")
    stud, at = bot._stud(unit) * w, (w / 2 if placed == "in the middle" else x * w)
    body = np.argwhere(np.ones((round(6 * stud), round(2 * stud)))) + (y * h - 6 * stud, at - stud)
    unit.aims = B._aims(body, at, y * h, w, h, stud)
    x0, y0, x1, y1 = B.layout.now.play
    for way in unit.ways:
        for i in range(len(B.AIMS)):
            right, down = unit.aimed(i, way, stud / w)
            assert min(x, x0) - 1e-6 <= x + right <= max(x, x1) + 1e-6 and y0 - 1e-6 <= y + down <= y1 + 1e-6, (way, i, right, down)


def test_a_unit_is_clicked_somewhere_else_when_something_small_covers_that_place(sim):
    """It can lie there for the whole match."""
    bot, world, hands = sim
    unit, left = B.Unit(0.5, 0.5, "1", last_cost=100, aims=((0, -.1), (-.04, -.1), (.04, -.1))), [400]
    covers(hands, lambda x, y: left[0] < x < left[0] + 260 and 200 < y < 500)
    for now in range(0, 100, 25):
        bot._upgrade(hands, unit, 1000, float(now))
    assert ("click", (691, 288)) in hands.events
    left[0] = 500                                        # all of it, and for hours: then it looks now and then
    clicks = len(hands.events)
    for now in range(100, 200000, 25):
        bot._upgrade(hands, unit, 1000, float(now))
        assert unit.again_at == now + B.MISSED_COOL_S
    assert len(hands.events) == clicks
    left[0] = 2000
    bot._upgrade(hands, unit, 1000, float(now + 25))
    assert len(hands.events) > clicks


def test_a_unit_that_has_turned_round_leans_the_other_way(sim):
    """It was seen leaning to the right in your hand, and since then it follows the enemies. In the reports of three players some
    units stayed at level 1 or 2 for a whole night, because every click went past them."""
    bot, world, hands = sim
    world.on_click = lambda: None                        # no card opens
    h, w = bot.frame.shape[:2]
    unit = B.Unit(0.5, 0.5, "1", last_cost=100, aims=((.02, -.1), (.03, -.15), (.01, -.02)))
    for now in 0.0, 0.5, 1.0, 30.0, 30.5, 31.0:
        bot._upgrade(hands, unit, 1000, now)
    beside = [round(at[0] / w - 0.5, 2) for what, at in hands.events if what == "click"]
    assert beside[3:] == [-.02, -.03, -.01] and unit.misses == 6
    assert min(beside[:3]) >= 0 and max(beside[:3]) == .01           # at first nearer to its middle, where it is more likely to open
    bot.match.units = [unit]
    first, *sells = [place for _, u, place, _ in bot._sell_points() if u is unit]
    sells = [round(right, 2) for right, _ in sells]
    assert first is None                                 # where it can be seen best then
    assert sells[:6] == [.02, .03, .01, *beside[3:]] and len(sells) == 12        # and it sells like that, too, and then tries its left and right half


def test_a_unit_that_does_not_open_is_clicked_on_its_body_before_a_pause(sim):
    """Beside it are only places where others stand in front of it, and here nobody does. The first one is above its head, so that comes lower."""
    bot, world, hands = sim
    world.on_click = lambda: None                        # no card opens
    h, w = bot.frame.shape[:2]
    unit = B.Unit(0.5, 0.5, "1", last_cost=100, aims=((0, -.2), (-.04, -.2), (.04, -.2)), body=((0, -.2), (.005, -.1), (.01, -.02)))
    bot.match.units = [unit]
    for now in 0.0, 0.5, 1.0:
        bot._upgrade(hands, unit, 1000, now)
    clicks = [(round(at[0] / w - 0.5, 3), round(at[1] / h - 0.5, 2)) for what, at in hands.events if what == "click"]
    assert [y for _, y in clicks] == pytest.approx([-.16, -.1, -.02], abs=0.025) and max(abs(x) for x, _ in clicks) <= 0.01 and unit.again_at > 10
    line = next(line for line in bot.story()[0].split("\n") if line.startswith("slot 1, level 1"))
    assert line.count("no card") == 3 and "clicks: +0.0 " in line                          # a report says what each of them did


class Neighbours(Carded):
    """Two units 77 pixels beside each other and 31 above. A click opens one up to 22 pixels beside its place, the lower one first."""

    def on_click(self):
        x, y = self.cursor
        on = [i for i, (left, top) in enumerate(self.bodies) if abs(x - left) <= 22 and -80 <= y - top <= 20]
        self.open = max(on, key=lambda i: self.bodies[i][1], default=None)
        self.opened = getattr(self, "opened", []) + [self.open]


@pytest.mark.parametrize("lean", [-28, 0, 28])
@pytest.mark.parametrize("aside", [False, True], ids=["", "after another one had opened"])
def test_two_units_side_by_side_get_their_own_levels(monkeypatch, lean, aside):
    """3 studs to the left of one of them is the body of the other one. That one went up two levels, and the first one was believed to be
    at its highest. lean: how far beside its place most of its body was seen."""
    size, bodies = (1024, 768), [(512, 309), (589, 278)]              # as in a full screen of that size
    world, bot, hands = _upgrade_run(monkeypatch, bodies, plays=0, world=Neighbours, places=[(x / 1024, y / 768) for x, y in bodies])
    world.base = np.full((768, 1024, 3), 70, np.uint8)
    for u, (x, y) in zip(bot.match.units, bodies):
        body = np.argwhere(np.ones((60, 30))) + (y - 70, x + lean - 15)
        stud = float(bot.match.eye.stud(y / 768)) * 768
        u.aims, u.body, u.aim = B._aims(body, x, y, *size, stud), B._on_body(body, x, y, *size, stud), int(aside)
    levels = []
    for i in range(12):
        bot.frame = world.frame()
        turn(bot, hands, 2.0 * i)
        levels.append(([u.level for u in bot.match.units], list(world.levels)))
    assert levels[-1] == ([4, 4], [4, 4]) and all(thinks == real for thinks, real in levels)


def test_a_place_beside_a_unit_is_left_out_when_another_one_is_nearer(sim):
    bot, _, _ = sim
    stud = float(bot.match.eye.stud(.5)) * 720 / 1280
    aims, body = ((0, -.05), (-3 * stud, -.05), (3 * stud, -.05)), ((0, -.05), (.002, -.03), (0, -.01))
    u = B.Unit(.5, .5, "1", aims=aims, body=body)
    bot.match.units = [u, B.Unit(.5 - 4 * stud, .5, "1")]
    asked = []
    for u.aim in range(3):
        asked.append(bot._own_place(u, 0))
    assert [right / stud for right, _ in asked] == pytest.approx([0, 0, 0.5], abs=0.3)                    # not to the left
    bot.match.units[1].side = 1                          # that one isn't in the picture
    u.aim = 1
    assert -1 < bot._own_place(u, 0)[0] / stud < -0.2


def test_a_unit_behind_another_one_is_clicked_beside_its_head(sim):
    unit = B.Unit(0.5, 0.5, "1", aims=((0, -.2), (-.04, -.2), (.04, -.2)), body=((0, -.2), (0, -.1), (0, -.02)))
    assert [unit.aimed(i, 0, 0.02)[0] for i in range(3)] == pytest.approx([0, -.04, .04])
    unit.blind = True                                    # and on its body when the last click opened nothing
    assert [unit.aimed(i, 0, 0.02)[1] for i in range(3)] == pytest.approx([-.2, -.1, -.02])


@pytest.mark.parametrize("w, h", [(800, 600), (1280, 720), (1920, 1061), (3440, 1440)], ids=str)
@pytest.mark.parametrize("right", [-1.7, 0, 1.7])
@pytest.mark.parametrize("top", [4.0, 7.5, 12.0])
def test_no_place_to_click_a_unit_is_further_away_than_a_click_reaches(w, h, right, top):
    """In two filmed nights units stood up to 1.7 studs beside the mouse, and 3 more were out of reach. The heads of those far away were
    7 studs above it, and with a camera that is a bit lower or further away than it thinks, that is too high as well."""
    stud, x, y = h / 40, w // 2, h // 2
    rows, columns = np.arange(round(y - top * stud), round(y - stud)), np.arange(round(x + (right - 1) * stud), round(x + (right + 1) * stud))
    body = np.stack(np.meshgrid(rows, columns, indexing="ij"), axis=-1).reshape(-1, 2)
    aims, on_it = B._aims(body, x, y, w, h, stud), B._on_body(body, x, y, w, h, stud)
    beside, (below, above) = B.OPENS
    for off, down in aims + on_it:
        assert abs(off) * w / stud <= 0.8 * beside and below <= -down * h / stud <= 0.81 * above
    assert aims[0] == on_it[0] and aims[1][0] < aims[0][0] < aims[2][0] and [d for _, d in on_it] == sorted(d for _, d in on_it)


def test_a_unit_that_is_not_where_it_was_seen_is_clicked_where_units_usually_are(sim):
    """Something else green can have been taken for its body. It would never have been upgraded then. After that it clicks its left and
    its right half: somebody else's unit may stand in front of it."""
    bot, world, hands = sim
    world.on_click = lambda: None                        # no card opens
    h, w = bot.frame.shape[:2]
    unit = B.Unit(0.5, 0.5, "1", last_cost=100, aims=((.02, -.1), (.03, -.15), (.01, -.02)))
    for now in range(0, 3000, 100):
        bot._upgrade(hands, unit, 1000, float(now))
    clicks = [(at[0] - w // 2, at[1] - h // 2) for what, at in hands.events if what == "click"]
    seen = clicks[15:18]                                 # in every second round it clicks exactly there, else nearer to its middle
    assert clicks[6:9] == [(0, 0), (0, -28), (0, -48)] and seen[0][0] == 25 and 0 < max(x for x, _ in clicks[:3]) < 25
    for halves, way in (clicks[9:12], -1), (clicks[27:30], 1):
        assert [y for _, y in halves] == [y for _, y in seen]
        assert all(8 <= way * (x - was) <= 24 for (x, _), (was, _) in zip(halves, seen))


def test_an_endless_run_is_counted_with_its_wave(watch):
    bot = watch("match_2770a74", "match_35208b0", "end_lost_1")
    hands = FakeHands(World(0))
    assert turn(bot, hands, 0.0) and not turn(bot, hands, 10.0)         # YES is lit up on that picture
    assert turn(bot, hands, 40.0)                                       # but if that goes on for too long, it tries again
    assert (bot.stats["runs"], bot.stats["best_wave"]) == (1, 150)
    assert (bot.stats["wins"], bot.stats["losses"]) == (0, 0)           # every Endless run ends in a loss
    watch("match_21d051a", "end_lost_2")
    assert turn(bot, hands, 80.0)
    assert (bot.stats["runs"], bot.stats["best_wave"]) == (2, 150)


@pytest.mark.parametrize("counts", [True, False], ids=["its vote counts", "its click gets lost"])
def test_does_not_take_its_vote_for_play_again_back(sim, counts):
    """With others in the match the next night waits for them. Whoever has chosen it already would press it a second time."""
    bot, _, hands = sim
    bot.screen, clicks = "end", []
    for now in range(0, 50, 2):
        bot.frame = shapes.ended(1280, 720, votes="1/4" if counts and clicks else "0/4")
        bot.hits = B.classify(bot.frame, bot.T)[1]
        if turn(bot, hands, float(now)):
            clicks.append(now)
    assert clicks == ([0] if counts else [0, 6, 12, 18, 24, 30, 36, 42, 48])


@pytest.mark.parametrize("names, words", [
    (["match_night_15x"], "Wave 4 of 15"), (["match_2770a74"], "Endless, wave 149"), (["match_35208b0"], "Endless, wave 150"),
    (["lobby_1"], "In the lobby"), (["choose_1"], "Picking a night"), (["votes_endless"], "About to start"),
    (["loading_waiting"], "Loading"), (["end_lost_1"], "Match over"), (["match_teleport_hud"], "Loading")],
    ids=lambda v: v if isinstance(v, str) else v[-1])
def test_says_in_plain_words_what_a_window_is_doing(watch, names, words):
    assert watch(*names).state() == words


@pytest.mark.parametrize("night, words", [(None, "Picking a night"), (False, "Pick a night"), ({"game": 2, "night": 3, "level": "Hard"}, "Picking a night")])
def test_who_picks_the_night(watch, night, words):
    """Somebody new only has to press Start. Those who have switched it off pick the first one themselves."""
    bot = watch()
    bot.cfg["night"] = night
    watch("choose_1")
    assert bot.state() == words


# ---------------------------------------------------------------- Endless: sell everything at wave 150, then play again

class EndlessWorld(World):
    """Units with their real card: it opens above the unit you click. Its Sell button and X close it at once, whoever's it is, but only
    a unit of yours is gone then."""
    CARD = cv2.imread(str(ROOT / "tests" / "frames" / "match_17609d4.png"))[174:216, 850:930]
    SELL = (61, 31)                     # where the card's Sell button is on that picture

    def __init__(self, units, theirs=()):
        super().__init__(money=500000)
        self.units, self.theirs, self.open = list(units), list(theirs), None
        self.pictures = {}
        self.reacts = "X", "Sell"

    def corner(self):
        return self.open[0] - 40, self.open[1] - 70

    def drawn(self, *more):
        """The picture with all units, and whether that is a new one: then a card has to be put on it."""
        what = *more, self.open, *self.units, None, *self.theirs
        new = what not in self.pictures
        if new:
            img = self.pictures[what] = self.base.copy()
            for x, y in sorted(self.units + self.theirs, key=lambda u: u[1]):          # each looks different
                img[y - 22:y + 22, x - 14:x + 14] = np.random.default_rng(x * y).integers(0, 255, (11, 7, 3)).repeat(4, 0).repeat(4, 1)
        return self.pictures[what], new

    def frame(self):
        img, new = self.drawn()
        if new and self.open:
            x, y = self.corner()
            img[y:y + 42, x:x + 80] = self.CARD
        return img

    def unit_at(self, x, y):
        return next((u for u in self.units + self.theirs if abs(x - u[0]) <= 18 and abs(y - u[1]) <= 24), None)

    def sell(self, how):
        if how in self.reacts:
            if self.open in self.units:
                self.units.remove(self.open)
            self.open = None

    def on_click(self):
        x, y = self.cursor
        if self.open:
            cx, cy = self.corner()
            if abs(x - cx - self.SELL[0]) <= 10 and abs(y - cy - self.SELL[1]) <= 3:
                return self.sell("Sell")
        self.open = self.unit_at(x, y)

    def on_key(self, k):
        assert k in "QX", f"pressed {k} while selling"
        if k == "Q":
            self.open = None
        else:
            self.sell("X")


class Sideways(EndlessWorld):
    """The card is at the side of the screen, with its owner above it, and slides in there. When it is still on its way its buttons are
    somewhere else."""
    CARD, (LEFT, TOP), SELL = shapes.side_card(1280, 720)
    WAY = 330, 200, 60                  # so many pixels to the right of its place in the first pictures

    def __init__(self, units, theirs=()):
        super().__init__(units, theirs)
        self.seen = 0

    def off(self):
        return self.WAY[self.seen] if self.seen < len(self.WAY) else 0

    def frame(self):
        off = self.off()
        self.seen += 1
        img, new = self.drawn(off)
        if new and self.open and not off:
            shapes.owned(img, "TestFox_12" if self.open in self.units else "SomebodyElse")
        elif new and self.open and self.LEFT + off < 1280:
            part = img[self.TOP:self.TOP + self.CARD.shape[0], self.LEFT + off:self.LEFT + off + self.CARD.shape[1]]
            part[:] = self.CARD[:, :part.shape[1]]
        return img

    def on_click(self):
        (x, y), sell = self.cursor, (self.SELL[0] + self.off(), self.SELL[1])
        if self.open and x >= self.LEFT + self.off() and self.TOP <= y < self.TOP + self.CARD.shape[0]:
            if abs(x - sell[0]) <= 40 and abs(y - sell[1]) <= 25:
                self.sell("Sell")
            return
        was, self.open = self.open, self.unit_at(x, y)
        self.seen = self.seen if was else 0


def _endless(monkeypatch, once, world, known, wave=150, total=None, end=150):
    """A bot in the middle of a match that placed the units at `known` itself."""
    said = []
    once(B, "unit_card")
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": ["1"], "upgrade": True, "speed": True, "maps": [], "endless_end": end},
                lambda who, text: said.append(text))
    bot.name, bot.money.read = "TestFox_12", lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)), wave=wave, total=total)
    bot.match.units = [B.Unit(x / 1280, y / 720, "1", level=4) for x, y in known]
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    return bot, FakeHands(world), said


def test_a_page_with_the_votes_that_only_comes_up_does_not_say_nightmare(monkeypatch):
    """That difficulty has no colour, and neither has a page that is still dark. It counted as another night than the chosen one, and after two of
    those in a row it went back to your own clicks."""
    said, page = [], cv2.imread(str(ROOT / "tests" / "screens" / "votes_1.jpg"))
    bot = B.Bot(FakeWin(), {"slots": ["1"], "upgrade": True, "speed": True, "maps": []}, lambda who, text: said.append(text))
    dark, bare = (page * 0.6).astype(np.uint8), cv2.cvtColor(cv2.cvtColor(page, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)

    def see(*pages, level="Easy"):
        said.clear()
        bot.screen, bot.asked = "votes", {"game": 1, "night": 1, "level": level}
        for img in pages:
            bot._see_night(img)
        bot.screen = "match"
        bot._see_night(page)
        return [*said]
    assert see(bare, page, page) == see(dark, page) == see(page, page) == ["playing Game 1, Night 1, Easy"] and bot.other_nights == 0
    assert see(bare, bare, bare) == ["Game 1, Night 1, Nightmare gets played, not Game 1, Night 1, Easy"] and bot.other_nights == 1
    assert see(bare, level="Nightmare") == ["playing Game 1, Night 1, Nightmare"] and bot.other_nights == 0


UNITS = [(400, 300), (560, 260), (560, 246), (900, 380)]        # one of them stands right behind another one


def _told(said):
    """What it has said about what became of its units: once when it has been at all it has placed, and again after all the floor."""
    return [line for line in said if "units in this run" in line]


@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_sells_every_unit_at_wave_150(monkeypatch, once, world):
    world = world(UNITS)
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    turns = 0
    while not _told(said):
        assert turn(bot, hands, float(turns)) and turns < 40
        turns += 1
    assert world.units == [] and bot.stats["sold"] == 4 and bot.match.units == []
    assert {e[1] for e in hands.events if e[0] == "key"} <= {"Q", "X", "X in vain"}                # nothing placed or upgraded
    assert any("150" in line for line in said) and any("sold 4 units in this run, 0 of" in line for line in said)


@pytest.mark.parametrize("blue", [(1270, 31, 1280, 45), (1270, 35, 1280, 44), (1264, 40, 1280, 45)], ids=str)
@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_sells_them_also_when_something_looks_like_a_card_all_the_time(monkeypatch, once, world, blue):
    """The game's FEEDBACK button has a green frame, and between that and the edge of the window there was a bit of a blue wall. So a card seemed to
    be open, whatever it did, with its Sell button out of the picture. In whole runs of two testers not one of up to 15 units was sold."""
    world = world(UNITS)
    plain, (x0, y0, x1, y1) = world.frame, blue

    def frame():
        img = plain().copy()
        img[y0:y1, x0:x1] = 110, 90, 0
        cv2.rectangle(img, (1125, 14), (1268, 43), (60, 250, 90), 3)
        return img

    world.frame = frame
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    for t in range(40):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and any("sold 4 units in this run, 0 of" in line for line in said), said


@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_what_looked_like_a_card_before_is_none(monkeypatch, once, world):
    """Whatever that is: with it in the picture no card ever seemed to close, so it took every unit that it had sold for one that didn't react."""
    world = world(UNITS)
    plain = world.frame

    def frame():
        img = plain().copy()
        for x, colour in (1000, (40, 230, 40)), (1034, (230, 160, 20)), (1068, (40, 40, 230)):
            cv2.rectangle(img, (x, 120), (x + 30, 130), colour, 2)
        return img

    world.frame = frame
    assert B.unit_card(frame()).sell and not B.unit_card(frame()).aside
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    for t in range(40):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and any("sold 4 units in this run, 0 of" in line and " 0 didn't react" in line for line in said), said


class Late(EndlessWorld):
    """The game takes so many pictures to answer, as on a computer with four of them open."""
    late, due = 0, None

    def sell(self, how):
        if how in self.reacts and self.due is None:
            self.due = self.late, how

    def frame(self):
        if self.due:
            left, how = self.due
            self.due = (left - 1, how) if left else None
            if not left:
                super().sell(how)
        return super().frame()


@pytest.mark.parametrize("late", range(14))
def test_a_card_that_closes_late_is_sold_too(monkeypatch, once, late):
    """It had closed when it wanted to click on Sell, and counted as one that was somewhere else then."""
    world = Late(UNITS)
    world.late = late
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    for t in range(60):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and any("sold 4 units in this run, 0 of" in line for line in said), said


@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_sells_them_also_after_a_price_that_could_not_be_right(monkeypatch, once, world):
    """The button of such a card is kept for a report. It was kept where selling notes whether a click on Sell came first, and
    after that nothing was sold in that match."""
    world = world(UNITS)
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    bot._note_odd(Card(None, False, 0, buttons=(300, 360, 420, 200, 50, 20), digits=7), world.frame())
    turns = 0
    while not _told(said):
        assert turn(bot, hands, float(turns)) and turns < 40
        turns += 1
    assert world.units == [] and bot.stats["sold"] == 4 and bot.match.odd_button.shape[:2] == (20, 50)


@pytest.mark.parametrize("reacts", [("X",), ("Sell",), ()], ids=["only X", "only the button", "nothing"])
@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_says_what_became_of_its_units_whatever_works(monkeypatch, once, world, reacts):
    """There was a night on which no click on Sell did anything. It has to say so, and not wait there for ever."""
    world = world(UNITS)
    world.reacts = reacts
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    for t in range(60):
        if _told(said):
            break
        turn(bot, hands, float(t))
    sold = 4 if reacts else 0
    assert len(world.units) == len(bot.match.units) == 4 - sold and bot.stats["sold"] == bot.match.sold == sold
    line = next(line for line in said if "units in this run" in line)
    assert f"sold {sold} units" in line and f"{4 - sold} of those it has placed are left" in line
    assert (" 0 didn't react" in line) == bool(reacts)
    assert f"selling: {sold} sold, 0 cards of other players, {bot.match.deaf} didn't react" in bot.story()[0]


class PaysBack(EndlessWorld):
    """Half of what a unit has cost comes back for it."""
    COSTS = 6000

    def sell(self, how):
        was = len(self.units)
        super().sell(how)
        self.money += self.COSTS // 2 * (was - len(self.units))


class BehindTheHealth(PaysBack):
    """What the base has left is in front of the cards of units that stand far back."""
    blind = 0

    def frame(self):
        img = super().frame().copy()
        img[0:160, 400:880] = 14
        return img

    def sell(self, how):
        x, y = self.corner() if self.open else (0, 0)
        self.blind += 400 <= x + 40 <= 880 and y + 31 < 160 and self.open in self.units and how in self.reacts
        super().sell(how)


FAR_BACK = [(700, 176), (640, 170), (560, 186), (900, 380), (400, 300)]         # three of them have their card behind it


def _sells_all(monkeypatch, once, world, known, turns=60, until=1, price=6000, money=True):
    bot, hands, said = _endless(monkeypatch, once, world, known)
    bot.money.read = lambda img: world.money if money else None
    bot.match.slots["1"] = B.Slot("1", price)
    for t in range(turns):
        if len(_told(said)) >= until:
            break
        turn(bot, hands, float(t))
    return bot, hands, said


def test_sells_units_whose_card_is_behind_the_health_of_the_base(monkeypatch, once):
    """Nothing showed that the click had opened one of those. In a whole run 9 of 16 units were left, and it went on for 56 more waves."""
    world = BehindTheHealth(FAR_BACK)
    bot, hands, said = _sells_all(monkeypatch, once, world, FAR_BACK)
    assert world.units == [] and world.blind == 3, (world.units, said)
    assert bot.stats["sold"] == 5 and bot.match.units == [] and "sold 5 units in this run, 0 of" in _told(said)[0], said


def test_sells_all_of_those_that_stand_behind_one_another_there(monkeypatch, once):
    """A click opens the one in front, and what is behind it comes next."""
    units = [(700, 176), (706, 168), (694, 184), (640, 170), (648, 178)]
    world = BehindTheHealth(units)
    bot, hands, said = _sells_all(monkeypatch, once, world, units)
    assert world.units == [] and bot.stats["sold"] == 5 and bot.match.units == [], (world.units, said)


@pytest.mark.parametrize("money", [False, True], ids=["it can't read the money", "it doesn't know what they cost"])
def test_sells_them_also_when_the_money_does_not_tell(monkeypatch, once, money):
    """Then nobody knows whether one is gone, so it goes on with the other ways to click it. But it says nothing that isn't so."""
    world = BehindTheHealth(FAR_BACK)
    world.COSTS = 100
    bot, hands, said = _sells_all(monkeypatch, once, world, FAR_BACK, price=0 if money else 6000, money=money)
    assert world.units == [] and bot.stats["sold"] == 2 and len(bot.match.units) == 3, (world.units, said)


def test_one_of_another_player_there_does_not_count_as_sold(monkeypatch, once):
    """The game refuses, and no money comes."""
    world = BehindTheHealth(FAR_BACK[1:], theirs=FAR_BACK[:1])
    bot, hands, said = _sells_all(monkeypatch, once, world, FAR_BACK, until=2)
    assert world.units == [] and world.theirs == FAR_BACK[:1] and bot.stats["sold"] == 4 and len(bot.match.units) == 1, said


def test_finds_those_put_down_by_hand_there(monkeypatch, once):
    world = BehindTheHealth(FAR_BACK)
    bot, hands, said = _sells_all(monkeypatch, once, world, [], turns=90, until=2)
    assert world.units == [] and bot.stats["sold"] == 5, (world.units, said)


class Counted(PaysBack):
    """How many clicks it takes until all of its units are gone, and how many pictures."""
    clicks = pictures_taken = 0

    def on_click(self):
        self.clicks += bool(self.units)
        super().on_click()

    def frame(self):
        self.pictures_taken += bool(self.units)
        return super().frame()


class CountedAtTheSide(Counted, Sideways):
    pass


@pytest.mark.parametrize("name", ["TestFox_12", "Account 1"], ids=["with its name", "without"])
@pytest.mark.parametrize("world", [Counted, CountedAtTheSide], ids=["above the unit", "at the side"])
def test_the_money_that_comes_back_shows_that_a_unit_is_sold(monkeypatch, once, world, name):
    """It clicked there up to twice more, and each time waited for a card that couldn't come. That made more than six seconds for one unit on a
    tester's computer, and with four accounts more than three minutes for all of them."""
    apart = [(300, 300), (520, 430), (740, 300), (960, 430)]
    world = world(apart)
    bot, hands, said = _endless(monkeypatch, once, world, apart)
    bot.name, bot.match.slots["1"] = name, B.Slot("1", 6000)
    for t in range(40):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and bot.stats["sold"] == 4 and bot.match.units == [] and world.clicks == 4, (world.clicks, said)


@pytest.mark.parametrize("kind", [Counted, CountedAtTheSide], ids=["above the unit", "at the side"])
def test_waits_for_no_money_that_cannot_tell(monkeypatch, once, kind):
    """What comes back for a cheap unit is less than what comes in anyway in that time. On a slow phone it looked for that money after each sale, and
    then clicked there all the same."""
    def takes(rate, reads=True):
        apart = [(300, 300), (520, 430), (740, 300), (960, 430)]
        world = kind(apart)
        bot, hands, said = _endless(monkeypatch, once, world, apart)
        bot.match.slots["1"] = B.Slot("1", 6000)
        bot.match.cash.extend((10 * i, 1000 + rate * 10 * i) for i in range(9))
        bot.money.read = lambda img: world.money if reads else None
        for t in range(40):
            if _told(said):
                break
            turn(bot, hands, float(t))
        assert world.units == [] and bot.stats["sold"] == 4, said
        return world.pictures_taken
    unread = takes(0, reads=False)
    assert takes(4000) == unread and takes(0) < unread, (takes(4000), takes(0), unread)


@pytest.mark.parametrize("world", [Counted, CountedAtTheSide], ids=["above the unit", "at the side"])
def test_none_that_stands_behind_a_sold_one_is_forgotten(monkeypatch, once, world):
    """A click can open the one in front, and then that one is gone and not the one it was for."""
    behind = [(400, 300), (404, 286), (396, 272), (900, 400), (900, 386)]
    world = world(behind)
    bot, hands, said = _endless(monkeypatch, once, world, behind)
    bot.match.slots["1"] = B.Slot("1", 6000)
    for t in range(60):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and bot.stats["sold"] == 5 and bot.match.units == [], (world.units, said)


@pytest.mark.parametrize("comes, rate", [(900, 0), (5000, 4000)], ids=["a little", "as much as always"])
def test_money_that_comes_in_anyway_sells_nothing(monkeypatch, once, comes, rate):
    """Somebody else's unit stands where one of its own seemed to be. The card closes, and at the same moment some money comes in."""
    class Wave(Counted):
        def sell(self, how):
            self.money += comes * bool(self.open)
            super().sell(how)
    world = Wave([(740, 300)], theirs=[(300, 300)])
    bot, hands, said = _endless(monkeypatch, once, world, [(300, 300), (740, 300)])
    bot.match.slots["1"] = B.Slot("1", 6000)
    bot.match.cash.extend((10 * i, 1000 + rate * 10 * i) for i in range(9))
    for t in range(40):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and bot.stats["sold"] == 1 and [round(u.fx * 1280) for u in bot.match.units] == [300], (bot.stats, said)


class OpensLate(PaysBack):
    """On a slow computer a card comes up so many pictures after the click, and until then X does nothing."""
    late, since = 0, 0

    def frame(self):
        self.since += 1
        real, self.open = self.open, self.open if self.since > self.late else None
        img, self.open = super().frame(), real
        return img

    def on_click(self):
        super().on_click()
        self.since = 0

    def sell(self, how):
        if self.since >= self.late or how != "X":
            super().sell(how)


@pytest.mark.parametrize("late", range(3))
def test_a_card_that_opens_late_there_is_not_missed(monkeypatch, once, late):
    """Far back X comes right after a click that seemed to open nothing. A card that comes up during that belongs to that click."""
    world = OpensLate(FAR_BACK[:3])
    world.late = late
    bot, hands, said = _sells_all(monkeypatch, once, world, [], turns=90, until=2)
    assert world.units == [] and bot.stats["sold"] == 3, (world.units, said)


def test_x_is_not_pressed_as_long_as_there_is_no_picture(monkeypatch, once):
    """Without a card it only presses X where it can see that none is there."""
    world = BehindTheHealth(FAR_BACK[:3])
    bot, hands, said = _endless(monkeypatch, once, world, FAR_BACK[:3])
    turn(bot, hands, 0.0)
    del hands.events[:]
    monkeypatch.setattr(bot, "_grab", lambda *a, **k: None)
    bot.match.to_sell, bot.next_at = bot._sell_points(), 0
    bot._sell(hands, 1.0)
    assert ("click", FAR_BACK[2]) in hands.events and not [e for e in hands.events if e[1] in ("X", "X in vain")], hands.events


class OnlyCloses(Sideways):
    """X closes the card, but the unit is still there."""

    def sell(self, how):
        self.open = None


class ButtonOnly:
    """X closes the card and sells nothing. The Sell button on it does."""

    def sell(self, how):
        if how == "Sell":
            return super().sell(how)
        self.open = None


class OnlyTheButton(ButtonOnly, Sideways):
    pass


class OnlyTheButtonAbove(ButtonOnly, EndlessWorld):
    pass


@pytest.mark.parametrize("world, name", [(OnlyTheButton, "TestFox_12"), (OnlyTheButton, "Account 1"), (OnlyTheButtonAbove, "TestFox_12")],
                         ids=["at the side", "at the side, its name unknown", "above the unit"])
def test_sells_with_the_button_when_x_closes_the_card_and_sells_nothing(monkeypatch, once, world, name):
    """Accounts in one run sold nothing: each card closed, and the unit was still there. Then a click on Sell is worth a try, and
    what has worked comes first for the next ones. A card above its unit names nobody, and one it has placed itself gets that try
    all the same."""
    world = world(UNITS)
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    bot.name = name
    for t in range(30):
        if not world.units and _told(said):
            break
        turn(bot, hands, float(t))
    pressed = hands.events.count(("key", "X"))
    assert world.units == [] and bot.match.button, said
    if name == "Account 1":             # without a name to go by, two of its own behind each other look like one that is still there:
        assert pressed <= 2, hands.events                              # that costs one more X, and its count is one short
    else:
        assert pressed == 1 and bot.match.units == [] and bot.stats["sold"] == 4, hands.events
        assert "sold 4 units in this run, 0 of those it has placed are left" in _told(said)[0] and " 0 didn't react" in _told(said)[0]


class TwiceX(Sideways):
    """The game is slow: the first X on a unit only closes its card, the second one sells it. A click on Sell does nothing."""

    def __init__(self, units, theirs=()):
        super().__init__(units, theirs)
        self.asked = []

    def sell(self, how):
        if how == "X" and self.open in self.asked:
            return super().sell(how)
        if how == "X":
            self.asked.append(self.open)
            self.open = None


def test_presses_x_again_when_a_click_on_sell_does_nothing(monkeypatch, once):
    """The second try starts with a click on Sell. When the card stays open after that, X is next, as it always was: else a unit
    that X sells late would be given up."""
    world = TwiceX(UNITS)
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    for t in range(20):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and bot.stats["sold"] == 4 and " 0 didn't react" in _told(said)[0], said
    assert not bot.match.button


def test_a_sell_button_that_something_covers_is_left_alone(monkeypatch, once):
    """Something small of another program lies on that button. A click there is refused, and would be again for the same unit
    for as long as that stays there: so it sticks to X, and goes on with the other units."""
    world = OnlyTheButton(UNITS)
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    x, y = world.SELL
    covers(hands, lambda a, b: abs(a - x) <= 40 and abs(b - y) <= 25)
    for t in range(20):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert _told(said) and len(world.units) == 4 and bot.match.deaf >= 3, said
    assert [line for line in said if "its card closed 3 times, after X, and each time" in line], said


def test_a_report_shows_why_no_unit_could_be_sold(monkeypatch, once):
    """In one of a tester's five runs not one of 13 units was sold: X did nothing, and nothing told why there was no click on Sell. The
    run went on until the base died, and no report came of it."""
    world = Sideways(UNITS[:2])
    world.reacts = ()
    bot, hands, said = _endless(monkeypatch, once, world, UNITS[:2])
    x, y = world.SELL
    covers(hands, lambda a, b: abs(a - x) <= 40 and abs(b - y) <= 25)
    for t in range(60):
        if _told(said):
            break
        assert bot.problem() is None
        turn(bot, hands, float(t))
    why = "its card stayed open after X, and something of another program is on top of its Sell button"
    assert [line for line in said if "can't sell" in line] == [f"can't sell one of the slot 1 units: {why}"], said
    assert bot.problem() == "can't sell its units" and bot.close_up().size


@pytest.mark.parametrize("world, why", [
    (Sideways, "its card stayed open after X and after a click on Sell at 0.94 0.72"),
    (OnlyCloses, "its card closed 3 times, after X and after a click on Sell, and each time a click there opened the same one again")],
    ids=["stays open", "only closes"])
def test_says_what_the_card_did_when_a_unit_cannot_be_sold(monkeypatch, once, world, why):
    """Both only counted as "didn't react", so a log couldn't tell whether the key is wrong or the game refuses."""
    world = world(UNITS[:2])
    world.reacts = ()
    bot, hands, said = _endless(monkeypatch, once, world, UNITS[:2])
    for t in range(60):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert "sold 0 units in this run, 2 of those it has placed are left" in _told(said)[0] and "2 didn't react" in _told(said)[0]
    assert [line for line in said if "can't sell" in line] == [f"can't sell one of the slot 1 units: {why}"], said    # once is enough


def test_a_report_says_which_wave_it_saw_last(monkeypatch, once):
    """One account never began to sell, and nothing told whether it had missed the wave."""
    bot, _, _ = _endless(monkeypatch, once, EndlessWorld(UNITS), UNITS, wave=149)
    monkeypatch.setattr(B.time, "monotonic", lambda: 500.0)
    assert "the last wave it saw: 149" in bot.story()[0].split("\n")
    bot.match.wave_at = 380.0
    assert "the last wave it saw: 149, 120 s ago" in bot.story()[0].split("\n")


@pytest.mark.parametrize("world, name, tries", [(EndlessWorld, "TestFox_12", 2), (Sideways, "TestFox_12", 2), (Sideways, "Account 1", 99)],
                         ids=["above the unit", "at the side", "at the side, its name unknown"])
def test_a_unit_that_was_refused_is_not_sold(monkeypatch, once, world, name, tries):
    """It is somebody else's, and stands where one of its own was a moment ago. The card closes just the same. tries: how often it may ask
    for that in the whole search. With the name on the card it is once for each until its own name is proven, just in case."""
    world = world([(700, 300)], theirs=[(400, 300), (560, 260)])
    bot, hands, said = _endless(monkeypatch, once, world, [(400, 300), (560, 260), (700, 300)])
    bot.name = name
    for t in range(60):
        if len(_told(said)) > 1:
            break
        turn(bot, hands, float(t))
    assert world.units == [] and len(world.theirs) == 2 and bot.stats["sold"] == 1
    assert hands.events.count(("key", "X")) <= 1 + tries, hands.events.count(("key", "X"))
    assert [round(u.fx * 1280) for u in bot.match.units] == [400, 560]
    assert "sold 1 units in this run, 2 of those it has placed are left" in _told(said)[1] and bot.match.theirs >= 2


def test_a_name_that_nothing_has_proven_keeps_none_of_its_own_from_being_sold(monkeypatch, once):
    """One with 20 letters was read wrong, so another player's name seemed to be on all 15 of its cards. It clicked them again and again for
    minutes and sold none, and the run went on."""
    world = Sideways(UNITS, theirs=[(210, 420)])
    bot, hands, said = _endless(monkeypatch, once, world, [*UNITS, (210, 420)])
    bot.name, sell, needed = "ABCDEFGHIJKLMNOPQRST", world.sell, []

    def sold(how):
        needed.extend([len(hands.events)] if world.open in world.units else [])
        sell(how)
    world.sell = sold
    for t in range(30):
        if world.units:
            turn(bot, hands, float(t))
    assert world.units == [] and len(needed) == len(UNITS), (world.units, said)
    assert needed[-1] <= 8 * len(UNITS), (needed, hands.events[:needed[-1]])


@pytest.mark.parametrize("known", [False, True], ids=["somebody else's", "one of your other accounts"])
def test_as_long_as_its_name_is_not_proven_it_tries_a_unit_of_another_player_once(monkeypatch, once, known):
    """One that stands where it has placed one itself. And none if the name is the one of another account that plays here."""
    others = [(560, 260), (900, 380), (300, 400), (700, 420), (1000, 300)]
    world = Sideways([(400, 300)], theirs=others)
    bot, hands, said = _endless(monkeypatch, once, world, [*others, (400, 300)])
    second, asked = B.Bot(FakeWin(), {}, lambda *a: None, 2), []
    second.name = "SomebodyElse"
    bot.others = lambda: [second] if known else []
    bot.log = lambda who, text: (said.append(text), asked.append(hands.events.count(("key", "X"))))
    for t in range(60):
        if _told(said):
            break
        turn(bot, hands, float(t))
    assert world.units == [] and len(world.theirs) == 5 and bot.stats["sold"] == 1
    tries = asked[said.index(_told(said)[0])] - 1
    assert tries == 0 if known else 0 < tries <= len(others), hands.events


def test_a_wrong_name_only_delays_the_sale(monkeypatch, once):
    """All of its own seem to belong to another player, and that one's to it. So after the first round it tries one of them all the same,
    and what is left right after that."""
    mine, theirs = [(400, 300), (560, 260), (900, 380)], (210, 420)
    world = Sideways(mine, [theirs])
    bot, hands, said = _endless(monkeypatch, once, world, [*mine, theirs])
    bot.name = bot.mine = "SomebodyElse"
    t = 0
    while len(_told(said)) < 2:
        turn(bot, hands, float(t))
        t += 1
        assert t < 90, (world.units, said)
    first, then = _told(said)
    assert "sold 0 units in this run, 4 of those it has placed are left" in first and "1 didn't react" in first, first
    assert "sold 3 units in this run, 1 of those it has placed are left" in then and bot.mine == "TestFox_12", then
    assert world.units == [] and world.theirs == [theirs] and len(bot.match.units) == 1


class Moves(Sideways):
    """Something moves on the card all the time, so no two pictures of it are alike."""
    WAY, looks = (), 0

    def frame(self):
        self.looks += 1
        self.pictures.clear()
        img, _ = self.drawn()
        if self.open:
            _, (x, y), _ = shapes.owned(img, "TestFox_12" if self.open in self.units else "SomebodyElse")
            cv2.circle(img, (x + 90 + round(12 * math.sin(self.looks)), y + 150), 14, (200, 200, 200), -1)
        return img


@pytest.mark.parametrize("name, proven", [("TestFox_12", None), ("Account 1", None), ("Account 1", "TestFox_12")],
                         ids=["in the log", "not known", "learned"])
def test_does_not_sell_one_unit_again_and_again(monkeypatch, name, proven):
    """It stands where one of its own was, and belongs to somebody else. As its card never looked the same twice, there always seemed to
    be another unit, and the one before that to be sold: nearly 90 times in three minutes. And it took that name for its own."""
    now, said, theirs = [0.0], [], [(700, 300)]
    world = Moves([(400, 300), (900, 380)], theirs)
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(B.time, "sleep", lambda s: now.append(now.pop() + s))
    bot = B.Bot(FakeWin(), {"slots": ["1"], "maps": [], "endless_end": 150}, lambda who, text: said.append(text))
    bot.name, bot.mine, bot.money.read = name, proven, lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)), wave=150)
    bot.match.units = [B.Unit(x / 1280, y / 720, "1", level=4) for x, y in ((400, 300), (700, 300), (900, 380))]
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    hands = FakeHands(world)
    while now[0] < 200:
        now[0] += 0.2
        turn(bot, hands, now[0])
    assert world.units == [] and world.theirs == theirs and bot.stats["sold"] == 2, (bot.stats["sold"], said)
    assert hands.events.count(("key", "X")) <= 8 and bot.mine == "TestFox_12", (hands.events.count(("key", "X")), bot.mine, said)


def test_x_is_only_pressed_with_the_card_still_open(monkeypatch, once):
    """You press Q yourself, or the unit's owner has just sold it."""
    world = EndlessWorld(UNITS[:1])
    bot, hands, _ = _endless(monkeypatch, once, world, UNITS[:1])
    real, looks = bot._is_open, []

    def closes(card):
        if not looks:
            world.open = None
        looks.append(card)
        return real(card)
    monkeypatch.setattr(bot, "_is_open", closes)
    assert turn(bot, hands, 0.0) and looks
    before = hands.events[:hands.events.index(("key", "Q"))]
    assert ("key", "X") not in before


def test_nothing_else_can_press_x():
    """Only the step that sells asks for it, and that one only comes at the wave you chose."""
    def uses(*names):
        for path in sorted((ROOT / "looter").glob("*.py")):
            for part in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(part, ast.FunctionDef):
                    yield from ((path.stem, part.name) for it in ast.walk(part) if ast.unparse(it) in names)
    asks = [("bot", "_sells_unseen"), ("bot", "_closes"), ("bot", "_taps_sell")]
    assert list(uses("hands.sell", "self.hands.sell", "system.sell")) == asks + 2 * [("inputs", "sell")]
    for name, by in ("_taps_sell", "_closes"), ("_closes", "_sell_it"), ("_sell_it", "_sell"), ("_sells_unseen", "_sell"), ("_sell", "_next_in_match"):
        assert list(uses("self." + name)) == [("bot", by)]


def _noted_twice(source):
    """The names that a class in this code gives to two of the things it notes, or to one of them and to something it does."""
    for part in ast.walk(ast.parse(source)):
        if isinstance(part, ast.ClassDef):
            names = [line.target.id for line in part.body if isinstance(line, ast.AnnAssign) and isinstance(line.target, ast.Name)]
            names += {line.name for line in part.body if isinstance(line, ast.FunctionDef)}
            yield from ((part.name, name) for name in sorted(set(names)) if names.count(name) > 1)


def test_no_note_has_two_meanings():
    """With the same name twice Python keeps one of them, without a word. The picture of a card's button once landed where selling
    notes whether a click on Sell comes first, and nothing got sold in that match after it."""
    assert list(_noted_twice("class Match:\n    button: object = None\n    sold: int = 0\n    button: bool = False\n")) == [("Match", "button")]
    assert list(_noted_twice("class Map:\n    hidden: tuple = ()\n\n    def hidden(self):\n        return 1\n")) == [("Map", "hidden")]
    for path in sorted((ROOT / "looter").glob("*.py")):
        assert not list(_noted_twice(path.read_text(encoding="utf-8"))), path.name


def _named_twice(source):
    """The names that this code gives to two things: at the top of the file, or to two things that a class does. Not where the second one is made of
    the first."""
    tree = ast.parse(source)
    for part in (tree, *(one for one in ast.walk(tree) if isinstance(one, ast.ClassDef))):
        had = set()
        for line in part.body:
            names = [line.name] if isinstance(line, (ast.FunctionDef, ast.ClassDef)) and not getattr(line, "decorator_list", ()) else []
            if part is tree and isinstance(line, (ast.Import, ast.ImportFrom)):
                names = [one.asname or one.name for one in line.names]
            if part is tree and isinstance(line, ast.Assign):
                uses = {one.id for one in ast.walk(line.value) if isinstance(one, ast.Name)}
                names = [one.id for to in line.targets for one in ast.walk(to) if isinstance(one, ast.Name) and isinstance(one.ctx, ast.Store) and one.id not in uses]
            yield from (name for name in names if name in had)
            had.update(names)


def test_no_name_has_two_meanings():
    """Another page that can't be read once had the same name as the picker's answer for a page in another language. So nobody was told any
    more to set Roblox to English. And of two tests with the same name only the second one runs."""
    assert list(_named_twice('from .picker import UNREAD, read\n\nUNREAD = "Can\'t read this page"\n')) == ["UNREAD"]
    assert list(_named_twice("class Bot:\n    def look(self):\n        return 1\n\n    def look(self):\n        return 2\n")) == ["look"]
    assert not list(_named_twice("CROSS = one()\nCROSS = CROSS | two()\n"))
    for path in sorted([*(ROOT / "looter").glob("*.py"), *(ROOT / "tests").glob("*.py")]):
        assert not list(_named_twice(path.read_text(encoding="utf-8"))), path.name


@pytest.mark.parametrize("wave, total, end", [(149, None, 150), (150, None, 0), (150, 150, 150), (None, None, 150)],
                         ids=["wave 149", "switched off", "a night", "wave not readable"])
def test_sells_nothing_otherwise(monkeypatch, once, wave, total, end):
    world = EndlessWorld(UNITS)
    bot, hands, _ = _endless(monkeypatch, once, world, UNITS, wave, total, end)
    bot.match.slots["1"] = B.Slot("1", price=1, capped=True)
    for t in range(60):
        turn(bot, hands, float(t))
    assert len(world.units) == 4 and bot.stats["sold"] == 0 and hands.events == []


def test_also_sells_units_it_did_not_place(monkeypatch, once):
    """Units you put down by hand, or before it was started, keep the run going just as well."""
    world = EndlessWorld(UNITS + [(210, 200), (1100, 410), (730, 300)])
    bot, hands, _ = _endless(monkeypatch, once, world, UNITS)
    t = 0
    while world.units:
        assert turn(bot, hands, float(t)) and t < 400
        t += 1


@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_sells_yours_also_after_some_that_belong_to_others(monkeypatch, once, world):
    """At the side of the screen every unit's Sell button is at the same place, so that doesn't tell whose it is."""
    world = world([(900, 420), (400, 450)], theirs=[(200, 250), (700, 300)])
    bot, hands, _ = _endless(monkeypatch, once, world, [])
    for t in range(300):
        if not world.units:
            break
        turn(bot, hands, float(t))
    assert world.units == [] and len(world.theirs) == 2


def test_gives_the_mouse_back_when_the_rest_belong_to_others(monkeypatch, once):
    world = EndlessWorld(UNITS[:1], theirs=[(700, 300)])
    bot, hands, said = _endless(monkeypatch, once, world, UNITS[:1])
    t = 0
    while turn(bot, hands, float(t)):
        t += 1
        assert t < 500
    assert world.units == [] and len(world.theirs) == 1
    assert any("sold 1 units in this run" in line and "other players" in line for line in said)
    assert not turn(bot, hands, t + 50.0)


def test_looks_again_later_for_units_that_are_left(monkeypatch, once):
    """One was put down by hand after it had gone over all of them. It looks less and less often."""
    world = EndlessWorld(UNITS[:1], theirs=[(700, 300)])
    bot, hands, _ = _endless(monkeypatch, once, world, UNITS[:1])
    bot.match.stuck = True                              # there is only this one side
    busy, late = [], (900, 380)
    for t in range(1500):
        if t == 400:
            world.units.append(late)
        if turn(bot, hands, float(t)):
            busy.append(t)
    assert world.units == [] and bot.match.sold == bot.stats["sold"] == 2 and bot.match.searches <= 9
    assert len(busy) < 400, len(busy)


@pytest.fixture
def thinks():
    """A bot in the middle of a night, that only says what it would do next: does(money)."""
    b = B.Bot(FakeWin(), {"slots": ["1"], "maps": [], "upgrade": True}, lambda *a: None)
    b.frame, b.screen, b.hits = np.zeros((720, 1280, 3), np.uint8), "match", {"speed": ("1.5x", None)}
    m = b.match = B.Match(0.0)
    m.wave, m.total, m.cards, m.looks, m.came = 5, 15, {"1"}, B.PICTURES, 0.0
    m.slots["1"] = B.Slot("1", price=200)
    m.side.trail = {(x, 9): float(x + 9) for x in range(-9, 10)}
    steps = []
    b._place = lambda *a: steps.append("place")
    b._upgrade = lambda *a: steps.append("upgrade")

    def does(money, now=100.0):
        b.looks, b.money.read = b.looks + 1, lambda img: money
        steps.clear()
        step = b._next_in_match(now)
        if step:
            step(None, now)
        return steps[0] if steps else None
    b.does = does
    return b


def test_the_first_units_come_before_upgrades_unless_there_is_money_for_all_of_that(thinks):
    """For the same money another unit does more. With money for everything it is the time that is short, and then an upgrade does
    more: that is three levels at once."""
    m = thinks.match
    for i in range(6):
        m.turn = "upgrade"
        assert thinks.does(200 * (6 - i) + 200) == "place", i
        m.units.append(B.Unit(.2 + .1 * i, .5, "1", last_cost=200))
    m.turn = "upgrade"
    assert thinks.does(1000) == "upgrade"
    del m.units[2:]
    for m.turn in ("upgrade", "place"):
        assert thinks.does(100000) == m.turn


@pytest.mark.parametrize("price, ago, does", [
    (3900, None, None), (3900, 5, "upgrade"), (3900, 60, None),              # nothing gets through, something just did, long ago
    (1000, 5, None),                                                         # a unit that is soon there and does more for the money
    (9000, None, "upgrade"), (9000, 60, "upgrade")])                         # and one that is so dear that it doesn't
def test_does_not_save_for_a_dear_unit_while_enemies_get_through(thinks, price, ago, does):
    """In five of a tester's nights $6,800 to $9,800 lay there when the base died. It was for a unit that costs $9,000, and all the others
    were still at their first level. Another one lost 38 times to the first boss, with four units for $600 and $5,000 to $9,700 for one for $13,000:
    until he was through nothing had got through."""
    m = thinks.match
    m.slots["1"].capped, m.slots["2"], thinks.cfg["slots"] = True, B.Slot("2", price=price), ["1", "2"]
    m.cards.add("2")
    m.units += [B.Unit(x, .5, "1", last_cost=300) for x in (.2, .35, .5, .65, .8)]
    m.slots["1"].price = 300
    m.got.append((90.0, .03 * price))                    # so there is enough for it in 13 seconds
    m.hurt = [] if ago is None else [(100.0 - ago, .8)]
    assert thinks.does(.45 * price) == does


@pytest.mark.parametrize("paid, units, began, does", [(1570, 6, 95, "upgrade"), (1570, 5, 95, None), (2000, 6, 95, None), (1570, 6, 90, None)],
                         ids=["a cheap one", "only five units", "a dear one", "the unit would wait for long"])
def test_a_cheap_level_comes_before_a_dear_unit(thinks, paid, units, began, does):
    """Three of a tester's four Endo 02 were left without their last level, for $2,200 each, while $84,000 went into other units, one after the
    other. It always saved for the next one of those."""
    m = thinks.match
    m.slots["1"].capped, m.slots["1"].price, m.slots["2"], thinks.cfg["slots"] = True, 900, B.Slot("2", price=7000), ["1", "2"]
    m.cards.add("2")
    m.units += [B.Unit(.2 + .12 * i, .5, "1", level=3, last_cost=paid) for i in range(units)]
    m.got.append((began, 500))
    assert thinks.does(2500) == does


def test_saves_for_an_upgrade_when_only_poor_places_are_left(thinks):
    m = thinks.match
    m.units += [B.Unit(x, .5, "1", last_cost=200) for x in (.2, .35, .5, .65, .8)]
    m.got.append((90.0, 50))                             # that came in within 10 s, so the 280 will soon be there
    for _ in range(3):
        spots, good = thinks._spots([], m.slots["1"])
        m.side.bad |= set(spots[:good])
        thinks.looks += 1
    assert not thinks._spots([], m.slots["1"])[1]
    assert thinks.does(250) is None
    assert thinks.does(300, 101.0) == "upgrade"
    for u in m.units:
        u.level = B.MAX_LEVEL
    assert thinks.does(250, 102.0) == "place"            # better than money that lies around


@pytest.mark.parametrize("touch", [False, True], ids=["pc", "phone"])
def test_by_touch_a_poor_place_takes_turns_with_units_that_seem_to_be_at_the_top(thinks, monkeypatch, touch):
    """A phone needs a second and a half for each tap on such a one, and up to six for each of them. With $50,000 there it bought nothing for
    100 seconds, while there was still room for more units."""
    m = thinks.match
    monkeypatch.setattr(B.layout, "now", B.layout.PHONE if touch else B.layout.PC)
    monkeypatch.setattr(thinks, "_spots", lambda *a: ([(.5, .7)], 0))
    m.units += [B.Unit(x, .5, "1", last_cost=200) for x in (.2, .35, .5, .65, .8)]
    assert thinks.does(5000, 100.0) == "upgrade"         # one that can surely get better is worth more than a poor place
    for kind in "most", "misses":
        for u in m.units:
            u.most, u.misses = int(kind == "most"), int(kind == "misses")
        for m.turn in "place", "upgrade":
            assert thinks.does(5000, 101.0) == (m.turn if touch else "upgrade"), (kind, m.turn)
        m.turn = "place"
        assert thinks.does(479, 102.0) == "upgrade"      # never with the money for that one
    m.slots["2"], thinks.cfg["slots"] = B.Slot("2", price=7500), ["1", "2"]
    m.cards.add("2")
    assert thinks.does(5000, 103.0) == "upgrade"         # nor does a cheap one take the last places from a dear one
    assert thinks.does(8000, 104.0) == ("place" if touch else "upgrade")


def test_buys_what_it_can_before_it_looks_at_the_last_sides(thinks):
    """In half of the nights that players lost, the base died while it looked at four empty sides, with money for more units.
    Whenever it did find enemies in the logs, that was on one of the first two."""
    m = thinks.match
    m.units += [B.Unit(x, .5, "1", last_cost=200) for x in (.2, .4, .6)]
    m.losses = B.LOSSES
    assert thinks._where(1000, 100.0) == 1 and m.round == [1, 2, 3, 4]     # looking comes first, also with money for a unit
    m.at, m.sides[1] = 1, B.Side(since=100.0)
    m.round.remove(1)
    assert thinks._where(1000, 101.0) is None            # it is still looking there
    m.sides[1].walked = False
    assert thinks._where(1000, 104.0) == 2
    m.at, m.sides[2] = 2, B.Side(since=104.0, walked=False)
    m.round.remove(2)
    assert thinks._where(1000, 108.0) == 0               # nobody there either, so it goes back and buys that unit
    m.at = 0
    assert thinks._where(1000, 109.0) == 0 and thinks._where(100, 110.0) == 3           # and then it looks at the others
    m.slots["1"].price = 5000                            # too dear for now, but an upgrade isn't
    assert thinks._where(400, 111.0) == 0
    m.units += [B.Unit(.3 + .1 * i, .6, "1", last_cost=5000) for i in range(3)]
    assert thinks._where(400, 112.0) == 3                # six units are enough to look round


def test_a_match_that_stands_still_is_a_problem(thinks, monkeypatch):
    """Something the app doesn't know may be in front of it. No wave takes that long."""
    clock = [1000.0]
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    for wave in 5, 6:
        for _ in range(B.SURE):
            thinks._see_wave(thinks.frame, (wave, 15))
        clock[0] += B.STILL_S - 10
        assert thinks.problem() is None
    clock[0] += 20
    assert thinks.problem() == "the wave hasn't changed for 5 minutes"


def test_notices_a_base_that_goes_from_full_to_nothing(thinks, monkeypatch):
    """It is noticed once, however much it was, and only when two looks agree. With nothing left the night is over, so that is no
    reason to look at the other sides any more."""
    m, left = thinks.match, iter([1.0, 1.0, 0.0, None, 0.0, 0.0, 0.0])
    m.units = [B.Unit(.4, .5, "1")]
    monkeypatch.setattr(B, "health", lambda img: next(left))
    for after, seen in enumerate([0, 0, 0, 0, 0, 1, 1]):
        thinks._see_health(thinks.frame)
        assert len(m.hurt) == seen and not m.losses, after
    assert m.hurt[0][1] == 0.0 and "0% health" in thinks._went(m)


def test_says_when_neither_money_nor_waves_can_be_read(thinks, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(B.time, "monotonic", lambda: clock[0])
    thinks.counter = None                                # at first there is nothing to be read: the match is just coming up
    for clock[0] in range(0, 20, 2):
        assert thinks.does(None, clock[0]) is None and thinks.problem() is None
    for clock[0] in range(20, 60, 2):
        assert thinks.does(None, clock[0]) is None       # and the camera stays where it is: this can also be a film of the game
    assert thinks.problem() == "can't read the money"
    assert thinks.does(500, 61.0) == "place" and thinks.problem() is None


@pytest.mark.parametrize("name, size", [("match_2dd06fa", None), ("match_2dd06fa", (958, 599)), ("match_121017e", None), ("match_121017e", (1920, 1080))])
def test_a_report_shows_the_money_that_it_cannot_read(thinks, monkeypatch, name, size):
    """In a narrow window the corner with the chat, which nobody may read, reaches over it. The chat itself doesn't: it is at most two fifths as
    wide as the window, and begins 8 pixels from its edge."""
    img = cv2.imread(f"tests/frames/{name}.png")
    img = cv2.resize(img, size, interpolation=cv2.INTER_CUBIC) if size else img
    money, (h, w) = B.MoneyReader(), img.shape[:2]
    _, line, (x0, y0) = money.find_line(img)
    thinks.frame, thinks.match.row, thinks.match.blind = img, "the buttons", None
    assert thinks.close_up() == "the buttons"
    thinks.match.blind = 100.0
    part = thinks.close_up()
    assert part.shape[0] < 0.2 * h and part.shape[1] < 0.2 * w
    at = next(x for x in range(w) if (img[round(B.MONEY[0] * h):round(B.MONEY[0] * h) + part.shape[0], x:x + part.shape[1]] == part).all())
    left, right = (x0 + line[i][0] + k * line[i][2] for i, k in ((0, 0), (-1, 1)))
    top, low = round(B.MONEY[0] * h), round(B.MONEY[0] * h) + part.shape[0]
    assert at > 8 + 0.4 * w and at < left - 8 and right + 8 < at + part.shape[1]
    assert top < y0 + line[0][1] - 4 and y0 + line[0][1] + line[0][3] + 4 < low
    monkeypatch.setattr(B.layout, "now", B.layout.PHONE)
    assert thinks.close_up() == "the buttons"            # there that corner is far away from it


def test_leaves_out_places_that_something_small_covers(sim):
    """A video in a corner stays on top of the game. Waiting there would stop it for as long as that runs."""
    bot, world, hands = sim
    over, asked, place = [], [0], bot.win.client_rect
    bot.win.client_rect = lambda: asked.append(asked.pop() + 1) or place()
    hands.covered = lambda x, y: x < 760 and (over.append((x, y)) or True)
    for now in range(0, 60, 2):
        before = asked[0]
        turn(bot, hands, float(now))
        assert asked[0] - before < 100                   # on a Mac each time takes a moment, so not again for every place
        bot.frame = world.frame()
    assert over and bot.match.units and all(u.fx * 1280 >= 759 for u in bot.match.units), bot.match.units
    assert all(at[0] >= 759 for what, at in hands.events if what == "click"), hands.events


def covers(hands, where):
    """Something of another program lies on top of the window there: where(x, y). The real hands refuse to click on that."""
    click = hands.click

    def careful(x=None, y=None):
        if x is not None and where(x, y):
            raise inputs.HandsOff(inputs.COVERED)
        click(x, y)
    hands.covered, hands.click = where, careful


def go_on(bot, world, hands, begin, end):
    for now in range(begin, end, 2):
        try:
            turn(bot, hands, float(now))
        except inputs.HandsOff:
            pass
        bot.frame = world.frame()


def test_plays_on_when_something_small_covers_the_speed_button(sim, monkeypatch):
    """That comes before everything else in a match, so the account would stand still for as long as it lies there."""
    bot, world, hands = sim
    button = Hit(20, 560, 60, 30, 1.0)
    monkeypatch.setattr(B, "classify", lambda *a: ("match", {"speed": ("1x", button)}))
    monkeypatch.setattr(B, "lit", lambda *a: True)
    bot.cfg["speed"], bot.hits = True, {"speed": ("1x", button)}
    over = [True]
    covers(hands, lambda x, y: over[0] and x < 110 and y > 540)
    go_on(bot, world, hands, 0, 30)
    assert bot.match.units and ("click", button.center) not in hands.events
    over[0] = False                                      # it tries again from time to time
    go_on(bot, world, hands, 30, 60)
    assert ("click", button.center) in hands.events
    covers(hands, lambda x, y: True)                     # the whole window is covered: that has to stop it
    with pytest.raises(inputs.HandsOff):
        bot._speed_up(hands, 70.0)


def test_sells_the_others_when_something_small_covers_one_unit(sim, monkeypatch):
    """Nothing would be sold after it, so the run wouldn't end at the wave you chose."""
    bot, world, hands = sim
    m = bot.match
    m.units, m.stuck = [B.Unit(.4, .5, "1"), B.Unit(.7, .5, "1")], True
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): None)
    covers(hands, lambda x, y: abs(x - 512) < 60 and abs(y - 340) < 80)
    m.to_sell = bot._sell_points()
    for _ in range(200):
        if m.to_sell:
            try:
                bot._sell(hands, 0.0)
            except inputs.HandsOff:
                pass
    assert not m.to_sell and any(abs(at[0] - 896) < 30 for what, at in hands.events if what == "click")
    m.to_sell = bot._sell_points()
    covers(hands, lambda x, y: True)                     # the whole window is covered: then it waits, and forgets nothing
    many = len(m.to_sell)
    with pytest.raises(inputs.HandsOff):
        bot._sell(hands, 0.0)
    assert len(m.to_sell) == many


def test_goes_on_after_you_changed_the_size_while_the_camera_was_on_its_way_back(thinks):
    """You reach for the window's edge, so the mouse is yours, and it is still about to find its place on that side."""
    m = thinks.match
    m.units.append(B.Unit(.4, .5, "1", last_cost=200))
    thinks._see_shape(thinks.frame)
    m.side.picture, m.side.astray = B.camera.small(thinks.frame), True
    thinks.frame = np.zeros((900, 1600, 3), np.uint8)
    thinks._see_shape(thinks.frame)
    assert thinks.does(1000) == "place"


def test_the_others_do_not_wait_for_a_unit_that_does_not_open(thinks):
    """Two units stood so close together that each click opened the one with all its levels. They were the cheapest, so it clicked them
    for 40 seconds, and five others got nothing until the night was over."""
    a, b, c = thinks.match.units = [B.Unit(x, .5, "1", last_cost=cost) for x, cost in ((.2, 200), (.4, 500), (.6, 900))]
    assert thinks._pick_upgrade(1400, 100.0) is a
    a.most = 3
    assert thinks._pick_upgrade(1400, 100.0) is b and thinks._pick_upgrade(400, 100.0) is a        # there is only enough for that one
    b.misses = 4
    assert thinks._pick_upgrade(1400, 100.0) is c and thinks._pick_upgrade(1000, 100.0) is a
    c.level = B.MAX_LEVEL
    assert thinks._pick_upgrade(1400, 100.0) is a


def test_with_plenty_of_money_the_dear_units_get_their_levels_first(thinks):
    """A night was lost with $138,000 left. It had always gone for the cheapest level, so it clicked the small units for two minutes,
    and the six that cost the most stayed at level 1. With little money the cheapest is still the first: that is spent at once then."""
    small, middle, large = thinks.match.units = [B.Unit(x, .5, "1", last_cost=cost) for x, cost in ((.2, 500), (.4, 2000), (.6, 6000))]
    assert thinks._pick_upgrade(1000, 100.0) is small and thinks._pick_upgrade(3500, 100.0) is small
    assert thinks._pick_upgrade(9000, 100.0) is middle and thinks._pick_upgrade(35000, 100.0) is large
    large.misses = 3                                     # that one doesn't open, and the others don't wait for it
    assert thinks._pick_upgrade(35000, 100.0) is middle
    thinks.match.slots["2"] = B.Slot("2", price=2500, booster=True)
    middle.slot, large.misses = "2", 0
    large.level = B.MAX_LEVEL                            # a booster's level is worth less than what it costs
    assert thinks._pick_upgrade(35000, 100.0) is middle
    small.last_cost = 1500
    assert thinks._pick_upgrade(35000, 100.0) is small


def test_one_click_in_vain_does_not_change_which_unit_is_next(thinks):
    """It clicks a little higher the next time. A booster would come first then, though its next level is worth less."""
    thinks.match.slots["2"] = B.Slot("2", price=300, booster=True)
    unit, booster = thinks.match.units = [B.Unit(.3, .5, "1", last_cost=500), B.Unit(.5, .5, "2", last_cost=400)]
    unit.misses = 1
    assert thinks._pick_upgrade(20000, 100.0) is unit
    unit.misses = 3
    assert thinks._pick_upgrade(20000, 100.0) is booster


def test_levels_that_went_to_the_unit_in_front_are_taken_from_one_that_had_more_then(thinks):
    """That one was clicked, and the one in front of it got them. Whoever got more only after that has nothing to do with it."""
    front, behind, later = thinks.match.units = [B.Unit(.5, .5, "1", level=1, last_cost=200), B.Unit(.5, .45, "1", level=3, last_cost=900),
                                                 B.Unit(.5, .48, "1", level=4, last_cost=900)]
    behind.hit, later.hit, behind.paid, later.paid, thinks._slot("1").price = (0, -.08), (0, -.05), (300, 900), (300, 500, 900), 200
    thinks._levels_went_there(front, [behind])
    assert front.maxed and front.paid == (300, 900) and (behind.level, behind.last_cost, later.level) == (1, 200, 4)


def test_does_not_wait_for_an_upgrade_it_does_not_buy(thinks):
    """Three units, and nobody has looked at the last two sides yet. The money is enough for an upgrade, but is kept for the next
    unit, which costs more: then it can look there meanwhile."""
    m = thinks.match
    m.slots["1"].price, m.all_round, m.round = 1000, True, [3, 4]
    m.units += [B.Unit(x, .5, "1", last_cost=200) for x in (.2, .4, .6)]
    m.sides[1] = m.sides[2] = B.Side(walked=False)
    m.got.append((90.0, 0))                              # that much came in within 10 s, so the unit isn't far away
    assert thinks._pick_upgrade(300, 100.0) and thinks._spare(300, 100.0) == 0
    assert thinks._where(300, 100.0) == 3


def test_the_log_says_how_a_match_went(watch, monkeypatch):
    """Money that nobody spent, or a base that lost no health, tells why a night was lost."""
    bot = watch("choose_1", "match_night_15x")
    m = bot.match
    m.units, m.health, m.money = [B.Unit(.4, .5, "1")] * 5, 0.25, 12340
    watch("end_lost_2")
    assert turn(bot, FakeHands(World(0)), 10.0)
    assert watch.said[-1] == "lost, playing again (0 won, 1 lost). Wave 4 of 15, 5 units, 25% health, $12,340 left"
    m.units, m.health, m.money, m.wave = m.units[:1], None, None, None
    assert bot._went(m) == "1 unit"


@pytest.mark.parametrize("yes, asked, held, why", [
    ("dim", 1, "", "Play Again was clicked 1 time, but the game went back anyway"),
    ("dim", 2, "", "Play Again was clicked 2 times, but the game went back anyway"),
    ("dim", 0, "Another window is in front of this one", "another window was in front of Play Again"),
    ("waiting", 3, "", "Play Again didn't react to 3 clicks"), ("waiting", 0, "", "it was too late for Play Again"),
    ("pressed", 1, "", "Play Again was pressed, but the game went back anyway"), ("dim", 0, "", None), (None, 0, "", None)])
def test_says_why_it_is_back_in_the_lobby(yes, asked, held, why):
    """Two testers' logs only said "in the lobby": neither answer was lit up on their end screens. And when it doesn't go on from there by itself,
    it says that you have to."""
    for goes in True, False:
        bot = B.Bot(FakeWin(), {"elevator": goes}, lambda who, text: None)
        bot.last, bot.page, bot.screen = B.Match(0.0, yes=yes, asked=asked, held=held), "end", "lobby"
        assert bot._in_lobby() == (f"back in the lobby: {why}" + ("" if goes else ". Walk into an elevator") if why else
                                   "in the lobby: " + ("once it is started, it goes to an elevator by itself" if goes else
                                                       "walk into an elevator, it takes over from there"))


def test_says_only_once_that_it_is_in_the_lobby(watch):
    """There it can look like nothing for a moment, again and again. In one report nothing but that was left of the log."""
    for _ in range(3):
        watch("lobby_1", "loading_grey")
    assert sum("in the lobby" in text for text in watch.said) == 1
    watch("choose_1", "match_night_15x", "lobby_1")      # after a match it is worth saying again
    assert sum("in the lobby" in text for text in watch.said) == 2


@pytest.mark.parametrize("pages, says", [
    ([], "back in the lobby: Play Again didn't react to 1 click"),
    (["loading_grey"], "back in the lobby: Play Again didn't react to 1 click"),
    (["loading_grey", "choose_1"], "in the lobby: once it is started, it goes to an elevator by itself")],
    ids=["right away", "after a black moment", "you left when it was about to go on"])
def test_blames_play_again_only_when_it_came_from_there(watch, pages, says):
    bot = watch("choose_1", "match_night_15x", "end_lost_2")
    bot.last.yes, bot.last.asked = "waiting", 1
    watch(*pages, "lobby_1")
    assert watch.said[-1] == says


def test_goes_where_enemies_came_from_the_last_time_whatever_there_is_to_buy(thinks):
    m = thinks.match
    m.units, m.known, m.came = [B.Unit(.4, .5, "1", last_cost=200)], [2 * B.camera.SIDE], 90.0
    assert thinks._where(1000, 100.0) == 2


@pytest.mark.parametrize("look, looks", [(0.5, 6), (4.4, 2)], ids=["quick", "slow"])
def test_a_slow_computer_does_not_look_at_an_empty_side_for_long(thinks, look, looks):
    m, now = thinks.match, 100.0
    m.units, m.round, m.all_round = [B.Unit(.4, .5, "1")] * 6, [2], True
    m.at, m.sides[1] = 1, B.Side(since=now)
    for _ in range(looks):
        assert thinks._where(0, now) is None
        now, m.side.looks = now + look, m.side.looks + 1
    assert thinks._where(0, now) == 2 and now - 100 < 9


@pytest.mark.parametrize("units", [0, 5, 15, 30])
def test_thinking_takes_less_time_than_looking(thinks, units):
    m = thinks.match
    m.units += [B.Unit(.1 + .025 * i, .3 + .02 * (i * 7 % 20), "1", last_cost=300) for i in range(units)]
    m.got.append((90.0, 0))
    thinks.does(150)
    took, slow = [], []
    for _ in range(12):
        began = time.process_time()
        for _ in range(4):
            thinks.does(150)
        between = time.process_time()
        sum(i * i % 7 for i in range(400_000))           # takes 0.02 s on the computer where the limit was set. One of GitHub's Macs needs longer
        took.append((between - began) / 4)
        slow.append((time.process_time() - between) / 0.02)
    assert min(took) < 0.03 * max(1, min(slow))          # the others may have had to share the computer with something else


def test_money_below_zero_is_no_money_it_cannot_read(thinks, monkeypatch):
    """Turning the camera to get something else behind it would be in vain."""
    m, thinks.counter = thinks.match, (3, 15)
    monkeypatch.setattr(thinks.money, "read", lambda img: None)
    thinks.money.below = False
    thinks._next_in_match(100.0)
    assert m.blind == 100.0
    thinks.money.below = True
    assert thinks._next_in_match(110.0) is None and m.blind is None and thinks._went(m).endswith("$0 left")


@pytest.mark.parametrize("wave, prices, boosts, start, says", [
    (0, (700, 900), (), 300, "costs $700, and it starts with $300"), (1, (700, 100), "2", 300, "costs $700, and it starts with $300"),
    (0, (700, 300), (), 300, None), (0, (700, 0), (), 300, None), (7, (700, 900), (), 300, None)],
    ids=["too dear", "only a booster isn't", "one fits", "a price it can't read", "Start in the middle of a night"])
def test_says_when_the_night_starts_with_too_little_money(thinks, wave, prices, boosts, start, says):
    """Enemies walked by and nothing happened, without a word about why."""
    said, m = [], thinks.match
    thinks.log, thinks.cfg["slots"] = lambda who, text: said.append(text), ["1", "2"]
    m.wave, m.cards = wave, {"1", "2"}
    for key, price in zip("12", prices):
        m.slots[key] = B.Slot(key, price=price, booster=key in boosts)
    for now in range(5):
        thinks.does(start + 20 * now, now=float(now))
    told = [text for text in said if "cheapest" in text]
    assert len(told) == bool(says) and (not says or says in told[0])


def test_stop_can_come_while_it_looks_for_the_way_to_an_elevator(monkeypatch):
    """The button is one thread and the looks are another. On a tester's PC that ended in an error, and in a report about it."""
    bot, walked = B.Bot(FakeWin(), {"slots": ["1"], "maps": []}, lambda *a: None), []

    def stop(*_):
        bot.way = None
    way = SimpleNamespace(kind="night", spot=None, failed=None, see=stop, wants=lambda now: True, step=lambda *a: walked.append(a))
    monkeypatch.setattr(B.lobby, "Way", lambda *a: way)
    bot.elevator, bot.frame = lambda: "night", np.zeros((720, 1280, 3), np.uint8)
    bot._to_elevator(5.0)
    bot.way, bot._now = way, lambda *a: stop() or bot.frame
    bot._walk(None, 6.0)
    assert not walked


@pytest.fixture
def lone(thinks):
    """The same, with a first unit from slot 1 that costs as much as one that only makes others stronger. Its picture isn't known as one of
    those, there is no money for its next level, and the unit in slot 2 costs $3,000."""
    m = thinks.match
    m.slots["1"], m.slots["2"], thinks.cfg["slots"] = B.Slot("1", price=1500, booster=False), B.Slot("2", price=3000, booster=False), ["1", "2"]
    m.cards.add("2")
    m.units.append(B.Unit(.5, .5, "1", last_cost=1500))
    return thinks


def test_reads_what_the_first_unit_does_when_it_could_be_one_that_only_makes_others_stronger(lone):
    """A tester with four accounts had one of those that the app didn't know yet. It was placed first and stood alone, and the match was lost before there
    was money for its next level, with which the app would have read on its card what it does. So it did the same in every match."""
    m, slot, upgrade, did = lone.match, lone.match.slots["1"], lone._upgrade, ["no card"]

    def clicks(hands, u, money, now):
        upgrade()
        u.tried += (f"+0.0 1.5 {did[0]}",)
    lone._upgrade = clicks
    assert [lone.does(500) for _ in range(B.ASKS + 2)] == ["upgrade"] * B.ASKS + [None] * 2            # nothing opens, so it gives up for this match
    m.asks, did[0] = 0, "card"
    assert [lone.does(500), lone.does(500)] == ["upgrade", None]               # and one that has opened says the same the next time
    for slot.says in True, False:
        m.asks, m.units[0].tried = 0, ()
        assert lone.does(500) is None


@pytest.mark.parametrize("what", ["costs something else", "is known", "isn't the only one", "is out of reach", "no upgrades", "has just been clicked"])
def test_only_reads_that_when_it_has_to(lone, what):
    m, slot = lone.match, lone.match.slots["1"]
    slot.price, slot.booster = 1400 if what == "costs something else" else 1500, what == "is known"
    m.units += [B.Unit(.3, .5, "2", last_cost=3000)] * (what == "isn't the only one")
    m.units[0].fy = 2.0 if what == "is out of reach" else .5
    m.units[0].again_at = 102.0 if what == "has just been clicked" else 0.0
    lone.cfg["upgrade"] = what != "no upgrades"
    assert lone.does(500) is None
    assert lone.does(500, now=103.0) == ("upgrade" if what == "has just been clicked" else None)


def test_marked_spots_come_in_the_order_you_marked_them(thinks):
    marks, slot = [(.3, .7), (.3, .6), (.3, .5), (.62, .45)], thinks.match.slots["1"]
    assert thinks._spots(marks, slot)[0][:4] == marks
    for i, p in enumerate(marks):                        # also those right behind the one before
        thinks.match.units.append(B.Unit(*p, "1"))
        thinks.looks += 1
        assert thinks._spots(marks, slot)[0][:3 - i] == marks[i + 1:]


@pytest.mark.parametrize("bright", [1, 0.55, 0.5])
def test_a_lost_night_in_another_language_while_its_title_fades_in(bright):
    img = np.clip(shapes.end(1280, 720, won=False, foreign=True) * bright, 0, 255).astype(np.uint8)
    screen, hits = B.classify(img, T)
    assert screen == "end" and "you_lost" in hits


@pytest.mark.parametrize("number", [277, 292], ids=["a lost connection", "low memory"])
def test_the_log_says_which_button_it_pressed(number):
    """Only on a phone does it press Keep Playing. On a PC it presses the white button, as for every other error."""
    said, bot = [], B.Bot(FakeWin(), {"slots": ["1"]}, lambda who, text: said.append(text))
    bot.reconnects, bot.hits = 1, {"number": number, "button": Hit(600, 400, 160, 36, 1.0)}
    bot._reconnect(type("Hands", (), {"click": lambda self, *at: None})(), 0.0)
    assert said[-1] == f"lost the connection (error {number}), pressed Reconnect"
