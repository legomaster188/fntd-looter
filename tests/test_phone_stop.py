"""You press STOP on a phone, and START some time later. Nobody looks at the game in between there: it is yours then. So it can be another
match by now, the camera can look somewhere else, and nothing of that is a problem that anybody has to hear of."""
import math
import sys
import time
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from practice import at  # noqa: E402
from test_phone_finger import FRONT, THREE, PhoneNight, known  # noqa: E402

AWAY = pytest.mark.parametrize("how", ["you stopped it", "something else was in front"])


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def at_wave(world, wave):
    """At the beginning of that wave."""
    world.now = world.begins + 15 * (wave - 1) + 3
    return world


def swap(monkeypatch, world, new, gap, wave):
    """The phone shows another match by then."""
    then = world.now + gap
    if wave is not None:
        new.begins = then - 15 * (wave - 1) - 3
        new.now = then - 25
        new.advance(25)                                 # some enemies are on their way already
    else:
        new.now = then
    for name in "runner", "bot", "bridge", "said":
        setattr(new, name, getattr(world, name))
    new.bridge.world, new.bridge.asked = new, -1e6
    monkeypatch.setattr(time, "sleep", new.advance)
    monkeypatch.setattr(time, "monotonic", lambda: new.now)
    return new


def away(monkeypatch, world, gap, how, new=None, wave=None):
    """So long nobody looks. new: another match goes on after that, at this wave."""
    if how == "you stopped it":
        world.runner.toggle()
    else:
        world.bridge.there = False
        play(None, monkeypatch, world, 2)
    if new is None:
        world.advance(gap)
    else:
        world = swap(monkeypatch, world, new, gap, wave)
    if how == "you stopped it":
        world.runner.toggle()
    world.bridge.there = True
    return world


# ---- which match it is
@AWAY
@pytest.mark.parametrize("gap, was, wave", [(110, 4, 5), (120, 2, 5), (175, 4, 9)], ids=["at the same wave", "at a later one", "at a much later one"])
def test_plays_in_another_match(app, monkeypatch, how, gap, was, wave):
    """It went on with the units and the map of the one before, tapped where nothing was, and kept the money."""
    world = at_wave(PhoneMap([FRONT], money=2500, income=60, caps=THREE), was)
    play(app, monkeypatch, world, 20)
    old = world.bot.match
    assert len(world.units) == 3 and old.wave >= was, world.said
    world = away(monkeypatch, world, gap, how, PhoneMap([[(-x, z) for x, z in FRONT]], money=2500, income=60, caps=THREE), wave)
    play(app, monkeypatch, world, 25)
    assert world.bot.match is not old and len(world.units) == 3 and not world.wrong, (world.units, world.wrong, world.said)


@AWAY
@pytest.mark.parametrize("gap", [10, 60, 200])
def test_goes_on_in_the_same_match(app, monkeypatch, how, gap):
    world = at_wave(PhoneMap([FRONT], money=2500, income=5, caps=THREE), 2)
    world.waves = 40                                    # a long one, which isn't over by then
    play(app, monkeypatch, world, 20)
    old, there = world.bot.match, [u["level"] for u in world.units]
    assert len(there) == 3, world.said
    world = away(monkeypatch, world, gap, how)
    world.money = 9000
    play(app, monkeypatch, world, 25)
    assert world.bot.match is old and sum(u["level"] for u in world.units) > sum(there) + 2 and not world.wrong, (world.units, world.wrong, world.said)


def test_looks_for_every_map_that_it_knows(app, monkeypatch):
    """You have picked that night yourself, so what the page of votes said the last time doesn't count any more."""
    world = play(app, monkeypatch, PhoneMap([FRONT], money=0), 3)
    world.bot.plays, world.bot.match = (1, 1), None
    world = away(monkeypatch, world, 60, "you stopped it", PhoneNight(known(app, "Game 2, Night 1"), money=0))
    play(app, monkeypatch, world, 8)
    assert world.bot.match.map and world.bot.match.map.name == "Game 2, Night 1", world.said


# ---- how the camera stands
@pytest.mark.parametrize("name, turn, tilt", [("Game 1, Night 1", 25, 8), (None, 25, 0), (None, 0, 0)], ids=["a map it knows", "another one", "not moved"])
def test_finds_its_units_again_when_you_have_moved_the_camera_meanwhile(app, monkeypatch, name, turn, tilt):
    more = dict(money=700, income=40, caps=THREE)
    world = play(app, monkeypatch, PhoneNight(known(app, name), **more) if name else PhoneMap([FRONT], **more), 45)
    there = list(world.units)
    world.runner.toggle()
    world.advance(2)
    world.bridge.yours = world.now
    world.yaw, world.down = world.yaw + turn, world.down + math.radians(tilt)
    world.advance(3)
    world.runner.toggle()
    world.income = 70
    play(app, monkeypatch, world, 65)
    assert len(there) == 3 and sum(u["level"] for u in there) >= 6 and not world.wrong, (there, world.wrong, world.said)
    assert not [text for _, text in world.said if "can't open" in text or "somewhere else" in text], world.said


# ---- what somebody hears of it
def test_it_is_no_problem_that_you_have_left_the_match(app, monkeypatch):
    world, wrong = play(app, monkeypatch, PhoneMap([FRONT], money=0), 6), []
    world.runner.wrong = lambda what, *more: wrong.append(what)
    lobby = cv2.resize(cv2.imread(str(ROOT / "tests" / "screens" / "lobby_1.jpg")), (1561, 878))[79:799]
    world = away(monkeypatch, world, 60, "you stopped it", phone.Shown(lobby))
    play(app, monkeypatch, world, 3)
    assert world.bot.screen == "lobby" and not wrong, (world.bot.screen, wrong)


def test_it_is_no_problem_that_the_wave_was_the_same_long_ago(app, monkeypatch):
    world, wrong = play(app, monkeypatch, at_wave(PhoneMap([FRONT], money=0), 3), 6), []
    world.runner.wrong = lambda what, *more: wrong.append(what)
    world = away(monkeypatch, world, 360, "you stopped it", PhoneMap([FRONT], money=0), 3)
    play(app, monkeypatch, world, 3)
    assert world.bot.match.wave == 3 and not wrong, wrong
