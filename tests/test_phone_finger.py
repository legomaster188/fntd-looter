"""Two things that only happen on a phone. Your finger can move the camera in the middle of a match, and a finger never swipes level: it
tilts the camera as well. And the bar at the top hides the path where that is far away, with the enemies on it. Whole matches by touch."""
import math
import sys
from dataclasses import replace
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


class Walks(PhoneNight):
    """You don't stay where the night begins."""
    me = 0.0, 0.0

    def _camera(self):
        eye, *rest = super()._camera()
        return eye + (self.me[0], 0.0, self.me[1]), *rest

    def walk(self, x, z):
        self.me, self.seen, self.bridge.yours = (x, z), {}, self.now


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


def late(app, monkeypatch, name, many):
    """A match in which it has placed so many units already, at the best places, and nobody stops the enemies: together they hide most of the path."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=0, income=0, strong=False, caps=ONE), 45)
    bot, (x, z, worth), there = world.bot, world.one.places(), []
    for i in np.argsort(-worth):
        if len(there) < many and all(math.hypot(x[i] - a, z[i] - b) >= 4.5 for a, b in there):
            there.append((float(x[i]), float(z[i])))
    world.units = [{"x": a, "z": -b, "slot": "2", "level": 2} for a, b in there]
    bot.match.units = [app.bot.Unit(*map(float, bot.match.view.on_screen(a, b, bot.frame.shape)[:2]), "2", level=2, stands=(a, b)) for a, b in there]
    return play(app, monkeypatch, world, 3)


def no_plan(app, monkeypatch, world):
    """The votes page has named a night that it has no map of, as it does when the game has got a new one."""
    play(app, monkeypatch, world, 0.1)
    world.bot.plays = 2, 9
    return world


@pytest.mark.parametrize("before", ["nothing", "a little turn of its own", "your finger"])
def test_the_map_does_not_turn_while_the_camera_stands_still(app, monkeypatch, before):
    """With enough in front of the path another direction can fit better. On a PC it believed for that reason that the camera had turned by 92 degrees,
    clicked beside every unit it had placed and lost the night with $21,744 left. That mustn't happen after the camera did turn, either."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=700, income=40, caps=THREE), 40, slots=["2", "3"])
    m, yaw = world.bot.match, world.yaw
    if before == "your finger":
        finger(world, 20, 0)
    elif before != "nothing":
        world.hidden = yaw - 10, yaw + 10                # it can't read the money there
        play(app, monkeypatch, world, 60, lambda: abs(world.yaw - yaw) > 10)
    play(app, monkeypatch, world, 12)
    view, places, had = m.view, [(u.fx, u.fy) for u in m.units], sum(u["level"] for u in world.units)
    other = replace(view.after(-92), fits=0.7 * view.fits)
    monkeypatch.setattr(app.maps.Map, "find", lambda self, img, last, *more: other if last is view else last)
    world.income = 200
    play(app, monkeypatch, world, 30)
    assert m.view is view and [(u.fx, u.fy) for u in m.units][:len(places)] == places, (world.yaw - yaw, world.said)
    assert sum(u["level"] for u in world.units) >= had + 2 and not world.wrong, (had, world.units, world.wrong, world.said)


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


@pytest.mark.parametrize("name, turn, tilt", [("Game 2, Night 1", 9, 2.6), ("Game 1, Night 3", 90, -4.4), ("Game 2, Night 4", -8, 6.2)])
def test_only_takes_a_view_that_looks_down_as_steeply_as_the_picture_says(app, name, turn, tilt):
    """The first of these moves is as small as they get. Among all tilts another view fitted as well as the right one, 15 degrees steeper than that."""
    one = known(app, name)
    world = PhoneNight(one, money=0, income=0, strong=False)
    img = world.frame()
    view = app.maps.find(img, [one], app.camera.tilt(app.camera.upright(img)), app.maps.SURER)[1]
    world.advance(40)
    world.yaw, world.down = world.yaw + turn, world.down + math.radians(tilt)
    img = world.frame()
    again = one.find(img, view, False, True, tilt=app.camera.tilt(app.camera.upright(img)))
    assert again and world.off(again) < 0.03, (again, again and world.off(again))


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
    """A swipe that tilted it by two degrees was enough to lose the map, and the units it had placed never got an upgrade again. (The first taps may
    miss one that stands 90 studs away, as both do on Game 2, Night 1.)"""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=40, caps=ONE), 30)
    there, world.income, said = list(world.units), 70, len(world.said)
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 60)
    assert len(there) == 2 and min(u["level"] for u in there) >= 2 and not world.wrong, (there, world.wrong, world.said)
    assert world.bot.match.view and world.off(world.bot.match.view) < 0.03, world.said
    lost = ("somewhere else",) if name == "Game 2, Night 1" else ("can't open", "somewhere else")
    assert not [text for _, text in world.said[said:] if any(one in text for one in lost)], world.said[said:]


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


def test_goes_on_as_soon_as_it_has_turned_back(app, monkeypatch):
    """Units and enemies are in front of the path there, and it only allowed for a turn. So it didn't know the map again, gave that up after ten
    seconds, and then turning back failed with an error."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 2, Night 2"), money=700, income=40, caps=ONE), 25)
    there, world.income = list(world.units), 70
    finger(world, 150, 0)
    late = play(app, monkeypatch, world, 40, lambda: max(u["level"] for u in there) >= 2).now - world.bridge.yours
    assert max(u["level"] for u in there) >= 2 and late < 22 and not world.wrong, (late, there, world.wrong, world.said)
    assert not [text for _, text in world.said if "failed" in text], world.said


@pytest.mark.parametrize("name, long", [("Game 2, Night 1", 8), ("Christmas 1-3", 14)], ids=["and soon there again", "until it goes on without it"])
def test_an_error_does_not_come_up_when_the_map_is_gone_while_it_turns_back(app, monkeypatch, name, long):
    """Something else is in front of the path just then. It leaves its units alone until it sees that again."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=40, caps=ONE), 25, christmas=name.startswith("Christmas"))
    there, find, world.income = list(world.units), app.maps.Map.find, 70
    finger(world, 60, 0)
    play(app, monkeypatch, world, 20, lambda: world.bot.match.home)
    assert world.bot.match.home and world.bot.match.view, world.said
    gone = world.now + long
    monkeypatch.setattr(app.maps.Map, "find", lambda self, *a: find(self, *a) if world.now > gone else None)
    monkeypatch.setattr(app.maps, "find", lambda *a, real=app.maps.find: real(*a) if world.now > gone else None)
    play(app, monkeypatch, world, 90, lambda: max(u["level"] for u in there) >= 2)
    assert not [text for _, text in world.said if "failed" in text or "can't open" in text] and not world.wrong, (world.wrong, world.said)
    assert max(u["level"] for u in there) >= 2 and world.now > gone, (there, world.said)


def test_a_tap_keeps_the_view_while_units_and_enemies_hide_the_path(app, monkeypatch):
    """It has to tell a finger that has moved the camera from one that hasn't: then the old view fits less well, too, but not by as much."""
    one = known(app, "Game 1, Night 3")
    world = play(app, monkeypatch, PhoneNight(one, money=1500, income=60, reach=11), 60)
    view, searched = world.bot.match.view, []
    monkeypatch.setattr(app.maps.Map, "_tilted", lambda self, seen, last, *tilt: searched.append(1) or (0.0, 0.0, last))
    for _ in range(5):
        finger(world, 0, 0)
        play(app, monkeypatch, world, 8)
    assert world.bot.match.view is view and not searched and not world.wrong, (searched, world.said)


@pytest.mark.parametrize("many", [14, 18])
def test_a_tap_late_in_a_match_changes_nothing(app, monkeypatch, many):
    """So little of the path was left to be seen that it didn't know the map again. It looked for it all the way round, and gave up all of its units."""
    world = late(app, monkeypatch, "Game 1, Night 1", many)
    view = world.bot.match.view
    finger(world, 0, 0)
    play(app, monkeypatch, world, 40)
    assert world.bot.match.view is view and not world.swiped and all(u.again_at < math.inf for u in world.bot.match.units), (world.swiped, world.said)


@pytest.mark.parametrize("name", ["Game 1, Night 1", "Game 2, Night 1"])
def test_keeps_its_units_after_a_drag_late_in_a_match(app, monkeypatch, name):
    """With 14 units in front of the path it didn't know the map any more, wherever it looked, and gave up all of them."""
    world = late(app, monkeypatch, name, 14)
    finger(world, -46, 3)
    play(app, monkeypatch, world, 45)
    units = world.bot.match.units
    assert len(units) == 14 and all(u.again_at < math.inf for u in units) and not world.wrong, (world.swiped, world.said)
    stud = world.bot.match.view.eye().stud
    off = [math.dist((u.fx * world.w, u.fy * world.h), at[:2]) / world.h / float(stud(u.fy)) for u, at in
           zip(units, [world.to_screen(u["x"], 0, u["z"]) for u in world.units]) if at and 0 < at[0] < world.w and 0 < at[1] < world.h]
    assert len(off) >= 5 and max(off) < 3, (off, world.swiped)                    # studs. A tap opens a unit up to four beside it


@pytest.mark.parametrize("name", ["Game 1, Night 2", "Game 1, Night 3"])
def test_keeps_its_units_after_a_second_drag_late_in_a_match(app, monkeypatch, name):
    """It goes by a view then of which hardly anything was left to be seen the first time. On Night 3 a wrong one fits better, too."""
    world = late(app, monkeypatch, name, 12)
    for turn, tilt in (100, 4), (-60, 5):
        finger(world, turn, tilt)
        play(app, monkeypatch, world, 32)
        m = world.bot.match
        assert m.view and world.off(m.view) < 0.1 and all(u.again_at < math.inf for u in m.units), (turn, world.swiped, world.said)


@pytest.mark.parametrize("name", ["Game 1, Night 2", "Game 2, Night 1", "Game 2, Night 2"])
def test_knows_the_map_after_a_turn_of_its_own_late_in_a_match(app, monkeypatch, name):
    """It couldn't read the money, so it had turned the camera a little. With so much in front of the path it went on by the old view, and the next
    units stood up to 19 studs beside the path."""
    world = late(app, monkeypatch, name, 12)
    yaw, looks = world.yaw, (world.yaw + 180) % 360 - 180
    world.hidden = looks - 6, looks + 6
    play(app, monkeypatch, world, 14, lambda: abs(world.yaw - yaw) > 8)
    play(app, monkeypatch, world, 3)
    assert abs(world.yaw - yaw) > 8 and world.off(world.bot.match.view) < 0.05, (world.yaw - yaw, world.off(world.bot.match.view), world.said)


@pytest.mark.parametrize("name, turn, tilt", [("Game 1, Night 1", 120, 3), ("Game 1, Night 1", 120, 0), ("Game 2, Night 1", -120, 3),
                                              ("Game 2, Night 4", 180, 3)])
def test_looks_for_the_path_if_you_have_looked_away_before_it_knew_the_map(app, monkeypatch, name, turn, tilt):
    """The votes have told which night it is, but the first thing in there was your finger. It gave up after a few looks, and waited for the
    enemies as on a map that it doesn't know. So the first unit was down after 25 seconds, or far away from the path."""
    one = known(app, name)
    world = play(app, monkeypatch, PhoneNight(one, money=600, income=40, caps=ONE), 0.1)
    world.bot.plays = one.nights[0][1:]
    finger(world, turn, tilt)
    done = play(app, monkeypatch, world, 25, lambda: world.units).now - world.bridge.yours
    assert world.units and done < 21 and world.away(world.units[0]) < 10 and not world.wrong, (done, world.units, world.swiped, world.said)
    assert world.bot.match.map is one and world.off(world.bot.match.view) < 0.04, world.said


@pytest.mark.parametrize("name, turn, tilt", [("Game 2, Night 1", -70, 0), ("Game 1, Night 3", 70, 5)])
def test_looks_for_the_map_anew_if_it_does_not_know_it_again_after_its_own_turn(app, monkeypatch, name, turn, tilt):
    """Where only a little of the path is in sight it can think that it stands some studs beside where it does, and after a turn that is more. It took
    the old view for the right one then, and turned on until nothing of the path was in sight: the first unit stood 46 studs beside that."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=0, income=0, begins=60, caps=ONE), 12)
    assert world.bot.match.view, world.said
    find, swiped, world.money = app.maps.Map.find, len(world.swiped), 600

    def again(self, img, last, still=True, *more):       # as if that was so: from a view before the turn it finds nothing
        turned = abs((math.degrees(last.turn) - world.yaw + 180) % 360 - 180) > 5
        return (last if still else None) if turned and not more else find(self, img, last, still, *more)
    monkeypatch.setattr(app.maps.Map, "find", again)
    finger(world, turn, tilt)
    done = play(app, monkeypatch, world, 30, lambda: world.units).now - world.bridge.yours
    assert len(world.swiped) > swiped and world.units and done < 12 and world.away(world.units[0]) < 10, (done, world.units, world.swiped, world.said)
    assert world.off(world.bot.match.view) < 0.05 and not world.wrong, (world.wrong, world.said)


def test_stays_where_it_sees_a_path_if_you_have_walked_before_it_knew_the_map(app, monkeypatch):
    """Looking round for the one on the map would only cost time."""
    world = play(app, monkeypatch, Walks(known(app, "Game 1, Night 1"), money=600, income=40, caps=ONE), 0.1)
    world.bot.plays = 1, 1
    world.walk(-10, -10)
    play(app, monkeypatch, world, 25, lambda: world.units)
    assert world.units and world.away(world.units[0]) < 10 and not world.bot.match.view, (world.units, world.said)
    assert sum(abs(angle) for angle, *_ in world.swiped) < 30, world.swiped                                    # only a little, to see more of that path


def test_plays_on_without_the_map_after_you_have_walked_away(app, monkeypatch):
    """It looks all round for the path once. The map doesn't tell where the enemies walk any more, so it looks for those, as on a map that it
    doesn't know: the next units stood 30 to 60 studs beside the path. So did one that makes others stronger, for units that aren't there."""
    world = play(app, monkeypatch, Walks(known(app, "Game 2, Night 1"), money=700, income=40, caps={**ONE, "3": 3}), 30)
    there, turns, look = [(u, u["level"]) for u in world.units], [], app.bot.Bot._look_around
    monkeypatch.setattr(app.bot.Bot, "_look_around", lambda self, *a: turns.append(world.now) or look(self, *a))
    world.yaw, world.income = world.yaw + 150, 80
    world.walk(-14, 16)
    play(app, monkeypatch, world, 60)
    match, new = world.bot.match, world.units[len(there):]
    assert match.map and match.view is None and len(turns) == len(app.bot.DRAGGED) - 1, (match.view, turns, world.said)
    assert new and max(world.away(u) for u in new) < 14, (new, world.said)
    assert all(u["level"] == had for u, had in there) and not {what for what, *_ in world.wrong} - {"confirm on red"}, (there, world.wrong)
    for _ in range(4):                                 # some of them it has seen, and those count for less
        world.lives -= 6
        play(app, monkeypatch, world, 6)
    assert any("looks at the other sides" in text for _, text in world.said), (match.losses, world.said)


def test_knows_its_units_again_when_you_have_walked_back(app, monkeypatch):
    world = play(app, monkeypatch, Walks(known(app, "Game 1, Night 1"), money=700, income=0, caps=ONE), 30)
    there = list(world.units)
    world.walk(20, 12)
    play(app, monkeypatch, world, 35)
    assert world.bot.match.view is None, world.said
    world.walk(0.5, -0.5)
    world.income = 70
    play(app, monkeypatch, world, 45, lambda: max(u["level"] for u in there) >= 2)
    view = world.bot.match.view
    assert view and world.bot.match.map.name == "Game 1, Night 1", world.said
    assert max(u["level"] for u in there) >= 2 and not world.wrong, (there, world.wrong, world.said)


@pytest.mark.parametrize("name, turn, tilt", [("Christmas 1-1", 25, 4), ("Game 2, Night 1", -30, 6), ("Game 1, Night 1", -30, 6), ("", 25, 4), ("", 0, 8)])
def test_a_unit_that_a_tilt_has_brought_behind_the_bar_at_the_top_gets_its_levels(app, monkeypatch, name, turn, tilt):
    """No tap gets at it there. It stayed at level 1 for the whole match, while the others had all of theirs and the money was left over."""
    world = PhoneNight(known(app, name), money=700, income=40, caps=ONE) if name else PhoneMap([FRONT], money=700, income=40, caps=ONE)
    play(app, monkeypatch, world, 30 if name else 45)
    there, world.income = list(world.units), 400
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 70, lambda: len(world.units) == 3 and all(u["level"] == 4 for u in world.units))
    assert len(there) == 2 and [u["level"] for u in world.units] == [4] * 3 and not world.wrong, (world.units, world.wrong, world.said)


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
    units = world.bot.match.units
    off = [math.dist((u.fx * world.w, u.fy * world.h), world.to_screen(one["x"], 0, one["z"])[:2]) for u, one in zip(units, there)]
    assert max(off) < 15, (off, units)
    assert abs(world.yaw) < 30 and (turn or not world.swiped), (world.yaw, world.swiped)         # a tilt alone is no reason to turn


@pytest.mark.parametrize("turn", [150, -120])
def test_the_first_unit_goes_to_the_path_when_you_have_looked_away_before_that(app, monkeypatch, turn):
    """There wasn't enough money yet, but it had seen where the enemies walk. It took that for a place in the picture where you looked then, and put
    the first unit there, 39 studs beside the path."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=100, income=0), 24)
    finger(world, turn, 0)
    play(app, monkeypatch, world, 16)
    world.money = 700
    play(app, monkeypatch, world, 40, lambda: world.units)
    assert world.units and world.away(world.units[0]) < 10 and not world.wrong, (world.units, world.wrong, world.swiped, world.said)


def test_the_first_unit_goes_to_the_path_when_you_have_looked_away_while_it_was_stopped(app, monkeypatch):
    world = play(app, monkeypatch, PhoneMap([FRONT], money=100, income=0, caps=THREE), 24)
    world.runner.toggle()
    world.advance(3)
    finger(world, 150, 0)
    world.advance(3)
    world.runner.toggle()
    play(app, monkeypatch, world, 16)
    world.money = 700
    play(app, monkeypatch, world, 40, lambda: world.units)
    assert world.units and world.away(world.units[0]) < 10 and not world.wrong, (world.units, world.swiped, world.said)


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


@pytest.mark.parametrize("name, turn, tilt, calm", [("Game 1, Night 1", 100, 0, 0), ("Game 2, Night 1", -140, 5, 0), ("Game 1, Night 1", 100, 0, 25)])
def test_the_next_units_go_to_the_path_after_you_have_turned_the_camera_away_from_it(app, monkeypatch, name, turn, tilt, calm):
    """It can't find its units again, all the way round. New ones went down wherever it looked then, 26 studs and more beside the path. They
    wait until it sees enemies."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=40, caps={**ONE, "3": 3}), 32)
    many, world.income = len(world.units), 70
    if calm:
        world.enemies, world.born = [], world.now + calm
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 55 + calm, lambda: len(world.units) > many)
    assert len(world.units) > many and world.away(world.units[-1]) < 16 and not world.wrong, (world.units, world.wrong, world.said)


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


def test_what_a_finger_needs_costs_nothing_until_there_is_one(app, monkeypatch):
    """It keeps its last pictures for that. Making each of them small took a sixth of every look, for a finger that hardly ever comes."""
    world, made, small = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=0, caps=ONE), 45), [], app.camera.small
    monkeypatch.setattr(app.camera, "small", lambda img: made.append(world.now) or small(img))
    looks = world.bot.looks
    play(app, monkeypatch, world, 20)
    assert world.units and world.bot.looks - looks > 30 and not made, (world.bot.looks - looks, len(made), world.said)
    finger(world, 25, 0)
    play(app, monkeypatch, world, 10)
    assert made and abs(world.yaw) < 4, (len(made), world.yaw, world.swiped)


def test_a_touch_in_the_next_match_has_nothing_to_do_with_where_the_camera_looked_in_the_last_one(app, monkeypatch):
    """While the first unit had only just been placed, it still had the pictures of the match before. So it took the other view for what your
    finger had done, couldn't tell how far that was, and left the unit alone for the whole match."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=0, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "2": 1}), 20)
    assert world.units and not world.swiped
    before, world.units, world.money, world.begins = world.bot.match, [], 0, world.now + 8
    play(app, monkeypatch, world, 8, lambda: world.bot.match is not before)
    world.yaw, world.money = world.yaw + 40, 700
    play(app, monkeypatch, world, 40, lambda: world.units)
    assert world.units and world.bot.match is not before and not world.swiped
    finger(world, 0, 0)
    world.money = 2000
    play(app, monkeypatch, world, 20)
    assert world.units[0]["level"] > 1 and not world.swiped and not world.wrong, (world.units, world.swiped, world.said)


def test_its_units_stay_in_reach_when_it_turns_to_read_the_money(app, monkeypatch):
    """It always turned towards them. This one came to be behind the base's bar that way, where no tap reaches it, and stayed at level 1."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=0, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "2": 1}), 20)
    there, unit = world.to_screen(-28, 0, 40), world.bot.match.units[0]
    world.units[0].update(x=-28.0, z=40.0)
    unit.fx, unit.fy = there[0] / world.w, there[1] / world.h
    world.hidden = -6, 6
    play(app, monkeypatch, world, 20, lambda: world.swiped)
    assert world.swiped and app.bot._in_reach(unit), (world.yaw, unit)
    assert math.dist((unit.fx * world.w, unit.fy * world.h), world.to_screen(-28, 0, 40)[:2]) < 20


@pytest.mark.parametrize("turn", [0, -30], ids=["a tap", "a turn"])
def test_a_touch_right_after_a_turn_of_its_own(app, monkeypatch, turn):
    """It couldn't read the money, so it had turned the camera a little. Then it took that for what your finger had done: it turned back, and its
    units were somewhere else than it thought. None of them got an upgrade any more."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=0, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "2": 1}), 20)
    assert world.units and not world.swiped
    world.hidden = -6, 6
    play(app, monkeypatch, world, 20, lambda: world.swiped)
    stood, turned, world.money = world.yaw, len(world.swiped), 2000
    finger(world, turn, 0)
    play(app, monkeypatch, world, 20)
    assert turned and world.units[0]["level"] > 1 and not world.wrong, (world.units, world.swiped, world.said)
    assert abs(world.yaw - stood) < 4 and (turn or len(world.swiped) == turned), (world.yaw, stood, world.swiped)


@pytest.mark.parametrize("turn", [0, -30], ids=["a tap", "a turn"])
def test_a_touch_right_after_the_picture_has_got_another_shape(app, monkeypatch, turn):
    """A phone folds, or shows two apps side by side. A picture from before can't be compared with those, so it left all of its units alone."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=700, income=0, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "2": 1}), 20)
    world.resize((1680, 720))
    play(app, monkeypatch, world, 0.7)
    finger(world, turn, 0)
    world.money = 2000
    play(app, monkeypatch, world, 20)
    assert world.units[0]["level"] > 1 and not world.wrong, (world.units, world.swiped, world.said)
    assert abs(world.yaw) < 4 and (turn or not world.swiped), (world.yaw, world.swiped)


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
    assert world.units and world.reaches(world.units[0], 0) >= 8 and not world.wrong, (world.units, world.swiped, world.said)
    assert world.swiped or not turns, world.said
