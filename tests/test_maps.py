"""The maps of the nights that it knows: finding out which one it is and how the camera stands, and what it does with that."""
import math
import sys
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import bot as B, camera, endless, maps  # noqa: E402
from looter.plans import LESS_SEEN, MAPS  # noqa: E402
from practice import Endless, Practice  # noqa: E402
from test_sides import TWO, _chat, _in_a_match, go_on, play, turned, you_turn  # noqa: E402

RED = dict(drawn=(24, 16, 52), on=(46, 34, 28))


def colours(one):
    """What its path and its floor look like."""
    floor = 170, 160, 150
    b, g, r = np.log2(np.array(floor) + 3.0)
    bright, red, blue = (b + g + r) / 3 + one.looks[0], r - g + one.looks[1] / 1.5, b - (r + g) / 2 + one.looks[2] / 1.5
    rest = bright - blue / 3
    return dict(drawn=tuple(int(v) for v in 2 ** np.array([bright + 2 * blue / 3, rest - red / 2, rest + red / 2]) - 3), on=floor)
START = {"Game 1, Night 1": 60, "Game 1, Night 2": 325, "Game 1, Night 3": 39, "Game 2, Night 1": 22, "Game 2, Night 2": 34,
         "Game 2, Night 4": 96, "Christmas 1-1": 286, "Christmas 1-3": 40, "Christmas 1-5": 145, "Christmas 2-3": 120,
         "Game 1, Night 4": 323, "Game 1, Night 5": 105, "Game 1, Night 6": 31, "Game 2, Night 3": 309, "Game 2, Night 5": 28,
         "Game 2, Night 6": 126, "Christmas 1-2": 102, "Christmas 1-4": 104, "Christmas 2-1": 137, "Christmas 2-2": 250,
         "Christmas 2-4": 169, "Christmas 2-5": 182}    # where the game makes you look
EACH = pytest.mark.parametrize("one", MAPS, ids=lambda one: one.name)


class Night(Practice):
    """One of those maps. You look about where the game makes you look."""
    TILES = 2.0                                         # the light squares of a floor are so many times as bright as the mean, and that as the dark ones
    WOOD, RIM = (60, 78, 96), 1.35                      # what the path lies on where that is higher than the floor, and how much wider it is

    def __init__(self, one, beside=7.0, **more):
        self.one = one
        self.WALL = max(110.0, 5 + max(math.hypot(*p) for way in one.ways for p in way))
        more = {**colours(one), **more}
        super().__init__([[(x, -z) for x, z in way] for way in one.ways], **more)
        self.yaw = START[one.name] + beside
        if one.shown:                                   # what is to be seen of the path isn't all of it, and lies a bit beside where they walk
            self.ground[:] = more["on"]
        if one.squares:
            light = (np.indices((1024, 1024)) / 511 - 1) * self.WALL // one.squares % 2
            much = np.where(light[0] == light[1], self.TILES, 1 / self.TILES)
            self.ground = np.uint8(np.clip((self.ground + 3.0) * much[..., None] - 3, 0, 255))
        for piece in one._pieces((one.shown or one.ways) + one.more):      # the game's have square ends or pointed ones, and no round ones
            cv2.fillPoly(self.ground, [np.int32((piece * (1, -1) / self.WALL + 1) * 511)], self.drawn)

    def frame(self):
        """Where walls hide the path they hide the enemies as well."""
        every = self.enemies
        self.enemies = [one for one in every if not self._behind(*self.along(*one[:2]))]
        img, self.enemies = super().frame(), every
        return img

    def _behind(self, x, z):
        near = lambda a, b: math.dist((x, -z), np.array(a) + np.clip(np.dot((x - a[0], -z - a[1]), np.subtract(b, a)) / np.sum(np.subtract(b, a) ** 2), 0, 1)
                                      * np.subtract(b, a))
        on = lambda ways: any(near(a, b) < self.one.half for way in ways for a, b in zip(way, way[1:]))
        return bool(self.one.shown) and on(self.one.ways) and not on(self.one.shown)

    def _high(self):
        return super()._high() + self.one.begin

    def _up(self, x, z):
        return self.one.up(x, -z) if self.one.ups else 0.0

    def _paint(self, img, x, z, floor):
        """What lies higher than the floor: a column for each stud of it, the furthest first."""
        super()._paint(img, x, z, floor)
        if not self.one.ups:
            return
        x, z = (part.ravel() + 0.5 for part in np.meshgrid(*2 * [np.arange(-self.WALL, self.WALL)]))
        x, z = (part[self._deck(x, z) > 0.05] for part in (x, z))
        ring, eye = np.array([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)])[..., None] + (x, z), self._camera()[0]
        ups, path = self._up(ring[:, 0], ring[:, 1]), self.one.is_path(x, -z)
        for i in np.argsort(-np.hypot(x - eye[0], z - eye[2])).tolist():
            top, foot = ([self.to_screen(a, up * high, b) for a, b, up in zip(*ring[..., i].T, ups[:, i])] for high in (1, 0))
            if all(top + foot):
                top, foot = (np.int32([at[:2] for at in part]) for part in (top, foot))
                cv2.fillConvexPoly(img, cv2.convexHull(np.vstack([top, foot])), [round(0.7 * v) for v in self.WOOD])
                cv2.fillConvexPoly(img, top, self.drawn if path[i] else self.WOOD)

    def _deck(self, x, z):
        """How high above the floor what the path lies on is there."""
        return np.where(self._beside(x, z) < self.one.half + self.RIM, self._up(x, z), 0.0)

    def _beside(self, x, z):
        """How far these places are from the middle of the path."""
        out = np.full(np.shape(x), np.inf)
        for a, b in ((a, b) for path in self.paths for a, b in zip(path, path[1:])):
            along = np.clip(((x - a[0]) * (b - a)[0] + (z - a[1]) * (b - a)[1]) / ((b - a) @ (b - a)), 0, 1)
            out = np.minimum(out, np.hypot(a[0] + along * (b - a)[0] - x, a[1] + along * (b - a)[1] - z))
        return out

    def to_floor(self, sx, sy):
        """That, unless what the path lies on is in front of it."""
        spot = super().to_floor(sx, sy)
        if spot and self.one.ups:
            eye, part = self._camera()[0], np.linspace(0, 1, 200)
            if (self._deck(*(eye[i] + (at - eye[i]) * part for i, at in zip((0, 2), spot))) > eye[1] * (1 - part)).any():
                return None
        return spot

    def free(self, spot):
        return (super().free(spot) and self.one.away(spot[0], -spot[1]) > self.one.half + 0.8
                and not self.one.is_path(spot[0], -spot[1]).any())

    def off(self, view, far=60):
        """How far most of the path is from where that view has it in the picture, as a fraction of its height. far: only what is nearer, if anything is."""
        out = []
        for way in self.one.ways:
            for a, b in zip(way, way[1:]):
                for t in np.linspace(0, 1, 9):
                    x, z = np.array(a) + (np.array(b) - a) * t
                    up = float(self._up(x, -z))
                    real = self.to_screen(x, up, -z)
                    if real and real[2] < far and 0 < real[0] < self.w and 0.2 * self.h < real[1] < self.h:
                        at = view.on_screen(x, z, (self.h, self.w), up)
                        out.append(math.hypot(at[0] * self.w - real[0], at[1] * self.h - real[1]) / self.h)
        if len(out) < 5 and far < 130:
            return self.off(view, 130)
        assert len(out) >= 5
        return float(np.quantile(out, 0.8))


def look(world, **more):
    img = world.frame()
    return maps.find(img, MAPS, camera.tilt(camera.upright(img)), **more)


# ---- finding it
@EACH
@pytest.mark.parametrize("size, beside, down, back", [((801, 599), -13, 19, 18), ((958, 599), -5, 24, 16), ((1280, 720), 6, 28, 13),
                                                      ((1920, 1009), 13, 22, 19)], ids=["small", "half a screen", "medium", "large"])
def test_finds_the_map_and_how_the_camera_stands(one, size, beside, down, back):
    world = Night(one, beside, size=size, down=down, back=back)
    found = look(world)
    assert found and found[0] is one and world.off(found[1]) < 0.03, (found, found and world.off(found[1]))


@EACH
def test_does_so_with_units_and_enemies_in_front(one):
    world = Night(one, 8)
    x, z, worth = one.places()
    world.units = [{"x": x[i], "z": -z[i], "slot": "1", "level": 1} for i in np.argsort(-worth)[::9][:8]]
    world.advance(25)
    found = look(world)
    assert found and found[0] is one and world.off(found[1]) < 0.06, (found, found and world.off(found[1]))


@pytest.mark.parametrize("name", ["frames/match_5f0708.png", "screens/match_night_1x.jpg", "screens/match_night_15x.jpg"])
def test_finds_it_on_real_pictures(name):
    """Game 1, Night 1 at its start and with units and enemies on it. The corner of the path is where it was seen by eye."""
    img = cv2.imread(str(ROOT / "tests" / name))
    one, view = maps.find(img, MAPS, camera.tilt(camera.upright(img)))
    corner = {"match_night_15x.jpg": (0.262, 0.462)}.get(Path(name).name, (0.352, 0.402))
    x, y, _ = view.on_screen(*one.ways[0][2], img.shape)
    assert (False, 1, 1) in one.nights and math.hypot(x - corner[0], y - corner[1]) < 0.03, (one.name, x, y, view)


def test_does_not_find_one_where_there_is_none():
    """Other maps, the lobby, the page for picking a night, and a black picture."""
    for world in (Practice([[(-40, 45), (-15, 20), (40, 24)]]), Practice([[(-32, 50), (-32, 16), (10, 16), (10, 39)]], **RED), Endless(-42)):
        assert look(world) is None
    night_1 = "match_night_1x", "match_night_15x", "end_lost_1", "end_lost_2"             # it is behind the end screen, too
    for img in [cv2.imread(str(p)) for p in sorted((ROOT / "tests" / "screens").glob("*.jpg")) if p.stem not in night_1]:
        found = maps.find(img, MAPS, camera.tilt(camera.upright(img)), maps.SURER)       # nobody has said which night it is
        assert found is None, found
    assert maps.find(np.zeros((720, 1280, 3), np.uint8), MAPS) is None


@EACH
def test_finds_it_again_after_the_camera_has_turned(one):
    world, (x, z) = Night(one), one.middle
    view = look(world)[1]
    assert one.find(world.frame(), view) is view
    world.yaw = math.degrees(math.atan2(x, -z)) + (25 if START[one.name] < math.degrees(math.atan2(x, -z)) % 360 else -25)
    again = one.find(world.frame(), view)
    assert again is not view and world.off(again) < 0.03, world.off(again)
    black = np.zeros((720, 1280, 3), np.uint8)             # something in front of it goes away again, but not if it has just turned
    assert one.find(black, view) is view and one.find(black, view, False) is None


@EACH
def test_the_best_places_are_next_to_the_path(one):
    x, z, worth = one.places()
    away = np.array([one.away(*p) for p in zip(x, z)])
    assert away.min() >= one.half + 1 and np.median(away[worth >= 0.9]) < 9 and len(x) > 100
    if one.floor:
        assert all(any(x0 <= a <= x1 and z0 <= b <= z1 for x0, z0, x1, z1 in one.floor) for a, b in zip(x, z))


def test_a_way_can_turn_by_more_or_less_than_90_degrees():
    """The edges on both sides of such a corner go on until they meet. The other corners and the ends are square."""
    one = maps.Map("", ways=(((-20, 30), (-20, 0), (20, 0), (0, 20)),), looks=(1, 1, 1), half=2)
    tip = 20 + 2 * (1 + math.sqrt(2))                   # as far out as that, and inside it is as far from the corner
    on = [(-21.9, -1.9), (-21.9, 31.9), (tip - 0.1, -1.95), (15, 1.9), (0, 22.7), (-2.7, 20)]
    beside = [(-22.1, 0), (-20, 32.1), (tip + 0.1, -1.95), (tip - 0.3, -1.6), (14.9, 2.2), (14, 2.1), (0, 22.9), (-2.9, 20)]
    assert one.is_path(*np.transpose(on)).all() and not one.is_path(*np.transpose(beside)).any()
    within, beside = one.edges(0.5)
    assert np.allclose(np.hypot(*(within - beside)), 1) and one.is_path(*within).all() and not one.is_path(*beside).any()
    x, z, worth = one.places()
    away = np.abs(x + z - 20) / math.sqrt(2) - 2        # how far they are from the edges of the slanted piece
    assert maps.BESIDE <= away[(x > 4) & (x < 16) & (z > 4)].min() < maps.BESIDE + 1.5 and len(x) > 100


# ---- a path that isn't flat
RAISED = maps.Map("", ways=(((-30, 30), (-30, 0), (-24, 0), (-10, 0), (10, 0), (10, -20)),), looks=(-1.75, 3.6, -1.55),
                  ups=((5, 5, 5, 0, 0, 0),), begin=8.0)


def test_a_path_can_lie_higher_than_the_floor():
    """It comes in high above it, goes down on a ramp and is flat from there on. Where only its height changes it has no corner."""
    x, z = np.transpose([(-30, 20), (-27.5, 10), (-27, 1), (-17, 2), (-13.5, -3), (0, 1), (10, -10), (14, -30)])
    assert RAISED.up(x, z) == pytest.approx([5, 5, 5, 2.5, 1.25, 0, 0, 0])
    assert np.array_equal(RAISED.pieces, maps.Map("", ways=(((-30, 30), (-30, 0), (10, 0), (10, -20)),)).pieces)
    within, beside = RAISED.edges(0.5)
    assert np.allclose(np.hypot(*(within - beside)[:2]), 1) and np.array_equal(within[2], beside[2])       # what is beside it is seen past its edge
    assert np.allclose(within[2], RAISED.up(*within[:2]), atol=0.01) and {0, 5} < set(within[2].tolist())
    x, z, worth = RAISED.places()
    assert len(x) > 100 and not RAISED.is_path(x, z).any()                      # units stand on the floor, as on every other map


@pytest.mark.parametrize("one", [one for one in LESS_SEEN if one.ups], ids=lambda one: one.name)
def test_nothing_stands_on_what_a_raised_path_lies_on(one):
    """That is wider than the path, and the game lets nobody stand there."""
    x, z, _ = one.places()
    deck = Night(one)._deck
    top = next(place for way, ups in zip(one.ways, one.ups) for place, up in zip(way, ups) if up)
    assert len(x) > 100 and deck(top[0], -top[1]) > 4 and not deck(x, -z).any()


@pytest.mark.parametrize("dark", [True, False], ids=["before the lamps are on", "after that"])
@pytest.mark.parametrize("name, turned", [("Christmas 2-1", (60, 90, 270)), *((f"Christmas 2-{i}", (60, 90, 120, 180)) for i in (2, 4, 5))])
def test_follows_the_camera_where_the_path_is_raised(name, turned, dark):
    """The path looks like the wood that it lies on until the lamps are on, and only what is on the floor tells where it is."""
    one = next(one for one in LESS_SEEN if one.name == name)
    world, wrong = Night(one, 0), {}
    if dark:
        world.WOOD = world.drawn
    img, began = world.frame(), world.yaw
    fits, view, _ = maps.nearest(img, [one], camera.tilt(camera.upright(img)))[0]
    assert fits > maps.SAID and world.off(view) < 0.03
    for turn in turned:
        world.yaw = (began + turn) % 360
        if (off := world.off(one.find(world.frame(), view))) >= 0.045:
            wrong[turn] = off
    assert not wrong


def test_what_a_house_hides_tells_nothing():
    """The path goes on there, and no unit can stand on it. But looking for its edges there made the camera seem to stand somewhere else."""
    one = replace(RAISED, unseen=((5, -30, 15, -5),))
    x, z, _ = one.edges(0.5)[0]
    assert ((RAISED.edges(0.5)[0][0] > 5) & (RAISED.edges(0.5)[0][1] < -5)).any() and not ((x > 5) & (z < -5)).any() and len(x) > 50
    assert one.is_path(10.0, -15.0).any() and np.array_equal(one.pieces, RAISED.pieces)


@pytest.mark.parametrize("turn, down, back", [(200, 19, 18), (270, 24, 13), (330, 28, 16)])
def test_sees_what_lies_higher_where_the_camera_has_it(turn, down, back):
    """And you begin on a heap of presents: so the camera is higher up as well."""
    world = Practice([], size=(1280, 720), down=down, back=back)
    world.yaw, world._high = turn, lambda: RAISED.begin
    view = maps.Stands(*maps.stand(*np.radians([turn, down]), back, camera.HEAD + RAISED.begin), behind=back * math.cos(math.radians(down)))
    points, seen = RAISED.edges(0.5)[0], maps.Seen(world.frame())
    there, some = seen.places(points, view.turned())[0], 0
    for (x, z, up), dot in zip(points.T.tolist(), there.tolist()):
        real = world.to_screen(x, up, -z)
        if dot < seen.w * seen.h:
            assert abs(dot % seen.w - real[0] / 2) < 1.01 and abs(dot // seen.w - real[1] / 2) < 1.01, (x, z, up)
            at = view.on_screen(x, z, (720, 1280), up)
            assert (at[0] * 1280, at[1] * 720) == pytest.approx(real[:2], abs=0.1)
            some += up > 0
    assert some > 10
    eye = view.eye(RAISED.begin)
    assert (eye.down, eye.back, eye.high) == pytest.approx((down, back, view.high))         # it turns around your head, wherever that is
    assert eye.behind == pytest.approx(view.behind) and eye.high == pytest.approx(world._camera()[0][1])


@pytest.mark.parametrize("name", ["Game 1, Night 1", "Christmas 1-1", "Christmas 2-3"])
def test_heights_of_nothing_change_nothing(name):
    """To the last bit: on PCs all maps are flat, and there it has to go on seeing exactly what it did."""
    one = next(one for one in MAPS if one.name == name)
    world, flat = Night(one), replace(one, ups=tuple((0,) * len(way) for way in one.ways))
    img = world.frame()
    (fits, view, _), (same, other, _) = (maps.nearest(img, [which], camera.tilt(camera.upright(img)))[0] for which in (one, flat))
    assert fits == same and view == other and view.eye() == other.eye(0.0) and np.array_equal(one.places(), flat.places())


# ---- playing on it
@EACH
@pytest.mark.parametrize("size", [(801, 599), (1280, 720)], ids=["small", "medium"])
def test_the_first_unit_is_down_early_and_next_to_the_path(monkeypatch, one, size):
    """Before anybody comes out, and without looking round."""
    world = play(monkeypatch, Night(one, money=600, size=size), 7)
    assert world.units and one.away(world.units[0]["x"], -world.units[0]["z"]) < 10, world.said
    assert len(turned(world)) <= 1 and any("knows this map" in text for _, text in world.said), world.said


@pytest.mark.parametrize("name, size, beside", [("Game 2, Night 1", (958, 1009), -18), ("Christmas 1-3", (1280, 720), 120)],
                         ids=["half a screen", "you look the other way at START"])
def test_turns_to_the_path_of_a_map_that_it_knows(monkeypatch, name, size, beside):
    """In half a screen there are too few good places where the game makes you look, and you can have turned the camera before START."""
    one = next(one for one in MAPS if one.name == name)
    world = play(monkeypatch, Night(one, beside, money=600, size=size), 10)
    assert world.units and len(turned(world)) == 1, world.said


class OneWayFirst(Night):
    """No enemy takes a way before the wave that the map says, as in the game."""

    def _step(self, dt):
        super()._step(dt)
        early = [way for way, since in zip(self.paths, self.one.since) if self.wave < since]
        self.enemies = [one for one in self.enemies if not any(one[0] is way for way in early)]


@pytest.mark.parametrize("beside", [0, -60, 120])
def test_the_first_units_go_where_the_first_waves_walk(monkeypatch, beside):
    """A player lost this night five times out of five, on Easy: the first unit and the third one stood beside the way that nobody takes before
    the third wave."""
    one = next(one for one in MAPS if one.name == "Christmas 1-3")
    world = OneWayFirst(one, beside, money=1000, income=40)
    reached = lambda: [sum(world.reaches(u, way) > 10 for u in world.units) for way in (0, 1)]
    play(monkeypatch, world, 60, lambda: world.wave == 2)
    assert reached()[0] == len(world.units) >= 2, (reached(), world.units, world.said)                 # one can be good for both of them
    go_on(world, 60, lambda: world.wave == 3)
    assert reached()[1] >= 1, (reached(), world.units, world.said)               # they come there now
    go_on(world, 60, lambda: world.wave == 6)
    assert min(reached()) >= 3, (reached(), world.units, world.said)


@pytest.mark.parametrize("name", ["Game 1, Night 1", "Game 1, Night 3"])
def test_looks_for_the_map_again_after_it_has_turned(monkeypatch, name):
    """START was pressed in the middle of a night, so nothing says which one it is, and the camera looks at a wall."""
    one = next(one for one in MAPS if one.name == name)
    world = Night(one, 180, money=600, income=20)
    play(monkeypatch, world, 40, until=lambda: world.bot.match and world.bot.match.map)
    assert world.bot.match.map is one and turned(world), world.said


def reached(one, units):
    """How much of each way these units at (x, z) reach together."""
    x, z, _ = one.places()
    return one.shares()[:, [int(np.hypot(x - a, z - b).argmin()) for a, b in units]].sum(axis=1)


@EACH
def test_the_next_unit_is_for_the_way_that_needs_it_most(one):
    """With two ways apart all units went to the nearer one, and whatever came the other way got through."""
    (x, z, _), units = one.places(), []
    for n in range(1, 9):
        i = int(np.argmax(np.where([all(np.hypot(a - c, b - d) > 4 for c, d, _ in units) for a, b in zip(x, z)], one.worth(units), 0)))
        units.append((float(x[i]), float(z[i]), 1))
        have = reached(one, [unit[:2] for unit in units])
        assert n % len(one.ways) or have.min() > 0.6 * have.max(), (n, have)
    assert have.min() > 3


def _placed(one, near, many=8):
    """Where so many units go, one after the other, when they stand that near to the entrance."""
    (x, z, _), units = one.places(), []
    for _ in range(many):
        free = [all(np.hypot(a - c, b - d) > 4 for c, d, _ in units) for a, b in zip(x, z)]
        i = int(np.argmax(np.where(free, one.worth(units, None, near), 0)))
        units.append((float(x[i]), float(z[i]), 1))
    return [unit[:2] for unit in units]


def _meets(one, units, far=20.0):
    """After how many studs the enemies on each way come close to one of these units at (x, z)."""
    out = []
    for way in one.ways:
        walked, first = 0.0, math.inf
        for a, b in zip(way, way[1:]):
            for t in np.arange(0, 1, 0.5 / math.dist(a, b)):
                x, z = np.array(a) + (np.array(b) - a) * t
                if first == math.inf and any(math.dist((x, z), unit) < far for unit in units):
                    first = walked + t * math.dist(a, b)
            walked += math.dist(a, b)
        out.append(first)
    return out


@pytest.mark.parametrize("one", MAPS + LESS_SEEN, ids=lambda one: one.name)
def test_units_nearer_to_the_entrance_meet_the_enemies_sooner(one):
    """And they don't reach much less of the ways all the same: a night isn't won sooner that is lost."""
    before, *nearer = (_placed(one, near) for near in range(one.nearer + 1))
    for units in nearer:
        assert np.mean(_meets(one, units)) <= np.mean(_meets(one, before)) + 1, (_meets(one, units), _meets(one, before))
        assert (reached(one, units) > 0.2 * reached(one, before)).all(), (reached(one, units), reached(one, before))
    assert one.name != "Game 1, Night 1" or np.mean(_meets(one, nearer[0])) < np.mean(_meets(one, before)) - 20


def _goes(bot, how, health=1.0, **more):
    """A night on a map that it knows is over, and that was left of the base."""
    hurt = [(60.0, health)] if health is not None and health < 1 else []
    bot.last, bot.match = B.Match(0.0, map=MAPS[0], units=[1] * 5, **{"health": health, "hurt": hurt, "wave": 15, "total": 15, **more}), None
    bot._count(how)
    bot.match, bot.last = B.Match(0.0, map=MAPS[0], units=[1] * 5), None
    return bot._nearer()


def test_places_nearer_to_the_entrance_once_a_night_went_well(monkeypatch):
    """That makes the nights shorter: a wave is over when its last enemy is down. When the base loses health, it goes back again and stays
    there for a while."""
    bot = play(monkeypatch, Night(MAPS[0], money=600), 1).bot
    assert [_goes(bot, "wins") for _ in range(3)] == [1, 2, 2]
    assert _goes(bot, "wins", 0.9) == 1
    assert [_goes(bot, "wins") for _ in range(maps.PATIENCE + 1)] == [1] * (maps.PATIENCE - 1) + [2, 2]
    assert [_goes(bot, "losses", 0.0) for _ in range(3)] == [1, 0, 0]
    assert {_goes(bot, "wins") for _ in range(40)} == {0}


def test_only_goes_nearer_when_it_knows_that_it_went_well(monkeypatch):
    bot = play(monkeypatch, Night(MAPS[0], money=600), 1).bot
    assert _goes(bot, "wins", None) == 0                # the health couldn't be read
    assert _goes(bot, "wins", joined=True) == 0         # somebody else had begun that night
    bot.cfg["place"] = "middle"
    assert _goes(bot, "wins") == maps.MIDDLE            # you have chosen that
    bot.cfg["place"] = ""
    assert _goes(bot, "wins") == 2                      # it has kept count all the same
    bot.level = "Hard"
    assert _goes(bot, "wins", None) == 0                # another difficulty is another night


def test_an_easy_night_begins_near_the_entrance(monkeypatch):
    """It is won anyway, so all that counts there is how long it takes. Until the base loses health."""
    bot = play(monkeypatch, Night(MAPS[0], money=600), 1).bot
    for bot.level, step in ("Easy", MAPS[0].nearer), ("Medium", 0), ("Hard", 0), ("Nightmare", 0):
        bot.match = B.Match(0.0, map=MAPS[0], units=[1] * 5)
        assert bot._nearer() == step, bot.level
    bot.level = "Easy"
    assert _goes(bot, "wins", 0.9) == MAPS[0].nearer - 1


def test_a_place_that_you_prefer_counts_from_the_first_unit_on(monkeypatch):
    bot = play(monkeypatch, Night(MAPS[0], money=600), 1).bot
    for bot.cfg["place"], step, hurt in ("start", MAPS[0].nearer, 0), ("middle", maps.MIDDLE, maps.MIDDLE), ("end", maps.EXIT, maps.EXIT):
        for bot.level in "Easy", "Nightmare":
            bot.match = B.Match(0.0, map=MAPS[0], units=[])
            assert bot._nearer() == step
            bot.match.hurt.append((50.0, 0.9))           # from then on the next ones help further back
            assert bot._nearer() == hurt
    before = dict(bot.nears)
    assert _goes(bot, "wins") == maps.EXIT and bot.nears == before               # that says nothing about places further to the front


@pytest.mark.parametrize("one", MAPS + LESS_SEEN, ids=lambda one: one.name)
def test_the_middle_of_a_night_is_where_units_reach_most(one):
    there = [(float(one.places()[0][7]), float(one.places()[1][7]), 2)]
    assert np.array_equal(one.worth([], 3, maps.MIDDLE), one.worth([], 3)) and np.array_equal(one.worth(there, 3, maps.MIDDLE), one.worth(there, 3))


def _along(one, units, far=12):
    """How far along the ways the pieces are that these units reach, on average: 0 is where the enemies come in, and 1 where they go out."""
    out = [at[np.min([np.hypot(x - a, z - b) for a, b in units], axis=0) < far] / long for x, z, at, long in one._steps]
    return np.mean(np.concatenate(out))


@pytest.mark.parametrize("one", MAPS + LESS_SEEN, ids=lambda one: one.name)
def test_units_can_stand_nearer_to_the_exit(one):
    before, after = _placed(one, 0), _placed(one, maps.EXIT)
    assert _along(one, after) >= _along(one, before) - 0.03, (_along(one, after), _along(one, before))
    assert (reached(one, after) > 0.15 * reached(one, before)).all(), (reached(one, after), reached(one, before))
    assert one.name != "Christmas 1-1" or _along(one, after) > _along(one, before) + 0.1, (_along(one, after), _along(one, before))


def test_stands_where_you_want_it_to(monkeypatch):
    along = {}
    for wish in "start", "middle", "end":
        world = Night(MAPS[0], money=600, income=60, caps=(8, 4))
        play(monkeypatch, world, 45, place=wish)
        along[wish] = _along(MAPS[0], [(u["x"], -u["z"]) for u in world.units])
    assert along["start"] < along["middle"] - 0.05 and along["middle"] < along["end"] - 0.05, along


def test_the_first_units_of_a_night_stand_where_they_reach_most(monkeypatch):
    """Until they are down the first enemies may already have come past the entrance. And when the base loses health all the same, the
    next units help further back."""
    one, spots = MAPS[0], {}
    for near in 0, 1:
        world = Night(one, money=600, income=60, caps=(8, 4))
        bot = play(monkeypatch, world, 0).bot
        bot.nears = {(one.name, None): [near, 0, 1]}
        go_on(world, 45)
        spots[near] = [(u["x"], -u["z"]) for u in sorted(world.units, key=lambda u: u["born"])]
    first = B.FIRST_ONES
    assert np.allclose(spots[0][:first], spots[1][:first], atol=2.5), spots
    assert _meets(one, spots[1])[0] < _meets(one, spots[0])[0] - 20, (spots, world.said)
    assert bot._nearer() == 1 and "units nearer to the entrance on Game 1, Night 1, None: step 1, 0 good nights in a row" in bot.story()[0]
    bot.match.hurt.append((50.0, 0.9))
    assert bot._nearer() == 0


@pytest.mark.parametrize("beside", [-25, 7, 40])
def test_the_first_units_stand_where_they_come_by_first(monkeypatch, beside):
    """Units reach further than it thought. So on Christmas 1-1 a place by the exit was as good as the one in the middle of all the turns, and
    nearer to the camera. Nothing stopped the first enemies before the very end then: a player with two cheap units lost 102 nights out of 168."""
    one = next(one for one in MAPS if one.name == "Christmas 1-1")
    world = play(monkeypatch, Night(one, beside, money=600), 9)
    first = [_meets(one, [(u["x"], -u["z"])])[0] for u in world.units][:2]
    assert len(first) == 2 and max(first) < 40, (first, world.units, world.said)


@EACH
@pytest.mark.parametrize("beside", [-12, 5])
def test_all_units_reach_the_path(monkeypatch, one, beside):
    world = play(monkeypatch, OneWayFirst(one, beside, money=600, income=60, caps=(8, 4), reach=11), 70)
    away = [round(one.away(u["x"], -u["z"]), 1) for u in world.units]
    assert len(world.units) >= 8 and max(away) < 11 and np.median(away) < 8, (away, world.said)
    have = reached(one, [(u["x"], -u["z"]) for u in world.units])
    assert world.lives > 90 and have.min() > 0.4 * have.max(), (world.lives, have, world.said)       # one side of Christmas 2-3 is further away


@pytest.mark.parametrize("one", [MAPS[0], MAPS[2], MAPS[5]], ids=lambda one: one.name)
def test_counts_no_units_that_never_went_down(monkeypatch, one):
    """When there is no room for more units of a slot the game says so, but only in English can it read that."""
    monkeypatch.setattr(B, "no_more", lambda *_: False)
    world = play(monkeypatch, Night(one, money=2500, income=120, caps=(3, 2)), 75)
    assert len(world.units) == len(world.bot.match.units) == 5, (len(world.bot.match.units), world.said)


class Boosted(Night):
    """The unit for $1,000 hits nobody. It makes those around it stronger."""
    PRICES, BOOSTERS = {"1": 200, "2": 800, "3": 1000}, ("3",)


@EACH
def test_a_booster_goes_between_the_others(monkeypatch, one):
    world = play(monkeypatch, Boosted(one, money=1000, income=60, caps=(4, 4, 2)), 110, slots=["1", "2", "3"])
    order = [u["slot"] for u in world.units]
    assert order.count("3") == 2 and "3" not in order[:3], (order, world.said)
    assert world.between() > 0.6, ([(u["slot"], round(u["x"]), round(u["z"])) for u in world.units], world.said)


class FiveSlots(Night):
    """Somebody who plays with five units. The one for $1,000 only makes the others stronger."""
    PRICES, BOOSTERS = {"1": 500, "2": 2500, "3": 1000, "4": 4000, "5": 7000}, ("3",)
    CAPS = {"1": 4, "2": 3, "3": 2, "4": 3, "5": 2}

    def __init__(self, name, beside):
        super().__init__(next(one for one in MAPS if one.name == name), beside, money=900, income=400)
        self.cap = self.CAPS

    def all_down(self):
        return len(self.units) >= sum(self.CAPS.values())

    def to_exit(self):
        """How far those that hit somebody are from where the enemies go out, in studs on average."""
        return np.mean([min(math.dist((u["x"], -u["z"]), way[-1]) for way in self.one.ways) for u in self.units if u["slot"] != "3"])


@pytest.mark.parametrize("name, beside", [("Game 1, Night 3", 7), ("Christmas 2-3", -12), ("Christmas 1-1", 7)])
def test_units_that_come_later_stand_close_to_a_booster_as_well(monkeypatch, name, beside):
    """In testers' matches only half of all units had one close to them. It came after the first five, and those after it went anywhere."""
    world = FiveSlots(name, beside)
    play(monkeypatch, world, 130, until=world.all_down, slots=list("12345"))
    assert world.all_down() and world.between() > 0.8 and world.lives > 90, (world.between(), world.lives, world.said)


@pytest.mark.parametrize("name, beside", [("Game 1, Night 3", 7), ("Game 2, Night 1", 7), ("Game 1, Night 1", 7), ("Christmas 2-3", -12)])
def test_all_units_stand_at_the_exit_when_you_want_them_there(monkeypatch, name, beside):
    """Only the first ones did. Any place where nothing hides another unit came before those, however far away it was. And from where you begin
    the exit can be out of sight."""
    world = FiveSlots(name, beside)
    play(monkeypatch, world, 130, until=world.all_down, slots=list("12345"), place="end")
    assert world.all_down() and world.to_exit() < 31, (world.to_exit(), world.said)


@pytest.mark.parametrize("price, surely, never", [(1000, 12, 15), (1500, 18, 25), (2000, 18, 20), (15000, 16, 22)])
def test_every_booster_reaches_as_far_as_its_kind_does(monkeypatch, price, surely, never):
    bot = play(monkeypatch, Night(MAPS[0], money=600), 1).bot
    bot.match.slots = {"1": B.Slot("1", 500, False), "3": B.Slot("3", price, True)}
    bot.match.units = [B.Unit(0.5, 0.5, "1", stands=(0.0, 50.0)), B.Unit(0.5, 0.5, "3", stands=(0.0, 0.0))]
    near, far = bot._stronger(np.array([(0.0, surely - 0.1), (never + 0.1, 0.0)]))
    assert near > 1.1 and far == 1


class Party(Boosted):
    """Another account of yours is in this match as well: its window is on the same server. It has five units, all at one end of the
    path, from so many seconds on."""

    def __init__(self, one, since=0.0, **more):
        super().__init__(one, **more)
        here = lambda x, z: self.to_screen(x, 0, -z) or (-1, -1, 0)
        x, z, worth = one.places()
        seen = [(a, b) for a, b, w in zip(x, z, worth) if w > 0.1 and 0.2 < here(a, b)[0] / self.w < 0.8 and 0.25 < here(a, b)[1] / self.h < 0.75]
        room = [p for p in seen if sum(math.dist(p, q) < 10 for q in seen) >= 15]          # for all five of them
        end, places = max(room, key=lambda p: math.dist(p, one.middle)), []
        for p in sorted(seen, key=lambda p: math.dist(p, end)):
            if len(places) < 5 and all(math.dist(p, q) > 4 for q in places):
                places.append(tuple(map(float, p)))
        assert len(places) == 5 and all(math.dist(p, end) < B.BOOST[1] for p in places)
        self.places, self.since = places, since
        self.match = B.Match(0.0, map=one, slots={"1": B.Slot("1", 600, booster=False)})
        self.others, self.server, self.screen = (self,), "one", "match"       # for the bot this is the other account's as well
        self.advance(0)

    def advance(self, seconds):
        super().advance(seconds)
        if hasattr(self, "places") and self.now >= self.since and not self.match.units:
            self.match.units = [B.Unit(0, 0, "1", stands=p) for p in self.places]
            self.units += [{"x": a, "z": -b, "slot": "their", "level": 1} for a, b in self.places]

    def first(self):
        """The first booster, once it is down."""
        return next((u for u in self.units if u["slot"] == "3"), None)

    def reached(self):
        """How many of those it makes stronger."""
        own = self.first()
        return sum(math.dist((u["x"], u["z"]), (own["x"], own["z"])) < self.BOOST for u in self.units if u["slot"] == "their")


ALONE = dict(money=1000, caps=(0, 0, 1))                # an account that brings nothing but a booster


@EACH
def test_a_booster_goes_to_the_units_of_your_other_accounts(monkeypatch, one):
    """Somebody plays one match with four accounts, and one of them brings nothing but a booster."""
    world = Party(one, **ALONE)
    play(monkeypatch, world, 30, until=world.first, slots=["3"])
    assert world.first() and world.reached() >= 4, (world.units, world.said)


class Behind(Party):
    """E does nothing on the units of the other account. And all cards can be seen: without one nothing tells whose unit is open."""
    wasted = 0

    def hides(self, x, y):
        return False

    def on_key(self, k):
        if k != "E" or not self.selected or self.selected["slot"] != "their":
            super().on_key(k)

    def on_click(self):
        super().on_click()
        self.wasted += bool(self.selected and self.selected["slot"] == "their")


@pytest.mark.parametrize("one", [*MAPS[:3], MAPS[4]], ids=lambda one: one.name)
def test_opens_its_own_unit_behind_those_of_your_other_accounts(monkeypatch, one):
    """Four accounts played one night together, and what they clicked were each other's units: $12,000 were left over, and it was lost.
    (On Game 2, Night 1 the first one stands 91 studs away. From there three in a row can hide all of it.)"""
    world = Behind(one, since=math.inf, income=0.0, caps=(1, 0))
    monkeypatch.setattr(B, "owner", lambda img, card: "their" if world.selected and world.selected["slot"] == "their" else None)
    monkeypatch.setattr(B.Bot, "_whose", lambda self, letters, sure=True: False if letters == "their" else None)
    play(monkeypatch, world, 40, until=lambda: world.units, slots=["1"])
    own, (x, _, z) = world.units[0], world._camera()[0]
    far = math.hypot(own["x"] - x, own["z"] - z)
    a, b = (own["x"] - x) / far, (own["z"] - z) / far   # that way it looks at its own one. Three of the others' stand in front of it
    world.places = [(own["x"] - a * near + b * aside, a * aside + b * near - own["z"]) for near, aside in ((4.5, -1.2), (4.5, 2.9), (8.5, 0.6))]
    world.since, world.money = world.now, 0
    go_on(world, 3)
    before, world.money = world.wasted, 3000
    go_on(world, 25)
    assert own["level"] == 4 and world.wasted - before <= 1, (own, world.wasted - before, world.said)
    bot = world.bot                                     # and nothing gets placed where one of them is
    assert bot._close([bot.match.view.on_screen(*place, bot.frame.shape)[:2] for place in world.places]) == [2, 2, 2]


def test_the_units_of_an_account_in_another_match_do_not_count(monkeypatch):
    """Both play the same night, each for itself. Or the app doesn't know the map of one of them, or its match has just ended."""
    world = Party(MAPS[0], **ALONE)
    play(monkeypatch, world, 30, until=world.first, slots=["3"])
    bot, match = world.bot, world.match
    assert bot._allies() == [match]
    world.server = "another"                            # they began at the same second, each on a server of its own
    assert bot._allies() == []
    world.server = bot.server = ""                      # and where the log says nothing, nobody knows
    assert bot._allies() == []
    world.server = bot.server = "one"
    match.started -= 200                                # on one server it is one match, whenever the app first saw each of them
    assert bot._allies() == [match]
    match.map = MAPS[1]
    assert bot._allies() == []
    match.map = None
    assert bot._allies() == []
    bot.match.map = None                                # and two that aren't known needn't be the same
    assert bot._allies() == []
    bot.match.map = match.map = MAPS[0]
    assert bot._allies() == [match]
    world.screen = "error"                              # it has lost the connection, and still knows what it had placed
    assert bot._allies() == []
    world.screen = "loading"                            # one look that it can't make out: the match goes on
    assert bot._allies() == [match]
    world.screen = "match"
    world.match = None
    assert bot._allies() == []


def test_a_booster_waits_for_the_first_units_of_your_other_accounts(monkeypatch):
    world = Party(MAPS[0], since=25, **ALONE)
    play(monkeypatch, world, 60, until=world.first, slots=["3"])
    assert world.first() and 25 <= world.now < 40 and world.reached() >= 4, (world.now, world.units, world.said)


def test_a_booster_does_not_wait_for_ever_for_your_other_accounts(monkeypatch):
    """They may have no money, or you have switched them off."""
    world = Party(MAPS[0], since=math.inf, **ALONE)
    play(monkeypatch, world, 100, until=world.first, slots=["3"])
    assert world.first() and 55 < world.now < 80, (world.now, world.said)


def test_what_your_other_accounts_have_paid_counts_for_a_booster(monkeypatch):
    """It is worth it once there is enough that it makes stronger, whoever that belongs to."""
    world = Party(MAPS[0], money=1000, income=0, caps=(0, 9, 1))
    play(monkeypatch, world, 12, slots=["2", "3"])
    bot = world.bot
    assert not bot._pays(bot._slot("3"))
    world.match.spent = 10000
    assert bot._pays(bot._slot("3"))


@EACH
def test_goes_on_when_you_turn_the_camera(monkeypatch, one):
    """It knows where its units are all the same."""
    world = play(monkeypatch, Night(one, money=700, income=40, caps=(4, 2)), 30)
    before = sum(u["level"] for u in world.units)
    world.yaw += 25
    world.income = 200
    go_on(world, 40)
    assert sum(u["level"] for u in world.units) >= before + 6, (before, world.said)


@pytest.mark.parametrize("by, tilt", [(70, 3), (110, 0), (180, 4), (-110, -3)])
@pytest.mark.parametrize("name", ["Christmas 1-1", "Game 2, Night 1"])
def test_turns_back_when_you_have_turned_the_camera_with_the_mouse(monkeypatch, name, by, tilt):
    """Two of three units were out of the picture from then on. So it bought nothing any more, and lost the night with $5,859 left."""
    one = next(one for one in MAPS if one.name == name)
    world = play(monkeypatch, Night(one, money=700, income=40, caps=(4, 2)), 30)
    before, yaw = _levels(world), world.yaw
    you_turn(world, by, tilt)
    world.income = 200
    go_on(world, 40)
    assert _levels(world) >= before + 10, (before, _levels(world), world.said)
    assert abs((world.yaw - yaw + 180) % 360 - 180) <= 5


@pytest.mark.parametrize("name", ["Christmas 1-1", "Christmas 1-5", "Game 1, Night 1", "Game 2, Night 1"])
def test_the_camera_stays_when_you_have_only_used_the_mouse(monkeypatch, name):
    """To close the chat, for example. That happens far more often."""
    one = next(one for one in MAPS if one.name == name)
    world = play(monkeypatch, Night(one, money=700, income=200, caps=(4, 6)), 30)
    yaw, view = world.yaw, world.bot.match.view
    for _ in range(6):
        you_turn(world)
        go_on(world, 4)
    assert world.yaw == yaw and world.bot.match.view is view


def test_the_map_does_not_turn_while_the_camera_stands_still(monkeypatch):
    """With enough in front of the path another direction can fit better. So it believed that the camera had turned by 92 degrees, clicked
    beside every unit it had placed, and lost the night with $21,744 left."""
    one = next(one for one in MAPS if one.name == "Game 2, Night 1")
    world = play(monkeypatch, Night(one, money=700, income=40, caps=(4, 2)), 30)
    m = world.bot.match
    view, places, before = m.view, [(u.fx, u.fy) for u in m.units], _levels(world)
    other = _other_way(view, 92, 0.7)
    monkeypatch.setattr(maps.Map, "find", lambda self, img, last, still=True: other if last is view else last)
    world.income = 200
    go_on(world, 40)
    assert m.view is view and [(u.fx, u.fy) for u in m.units][:len(places)] == places
    assert _levels(world) >= before + 6, (before, world.said)


def _levels(world):
    return sum(u["level"] for u in world.units)


def _other_way(view, degrees, fits):
    """You stand at the same place, but look so many degrees further to the left, and the path fits so much as well there."""
    return maps.Stands(*map(float, view.turned(np.array([view.turn - math.radians(degrees)]))[0]), fits * view.fits, view.behind)


def _right_behind(img):
    """Somebody huge stands right in front of the camera, and nothing of the map can be seen."""
    h, w = img.shape[:2]
    rough = np.random.default_rng(3).integers(60, 255, (h // 16, w // 16, 3), np.uint8)
    return cv2.resize(rough, (w, h), interpolation=cv2.INTER_CUBIC)


def test_a_wrong_direction_goes_when_it_does_not_fit_any_more(monkeypatch):
    """For a moment it fitted as well as the right one ever has."""
    world = play(monkeypatch, Night(MAPS[0], money=700, income=40, caps=(4, 2)), 30)
    m, clear, find = world.bot.match, world.frame, maps.Map.find
    view, places = m.view, [(u.fx, u.fy) for u in m.units]
    other = _other_way(view, 92, 1.05)
    monkeypatch.setattr(maps.Map, "find", lambda self, img, last, still=True: other)
    world.frame = lambda: _right_behind(clear())
    go_on(world, 1)
    assert m.view is other
    m.sights = [(v, m.sights[0][1]) for v, _ in m.sights]                      # as if nothing had been in front of it then
    monkeypatch.setattr(maps.Map, "find", find)
    world.frame = clear
    go_on(world, 5)
    assert world.off(m.view) < 0.03 and np.allclose([(u.fx, u.fy) for u in m.units][:len(places)], places, atol=1e-6)


@pytest.mark.parametrize("size", [None, (958, 599)], ids=["as it was", "in another window size"])
def test_a_wrong_direction_that_got_in_does_not_stay(monkeypatch, size):
    """For a moment there was too much in front of the map to tell that the camera stood still. The wrong direction fitted on and on
    after that, because a dark pillar at the edge never moves. So nobody it had placed got another level, and the night was lost."""
    one = next(one for one in MAPS if one.name == "Game 2, Night 1")
    world = play(monkeypatch, Night(one, money=700, income=40, caps=(4, 2)), 30)
    if size:
        world.resize(size)
        go_on(world, 5)
    m, clear = world.bot.match, world.frame
    view, places, before = m.view, [(u.fx, u.fy) for u in m.units], _levels(world)
    other = _other_way(view, 92, 0.7)
    monkeypatch.setattr(maps.Map, "find", lambda self, img, last, still=True: other if last is view else last)
    world.frame = lambda: _right_behind(clear())
    go_on(world, 1)
    assert m.view is other and [(u.fx, u.fy) for u in m.units][:len(places)] != places
    world.frame, world.income = clear, 200
    go_on(world, 60)
    assert world.off(m.view) < 0.01 and np.allclose([(u.fx, u.fy) for u in m.units][:len(places)], places, atol=0.01)
    assert _levels(world) >= before + 6, (before, world.said)


@pytest.mark.parametrize("by", ["this picture", "a look before it"])
def test_units_keep_the_place_they_were_placed_at_when_the_direction_was_wrong(monkeypatch, by):
    """Where one stands on the map is only known by the direction it was placed under. The first one here is from before the wrong one, so
    it is where it always was, and the second one is where it has clicked meanwhile."""
    one = MAPS[0]
    world, bot = Night(one), _in_a_match({"1": (300, False)}, 0, [("1", 0.9, 0.3, 0, 1), ("1", 0.6, 0.6, 0, 1)])
    m, bot.frame, bot.looks, right = bot.match, world.frame(), 1, look(world)[1]
    wrong, (first, second) = _other_way(right, 92, 0.7), m.units
    m.map, m.view, m.still, m.sights = one, wrong, True, [(right, bot._sight()), (wrong, camera.Sight(np.zeros((360, 640, 3), np.uint8)))]
    first.under, first.stands = right, tuple(map(float, right.on_map(0.4, 0.5, bot.frame.shape)))
    second.under, second.stands = wrong, tuple(map(float, wrong.on_map(0.6, 0.6, bot.frame.shape)))
    monkeypatch.setattr(maps.Map, "find", lambda self, img, last, still=True: last)
    if by != "this picture":
        monkeypatch.setattr(maps, "find", lambda *a: None)
    bot._see_map(100.0)
    assert m.view is right if by != "this picture" else bot._alike(m.view, right)
    assert (first.fx, first.fy, second.fx, second.fy) == pytest.approx((0.4, 0.5, 0.6, 0.6), abs=0.02)
    assert second.stands == pytest.approx(m.view.on_map(0.6, 0.6, bot.frame.shape))


@pytest.mark.parametrize("size", [(801, 599), (958, 599)], ids=["small", "half a screen"])
@pytest.mark.parametrize("turn", [12, -25])
def test_an_open_chat_hides_no_turn_of_the_camera(size, turn):
    """The chat stays where it is, and in a small window it is so large that it was most of what could be compared."""
    one = next(one for one in MAPS if one.name == "Christmas 1-1")
    world, bot = Night(one, -5, size=size), _in_a_match({"1": (300, False)}, 0, [("1", 0.6, 0.6, 0, 1)])
    m, bot.looks, view = bot.match, 1, look(world)[1]
    bot.frame = _chat(world.frame())
    m.map, m.view, m.still, m.sights = one, view, True, [(view, bot._sight())]
    m.units[0].stands = tuple(map(float, view.on_map(0.6, 0.6, bot.frame.shape)))
    world.yaw += turn
    bot.frame, bot.looks = _chat(world.frame()), 2
    bot._see_map(100.0)
    assert world.off(m.view) < 0.03, world.off(m.view)


def test_looks_less_and_less_often_whether_it_has_turned_back(monkeypatch):
    """After you have turned the camera it takes time, and most of the time it is in vain."""
    seen, sight, world = [], B.Bot._sight, Night(MAPS[0], money=700, income=40, caps=(4, 2))
    monkeypatch.setattr(B.Bot, "_sight", lambda self: seen.append(round(world.now, 1)) or sight(self))
    play(monkeypatch, world, 30)
    view = world.bot.match.view
    seen.clear()
    world.yaw += 25
    go_on(world, 120)
    assert world.bot.match.view is not view and world.off(world.bot.match.view) < 0.03 and 3 <= len(seen) <= 9, seen


def test_a_direction_that_fits_far_better_is_right_without_a_turn():
    """The first one was wrong then, and its units are where it has clicked."""
    one = MAPS[0]
    world, bot = Night(one), _in_a_match({"1": (300, False)}, 0, [("1", 0.4, 0.5, 0, 1)])
    m, bot.frame, bot.looks, right = bot.match, world.frame(), 1, look(world)[1]
    wrong = maps.Stands(*map(float, right.turned(np.array([right.turn + 2]))[0]), 0.45, right.behind)
    m.map, m.view, m.still, m.sights, m.units[0].under = one, wrong, True, [(wrong, bot._sight())], wrong
    m.units[0].stands = tuple(map(float, wrong.on_map(0.4, 0.5, bot.frame.shape)))
    bot._see_map(100.0)
    assert world.off(m.view) < 0.03 and (m.units[0].fx, m.units[0].fy) == (0.4, 0.5)
    assert m.units[0].stands == pytest.approx(m.view.on_map(0.4, 0.5, bot.frame.shape))


@pytest.mark.parametrize("down", [19, 24], ids=["flat", "usual"])
def test_goes_by_the_enemies_if_they_walk_somewhere_else(monkeypatch, down):
    """The floor looks like a map that it knows, but it isn't that one."""
    one = MAPS[0]
    world = Night(one, money=600, income=40, begins=3, down=down)
    world.paths = [np.array([(-30.0, 40.0), (-18.0, 12.0), (25.0, 12.0), (60.0, 14.0)])]
    play(monkeypatch, world, 60)
    assert any("somewhere else" in text for _, text in world.said) and world.bot.match.view is None, world.said


class Tall(Night):
    """The enemies are a little taller than most, and some jump on their way in. So what is under their bars seems further away."""
    TALLER, JUMP = 1.0, 0.0

    def _box(self, x, z, tall, wide, above=0.0):
        if (tall, wide) == (6.2, 2.6):                  # that is an enemy
            far = min(math.dist((x, -z), way[0]) for way in self.one.ways)
            above = self.TALLER + self.JUMP * max(0, math.sin(far / 3))
        return super()._box(x, z, tall, wide, above)


class Jumping(Tall):
    TALLER, JUMP = 0.0, 7.0


@pytest.mark.parametrize("kind, name", [(Tall, "Game 1, Night 1"), (Jumping, "Christmas 1-1")])
def test_keeps_the_map_when_the_first_enemies_are_far_away(monkeypatch, kind, name):
    """Seen from so low, a little more height is many studs on the floor there."""
    one = next(one for one in MAPS if one.name == name)
    world = play(monkeypatch, kind(one, money=300, income=10, begins=3, down=20, strong=False), 40)
    assert world.bot.match.map is one and world.bot.match.proven, world.said


def test_does_not_look_away_when_the_base_loses_health_on_a_map_it_knows():
    """It knows where they walk there, also while it can't make out where the camera stands. More units help against them, and turning
    the camera takes the time for those. A tester asked why it looks away when it is losing."""
    bot = _in_a_match({"1": (600, False)}, 100, TWO, losses=B.LOSSES, hurt=[(50.0, 0.6)])
    assert bot._to_look_at(100, 100.0)                  # on any other map that is how it finds out where they come from
    bot.match.map, bot.match.round = MAPS[0], None
    assert bot._to_look_at(100, 100.0) is None


def test_an_unknown_map_costs_little(monkeypatch):
    """It gives up after a few looks, and goes by what it sees."""
    calls, find = {}, maps.find                         # it keeps the pictures: a new one can get the number of one that is gone
    monkeypatch.setattr(maps, "find", lambda img, *a: (calls.setdefault(id(img), img), find(img, *a))[1])
    world = play(monkeypatch, Practice([[(-40, 45), (-15, 20), (40, 24)]], money=600, income=40), 40)
    assert world.units and 3 <= len(calls) <= 8 and world.bot.match.view is None, (len(calls), world.said)


class Loading(Night):
    """On a slow connection the map comes in late: until then only the bare floor and the walls are there."""

    def __init__(self, one, after, **more):
        super().__init__(one, **more)
        self.after, self.bare = after, Practice([[(200, 200), (210, 210)]], drawn=self.drawn, **{"on": colours(one)["on"], **more})

    def _background(self):
        if self.now >= self.after:
            return super()._background()
        self.bare.yaw = self.yaw
        return self.bare._background()


def _told(monkeypatch, world, seconds, **more):
    """Plays that long. The page with the votes has said which night it is."""
    play(monkeypatch, world, 0, **more)
    world.bot.christmas, *plays = world.one.nights[0]
    world.bot.plays = tuple(plays)
    return go_on(world, seconds)


@pytest.mark.parametrize("name, after, begins", [("Christmas 1-1", 6, 14), ("Christmas 1-5", 9, 14), ("Game 1, Night 1", 20, 8)])
def test_waits_for_a_map_that_loads_slowly(monkeypatch, name, after, begins):
    """Two testers lost a night like that on maps that it knows. It had turned the camera away before the map was there, or it had stopped
    looking for it after 14 seconds."""
    one = next(one for one in MAPS if one.name == name)
    world = _told(monkeypatch, Loading(one, after, money=600, income=40, begins=begins), after + 6)
    m = world.bot.match
    assert m.map is one and m.view and world.off(m.view) < 0.03, world.said
    known = next(when for when, text in world.said if "knows this map" in text)
    assert known < after + 2.5 and not [when for when, text in world.said if "turned" in text and when < known], world.said
    assert world.units and all(one.away(u["x"], -u["z"]) < 10 for u in world.units if u["born"] > known), (world.units, world.said)


@pytest.mark.parametrize("name, wrong", [("Christmas 1-5", "Christmas 1-1"), ("Game 1, Night 1", "Game 2, Night 4")])
def test_finds_the_map_when_another_night_is_played_than_the_votes_have_named(monkeypatch, name, wrong):
    """Somebody can still change it in the last moment. It looked for the wrong map for the whole match."""
    one, other = (next(one for one in MAPS if one.name == what) for what in (name, wrong))
    world = play(monkeypatch, Night(one, money=600, income=40, begins=14), 0)
    world.bot.christmas, *plays = other.nights[0]
    world.bot.plays = tuple(plays)
    go_on(world, 14)
    m = world.bot.match
    assert m.map is one and m.view and world.off(m.view) < 0.03, world.said
    assert world.units and all(one.away(u["x"], -u["z"]) < 10 for u in world.units), (world.units, world.said)
    assert (world.bot.christmas, *world.bot.plays) in one.nights


def test_a_map_that_comes_after_the_first_units_still_helps_the_next_ones(monkeypatch):
    one = MAPS[0]
    world = _told(monkeypatch, Loading(one, 40, money=600, income=40, begins=8), 75)
    m, known = world.bot.match, next((when for when, text in world.said if "knows this map" in text), 99)
    before, later = ([u for u in world.units if (u["born"] < known) == early] for early in (True, False))
    assert before and m.map is one and m.view and known < 45, world.said
    assert later and all(one.away(u["x"], -u["z"]) < 10 for u in later), (later, world.said)
    for unit in m.units:                                # and those it has placed before are where they are on the map
        assert min(math.dist(unit.stands, (u["x"], -u["z"])) for u in world.units) < 3, (unit, world.units)


def test_knows_the_map_when_the_tilt_was_read_wrong(monkeypatch):
    """The camera looked 30 degrees down in a tester's lost night, and what stands upright there had said 23."""
    one = next(one for one in MAPS if one.name == "Christmas 1-1")
    monkeypatch.setattr(camera, "tilt", lambda speaks: 23.0)
    world = _told(monkeypatch, Night(one, money=600, income=40, down=30), 8)
    m = world.bot.match
    assert m.map is one and m.view and world.off(m.view) < 0.03, world.said
    assert world.units and one.away(world.units[0]["x"], -world.units[0]["z"]) < 10, (world.units, world.said)


def _wrongly(view, fits):
    """Some other view of that map, that turning the camera can't make right."""
    return replace(view.after(100), down=view.down + 0.13, high=view.high + 3, fits=fits)


@pytest.mark.parametrize("fits, until", [(0.45, 6.0), (0.75, 9.5)], ids=["it fits badly", "the enemies walk somewhere else"])
def test_finds_out_that_it_was_wrong_about_where_the_camera_looks(monkeypatch, fits, until):
    """The votes have said which night it is, so it must be that map. In two lost nights it gave the map up instead."""
    one, find = MAPS[0], maps.find

    def wrong(img, which, tilt=None, sure=maps.SURE):
        got = find(img, which, tilt, sure)
        return ((got[0], _wrongly(got[1], fits)) if fits >= sure else None) if got and world.now < until else got
    monkeypatch.setattr(maps, "find", wrong)
    world = Night(one, money=600, income=40, begins=5)
    _told(monkeypatch, world, 60)
    m = world.bot.match
    assert m.map is one and m.view and world.off(m.view) < 0.03, world.said
    found = max(when for when, text in world.said if "was wrong about where" in text)          # before that it took one wrong view for another
    assert found < 25 and not any("goes by that" in text for _, text in world.said), world.said
    for unit in m.units:                                # the first ones are where it had clicked, and not where it thought
        off, far = min((math.dist(unit.stands, (u["x"], -u["z"])), math.hypot(u["x"], u["z"])) for u in world.units)
        assert off < 2 + 0.12 * far, (unit, world.units)
    later = [u for u in world.units if u["born"] > found]
    assert later and all(one.away(u["x"], -u["z"]) < 10 for u in later), (later, world.said)
    assert world.bot._shows(m.view)[0], world.said      # and it has turned on to where they can be placed


def test_a_right_view_stays_when_units_and_enemies_are_in_front_of_the_path(monkeypatch):
    """Then it fits less than before, but no other view fits better than that one did."""
    world = Night(MAPS[0], money=600, income=60, begins=3, strong=False)
    fits = maps.Map.fits
    monkeypatch.setattr(maps.Map, "fits", lambda self, *a: fits(self, *a) * (0.4 if world.units else 1))
    _told(monkeypatch, world, 45)
    m = world.bot.match
    assert m.map is MAPS[0] and m.view and world.off(m.view) < 0.03, world.said
    assert not any("was wrong about where" in text for _, text in world.said), world.said


def test_knows_the_chosen_night_first(monkeypatch):
    """Without looking at all the others."""
    calls, find = [], maps.find
    monkeypatch.setattr(maps, "find", lambda img, which, *a: calls.append(len(which)) or find(img, which, *a))
    one = MAPS[0]
    event, game, night = one.nights[0]
    world = play(monkeypatch, Night(one, money=600), 6, night={"game": game, "night": night, "level": "Easy"})
    assert set(calls) == {1} and world.bot.match.map is one, (calls, world.said)


@pytest.mark.parametrize("one", LESS_SEEN, ids=lambda one: one.name)
@pytest.mark.parametrize("said", [True, False], ids=["the votes said which night", "nobody did"])
def test_goes_by_a_map_from_a_few_pictures_only_when_it_has_to_be_that_one(monkeypatch, one, said):
    """Testers' accounts lost Christmas 1-2 on PCs again and again: only phones knew that map."""
    event, game, night = one.nights[0]
    world = play(monkeypatch, Night(one, 60, money=600), 0.05, night={"game": game, "night": night, "level": "Easy"})
    world.bot.christmas, world.bot.plays = event, (game, night) if said else None
    go_on(world, 6)
    assert world.bot.match.map is (one if said else None) and maps.nearest(world.frame(), [one])[0][0] > maps.SAID, world.said
    assert not said or world.units and max(map(world.away, world.units)) < 10, (world.units, world.said)


@pytest.mark.parametrize("beside", [-20, 0, 20])
@pytest.mark.parametrize("one", LESS_SEEN, ids=lambda one: one.name)
def test_knows_the_night_that_the_votes_have_named_from_where_it_begins(monkeypatch, one, beside):
    """On some of them hardly anything of the path is in sight there. It doesn't wait for that to come up, but turns the camera."""
    world = _told(monkeypatch, Night(one, beside, money=600, income=40, begins=12), 9)
    m = world.bot.match
    assert m.map is one and m.view and world.off(m.view) < 0.045, (m.view, m.view and world.off(m.view), world.said)
    assert next(when for when, text in world.said if "knows this map" in text) < (6 if one.first else 2.5), world.said
    assert world.units and max(map(world.away, world.units)) < 10 + one.half, (world.units, world.said)       # between two turns, too


def test_looks_for_no_other_map_if_it_knows_the_night(monkeypatch):
    """The page with the votes has said which one it is, and nobody has shown it that map yet."""
    calls = []
    monkeypatch.setattr(maps, "find", lambda img, which, *a: calls.append(len(which)))
    world = Practice([[(-40, 45), (-15, 20), (40, 24)]], money=600)
    play(monkeypatch, world, 0.1)
    world.bot.plays = 1, 9
    go_on(world, 12)
    assert calls and not any(calls[2:]) and world.units, (calls, world.said)


@pytest.mark.parametrize("said", [True, False], ids=["the votes said which night", "nobody did"])
def test_knows_the_map_when_something_covers_the_waves(monkeypatch, said):
    """In a narrow window Roblox's list of players lies over the counter. A tester played whole nights like that, and none of the maps
    was ever recognised. Without the page with the votes it could be Endless as well, so there it goes by what it sees."""
    one = next(one for one in MAPS if one.name == "Christmas 1-1")
    world = Night(one, money=600)
    play(monkeypatch, world, 0.1)
    bot = world.bot
    bot.match, bot.counter, bot.waves.read = None, None, lambda img: None
    bot.christmas, bot.plays = True, (1, 1) if said else None
    go_on(world, 12)
    assert bot.match.wave is None and world.units, world.said
    assert (bot.match.map is one) == said, world.said


def test_the_report_says_so(monkeypatch):
    world = play(monkeypatch, Night(MAPS[0], money=600), 8)
    text = world.bot.story()[0]
    assert f"knows the map: {MAPS[0].name}" in text and " studs from the path" in text, text
    assert endless.middle and world.bot.match.eye.down == pytest.approx(24, abs=1)
