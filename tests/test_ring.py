"""The map of Christmas Endless: finding where on it you are, which way round it is, and what it does with that."""
import math
import re
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import camera, endless, ring  # noqa: E402
from practice import Christmas, Endless  # noqa: E402
from test_sides import go_on, play  # noqa: E402

SLOTS = {"endless_slots": ["1", "2"]}
PLACES = {"between two houses": ((45, -27), 238), "beside the tree": ((15.5, 10.3), 356), "at the other houses": ((45.4, 22.7), 327),
          "inside": ((33, 19), 284), "at the way out": ((-46, 25), 60)}
LOOKS = 228, 328, 30, 58, 110, 138, 60, 83, 262             # where the camera looks when a match begins at each of ring.STARTS
ANYWHERE = pytest.mark.parametrize("you, looks", PLACES.values(), ids=PLACES)


def beside(view, world):
    """How far off the real place that is where it thinks you stand, and how many degrees the camera."""
    x, z = (a - b for a, b in zip(view.you(), (-world.one.tree[0], -world.one.tree[1])))
    return math.hypot(x, z), abs((math.degrees(view.turn) - world.yaw + 180) % 360 - 180)


def looks_round(world, most=9, begins=False):
    """What it says after so many looks, each after one more turn, and how many it took."""
    one, began = ring.Ring(), world.yaw
    for n in range(1, most + 1):
        img = world.frame()
        view = one.look(img, camera.tilt(camera.upright(img)), world.yaw - began, begins)
        if view:
            return view, n
        if n > one.looks():
            break
        world.yaw += one.turns(world.yaw - began)
    return None, n


def ways_by(world, unit):
    """How many of the six ways a unit there reaches well."""
    return sum(replace(world.one, ways=(way,)).away(unit["x"], -unit["z"]) < 13 for way in world.one.ways)


@ANYWHERE
@pytest.mark.parametrize("light", ["dark", "fog", "bright", "glow"])
def test_finds_you_anywhere_and_which_way_round_it_is(you, looks, light):
    world = Christmas(you, looks, light)
    view, n = looks_round(world)
    assert view and n <= 6, n
    off, turned = beside(view, world)
    assert off < 2.6 and turned < 2.0, (n, off, turned, view)


@ANYWHERE
def test_sees_the_same_dots_when_they_glow(you, looks):
    """On all but the lowest graphics they shine onto their doors and onto all that is beside them."""
    world = Christmas(you, looks, "glow")
    glows, world.SHINES = world.frame(), ()
    plain = world.frame()
    view = ring._views(plain, None)[0]
    assert ring._sees(plain, view)[:2].sum() >= 2 and np.array_equal(ring._sees(glows, view)[:2], ring._sees(plain, view)[:2])


@pytest.mark.parametrize("light", ["dark", "fog"])
@pytest.mark.parametrize("n", range(len(ring.STARTS)))
def test_knows_the_places_where_a_match_begins(n, light):
    (x, z), rng = ring.STARTS[n], np.random.default_rng(n)
    world = Christmas((x + rng.uniform(-1, 1), z + rng.uniform(-1, 1)), LOOKS[n], light)
    view, looks = looks_round(world, begins=True)
    assert view and looks <= 4 and beside(view, world)[0] < 2 and beside(view, world)[1] < 2, (looks, view and beside(view, world))


@pytest.mark.parametrize("size", [(801, 599), (958, 599), (1920, 1009)])
def test_in_a_window_of_any_size(size):
    world = Christmas(*PLACES["between two houses"], size=size, down=20, back=14)
    view, n = looks_round(world)
    assert view and n <= 5 and max(beside(view, world)) < 2.6, (n, view and beside(view, world))


def test_never_takes_one_of_the_two_endless_maps_for_the_other():
    for world in Endless(-42), Endless(20), Endless(140):
        assert looks_round(world)[0] is None
    for you, looks in PLACES.values():
        assert endless.find(Christmas(you, looks).frame()) is None


def test_says_nothing_as_long_as_too_few_dots_are_in_sight():
    world = Christmas((15.5, 10.3), 356)
    world._flat = lambda *_: []
    one = ring.Ring()
    for _ in range(5):
        assert one.look(world.frame(), None, world.yaw - 356) is None
        world.yaw += camera.SIDE
    assert one.guess(world.yaw - 356)                   # but it knows where on the ring you are


def test_a_report_says_what_it_has_seen_of_the_doors(monkeypatch):
    """As long as it doesn't know which of them is the way out."""
    monkeypatch.setattr(ring.Ring, "_which", lambda *_, **__: None)
    world = Christmas(*PLACES["beside the tree"], "fog", begins=30, down=21, back=14)
    play(monkeypatch, world, 14, **SLOTS)
    line = next(line for line in world.bot.story()[0].split("\n") if line.startswith("knows the map: "))
    assert re.search(r"to find it\. On the ring: \d\.\d\d sure, blue dots( \d+){6}, red dots( \d+){6}, doors without( \d+){6}$", line), line


@pytest.mark.parametrize("n", range(len(ring.STARTS)))
def test_puts_the_units_where_all_enemies_come_by(monkeypatch, n):
    world = Christmas(ring.STARTS[n], LOOKS[n], "fog", money=2000, income=40, caps=(6, 3), begins=27, asks=20, down=21, back=14,
                      first=(ring.STARTS[n - 4], LOOKS[n - 2]))
    play(monkeypatch, world, 75, **SLOTS)
    assert world.votes == [1] and any("votes for nice" in text for _, text in world.said)
    assert any("knows this map: Christmas Endless" in text for _, text in world.said), world.said
    come_by = [ways_by(world, u) for u in world.units]
    assert min(come_by[:5]) >= 4, (come_by, world.said)                # all that go down first stand well
    assert world.bot.plays_in() == "christmas endless"


@pytest.mark.parametrize("size", [(1280, 720), (816, 638), (1561, 720)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("naughty", [False, True], ids=["nice", "naughty"])
def test_votes_as_it_is_set(monkeypatch, naughty, size):
    """Without an answer the game waits for 20 seconds. It first puts you somewhere else, and only then this has an answer for it."""
    world = Christmas(ring.STARTS[0], LOOKS[0], "fog", asks=21.5, begins=30, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14, size=size)
    play(monkeypatch, world, 20, until=lambda: world.votes, naughty=naughty, **SLOTS)
    assert world.votes == [0 if naughty else 1] and world.MOVES < world.now < 8, (world.votes, world.now)
    go_on(world, 14)
    assert len(world.votes) == 1 and world.bot.match.view and world.units, world.said


def test_votes_again_when_a_click_got_lost(monkeypatch):
    world = Christmas(ring.STARTS[0], LOOKS[0], asks=21.5, begins=30, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14, deaf=1)
    play(monkeypatch, world, 14, **SLOTS)
    assert world.votes == [1]


def test_waits_for_friends_who_take_their_time(monkeypatch):
    """The question stays until everybody has an answer. No unit can go down before that, and no other click may change your vote."""
    world = Christmas(ring.STARTS[0], LOOKS[0], asks=18, begins=25, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14, friends=True)
    play(monkeypatch, world, 18, **SLOTS)
    assert set(world.votes) == {1} and len(world.votes) <= 3 and not world.units and not world.bot.match.view, (world.votes, world.said)
    go_on(world, 12)
    assert world.bot.match.view and world.units, world.said


def test_still_knows_the_map_after_the_next_match_has_begun(monkeypatch):
    world = Christmas(*PLACES["inside"], money=2000, income=40, begins=8, down=21, back=14)
    play(monkeypatch, world, 40, **SLOTS)
    go_on(world, 20)
    assert world.bot.match.view and world.bot.match.map.name == "Christmas Endless"


@pytest.mark.parametrize("played, says", [("christmas endless", None), ("endless", "endless"), ("", "endless")])
def test_a_start_in_the_middle_does_not_say_yet_which_endless_it_is(monkeypatch, played, says):
    """Each has an elevator of its own. Until it has seen the map, it stays with the one that it was in the last time."""
    world = Christmas(*PLACES["inside"], money=2000, income=40, begins=0, down=21, back=14)
    play(monkeypatch, world, 0.5, played=played, **SLOTS)
    assert world.bot.match.wave and not world.bot.match.view and world.bot.plays_in() == says
    go_on(world, 40)
    assert world.bot.plays_in() == "christmas endless", world.said


def test_never_sells_its_units_there(monkeypatch):
    """The old Endless pays nothing more after wave 150, but this one with every tenth wave."""
    world = Christmas(ring.STARTS[0], LOOKS[0], money=2000, income=40, caps=(4, 2), begins=20, asks=8, down=21, back=14)
    play(monkeypatch, world, 45, endless_end=1, **SLOTS)
    had = len(world.units)
    go_on(world, 15)
    assert world.bot.match.wave >= 1 and len(world.units) >= had >= 5 and world.bot.match.to_sell is None, world.said
