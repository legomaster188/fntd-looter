"""Screen classification on real frames, and the match logic against a fake window and fake hands."""
import sys
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
from looter import bot as B  # noqa: E402
from looter.vision import Hit, Templates, unit_card  # noqa: E402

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

    def key(self, k, hold=0.05):
        assert k != "X"
        self.events.append(("key", k))
        self.world.held = hold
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
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": ["1", "2"], "upgrade": True, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    return bot, world, FakeHands(world)


def test_places_only_on_green_and_learns_prices(sim):
    bot, world, hands = sim
    for i in range(4):
        turn(bot, hands, float(i))
        bot.frame = world.frame()
    assert world.down["2"] >= 1                     # the dearer affordable unit first, once its price is known
    assert all(u.fx * 1280 >= 500 for u in bot.match.units)    # never on a red spot
    assert bot.match.slots["2"].price == 800 or bot.match.slots["1"].price == 200
    assert ("key", "X") not in hands.events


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


def test_turns_the_camera_only_where_it_has_to(monkeypatch):
    """Not on the other maps: there the enemies can take a while until one sees them. And not when you marked the spots."""
    for walk in ((70, 110), (38, 75)):
        at, turned = _first_unit(monkeypatch, Around(walk), christmas=False)
        assert not turned and at < 12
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


def _upgrade_run(monkeypatch, bodies, plays, money=50000, world=None, levels=None, costs=None, places=None):
    """Plays `plays` turns with units placed at (768, 288), (960, 288)...; `bodies` is where each can be clicked."""
    world = (world or Placed)(money, bodies)
    world.levels, world.COSTS = levels or world.levels, costs or world.COSTS
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": [], "upgrade": True, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.match.units = [B.Unit(*(places[i] if places else (0.6 + 0.15 * i, 0.4)), "1", last_cost=600) for i in range(len(bodies))]
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    hands = FakeHands(world)
    for i in range(plays):
        bot.frame = world.frame()
        turn(bot, hands, float(i * 2))
    return world, bot, hands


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


def _e(hands):
    return hands.events.count(("key", "E"))


@pytest.mark.parametrize("world", [Carded, AtTheSide], ids=["above the unit", "at the side"])
def test_a_unit_at_its_highest_level_is_left_alone(monkeypatch, world):
    """It got there without the bot noticing: E would be in vain, and so would be all the clicks."""
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=300, world=world, levels=[4])
    assert _e(hands) == 0 and hands.focused <= len(B.AIMS) and bot.match.units[0].maxed


@pytest.mark.parametrize("money, level, presses", [(50000, 4, 3), (3000, 3, 2), (2500, 2, 1)],
                         ids=["enough for all", "enough for two", "most likely not enough for a second one"])
@pytest.mark.parametrize("world", [Carded, AtTheSide], ids=["above the unit", "at the side"])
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
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=100, world=Carded, costs=(12000, 14000, 16000), money=5000)
    assert _e(hands) == 0 and hands.focused == 1 and bot.match.units[0].needs == 10000
    world.money = 13000
    for i in range(20):
        turn(bot, hands, 300.0 + 2 * i)
    assert world.levels == [2] and _e(hands) == 1


def test_a_unit_behind_another_one_is_upgraded_as_well(monkeypatch):
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288), (960, 258)], plays=60, world=Hidden)
    assert world.levels == [4, 4] and _e(hands) == 6 and all(u.maxed for u in bot.match.units)
    assert hands.focused <= 6 + 2 * len(B.AIMS)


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
    assert world.levels == [4, 4] and _e(hands) == 6 and all(u.maxed for u in bot.match.units)
    assert hands.focused <= 2 + 3 * len(B.AIMS)


def test_does_not_look_for_lost_levels_for_ever(monkeypatch):
    """Both are at their highest level already, or one can't be opened at all."""
    monkeypatch.setattr(Close, "on_click", lambda self: setattr(self, "open", 0))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 324), (781, 288)], plays=60, world=Close, places=[(0.6, 0.45), (0.61, 0.4)])
    assert world.levels == [4, 1] and all(u.maxed for u in bot.match.units) and hands.focused <= 2 + 2 * len(B.AIMS)


def test_a_card_whose_price_cannot_be_read_changes_nothing(monkeypatch):
    real = B.unit_card
    monkeypatch.setattr(B, "unit_card", lambda img: real(img) and replace(real(img), most=False, price=0))
    world, bot, hands = _upgrade_run(monkeypatch, [(768, 288)], plays=60, world=Carded)
    assert world.levels == [4] and _e(hands) == 3 and hands.focused == 3 and bot.match.units[0].maxed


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
    monkeypatch.setattr(B.system, "grab", lambda win: None)         # black while the game loads
    bot.observe()
    assert not turn(bot, hands, 0.0)


# ---------------------------------------------------------------- which match, which wave

@pytest.fixture
def watch(monkeypatch):
    """A bot that looks at saved pictures: watch("name", ...) shows it each one four times."""
    now = {"img": None}
    monkeypatch.setattr(B.system, "grab", lambda win: now["img"])
    said = []
    bot = B.Bot(FakeWin(), {"vote_steps": [], "endless_end": 150}, lambda who, text: said.append(text))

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
    unit = B.Unit(0.5, 0.5, "1", last_cost=600, aim=2)
    bot._upgrade(hands, unit, 1000, 0.0)
    assert hands.events[0] == ("click", (408, int(319 - 48 * 638 / 720)))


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
    """Units with their real card: it opens above the unit you click, and its Sell button sells the unit if it's yours."""
    CARD = cv2.imread(str(ROOT / "tests" / "frames" / "match_17609d4.png"))[174:216, 850:930]
    SELL = (61, 31)                     # where the card's Sell button is on that picture

    def __init__(self, units, theirs=()):
        super().__init__(money=500000)
        self.units, self.theirs, self.open = list(units), list(theirs), None
        self.pictures = {None: self.base}

    def corner(self):
        return self.open[0] - 40, self.open[1] - 70

    def frame(self):
        if self.open not in self.pictures:
            img = self.pictures[self.open] = self.base.copy()
            x, y = self.corner()
            img[y:y + 42, x:x + 80] = self.CARD
        return self.pictures[self.open]

    def on_click(self):
        x, y = self.cursor
        if self.open:
            cx, cy = self.corner()
            if abs(x - cx - self.SELL[0]) <= 10 and abs(y - cy - self.SELL[1]) <= 3:
                if self.open in self.units:
                    self.units.remove(self.open)
                    self.open = None
                return
        self.open = next((u for u in self.units + self.theirs if abs(x - u[0]) <= 18 and abs(y - u[1]) <= 24), None)

    def on_key(self, k):
        assert k == "Q", f"pressed {k} while selling"
        self.open = None


class Sideways(EndlessWorld):
    """The card is at the side of the screen, and slides in there. When it is still on its way its buttons are somewhere else."""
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
        if self.open is None or self.LEFT + off >= 1280:
            return self.base
        if off not in self.pictures:
            img = self.pictures[off] = self.base.copy()
            part = img[self.TOP:self.TOP + self.CARD.shape[0], self.LEFT + off:self.LEFT + off + self.CARD.shape[1]]
            part[:] = self.CARD[:, :part.shape[1]]
        return self.pictures[off]

    def on_click(self):
        (x, y), sell = self.cursor, (self.SELL[0] + self.off(), self.SELL[1])
        if self.open and x >= self.LEFT + self.off() and self.TOP <= y < self.TOP + self.CARD.shape[0]:
            if abs(x - sell[0]) <= 40 and abs(y - sell[1]) <= 25 and self.open in self.units:
                self.units.remove(self.open)
                self.open = None
            return
        was, self.open = self.open, next((u for u in self.units + self.theirs if abs(x - u[0]) <= 18 and abs(y - u[1]) <= 24), None)
        self.seen = self.seen if was else 0


def _endless(monkeypatch, once, world, known, wave=150, total=None, end=150):
    """A bot in the middle of a match that placed the units at `known` itself."""
    said = []
    once(B, "unit_card")
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": ["1"], "upgrade": True, "speed": True, "maps": [], "endless_end": end},
                lambda who, text: said.append(text))
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)), wave=wave, total=total)
    bot.match.units = [B.Unit(x / 1280, y / 720, "1", level=4) for x, y in known]
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", None)}
    return bot, FakeHands(world), said


UNITS = [(400, 300), (560, 260), (560, 262), (900, 380)]        # two of them stand in the same place


@pytest.mark.parametrize("world", [EndlessWorld, Sideways], ids=["above the unit", "at the side"])
def test_sells_every_unit_at_wave_150(monkeypatch, once, world):
    world = world(UNITS)
    bot, hands, said = _endless(monkeypatch, once, world, UNITS)
    turns = 0
    while world.units:
        assert turn(bot, hands, float(turns)) and turns < 40
        turns += 1
    assert bot.stats["sold"] == 4
    assert not [e for e in hands.events if e[0] == "key" and e[1] != "Q"]          # nothing placed or upgraded
    assert any("150" in line for line in said)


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
