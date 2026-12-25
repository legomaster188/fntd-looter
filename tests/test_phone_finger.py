"""Two things that only happen on a phone. Your finger can move the camera in the middle of a match, and a finger never swipes level: it
tilts the camera as well. And the bar at the top hides the path where that is far away, with the enemies on it. Whole matches by touch."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from practice import at  # noqa: E402
from test_maps import MAPS, Night  # noqa: E402

FRONT = [at(-45, 45), at(-15, 20), at(40, 24)]
CARPET, LAMP = [(30, 62), (-13, 37), (-36, 64)], (17, 12)                # Game 1, Night 1, as far as one can see it from the start
FLOOR, DARK_RED = (30, 21, 17), (14, 10, 30)
ONE = {**dict.fromkeys(PhoneMap.PRICES, 1), "1": 0, "4": 0}                 # so many of each unit can stand there
THREE = {**ONE, "2": 2, "5": 0}                                            # without the one that only makes others stronger: it would wait
FINGERS = pytest.mark.parametrize("turn, tilt", [(25, 2), (-30, 6), (0, 8)], ids=["turned, hardly tilted", "turned and tilted", "only tilted"])


class PhoneNight(Night, PhoneMap):
    """The map of a night on a phone."""


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def known(app, name):
    return next(one for one in app.plans.MAPS if one.name == name)


def finger(world, turn, tilt):
    """You drag on the game: that turns the camera and tilts it, in degrees."""
    world.bridge.yours = world.now
    world.yaw, world.down = world.yaw + turn, world.down + math.radians(tilt)


def no_plan(app, monkeypatch, world):
    """The votes page has named a night that it has no map of, as it does in a real match."""
    play(app, monkeypatch, world, 0.1)
    world.bot.plays = 2, 5
    return world


# ---- on a map it knows
@pytest.mark.parametrize("name", ["Game 2, Night 1", "Christmas 1-1", "Christmas 1-3"])
@FINGERS
def test_knows_how_the_camera_stands_after_a_finger_has_tilted_it(app, name, turn, tilt):
    one = known(app, name)
    world = PhoneNight(one)
    img = world.frame()
    view = app.maps.find(img, [one], app.camera.tilt(app.camera.upright(img)), app.maps.SURER)[1]
    world.yaw, world.down = world.yaw + turn, world.down + math.radians(tilt)
    again = one.find(world.frame(), view, False, True)
    assert again is not None and again is not view and world.off(again) < 0.03, again and world.off(again)
    assert math.degrees(again.down - view.down) == pytest.approx(tilt, abs=1)
    assert one.find(world.frame(), view, False) is None or tilt < 3           # without a finger it only looks for a turn


def test_makes_up_no_view_where_nothing_of_the_path_is_to_be_seen(app):
    one = known(app, "Christmas 1-1")
    world = PhoneNight(one)
    img = world.frame()
    view = app.maps.find(img, [one], app.camera.tilt(app.camera.upright(img)), app.maps.SURER)[1]
    black = np.zeros_like(img)
    assert one.find(black, view) is view and one.find(black, view, False) is None and one.find(black, view, False, True) is None


@pytest.mark.parametrize("name", ["Game 2, Night 1", "Christmas 1-1"])
@FINGERS
def test_upgrades_go_on_after_your_finger_has_moved_the_camera(app, monkeypatch, name, turn, tilt):
    """A swipe that tilted it by two degrees was enough to lose the map, and the units it had placed never got an upgrade again."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=40, caps=ONE), 30)
    there, world.income, said = list(world.units), 70, len(world.said)
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 60)
    assert len(there) == 2 and max(u["level"] for u in there) >= 2 and not world.wrong, (there, world.wrong, world.said)
    assert world.bot.match.view and world.off(world.bot.match.view) < 0.03, world.said
    assert not [text for _, text in world.said[said:] if "can't open" in text or "somewhere else" in text], world.said[said:]


@pytest.mark.parametrize("name, turn, tilt", [
    ("Game 1, Night 1", 90, 4), ("Game 1, Night 1", 170, 0), ("Game 2, Night 1", -60, 3), ("Christmas 1-1", -120, 5), ("Game 1, Night 1", 0, 8)])
def test_turns_back_to_its_units_after_a_drag(app, monkeypatch, name, turn, tilt):
    """A centimetre on the screen turns the camera by about 60 degrees. So after most drags none of its units are in sight, and often nothing of the
    path, either. In the last case the units are behind the base's bar afterwards."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=40, caps=THREE), 45)
    there, world.income, said = list(world.units), 70, len(world.said)
    before = [u["level"] for u in there]
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 60)
    assert len(there) >= 2 and sum(u["level"] for u in there) >= sum(before) + 3 and not world.wrong, (before, there, world.wrong, world.said)
    assert world.bot.match.view and world.off(world.bot.match.view) < 0.03, world.said
    assert not [text for _, text in world.said[said:] if "can't open" in text or "somewhere else" in text], world.said[said:]


def test_a_tap_keeps_the_view_while_units_and_enemies_hide_the_path(app, monkeypatch):
    """It has to tell a finger that has moved the camera from one that hasn't: then the old view fits less well, too, but not by as much."""
    one = known(app, "Game 1, Night 2")
    world = play(app, monkeypatch, PhoneNight(one, money=1500, income=60, reach=11), 60)
    view, searched = world.bot.match.view, []
    monkeypatch.setattr(app.maps.Map, "_tilted", lambda self, seen, last: searched.append(1) or (0.0, 0.0, last))
    for _ in range(5):
        finger(world, 0, 0)
        play(app, monkeypatch, world, 8)
    assert world.bot.match.view is view and not searched and not world.wrong, (searched, world.said)


# ---- on a map it has no plan of
@pytest.mark.parametrize("turn, tilt", [(25, 0), (25, 3), (-30, 6), (0, 8), (45, 3), (-60, 5), (150, 4)], ids=[
    "turned", "turned, hardly tilted", "turned and tilted", "only tilted", "a short drag", "a drag", "to the other side"])
def test_finds_its_units_again_after_your_finger_has_moved_the_camera(app, monkeypatch, turn, tilt):
    """It turns back as far as it can measure that, and the floor tells where the units are then."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=40, caps=THREE), 45)
    there, world.income = list(world.units), 70
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 70)
    assert len(there) == 3 and sum(u["level"] for u in there) >= 5 and not world.wrong, (there, world.wrong, world.said)
    assert abs(world.yaw) < 4 and (turn or not world.swiped), (world.yaw, world.swiped)          # a tilt alone is no reason to turn


def test_a_touch_that_moves_nothing_changes_nothing(app, monkeypatch):
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=40, caps=THREE), 45)
    there, world.income = list(world.units), 70
    finger(world, 0, 0)
    play(app, monkeypatch, world, 70)
    assert sum(u["level"] for u in there) >= 5 and not world.swiped and not world.wrong, (there, world.swiped, world.said)


def test_leaves_its_units_alone_when_it_cannot_tell_where_the_camera_looks(app, monkeypatch):
    """Rather than tapping where they were. It says so once, and goes on with new units."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=40, caps={**THREE, "3": 3}), 45)
    there, world.income, taps = list(world.units), 70, len(world.bridge.done)
    monkeypatch.setattr(app.camera, "Change", lambda *a: SimpleNamespace(angle=None, share=0.0, floor=None, at=(), place=lambda x, y: (x, y)))
    finger(world, 100, 0)
    play(app, monkeypatch, world, 60)
    assert [u["level"] for u in there] == [1] * len(there) and not world.wrong, (there, world.wrong, world.said)
    assert sum("you moved the camera" in text for _, text in world.said) == 1 and len(world.bridge.done) > taps, world.said


@pytest.mark.parametrize("turn, tilt", [(0, 5), (0, -6), (0, 10), (2, 7)])
def test_the_floor_tells_where_a_place_is_after_a_tilt(app, turn, tilt):
    """That is no turn around you, so the angle says little. But what lies on the floor has moved together. After a turn it has turned
    back first, as far as it could measure that: what is left is a tilt, and the two degrees it may be off by."""
    world = PhoneMap([FRONT])
    before, spots = app.camera.small(world.frame()), [(-12.0, 30.0), (6.0, 24.0), (20.0, 40.0)]
    was = [world.to_screen(x, 0, z)[:2] for x, z in spots]
    world.yaw, world.down = world.yaw + turn, world.down + math.radians(tilt)
    change = app.camera.Change(before, app.camera.small(world.frame()))
    assert len(change.at) >= app.camera.ENOUGH, change.angle
    for (x, z), (a, b) in zip(spots, was):
        now, said = world.to_screen(x, 0, z)[:2], change.place(a / world.w, b / world.h)
        assert math.dist(now, (said[0] * world.w, said[1] * world.h)) < 0.04 * world.h, (change.angle, now, said)


# ---- the bar at the top
@pytest.mark.parametrize("down, back", [(21, 14.0), (24, 16.0)])
def test_sees_enemies_behind_the_bar_at_the_top_by_what_moves_on_the_carpet(app, monkeypatch, down, back):
    """Their own bars are behind it there. It waited twelve seconds for one, with the carpet in plain sight and the enemies on it."""
    world = no_plan(app, monkeypatch, PhoneMap([CARPET], money=600, reach=12, lamp=LAMP, begins=14, down=down, back=back, drawn=DARK_RED, on=FLOOR))
    play(app, monkeypatch, world, 40, lambda: world.units)
    assert world.units and world.now - world.begins < 8 and world.reaches(world.units[0], 0) >= 15, (world.now, world.units, world.said)
    assert not world.swiped and not world.wrong, (world.swiped, world.wrong)


def test_nothing_moves_on_a_carpet_while_nobody_walks_there(app, monkeypatch):
    """A lamp that flickers beside it is no enemy."""
    world = no_plan(app, monkeypatch, PhoneMap([CARPET], money=600, reach=12, lamp=LAMP, begins=14, drawn=DARK_RED, on=FLOOR))
    play(app, monkeypatch, world, 13)
    side = world.bot.match.side
    assert side.middle and world.bot._moves_on(side.drawn) == 0 and not world.units, (side.middle, world.units)


@pytest.mark.parametrize("down, back, turns", [(27, 17.0, False), (29, 13.5, True)])
@pytest.mark.parametrize("floor", [{}, dict(drawn=DARK_RED, on=FLOOR)], ids=["nothing drawn", "a carpet"])
def test_the_first_unit_reaches_a_path_that_is_behind_the_bar_at_the_top(app, monkeypatch, down, back, turns, floor):
    """No place for a unit reaches it there. The first one went to the nearest place beside the bar, and reached nothing. Now it turns
    the camera, so that the path is beside the bar, where it has to."""
    world = no_plan(app, monkeypatch, PhoneMap([CARPET], money=600, reach=12, lamp=LAMP, begins=14, down=down, back=back, **floor))
    play(app, monkeypatch, world, 45, lambda: world.units)
    assert world.units and world.reaches(world.units[0], 0) >= 10 and not world.wrong, (world.units, world.swiped, world.said)
    assert world.swiped or not turns, world.said
