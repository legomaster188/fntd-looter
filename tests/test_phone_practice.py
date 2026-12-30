"""Whole matches on a phone, played on the small 3D map in practice.py by touch, with three pictures a second."""
import contextlib
import dataclasses
import itertools
import math
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
import shapes  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from practice import at  # noqa: E402
from test_sides import ROUND, Reaching  # noqa: E402

FRONT, BACK, RIGHT = [at(-45, 45), at(-15, 20), at(40, 24)], [at(140, 42), at(185, 18), at(225, 40)], [at(80, 42), at(105, 18), at(140, 40)]
NIGHT_1 = [(-3, 53), (19, 34), (-11, 16), (-30, 37)]     # Game 1, Night 1 from above, as far as one can see it
RED, ORANGE, BLUE = (28, 24, 145), (12, 84, 170), (170, 120, 20)
TWO = {**dict.fromkeys(PhoneMap.PRICES, 2), "1": 0, "4": 0}                # so many of each unit can stand there


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def fine(world):
    """Nothing was tapped that shouldn't have been, and nothing failed."""
    return not world.wrong and not [text for _, text in world.said if "failed" in text]


def levels(world):
    return sorted(u["level"] for u in world.units)


def test_a_night_by_touch(app, monkeypatch):
    world = play(app, monkeypatch, PhoneMap([NIGHT_1], money=1500, income=180, caps=TWO), 200)
    assert fine(world), (world.wrong, world.said)
    assert levels(world) == [4] * 6 and world.covered(0) and world.lives >= 97, (world.units, world.lives, world.said)
    known = world.bot.match.units
    assert [(u.slot, u.level) for u in known] == [(u["slot"], u["level"]) for u in world.units], world.said
    assert world.speed == "1.5x" and not world.swiped


def test_finds_the_other_side_by_swiping(app, monkeypatch):
    """And comes back so well that it can click the units there."""
    world = play(app, monkeypatch, PhoneMap([FRONT, RIGHT], money=1500, income=170, caps=TWO), 200)
    assert fine(world), (world.wrong, world.said)
    assert world.covered(0) and world.covered(1) and world.lives > 85 and world.lost_at[-1] < 60, (world.lives, world.lost_at, world.said)
    first = 0, *itertools.accumulate(angle for angle, _, _ in world.swiped[:3])         # how it stood when it looked at each side for the first time
    assert min(abs(world.yaw - angle) for angle in first) <= 1 and world.bot.stats["upgrades"] > 6, (world.yaw, first, world.said)


@pytest.mark.parametrize("way", ROUND.values(), ids=ROUND)
def test_levels_do_not_wait_for_a_dear_unit_when_the_others_hit_the_same_enemies(app, monkeypatch, way):
    """It saw them on another side as well, and for more than a minute it bought nothing then but saved for the first unit there."""
    world = PhoneMap([way], money=1700, income=65, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "1": 9, "3": 3}, strong=False)
    play(app, monkeypatch, world, 110, slots=["1", "3"])
    assert fine(world) and "enemies come from another side" in str(world.said), (world.wrong, world.said)
    bought = [when for when, text in world.said if text.startswith(("placed", "upgraded"))]
    assert max(b - a for a, b in zip(bought, [*bought[1:], world.now])) < 40, world.said       # a level is $750 to $1400
    assert len(world.swiped) <= 14, (world.swiped, world.said)              # it goes on looking round, because nobody is beaten here


def test_looks_somewhere_else_when_all_it_sees_is_red(app, monkeypatch):
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = PhoneMap([FRONT], money=1300, income=0, blocked=[(0, 0, 300)])
    play(app, monkeypatch, world, 90, lambda: world.swiped, slots=["2", "3"])
    assert fine(world) and world.swiped and [text for _, text in world.said if text.startswith("found no place")], (world.swiped, world.said)


@pytest.mark.parametrize("far", [1.3, 0.75, -1.0], ids=["further", "less far", "the other way"])
def test_a_phone_on_which_a_swipe_turns_it_otherwise(app, monkeypatch, far):
    """Nobody has measured that on another one than the Galaxy A55."""
    world = play(app, monkeypatch, PhoneMap([FRONT, BACK], money=1500, income=70, far=far), 90)
    assert fine(world) and world.covered(0) and world.covered(1) and world.lives > 75, (world.lives, world.wrong, world.said)


@pytest.mark.parametrize("angle", [75, 150, -100])
def test_christmas_turns_to_the_path_before_anybody_walks_on_it(app, monkeypatch, angle):
    path = [at(angle - 45, 45), at(angle - 12, 22), at(angle + 30, 26), at(angle + 40, 50)]
    world = PhoneMap([path], money=600, drawn=ORANGE)
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=True)
    assert fine(world) and world.now - 8 < 7 and world.covered(0), (world.now, world.yaw, world.said)


@pytest.mark.parametrize("colour", [RED, BLUE], ids=["red", "blue"])
def test_christmas_stays_where_the_path_is(app, monkeypatch, colour):
    world = PhoneMap([NIGHT_1], money=600, income=60, drawn=colour)
    play(app, monkeypatch, world, 70, christmas=True)
    assert fine(world) and len(world.units) >= 5 and not world.swiped and world.lives >= 97, (world.units, world.swiped, world.said)


@pytest.mark.parametrize("size, point, side", [((1280, 720), 2.0, 0), ((1600, 720), 2.33, 50), ((1680, 720), 1.6, 60), ((1561, 720), 1.33, 30),
                                               ((1152, 720), 0.96, 0), ((960, 720), 0.94, 0), ((746, 720), 0.85, 38)],
                         ids=["16 to 9", "20 to 9", "21 to 9", "many small points", "tablet", "tablet, 4 to 3", "opened"])
def test_other_phones(app, monkeypatch, size, point, side):
    world = play(app, monkeypatch, PhoneMap([FRONT, RIGHT], money=1500, income=70, size=size, point=point, side=side), 80)
    assert fine(world) and world.covered(0) and world.covered(1) and len(world.units) >= 8, (world.wrong, world.units, world.said)


@pytest.mark.parametrize("slow, least", [(0.3, 6), (1.0, 4)], ids=["slow", "very slow"])
def test_a_slow_phone(app, monkeypatch, slow, least):
    """So long it takes to read a picture. Still the first units are down before wave 4."""
    world = PhoneMap([NIGHT_1], money=1500, income=60)
    play(app, monkeypatch, world, 60, lambda: world.wave >= 4, slow=slow)
    assert fine(world) and len(world.units) >= least and world.lives >= 90, (world.wrong, world.lives, world.units, world.said)


def test_a_bubble_of_a_chat_over_the_map(app, monkeypatch):
    """Not one tap goes there (the bridge minds that), and the night goes on beside it."""
    world = PhoneMap([FRONT, RIGHT], money=1500, income=180, caps=TWO)
    def until():
        world.bridge.above = [(900, 300, 1500, 900)] if world.now > 101 else []
    play(app, monkeypatch, world, 90, until)
    assert fine(world) and len(world.units) >= 5 and world.covered(0) and world.covered(1), (world.units, world.wrong, world.said)


class Stays(PhoneMap):
    """From some moment on nothing closes an open card any more. Only another unit's comes instead of it."""
    stays = 25.0

    def frame(self):
        img = super().frame()
        if self.selected:                               # the cards of two kinds of units never look the same
            x, y, _, _ = self.box(self._card())
            img[y + 130:y + 170, x + 40:x + 60 + 40 * int(self.selected["slot"])] = 200
        return img

    def on_tap(self, x, y):
        before = self.selected if self.now >= self.stays else None
        if not (before and self.hits(self._card(), x, y, (378, 246, 414, 292))):
            super().on_tap(x, y)
        self.selected = self.selected or before


def test_a_card_that_does_not_close_holds_nothing_up(app, monkeypatch):
    """On a phone one stayed open for nearly three minutes, and until it was gone no unit was placed and none got a level, with all the money
    for that there. Nothing on the card may be tapped but what it wants there: beside Upgrade there is Sell."""
    world = play(app, monkeypatch, Stays([NIGHT_1], money=1500, income=180, caps=TWO), 200)
    assert fine(world), (world.wrong, world.said)
    assert levels(world) == [4] * 6 and world.selected, (world.units, world.said)
    known = world.bot.match.units
    assert sorted((u.slot, u.level) for u in known) == sorted((u["slot"], u["level"]) for u in world.units), world.said
    said = [text for _, text in world.said if "doesn't close" in text]
    assert len(said) == 1 and sum(world.bot.match.waited.values()) < 20, (world.bot.match.waited, world.said)
    x0, y0, x1, y1 = map(float, re.fullmatch(r".* It is from (\S+) (\S+) to (\S+) (\S+)", said[0]).groups())      # or what looked like one, for a report
    x, y, w, h = world.box(world._card())
    high, wide = world.frame().shape[:2]
    assert math.dist((x0, y0), (x / wide, y / high)) < 0.04 and math.dist((x1, y1), ((x + w) / wide, (y + h) / high)) < 0.04, said


def test_a_unit_whose_own_card_does_not_close_gets_its_levels(app, monkeypatch):
    """A tap on it shows the same card again. With no other unit there to tap in between, that looked every time as if the tap had got lost."""
    world = Stays([NIGHT_1], money=1500, income=180, caps={**TWO, "2": 1, "3": 0, "5": 0})
    world.stays = 0.0
    play(app, monkeypatch, world, 60, lambda: levels(world) == [4])
    assert fine(world) and levels(world) == [4] and world.selected, (world.units, world.wrong, world.said)


def test_no_level_goes_to_the_unit_whose_card_does_not_close(app, monkeypatch):
    """A tap on another one can get lost under what keeps the card open. Then that card is still there, and it isn't that one's."""
    world = Stays([NIGHT_1], money=1500, income=180, caps=TWO)
    under = lambda x, y: world.now > world.stays and 80 < x < 700 and 120 < y < 470 and not world.hits(world._card(), x, y)
    tap = world.on_tap
    world.on_tap = lambda x, y: None if world.selected and under(x, y) else tap(x, y)
    play(app, monkeypatch, world, 120)
    known = world.bot.match.units
    assert fine(world) and max(levels(world)) == 4, (world.wrong, world.units, world.said)
    assert sorted((u.slot, u.level) for u in known) == sorted((u["slot"], u["level"]) for u in world.units), world.said


class Sticker(PhoneMap):
    """Something black lies on the price of one unit all the time."""
    ON = "5"

    def frame(self):
        img = super().frame()
        x, y, w, h = self.box("bar")
        left = x + round((19 + 84.5 * (int(self.ON) - 1)) * w / 461)
        img[y + h * 2 // 3:, left:left + round(84.5 * w / 461)] = 0
        return img


@pytest.mark.parametrize("seen", [False, True], ids=["price hidden", "nothing to be seen"])
def test_a_unit_that_something_lies_on_does_not_hold_up_the_others(app, monkeypatch, seen):
    """The bubble of a chat, for example. That unit is the one it would begin with: its price isn't known, or it is the dearest it has money for."""
    world, on = (PhoneMap if seen else Sticker)([NIGHT_1], money=1500, income=90), "2" if seen else "5"
    def until():
        world.bridge.above = [(655, 620, 735, 700)] if seen else []
    play(app, monkeypatch, world, 40, until)
    placed = {u["slot"] for u in world.units}
    assert fine(world) and len(world.units) >= 6 and on not in placed and placed - {"5"} == {"2", "3"} - {on}, (world.units, world.wrong, world.said)
    assert sum(f"the unit in slot {on}" in text for _, text in world.said) == 1, world.said
    assert not [at for _, at in world.said if "waits" in at], world.said


class Under(PhoneMap):
    """Between these two moments something black lies on all of the card of slot 2."""
    under = (0, 12)

    def frame(self):
        img = super().frame()
        if self.under[0] <= self.now < self.under[1]:
            x, y, w, h = self.box("bar")
            img[y:y + h, x + round(103 * w / 461):x + round(188 * w / 461)] = 0
        return img


@pytest.mark.parametrize("under, by", [((0, 30), 55), ((21, 75), 100)], ids=["at the beginning", "for a long time"])
def test_a_unit_comes_soon_after_nothing_lies_on_it_any_more(app, monkeypatch, under, by):
    """Its slot counted as empty for the whole match when the card couldn't be seen in the first seconds. And what had lain on one for a while, it
    only looked at again after minutes."""
    world = Under([NIGHT_1], money=0, income=25)
    world.under = under
    play(app, monkeypatch, world, under[1], slots=["2"])
    assert not world.units
    play(app, monkeypatch, world, by - under[1], lambda: world.units)
    assert fine(world) and world.units, world.said


class Late(PhoneMap):
    """The Endo in slot 5 hits nobody here as well. What is on the cards comes up that much later than the prices."""
    BOOSTERS, pictures = ("5",), 32.0

    def frame(self):
        img = super().frame()
        if self.now < self.pictures:
            x, y, w, h = self.box("bar")
            img[y + h // 4:y + h * 7 // 10, x + w // 25:x + w * 24 // 25] = 4
        return img


def test_a_unit_waits_for_its_picture(app, monkeypatch):
    """It is the dearest one there is money for, and may be one that only makes others stronger. Three pictures a second are enough to see that in
    time."""
    world = Late([NIGHT_1], money=1500, income=300, caps={**TWO, "2": 9, "5": 1})
    play(app, monkeypatch, world, 60, lambda: any(u["slot"] == "5" for u in world.units))
    assert fine(world) and [u["slot"] == "5" for u in world.units].index(True) >= 3, (world.units, world.said)
    assert world.now > world.pictures and world.between() > 0.5, (world.now, world.between(), world.said)


def test_an_enemy_that_has_walked_on_is_no_unit(app, monkeypatch):
    """When it can't read the price it goes by what stands there afterwards. An enemy was there just before, so that looked different, too."""
    monkeypatch.setattr(app.bot.PriceReader, "read", lambda self, img: {})
    world, wrong = PhoneMap([NIGHT_1], money=100, income=11), []
    play(app, monkeypatch, world, 60, lambda: wrong.extend(world.bot.match.units if world.bot.match else ()), slots=["5"], upgrade=False)
    assert fine(world) and not world.units and not wrong, (len(wrong), world.said)


def test_a_slot_is_free_again_once_one_of_its_units_is_down(app, monkeypatch):
    """As long as it can't read the price it tries that slot in vain, and leaves it alone for longer each time. But once there is money
    for all of them, the next ones mustn't wait that long."""
    monkeypatch.setattr(app.bot.PriceReader, "read", lambda self, img: {})
    world, when = PhoneMap([NIGHT_1], money=100, income=11), []
    def until():
        world.income = 400 if world.now > 74 else 11
        when.extend([world.now] * (len(world.units) - len(when)))
        return len(when) >= 3
    play(app, monkeypatch, world, 130, until, slots=["5"], upgrade=False)
    assert fine(world) and len(when) >= 3 and when[0] > 74 and when[2] < 74 + 16, (when, world.said)


class Shared(PhoneMap):
    """Somebody else plays there, too, and puts a unit in front of every second one of its own, so that only a strip of that can be seen.
    Whose a unit is stands above its card. On the other player's card the green button does nothing."""
    MINE, THEIRS, wasted = "Blue_Fox99", "SomebodyElse", 0

    def frame(self):
        img = super().frame()
        if self.selected:
            x, y, w, h = self.box(self._card())
            name, much = self.THEIRS if self.selected["slot"] == "9" else self.MINE, w / (phone.CARD[2] - phone.CARD[0])
            shapes.owner(img, name, x + w / 2, y - 28 * much, min(25.4, 368 / len(f"Owner: @{name}")) * much)
        return img

    def on_key(self, k):
        if k == "E" and self.selected and self.selected["slot"] == "9":
            self.wasted += 1
        else:
            super().on_key(k)

    def on_click(self):
        many = len(self.units)
        super().on_click()
        if len(self.units) > many and sum(u["slot"] != "9" for u in self.units) % 2 == 0:
            u, eye, turn = self.units[-1], self._camera()[0], math.radians(60)
            x, z = eye[0] - u["x"], eye[2] - u["z"]
            near = 3.6 / math.hypot(x, z)
            self.units.append({**u, "slot": "9", "x": u["x"] + (x * math.cos(turn) - z * math.sin(turn)) * near,
                               "z": u["z"] + (x * math.sin(turn) + z * math.cos(turn)) * near})


@pytest.mark.parametrize("joined", [True, False], ids=["closed in the middle", "from the beginning"])
def test_learns_how_many_units_can_stand_there_only_from_a_whole_match(app, monkeypatch, joined):
    """When the phone has closed the app, it comes back to units of its own that it doesn't know. The game takes no more of them then, but in the
    next match it does, and money has to be saved for them."""
    world = PhoneMap([FRONT], money=4000, income=200, caps=TWO)
    if joined:
        world.advance(100)
        world.units = [{"x": x, "z": z, "slot": slot, "level": 1} for slot, x, z in (("2", -20, 30), ("2", -14, 30), ("3", 14, 34), ("3", 20, 34))]
    play(app, monkeypatch, world, 60)
    full = [text for _, text in world.said if "slot 2 is at its limit" in text or "slot 3 is at its limit" in text]
    limits = {slot: many for (slot, _), many in world.bot.limits.items()}
    assert len(full) == 2 and (not limits if joined else limits["2"] == limits["3"] == 2), (limits, world.said)


def test_a_unit_that_you_have_placed_yourself_says_nothing_about_how_many_there_can_be(app, monkeypatch):
    """You press STOP, place one, and press START again. The game takes no more of them then, but it would only count its own."""
    world = PhoneMap([FRONT], money=300, income=30, caps=TWO)
    play(app, monkeypatch, world, 60, lambda: world.units)
    assert len(world.units) == 1
    slot, world.income = world.units[0]["slot"], 200
    world.runner.toggle()
    world.units.append({"x": -20, "z": 30, "slot": slot, "level": 1})
    world.advance(5)
    world.runner.toggle()
    play(app, monkeypatch, world, 60)
    limits = {one: many for (one, _), many in world.bot.limits.items()}
    assert any(f"slot {slot} is at its limit" in text for _, text in world.said) and slot not in limits, (limits, world.said)


def test_leaves_the_units_of_other_players_alone(app, monkeypatch):
    """It learns from two upgrades what its own name is. From then on a card with another one makes it look for its own unit beside it. One of
    those can hide a second one further back as well, nearly all of it."""
    world = Shared([NIGHT_1], money=1500, income=170, caps=TWO)
    play(app, monkeypatch, world, 150, lambda: levels(world) == [1] * 3 + [4] * 6)
    assert fine(world) and levels(world)[:3] == [1] * 3 and levels(world)[4:] == [4] * 5, (world.wrong, world.units, world.said)
    assert world.wasted < 10 and world.bot._whose(None) is None and world.bot.mine, (world.wasted, world.said)


class Told(Shared):
    """And what a unit does stands on its card: those of slot 3 only make others stronger."""
    does = {"3": phone.BOOSTS}

    def frame(self):
        img = super().frame()
        if self.selected:
            x, y, w, h = self.box(self._card())
            phone.says(img[y:y + h, x:x + w], self.does.get(self.selected["slot"], phone.HITS))
        return img


@pytest.fixture
def reads(app, monkeypatch, tmp_path):
    """What it learns from on the cards of its units: (the slot, where it had tapped, whether they only make others stronger). What comes of
    that stays in this folder."""
    read, learn, only_boosts = [], app.bot.Bot._learn, app.bot.only_boosts

    def learns(self, u, *what):
        def reads_it(img, card):
            assert app.vision.unit_card(img) == card     # that is the picture with the card
            read.append((u.slot, tuple(what[-1]), only_boosts(img, card)))
            return read[-1][-1]
        with monkeypatch.context() as only_here:
            only_here.setattr(app.bot, "only_boosts", reads_it)
            learn(self, u, *what)
    monkeypatch.setattr(app.config, "FILE", tmp_path / "settings.json")
    monkeypatch.setattr(app.bot.Bot, "_learn", learns)
    return read


def stands(world, app, slot, x, z):
    """One of its units, there on the floor."""
    sx, sy, _ = world.to_screen(x, 0, z)
    world.units.append({"x": x, "z": z, "slot": slot, "level": 1})
    return app.bot.Unit(sx / world.w, sy / world.h, slot, last_cost=500)


def test_learns_from_their_cards_which_units_only_make_others_stronger(app, monkeypatch, tmp_path, reads):
    """The picture of the ones in slot 5 came with the app, and that counts more than what one of their cards says."""
    world = Told([NIGHT_1], money=0, income=0, caps=dict.fromkeys(PhoneMap.PRICES, 0))
    play(app, monkeypatch, world, 5)
    world.bot.match.units, world.bot.mine = [stands(world, app, *one) for one in (("2", *at(-24, 20)), ("3", *at(0, 24)), ("5", *at(24, 20)))], world.MINE
    world.money = 9000
    play(app, monkeypatch, world, 60, lambda: len(reads) == 3)
    assert fine(world) and {slot: does for slot, _, does in reads} == {"2": False, "3": True, "5": False}, (reads, world.said)
    assert [world.bot.match.slots[slot].booster for slot in "235"] == [False, True, True], world.said
    assert len(list(tmp_path.glob("boosters/*.png"))) == 1 and all(("tap", *spot) in world.bridge.done for _, spot, _ in reads)


@pytest.mark.parametrize("slot, does, finger, read", [("3", phone.BOOSTS, False, [True]), ("3", phone.HITS, False, [False]),
                         ("9", phone.BOOSTS, False, []), ("3", phone.BOOSTS, True, []), ("3", ("",) * 4, False, [None] * 3)],
                         ids=["makes others stronger", "hits", "of another player", "opened by you", "nothing to be read"])
def test_learns_what_a_unit_does_from_the_card_of_its_own_one(app, monkeypatch, tmp_path, reads, slot, does, finger, read):
    """It wants to open its unit from slot 3 again and again. But one of another player can stand there, or you open one right after that."""
    world = Told([NIGHT_1], money=700)
    play(app, monkeypatch, world, 5, lambda: world.bot.match, slots=[])
    bot, tap, world.does, unit = world.bot, world.on_tap, {slot: does}, stands(world, app, slot, *at(20, 18))
    unit.slot, bot.match.units, bot.mine = "3", [unit], world.MINE
    if finger:
        world.on_tap = lambda x, y: (tap(x, y), setattr(world.bridge, "yours", world.now))
    for _ in range(app.bot.ASKS + 1):
        with contextlib.suppress(app.inputs.HandsOff):
            bot._upgrade(world.runner.hands, unit, 700, world.now)
        world.advance(6)
    assert [says for *_, says in reads] == read and all(("tap", *spot) in world.bridge.done for _, spot, _ in reads), (reads, world.bridge.done)
    assert bot._slot("3").booster is (read or [None])[0] and len(list(tmp_path.glob("boosters/*.png"))) == (read == [True]), world.said


def test_goes_on_when_a_card_says_max_by_mistake(app, monkeypatch):
    """On a PC a price was read as that once, and a match was lost with all units at level 1. These cards look different again."""
    real = app.bot.unit_card
    monkeypatch.setattr(app.bot, "unit_card", lambda img, but=(): real(img) and dataclasses.replace(real(img), most=True, price=0, exact=False))
    world = play(app, monkeypatch, PhoneMap([NIGHT_1], money=1500, income=180, caps=TWO), 200)
    assert fine(world) and levels(world) == [4] * 6, (world.wrong, world.units, world.said)


@pytest.mark.parametrize("size, point, side", [((1280, 720), 2.0, 0), ((1561, 720), 2.0, 31), ((1600, 720), 2.33, 50), ((1680, 720), 1.6, 60),
                                               ((1080, 720), 0.95, 0), ((960, 720), 0.94, 0), ((746, 720), 0.85, 38)],
                         ids=["16 to 9", "19.5 to 9", "20 to 9", "21 to 9", "tablet, 3 to 2", "tablet, 4 to 3", "opened"])
def test_no_tap_on_a_unit_hits_a_button(app, monkeypatch, size, point, side):
    """Neither the one for the speed, near which the first units can stand, nor any other one, wherever it looks for the unit. And every unit
    gets its tap, also one that stands right beside a button. On a tablet the units' bar begins higher up, and a tap there takes one of them."""
    B, taps, tapped, beside = app.bot, [], 0, [(0.15, 0.2003), (0.5, 0.3303), (0.8897, 0.4), (0.8, 0.6997), (0.7197, 0.75), (0.1303, 0.76)]
    world = play(app, monkeypatch, PhoneMap([FRONT], size=size, point=point, side=side), 3)
    monkeypatch.setattr(world.bot, "_click", lambda hands, x, y: taps.append((x, y)))
    monkeypatch.setattr(world.bot, "_card", lambda wanted: (None, None))
    monkeypatch.setattr(world.bot, "_in_the_way", lambda hands, x, y: False)
    leans = tuple((-0.02, down) for _, down in B.AIMS)
    for tilt in 18, 23, 28, 33, 38, 43:
        world.bot.match.eye = eye = app.camera.Eye(float(tilt))
        spots = [*B._free(eye.on_floor(app.layout.now.play, size[::-1], B.APART, B.LEAST)), *beside]
        for x, y in spots:
            for aims, tries in itertools.product((B.AIMS, leans, tuple((-right, down) for right, down in leans)), range(18)):
                u = B.Unit(x, y, "1", aims=aims, aim=tries, misses=tries, most=3 * (tries >= 15))
                world.bot._upgrade(SimpleNamespace(key=lambda k: None), u, 0, 0.0)
        hit = [tap for tap in taps for name in ("roblox", "feedback", "bar", "jump", "corner", "1x") if world.hits(name, *tap)]
        assert not hit and len(taps) == 54 * len(spots), (tilt, len(taps), len(spots), len(hit), hit[:5])
        tapped, taps[:] = tapped + len(taps), []
    assert tapped > 10000


def test_nor_does_one_that_goes_past_the_unit_in_front(app, monkeypatch):
    """That is up to 3.4 studs beside the unit. On every phone the buttons are somewhere else in those parts of the screen."""
    B, bot, past = app.bot, play(app, monkeypatch, PhoneMap([FRONT]), 1).bot, 0
    for x, y in (0.15, 0.2003), (0.3, 0.3403), (0.5, 0.3303), (0.8897, 0.4), (0.8, 0.6997), (0.7197, 0.75), (0.1303, 0.76):
        for aside in -0.03, 0, 0.03:
            u = B.Unit(x, y, "1")
            bot.match.units = [u, B.Unit(x + aside, y + 0.05, "2")]
            place = bot._past_others(u, 0, 0)
            assert not place or not app.layout.inside(x + place[0], y + place[1], app.layout.now.hud), (x, y, aside, place)
            past += bool(place)
    assert past > 10


class Crowd(Reaching, PhoneMap):
    """A touch opens a unit as a click does in the real game: the first one whose box the line of sight goes through."""


def stand(app, world, *places):
    """It has placed units there, on the floor, one after the other: x, z and maybe the slot."""
    B, m = app.bot, world.bot.match
    for x, z, slot in ((*place, "2")[:3] for place in places):
        world.units.append({"x": x, "z": z, "slot": slot, "level": 1})
        (at_x, at_y, _), (box, stud, _) = world.to_screen(x, 0, z), world._body(x, z, slot)
        body = np.argwhere(np.ones((box[3] - box[1], box[2] - box[0]))) + (box[1], box[0])
        seen = body, at_x, at_y, world.w, world.h, stud
        m.units.append(B.Unit(at_x / world.w, at_y / world.h, slot, last_cost=world.PRICES[slot], side=m.at, aims=B._aims(*seen), body=B._on_body(*seen)))


def test_units_far_away_get_their_levels_with_another_one_in_front_of_them(app, monkeypatch):
    """Their heads are behind the bar of the base, so it always tapped them at their feet. That opens the one in front."""
    world = play(app, monkeypatch, Crowd([FRONT]), 3, slots=[])
    stand(app, world, (0, 20), (2.6, 26), (-3.2, 26))
    world.money = 30000
    play(app, monkeypatch, world, 60, lambda: levels(world) == [4] * 3)
    assert fine(world) and levels(world) == [4] * 3, (world.units, world.bot.match.units, world.wrong, world.said)


# Units of real matches: how wide the picture was and how far the camera looked down, and where they stood in studs, to the right and ahead.
# On each of these phones the last one hid the first one from every tap
HIDDEN = {"TECNO": (1624, 27.2, (-32.5, 6.6, "5"), (-24.6, 4.7, "3"), (-22.6, 0.3, "2")),
          "S24": (1560, 27.8, (25.4, 19.0, "5"), (15.2, 11.0, "5"), (18.4, 9.3, "3")),
          "A55": (1560, 28.3, (-21.2, 29.0, "3"), (-26.8, 24.9, "2"), (-9.6, 6.9, "3"))}


def openable(app, world):
    """The highest level for each unit that can be opened at all, and 1 for one that is hidden: at next to no place that can be touched it is the
    first one that the line of sight meets, however they are turned."""
    out, hud = [], app.layout.now.hud
    for one in world.units:
        x, y, _ = world.to_screen(one["x"], 0, one["z"])
        places = [(a, b) for a in np.arange(x / world.w - 0.06, x / world.w + 0.06, 0.005) for b in np.arange(y / world.h - 0.32, y / world.h + 0.03, 0.01)
                  if 0.05 < a < 0.93 and not app.layout.inside(a, b, hud)]
        now, found = world.now, 0
        for world.now in np.arange(0, 32, 4):
            for a, b in places:
                there = [(far, i) for i, u in enumerate(world.units) for far in [world._meets(a * world.w, b * world.h, u)] if far is not None]
                found += bool(there) and world.units[min(there)[1]] is one
        world.now = now
        out.append(4 if found >= 40 else 1)
    return out


@pytest.mark.parametrize("box", [(3.6, 2.2, 6.5), (3.7, 4.0, 6.9), (3.1, 2.3, 6.0)], ids=["most of them", "a large one", "a small one"])
@pytest.mark.parametrize("phones", HIDDEN)
def test_a_level_goes_to_the_unit_it_is_for(app, monkeypatch, phones, box):
    """Every tap for that one opened the one in front, and that got its levels. So it stayed at level 1 for the whole match, or couldn't be opened,
    with money for all of them there, because it seemed to be at the top. box: how wide, deep and tall they are in studs."""
    wide, down, *places = HIDDEN[phones]
    world = Crowd([FRONT], size=(wide, 720), down=down)
    world.BOX = box
    play(app, monkeypatch, world, 3, slots=[])
    world.bot.match.eye = app.camera.Eye(down)
    stand(app, world, *places)
    up, known = [], world.bot.match.units
    monkeypatch.setattr(world.bot, "_went_up", lambda *what, real=world.bot._went_up: (up.append([*(one["level"] for one in world.units)]),
                                                                                     real(*what), up.append([one.level for one in known]))[1])
    world.money, most = 30000, openable(app, world)
    assert sum(most) >= 9
    play(app, monkeypatch, world, 60, lambda: levels(world) == most)
    assert fine(world) and levels(world) == most and world.now < 45, (world.now, world.units, known, world.wrong, world.said)
    assert up[::2] == up[1::2], (up, world.said)         # after each level what it knows is what is there


@pytest.mark.parametrize("box", [(2.6, 2.6, 6), (3.2, 3.2, 6), (6, 6, 7)], ids=["tiny", "small", "huge"])
@pytest.mark.parametrize("phones", HIDDEN)
def test_a_unit_gets_its_levels_where_all_are_of_another_size(app, monkeypatch, phones, box):
    """How large they are was measured on a few kinds only."""
    wide, down, *places = HIDDEN[phones]
    monkeypatch.setattr(Crowd, "BOX", box)
    world = play(app, monkeypatch, Crowd([FRONT], size=(wide, 720), down=down), 3, slots=[])
    world.bot.match.eye = app.camera.Eye(down)
    stand(app, world, *places)
    world.money, most = 30000, openable(app, world)
    assert sum(most) >= 9
    play(app, monkeypatch, world, 60, lambda: all(there >= can for there, can in zip(levels(world), most)))
    assert fine(world) and all(there >= can for there, can in zip(levels(world), most)), (world.now, most, world.units, world.bot.match.units, world.wrong,
                                                                                         world.said)


def stand_there(app, world, down, back, *places):
    """The same for places in the picture, with the camera that far behind you. The macro can't tell that."""
    eye, bot = app.camera.Eye(down, back), world.bot
    world.down, world.back, world.units, bot.match.units, bot.match.eye = math.radians(down), back, [], [], app.camera.Eye(down)
    stand(app, world, *((float(right), float(ahead) - eye.behind, slot) for slot, x, y in places for right, ahead in [eye.ground(x, y, (world.h, world.w))]))


# Two units of each of these: how wide the picture was, how far the camera looked down and how far behind you it may have been, the one in front, the other
# one, and where it tapped that one: so many studs to the right of its feet and above them. That opened the one in front
ASTRAY = [(1560, 21.6, 13.5, ("5", .69, .50), ("5", .74, .43), (0.8, 6.4)), (1560, 26.6, 14.9, ("4", .15, .56), ("5", .07, .52), (-1.6, 6.8))]


@pytest.mark.parametrize("wide, down, back, front, behind, tapped", ASTRAY)
def test_a_unit_gets_its_levels_although_its_tap_was_unlikely_to_open_another_one(app, monkeypatch, wide, down, back, front, behind, tapped):
    """It always taps where that is unlikely, but there it doesn't know how far away the camera is. When the one in front said MAX, nobody's tap was to blame
    then, and this one stayed at level 1 for the whole match."""
    world = play(app, monkeypatch, Crowd([FRONT], size=(wide, 720), income=0), 3, slots=[])
    stand_there(app, world, down, back, front, behind)
    u = world.bot.match.units[1]
    stud = float(world.bot.match.eye.stud(u.fy))
    u.hit, u.level, u.paid = (tapped[0] * stud * world.h / world.w, -tapped[1] * stud), 4, (800, 1200, 1300)
    world.units[0]["level"], world.money = 4, 30000
    play(app, monkeypatch, world, 40, lambda: levels(world) == [4] * 2)
    assert fine(world) and levels(world) == [4] * 2, (world.units, world.bot.match.units, world.wrong, world.said)


def test_a_unit_far_away_gets_its_levels_after_a_turn(app, monkeypatch):
    """The camera is up to 2 degrees beside where it was then. So a tap at the feet of a unit could go right below it, and opened nobody."""
    world = play(app, monkeypatch, Crowd([FRONT]), 3, slots=[])
    stand(app, world, (-18.5, 22.5))
    world.money, world.yaw = 30000, world.yaw - 2
    play(app, monkeypatch, world, 40, lambda: levels(world) == [4])
    assert fine(world) and levels(world) == [4], (world.units, world.bot.match.units, world.wrong, world.said)


def test_a_unit_gets_its_levels_where_the_chat_seems_to_be_open(app, monkeypatch):
    """One tap with a unit in hand that got lost at the left is enough to believe that, for the whole match. Other units stand there already."""
    world = play(app, monkeypatch, Crowd([FRONT]), 3, slots=[])
    stand(app, world, (-12, 24), (-17, 22))
    world.money, world.bot.match.chat = 30000, (0.42, 0.5)
    assert all(u.fx < 0.42 and u.fy < 0.5 for u in world.bot.match.units)
    play(app, monkeypatch, world, 40, lambda: levels(world) == [4] * 2)
    assert fine(world) and levels(world) == [4] * 2, (world.units, world.bot.match.units, world.wrong, world.said)


def test_a_unit_that_no_tap_opens_is_left_alone_after_a_while(app, monkeypatch):
    """Another one stands right in front of it, and a card at the side of the screen doesn't say whose it is. So that one gets the levels."""
    world = play(app, monkeypatch, Crowd([FRONT]), 3, slots=[])
    stand(app, world, (0, 23.2), (0, 20), (14, 22))
    world.money, units = 30000, world.bot.match.units
    play(app, monkeypatch, world, 120, lambda: all(u.maxed for u in units))
    assert fine(world) and levels(world) == [1, 4, 4] and world.units[0]["level"] == 1, (world.units, units, world.wrong, world.said)
    taps = len(world.bridge.done)
    play(app, monkeypatch, world, 30)
    assert len(world.bridge.done) == taps < 60, (taps, world.bridge.done[taps:], units)


def test_a_unit_behind_one_of_the_next_side_gets_its_own_levels(app, monkeypatch):
    """The picture of a phone is so wide that it shows those as well. That one has all its levels already, and this one was believed to have them, too."""
    world = play(app, monkeypatch, Crowd([FRONT], income=0), 3, slots=[])
    world.yaw += app.camera.SIDE
    stand(app, world, (18, 6))
    world.yaw -= app.camera.SIDE
    stand(app, world, (23, 16))
    m, units = world.bot.match, world.units
    m.sides[m.at + 1], units[0]["level"], world.money = app.bot.Side(False, world.now), 4, 30000
    m.units[0].side, m.units[0].level, m.units[0].sure = m.at + 1, 4, True
    play(app, monkeypatch, world, 30, lambda: units[1]["level"] == 4)
    assert fine(world) and [u["level"] for u in units] == [4, 4] and not world.swiped, (units, m.units, world.swiped, world.wrong, world.said)


def test_a_hidden_unit_does_not_hold_up_the_others(app, monkeypatch):
    """Every tap on it opens the one in front, which got the levels while this one was believed to have them. Then that one said MAX six times and was
    believed to have less, and so on with those beside them: nothing was bought for many seconds, with $30,000 there."""
    world = play(app, monkeypatch, Crowd([FRONT], income=0), 3, slots=[])
    stand(app, world, (0, 26), (0, 20), (-5, 24), (5, 24))
    world.money, units = 1700, world.bot.match.units
    play(app, monkeypatch, world, 10)
    assert [u["level"] for u in world.units] == [u.level for u in units] and levels(world) != [1] * 4, (world.units, units, world.said)
    world.money = 30000
    play(app, monkeypatch, world, 20, lambda: levels(world) == [1, 4, 4, 4])
    assert fine(world) and levels(world) == [1, 4, 4, 4], (world.units, units, world.wrong, world.said)


def test_a_unit_gets_its_levels_when_they_went_to_the_one_behind_it(app, monkeypatch):
    """After a turn of the camera a tap for one can open the one behind it. It was believed to have those levels, and stayed at level 1 for the whole match."""
    world = play(app, monkeypatch, Crowd([FRONT], income=0), 3, slots=[])
    stand(app, world, (0, 26), (5, 22))
    units, world.money = world.bot.match.units, 30000
    world.units[0]["level"], units[1].level, units[1].paid = 4, 4, (300, 500, 700)
    play(app, monkeypatch, world, 40, lambda: levels(world) == [4] * 2)
    assert fine(world) and levels(world) == [4] * 2, (world.units, units, world.wrong, world.said)


def test_a_hidden_unit_only_waits_for_one_that_gets_levels_by_itself(app, monkeypatch):
    """Else it could wait for the whole match. That is one that has all of them, is too dear by far, doesn't open, was lost sight of, only makes others
    stronger, stands behind a button, behind it, beside it, or on another side. Nor does it wait after a tap that opened nobody: then none is in front."""
    world, taps, waits, B = PhoneMap([FRONT]), [], [], app.bot
    play(app, monkeypatch, world, 5, lambda: world.bot.match, slots=[])
    bot, hands = world.bot, SimpleNamespace(key=lambda k: None, covered=lambda x, y: False)
    bot._slot("5").booster = True
    monkeypatch.setattr(bot, "_click", lambda hands, x, y: taps.append((x, y)))
    monkeypatch.setattr(bot, "_card", lambda wanted: (None, None))
    fronts = [{}, {"level": 4}, {"last_cost": 5000}, {"misses": 3}, {"again_at": math.inf}, {"slot": "5"}, {"fx": 0.892}, {"fy": 0.39}, {"fx": 0.54},
              {"side": 1}]
    for front, blind in [(front, False) for front in fronts] + [({}, True)]:
        other = B.Unit(**{"fx": 0.5, "fy": 0.42, "slot": "2", "last_cost": 600, **front})
        unit = B.Unit(0.888 if other.fx > 0.8 else 0.5, 0.4, "2", last_cost=600, blind=blind)
        bot.match.units, before = [other, unit], len(taps)
        bot._upgrade(hands, unit, 3000, world.now)
        if len(taps) == before:
            waits.append((front, blind, round(unit.again_at - world.now)))
    assert waits == [({}, False, 20)], waits


def test_learns_nothing_from_the_card_of_a_unit_from_before(app, monkeypatch, tmp_path):
    """Android had closed the app in the middle of a match. A unit that makes others stronger, from before that, stands in front of one that it has placed
    since. It took the card of that one for its own unit's, and kept that this slot only makes others stronger."""
    monkeypatch.setattr(app.config, "FILE", tmp_path / "settings.json")
    world = Told([NIGHT_1], money=3000, income=0)
    play(app, monkeypatch, world, 5, lambda: world.bot.match, slots=["2", "3"])
    bot, unit = world.bot, stands(world, app, "2", *at(-10, 26))
    bot.match.units, bot.match.joined, bot.mine = [unit], True, world.MINE
    stands(world, app, "3", *at(-11, 23))
    bot._upgrade(world.runner.hands, unit, 3000, world.now)
    assert not bot._slot("2").booster and not list(tmp_path.glob("boosters/*.png")) and levels(world) == [1, 1], (world.units, world.said)


class Slow(PhoneMap):
    """What Confirm has bought stands there and costs money only so many seconds later, as over a bad connection."""
    answers, orders, due = 1.5, (), False

    def on_click(self):
        if not self.holding or self.due:
            return super().on_click()
        self.orders, self.holding = (*self.orders, (self.now + self.answers, self.holding, self.cursor)), None

    def _step(self, dt):
        super()._step(dt)
        due, self.orders = [one for one in self.orders if one[0] <= self.now], tuple(one for one in self.orders if one[0] > self.now)
        for _, slot, at in due:
            now, self.holding, self.cursor, self.due = (self.holding, self.cursor), slot, at, True
            self.on_click()
            (self.holding, self.cursor), self.due = now, False


def test_knows_its_units_when_the_game_answers_late(app, monkeypatch):
    """Confirm goes away at once. It took that for a unit that couldn't be placed, so it never gave one of them a level."""
    world = play(app, monkeypatch, Slow([NIGHT_1], money=1500, income=60, caps=TWO), 60)
    assert fine(world) and len(world.bot.match.units) == len(world.units) - len(world.orders) > 3 and max(levels(world)) > 1, (
        len(world.units), world.bot.match.units, world.wrong, world.said)


class Lags(PhoneMap):
    """For some seconds nothing gets through, neither what Confirm has bought nor what an enemy brings."""
    lags, money_then = (20, 35), None

    def on_click(self):
        if self.holding and self.lags[0] <= self.now < self.lags[1]:
            self.holding = None
        else:
            super().on_click()

    def purse(self):
        if not self.lags[0] <= self.now < self.lags[1]:
            self.money_then = None
        elif self.money_then is None:
            self.money_then = int(self.money)
        return super().purse() if self.money_then is None else self.money_then


@pytest.mark.parametrize("seconds", [10, 15, 30])
def test_a_slot_is_not_full_because_the_connection_was_gone(app, monkeypatch, seconds):
    """Twice in a row nothing came of Confirm. So that slot was left alone for the rest of the match."""
    world = Lags([NIGHT_1], money=1500, income=60, caps=dict.fromkeys(PhoneMap.PRICES, 4))
    world.lags = 20, 20 + seconds
    play(app, monkeypatch, world, 100, lambda: sum(u["slot"] == "2" for u in world.units) == 4)
    assert fine(world) and sum(u["slot"] == "2" for u in world.units) == 4, (world.units, world.said)


class LagsAtOnce(Lags):
    """The connection goes with a tap on Confirm. The money has moved once more since the picture before that."""
    lags = 1e9, 1e9

    def on_click(self):
        if self.holding and len(self.units) == 1 and self.now < self.lags[0]:
            self.lags = self.now, self.now + 35
        super().on_click()


def test_nor_because_the_connection_went_with_a_tap_on_confirm(app, monkeypatch):
    world = LagsAtOnce([NIGHT_1], money=1500, income=60, caps=dict.fromkeys(PhoneMap.PRICES, 4))
    play(app, monkeypatch, world, 70, lambda: sum(u["slot"] == "2" for u in world.units) == 4 or any("limit" in text for _, text in world.said))
    assert fine(world) and sum(u["slot"] == "2" for u in world.units) == 4, (world.units, world.said)


class WaveEnds(PhoneMap):
    """The first unit is hardly down when the wave ends, and that brings a little more money than it cost."""
    due = None

    def _step(self, dt):
        super()._step(dt)
        if self.units and self.due is None:
            self.due = self.now + 0.05
        if self.units and self.now >= self.due:
            self.money, self.due = self.money + self.PRICES[self.units[0]["slot"]] + 50, math.inf


class Dark(WaveEnds):
    """And its units are hardly darker than the floor, as those of a real player were."""

    def frame(self):
        img, floor = super().frame(), self._background()
        for colour in (150, 60, 170), (40, 120, 230):
            there = (img == colour).all(axis=2)
            img[there] = np.clip(floor[there].astype(int) - 24, 0, 255).astype(np.uint8)
        return img


@pytest.mark.parametrize("kind", [WaveEnds, Dark], ids=["", "a dark one on a dark floor"])
def test_knows_a_unit_that_was_placed_as_the_wave_ended(app, monkeypatch, kind):
    """The money goes up then. It took that for a unit that couldn't be placed, so that one never got a level."""
    world = play(app, monkeypatch, kind([NIGHT_1], money=620, income=0, caps=TWO), 20)
    assert fine(world) and len(world.bot.match.units) == len(world.units) == 2, (world.units, world.bot.match.units, world.said)


class EndsAndLate(Slow):
    """The unit is there a moment after Confirm, and right then the wave ends."""
    brought = False

    def _step(self, dt):
        before = len(self.units)
        super()._step(dt)
        if len(self.units) > before and not self.brought:
            self.money, self.brought = self.money + 650, True


def test_knows_a_unit_that_comes_late_as_the_wave_ends(app, monkeypatch):
    """The first picture showed Confirm gone and no unit yet, and the money never went down. That unit stayed unknown for the whole match, and
    from then on it took the limit of its slot to be one less."""
    world = EndsAndLate([NIGHT_1], money=620, income=0, caps={**TWO, "3": 0, "5": 0}, begins=11.0)
    world.answers = 0.6
    play(app, monkeypatch, world, 26, slots=["2"])
    world.money = 5000
    play(app, monkeypatch, world, 25)
    assert fine(world) and len(world.bot.match.units) == len(world.units) == 2 and min(levels(world)) > 1, (world.units, world.bot.match.units, world.said)
    assert set(world.bot.limits.values()) <= {2}, world.bot.limits


class Brings(PhoneMap):
    """The wave ends right after the first upgrade was paid, and brings back half of that."""
    brought, vain = False, 0

    def on_key(self, k):
        was = self.selected and self.selected["level"]
        super().on_key(k)
        if k == "E" and self.selected:
            self.vain += self.selected["level"] == was
            if not self.brought and self.selected["level"] > was:
                self.money, self.brought = self.money + 450, True


def test_the_next_level_when_a_wave_ends_as_it_pays_for_one(app, monkeypatch):
    """It saw less money go than the level had cost. So the next price on the card seemed too high, and it tapped Upgrade in vain again and again."""
    world = Brings([NIGHT_1], money=640, income=40, caps={**TWO, "2": 1, "3": 0, "5": 0})
    play(app, monkeypatch, world, 90, lambda: levels(world) == [3], slots=["2"])
    assert levels(world) == [3] and world.brought and world.vain <= 2, (world.now, world.vain, world.said)


class Drops(Crowd):
    """The second and the fifth tap on a slot get lost, and then nothing is in its hand."""
    count, empty = 0, ()

    def _take(self, slot, x, y):
        self.count += 1
        self.empty = *self.empty, 0
        if self.count not in (2, 5):
            super()._take(slot, x, y)

    def on_tap(self, x, y):
        count, on_card = self.count, bool(self.selected) and self.hits(self._card(), x, y)
        floor = not self.holding and not on_card and self.count in (2, 5) and not any(self.hits(name, x, y) for name in ("bar", self.speed, "corner", "roblox"))
        super().on_tap(x, y)
        if floor and self.count == count:
            self.empty = *self.empty[:-1], self.empty[-1] + 1


def test_a_lost_tap_on_a_slot_costs_little(app, monkeypatch):
    """It went on tapping the floor with nothing in its hand, also when one of those taps had opened the card of a unit."""
    world = play(app, monkeypatch, Drops([NIGHT_1], money=1900, income=60, caps=TWO), 40, slots=["2", "3"])
    assert fine(world) and world.count > 5 and max(world.empty) <= 2, (world.empty, world.said)


class Tinted(PhoneMap):
    """The range of the unit in hand tints nearly the whole screen, as on a real phone."""

    def frame(self):
        img = super().frame()
        if self.holding:
            over = img.copy()
            cv2.ellipse(over, tuple(map(int, self.cursor)), (900, 480), 0, 0, 360, (40, 225, 30) if self.free(self.to_floor(*self.cursor)) else (25, 20, 235), -1)
            cv2.addWeighted(over, 0.08, img, 0.92, 0, dst=img)
        return img


class Loses(Tinted):
    """And every fourth tap on the floor gets lost, so the unit in hand stays where it was."""
    count = 0

    def on_tap(self, x, y):
        held, before = self.holding, self.cursor
        super().on_tap(x, y)
        if held and self.holding == held and self.cursor == (x, y) != before:
            self.count += 1
            if self.count % 4 == 2:
                self.cursor = before


def test_a_tap_on_the_floor_that_gets_lost(app, monkeypatch):
    """That tint is green at the place that was tapped, too. So it pressed Confirm, and never found the unit again."""
    world = play(app, monkeypatch, Loses([NIGHT_1], money=1500, income=60, caps={**TWO, "2": 3, "3": 3}), 90, slots=["2", "3", "5"], speed=False)
    known = [(u.fx * world.w, u.fy * world.h) for u in world.bot.match.units]
    off = [min(math.dist(world.to_screen(u["x"], 0, u["z"])[:2], at) for at in known) for u in world.units]
    assert fine(world) and world.count > 5 and len(off) == 8 and max(off) < 10, (off, world.said)


class Behind(PhoneMap):
    """It does what a touch says only a third of a second later, so it also shows that so late."""
    due, shown = (), None

    def on_tap(self, *at):
        self.due = *self.due, (self.now + 0.3, super().on_tap, at)

    def on_swipe(self, *way):
        self.due = *self.due, (self.now + 0.3, super().on_swipe, way)

    def _step(self, dt):
        super()._step(dt)
        while self.due and self.now >= self.due[0][0]:
            (_, do, what), self.due = self.due[0], self.due[1:]
            do(*what)

    def frame(self):
        self.shown = self.cursor if self.holding else (0, 0)
        return super().frame()


@pytest.mark.parametrize("way", [NIGHT_1, FRONT])
def test_looks_at_a_spot_once_the_unit_is_there(app, monkeypatch, way):
    """A slow phone still showed it at the spot before, so it left good spots and pressed Confirm on red ones."""
    world, off, judge = Behind([way], money=2500, income=60, caps={"1": 9, "2": 2, "3": 2, "4": 9, "5": 1}), [], app.bot.in_hand

    def in_hand(before, after, x, y, s):
        colour, body = judge(before, after, x, y, s)
        if colour == "red" or len(body):               # it goes by that
            off.append(round(math.dist(world.shown, (x, y))))
        return colour, body

    monkeypatch.setattr(app.bot, "in_hand", in_hand)
    play(app, monkeypatch, world, 35, slow=0.1)
    assert fine(world) and off and max(off) < 8, (off, world.wrong, world.said)


def test_puts_a_unit_back_that_can_not_be_seen_any_more(app, monkeypatch):
    """Then it takes another one instead, and puts that back."""
    world = Sticker([NIGHT_1], money=1500, income=90)
    play(app, monkeypatch, world, 0.5)
    world.holding, hands = "5", world.runner.hands
    hands.slot, hands.holds = "5", True
    app.android.grab()
    hands.focus(app.android.GAME.hwnd), hands.key("Q")
    assert world.holding is None and not hands.holds


def on_the_bar(app, world):
    """What the bar says about this match."""
    app.phone.bot, app.phone.runner, world.runner.bad_at, app.phone.cfg = world.bot, world.runner, None, world.runner.cfg
    return app.phone.doing()


class Deaf(PhoneMap):
    """The slots don't react to taps."""

    def _take(self, slot, x, y):
        pass


def test_it_says_that_no_unit_can_be_placed(app, monkeypatch):
    """The bar said "Wave 5 of 15" for the whole night, and the log had no reason either."""
    world = play(app, monkeypatch, Deaf([NIGHT_1], money=1500, income=60), 60, slots=["2", "3"])
    said = [text for _, text in world.said if text.startswith("no unit could be placed")]
    assert on_the_bar(app, world) == app.phone.NO_UNIT and len(said) == 1 and "there was none in hand after the tap on its slot" in said[0], world.said
    assert "there was none in hand" in world.bot._went(world.bot.match)
    world.bot.stats["lost_in_a_row"] = 7                 # that is why they were lost, and an easier night wouldn't help
    assert on_the_bar(app, world) == app.phone.NO_UNIT
    good = play(app, monkeypatch, PhoneMap([NIGHT_1], money=1500, income=60), 60, slots=["2", "3"])
    assert on_the_bar(app, good).startswith("Wave") and not [text for _, text in good.said if text.startswith("no unit could")]


class Red(PhoneMap):
    """Nothing can stand where it looks: you have walked away."""

    def free(self, spot):
        return False


def test_it_says_that_no_unit_can_be_placed_when_all_is_red(app, monkeypatch):
    world = play(app, monkeypatch, Red([NIGHT_1], money=1500, income=60), 70, slots=["2", "3"])
    assert on_the_bar(app, world) == app.phone.NO_UNIT, (world.bot.match.unplaced, world.said)


def test_it_says_that_it_waits_for_money(app, monkeypatch):
    """Nothing happens then, and that looks as if it hung."""
    world = play(app, monkeypatch, PhoneMap([NIGHT_1], money=300, income=1), 30, slots=["2", "3"])
    assert on_the_bar(app, world) == app.phone.DEAR and not world.units, world.said
    world.money = 700
    play(app, monkeypatch, world, 15)
    assert on_the_bar(app, world).startswith("Wave") and world.units, world.said


def test_says_in_every_match_why_it_goes_badly(app, monkeypatch):
    """A PC is switched off every day. Here the app stays open for weeks, and it said such things only once."""
    world = PhoneMap([NIGHT_1], money=1500, income=60)
    for _ in range(2):
        play(app, monkeypatch, world, 40, until=lambda: world.bot.match and world.bot.match.units, slots=["2"])
        world.bot._lost_sight()
        assert world.bot.story()[0].count("given up since you moved the camera") == len(world.bot.match.units) > 0
        world.bot._start(world.bot.frame)
    assert sum("can't tell how" in text for _, text in world.said) == 2, world.said


def test_you_play_a_little_yourself(app, monkeypatch):
    """You touch the screen while it holds a unit. It waits until you are done, and no unit stays in hand."""
    world = PhoneMap([NIGHT_1], money=1500, income=60)
    play(app, monkeypatch, world, 60, lambda: world.holding)
    taps, world.bridge.yours, touched = len(world.bridge.done), world.now, world.now
    play(app, monkeypatch, world, 4.8)
    assert len(world.bridge.done) <= taps + 1, world.bridge.done[taps:]               # one may have been on its way already
    play(app, monkeypatch, world, 40)
    assert fine(world) and world.units and world.now - touched > 40, world.said


# ---- a unit that hits nobody and only makes those around it stronger
BOOSTS = cv2.imread(str(ROOT / "tests" / "open_cards" / "booster.png"))


class Boosted(PhoneMap):
    """There is the picture of one on the card of slot 5. The same one is on the cards of all these slots."""
    BOOSTERS = ("5",)

    def frame(self):
        img, (x, y, w, h) = super().frame(), self.box("bar")
        card = lambda slot: img[y:y + round(0.7 * h), x + round((19 + 84.5 * (int(slot) - 1)) * w / 461):][:, :round(84.5 * w / 461)]
        for slot in self.BOOSTERS:
            card(slot)[:] = card("5").copy()
        if self.selected and self.selected["slot"] in self.BOOSTERS:
            self._boosts(img, *self.box(self._card()))
        return img

    def _boosts(self, img, x, y, w, h):
        """What stands on the open card of one, from a PC's picture. There is none from a phone yet, but the letters are the same there."""
        img[y + round(0.28 * h):y + round(0.7 * h), x + round(0.11 * w):x + round(0.89 * w)] = 0
        for top, down in zip((28, 40, 52, 63), (0.34, 0.45, 0.55, 0.645)):
            line = cv2.resize(BOOSTS[top:top + 11, 20:192], None, fx=0.0041 * w, fy=0.0041 * w, interpolation=cv2.INTER_CUBIC)
            y0, x0 = y + round(down * h) - line.shape[0] // 2, x + round(0.13 * w)
            img[y0:y0 + line.shape[0], x0:x0 + line.shape[1]] = line

    def near(self):
        """How many of the others each of them is close enough to."""
        far = lambda a, b: math.dist((a["x"], a["z"]), (b["x"], b["z"]))
        others = [u for u in self.units if u["slot"] not in self.BOOSTERS]
        return [sum(far(b, u) < self.BOOST for u in others) for b in self.units if b["slot"] in self.BOOSTERS]


SIX = {**TWO, "2": 3, "3": 3}


@pytest.mark.parametrize("more, christmas", [({}, False), (dict(drawn=RED), True)], ids=["nothing drawn", "a red path"])
def test_a_booster_comes_last_and_goes_between_the_others(app, monkeypatch, more, christmas):
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = Boosted([NIGHT_1], money=1500, income=90, caps=SIX, **more)
    play(app, monkeypatch, world, 80, lambda: len(world.units) == 8, christmas=christmas, slots=["2", "3", "5"])
    assert fine(world) and [u["slot"] for u in world.units][-2:] == ["5", "5"] and len(world.units) == 8, (world.units, world.wrong, world.said)
    assert world.near()[0] >= 2 and world.between() > 0.7, (world.near(), world.units, world.said)             # the second one is for the rest


def test_a_booster_does_not_come_as_soon_as_there_is_money_for_it(app, monkeypatch):
    """For a while there was too little for any of them, then a wave ended and there was enough for the booster: it came at once. A tester
    lost 119 nights like that on a PC."""
    class Bonus(Boosted):
        def _step(self, dt):
            self.money += 900 * (self.now < 40 <= self.now + dt)
            super()._step(dt)
    world = Bonus([NIGHT_1], money=1300, income=8, caps={**TWO, "1": 5, "2": 2, "5": 1})
    play(app, monkeypatch, world, 55, slots=["1", "2", "5"], upgrade=False)
    assert [u["slot"] for u in world.units] == ["2", "2"] and world.money > 1000, (world.units, world.said)
    play(app, monkeypatch, world, 30, lambda: len(world.units) > 2)
    assert fine(world) and [u["slot"] for u in world.units] == ["2", "2", "5"], (world.units, world.said)


def test_a_booster_without_a_good_place_does_not_hold_up_the_others(app, monkeypatch):
    """Everything beside the first unit is known to be red. That ended in an error at every look for as long as the bar at the top may still hide
    some of the path, on a map that it doesn't know."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = Boosted([NIGHT_1], money=1700, income=0, drawn=RED, caps={**TWO, "2": 1})
    play(app, monkeypatch, world, 30, lambda: world.units, christmas=True, slots=["2", "5"])
    bot = world.bot
    bot.limits["2", 600] = 1                             # it knows from the match before that no more of those can stand there
    bot.match.side.bad.update(bot._spots((), bot._slot("5"))[0])
    play(app, monkeypatch, world, 6, lambda: levels(world) == [2])
    assert fine(world) and levels(world) == [2], (world.units, world.said)


@pytest.mark.parametrize("finger", [False, True], ids=["something else was open", "you played yourself"])
def test_a_booster_does_not_come_first_because_you_were_away(app, monkeypatch, finger):
    """Nothing was bought for so long, but not because there was nothing else to buy."""
    world = Boosted([NIGHT_1], money=1100, income=45, drawn=RED)
    play(app, monkeypatch, world, 60, lambda: len(world.units) >= 3, slots=["2", "3", "5"])
    play(app, monkeypatch, world, 3)
    def until():
        world.bridge.there, world.bridge.yours = finger, world.now if finger else world.bridge.yours
    play(app, monkeypatch, world, 45, until)
    many, world.bridge.there = len(world.units), True
    play(app, monkeypatch, world, 30, lambda: len(world.units) >= many + 2)
    assert fine(world) and len(world.units) >= 5 and "5" not in [u["slot"] for u in world.units], (world.units, world.said)


def test_an_upgrade_does_not_go_to_the_booster_in_front(app, monkeypatch):
    """On a phone the card of a unit is at the side of the screen. Only what it says tells that it isn't the one of the unit it has tapped."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    monkeypatch.setattr(app.bot, "MISSED_COOL_S", 1.0)   # it needs some tries to find the part of the unit that can be seen
    world = Boosted([NIGHT_1], money=600, income=0, drawn=RED)
    play(app, monkeypatch, world, 30, lambda: world.units, christmas=True, slots=["2", "5"])
    bot, (one,) = world.bot, world.bot.match.units
    world.units, bot.match.units, world.money = [], [], 3700
    for slot, x, z, needs in ("2", 0.0, 20.0, 0), ("5", 0.7, 17.5, 9999):        # only a strip of the first one can be seen beside the booster
        right, down, _ = world.to_screen(x, 0.0, z)
        world.units.append({"x": x, "z": z, "slot": slot, "level": 1})
        bot.match.units.append(dataclasses.replace(one, slot=slot, fx=right / world.w, fy=down / world.h, needs=needs))
        bot._slot(slot).capped = True                    # and nothing but the levels of that one is left to buy
    play(app, monkeypatch, world, 60, lambda: world.money < 800)
    assert fine(world) and [unit["level"] for unit in world.units] == [4, 1], (world.units, world.said)


# ---- from one night to the next
class Night(PhoneMap):
    """With all there is between two nights, from real pictures: the page for picking one, the votes, and the end screen. A match is
    over after so many seconds."""
    LONG = 40

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.stages = []
        self.go("choose")

    def go(self, stage):
        self.stages.append(stage)
        self.stage, self.since, self.level, self.night, self.leaves = stage, self.now, "Easy", None, None
        if stage == "match":
            self.units, self.enemies, self.money, self.speed, self.holding, self.selected = [], [], 1500, "1x", None, None

    def _step(self, dt):
        there = self.now - self.since
        self.born = max(self.born, self.since + 6)                                # so nobody comes before the first wave
        super()._step(dt)
        self.wave = 0 if there < 8 else 1 + int(there - 8) // 15
        if self.leaves and self.now > self.leaves[0]:
            self.go(self.leaves[1])
        elif self.stage == "votes" and there > 4:
            self.go("match")
        elif self.stage == "match" and there > self.LONG:
            self.go("end")

    def frame(self):
        if self.stage == "match":
            return super().frame()
        if self.stage != "choose":
            return cv2.resize(phone.shot({"votes": "votes_game1", "end": "end_lost"}[self.stage]), (self.w, self.h))
        img, other = (phone.shot(name) for name in (("choose_vote", "choose") if self.night else ("choose", "choose_vote")))
        if self.level != ("Nightmare" if self.night else "Easy"):
            img[484:516, 990:1172] = other[484:516, 990:1172]
        return img

    def on_tap(self, x, y):
        hit = lambda at, wide, high: abs(x - at[0]) <= wide / 2 and abs(y - at[1]) <= high / 2
        if self.stage == "match":
            super().on_tap(x, y)
        elif self.stage == "choose" and hit((1003, 500), 30, 34) and self.level == "Easy":
            self.level = "Nightmare"
        elif self.stage == "choose" and hit((1082, 281), 178, 24):
            self.night = 1
        elif self.stage == "choose" and hit((1082, 547), 122, 46) and self.night:
            self.leaves = self.leaves or (self.now + 1, "votes")
        elif self.stage == "end" and hit((672, 614), 166, 36):
            self.leaves = self.leaves or (self.now + 2, "choose")
        elif self.now - self.since > 0.6:               # else the two touches for a unit were on their way when the screen changed
            self.wrong.append((self.stage, x, y))


class Announced(PhoneMap):
    """The game announces its next event in a box of Roblox's, over everything, until its X is tapped."""
    there, on_it = True, 0

    def frame(self):
        img = super().frame()
        if self.there:
            img, self.x, self.place = phone.event(img, self.point)
        return img

    def on_tap(self, x, y):
        x0, y0, x1, y1 = self.place
        if self.there and abs(x - self.x[0]) < 18 * self.point and abs(y - self.x[1]) < 18 * self.point:
            self.there = False
        elif self.there and x0 <= x < x1 and y0 <= y < y1:
            self.on_it += 1
        else:
            super().on_tap(x, y)


def test_a_pop_up_of_robloxs_in_front_of_the_match(app, monkeypatch):
    world = play(app, monkeypatch, Announced([NIGHT_1], money=1500, income=60), 30)
    assert fine(world) and not world.there and not world.on_it and len(world.units) >= 3, (world.on_it, world.units, world.said)


class Cut(Night):
    """The connection is lost in the middle of the night. Reconnect leads to another server, and there to the page for picking one."""
    gone, pressed = False, False
    BOX, RIGHT, HALF = {"number": 277}, 93, 87           # and where its button is, from the middle, in points

    def frame(self):
        self.gone = self.gone or not self.pressed and self.stage == "match" and self.now - self.since > 20
        return shapes.error(super().frame(), size=self.point, **self.BOX) if self.gone else super().frame()

    def on_tap(self, x, y):
        if not self.gone:
            super().on_tap(x, y)
        elif abs(x - self.w / 2 - self.RIGHT * self.point) < self.HALF * self.point and abs(y - self.h / 2 - 87 * self.point) < 16 * self.point:
            self.gone, self.pressed = False, True
            self.go("choose")
        else:
            self.wrong.append(("beside the button", x, y))


def test_goes_on_after_the_connection_was_lost(app, monkeypatch):
    world, night = Cut([NIGHT_1], income=60), {"game": 1, "night": 1, "level": "Nightmare"}
    play(app, monkeypatch, world, 100, lambda: world.stages.count("match") == 2 and world.units, night=night)
    assert fine(world) and world.stages == ["choose", "votes", "match"] * 2 and world.units, (world.stages, world.wrong, world.said)


class NoServer(Cut):
    """Roblox couldn't move the account to the game's next server. Its box has nothing but an OK."""
    BOX, RIGHT, HALF = {"number": 769, "words": "(Error Code: #)", "base": 267}, 0, 170


def test_leaves_the_ok_alone_when_the_next_server_did_not_answer(app, monkeypatch):
    """You have to join the game again, and it says so."""
    world, night = NoServer([NIGHT_1], income=60), {"game": 1, "night": 1, "level": "Nightmare"}
    play(app, monkeypatch, world, 60, night=night)
    assert world.gone and not world.pressed and not world.wrong, (world.stages, world.wrong, world.said)
    assert "(error 769). That's no ban, just join again" in world.said[-1][1], world.said


def test_from_the_night_page_to_play_again(app, monkeypatch):
    world, night = Night([NIGHT_1], income=60), {"game": 1, "night": 1, "level": "Nightmare"}
    play(app, monkeypatch, world, 150, lambda: world.stages.count("match") == 2 and world.units, night=night)
    said = [text for _, text in world.said]
    assert fine(world) and world.stages == ["choose", "votes", "match", "end", "choose", "votes", "match"], (world.stages, world.wrong, world.said)
    assert said.count("playing Game 1, Night 1, Nightmare") == 2 and [text for text in said if text.startswith("lost, playing again (0 won, 1 lost)")], said
    assert world.units and world.bot.stats["placed"] > 3


class SlowPage(Night):
    """For so many seconds that page has nothing but its title, and maybe the numbers of the games, but not the lines round them. Until then
    nothing there does anything."""
    LATE, NUMBERS = 0, False

    def on(self):
        return self.stage == "choose" and self.now - self.since < self.LATE

    def frame(self):
        img = super().frame()
        if self.on():
            whole, img = img, np.zeros_like(img)
            img[190:235, 550:1004] = whole[190:235, 550:1004]
            for x in (698, 776) if self.NUMBERS else ():
                img[266:328, x:x + 72] = 7
                img[280:322, x + 15:x + 60] = whole[280:322, x + 15:x + 60].max(axis=2, keepdims=True)
        return img

    def on_tap(self, x, y):
        if self.on():
            self.wrong.append(("too early", x, y))
        else:
            super().on_tap(x, y)


@pytest.mark.parametrize("late, numbers, says", [(10, False, None), (45, False, "can't read this page"), (10, True, None), (45, True, "Close Roblox")])
def test_picks_the_night_as_soon_as_a_slow_phone_shows_the_whole_page(app, monkeypatch, late, numbers, says):
    """It said after eight seconds that it can't read that page, and looked at it again five minutes later. A Galaxy A15 with little memory
    left drew no lines round anything, and no unit in hand. After Roblox had been closed and opened again all of that was there."""
    world = SlowPage([NIGHT_1], money=600)
    world.LATE, world.NUMBERS = late, numbers
    play(app, monkeypatch, world, late + 20, lambda: world.stage != "choose", night={"game": 1, "night": 1, "level": "Nightmare"})
    said = [text for _, text in world.said if "can't read this page" in text or "Close Roblox" in text]
    assert world.stage != "choose" and not world.wrong, (world.now - world.since, world.wrong, world.said)
    assert len(said) == (says is not None) and all(says in text for text in said), world.said


class Beside(Night):
    """A small window of another app lies in front of the game as long as `on` says so."""
    at = None

    def frame(self):
        img = super().frame().copy()
        self.bridge.above = [self.at] if self.on() else []
        if self.on():
            x0, y0, x1, y1 = self.at
            img[y0:y1, x0:x1] = cv2.resize(phone.shot("full"), (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
        return img


class OverTheNights(Beside):
    def on(self):
        return self.stage == "choose" and self.now - self.since < 20


@pytest.mark.parametrize("at", [(936, 252, 1358, 446), (1100, 440, 1522, 634), (560, 180, 982, 374), (0, 252, 422, 446)],
                         ids=["over the nights", "over VOTE", "over the games and the title", "beside it all"])
def test_picks_the_night_soon_after_a_window_in_front_of_that_page_is_gone(app, monkeypatch, at):
    """It took that for a page that it can't read, and tried again five minutes later. The window was gone after twenty seconds."""
    world = OverTheNights([NIGHT_1], money=600)
    world.at = at
    play(app, monkeypatch, world, 60, lambda: world.stage != "choose", night={"game": 1, "night": 1, "level": "Nightmare"})
    assert world.stage != "choose" and not world.wrong, (world.now - world.since, world.wrong, world.said)


class BesideThem(Beside):
    """A video plays in a small window beside the nights, for as long as you are away. Nightmare isn't unlocked, so the arrows go round without it."""
    at, colours, taps = (1180, 150, 1480, 320), {"Easy": (79, 255, 66), "Medium": (57, 255, 252), "Hard": (45, 41, 255)}, 0

    def on(self):
        return True

    def frame(self):
        img = super().frame()
        if self.stage == "choose" and self.level != "Easy":
            part = img[484:516, 990:1172]
            green = part[..., 1] > part[..., 2] + 40.0
            part[green] = (part[green][:, 1:2] / 255 * self.colours[self.level]).astype(np.uint8)
        return img

    def on_tap(self, x, y):
        way = 0 if self.stage != "choose" or abs(y - 500) > 17 else 1 if abs(x - 1161) < 15 else -1 if abs(x - 1003) < 15 else 0
        if way:
            levels = list(self.colours)
            self.level, self.taps = levels[(levels.index(self.level) + way) % 3], self.taps + 1
        else:
            super().on_tap(x, y)


def test_a_window_beside_the_nights_is_not_why_it_cannot_pick_one(app, monkeypatch):
    """It took that for the reason, and tapped the arrows all night long."""
    world = BesideThem([NIGHT_1])
    play(app, monkeypatch, world, 150, night={"game": 1, "night": 1, "level": "Nightmare"})
    assert 0 < world.taps <= 16 and any("Nightmare can't be picked" in text for _, text in world.said), (world.taps, world.wrong, world.said)


class OverYes(Beside):
    """That window stays over YES. After eleven seconds the game goes on without an answer."""
    at = (500, 500, 922, 694)

    def on(self):
        return self.stage == "end"

    def _step(self, dt):
        super()._step(dt)
        if self.stage == "end" and self.now - self.since > 11:
            self.go("choose")


@pytest.mark.parametrize("at", [(500, 500, 922, 694), (500, 570, 922, 700), (300, 500, 640, 694), (680, 480, 1100, 700)],
                         ids=["over the question above it as well", "over YES only", "over the left half of YES", "over the right end of it"])
def test_counts_a_night_whose_yes_it_cannot_tap(app, monkeypatch, at):
    """The end screen without its YES was a question of Roblox's, and the night was neither won nor lost."""
    world = OverYes([NIGHT_1], money=600, income=50)
    world.at = at
    play(app, monkeypatch, world, 120, lambda: world.stages.count("choose") > 1 and world.now - world.since > 2, night={"game": 1, "night": 1, "level": "Nightmare"})
    asked = [text for _, text in world.said if "asks something" in text]
    assert "end" in world.stages and not world.wrong and not asked, (world.stages, world.wrong, asked)
    assert (world.bot.stats["wins"], world.bot.stats["losses"]) == (0, 1), world.said
    waits = [text for _, text in world.said if "Play Again" in text]
    assert waits == ["another app is in front of Play Again, so it waits until that is gone"], waits            # nobody has to press it


# ---- what a report says when it doesn't work on somebody's phone
@pytest.mark.parametrize("broken, why", [("bar", "there was none in hand after the tap on its slot"), ("confirm", "it didn't see Confirm"),
                                         ("red", "most of it was red")])
def test_a_report_says_why_no_unit_was_placed(app, monkeypatch, broken, why):
    world, real = PhoneMap([NIGHT_1], money=1500), app.bot.in_hand
    if broken == "bar":
        monkeypatch.setattr(world, "_take", lambda *at: None)
    elif broken == "confirm":
        monkeypatch.setattr(app.touch, "confirm_button", lambda img: None)
    else:
        monkeypatch.setattr(app.bot, "in_hand", lambda *all: ("red" if real(*all)[0] else None, real(*all)[1]))
    play(app, monkeypatch, world, 40)
    story = world.bot.story()[0]
    assert not world.units and world.bot.match.tried is not None and re.search(rf"slot \d wasn't placed \d+ times: {why}", story), story
    assert re.search(r"slot \d at 0\.\d\d 0\.\d\d", " ".join(what for _, what in world.runner.hands.diary))


def test_the_log_says_that_a_swipe_did_nothing(app, monkeypatch):
    world = PhoneMap([BACK], money=1500, income=60, far=0.0)
    play(app, monkeypatch, world, 150, until=lambda: world.bot.match and world.bot.match.stuck)
    assert "a swipe didn't turn the camera, so it stays as it is" in [text for _, text in world.said]
    assert "but a swipe didn't turn it" in world.bot.story()[0] and "a swipe by" in " ".join(what for _, what in world.runner.hands.diary)


def test_a_phone_that_gives_no_pictures_is_reported(app, monkeypatch):
    world, wrong = PhoneMap([NIGHT_1], money=0), []
    play(app, monkeypatch, world, 5)
    world.runner.wrong = lambda what, *more: wrong.append(what)
    monkeypatch.setattr(world.bridge, "picture", lambda: world.advance(0.4))
    play(app, monkeypatch, world, 50)
    assert not wrong
    play(app, monkeypatch, world, 60)
    assert wrong == ["Android gives no pictures of the game"]


class InAnotherLanguage(Night):
    """The title of the page for picking a night is one it doesn't know."""
    def frame(self):
        img = super().frame()
        if self.stage == "choose":
            img = img.copy()
            img[190:242, 620:940] = img[190:242, 620:940][:, ::-1].copy()
        return img


def test_picks_the_night_in_a_game_in_another_language(app, monkeypatch):
    world, night = InAnotherLanguage([NIGHT_1]), {"game": 1, "night": 1, "level": "Nightmare"}
    play(app, monkeypatch, world, 12, lambda: "votes" in world.stages, night=night)
    assert world.stages == ["choose", "votes"] and fine(world), (world.wrong, world.said)
