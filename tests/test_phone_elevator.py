"""Back from the lobby into an elevator by touch: a finger on the left walks, a swipe turns, and the floor tells how far that went. The lobby is
that of tests/hall.py. How it finds its way there is in test_lobby.py."""
import dataclasses
import itertools
import json
import math
import sys
import time
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import hall  # noqa: E402
import phone  # noqa: E402
from test_phone_app import begin, goes_on, notes, shown  # noqa: E402

PHONES = {"a Galaxy A55": dict(size=(1561, 720), point=1.875), "16 to 9": dict(size=(1280, 720), point=2.0), "21 to 9": dict(size=(1680, 720), point=1.6),
          "a tablet": dict(size=(1152, 720), point=1.8)}
# the lobby's buttons on a phone, as parts of the picture: the list on the left, the three below it, the list on the right, the swords, Sprint, the jump
# button, and the units
BUTTONS = ((0.03, 0.05, 0.12, 0.8), (0.03, 0.86, 0.22, 1), (0.86, 0, 1, 0.56), (0.87, 0.64, 0.96, 0.8), (0.76, 0.77, 0.94, 0.95), (0.35, 0.82, 0.65, 1))


@pytest.fixture
def app(tmp_path):
    with phone.on_android(tmp_path) as app:
        yield app
        app.phone.end()


class Lobby:
    """You stand where everybody comes in, or it shows `before` until that is gone. In the elevator a match begins."""

    def __init__(self, at=0, size=phone.SIZE, point=phone.POINT, before=None, **more):
        self.hall, self.point, self.before = hall.Hall(*hall.SPOTS[at], size=size, swords=(0.914, 0.72), **more), point, before
        self.now, self.wrong, self.walks = self.hall.now, [], 0

    def advance(self, seconds):
        self.now += seconds
        if self.before is None:
            self.hall.advance(seconds)

    def frame(self):
        return self.before if self.before is not None else phone.shot("calm") if self.hall.gone else self.hall.frame()

    def on_tap(self, x, y):
        self.wrong.append(("tap", x, y))

    def on_swipe(self, x0, y0, x1, y1):
        (w, h), at = self.hall.size, (x0, y0)
        if x0 < 0.4 * w or any(a * w <= x0 <= c * w and b * h <= y0 <= d * h for a, b, c, d in BUTTONS):
            self.wrong.append(("swipe", *at))
        self.hall.rotate((x1 - x0) / self.point)

    def on_walk(self, x0, y0, x1, y1, seconds):
        w, h = self.hall.size
        if x0 > 0.4 * w or y0 < h / 3 or any(a * w <= x0 <= c * w and b * h <= y0 <= d * h for a, b, c, d in BUTTONS):
            self.wrong.append(("walk", x0, y0))
        self.walks += 1
        self.hall.go(math.degrees(math.atan2(x1 - x0, y0 - y1)), seconds)


@pytest.fixture
def evening(app, monkeypatch):
    """evening(lobby, settings): START was pressed on a phone that shows that, and it may walk there itself."""
    def make(world, **settings):
        monkeypatch.setattr(time, "sleep", lambda s: world.advance(max(0.001, s)))
        monkeypatch.setattr(time, "monotonic", lambda: world.now)
        bridge = begin(app, False, world)
        bridge.point = world.point
        app.phone.cfg.update({"elevator": True, **settings})
        bridge.wrong, app.phone.runner.wrong = [], lambda what, *_: bridge.wrong.append(what)
        app.phone.play(True)
        return bridge
    return make


def until(app, bridge, what, seconds):
    end = bridge.world.now + seconds
    while not what():
        assert bridge.world.now < end, (notes(bridge), app.phone.bot.story()[0], bridge.world.hall.way)
        goes_on(app, bridge, 0.1)


def texts(bridge):
    """What the bar has said, in that order."""
    return [text for text, _ in shown(bridge)]


# ---- it goes there
@pytest.mark.parametrize("at, kind, screen, far", [(0, "night", "a Galaxy A55", 1.0), (3, "night", "16 to 9", 0.6), (6, "night", "21 to 9", 1.8),
                                                   (4, "endless", "a Galaxy A55", 1.3)])
def test_goes_there_by_touch(app, evening, at, kind, screen, far):
    """On a phone that has never turned the camera, too: how far a swipe turns that, it finds out on the way."""
    world = Lobby(at, far=far, **PHONES[screen])
    bridge = evening(world, played=kind)
    until(app, bridge, lambda: world.hall.gone, 150)
    assert world.hall.gone == kind and not world.wrong, (world.wrong, world.hall.way)
    assert abs(app.phone.cfg["turn"] / far - 1) < 0.05
    said = [text for text in texts(bridge) if text]
    assert said[-3:] == ["Looking around", "Going to an elevator", "In the elevator"] and "Walk into an elevator" not in said, said
    assert goes_on(app, bridge, 5).startswith("Wave") and not bridge.wrong


@pytest.mark.parametrize("side, screen, far, follows", [("north", "a Galaxy A55", 0.7, False), ("south", "16 to 9", 1.5, False), ("north", "21 to 9", 1.1, True),
                                                        ("south", "a Galaxy A55", 0.9, True), ("north", "16 to 9", 1.0, True), ("south", "21 to 9", 0.6, True)])
def test_goes_through_the_door_to_those_for_christmas_by_touch(app, evening, side, screen, far, follows):
    world = Lobby(2, far=far, side=side, slow=1.5, follows=follows, **PHONES[screen])
    bridge = evening(world, played="christmas")
    until(app, bridge, lambda: world.hall.gone, 150)
    assert world.hall.gone == "christmas" and not world.wrong, (world.wrong, world.hall.way)
    assert [text for text in texts(bridge) if text][-3:] == ["Looking around", "Going to an elevator", "In the elevator"] and not bridge.wrong


@pytest.mark.parametrize("side, screen, far, follows, barred", [("north", "a Galaxy A55", 0.7, True, 0), ("south", "21 to 9", 1.6, True, 2), ("north", "a tablet", 1.0, False, 2),
                                                                ("south", "16 to 9", 1.2, True, 0), ("north", "21 to 9", 0.6, False, 0), ("south", "a tablet", 1.0, True, 0)])
def test_goes_through_two_doors_to_the_one_for_christmas_endless_by_touch(app, evening, side, screen, far, follows, barred):
    """From the steps in front of the second door a finger can't see where it is. barred: so often that door doesn't let it through."""
    world = Lobby(2, far=far, side=side, slow=1.5, follows=follows, barred=barred, **PHONES[screen])
    bridge = evening(world, played="christmas endless")
    until(app, bridge, lambda: world.hall.gone, 200)
    assert world.hall.gone == "christmas endless" and not world.wrong and not world.hall.asked, (world.wrong, world.hall.way)
    assert [text for text in texts(bridge) if text][-3:] == ["Looking around", "Going to an elevator", "In the elevator"] and not bridge.wrong


@pytest.mark.parametrize("side, far, follows", [("north", 0.5, True), ("south", 1.8, True), ("south", 0.6, False), ("north", 1.7, False)])
def test_goes_on_in_the_snow_when_you_went_through_the_door_yourself(app, evening, side, far, follows):
    """And that is the first time it turns the camera on this phone, so it doesn't know yet how far a swipe turns that."""
    world = Lobby(2, far=far, side=side, follows=follows)
    world.hall.comes_out()
    world.hall.turn = 8.0
    bridge = evening(world, played="christmas")
    until(app, bridge, lambda: world.hall.gone, 150)
    assert world.hall.gone == "christmas" and not world.wrong, (world.wrong, world.hall.way)


@pytest.mark.parametrize("side, left, more", [("north", 6.5, 3), ("south", 12, 8)])
def test_one_step_too_far_takes_it_through_the_door_early(app, evening, side, left, more):
    """A busy phone lets go of the screen a little late, and that is a few studs. The snow behind the door has none of the squares it goes by."""
    world, did = Lobby(2, side=side, slow=1.5, follows=True), []
    walk = world.on_walk

    def further(*at):
        if not did and math.dist(hall.GATE[:2], (world.hall.x, world.hall.z)) < left:
            did.append(world.walks)
            world.hall.late = -more / hall.SPEED
        walk(*at)
        world.hall.late = 0.0
    world.on_walk = further
    bridge = evening(world, played="christmas")
    until(app, bridge, lambda: world.hall.gone, 150)
    assert did and world.hall.gone == "christmas" and not world.wrong, (did, world.wrong, world.hall.way)


def test_the_first_look_can_say_something_else_than_the_carpet_did(app, evening, monkeypatch):
    """By touch it looks before every step, so before the first one as well."""
    begins = app.lobby.Way._begins

    def wrong(way, *at):
        begins(way, *at)
        if way.spot is not None:
            way.spot = dataclasses.replace(way.spot, x=way.spot.x + 2.5)
    monkeypatch.setattr(app.lobby.Way, "_begins", wrong)
    world = Lobby(2)
    bridge = evening(world)
    goes_on(app, bridge, 30)
    assert not [line for line in notes(bridge) if "failed" in line] and not world.wrong, notes(bridge)


def test_a_picture_that_comes_late_is_no_problem(app, evening):
    """A slow phone takes a third of a second to read one, and it is old by then."""
    world = Lobby(1)
    bridge = evening(world)
    bridge.slow = 0.35
    until(app, bridge, lambda: world.hall.gone, 200)
    assert world.hall.gone == "night" and not world.wrong


def test_goes_on_when_you_leave_the_phone_alone_again(app, evening):
    world = Lobby(2)
    bridge = evening(world)
    until(app, bridge, lambda: world.walks == 3, 60)
    bridge.yours = world.now
    assert goes_on(app, bridge, 4) == "Waits for you" and world.walks == 3
    until(app, bridge, lambda: world.hall.gone, 100)
    assert world.hall.gone == "night"


def page(img):
    """One of the game's own pages over the middle, with buttons on it. The lobby's buttons stay beside it."""
    img, (h, w) = img.copy(), img.shape[:2]
    cv2.rectangle(img, (round(0.14 * w), round(0.1 * h)), (round(0.86 * w), round(0.8 * h)), (34, 28, 26), -1)
    cv2.rectangle(img, (round(0.15 * w), round(0.12 * h)), (round(0.85 * w), round(0.78 * h)), (6, 6, 6), -1)
    for x, y in itertools.product((0.18, 0.345, 0.51, 0.675), (0.16, 0.36, 0.56)):
        x, y = round(x * w), round(y * h)
        cv2.rectangle(img, (x, y), (x + round(0.15 * w), y + round(0.17 * h)), (40, 200, 60), 3)
        cv2.putText(img, "BUY 50", (x + 20, y + 60), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 3)
    return img


@pytest.mark.parametrize("walks", [0, 1, 3, 4])
@pytest.mark.parametrize("yours", [True, False], ids=["you open it", "it opens by itself"])
def test_no_finger_on_a_page_of_the_game(app, evening, walks, yours):
    """A short swipe on a button presses that."""
    world = Lobby(2)
    bridge = evening(world)
    until(app, bridge, lambda: "Going to an elevator" in texts(bridge) and world.walks == walks, 60)
    lobby, did = world.hall.frame, []
    for name in "on_walk", "on_swipe", "on_tap":
        real = getattr(world, name)
        setattr(world, name, lambda *at, does=real, name=name: (did.append(name), does(*at)))
    bridge.yours = world.now if yours else bridge.yours
    goes_on(app, bridge, 0.3 if yours else 0)
    world.hall.frame = lambda: page(lobby())
    goes_on(app, bridge, 5)
    assert not did
    if not yours:                                       # soon away again: then it goes on
        world.hall.frame = lobby
        until(app, bridge, lambda: world.hall.gone, 100)
        return
    assert goes_on(app, bridge, 60) == "Walk into an elevator" and not did


def test_you_walk_on_yourself_on_its_way(app, evening):
    """Then it can't tell any more where you stand: the floor looks the same every few steps."""
    world = Lobby(2)
    bridge = evening(world)
    until(app, bridge, lambda: world.walks == 3, 60)
    bridge.yours = world.now
    goes_on(app, bridge, 0.5)
    world.hall.rotate(130), world.hall.go(20, 1.1)
    assert goes_on(app, bridge, 60) == "Walk into an elevator" and world.walks == 3
    assert any("you have walked" in line for line in notes(bridge))
    (world.hall.x, world.hall.z), world.hall.turn = hall.SPOTS[2], 0.0
    until(app, bridge, lambda: world.hall.gone, 120)
    assert world.hall.gone == "night"


@pytest.mark.parametrize("kind, called", [("night", "nights"), ("christmas", "Christmas nights")])
def test_an_elevator_after_a_night_is_reported_once(app, evening, kind, called):
    """That shows how it goes on other phones: nobody could try it before it was out. For each kind, because each has its own way."""
    app_is, sent = "0.5, a phone", []
    world = Lobby(before=phone.shot("calm"))
    bridge = evening(world, played=kind)
    app.phone.about, app.phone.cfg["reports"] = app_is, True
    app.phone.mail.wrong = lambda what, *_: sent.append(what)
    goes_on(app, bridge, 5)
    app.phone.bot.christmas = kind == "christmas"
    goes_on(app, bridge, 5)
    world.before = None
    until(app, bridge, lambda: world.hall.gone, 100)
    assert bridge.wrong == ["back in the lobby after a match"] and set(sent) == {f"the first way to an elevator for {called} of 0.5: in it"}, (bridge.wrong, sent)


# ---- it doesn't
def test_says_so_when_it_does_not_know_the_way(app, evening):
    """The bar says it, and the page what that means."""
    world = Lobby(0, light=0.01)
    bridge = evening(world)
    assert goes_on(app, bridge, 10) == "Looking around"
    assert goes_on(app, bridge, 60) == "Walk into an elevator" and not world.walks and not bridge.done
    assert any("walk into an elevator yourself" in line for line in notes(bridge)) and "no night begins until you do" in json.loads(app.phone.state())["todo"]
    world.hall.light = 1.0
    until(app, bridge, lambda: world.hall.gone, 120)            # it still has a look now and then
    assert "Going to an elevator" in texts(bridge)


def test_the_log_tells_how_far_it_got(app, evening):
    """Once Android has closed the app, the log is all that is left of a walk that ended in vain."""
    world = Lobby(2)
    bridge = evening(world)
    until(app, bridge, lambda: world.walks == 3, 60)
    lobby = world.hall.frame
    world.hall.frame = lambda: page(lobby())
    goes_on(app, bridge, 60)
    last = [line for line in notes(bridge) if " x nothing in the middle" in line]
    assert len(last) == 1 and "; walk " in last[0] and len(last[0]) < 400, notes(bridge)
    assert "couldn't get into an elevator" in notes(bridge)[notes(bridge).index(last[0]) + 1]


def test_does_so_only_when_that_is_switched_on_the_page(app, evening):
    world = Lobby()
    bridge = evening(world, elevator=app.config.DEFAULTS["elevator"])
    assert json.loads(app.phone.settings())["elevator"] is False
    assert goes_on(app, bridge, 30) == "Walk into an elevator" and not bridge.done
    assert json.loads(app.phone.change("elevator", "true"))["elevator"] is True
    until(app, bridge, lambda: world.hall.gone, 100)


def test_the_phone_stays_cool_until_it_goes(app, evening, monkeypatch):
    """It can be there until the morning. Only on its way it looks as often as in a match."""
    world = Lobby(light=0.01)
    bridge = evening(world)
    looks, real = [], app.bot.Bot.observe
    monkeypatch.setattr(app.bot.Bot, "observe", lambda self: (looks.append(world.now), real(self))[1])
    goes_on(app, bridge, 300)
    assert len(looks) < 130, len(looks)
    world.hall.light = 1.0
    until(app, bridge, lambda: world.walks > 1, 60)
    looks.clear()
    goes_on(app, bridge, 5)
    assert len(looks) >= 4, looks
