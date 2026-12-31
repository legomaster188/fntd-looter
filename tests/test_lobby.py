"""The way from the lobby back into an elevator, in a lobby that is drawn from what was measured on pictures of the real one."""
import math
import random
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import hall  # noqa: E402
from looter import layout, lobby  # noqa: E402
from looter.inputs import HandsOff  # noqa: E402

SCREENS = {path.stem: path for path in (ROOT / "tests" / "screens").glob("*.jpg")}
OTHERS = [*(path for name, path in SCREENS.items() if "lobby" not in name), *(ROOT / "tests" / "frames").glob("match_*.png"), *(ROOT / "tests" / "phone").glob("*.jpg")]
SMALL = 960, 540


class Feet:
    """What turns and walks there. wrong: so many degrees every turn is off, to one side and to the other. A computer only knows eight
    directions to walk in."""

    def __init__(self, place, wrong=0.0, eight=True):
        self.place, self.wrong, self.eight, self.did = place, wrong, eight, []
        self.knows_turns, self.walked, self.k, self.asked = True, 0.0, 1.0, 0.0

    def turn(self, angle):
        self.did.append(("turn", round(angle, 1)))
        self.asked, self.turned = angle / self.k, angle
        self.place.rotate(self.asked + self.wrong)
        self.wrong = -self.wrong
        self.place.advance(0.1 + abs(angle) / 120)

    def key(self, name):
        """A tiny swipe to and fro."""
        assert name == "SIGN" and not self.eight
        self.place.rotate(6 / self.k), self.place.rotate(-6 / self.k)
        self.place.advance(0.4)

    def click(self, x, y):
        self.did.append(("click", round(x), round(y)))
        self.place.click(x, y)

    def went(self, angle):
        """That is how far it has really turned."""
        if not self.eight and abs(self.asked) > 24:                  # half a turn to the right looks like one to the left
            self.k, self.knows_turns = min(((angle + more) / self.asked for more in (-360, 0, 360)), key=lambda k: abs(k - 1)), True

    def walk(self, angle, seconds):
        self.did.append(("walk", round(angle, 1), round(seconds, 2)))
        self.place.go(round(angle / 45) * 45 if self.eight else angle, seconds)
        self.place.advance(seconds)
        self.walked = seconds
        return seconds


class Uneven(Feet):
    """On a computer where the game stands still now and then, so that many a step is cut short, and where a walk begins late: once more, once less."""

    def __init__(self, place, cut=0.0, late=0.0, seed=0):
        super().__init__(place)
        self.cut, self.late, self.dice = cut, late, random.Random(seed)

    def walk(self, angle, seconds):
        self.did.append(("walk", round(angle, 1), round(seconds, 2)))
        real = max(0.0, seconds - self.late * self.dice.uniform(0.7, 1.3))
        real *= self.dice.random() if self.dice.random() < self.cut else 1
        self.place.go(round(angle / 45) * 45, real)
        self.place.advance(seconds)
        self.walked = seconds
        return seconds


class Stalls(Feet):
    """The game stands still for a moment just when a step should end, so that one goes on for so much longer. later: and from that step on it takes
    so long until it begins to walk."""

    def __init__(self, place, step, more=0.0, later=None, eight=False):
        super().__init__(place, eight=eight)
        self.step, self.more, self.later, self.steps = step, more, later, 0

    def walk(self, angle, seconds):
        self.steps += 1
        if self.steps == self.step:
            late, self.place.late = self.place.late, 0.0
            self.place.go(round(angle / 45) * 45 if self.eight else angle, self.more)
            self.place.late = late if self.later is None else self.later
        return super().walk(angle, seconds)


def goes(place, kind="night", seconds=240, feet=None, until=lambda: False):
    """Lets it find its way for so long. (the way, what it said, what did it). How its steps were is only in way.told."""
    said, feet = [], feet or Feet(place)
    way, end = lobby.Way(kind, said.append, place.now, touch=not feet.eight), place.now + seconds
    while place.now < end and not place.gone and not way.failed and not until():
        img = place.frame()
        way.see(img, place.now)
        if way.wants(place.now):
            way.step(feet, img, place.now)
        place.advance(0.4)
    way.told = said
    return way, [line for line in said if not line.startswith("there after ")], feet


def near(spot, x, z, turn, far=0.4, much=0.7):
    return spot is not None and abs(spot.x - x) <= far and abs(spot.z - z) <= far and abs((spot.turn - turn + 180) % 360 - 180) <= much


# ---- where you are when you come in
@pytest.mark.parametrize("size", [(1280, 720), (1561, 720), (816, 638), (1920, 1017)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("at", hall.SPOTS)
def test_knows_where_you_have_come_in(at, size):
    found = lobby.come_in(hall.Hall(*at, size=size).frame())
    assert found and near(found[0], *at, 0, far=0.6), found


@pytest.mark.parametrize("tall", [-0.4, -0.2, 0.2, 0.5])
def test_knows_it_whatever_you_look_like(tall):
    """The camera is as high above the floor as your head."""
    spot, high = lobby.come_in(hall.Hall(1.3, 2.5, tall=tall).frame())
    assert near(spot, 1.3, 2.5, 0) and abs(high - 8.09 - tall) < 0.1, (spot, high)


def test_knows_it_on_a_real_picture():
    spot, high = lobby.come_in(cv2.imread(str(SCREENS["lobby_3"])))
    assert near(spot, 2.8, -2.6, 0) and abs(high - 7.67) < 0.1, (spot, high)


def test_is_not_sure_when_somebody_stands_in_front_of_all_that():
    """On this one that is a huge yellow head. When they are gone it can still go."""
    assert lobby.come_in(cv2.imread(str(SCREENS["lobby_1"]))) is None


@pytest.mark.parametrize("at", [(0, 0, 90), (0, 0, 180), (1.3, 2.5, 180), (-1.5, -5.4, 180), (0, 0, 15), (0, 0, -8), (31, -5, 90), (31, -5, 0), (62, -8, 90), (98, -9, 0), (98, -9, 90), (50, -18, 0),
                                (-40, 20, 0), (66, 60, 0), (0, 40, 0), (97.6, 19.7, 0), (18, 0, 0), (0, -16, 0)], ids=str)
def test_takes_no_other_place_for_that(at):
    """You have walked or looked around there yourself."""
    assert lobby.come_in(hall.Hall(*at).frame()) is None


@pytest.mark.parametrize("path", [SCREENS["lobby_2"], *OTHERS], ids=lambda path: path.stem)
def test_takes_nothing_else_of_the_game_for_that(path):
    img = cv2.imread(str(path))
    assert lobby.come_in(img) is None and lobby.leave_button(img) is None


# ---- where you are after some steps
@pytest.mark.parametrize("at", [(7, -1, 90), (18, -3, 90), (31, -5, 100), (45, -7, 100), (62, -8, 90), (76, -9, 90), (98, -9, 90), (98, -9, 0), (98, -9, 180),
                                (53, 9, 45), (66, 44, 0), (63, 74, 0), (110, 87, 90), (163, 90, 0), (57, 86, 90), (98, -22, 0), (48, -14, 125)], ids=str)
@pytest.mark.parametrize("off", [(0, 0, 0), (1.3, 0, 8), (-1.3, 0, -8), (0.3, 0.7, 20), (0, -0.7, -20)], ids=str)
def test_the_floor_tells_where_you_are(at, off):
    """It knows about where that is, by how long it has walked. off: how far that is off, along the way and beside it, and in degrees."""
    x, z, turn = at
    place, (ahead, beside, more) = hall.Hall(*at), off
    sin, cos = np.sin(np.radians(turn)), np.cos(np.radians(turn))
    about, high = lobby.Spot(x + ahead * sin + beside * cos, z + ahead * cos - beside * sin, turn + more), 7.69 + place.height()
    assert near(lobby.look(place.frame(), about, high), x, z, turn), lobby.look(place.frame(), about, high)


@pytest.mark.parametrize("at", [(97.6, 19.7, 0), (97.6, 21, 5), (163.6, 119.7, 0)], ids=str)
def test_in_an_elevator_there_is_no_such_floor(at):
    assert lobby.look(hall.Hall(*at).frame(), lobby.Spot(*at), 7.69) is None


def test_nor_on_a_black_picture():
    assert lobby.look(np.zeros((720, 1280, 3), np.uint8), lobby.Spot(31, -1, 90), 7.69) is None


# ---- all of the way
@pytest.mark.parametrize("kind", ["night", "endless"])
@pytest.mark.parametrize("at", hall.SPOTS)
def test_finds_its_way(at, kind):
    place = hall.Hall(*at, size=SMALL)
    way, said, feet = goes(place, kind)
    assert place.gone == kind and not place.asked, (way.failed, place.way, feet.did)
    assert place.now - 100 < (60 if kind == "night" else 110), place.now


@pytest.mark.parametrize("wrong, far, late, door, tall", [(3, 1, 0, 0, 0), (-3, 1, 0.06, 0, 0.4), (0, 1.12, 0, 0, 0), (0, 0.88, 0.09, 0, -0.4), (0, 1, 0, 1.2, 0), (0, 1, 0, -1.2, 0),
                                                          (2, 0.95, 0.05, 0.8, 0.2)])
def test_finds_it_when_not_all_of_it_is_exact(wrong, far, late, door, tall):
    place = hall.Hall(-1.5, -5.4, size=SMALL, far=far, late=late, door=door, tall=tall)
    way, said, feet = goes(place, feet=Feet(place, wrong))
    assert place.gone == "night", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("far", [0.45, 0.7, 1.4, 2.2])
def test_finds_out_how_far_a_turn_goes_on_this_phone(far):
    """You can set how fast the camera turns, and nobody has turned it here before."""
    place = hall.Hall(1.3, 2.5, size=(1040, 480), far=far)
    feet = Feet(place, eight=False)
    feet.knows_turns = False
    way, said, _ = goes(place, feet=feet)
    assert place.gone == "night", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("at", [4, 6])
def test_finds_its_way_in_the_smallest_window(at):
    """Roblox can be as small as 800 by 600. The carpet and the benches hide nearly all of the floor that is near then."""
    place = hall.Hall(*hall.SPOTS[at], size=(640, 480))
    way, said, _ = goes(place)
    assert place.gone == "night", (way.failed, place.way, list(way.diary)[-12:])


@pytest.mark.parametrize("wide, at, kind", [(640, 4, "night"), (640, 5, "christmas"), (768, 4, "night"), (768, 5, "night"), (768, 7, "endless"), (720, 5, "night"), (720, 2, "christmas"), (720, 6, "christmas")])
def test_a_finger_finds_its_way_on_a_screen_that_is_not_so_wide(wide, at, kind):
    """A tablet, or many a Chromebook. It only trusts what it sees in the middle, where one of the game's own pages would be, and there is less floor in that."""
    place = hall.Hall(*hall.SPOTS[at], size=(wide, 480), follows=True)
    way, said, _ = goes(place, kind, feet=Feet(place, eight=False))
    assert place.gone == kind, (way.failed, place.way, list(way.diary)[-12:])


@pytest.mark.parametrize("size", [(640, 480), (768, 480), (1040, 480)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("light", [1.0, (1, 0.8, 0.5), (0.25, 0.4, 0.25)], ids=["day", "blue", "dark green"])
def test_the_carpet_tells_that_nothing_is_in_front(size, light):
    """One of the game's own pages, as wide as high a screen is, hides that."""
    for i, (x, z) in enumerate(hall.SPOTS):
        turn = (60, 77, 90)[i % 3]
        img = hall.Hall(x, z, turn, size=size, light=light).frame()
        assert lobby._carpeted(img, lobby.Spot(x, z, turn), 8.09), (x, z, turn)
        assert not lobby._carpeted(img, lobby.Spot(48, -14, 153), 7.69), "there is none there"
        (h, w), page = img.shape[:2], img.copy()
        page[round(0.15 * h):round(0.85 * h), round((w - h) / 2):round((w + h) / 2)] = 34, 28, 26
        assert not lobby._carpeted(page, lobby.Spot(x, z, turn), 8.09), (x, z, turn)


def test_others_may_stand_around():
    people = [(3, 9, (70, 190, 210)), (12, 1, (60, 200, 90)), (24, -3, (30, 30, 30)), (45, -5, (240, 240, 240)), (70, -9, (90, 60, 200)), (99, -2, (20, 160, 220))]
    place = hall.Hall(-2.2, 3.4, size=SMALL, people=people)
    way, said, feet = goes(place)
    assert place.gone == "night", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("light", [(1, 0.8, 0.5), (0.55, 0.8, 1), (0.4, 0.32, 0.2), (0.25, 0.4, 0.25)], ids=["blue", "orange", "dark blue", "dark green"])
def test_knows_where_you_come_in_whatever_the_light_is(light):
    """On one player's PC it was dark and blue in there, so the wood round the carpet wasn't brown."""
    for x, z in hall.SPOTS[::3]:
        got = lobby.come_in(hall.Hall(x, z, light=light).frame())
        assert got and near(got[0], x, z, 0, far=0.6), (got, x, z)


@pytest.mark.parametrize("black, purple", [([(16, 4), (-10, 17), (-15, -2)], [(3, 19), (-8, 11), (9, 11), (7, 18), (-15, 9), (-20, 2)]),
                                           ([(-11, 6), (0, 14)], [(13, 6), (-10, 11), (6, 19), (-13, 0), (17, 1)]),
                                           ([(-19, 5), (0, 13)], [(-10, 11), (-14, 10), (17, 4), (17, 9), (7, 13)])], ids=["9 things", "7 things", "7 others"])
def test_knows_it_among_tables_and_chairs(black, purple):
    """Those stand on the wood round the carpet, and in the dark they are not brown. In the lobby of a real report that was just too much."""
    things = [(*at, (12, 12, 12)) for at in black] + [(*at, (90, 30, 80)) for at in purple]
    found = lobby.come_in(hall.Hall(1.3, 2.5, light=(0.55, 0.42, 0.36), people=things).frame())
    assert found and near(found[0], 1.3, 2.5, 0, far=0.6), found


def test_is_never_wrong_about_where_you_come_in_when_others_stand_there():
    """Most of the time it knows it anyway. If not, they will go on."""
    rng, found = np.random.default_rng(1), 0
    for i in range(24):
        x, z = hall.SPOTS[i % 8]
        people = [(x + rng.uniform(-9, 9), z + rng.uniform(1, 16), tuple(map(int, rng.integers(20, 240, 3)))) for _ in range(rng.integers(1, 6))]
        got = lobby.come_in(hall.Hall(x, z, people=people).frame())
        assert got is None or near(got[0], x, z, 0, far=0.6), (got, x, z, people)
        found += got is not None
    assert found >= 18, found


# ---- when it begins
def test_waits_while_you_walk_around_yourself():
    place = hall.Hall(0, 0, size=SMALL)
    way = lobby.Way("night", lambda text: None, place.now)
    for i in range(30):                                 # up and down on the carpet
        img = place.frame()
        way.see(img, place.now)
        assert not way.wants(place.now), i
        place.go(0 if i // 3 % 2 else 180, 0.15)
        place.advance(0.5)


@pytest.mark.parametrize("after", [0, 5.5, 12, 22], ids="{} s".format)
@pytest.mark.parametrize("size", [SMALL, (1280, 720), (816, 638)], ids="{0[0]}x{0[1]}".format)
def test_closes_the_window_that_tells_what_is_new(after, size):
    """It opens by itself when you come in for the first time after an update: at once, or when it is already on its way."""
    place = hall.Hall(3, 1, size=size, news=100.0 + after)
    way, said, feet = goes(place)
    assert place.gone == "night", (way.failed, way.story())
    assert [did[0] for did in feet.did].count("click") == 1 and len(said) == 1, (feet.did, said)


def test_leaves_you_time_when_a_window_was_open_before_it_began():
    place = hall.Hall(3, 1, size=SMALL, news=100.0)
    goes(place, seconds=lobby.YOURS_S - 1)
    assert not place.clicks and place.way == [(3, 1)]


@pytest.mark.parametrize("after", [0, 12], ids="{} s".format)
def test_says_so_when_it_cannot_close_a_window(after):
    place = hall.Hall(3, 1, size=SMALL, news=100.0 + after, stays=True)
    way, said, feet = goes(place)
    assert "window" in way.failed and len(place.clicks) == lobby.CLOSES and "Walk into one yourself" in said[-1]


def test_waits_until_the_lights_are_on_again():
    place = hall.Hall(-1.3, 3.3, size=SMALL, light=0.01)
    way, _, feet = goes(place, seconds=20)
    assert not feet.did and not way.failed
    place.light = 1.0
    while not place.gone and place.now < 220:
        img = place.frame()
        way.see(img, place.now)
        if way.wants(place.now):
            way.step(feet, img, place.now)
        place.advance(0.4)
    assert place.gone == "night"


def test_leaves_it_to_you_when_it_does_not_know_where_it_is():
    """You have walked there yourself before you pressed Start. It still has a look now and then: the lights can be out for a while."""
    place = hall.Hall(45, -26, 90, size=SMALL)
    way, said, feet = goes(place, seconds=100)
    assert not feet.did and way.state() == "In the lobby" and way.knows_not, (feet.did, way.state())
    assert len(said) == 1 and "walk into an elevator yourself" in said[0], said
    place.x, place.z, place.turn = 1.3, 2.5, 0
    end = place.now + 60
    while place.now < end and not feet.did:
        img = place.frame()
        way.see(img, place.now)
        if way.wants(place.now):
            way.step(feet, img, place.now)
        place.advance(0.4)
    assert feet.did and way.state() == "Going to an elevator"


@pytest.mark.parametrize("kind, speed, cut, late, seed", [
    ("night", 24, 0.3, 0.08, 1), ("night", 16, 0.6, 0.05, 3), ("night", 24, 0, 0.2, 3), ("endless", 24, 0.3, 0.08, 0), ("endless", 24, 0, 0.2, 3),
    ("endless", 16, 0.1, 0.12, 2), ("christmas", 24, 0.6, 0.05, 0), ("christmas", 16, 0.3, 0, 1), ("christmas", 24, 0, 0.2, 2)], ids=str)
def test_finds_its_way_on_a_computer_that_stutters(kind, speed, cut, late, seed):
    """It must not lose count of the squares: they all look the same, and so do steps that went nowhere and those that went too far."""
    place = hall.Hall(*hall.SPOTS[seed + 3], size=SMALL, speed=speed, side=SIDES[seed % 2])
    way, said, feet = goes(place, kind, 240, Uneven(place, cut, late, seed))
    assert place.gone == kind, (way.failed, place.way, list(way.diary))


@pytest.mark.parametrize("eight", [False, True], ids=["by touch", "with keys"])
@pytest.mark.parametrize("step", [16, 20])
def test_goes_on_after_a_step_that_went_much_too_far(step, eight):
    """It sees well where it stands then, so there is no reason to give up. Only while it walks along the squares, at first, it can't: 5 studs further
    on they look the same."""
    place = hall.Hall(*hall.SPOTS[2], size=SMALL, side="north", late=0.05)
    way, said, feet = goes(place, "christmas", feet=Stalls(place, step, more=0.18, eight=eight), until=lambda: place.snow)
    assert place.snow and feet.steps > step, (said[-2:], place.x, place.z, way.spot)


@pytest.mark.parametrize("eight", [False, True], ids=["by touch", "with keys"])
def test_walks_longer_when_the_game_gets_slower_on_the_way(eight):
    """Then all of its steps end before you begin to walk, and it looks as if something were in the way."""
    place = hall.Hall(*hall.SPOTS[2], size=SMALL, side="north", late=0.05)
    way, said, feet = goes(place, "christmas", feet=Stalls(place, 14, later=0.26, eight=eight), until=lambda: place.snow)
    assert place.snow and feet.steps > 14, (said[-2:], place.x, place.z, way.spot)


@pytest.mark.parametrize("turn", [90, 135], ids=["along the squares", "across them"])
@pytest.mark.parametrize("far", [2.9, 8, 25])
def test_a_step_goes_somewhere_however_uneven_they_are(turn, far):
    """A walk has begun at once, and a quarter of a second late. A step that couldn't go too far even then would go nowhere."""
    way = lobby.Way("night", print, 0.0, touch=True)
    way.spot = way.before = lobby.Spot(20, -1.5, turn)
    end = way.spot.ahead(far)
    way.todo, way.from_, way.late = [(end.x, end.z), (end.x + 50, end.z)], (20, -1.5), 0.25
    way.lags.append(0.0)
    what, _, step, _ = way._next(Feet(None, eight=False))
    assert what == "walk" and 0.9 <= step <= lobby.STEPPING[0], step


def test_the_log_tells_how_late_its_steps_begin(monkeypatch):
    """How even that is differs from one phone to another, and it decides how long a step may be."""
    monkeypatch.setattr(layout, "now", layout.PHONE)
    place = hall.Hall(*hall.SPOTS[0], size=(1040, 480), late=0.08)
    way, *_ = goes(place, "christmas", feet=Feet(place, eight=False), until=lambda: place.snow)
    told = [re.search(r"after (\d+) steps.* began (\S+) to (\S+) s late, mostly (\S+)", text) for text in way.told]
    steps, first, last, mostly = next(map(float, found.groups()) for found in told if found)
    assert 20 < steps < 60 and first <= mostly <= last and abs(mostly - 0.08) < 0.03, way.told


def test_nobody_walks_backwards():
    """After a step that should have been 2.7 long it stands on a square that looks like this one, and like the one 5 further on or back."""
    planned, way = lobby.Spot(0, 2.7), (0, 2.7)
    for really in 0.0, 0.5, 1.4, 2.7, 3.5, 4.2, 4.6:
        places = [(0, really + more) for more in (-5, 0, 5)] + [(side, really + more) for side in (-2.5, 2.5) for more in (-2.5, 2.5)]
        assert min(places, key=lambda at: lobby._off(planned, *at, way)) == (0, really) and lobby._off(planned, 0, really, way) <= 1, really


@pytest.mark.parametrize("x, z, turn", [(64, 85, 88), (65, 84, 88), (63.4, 86, 88), (97.6, -9, 0)])
def test_a_wall_behind_you_does_not_shift_that(x, z, turn):
    """It brings the camera nearer to you and lower. So does stepping down from the platform with the carpet, but there is none of that here."""
    way = lobby.Way("endless", print, 0)
    way.spot, way.high = lobby.Spot(x, z, turn), 8.09
    read = lobby._reads(hall.Hall(x, z, turn, size=SMALL).frame(), way.spot, way._heights())
    assert read and near(read[0], x, z, turn), read


# ---- when something is in the way
def test_gives_up_when_it_cannot_get_through():
    """The game was changed, say. Then it doesn't walk against that until the morning."""
    place = hall.Hall(1.3, 2.5, size=SMALL, stones=[(50, -40, 50, 14, 14, hall.GREY)])
    way, said, feet = goes(place)
    assert way.failed and not place.gone and sum(did[0] == "walk" for did in feet.did) < 40 and place.now < 160, (way.failed, feet.did, place.now)


def test_waits_for_the_elevator_while_somebody_else_is_in_it():
    place = hall.Hall(1.3, 2.5, size=SMALL)
    place.taken = 135.0
    way, said, feet = goes(place)
    assert place.gone == "night" and 135 < place.now < 175, (way.failed, place.now, place.way)


@pytest.mark.parametrize("seconds", [22, 40])
def test_waits_for_the_elevator_until_it_has_come_back(seconds):
    """While it is away its door is shut, so it stands in front of that."""
    place = hall.Hall(1.3, 2.5, size=SMALL)
    place.away = 100.0 + seconds
    way, said, feet = goes(place)
    assert place.gone == "night" and place.now < 150 + seconds, (way.failed, place.now, place.way)


def test_does_not_try_forever_to_get_in():
    place = hall.Hall(1.3, 2.5, size=SMALL)
    place.counts = False
    way, said, feet = goes(place, seconds=600)
    assert way.failed and place.now < 340, (way.failed, place.now)


def test_gives_up_when_the_elevator_never_leaves():
    place = hall.Hall(1.3, 2.5, size=SMALL)
    place.seconds = 1e9
    way, said, feet = goes(place, seconds=600)
    assert way.failed and place.inside is not None and place.now < 300, (way.failed, place.now)


def test_finds_its_way_again_after_it_was_stopped_in_the_middle_of_a_step():
    """You have touched the mouse, or something else came to the front."""
    place, stop = hall.Hall(1.3, 2.5, size=SMALL), [3]
    feet = Feet(place)
    walk = feet.walk

    def stops(angle, seconds):
        stop[0] -= 1
        if not stop[0]:
            walk(angle, 0.4 * seconds)
            raise HandsOff
        return walk(angle, seconds)
    feet.walk = stops
    way = lobby.Way("night", lambda text: None, place.now)
    while place.now < 260 and not place.gone and not way.failed:
        img = place.frame()
        way.see(img, place.now)
        if way.wants(place.now):
            try:
                way.step(feet, img, place.now)
            except HandsOff:
                place.advance(5)
        place.advance(0.4)
    assert stop[0] < 0 and place.gone == "night", (way.failed, place.way, feet.did)


def test_does_not_walk_around_there_forever():
    """Something pushes you back each time, say."""
    place = hall.Hall(1.3, 2.5, size=SMALL)
    go = place.go

    def pushed(angle, seconds):
        go(angle, seconds)
        if place.x > 40:
            place.x, place.z = 31.0, -1.0
    place.go = pushed
    way, said, feet = goes(place, seconds=900)
    assert way.failed and place.now < 400, (way.failed, place.now)


# ---- what it says
def test_a_report_says_how_it_went():
    """Nobody can see it otherwise when it goes wrong on another computer."""
    place = hall.Hall(1.3, 2.5, size=SMALL, stones=[(50, -40, 50, 14, 14, hall.GREY)])
    way, said, feet = goes(place)
    story, = way.story()
    assert "for nights" in story and way.failed in story, story
    assert "in at 1." in story and story.count("walk") >= 3 and story.count("turn") >= 1 and " off" in story, story
    assert way.failed and len(way.diary) > 60 and "more)" in story and len(story) < 4000, (len(way.diary), story)


def test_says_what_it_does():
    place = hall.Hall(1.3, 2.5, size=SMALL)
    states = []
    way, said, _ = goes(place, until=lambda: False)
    assert len(said) == 1 and "elevator" in said[0], said
    place = hall.Hall(1.3, 2.5, size=SMALL)
    way = lobby.Way("night", said.append, place.now)
    feet = Feet(place)
    while not place.gone:
        img = place.frame()
        way.see(img, place.now)
        states.append(way.state())
        if way.wants(place.now):
            way.step(feet, img, place.now)
        place.advance(0.4)
    assert [state for i, state in enumerate(states) if state != (states[i - 1] if i else None)] == ["Looking around", "Going to an elevator", "In the elevator"], states


def test_goes_on_when_it_was_put_out_on_the_way():
    """Such a button shows up before it is at the elevator, and goes away again."""
    place = hall.Hall(1.3, 2.5, size=SMALL)
    real = place.frame

    def frame():
        img = real().copy()
        if 108 < place.now < 113:
            hall.leave(img)
        return img
    place.frame = frame
    way, said, feet = goes(place)
    assert place.gone == "night" and place.now < 175 and "not taken" not in way.story()[0], (way.story(), place.now)


# ---- to the elevators for Christmas: a door in there leads to them, into the snow. There it goes by the planks on the ground
SIDES = sorted(hall.COMES_OUT)


def comes_out(side, x=0.0, z=0.0, turn=0.0, **more):
    """You are that far from where you come out of that door."""
    place = hall.Hall(**more)
    place.snow, (a, b), place.turn = True, hall.COMES_OUT[side], turn
    place.x, place.z = a + x, b + z
    return place


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("at", hall.SPOTS[::2])
def test_finds_its_way_to_the_elevators_for_christmas(at, side):
    place = hall.Hall(*at, size=SMALL, side=side)
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas", (way.failed, place.way, feet.did)
    assert place.now - 100 < 60, place.now
    assert len(said) == 1 and "goes to the elevator for Christmas nights by itself" in said[0], said


@pytest.mark.parametrize("side, wrong, far, late, tall, slow", [("north", 3, 1, 0, 0, 0.8), ("south", -3, 1, 0.06, 0.4, 0), ("north", 0, 1.12, 0, 0, 2.5), ("south", 0, 0.88, 0.09, -0.4, 0.8),
                                                                ("north", 0, 0.9, 0.09, 0.45, 5), ("south", 2, 1.08, 0.05, 0.2, 5)])
def test_finds_that_when_not_all_of_it_is_exact(side, wrong, far, late, tall, slow):
    """slow: so many seconds it takes until you are there."""
    place = hall.Hall(-1.5, -5.4, size=SMALL, far=far, late=late, tall=tall, side=side, slow=slow)
    way, said, feet = goes(place, "christmas", feet=Feet(place, wrong))
    assert place.gone == "christmas", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("side, far", [("north", 0.45), ("south", 0.7), ("south", 1.4), ("north", 2.2)])
def test_finds_that_on_a_phone(side, far):
    place = hall.Hall(1.3, 2.5, size=(1040, 480), far=far, side=side)
    feet = Feet(place, eight=False)
    feet.knows_turns = False
    way, said, _ = goes(place, "christmas", feet=feet)
    assert place.gone == "christmas", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("side", SIDES)
def test_finds_that_when_the_camera_looks_ahead_again_behind_that_door(side):
    """Every picture of it has the camera look the same way as before, so whether it stays like that isn't sure."""
    place = hall.Hall(1.3, 2.5, size=SMALL, side=side, keeps=False)
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("side", SIDES)
def test_looks_around_there_until_it_knows_where_it_is(side):
    place = hall.Hall(1.3, 2.5, size=SMALL, side=side)
    real = place.comes_out

    def comes_out():
        real()
        place.turn += 137                               # whatever way that is
    place.comes_out = comes_out
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("side", SIDES)
def test_others_may_stand_around_there_too(side):
    a, b = hall.COMES_OUT[side]
    people = [(a + x, b + z, colour) for x, z, colour in ((-6, 5, (60, 200, 90)), (4, 8, (30, 30, 30)), (9, 14, (240, 240, 240)), (-13, 17, (20, 160, 220)), (-3, 21, (90, 60, 200)))]
    place = hall.Hall(1.3, 2.5, size=SMALL, side=side, people=people)
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas", (way.failed, place.way, feet.did)


@pytest.mark.parametrize("light", [(1, 0.8, 0.5), (0.55, 0.8, 1), (0.35, 0.3, 0.2)], ids=["blue", "orange", "dark"])
def test_finds_that_whatever_the_light_is(light):
    place = hall.Hall(1.3, 2.5, size=SMALL, side="south", light=light)
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas", (way.failed, place.way, feet.did)


def test_goes_through_that_door_once_more_when_nothing_has_happened():
    place = hall.Hall(1.3, 2.5, size=SMALL, closed=1)
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas" and place.now < 175, (way.failed, place.way, feet.did)


def test_gives_up_when_that_door_stays_shut():
    """Christmas is over, say."""
    place = hall.Hall(1.3, 2.5, size=SMALL, closed=99)
    way, said, feet = goes(place, "christmas")
    assert way.failed and "door" in way.failed and place.now < 220, (way.failed, place.now, feet.did)


def test_gives_up_when_it_looks_all_different_behind_it():
    place = hall.Hall(1.3, 2.5, size=SMALL)
    real = place.comes_out

    def comes_out():
        real()
        place.x, place.z = 60.0, -90.0
    place.comes_out = comes_out
    way, said, feet = goes(place, "christmas")
    assert way.failed and place.now < 220 and sum(did[0] == "walk" for did in feet.did) < 45, (way.failed, place.now, feet.did)


@pytest.mark.parametrize("side, seconds", [("north", 25), ("south", 45), ("north", 110)])
def test_waits_for_that_elevator_while_somebody_else_is_in_it(side, seconds):
    """There are only two for one player, and many want to go there."""
    place = hall.Hall(1.3, 2.5, size=SMALL, side=side)
    place.taken = 120.0 + seconds
    way, said, feet = goes(place, "christmas", seconds=300)
    assert place.gone == "christmas" and place.now < 145 + seconds, (way.failed, place.now, place.way)


def test_does_not_try_forever_to_get_into_that_one():
    place = hall.Hall(1.3, 2.5, size=SMALL)
    place.counts = False
    way, said, feet = goes(place, "christmas", seconds=900)
    assert way.failed and place.now < 600, (way.failed, place.now)


def test_goes_on_from_there_when_it_was_stopped_there():
    """You have pressed Stop behind that door, and then Start."""
    place = comes_out("south", -1.2, 1.5, size=SMALL)
    way, said, feet = goes(place, "christmas")
    assert place.gone == "christmas", (way.failed, place.way, feet.did)
    assert sum(did[0] == "walk" for did in feet.did) <= 4, feet.did


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("at", [(0, 0, 0), (-3, -1, 0), (2, 1, 8), (0, -1.5, -15), (-14, 2, 8), (14, -2, 8)], ids=str)
@pytest.mark.parametrize("size", [(1280, 720), (1561, 720), (816, 638)], ids="{0[0]}x{0[1]}".format)
def test_the_planks_tell_where_you_are(side, at, size):
    place = comes_out(side, *at, size=size)
    found = lobby.on_snow(place.frame(), 7.69, side, [lobby.Spot(at[0] + 1.5, at[1] - 1.5, at[2] + 9)])
    assert found and found[0] == side and near(found[1], *at, far=1.3, much=2.6), found


@pytest.mark.parametrize("side", SIDES)
def test_the_planks_tell_how_far_you_have_got(side):
    """A step that was cut short ends somewhere on the way."""
    way = [lobby.Spot(x * (1 if side == "south" else -1), -0.12 * x, 8) for x in (0, 8.5, 17)]
    for x in 0, 4, 9, 13, 17:
        at = x * (1 if side == "south" else -1), -0.12 * x, 8
        found = lobby.on_snow(comes_out(side, *at, size=SMALL).frame(), 7.69, side, way)
        assert found and near(found[1], *at, far=0.8, much=2.1), (at, found)


@pytest.mark.parametrize("side, x, z, turn, from_", [("north", -38.7, -41.9, -9, (-28.4, -29)), ("north", -38.7, -41.9, -10, (-28.4, -28)),
                                                     ("north", -38.7, -41.9, -8, (-29.5, -28.8)), ("south", -55.5, 43, 2, (-48, 39))])
def test_where_few_planks_are_in_sight_it_goes_by_where_it_has_looked(side, x, z, turn, from_):
    """Some of them fit almost as well from beside it, with the camera turned a little."""
    way = [lobby.Spot(from_[0] + i / 3 * (x - from_[0]), from_[1] + i / 3 * (z - 1 - from_[1]), turn) for i in range(4)]
    found = lobby.on_snow(comes_out(side, x, z, turn, size=SMALL).frame(), 7.64, side, way, 8)
    assert not found or near(found[1], x, z, turn, far=2, much=4), found


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("turn", [0, *(lobby.LOOKS + half for half in (-23, 0, 23))])       # it turns the camera in steps of 45 degrees
def test_knows_there_where_you_have_come_out(side, turn):
    found = lobby.on_snow(comes_out(side, turn=turn).frame(), 7.69)
    assert found and found[0] == side and near(found[1], 0, 0, turn, far=1.2, much=2.1), found


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("x, z, turn", [(2.1, -4.6, 5), (-3, 4.6, 8), (-4.6, 1, 8)])
def test_knows_there_where_you_are_when_that_is_some_steps_from_it(side, x, z, turn):
    """What it sees is up to a stud off. That mustn't be too far from it then: after that it would look round, and right behind you the one looks like
    the other."""
    found = lobby.on_snow(comes_out(side, x, z, turn, tall=0.4).frame(), 7.69 + 0.4 - 0.04)
    assert found and found[0] == side and near(found[1], x, z, turn, far=1.6, much=2.1), found


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("x, z, turn", [(1.7, -6.1, 7), (1.7, -6.1, 32), (2.6, -7.4, 4), (3.5, -9, 12)])
def test_knows_there_where_you_are_when_the_door_was_quick(side, x, z, turn):
    """On a fast computer that lets you through at once, and then the rest of that step goes on behind it."""
    found = lobby.on_snow(comes_out(side, x, z, turn).frame(), 7.69)
    assert found and found[0] == side and near(found[1], x, z, turn, far=1.6, much=2.1), found


@pytest.mark.parametrize("side", SIDES)
def test_never_takes_it_for_another_place_there(side):
    """You come out with the camera looking ahead. When you have turned it to the side it says nothing. Only right behind you the one looks like the
    other: there it can be wrong until its first step."""
    said = {turn: lobby.on_snow(comes_out(side, turn=turn).frame(), 7.69) for turn in range(-140, 141, 20)}
    assert not [(turn, found) for turn, found in said.items() if found and not (found[0] == side and near(found[1], 0, 0, turn, far=1.2, much=4.1))], said
    assert said[140] is None and said[-140] is None


@pytest.mark.parametrize("path", [*SCREENS.values(), *OTHERS], ids=lambda path: path.stem)
def test_takes_nothing_else_of_the_game_for_that_place(path):
    assert lobby.on_snow(cv2.imread(str(path)), 7.69) is None


@pytest.mark.parametrize("at", [*[(*spot, 0) for spot in hall.SPOTS[::3]], (31, -1, 90), (45, -24, 114), (54.6, -28.3, 150), (62, -7, 90), (67, 74, 0), (97.6, 19.7, 0)], ids=str)
def test_nor_the_lobby(at):
    img = hall.Hall(*at).frame()
    assert lobby.on_snow(img, 7.69) is None


# ---- the button that is there while an elevator counts you
@pytest.mark.parametrize("size", [(1280, 720), (816, 638), (1024, 768), (1561, 720), (1920, 1017), (2560, 1377)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("big, down", [(1.0, 0.77), (0.8, 0.77), (1.2, 0.72)])
@pytest.mark.parametrize("start", [False, True], ids=["alone", "beside START"])
def test_sees_the_button_to_leave_an_elevator(size, big, down, start):
    img = hall.Hall(97.6, 19.7, size=size).frame()
    assert lobby.leave_button(img) is None
    x, y = hall.leave(img, y=down, size=big * size[1] / 720, start=start)
    found = lobby.leave_button(img)
    assert found and abs(found.center[0] - x) < 4 and abs(found.center[1] - y) < 4, found


@pytest.mark.parametrize("places", [[(690, 400, 760, 560)], [(520, 560, 700, 640)], [(560, 480, 720, 640)], [(400, 470, 581, 700), (640, 570, 900, 700)]])
@pytest.mark.parametrize("colour", [(0, 0, 255), (8, 30, 220), (20, 20, 160)])
def test_sees_that_button_in_front_of_something_red(places, colour):
    """The elevators for Christmas have red and white candy canes, and those are right behind the button."""
    img = np.full((720, 1280, 3), (210, 225, 240), np.uint8)
    for x0, y0, x1, y1 in places:
        cv2.rectangle(img, (x0, y0), (x1, y1), colour, -1)
    assert lobby.leave_button(img) is None
    x, y = hall.leave(img)
    found = lobby.leave_button(img)
    assert found and math.dist((found.x + found.w / 2, found.y + found.h / 2), (x, y)) < 3 and abs(found.w - 122) < 6


@pytest.mark.parametrize("size", [(1280, 720), (640, 480), (816, 638), (2560, 1377)], ids="{0[0]}x{0[1]}".format)
def test_sees_the_x_that_closes_a_window(size):
    img = hall.Hall(3, 1, size=size).frame()
    assert lobby.close_button(img) is None
    hall.news(img)
    found = lobby.close_button(img)
    assert found and math.dist(found.center, (size[0] / 2 + 321 * size[1] / 720, size[1] / 2 - 201 * size[1] / 720)) < 3, found


@pytest.mark.parametrize("path", OTHERS, ids=lambda path: path.stem)
def test_sees_no_such_x_anywhere_else(path):
    assert lobby.close_button(cv2.imread(str(path))) is None


@pytest.mark.parametrize("x, text, colour", [(0.2, "EXIT", (0, 0, 255)), (0.8, "EXIT", (0, 0, 255)), (0.5, "EXIT", (0, 255, 0)), (0.5, "", (0, 0, 255))])
def test_takes_no_other_button_for_that(x, text, colour):
    img = hall.Hall(97.6, 19.7).frame()
    hall.leave(img, x=x, text=text, colour=colour)
    assert lobby.leave_button(img) is None


# ---- you choose another elevator while it walks
@pytest.mark.parametrize("first, past, then", [("night", 40, "christmas"), ("night", 90, "endless"), ("endless", 60, "night"), ("christmas", 45, "endless"),
                                               ("christmas", 50, "christmas endless"), ("endless", 5, "christmas")])
@pytest.mark.parametrize("eight", [True, False], ids=["keys", "a finger"])
def test_goes_to_another_one_from_where_it_is(first, past, then, eight, monkeypatch):
    place, ways, Way = hall.Hall(*hall.SPOTS[0], size=SMALL if eight else (1040, 480), follows=not eight), [], lobby.Way
    monkeypatch.setattr(lobby, "Way", lambda *a, **how: ways.append(Way(*a, **how)) or ways[0])
    way, said, feet = goes(place, first, feet=Feet(place, eight=eight),
                           until=lambda: ways[0].spot is not None and ways[0].spot.x > past and ways[0].kind != then and not ways[0].turns_to(then))
    assert place.gone == then and not place.asked, (way.failed, place.way, feet.did)
    assert len(said) == 2 and lobby.NAMES[then] in said[1], said


def test_goes_on_to_the_first_one_from_the_snow():
    """There the ways are others, and the night begins in a moment."""
    way = lobby.Way("christmas", [].append, 100)
    way.spot, way.side = lobby.Spot(-10, -4, 0), "north"
    way.todo = list(way._way())[1:]
    before = way.todo[:]
    assert not way.turns_to("night") and way.kind == "christmas" and way.todo == before


# ---- to the elevator for Christmas Endless: from the snow a second door leads into a room, and there it goes by the bear round the way out
ENDLESS = "christmas endless"


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("at", hall.SPOTS[1::3])
def test_finds_its_way_to_the_elevator_for_christmas_endless(at, side):
    place = hall.Hall(*at, size=SMALL, side=side)
    way, said, feet = goes(place, ENDLESS)
    assert place.gone == ENDLESS and not place.asked, (way.failed, place.way, feet.did)
    assert place.now - 100 < 90, place.now
    assert len(said) == 1 and "goes to the elevator for Christmas Endless by itself" in said[0], said


@pytest.mark.parametrize("side, wrong, far, late, tall, slow", [("north", 3, 1, 0, 0, 0.8), ("south", -3, 1, 0.06, 0.4, 0), ("north", 0, 1.12, 0, 0, 2.5), ("south", 0, 0.9, 0.08, -0.4, 0.8),
                                                                ("north", 0, 0.9, 0.09, 0.45, 5), ("south", 2, 1.08, 0.05, 0.2, 5)])
def test_finds_that_one_when_not_all_of_it_is_exact(side, wrong, far, late, tall, slow):
    place = hall.Hall(-1.5, -5.4, size=SMALL, far=far, late=late, tall=tall, side=side, slow=slow)
    way, said, feet = goes(place, ENDLESS, feet=Feet(place, wrong))
    assert place.gone == ENDLESS and (not place.asked or cv2.__version__ < "5"), (way.failed, place.way, feet.did)    # nobody walks by keys with an older one


@pytest.mark.parametrize("side, far", [("north", 0.45), ("south", 0.7), ("south", 1.4), ("north", 2.2)])
def test_finds_that_one_on_a_phone(side, far):
    place = hall.Hall(1.3, 2.5, size=(1040, 480), far=far, side=side)
    feet = Feet(place, eight=False)
    feet.knows_turns = False
    way, said, _ = goes(place, ENDLESS, feet=feet)
    assert place.gone == ENDLESS and not place.asked, (way.failed, place.way, feet.did)


@pytest.mark.parametrize("wide, side, at, barred", [(768, "north", 1, 2), (768, "south", 8, 0), (854, "north", 2, 0), (854, "south", 6, 2), (986, "north", 9, 0),
                                                    (1040, "north", 2, 0), (1040, "south", 4, 2), (1120, "north", 7, 2), (1120, "south", 3, 0)])
def test_a_finger_finds_that_one_on_every_screen(wide, side, at, barred):
    """A finger only goes by the middle of the picture, and in front of the second door no planks are left in that. barred: so often that door is shut."""
    place = hall.Hall(*hall.SPOTS[at], size=(wide, 480), side=side, barred=barred, follows=True)
    way, said, _ = goes(place, ENDLESS, seconds=400, feet=Feet(place, eight=False))
    assert place.gone == ENDLESS and not place.asked, (way.failed, place.way, list(way.diary)[-20:])


@pytest.mark.parametrize("side, speed, cut, late, seed", [("north", 16, 0.4, 0.05, 1), ("south", 24, 0.6, 0.05, 2), ("north", 24, 0.4, 0.15, 3), ("south", 16, 0.4, 0.05, 4)])
def test_finds_that_one_on_a_computer_that_stutters(side, speed, cut, late, seed):
    place = hall.Hall(1.3, 2.5, size=SMALL, side=side, speed=speed)
    way, said, feet = goes(place, ENDLESS, seconds=400, feet=Uneven(place, cut, late, seed))
    assert place.gone == ENDLESS, (way.failed, place.way, feet.did)


@pytest.mark.parametrize("side", SIDES)
def test_finds_that_one_when_the_camera_looks_ahead_again_behind_each_door(side):
    place = hall.Hall(1.3, 2.5, size=SMALL, side=side, keeps=False)
    way, said, feet = goes(place, ENDLESS)
    assert place.gone == ENDLESS, (way.failed, place.way, feet.did)


@pytest.mark.parametrize("stays", [False, True], ids=["its X closes it", "its X does nothing"])
def test_goes_on_when_the_shop_in_there_has_opened(stays, monkeypatch):
    """It opens as long as you stand too near to it, in front of all that, and closes when you have left."""
    monkeypatch.setitem(lobby.LIFTS[ENDLESS], lobby.ROOM, ((15, -6), (33, -33.5)))
    place = hall.Hall(size=SMALL, stays=stays)
    place.room = True
    way, said, feet = goes(place, ENDLESS)
    assert place.asked and place.gone == ENDLESS, (way.failed, place.way, feet.did)
    assert len(place.clicks) == (2 if stays else 1), place.clicks


@pytest.mark.parametrize("stays", [False, True], ids=["its X closes it", "its X does nothing"])
def test_a_finger_does_nothing_while_that_shop_is_open(stays, monkeypatch):
    """It would swipe on what is sold there. So when the X does nothing it stops."""
    monkeypatch.setitem(lobby.LIFTS[ENDLESS], lobby.ROOM, ((15, -6), (33, -33.5)))
    place, moved = hall.Hall(size=(1040, 480), stays=stays, follows=True), []
    place.room, go, rotate = True, place.go, place.rotate
    monkeypatch.setattr(place, "go", lambda *how: (moved.append(place.shop), go(*how)))
    monkeypatch.setattr(place, "rotate", lambda *how: (moved.append(place.shop), rotate(*how)))
    way, said, feet = goes(place, ENDLESS, feet=Feet(place, eight=False))
    assert place.asked and moved and not any(moved), (moved, feet.did)
    assert "can't close" in way.failed if stays else place.gone == ENDLESS, (way.failed, feet.did)


def test_goes_through_the_second_door_once_more_when_nothing_has_happened():
    place = hall.Hall(1.3, 2.5, size=SMALL, side="south", barred=1)
    way, said, feet = goes(place, ENDLESS)
    assert place.gone == ENDLESS, (way.failed, place.way, feet.did)


def test_gives_up_when_the_second_door_stays_shut():
    place = hall.Hall(1.3, 2.5, size=SMALL, side="south", barred=99)
    way, said, feet = goes(place, ENDLESS, seconds=400)
    assert way.failed and "door" in way.failed, (way.failed, place.now, feet.did)


@pytest.mark.parametrize("seconds", [10, 45, 110])
def test_waits_for_the_only_one_there_is_while_somebody_else_is_in_it(seconds):
    place = hall.Hall(1.3, 2.5, size=SMALL, side="south")
    place.taken = 140.0 + seconds
    way, said, feet = goes(place, ENDLESS, seconds=400)
    assert place.gone == ENDLESS and place.now < 170 + seconds, (way.failed, place.now, place.way)


def test_does_not_try_forever_to_get_into_that_only_one():
    place = hall.Hall(1.3, 2.5, size=SMALL, side="south")
    place.counts = False
    way, said, feet = goes(place, ENDLESS, seconds=900)
    assert way.failed and place.now < 700, (way.failed, place.now)


@pytest.mark.parametrize("at", [(0, 0, 0), (1.5, -1, 10), (20, -20, -6), (26, -27, 0)], ids=str)
def test_goes_on_from_that_room_when_it_was_stopped_there(at):
    place = hall.Hall(size=SMALL)
    place.room, (place.x, place.z, place.turn) = True, at
    way, said, feet = goes(place, ENDLESS)
    assert place.gone == ENDLESS, (way.failed, place.way, feet.did)
    assert sum(did[0] == "walk" for did in feet.did) <= 6, feet.did


@pytest.mark.parametrize("at", [(0, 0, 0), (0, 0, -30), (0, 0, 30), (8, -8, 0), (19, -19, 8), (27, -28, 0), (27, -28, -12), (-9, 2, 5)], ids=str)
@pytest.mark.parametrize("size", [(1280, 720), (1561, 720), (816, 638), (640, 480), (1920, 1017)], ids="{0[0]}x{0[1]}".format)
def test_the_bear_tells_where_you_are(at, size):
    place = hall.Hall(size=size)
    place.room, (place.x, place.z, place.turn) = True, at
    x, z, turn = at
    found = lobby.in_room(place.frame(), 7.69, [lobby.Spot(x + 2.5, z - 2, turn + 6)], 12)
    assert found and near(found, *at, far=2.7, much=3), found


def test_the_bear_tells_it_on_real_pictures_too():
    """Taken 8 and 27 studs beside where you come in, and as many behind that."""
    for name, at in ("lobby_room_1", (8, -8)), ("lobby_room_2", (27.2, -27.6)):
        found = lobby.in_room(cv2.imread(str(SCREENS[name])), 7.69)
        assert found and near(found, *at, 0, far=2, much=3.1), (name, found)


@pytest.mark.parametrize("path", [*(path for name, path in SCREENS.items() if "room" not in name), *OTHERS], ids=lambda path: path.stem)
def test_takes_nothing_else_of_the_game_for_that_bear(path):
    if "room" not in path.stem:
        assert lobby.in_room(cv2.imread(str(path)), 7.69) is None
