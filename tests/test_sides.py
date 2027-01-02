"""Enemies that come from several sides. Played on the small 3D map in practice.py, with a camera that turns like the real one."""
import math
import re
import sys
import time
from collections import Counter, deque
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import bot as B, camera, vision  # noqa: E402
from practice import Practice, at  # noqa: E402
from test_bot import FakeHands, FakeWin, turn  # noqa: E402

FRONT, BACK, RIGHT = [at(-45, 45), at(-15, 20), at(40, 24)], [at(140, 42), at(185, 18), at(225, 40)], [at(80, 42), at(105, 18), at(140, 40)]


def play(monkeypatch, world, seconds, until=lambda: False, **settings):
    """Plays that long on this map, or until something is reached. A look and a step take as long as they really do."""
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", world.advance)
    monkeypatch.setattr(B.time, "monotonic", lambda: world.now)
    monkeypatch.setattr(B, "classify", lambda img, T, games=(): ("match", {"speed": ("1.5x", None)}))
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): world.card())
    said = world.said = getattr(world, "said", [])
    bot = B.Bot(FakeWin(), {"slots": ["1", "2"], "maps": [], **settings}, lambda who, text: said.append((round(world.now, 1), text)))
    bot.money.read, bot.waves.read = lambda img: world.purse(), lambda img: (world.wave, world.waves)
    bot.prices.read = lambda img: dict(world.PRICES)
    asked = []

    def boosters(img):
        asked.append(world.now)
        return {slot: slot in world.BOOSTERS if world.now - asked[0] >= world.pictures else None for slot in world.PRICES}
    bot.prices.boosters = boosters
    bot.others = lambda: getattr(world, "others", ())
    bot.server = getattr(world, "server", "")
    world.bot, world.hands = bot, FakeHands(world)
    return go_on(world, seconds - world.now, until)


def you_turn(world, by=0, tilt=0):
    """You turn the camera with the mouse, while the window of that match is in front. By 0 degrees: you only click somewhere."""
    world.yaw += by
    world.down += math.radians(tilt)
    world.bot.touched_by_you(time.monotonic())


def go_on(world, seconds, until=lambda: False, look=0.2):
    end = world.now + seconds
    while world.now < end and not until():
        world.advance(look)
        world.bot.observe()
        turn(world.bot, world.hands, world.now)
    return world


def turned(world):
    return [k for what, k in world.hands.events if what == "key" and k in ("LEFT", "RIGHT")]


SLIPS = {"exact": 0.0, "as in the real game": -0.04, "on a slow computer": [0.09, -0.08, 0.05, -0.1, 0.1, -0.03, 0.07, -0.09] * 20}


@pytest.mark.parametrize("slip", SLIPS.values(), ids=SLIPS)
@pytest.mark.parametrize("other", [BACK, RIGHT], ids=["behind you", "on your right"])
def test_puts_units_on_the_other_side_when_the_base_loses_health(monkeypatch, other, slip):
    world = play(monkeypatch, Practice([FRONT, other], money=900, income=40, slip=slip), 90)
    assert world.covered(0) and world.covered(1), world.said
    assert world.lives > 75 and world.lost_at[-1] < 60, (world.lives, world.lost_at, world.said)


@pytest.mark.parametrize("down, back", [(18, 19), (30, 13)], ids=["flat", "steep"])
def test_does_so_however_the_camera_stands(monkeypatch, down, back):
    """The game picks that anew for every match: how far it looks down, and how far it is behind you."""
    world = play(monkeypatch, Practice([FRONT, RIGHT], money=900, income=40, down=down, back=back), 75)
    assert world.covered(0) and world.covered(1) and world.lives > 75, (world.lives, world.lost_at, world.said)


# a corner like in Game 1, Night 1, and the one on the snow of Christmas
CORNERS = {"carpet": ([(30, 50), (-13, 25), (-36, 52)], dict(drawn=(14, 10, 30), on=(30, 21, 17))),
           "snow": ([(32, 54), (32, 16), (10, 16), (10, 39), (48, 39), (48, -1)], dict(drawn=(29, 23, 158)))}


@pytest.mark.parametrize("size", [(801, 599), (1280, 720)], ids=["small", "medium"])
@pytest.mark.parametrize("floor", CORNERS)
@pytest.mark.parametrize("down, back", [(18, 16), (21, 16), (27, 16), (30, 16)], ids=lambda v: str(v))
def test_sees_the_path_however_the_camera_stands(monkeypatch, down, back, floor, size):
    """It always took the usual 24 degrees. At 18 or 30 the path was twice as wide further away, or half, and it didn't find it."""
    monkeypatch.setattr(B, "MAPS", ())                   # it knows the one with the carpet, and then it doesn't have to look for the path
    path, look = CORNERS[floor]
    world = Practice([path], money=600, reach=12, begins=14, down=down, back=back, size=size, **look)
    play(monkeypatch, world, 0)
    world.bot.christmas = floor == "snow"
    go_on(world, 10)
    side = world.bot.match.side
    assert side.middle and abs(world.bot.match.eye.down - down) <= 1, (side.middle, world.bot.match.eye, world.said)
    off = [min(math.dist((x * B.CELL, z * B.CELL - world.bot.match.eye.behind), world.along(world.paths[0], s))
               for s in np.arange(0, world.length(world.paths[0]), 0.5)) for x, z in side.drawn]
    assert np.median(off) < 2 and not turned(world), (off, world.said)
    go_on(world, 12, lambda: world.units)
    assert world.away(world.units[0]) < 9, (world.away(world.units[0]), world.said)


# where it is on real pictures of Game 1, Night 1. How far the camera looks down is different on each
REAL = {"frames/match_5f0708.png": [(0.31, 0.34), (0.35, 0.40), (0.53, 0.34)], "screens/match_night_1x.jpg": [(0.31, 0.34), (0.35, 0.40), (0.53, 0.34)],
        "screens/match_night_15x.jpg": [(0.17, 0.39), (0.26, 0.46), (0.42, 0.40)]}


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (960, 540)], ids=str)
@pytest.mark.parametrize("name", REAL, ids=lambda n: n.split("/")[1])
def test_a_few_looks_are_enough_for_a_real_path(name, size):
    """On one of these it can't be made out from exactly where the camera is, because of the enemies on it, but from a little lower or
    higher. And one look that sees nothing doesn't prove that there isn't any."""
    img = cv2.resize(cv2.imread(str(ROOT / "tests" / name)), size, interpolation=cv2.INTER_AREA)
    bot = B.Bot(None, {"slots": ["1"], "maps": []}, lambda *a: None)
    bot.match = B.Match(0.0)

    def look(img, times):
        for _ in range(times):
            bot.looks += 1
            bot._see_tilt(img)
            bot._see_path(img)
        return bot.match.side
    for more in range(3):                              # whichever of them comes last
        side, eye = look(img, 3 if not more else 1), bot.match.eye
        assert side.middle, (more, eye)
        for place in REAL[name]:
            assert min(math.dist((x * B.CELL, z * B.CELL), eye.ground(*place, img.shape)) for x, z in side.drawn) < 5, (more, place, eye)
    black = np.zeros_like(img)
    assert look(black, 2).middle and side.drawn
    assert not look(black, 1).middle and not side.drawn, "it was only there while the camera was somewhere else"


@pytest.mark.parametrize("floor", CORNERS)
def test_looks_at_the_floor_once_a_second(monkeypatch, floor):
    """That takes as long as all the rest of a look, and it goes on until the first unit is down: in a window that isn't chosen to play,
    for ever. Only the first looks come one after the other, from all three angles, so that it knows the path right away."""
    path, look = CORNERS[floor]
    world, looks = Practice([path], begins=60, down=21, **look), {"path": [], "tilt": []}
    for name in "carpet", "drawn_path":
        real = getattr(B, name)
        monkeypatch.setattr(B, name, lambda img, eye, real=real: looks["path"].append((world.now, eye.down)) or real(img, eye))
    upright = camera.upright
    monkeypatch.setattr(camera, "upright", lambda img: looks["tilt"].append(world.now) or upright(img))
    play(monkeypatch, world, 0)
    bot, world.bot.christmas = world.bot, floor == "snow"
    monkeypatch.setattr(bot, "wants_hands", lambda now: False)                             # you haven't chosen it
    for turned_at in 0, 25:
        begun = world.now
        go_on(world, 1.5)
        first = [down - bot.match.eye.down for when, down in looks["path"] if when >= begun][-3:]
        assert bot.match.side.middle and sorted(first) == [-1, 0, 1], (bot.match.side, looks)
        go_on(world, 23.5)
        assert 20 < len(looks["path"]) <= 30 and 5 <= len(looks["tilt"]) <= 12, (len(looks["path"]), looks["tilt"])
        bot._turn(world.hands, 10, world.now)
        for seen in looks.values():
            seen.clear()
    bot.match.to_sell = []                                                                 # and not while it sells everything
    go_on(world, 3)
    assert not looks["path"] and not looks["tilt"], looks


# ---- where the units stand
NIGHT_1 = [(-3, 53), (19, 34), (-11, 16), (-30, 37)]     # Game 1, Night 1 from above, as far as one can see it
SMALL = (801, 599)                                       # Roblox's window when nobody has changed it
WINDOWS = pytest.mark.parametrize("size", [SMALL, (1280, 720), (1920, 1009)], ids=["small", "medium", "large"])


@WINDOWS
@pytest.mark.parametrize("reach", [10, 15])
def test_every_unit_reaches_the_path(monkeypatch, size, reach):
    """At level 1 most units reach 9 to 15 studs."""
    world = play(monkeypatch, Practice([NIGHT_1], money=1000, income=40, reach=reach, size=size), 60)
    away = [round(world.away(u), 1) for u in world.units]
    assert len(away) >= 4 and max(away) < reach + 0.2 and world.lives > 90, (away, world.lives, world.said)


@pytest.mark.parametrize("size", [SMALL, (1280, 720)], ids=["small", "medium"])
@pytest.mark.parametrize("houses", [[(6, 47, 13)], [(-3, 40, 6), (10, 52, 7), (22, 44, 6), (8, 30, 5)]], ids=["one big one", "four"])
def test_finds_room_between_houses(monkeypatch, size, houses):
    """They stand where units would reach the most of the path."""
    world = play(monkeypatch, Practice([NIGHT_1], money=1000, income=40, reach=15, size=size, blocked=houses), 60)
    away = [round(world.away(u), 1) for u in world.units]
    assert len(away) >= 4 and max(away) < 15 and world.lives > 90, (away, world.lives, world.said)


@WINDOWS
def test_an_open_chat_only_costs_the_first_click(monkeypatch, size):
    """It swallows what is clicked on it, and then the keys as well until something else is clicked."""
    chat = 475 if size[0] > 1000 else 320, 333 if size[0] > 1000 else 240
    world = play(monkeypatch, Practice([NIGHT_1], money=1000, income=40, reach=15, size=size, chat=chat), 60)
    into = [c for what, c in world.hands.events if what == "click" and c[0] < chat[0] and c[1] < chat[1]]
    away = [round(world.away(u), 1) for u in world.units]
    assert len(into) <= 1 and not world.typed, (into, world.typed, world.said)
    assert len(away) >= 4 and max(away) < 15 and world.lives > 90, (away, world.lives, world.said)


def test_looks_only_ahead_while_the_base_loses_nothing(monkeypatch):
    world = play(monkeypatch, Practice([FRONT], money=900, income=40), 90)
    assert world.lives == 100 and turned(world) == []


def test_does_not_look_for_room_elsewhere_while_nobody_gets_through(monkeypatch):
    """More units would only stand around there. Two testers saw the camera go all the way round in nights that were won with all of
    the health."""
    world = Practice([FRONT], money=900, income=300, caps=(20, 20))
    play(monkeypatch, world, 60, until=lambda: len(world.units) >= 5)
    world.blocked, world.money = [(0, 0, 300)], 20000  # from now on nothing fits anywhere, and all the upgrades are paid soon
    go_on(world, 40)
    assert world.lives == 100 and not turned(world), (world.lives, world.said)
    world.lives -= 3
    go_on(world, 40)
    assert turned(world), world.said


PARTY = [at(-12, 62), at(28, 56), at(33, 34), at(-20, 20), at(-62, 26)]          # to the right, back past you and out on the left
FAR = [at(5, 65), at(-4, 45), at(14, 35), at(0, 20), at(50, 22)]                            # from far away nearer and nearer


@pytest.mark.parametrize("look", [0.2, 1.0], ids=["one window", "four windows"])
def test_units_go_where_the_enemies_have_yet_to_come_by(monkeypatch, look):
    """At first it knows no more of the path than the entrance, and those who are past that are through if all units stand there."""
    world = play(monkeypatch, Practice([PARTY], money=900, income=20, tough=9), 0)
    go_on(world, 45, look=look)
    assert len(world.units) >= 4 and sum(world.reaches(u, 0, 0.5) >= 12 for u in world.units) >= 2, (world.units, world.said)
    assert world.lives >= 97 and not turned(world), (world.lives, world.said)


@pytest.mark.parametrize("look", [0.2, 1.0], ids=["one window", "four windows"])
def test_looks_round_only_once_when_they_are_too_strong(monkeypatch, look):
    """More units help against them, and turning the camera takes the time for that. Two testers lost nights that way."""
    world = play(monkeypatch, Practice([PARTY], money=900, income=20, strong=False, caps=(20, 20)), 0)
    go_on(world, 80, look=look)
    assert world.lives < 70 and str(world.said).count("looks at the other sides") == 1, world.said
    assert len(turned(world)) <= camera.SIDES + 2, turned(world)           # it comes back in between, and that can be a bit off


@pytest.mark.parametrize("look", [0.2, 1.0], ids=["one window", "four windows"])
def test_looks_round_although_some_disappear_near_the_exit(monkeypatch, look):
    """Those can just as well be beaten there, while others get through behind."""
    world = play(monkeypatch, Practice([FAR, BACK], money=900, income=20, tough=1.0), 0)
    go_on(world, 75, look=look)
    assert turned(world) and world.covered(1) and world.lives > 80, (world.lives, world.said)


def test_does_not_look_round_again_when_nobody_came_from_there_before(monkeypatch):
    """It plays the same night over and over."""
    def loses(world, last=None):
        play(monkeypatch, world, 0)
        world.bot.last = last
        for _ in range(10):                            # the base loses health, and nobody can be seen who did that
            go_on(world, 5)
            world.lives -= 3
        return world
    first = loses(Practice([FRONT], money=900, income=40))
    assert len(turned(first)) >= camera.SIDES - 1 and "saw nobody there" in str(first.said)
    again = loses(Practice([FRONT], money=900, income=40), first.bot.match)
    assert not turned(again), again.said
    first.bot.match.night = {"game": 1, "night": 5, "level": "Easy"}                     # there it can be different
    other = loses(Practice([FRONT], money=900, income=40), first.bot.match)
    assert turned(other)


def test_a_single_enemy_that_got_through_is_no_reason_to_look_round(monkeypatch):
    """The first ones may have walked past before the first unit stood there."""
    world = Practice([FRONT], money=900, income=40)
    play(monkeypatch, world, 20)
    world.lives -= 3
    world.advance(1)
    go_on(world, 30)
    assert turned(world) == []


def test_units_that_are_too_weak_are_not_left_alone_for_long(monkeypatch):
    """Nobody comes from anywhere else, so looking round doesn't help. It does so less and less, and upgrades meanwhile."""
    world = play(monkeypatch, Practice([FRONT], money=900, income=90, strong=False), 200)
    assert 5 <= len(turned(world)) <= 12
    assert world.yaw % 360 == pytest.approx(0, abs=6) or world.yaw % 360 > 354
    assert len(world.units) >= 9 and sum(u["level"] for u in world.units) > 2 * len(world.units), world.units


@pytest.mark.parametrize("slip", SLIPS.values(), ids=SLIPS)
def test_upgrades_the_units_on_every_side(monkeypatch, slip):
    """It comes back a few degrees off. Then every unit is somewhere else in the picture."""
    maxed = lambda: sum(u["level"] for u in world.units) >= 13 * 4 - 4         # one can stand in front of another one
    world = Practice([FRONT, BACK], money=900, income=250, slip=slip)
    play(monkeypatch, world, 240, until=maxed)
    assert maxed(), (world.units, world.said)
    assert world.covered(1)


@pytest.mark.parametrize("other", [BACK, RIGHT], ids=["behind you", "on your right"])
def test_does_not_go_back_and_forth_when_the_first_unit_there_is_dear(monkeypatch, other):
    """The cheap ones are at their limit, and it takes more than a minute to save up for the other one."""
    world = Practice([FRONT, other], money=900, income=15, caps=(3, 9))
    world.PRICES = {"1": 200, "2": 1400}
    play(monkeypatch, world, 200)
    assert len(turned(world)) <= 14, (turned(world), world.said)
    assert world.covered(1), world.said


# one way that goes by in front of you and on to other sides, so that the units in front of you hit everybody who is seen there
ROUND = {"on your right": [at(-45, 45), at(-15, 20), at(40, 24), at(80, 20), at(120, 24), at(150, 45)],
         "from behind": [at(215, 40), at(170, 20), at(120, 22), at(80, 20), at(40, 24), at(-15, 20), at(-45, 45)]}


@pytest.mark.parametrize("way", ROUND.values(), ids=ROUND)
def test_levels_do_not_wait_for_a_dear_unit_when_the_others_hit_the_same_enemies(monkeypatch, way):
    """The base lost health, and it saw them on another side as well. For more than a minute it bought nothing then but saved for the first unit there.
    But all of them come by the units that are down, so a level helps against them too."""
    world = Practice([way], money=900, income=20, caps=(3, 9), strong=False)
    world.PRICES = {"1": 200, "2": 1600}
    play(monkeypatch, world, 110)
    assert "enemies come from another side" in str(world.said), world.said
    bought = [when for when, text in world.said if text.startswith(("placed", "upgraded"))]
    assert max(b - a for a, b in zip(bought, [*bought[1:], world.now])) < 40, world.said       # a level is $300 to $700
    assert len(turned(world)) <= 12, (turned(world), world.said)            # it goes on looking round, because nobody is beaten here


def test_does_not_turn_there_only_to_wait_for_the_money(monkeypatch):
    world = Practice([ROUND["from behind"]], money=900, income=30, caps=(3, 9), strong=False)
    world.PRICES = {"1": 240, "2": 1000}             # so its levels are no cheap ones, which come before the next dear unit
    play(monkeypatch, world, 130)
    assert len(world.units) >= 6 and len(turned(world)) <= 8, (turned(world), world.said)


def test_waits_for_a_dear_unit_there_when_there_is_nothing_else_to_buy(monkeypatch):
    world = Practice([ROUND["on your right"]], money=900, income=20, caps=(3, 9), strong=False)
    world.PRICES = {"1": 200, "2": 1600}
    play(monkeypatch, world, 110, until=lambda: len(world.units) > 3, upgrade=False)
    assert len(world.units) == 4 and turned(world) == ["RIGHT"], (turned(world), world.units, world.said)


def test_goes_on_where_it_was_when_you_take_the_mouse_on_the_way_back(monkeypatch):
    """It has turned by then, but doesn't know yet how far it is off, and so where its units are now."""
    world = Practice([FRONT, BACK], money=900, income=40)
    play(monkeypatch, world, 60, until=lambda: world.covered(1))
    hands, bot, world.slip = world.hands, world.bot, iter([0.12] + [0.0] * 20)
    keys, press = [], hands.key

    def key(k, hold=0.05):
        if k in ("LEFT", "RIGHT"):
            keys.append(k)
            if len(keys) == 2:
                raise RuntimeError("your turn")
        press(k, hold)
    hands.key = key
    bot.frame = world.frame()
    with pytest.raises(RuntimeError):
        bot._face(hands, 0)
    hands.key = press
    for _ in range(6):
        world.advance(0.2)
        bot.observe()
        turn(bot, hands, world.now)
    for u, real in zip(bot.match.units, world.units):
        if u.side == bot.match.at:
            x, y, _ = world.to_screen(real["x"], 0, real["z"])
            assert abs(u.fx * 1280 - x) < 15 and abs(u.fy * 720 - y) < 15


@pytest.mark.parametrize("nth", [1, 2, 3, 4])
def test_goes_on_when_there_is_no_picture_right_after_a_turn(monkeypatch, nth):
    """The game can hang for a few seconds just then. That isn't a camera that can't be turned."""
    world = play(monkeypatch, Practice([FRONT, BACK], money=900, income=40, slip=SLIPS["on a slow computer"]), 0)
    key, frame, turns, hangs = world.hands.key, world.frame, [], [0.0]

    def turning(name, hold=0.05):
        key(name, hold)
        if name in ("LEFT", "RIGHT"):
            turns.append(name)
            hangs[0] = world.now + 2 if len(turns) == nth else hangs[0]
    world.hands.key, world.frame = turning, lambda: None if world.now < hangs[0] else frame()
    go_on(world, 150)
    m = world.bot.match
    assert len(turns) >= nth and not m.stuck and world.covered(0) and world.covered(1), (turns, world.said)
    assert world.lives > 60 and not any("failed" in text for _, text in world.said), (world.lives, world.said)


def test_does_not_look_for_the_way_back_once_the_match_is_over(monkeypatch):
    """Play Again is there for ten seconds only, and a round of looking takes almost half of them."""
    world = Practice([FRONT, BACK], money=900, income=40)
    play(monkeypatch, world, 90, until=lambda: world.covered(1))
    before, dark = len(turned(world)), np.zeros_like(world.frame())
    monkeypatch.setattr(B, "classify", lambda img, T, games=(): ("end", {}))
    monkeypatch.setattr(B.system, "grab", lambda win: dark)
    world.bot._face(world.hands, 0)
    assert len(turned(world)) == before + 1


def test_a_camera_that_does_not_turn_is_left_alone(monkeypatch):
    world = play(monkeypatch, Practice([FRONT, BACK], money=900, income=40, turns=False), 90)
    assert len(turned(world)) == 1 and len(world.units) >= 3


def test_only_looks_at_the_very_first_turn_whether_the_camera_turns(monkeypatch):
    """To compare the two pictures takes a fifth of a second, and it has your mouse meanwhile."""
    world, real, sides = Practice([FRONT, BACK], money=900, income=250), B.has_turned, []
    monkeypatch.setattr(B, "has_turned", lambda *a: sides.append(len(world.bot.match.sides)) or real(*a))
    play(monkeypatch, world, 120, until=lambda: len(turned(world)) > 2)
    assert len(turned(world)) > 2, world.said
    assert sides == [1], sides


def test_sells_the_units_on_every_side_at_the_end_of_endless(monkeypatch):
    world = Practice([FRONT, BACK], money=900, income=60, slip=-0.04)
    world.waves = None
    play(monkeypatch, world, 60, endless_slots=["1", "2"], endless_end=0)
    assert world.covered(0) and world.covered(1)
    world.bot.cfg["endless_end"] = 1
    before = world.now
    while world.units and world.now < before + 60:
        world.advance(0.2)
        world.bot.observe()
        turn(world.bot, world.hands, world.now)
    assert world.units == []


@pytest.mark.parametrize("sizes", [((801, 599), (1280, 720)), ((1280, 720), (801, 599))], ids=["larger", "smaller"])
def test_you_can_change_the_size_of_the_window_in_the_middle_of_a_match(monkeypatch, sizes):
    """How far one sees to the left and right depends on its shape, so every unit is somewhere else in the picture then."""
    world = play(monkeypatch, Practice([NIGHT_1], money=900, income=60, size=sizes[0], caps=(4, 3)), 30)
    before = sum(u["level"] for u in world.units)
    world.resize(sizes[1])
    said = len(world.said)
    go_on(world, 75)
    assert not any("can't open" in text for _, text in world.said[said:]), world.said[said:]
    assert len(world.units) == 7 and sum(u["level"] for u in world.units) >= before + 8, (before, world.units, world.said[said:])


def test_tells_what_it_knew_about_a_match(monkeypatch):
    """For the report of a lost night: every side with what walks and stands there, and a picture of those it has left."""
    world = Practice([FRONT, BACK], money=900, income=40, down=28)
    play(monkeypatch, world, 90, until=lambda: world.covered(1))
    text, pictures = world.bot.story()
    walked = [s for s, side in world.bot.match.sides.items() if side.walked]
    assert len(walked) >= 2 and all(f"side {s}: enemies" in text for s in walked)
    assert text.count("slot ") == len(world.bot.match.units) + 2 and "health" in text
    assert "slot 1: $200" in text and "slot 2: $800" in text and "money $924 after 0 s, " in text and world.bot.match.money > 0
    assert abs(float(re.search(r"\nthe camera looks down ([\d.]+) degrees\n", text)[1]) - 28) <= 1
    studs = [int(n) for n in re.findall(r"(\d+) studs from the path", text)]
    assert len(studs) == len(world.bot.match.units) and max(studs) <= 16, text
    assert "cards of units: none seen" in text
    world.bot.cards = True
    assert "cards of units: above the unit" in world.bot.story()[0]
    world.bot.aside = world.bot.misread = True
    assert "cards of units: at the side of the screen, one said MAX by mistake" in world.bot.story()[0]
    assert pictures and all(p.shape == (360, 640, 3) for p in pictures)


def test_the_next_match_looks_there_before_anybody_gets_through(monkeypatch):
    world = Practice([FRONT, BACK], money=900, income=40)
    play(monkeypatch, world, 70)
    first = 100 - world.lives
    again = Practice([FRONT, BACK], money=900, income=40)
    again.said = []
    play(monkeypatch, again, 0)
    again.bot.last = world.bot.match
    while again.now < 70:
        again.advance(0.2)
        again.bot.observe()
        turn(again.bot, again.hands, again.now)
    assert again.covered(1) and 100 - again.lives < first / 2, (first, 100 - again.lives, again.said)


@pytest.mark.parametrize("look", [0.2, 1.0], ids=["one window", "four windows"])
def test_a_side_where_nothing_can_stand_does_not_cost_the_nights(monkeypatch, look):
    """Enemies come from behind as well, but there is no room near their path. It stayed there with money for more units, and in the
    night after that it began there."""
    def night(last=None):
        world = Practice([FRONT, BACK], money=600, income=40, tough=9, blocked=[(*at(180, 45), 42)], caps=(8, 8), slip=-0.04)
        play(monkeypatch, world, 0)
        world.bot.last = last
        return world, [len(go_on(world, seconds, look=look).units) for seconds in (20, 40, 30)]
    first, down = night()
    assert "enemies come from another side" in str(first.said) and down[2] >= 6, (down, first.said)
    second, down = night(first.bot.match)
    assert down[0] >= 2 and down[1] >= 5 and down[2] >= 7, (down, second.said)


def test_a_side_with_few_places_is_not_given_up(monkeypatch):
    """The first places it tries there are all red. The other side gets units meanwhile, but it goes on looking."""
    world = Practice([FRONT, BACK], money=600, income=40, tough=9, blocked=[(*at(180, 45), 36), (*at(-15, 30), 18)], caps=(8, 8), slip=-0.04)
    play(monkeypatch, world, 0)
    go_on(world, 110, look=0.4)
    assert "enemies come from another side" in str(world.said) and world.covered(0) and world.covered(1), world.said


# ---------------------------------------------------------------- measuring how far the camera has turned

@pytest.mark.parametrize("angle", [0, 2, -4, 9, -15, 22, -30])
def test_measures_how_far_the_camera_has_turned(angle):
    world = Practice([FRONT])
    world.advance(12)
    before = camera.small(world.frame())
    world.yaw += angle
    world.advance(2)                                    # the enemies walk on meanwhile
    assert camera.Change(before, camera.small(world.frame())).angle == pytest.approx(angle, abs=1.0)


def _chat(img):
    """The same picture with the chat open, full of what others have written."""
    img[60:350, 10:480] //= 3
    for i in range(12):
        cv2.putText(img, f"[Player {i * 37}]: gg wp anyone {i}? {i * 7919}", (18, 82 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (240, 240, 240), 2)
    return img


@pytest.mark.parametrize("angle", [0, 5, -20, 72])
def test_an_open_chat_does_not_look_like_a_still_camera(angle):
    world = Practice([FRONT])
    world.advance(12)
    before = camera.small(_chat(world.frame()))
    world.yaw += angle
    change = camera.Change(before, camera.small(_chat(world.frame())))
    assert change.angle == (pytest.approx(angle, abs=1.0) if angle < 45 else None)


CORNER = (0, 0, 250, 175),                              # where the chat is, on a picture that is 640 wide


@pytest.mark.parametrize("angle", [0, 2, -4, 15, 72])
@pytest.mark.parametrize("chat", [False, True], ids=["no chat", "chat"])
def test_knows_whether_the_camera_stands_as_it_did(angle, chat):
    world, draw = Practice([FRONT]), _chat if chat else lambda img: img
    world.advance(12)
    before = camera.Sight(camera.small(draw(world.frame())), CORNER)
    world.yaw += angle
    world.advance(2)
    assert before.stays(camera.Sight(camera.small(draw(world.frame())), CORNER)) == (angle == 0)


def test_the_camera_stands_as_it_did_whatever_has_come_in_front_of_it():
    """Of all there was to compare on the last wave of a real night a quarter was left."""
    world = Practice([FRONT])
    before = camera.small(world.frame())
    after, chance = before.copy(), np.random.default_rng(5)
    for x, y in chance.integers((0, 0), (640, 360), (40, 2)):                  # units and enemies
        cv2.rectangle(after, (int(x) - 28, int(y) - 40), (int(x) + 28, int(y) + 40), [int(v) for v in chance.integers(0, 255, 3)], -1)
    first = camera.Sight(before)
    assert camera.Change(before, after).angle != 0 and first.stays(camera.Sight(after))
    assert not any(first.stays(camera.Sight(img)) for img in (np.full_like(before, 90), before[:300]))


def test_does_not_make_up_an_angle():
    world = Practice([FRONT])
    before = camera.small(world.frame())
    world.yaw = 150
    assert camera.Change(before, camera.small(world.frame())).angle is None
    assert camera.Change(before, np.full_like(before, 90)).angle is None


def test_finds_a_place_on_the_floor_again():
    world = Practice([FRONT])
    before = camera.small(world.frame())
    spots = [at(-30, 30), at(0, 12), at(20, 40), at(35, 22)]
    old = [world.to_screen(x, 0, z)[:2] for x, z in spots]
    world.yaw += 4
    after = camera.small(world.frame())
    for (x, z), (sx, sy) in zip(spots, old):
        nx, ny = camera.Change(before, after).place(sx / 1280, sy / 720)
        wx, wy, _ = world.to_screen(x, 0, z)
        assert abs(nx * 1280 - wx) < 9 and abs(ny * 720 - wy) < 9


# ---------------------------------------------------------------- the money can't be read

@pytest.mark.parametrize("hidden, times", [((-10, 10), 1), ((-10, 84), 6)], ids=["a tree", "something huge"])
def test_turns_the_camera_a_little_when_the_money_cannot_be_read(monkeypatch, hidden, times):
    """Something green right behind it. Without knowing the money it does nothing at all, and the night is lost in no time."""
    world = play(monkeypatch, Practice([FRONT, RIGHT], money=900, income=40, hidden=hidden), 100)
    assert world.covered(0) and world.covered(1) and world.lives > 50, (world.lives, world.said)
    assert turned(world)[:times] == ["RIGHT"] * times and sum("the money" in text for _, text in world.said) == 1


@pytest.mark.parametrize("hangs", [False, True], ids=["", "no picture right after it"])
def test_knows_where_its_units_are_after_that(monkeypatch, hangs):
    world = play(monkeypatch, Practice([FRONT], money=900, income=20, caps=(3, 0)), 40)
    assert len(world.units) == 3 and any(u["level"] < 4 for u in world.units)
    world.hidden, world.income = (-10, 10), 80
    frame = world.frame
    if hangs:
        world.frame = lambda: None if len(turned(world)) == 1 else frame()
        go_on(world, 60, lambda: turned(world))
        world.advance(2)
        world.frame = frame
    go_on(world, 60)
    assert [u["level"] for u in world.units] == [4, 4, 4] and len(turned(world)) == (3 if hangs else 1), (world.units, world.said)


def test_does_not_turn_on_and_on_when_it_cannot_be_read_anywhere(monkeypatch):
    world = play(monkeypatch, Practice([FRONT], money=900, income=40, hidden=(-180, 180)), 120)
    assert 3 <= len(turned(world)) <= 6 and len(set(turned(world))) == 1 and world.units == []
    assert world.bot.problem() == "can't read the money"


# ---- Christmas: the path is drawn on white ground, and nobody waits for you there
def first_unit(monkeypatch, world, look, christmas=True):
    """Plays until the first unit is down. Gives back how long the first enemies were out by then."""
    play(monkeypatch, world, 0)
    world.bot.christmas = christmas
    go_on(world, 40, lambda: world.units, look)
    return world.now - world.begins


LOOKS = pytest.mark.parametrize("look", [0.2, 0.5, 1.0], ids=["one window", "two windows", "four windows"])
RED, ORANGE, BLUE = (28, 24, 145), (12, 84, 170), (170, 120, 20)


@LOOKS
@pytest.mark.parametrize("colour", [RED, BLUE, None], ids=["red", "blue", "not drawn"])
def test_the_first_unit_is_down_soon_after_the_first_enemies(monkeypatch, look, colour):
    """Six of them at once can end a night, ten seconds after they came out. The camera must not turn away from them, however
    seldom it looks."""
    world = Practice([NIGHT_1], money=600, drawn=colour)
    late = first_unit(monkeypatch, world, look)
    assert late < (3 if colour else 5.5) * (1 + look / 2) and round(world.yaw / 5) % 72 == 0, (late, world.yaw, world.said)
    assert world.covered(0)


@LOOKS
@pytest.mark.parametrize("angle", [75, 150, -100])
def test_turns_to_the_path_before_anybody_walks_on_it(monkeypatch, look, angle):
    path = [at(angle - 45, 45), at(angle - 12, 22), at(angle + 30, 26), at(angle + 40, 50)]
    world = Practice([path], money=600, drawn=ORANGE)
    late = first_unit(monkeypatch, world, look)
    assert late < 3 * (1 + look / 2) and world.covered(0), (late, world.yaw, world.said)


NIGHT_3 = [(-4, 44), (2, 30), (18, 37), (28, 20), (46, 29), (46, 17), (28, 9), (9, -1), (0, 18), (-12, 11)]        # Game 1, Night 3


@LOOKS
@pytest.mark.parametrize("falls", [2.0, 4.0])
def test_stays_where_it_is_while_you_fall(monkeypatch, look, falls):
    """A match begins high above the map, and on a slow computer it takes a while to get down. There is no path to be seen until
    then, or it seems to be somewhere else. Six times it turned away from the best view, and hardly placed a unit after that."""
    world = Practice([NIGHT_3], money=600, drawn=BLUE, falls=falls, size=(958, 599))
    late = first_unit(monkeypatch, world, look)
    assert not turned(world) and late < 3 * (1 + look / 2), (late, world.yaw, world.said)


@pytest.mark.parametrize("walked", [0, 1], ids=["left", "right"])
def test_goes_by_the_enemies_when_two_paths_are_drawn(monkeypatch, walked):
    """They only walk on one of them at first."""
    world = Practice([[at(-40, 55), at(-32, 32), at(-65, 26)], [at(40, 55), at(32, 32), at(65, 26)]], money=600, drawn=BLUE)
    world.paths = world.paths[walked:walked + 1]
    late = first_unit(monkeypatch, world, 0.2)
    assert late < 3 and world.away(world.units[0]) < 15, (late, world.away(world.units[0]), world.said)


# ---- the other nights: a carpet on a dark floor, and lamps and screens that flicker beside it
CARPET, LAMP = [(30, 62), (-13, 37), (-36, 64)], (17, 12)                # Game 1, Night 1, as far as one can see it from the start
FLOOR, DARK_RED, DARK_GREEN = (30, 21, 17), (14, 10, 30), (16, 40, 12)
FLOORS = {"red": dict(drawn=DARK_RED, on=FLOOR), "green": dict(drawn=DARK_GREEN, on=FLOOR), "nothing drawn": {},
          "chequered": dict(drawn=(24, 17, 15), on=(20, 15, 14), squares=(150, 120, 125))}


@LOOKS
@pytest.mark.parametrize("floor", FLOORS.values(), ids=FLOORS)
def test_the_first_unit_stands_at_the_path_and_not_at_a_lamp(monkeypatch, look, floor):
    """It went by what moves, before any enemy was out. Two testers saw their first units far away from the path."""
    world = Practice([CARPET], money=600, reach=12, lamp=LAMP, begins=14, **floor)
    late = first_unit(monkeypatch, world, look, christmas=False)
    assert world.reaches(world.units[0], 0) >= 18 and late < 5 * (1 + look / 2), (late, world.away(world.units[0]), world.units, world.said)
    assert not turned(world), world.said


@LOOKS
def test_does_not_turn_away_while_they_are_still_on_their_way(monkeypatch, look):
    """On the other maps the camera looks at the path from the start, but the first enemies can take ten seconds to get there."""
    world = Practice([[at(-150, 62), at(-75, 34), at(0, 30), at(40, 45)]], money=600, lamp=LAMP)
    late = first_unit(monkeypatch, world, look, christmas=False)
    assert not turned(world) and late < 16 and world.covered(0), (late, world.said)


@LOOKS
def test_turns_to_them_when_they_never_come_by(monkeypatch, look):
    world = Practice([[at(120, 55), at(180, 25), at(-120, 50)]], money=600, lamp=LAMP)
    late = first_unit(monkeypatch, world, look, christmas=False)
    assert turned(world) and late < 26 * (1 + look / 2) and world.covered(0), (late, world.said)


def test_waits_where_it_sees_the_path(monkeypatch):
    """The first enemies can come from behind you. It takes them a while to get to where the path is in sight."""
    world = Practice([[at(-140, 45), at(-62, 26), at(0, 30), at(40, 45)]], money=600, drawn=RED)
    late = first_unit(monkeypatch, world, 0.2)
    assert not turned(world) and late < 9 and world.covered(0), (late, world.yaw, world.said)


# ---- nothing stays unspent
SIDEWAYS = [(-32, 54), (-32, 16), (-10, 16), (-10, 39), (-48, 39), (-48, -1), (-32, -1), (-32, -10)]    # Christmas, Game 1, Night 1,
#                                         as far as the lines on its floor show it: all of it is on one side of you


def _all_of_it(world):
    """Every unit there can be is down, known to the bot, and at its highest level."""
    known = len(world.bot.match.units) if world.bot.match else 0
    return (len(world.units) == sum(world.cap.values()) == known and all(u["level"] == 4 for u in world.units)
            or (Counter(u["slot"] for u in world.units), sorted(u["level"] for u in world.units), known, round(world.money), world.said))


@pytest.mark.parametrize("yaw", [-120, -75, -30])
def test_spends_its_money_wherever_there_is_room(monkeypatch, yaw):
    """The best places are soon taken. There are others, and money that is left when the night is over is worth nothing."""
    world = Practice([SIDEWAYS], money=600, income=300, drawn=RED)
    world.yaw = yaw
    play(monkeypatch, world, 170, until=lambda: _all_of_it(world) is True)
    assert _all_of_it(world) is True, _all_of_it(world)


def test_places_where_nothing_fits_are_no_limit(monkeypatch):
    """Houses stand all along the path, and there is only room further away."""
    houses = [(x, z, 7.5) for a, b in zip(NIGHT_1, NIGHT_1[1:]) for t in np.arange(0, 1.01, 0.2) for x, z in [np.array(a) + (np.array(b) - a) * t]]
    world = Practice([NIGHT_1], money=600, income=300, blocked=houses)
    play(monkeypatch, world, 120, until=lambda: len(world.units) == 13)
    assert len(world.units) == 13, (len(world.units), world.said)


def test_one_click_tells_that_a_unit_is_at_its_limit(monkeypatch):
    """The game says so, and the unit is out of your hand."""
    world = play(monkeypatch, Practice([NIGHT_1], money=600, income=300), 100)
    assert len(world.units) == 13 and 1 <= len(world.told) <= 2, (len(world.units), world.told, world.said)
    assert all(s.capped for s in world.bot.match.slots.values())


def test_a_unit_counts_although_nobody_saw_what_it_cost(monkeypatch):
    """What is new on the map right after the click tells it as well. Nobody would upgrade a unit it doesn't know of."""
    world = Practice([NIGHT_1], money=600, income=300, shy=1.5)
    play(monkeypatch, world, 170, until=lambda: _all_of_it(world) is True)
    assert _all_of_it(world) is True, _all_of_it(world)


@pytest.mark.parametrize("size", [SMALL, (1280, 720), (1920, 1009)], ids=["small", "medium", "large"])
def test_a_unit_that_flies(monkeypatch, size):
    """A plane is above the place it was put on, and that is where one has to click to upgrade it."""
    world = Practice([NIGHT_1], money=600, income=300, flies=("2",), size=size, caps=(4, 5))
    play(monkeypatch, world, 170, until=lambda: _all_of_it(world) is True)
    assert _all_of_it(world) is True, _all_of_it(world)


def test_a_slow_computer_shows_the_unit_in_hand_late(monkeypatch):
    world = play(monkeypatch, Practice([NIGHT_1], money=600, income=300, late=0.3), 60)
    assert len(world.units) >= 10, (len(world.units), world.said)


# ---- for the same money another unit helps more than an upgrade
def test_another_unit_comes_before_upgrades(monkeypatch):
    """There is enough for the next one every 13 seconds, and for an upgrade long before that."""
    world = Practice([NIGHT_1], money=600, income=60, caps=(4, 5))
    play(monkeypatch, world, 100, until=lambda: len(world.units) == 9)
    assert [u["level"] for u in world.units] == [1] * 9 and world.now < 85, (world.now, [u["level"] for u in world.units], world.said)


def test_does_not_wait_for_a_unit_without_a_good_place(monkeypatch):
    """There isn't room for all of them where they reach the path well. One for $800 more would take it 13 seconds."""
    world = Practice([NIGHT_1], money=600, income=60, caps=(4, 40), blocked=[(16, 42, 6)])
    play(monkeypatch, world, 300, until=lambda: any(u["level"] > 1 for u in world.units))
    last, first = (max(when for when, said in world.said if said.startswith(word)) for word in ("placed", "upgraded"))
    assert 10 <= len(world.units) < 30 and first < last + 8, ([u["level"] for u in world.units], round(world.money), world.said)


def test_upgrades_while_the_next_unit_is_far_away(monkeypatch):
    """Money that lies about for a minute could have helped by then."""
    world = play(monkeypatch, Practice([NIGHT_1], money=600, income=12, caps=(2, 9)), 75)
    assert sum(u["level"] - 1 for u in world.units) >= 2, ([u["level"] for u in world.units], round(world.money), world.said)


def test_with_upgrades_switched_off_it_only_places_units(monkeypatch):
    """And it never turns for an upgrade, not even to a unit of which nobody saw what it cost."""
    world = play(monkeypatch, Practice([FRONT, BACK], money=900, income=150), 120, upgrade=False)
    m = world.bot.match
    assert len(world.units) == 13 and {u["level"] for u in world.units} == {1}, (world.units, world.said)
    assert len({u.side for u in m.units}) > 1
    for u in m.units:
        u.last_cost *= u.side == m.at
    assert world.bot._where(0, world.now + B.STAY_S) == m.at


def test_does_not_wait_for_a_unit_that_finds_no_place(monkeypatch):
    """The dear one is red wherever it is held."""
    class Picky(Practice):
        def free(self, spot):
            return self.holding != "2" and super().free(spot)
    world = Picky([NIGHT_1], money=600, income=60)
    play(monkeypatch, world, 170, until=lambda: [u["level"] for u in world.units] == [4] * 4)
    assert [u["level"] for u in world.units] == [4] * 4, ([u["level"] for u in world.units], round(world.money), world.said)


class Boosted(Practice):
    """The unit for $1,000 hits nobody. It makes those around it stronger."""
    PRICES, BOOSTERS = {"1": 200, "2": 800, "3": 1000}, ("3",)


ALL = dict(slots=["1", "2", "3"])


@pytest.mark.parametrize("path", [NIGHT_1, FRONT], ids=["night 1", "front"])
def test_a_booster_goes_between_the_others(monkeypatch, path):
    """It went down first, as the dearest one there was money for, and then to the end of the path, where only one or two others were."""
    world = Boosted([path], money=1000, income=60, caps=(4, 4, 2))
    play(monkeypatch, world, 130, until=lambda: [u["slot"] for u in world.units].count("3") == 2, **ALL)
    order = [u["slot"] for u in world.units]
    assert order.count("3") == 2 and "3" not in order[:3], (order, world.said)
    assert world.between() > 0.8, ([(u["slot"], round(u["x"]), round(u["z"])) for u in world.units], world.said)


def test_a_booster_goes_where_most_of_the_others_are(monkeypatch):
    """And there to those that are good for the most. The very best place can be one that leaves no click to open one of them."""
    world = Boosted([FRONT, BACK], money=1000, income=70, caps=(4, 6, 1))
    play(monkeypatch, world, 130, until=lambda: any(u["slot"] == "3" for u in world.units), **ALL)
    mine, others = world.units[-1], world.units[:-1]
    good = lambda x, z: sum(math.sqrt(world.PRICES[u["slot"]]) * (1 + u["level"]) for u in others if math.dist((u["x"], u["z"]), (x, z)) < world.BOOST)
    most = max(good(x, z) for x in range(-60, 61, 2) for z in range(-60, 61, 2))
    assert len({u.side for u in world.bot.match.units}) > 1 and mine["slot"] == "3" and good(mine["x"], mine["z"]) >= 0.6 * most, (world.units, world.said)


def test_a_booster_does_not_wait_for_units_that_cannot_come(monkeypatch):
    """There is only one other unit, and that is down."""
    world = play(monkeypatch, Boosted([NIGHT_1], money=3000, caps=(1, 0, 2)), 60, slots=["1", "3"])
    assert [u["slot"] for u in world.units] == ["1", "3", "3"] and world.between() == 1, world.said


def test_a_booster_alone_goes_to_the_path_as_well(monkeypatch):
    """You can choose only that one. Then there is nobody to stand next to."""
    world = play(monkeypatch, Boosted([NIGHT_1], money=3000, caps=(0, 0, 2)), 60, slots=["3"])
    assert [u["slot"] for u in world.units] == ["3", "3"], world.said


def test_a_booster_waits_until_it_is_worth_it(monkeypatch):
    """It adds a few percent to what the others do. Early on another unit or level does more for the same money."""
    world = Boosted([NIGHT_1], money=1000, income=100, caps=(9, 9, 2))
    play(monkeypatch, world, 230, until=lambda: any(u["slot"] == "3" for u in world.units), **ALL)
    m, others = world.bot.match, [u for u in world.units if u["slot"] != "3"]
    assert 3 <= len(others) < len(world.units) and m.spent + world.money >= 9000, (m.spent, world.said)


def test_a_booster_gets_its_levels_after_cheaper_ones(monkeypatch):
    """The first one of a unit for $800 is $300 here as well. That does more for it."""
    world = play(monkeypatch, Boosted([NIGHT_1], money=9000, income=40, caps=(1, 3, 1)), 70, **ALL)
    level = {slot: [u["level"] for u in world.units if u["slot"] == slot] for slot in "123"}
    assert level["3"] and min(level["1"] + level["2"]) >= max(level["3"]), (level, world.said)


def test_what_a_level_has_cost_tells_whose_it_was():
    """A click for one unit can open another one that stands in front of it, and a card at the side of the picture doesn't say whose it is."""
    bot = _in_a_match({"2": (800, False), "3": (500, False)}, 5000, units=[("2", 0.5, 0.45, 0, 3), ("3", 0.5, 0.49, 0, 1), ("3", 0.1, 0.8, 0, 1)])
    far, near, beside = bot.match.units
    far.paid, far.last_cost = (800, 1400), 1400
    whose = lambda cost, at=(0.5, 0.45): bot._by_its_cost(far, cost, None, (at[0] * 1280, at[1] * 720))
    assert whose(2000) is far                            # that is more than the one before
    assert whose(750) is near                            # it can't have got cheaper, so that was the first level of the one in front
    near.last_cost = 0
    assert whose(750) is near                            # nobody has seen what this one cost
    assert whose(750, (0.8, 0.2)) is far                 # there is no other one anywhere near that click
    near.paid, near.level, near.last_cost = (750, 1000, 1300), 4, 1300
    assert whose(750) is far                             # that one had its first level long ago, and the other one is far away
    beside.fx, beside.fy = 0.51, 0.49
    assert whose(750) is beside and whose(1200) is far   # the first level of another one from slot 3 did cost that much, and not more


def test_an_exact_price_tells_whose_card_it_is():
    """A tap for one unit bought three levels for the one in front of it, and the first got the credit: its next level was known to cost $1,200, and
    the card said $800."""
    bot = _in_a_match({"2": (800, False), "3": (500, False), "5": (1000, True)}, 9000,
                      units=[("3", 0.5, 0.45, 0, 2), ("5", 0.5, 0.49, 0, 1), ("2", 0.1, 0.8, 0, 2)])
    far, near, beside = bot.match.units
    far.paid, far.last_cost, beside.paid, beside.last_cost = (700,), 700, (1000,), 1000
    card = vision.Card((100, 500), False, 800, aside=True, exact=True)
    whose = lambda price=800, at=(0.5, 0.45), **more: bot._by_its_price(far, replace(card, price=price, **more), (at[0] * 1280, at[1] * 720))
    assert whose() is far                                # nobody knows yet what that level costs
    bot.match.costs["3", 2] = False, 1200
    assert whose() is far                                # nor when only the money that was gone has told it
    bot.match.costs["3", 2] = True, 1200
    assert whose() is near and whose(1200) is far
    assert whose(100, exact=False) is near and whose(1000, exact=False) is far           # only how many digits it has could be read
    assert whose(0, exact=False) is far and whose(0, most=True, exact=False) is far
    assert whose(at=(0.8, 0.2)) is far                   # there is no other one anywhere near that tap
    assert whose(2600) is far                            # no first level of one for $1,000 costs that much
    bot.match.costs["5", 1] = True, 900
    assert whose() is far and whose(900) is near         # it isn't that one's either
    near.level = 4
    assert whose(900) is near and near.level == 1        # it was thought to have all of them, but its card says that it has none yet


def test_a_second_booster_goes_to_those_without_one(monkeypatch):
    """Both went to the side with the most units, and those on the other one had none."""
    world = play(monkeypatch, Boosted([FRONT, BACK], money=1000, income=150, caps=(4, 6, 2)), 160, **ALL)
    near = [{i for i, u in enumerate(world.units) if u["slot"] != "3" and math.hypot(u["x"] - b["x"], u["z"] - b["z"]) < B.BOOST[1]}
            for b in world.units if b["slot"] == "3"]
    assert len({u.side for u in world.bot.match.units if u.slot != "3"}) > 1
    assert len(near) == 2 and min(len(near[0] - near[1]), len(near[1] - near[0])) >= 2, (near, world.units, world.said)


def test_two_boosters_of_a_kind_stand_apart_and_two_kinds_together():
    """One for $1,000 was always placed next to another one like it. What one for $1,500 does adds to that: it lets them reach further."""
    left, right = [(0.2, 0.5), (0.25, 0.55), (0.22, 0.6)], [(0.8, 0.5), (0.78, 0.55)]
    bot = _in_a_match({"1": (600, False), "3": (1000, True), "4": (1500, True)}, 9000,
                      units=[*(("1", x, y, 0, 1) for x, y in left + right), ("3", 0.23, 0.56, 0, 1)])
    worth = {(x / 40, y / 40): (5, 0, 5) for x in range(4, 37) for y in range(16, 30)}

    def goes(key):
        between = bot._between(worth, bot._slot(key))
        return max(between, key=between.get)[0]
    like_it, other = goes("3"), goes("4")
    bot.match.units = [u for u in bot.match.units if u.slot == "1"]                      # none of them has one yet
    assert goes("3") < 0.4 < 0.6 < like_it and goes("4") == other, (goes("3"), like_it, goes("4"), other)


@pytest.mark.parametrize("path, look", [(FRONT, {}), CORNERS["carpet"], ([at(60, 50), at(10, 22), at(-50, 30)], CORNERS["carpet"][1])],
                         ids=["front", "corner", "on a carpet"])
def test_the_place_that_you_prefer_counts_without_a_map_too(monkeypatch, path, look):
    """A tester had walked on 1-1 before the first unit was down. Then it doesn't know where on the map that is. They wanted their units at the entrance,
    and these stood at the exit."""
    monkeypatch.setattr(B, "MAPS", ())
    along = {}
    for wish in "start", "", "end":
        world = Practice([path], money=600, income=60, caps=(5, 0), reach=12, **look)
        play(monkeypatch, world, 70, place=wish)
        way, long = world.paths[0], world.length(world.paths[0])
        along[wish] = np.mean([min(np.arange(0, long), key=lambda s: math.dist(world.along(way, s), (u["x"], u["z"]))) / long for u in world.units])
    assert along["start"] < along[""] - 0.1 and along["end"] > along[""] - 0.05, along


def test_the_price_on_a_card_tells_whose_it_is_also_when_nothing_stands_in_front():
    """In a tester's matches a slot 3 unit got all levels of one from slot 4, and that one got none: a unit that isn't there, or isn't where it is
    thought to be. What their levels cost was known by then."""
    bot = _in_a_match({"2": (800, False), "3": (500, False), "5": (1000, True)}, 9000,
                      units=[("3", 0.5, 0.45, 0, 1), ("5", 0.5, 0.49, 0, 1), ("2", 0.1, 0.8, 0, 2), ("2", 0.3, 0.6, 0, 2)])
    far, near, beside, closer = bot.match.units
    card = vision.Card((100, 500), False, 800, aside=True, exact=True)
    whose = lambda price, **more: bot._by_its_price(far, replace(card, price=price, **more), (0.5 * 1280, 0.45 * 720))
    bot.match.costs.update({("5", 1): (True, 1700), ("2", 2): (True, 1400)})
    assert whose(1700) is near                           # nobody knows yet what its own next level costs, but that is what the one in front costs
    assert whose(1400) is far                            # that is far away, and two units can cost the same
    bot._costs(far, 1200)
    assert whose(1400) is closer and whose(1200) is far  # now it can't be its own one
    assert whose(1000, exact=False) is far
    bot.match.costs["3", 2] = True, 1500
    assert whose(1500) is far and far.level == 2         # it has one more than was counted
    far.level, far.paid, far.last_cost = 3, (1200, 1500), 1500
    assert whose(1200) is far and (far.level, far.paid) == (1, ())         # and these two went somewhere else
    near.level, near.fx, near.fy = 2, 0.9, 0.9
    assert whose(1700) is near and near.level == 1       # that one doesn't have the level either that was counted for it
    assert bot.match.recounts == 3 and "3 times one told another level than it had counted" in bot.story()[0]


@pytest.fixture
def opens(monkeypatch):
    """Upgrades a unit from slot 1 whose first level costs $1,000, as everybody knows by now, while a click there opens a card with this price."""
    bot = _in_a_match({"1": (500, False), "2": (800, False)}, 5000, units=[("1", 0.5, 0.45, 0, 1), ("2", 0.5, 0.49, 0, 1), ("1", 0.1, 0.8, 0, 2)])
    unit, front, other = bot.match.units
    other.paid, other.last_cost, bot.money.read = (1000,), 1000, lambda img: 5000
    bot._costs(unit, 1000)

    def play(price, cost, spare=5000):
        got, card = [], vision.Card((100, 500), False, price, aside=True, exact=True)
        monkeypatch.setattr(B.system, "grab", lambda win: bot.frame)
        monkeypatch.setattr(bot, "_opened", lambda hands, u: (card, bot.frame))
        monkeypatch.setattr(bot, "_buy", lambda *_: True)
        monkeypatch.setattr(bot, "_paid", lambda *_: cost)
        monkeypatch.setattr(bot, "_spare", lambda *_: spare)
        monkeypatch.setattr(bot, "_went_up", lambda u, *_: got.append(u) or (None, 4000))
        bot._upgrade(FakeHands(SimpleNamespace(cursor=(0, 0), on_click=lambda: None, on_key=lambda k: None)), unit, 5000, 10.0)
        return got
    return bot, play


def test_money_that_comes_in_meanwhile_gives_no_level_to_another_unit(opens):
    """On a slow Mac only $780 were gone after a level for $1,000. That is what a level of the unit in front could have cost."""
    bot, play = opens
    assert play(1000, 780) == bot.match.units[:1]


def test_a_unit_that_opened_by_mistake_only_gets_what_can_be_spared(opens):
    """A tester's app bought three levels for a booster that stood in front, for $10,000, while it needed the money for a unit."""
    bot, play = opens
    bot.match.costs["2", 1] = True, 1750
    unit, front, _ = bot.match.units
    assert not play(1750, 1750, spare=1200) and unit.misses == 1 and unit.level == front.level == 1
    assert play(1750, 1750, spare=2000) == [front]


def test_what_a_level_costs_is_what_most_cards_say():
    """One of them can be the card of a unit that stands in front, and that costs less or more."""
    bot = _in_a_match({"1": (500, False)}, 9000, units=[("1", 0.1 * i, 0.5, 0, 1) for i in range(1, 5)])
    a, b, c, d = bot.match.units
    knows = lambda: bot.match.costs["1", 1]
    bot._costs(a, 800)
    bot._costs(b, 1000)
    assert knows() == (True, 800)
    bot._costs(c, 1000)
    assert knows() == (True, 1000)
    bot._costs(a, 1000)                                  # its own card is open now
    bot._costs(d, 800)
    assert knows() == (True, 1000)
    bot._costs(d, 900, False)                            # as much was gone, but that tells less
    assert knows() == (True, 1000)


def test_knows_what_the_levels_cost_from_the_match_before():
    """So a click that opens another unit is noticed from the first one on, and none is made before there is enough money."""
    slots = {"1": (500, False), "2": (3000, False)}
    bot = _in_a_match(slots, 9000, units=[("1", 0.4, 0.5, 0, 1), ("2", 0.6, 0.5, 0, 1)])
    one, two = bot.match.units
    bot._costs(one, 1000)
    bot._costs(two, 4000)
    before, slots = bot.match, bot.match.slots
    bot.match = replace(before, costs={}, on_cards={}, units=[])
    unit = lambda key: B.Unit(0.5, 0.45, key, last_cost=slots[key].price, costs=bot._costs_before(slots[key]))
    first, second = bot.match.units = [unit("1"), unit("2")]
    assert (first.next_cost, second.next_cost) == (1000, 4000)
    second.fy = 0.49
    card = vision.Card((100, 500), False, 4000, aside=True, exact=True)
    assert bot._by_its_price(first, card, (0.5 * 1280, 0.45 * 720)) is second
    assert bot._by_its_price(first, replace(card, price=1100), (0.5 * 1280, 0.45 * 720)) is first
    bot._costs(first, 1100)                              # so there is another unit in that slot now, for the same price
    assert first.next_cost == 1100
    slots["2"].price, bot.match = 3500, replace(before, costs={}, on_cards={}, units=[])
    assert not bot._costs_before(slots["2"]) and bot._costs_before(slots["1"]) == {("1", 1): (True, 1100)}


def _in_a_match(slots, money, units=(), sides=(), at=0, **match):
    """A bot in the middle of a match. slots: {key: (price, whether it is a booster)}, units: (slot, x, y, side, level)."""
    bot = B.Bot(FakeWin(), {"slots": list(slots), "maps": [], "upgrade": True}, lambda who, text: None)
    m = bot.match = B.Match(0.0, came=0.0, wave=5, total=15, money=money, cards=set(slots), at=at, **{"looks": 99, **match})
    bot.screen, bot.frame = "match", np.zeros((720, 1280, 3), np.uint8)
    m.slots = {key: B.Slot(key, price, booster) for key, (price, booster) in slots.items()}
    m.sides.update(sides)
    m.units = [B.Unit(x, y, key, level, slots[key][0], side=side, costs=m.costs) for key, x, y, side, level in units]
    return bot


TWO = [("1", 0.45, 0.6, 0, 4), ("1", 0.55, 0.6, 0, 4)]


def test_a_booster_comes_when_the_money_lies_idle(monkeypatch):
    """The unit for $15,000 is far away, and nothing else is left to buy."""
    class Dear(Practice):
        PRICES, BOOSTERS = {"1": 200, "2": 15000, "3": 1000}, ("3",)
    world = Dear([NIGHT_1], money=5000, income=10, caps=(2, 1, 1))
    play(monkeypatch, world, 150, until=lambda: any(u["slot"] == "3" for u in world.units), **ALL)
    bought = [when for when, text in world.said if "placed a unit" in text or "upgraded" in text]
    assert [(u["slot"], u["level"]) for u in world.units] == [("1", 4), ("1", 4), ("3", 1)], (world.now, world.said)
    assert B.IDLE_S <= bought[-1] - bought[-2] < B.IDLE_S + 10, world.said


def test_a_booster_does_not_come_before_the_units_it_is_for(monkeypatch):
    """For 20 seconds there was too little for any of them, then a wave ended and there was enough for the booster. A tester lost 119
    nights like that, each with two others down when it came. Without it they had won five of six."""
    class Bonus(Boosted):
        PRICES = {"1": 700, "2": 2000, "3": 1000}

        def _step(self, dt):
            self.money += 700 * (self.now < 34 <= self.now + dt)
            super()._step(dt)
    world = play(monkeypatch, Bonus([NIGHT_1], money=1500, income=8, caps=(3, 3, 1)), 40, **ALL)
    assert [u["slot"] for u in world.units] == ["1", "1", "1"], world.said
    world.income = 80
    go_on(world, 150, until=lambda: any(u["slot"] == "3" for u in world.units))
    assert [u["slot"] for u in world.units] == ["1"] * 3 + ["2"] * 3 + ["3"], world.said


@pytest.mark.parametrize("money, income, comes", [(1500, 0, True), (1500, 10, True), (1500, 40, False), (2500, 40, True)],
                         ids=["nothing comes in", "too slowly", "soon enough for the next", "enough for that one as well"])
def test_a_booster_does_not_take_the_money_for_the_next_unit(money, income, comes):
    slots = {"1": (700, False), "2": (1000, True), "3": (2000, False)}
    bot = _in_a_match(slots, money, TWO, idle=99, got=deque([(0.0, money - 10 * income), (10.0, money)]))
    bot.match.slots["1"].capped = True
    assert ("2" in [s.key for s in bot._left(0)]) == comes


def test_a_unit_there_is_money_for_goes_before_a_booster_that_only_comes_for_idle_money():
    """The mouse can be busy in other windows for so long."""
    slots = {"1": (700, False), "2": (1000, True)}
    bot = _in_a_match(slots, 1500, TWO, idle=99)
    assert [s.key for s in bot._left(0)] == ["1", "2"] and bot._pick_slot(1500, 100.0).key == "1"
    assert _in_a_match(slots, 1500, TWO * 2, spent=B.PAYS * 1000)._pick_slot(1500, 100.0).key == "2"           # it is worth it there


@pytest.mark.parametrize("units, money, idle, comes", [(TWO, 3000, 21, True), (TWO, 3000, 19, False), (TWO, 900, 99, False), ([], 3000, 99, False)],
                         ids=["idle", "not for long", "too little", "nobody there"])
def test_a_booster_comes_early_only_for_idle_money_and_to_somebody(units, money, idle, comes):
    bot = _in_a_match({"1": (600, False), "2": (1000, True), "3": (15000, False)}, money, units, idle=idle)
    assert ("2" in [s.key for s in bot._left(0)]) == comes


def test_one_hold_over_red_spots_does_not_let_a_booster_go_first():
    """With one kind of unit that hits and a booster, the booster went down alone: the other one had found no place at its first try."""
    bot = _in_a_match({"1": (600, False), "2": (1000, True)}, 1000)
    tries = bot.match.sides[0].tries["1"]
    tries.vain = 1                                      # ten spots were red, and good ones are left
    assert [s.key for s in bot._left(0)] == ["1"] and bot._pick_slot(1000, 100.0).key == "1"
    tries.refused = 1                                   # all of the good ones were: now nothing waits for it
    assert "2" in [s.key for s in bot._left(0)]


def test_a_unit_from_before_the_map_was_given_up_still_has_its_booster():
    """Where the older ones stand is known on the map, and for the newer ones only in the picture. Those two don't compare."""
    bot = _in_a_match({"1": (600, False), "2": (1000, True)}, 500, [("1", 0.5, 0.6, 0, 1), ("2", 0.52, 0.6, 0, 1)])
    hits, booster = bot.match.units
    hits.stands = 40.0, -35.0                           # placed while it knew the map
    assert bot._boosted(hits)
    booster.stands = 40.0, 20.0                         # both are known on the map: that counts
    assert not bot._boosted(hits)


def test_an_empty_health_bar_is_no_reason_to_look_round(monkeypatch):
    """Then the night is over. And should something else ever be taken for an empty bar, the camera stays where it is."""
    bot = _in_a_match({"1": (600, False)}, 500, TWO)
    for left in (1.0, 1.0, 0.6, 0.6, 0.0, 0.0):
        monkeypatch.setattr(B, "health", lambda img, left=left: left)
        bot._see_health(bot.frame)
    m = bot.match
    assert m.losses == 1 and m.health == 0.0 and [left for _, left in m.hurt] == [0.6, 0.0], (m.losses, m.hurt)


def test_a_booster_whose_price_cannot_be_read_waits_as_well():
    """It is known by its picture. Without a price it was worth it at once."""
    slots = {"1": (600, False), "2": (0, True)}
    bot = _in_a_match(slots, 500)
    assert [s.key for s in bot._left(0)] == ["1"] and bot._pick_slot(500, 100.0) is None
    assert "2" in [s.key for s in _in_a_match(slots, 500, TWO * 2, spent=B.PAYS * 1000)._left(0)]


def test_a_booster_does_not_go_down_before_its_picture_is_there(monkeypatch):
    """What it costs is known ten seconds earlier, and there is just enough for it."""
    world = Boosted([NIGHT_1], money=1000, income=60, caps=(4, 4, 2))
    world.pictures = 10.0
    play(monkeypatch, world, 30, **ALL)
    assert world.units and "3" not in [u["slot"] for u in world.units], world.said


def test_a_unit_whose_picture_never_comes_is_not_held_back_for_ever():
    slots = {"1": (600, False), "2": (1000, None)}
    left = lambda **match: [s.key for s in _in_a_match(slots, 1000, **match)._left(0)]
    assert left(looks=B.PICTURES - 1) == ["1"] and left(looks=B.PICTURES) == ["1", "2"]
    slots = {"2": (1000, None)}                                             # and not at all when there is no other
    assert left(looks=B.LOOKS) == ["2"]


def test_a_booster_whose_card_comes_up_first_waits_for_the_others(monkeypatch):
    world = Boosted([NIGHT_1], money=1000, income=60, caps=(4, 4, 2))
    world.pictures, asked = 0.0, []
    play(monkeypatch, world, 0, **ALL)
    world.bot.prices.read = lambda img: asked.append(world.now) or ({"3": 1000} if world.now - asked[0] < 1.5 else dict(world.PRICES))
    go_on(world, 30)
    assert world.units and "3" not in [u["slot"] for u in world.units], world.said


def test_one_bad_look_at_a_card_does_not_count_for_the_whole_match():
    """Something was in front of half the picture on it at the first look. Then it can't tell yet who that is."""
    clear = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    bot = _in_a_match({"1": (0, None), "2": (0, None)}, 1000, looks=0)
    low, row = bot.prices.cards(clear)
    (x, y, w, _), hidden = row["2"], clear.copy()
    y += len(clear) - len(low)
    hidden[y - round(0.68 * w):y - round(0.36 * w), x:x + w] = 25
    seen = []
    for now, bot.frame in enumerate([hidden, clear, hidden]):
        bot._read_prices(2.0 * now)
        seen.append([bot._slot(key).booster for key in "12"])
    assert seen == [[False, None], [False, True], [False, True]]


def test_a_booster_goes_to_another_side_when_there_is_no_room_where_most_are():
    units = [("1", x, 0.6, 0, 4) for x in (0.4, 0.5, 0.6)] + [("1", 0.5, 0.6, 1, 4)]
    left = lambda *full: [s.key for s in _in_a_match({"1": (600, None), "2": (1000, True)}, 50000, units, spent=9000, at=1,
                          sides={s: B.Side(walked=True, full=it) for s, it in enumerate(full)})._left(1)]
    assert left(B.NO_PLACE, 0) == ["1", "2"] and left(0, 0) == ["1"] and left(B.NO_PLACE, B.NO_PLACE) == ["1"]


def test_asks_for_the_pictures_only_when_there_are_cards():
    bot = _in_a_match({"1": (0, None)}, 1000, looks=0)
    bot.prices.boosters = lambda img: pytest.fail("there are no cards")
    bot._read_prices(1.0)
    assert bot._slot("1").booster is None and bot.match.looks == 0


class Reaching(Practice):
    """The units are as wide as most in the real game, and their cards are right above them."""
    BOX = 3.6, 2.2, 6.5

    def _body(self, x, z, slot):
        return self._box(x, z, 6, 2.2)

    def card(self):
        """It is as large as things are where the unit stands, and right above it."""
        card = super().card()
        if not card:
            return None
        (x, y, _), stud = self.to_screen(self.selected["x"], 0, self.selected["z"]), self._box(self.selected["x"], self.selected["z"], 5, 2)[1]
        stud *= B.CARD_STUD
        wide, high = 2.85 * stud, 0.8 * stud
        left = x + 0.7 * stud - wide / 2
        return replace(card, buttons=(left - 1.05 * wide, left, left + 1.05 * wide, y - 5.4 * stud - high / 2, wide, high))


@pytest.mark.parametrize("down, back", [(18, 19), (24, 16), (30, 13)], ids=["flat", "medium", "steep"])
def test_the_first_click_on_a_unit_in_the_middle_opens_that_one(down, back):
    """It opened the unit in front of it, so that one got the levels, or was taken for the one in the middle at its highest level."""
    world = Reaching([FRONT], down=down, back=back)
    world.units = [{"x": x, "z": z, "slot": "1", "level": 1} for z in (12, 36) for x in (-8, 0, 8)]
    opened = []
    for u in world.units:
        (x, y, _), (box, stud, _) = world.to_screen(u["x"], 0, u["z"]), world._body(u["x"], u["z"], "1")
        body = np.argwhere(np.ones((box[3] - box[1], box[2] - box[0]))) + (box[1], box[0])
        unit = B.Unit(x / world.w, y / world.h, "1", aims=B._aims(body, x, y, world.w, world.h, stud))
        right, up = unit.aimed(0, 0, stud / world.w)
        world.cursor = x + right * world.w, y + up * world.h
        world.on_click()
        opened.append(world.selected is u)
    assert all(opened), opened


@pytest.mark.parametrize("down, back", [(18, 19), (24, 16), (30, 13)], ids=["flat", "medium", "steep"])
def test_how_close_a_line_of_sight_passes_a_unit(down, back):
    """At the side of the picture an upright unit leans outwards. So a click right above its feet can open one that stands four studs further in."""
    world, eye, rng = Reaching([FRONT], down=down, back=back), B.camera.Eye(down, back), np.random.default_rng(5)
    from_, ahead, right, up = world._camera()
    for i in range(600):                                 # the second half far away: there the floor behind it is further away still
        (ux, uz), (x, y) = (rng.uniform(-25, 25), rng.uniform(5, 40)), rng.uniform((0.05, 0.3), (0.95, 0.9))
        if i >= 300:
            fx, fy, _ = world.to_screen(ux, 0, uz := rng.uniform(40, 75))
            x, y = fx / world.w + rng.uniform(-0.03, 0.03), fy / world.h - rng.uniform(0, 0.16)
        sight = ahead + (x - 0.5) * world.w / world.lens * right - (y - 0.5) * world.h / world.lens * up
        points = from_ + sight * np.linspace(0, min(400, from_[1] / max(1e-9, -sight[1])), 40000)[:, None]
        points = points[points[:, 1] <= 7]
        fx, fy, _ = world.to_screen(ux, 0, uz)
        passes, far = eye.passes(x, y, fx / world.w, fy / world.h, (world.h, world.w), 7.0)
        if not len(points):                              # it goes over everything
            assert passes > 9
            continue
        close = np.hypot(points[:, 0] - ux, points[:, 2] - uz)
        assert passes == pytest.approx(close.min(), abs=0.05) or min(passes, close.min()) > 9, (ux, uz, x, y)
        assert far == pytest.approx(np.hypot(*(points[close.argmin()] - from_)[[0, 2]]), abs=0.2) or passes > 9, (ux, uz, x, y)


# Where the units of a real night stood, in a window of 1366 x 705: slot and place in the picture
STOOD = [("3", .21, .49), ("1", .35, .45), ("1", .84, .53), ("1", .27, .54), ("1", .66, .43), ("3", .14, .46), ("2", .47, .42), ("3", .31, .41),
         ("2", .09, .62), ("5", .76, .61), ("2", .39, .51), ("5", .62, .44), ("5", .51, .42), ("4", .58, .39), ("4", .17, .47)]


@pytest.mark.parametrize("high", [0.95, 1, 1.05], ids=["lower", "exact", "higher"])
@pytest.mark.parametrize("down, back", [(18, 19), (24, 16), (30, 13)], ids=["flat", "medium", "steep"])
def test_the_first_click_on_a_unit_goes_past_those_in_front_of_it(down, back, high):
    """In that night the clicks for some of the units opened others that had all their levels already: for 36 seconds in a row nothing was
    bought, and $100,000 were left in the end. high: so many times as high as it is it believes the camera to be. On real pictures of a map that
    was 2% too little to 5% too much. Some stick out so little above others that no click is sure then, but one of the first three has to be right."""
    bot, needs = _in_a_match({key: (600, False) for key in "12345"}, 10 ** 6, [(slot, x, y, 0, 1) for slot, x, y in STOOD]), []
    world, eye = Reaching([FRONT], size=(1366, 705), down=down, back=back), B.camera.Eye(down, back)
    bot.match.eye = B.camera.Eye(down, (eye.high * high - B.camera.HEAD) / eye.sin)
    bot.frame = np.zeros((705, 1366, 3), np.uint8)
    for _, x, y in STOOD:
        a, b = world._camera()[1:3], eye.ground(x, y, bot.frame.shape)
        spot = world._camera()[0] + a[0] * [1, 0, 1] / np.hypot(*a[0][[0, 2]]) * float(b[1]) + a[1] * float(b[0])
        world.units.append({"x": float(spot[0]), "z": float(spot[2]), "slot": "1", "level": 1})

    def opens(u, there, misses):
        u.misses = misses
        beside, above = bot._own_place(u, 0)
        world.cursor = (u.fx + beside) * world.w, (u.fy + above) * world.h
        world.on_click()
        return world.selected is there
    for world.now in range(0, 40, 4):                    # they turn meanwhile
        needs += [next((k + 1 for k in range(3) if opens(u, there, k)), 9) for u, there in zip(bot.match.units, world.units)]
    needs = np.reshape(needs, (10, -1))
    assert np.mean(needs == 1) > (0.98 if high == 1 else 0.84) and np.mean(needs == 9) < 0.03, needs


@pytest.mark.parametrize("down, back", [(18, 19), (24, 16), (30, 13)], ids=["flat", "medium", "steep"])
def test_every_unit_that_can_be_opened_gets_its_levels_soon(monkeypatch, down, back):
    """Ten of them close together. One or two may be hidden by those in front: there is nothing to click for them, and it has to know that."""
    world = play(monkeypatch, Reaching([FRONT], money=9000, income=0, caps=(5, 5), down=down, back=back), 45, upgrade=False)
    world.bot.cfg["upgrade"], world.money = True, 10 ** 6
    go_on(world, 25)
    levels, thinks = [u["level"] for u in world.units], [u.level for u in world.bot.match.units]
    assert len(levels) == 10 and levels == thinks and levels.count(4) >= 8, (
        levels, thinks, [(round(u.fx, 3), round(u.fy, 3), u.tried) for u in world.bot.match.units])


def test_the_one_whose_click_opened_another_unit_is_clicked_again(monkeypatch):
    """The card of the unit in front says MAX, although it has bought no level for it: they were for the one behind. It blamed the one that was
    closest to it, clicked that one six times, then blamed the next one, and so on: nothing was bought for a minute."""
    bot = _in_a_match({key: (600, False) for key in "123"}, 10 ** 6, [("1", .50, .50, 0, 1), ("2", .52, .44, 0, 4), ("3", .43, .50, 0, 4)])
    front, behind, beside = bot.match.units
    behind.hit, beside.hit, behind.paid, beside.paid = (-.02, -.08), (0, -.08), (300, 500, 700), (300, 500, 700)
    bot._levels_went_there(front, [behind, beside])
    assert front.level == 4 and behind.level == 1 and beside.level == 4
    aimed = bot._own_place(behind, 0)
    assert bot._meets(behind.fx + aimed[0], behind.fy + aimed[1], front.fx, front.fy)[0] < 0.1       # and now somewhere else
    front.level, front.paid = 1, ()
    bot._levels_went_there(front, [beside])
    assert front.level == 4 and beside.level == 4        # no click for that one can have opened it. Then somebody else has bought them
    beside.hit_at = beside.fx + .2, beside.fy            # that was before the camera turned, so now it could have been that one
    bot._levels_went_there(front, [beside])
    assert beside.level == 1 and front.paid == (300, 500, 700)


def test_only_the_levels_that_went_there_are_taken_back(monkeypatch):
    """It bought one level for the unit in front, and its card said MAX: the other two came with clicks for the one behind. That one keeps the
    level it got itself."""
    bot = _in_a_match({key: (600, False) for key in "12"}, 10 ** 6, [("1", .50, .50, 0, 2), ("2", .52, .44, 0, 4)])
    front, behind = bot.match.units
    front.paid, behind.hit, behind.paid = (700,), (-.02, -.08), (300, 500, 700)
    bot._levels_went_there(front, bot.match.units)
    assert (front.level, len(front.paid)) == (4, 3) and (behind.level, behind.paid, behind.last_cost) == (2, (300,), 300)


def test_max_on_the_card_of_the_one_in_front_tells_nothing_about_the_one_behind(monkeypatch):
    """It has all its levels and hides the other one. That one was believed to have them as well after six clicks, and then the levels were
    taken from the next one, and so on."""
    world = Reaching([FRONT], money=0, income=0)
    world = play(monkeypatch, world, 3, slots=[])
    bot, m = world.bot, world.bot.match
    for z, level in (20, 4), (24, 1):
        x, y, _ = world.to_screen(0, 0, z)
        world.units.append({"x": 0, "z": z, "slot": "1", "level": level})
        m.units.append(B.Unit(x / world.w, y / world.h, "1", level=level, last_cost=200, side=m.at))
    world.money = 10 ** 6
    go_on(world, 25)
    front, behind = m.units
    assert front.level == 4 and (behind.level == world.units[1]["level"]) and not behind.sure, (m.units, world.said)


def test_levels_count_for_the_unit_that_got_them(monkeypatch):
    """A click on one opened another one in front of it, and that one got the levels. The one behind was believed to be at its highest
    level, and stayed at level 1 for the whole night."""
    world = play(monkeypatch, Reaching([FRONT], money=2500, income=200), 1)
    world.bot.match.fits |= {"1", "2"}                  # it has opened one of each with nobody in front before
    go_on(world, 90)
    m = world.bot.match
    seen = [(u.level, real["level"]) for u, real in zip(m.units, world.units)]            # both in the order they were placed
    assert len(seen) > 5 and all(thinks == real for thinks, real in seen), (seen, world.said)


def _card_above(x, y, up=5.4, stud=20.0):
    """A card as it is above a unit at that place in the picture, in pixels: so many studs above its feet."""
    wide, high = 2.85 * stud, 0.8 * stud
    left = x + 0.7 * stud - wide / 2
    return SimpleNamespace(aside=False, buttons=(left - 1.05 * wide, left, left + 1.05 * wide, y - up * stud - high / 2, wide, high))


def test_a_card_only_tells_whose_it_is_once_such_a_unit_was_seen_under_its_own():
    """How far above a unit its card is can differ from one kind to the next, and with how the camera looks down in this match."""
    bot = _in_a_match({"1": (600, False), "2": (800, False)}, 5000, [("1", 0.5, 0.5, 0, 1), ("1", 0.5, 0.6, 0, 1), ("2", 0.51, 0.52, 0, 1),
                                                                      ("2", 0.6, 0.6, 0, 1)])
    behind, front, other, beside = bot.match.units
    card = _card_above(640, 432)                        # the one of the unit in front
    assert not bot._is_in_front(card, behind)           # nobody knows yet where the cards of those are
    assert not bot._is_in_front(card, front)            # now it does: this one is where it has to be for the unit it clicked
    assert bot._is_in_front(card, behind) and not bot._is_in_front(_card_above(640, 360), behind)
    assert not bot._is_in_front(card, other)            # but of the other kind it has seen none: its own may be higher up, or lower
    assert bot._is_in_front(card, beside)               # though not that far to the left
    bot.match = B.Match(0.0, slots=bot.match.slots, units=bot.match.units)
    assert not bot._is_in_front(card, behind)           # and in the next match the camera looks down differently


def test_a_kind_of_unit_whose_cards_are_somewhere_else_still_gets_its_levels():
    """It stands taller, so its card is higher up than those of the others, right where the card of the unit behind it would be."""
    bot = _in_a_match({"1": (600, False), "2": (800, False)}, 5000, [("1", 0.5, 0.5, 0, 1), ("2", 0.5, 0.5 - 30 / 720, 0, 1)])
    tall, behind = bot.match.units
    assert not bot._is_in_front(_card_above(640, 330), behind)             # the card of the one behind, seen in its place
    assert not bot._is_in_front(_card_above(640, 360, up=6.9), tall)       # and its own one, which is no reason to click elsewhere


def test_a_card_tells_nothing_after_a_turn_until_one_was_seen_in_its_place_again():
    """The units are up to 1.7 studs beside where it thinks they are then. So the card of one could be taken for its neighbour's every time."""
    bot = _in_a_match({"1": (600, False)}, 5000, [("1", 0.5, 0.5, 0, 1), ("1", 0.5 + 52 / 1280, 0.5, 0, 1)])
    one, beside = bot.match.units
    assert not bot._is_in_front(_card_above(640, 360), one) and bot._is_in_front(_card_above(692, 360), one)
    bot._moved(SimpleNamespace(place=lambda x, y: (x - 35 / 1280, y)), 0)
    assert not bot._is_in_front(_card_above(640, 360), one)                # its own card, and by now the other one seems to be nearer
    assert not bot._is_in_front(_card_above(605, 360), one) and bot._is_in_front(_card_above(657, 360), one)


# (behind, one in front of it, another one) in the picture, as they stood in pretend matches
HIDDEN = [((0.268, 0.404), (0.282, 0.416), (0.252, 0.416)), ((0.302, 0.388), (0.316, 0.399), (0.282, 0.416))]


@pytest.mark.parametrize("behind, one, other", [*HIDDEN, *((behind, b, a) for behind, a, b in HIDDEN)])
def test_two_that_hide_a_unit_together(behind, one, other):
    """Each of those in front leaves enough of the one behind them in sight, but both together hide it. On Christmas Endless one in seven units never
    got a level then, from some of the places where you start."""
    def closes(there, new, level=1):
        bot = _in_a_match({"1": (600, False)}, 5000, [("1", *at, 0, level) for at in there], eye=B.camera.Eye(21, 14))
        return bot._close([new])[0]
    assert closes([behind], other) < B.BURIES and closes([one], other) < B.BURIES
    assert closes([behind, one], other) == B.BURIES
    assert closes([behind, one], other, level=4) < B.BURIES       # they need no more clicks
    assert closes([one, other], behind) >= B.BURIES               # and nothing goes there where nobody could click it
