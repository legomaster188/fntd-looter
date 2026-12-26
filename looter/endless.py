"""The map of Endless. It is always the same, and the path is drawn on its floor, so the picture tells where the camera stands. Then
it is known where all enemies come by before the first one is out: they come in through five doors, and leave through one.

Places on the map are in studs from the exit: x to the right of the long way there, z back along it."""
import math
from dataclasses import dataclass, replace
from functools import cache

import cv2
import numpy as np

from .camera import HALF_HIGH, HEAD, TILTED, Eye

LONG, WIDE = 142.0, 3.1                 # the long way to the exit, and half of how wide a path is
DOORS = (106.1, -1), (86.6, 1), (64.7, -1), (45.4, 1)     # where four more join it, and from which side: -1 is the left one
ASIDE = 50.5                            # how long those are
FLOOR = ((-34, 10, -4, 61), (-40, 69, -4, 102), (-18, 110, -4, 132), (4, 11, 14, 41), (14, 29, 39, 41), (9, 11, 39, 18),
         (4, 50, 39, 83), (4, 91, 37, 111), (4, 111, 22, 132))         # where units can stand: x and z of two corners
middle = 0.0, 22.0                      # the middle of the last stretch, where all of them come by
begin = 0.0                             # how high above the floor you begin
REACH = NEAR, FAR = 8.0, 15.0                   # a unit reaches all that is this close, and maybe nothing further away than that
APART = 3.0                             # places for units are so many studs apart
SURE = 0.75                             # so well the path has to be where it should
THERE, WALKED = 0.6, 3.0                # and so well for somebody who stands where they did, up to so many studs beside that, once a finger has
#                                         turned the camera: late in a match units that have the path's colour stand on it. The right view of
#                                         real pictures was 0.73 then
ROUND, BACK = (4.0, 3.0), 16.0          # after that it looks at every so manyth degree all round you, and at every so manyth between the tilts,
#                                         from so far behind you, if it doesn't know better
CHANGED, MOVING = 0.1, 0.02             # and when it fits so much worse than before, the camera may stand somewhere else. Less is
#                                         enough as long as it hasn't stood still yet
HIGH = 5.0, 40.0                        # so high above the floor the camera can be
GOOD = 0.6                              # the places that are worth so much are the ones to have in sight
STEP = np.array([4, 4, 0.12, 0.05, 1.0])                # how far away it looks for a better view at first
WEIGHTS = np.array([0.53, 0.28, 0.14, 0.05])            # how much the best four count for where it looks next
START = 22.7, 100.4                     # where the game puts you. In every picture of a real one you stand there, give or take two studs,
OFF, SLIPS = 2.0, 0.02                  # and each stud further away than that counts as so much less of a fit
SURELY, BETTER = 0.92, 0.08             # with such a fit there it doesn't look elsewhere, and that has to fit so much better
BEGIN = [(x, z, turn, down, 11.0) for turn in np.radians(np.arange(-90, 21, 10)) for x in (22, 28, 34, 40)
         for z in (103, 109, 115) for down in np.radians((20, 24, 28))]                 # and about there it looks if you have walked


def _all_seen():
    """The places in the picture it looks at, as fractions: more of them further up, where the end of the path is. Not the edges
    with the buttons and the units."""
    x, y = np.meshgrid(np.linspace(0.02, 0.98, 121), 0.24 + 0.54 * np.linspace(0, 1, 60) ** 1.6)
    fine = ((x > 0.17) | (y < 0.52)) & ((abs(x - 0.5) > 0.2) | (y > 0.27))
    return x[fine], y[fine]


X, Y = _all_seen()


@dataclass(frozen=True)
class View:
    """Where the camera stands on the map, and where it looks. Angles are in radians."""
    x: float
    z: float
    turn: float                         # to the right of the way to the exit
    down: float
    high: float                         # above the floor
    fits: float = 0.0                   # how well the path is where it should be then, 0 to 1

    @property
    def behind(self):
        """How far behind your head the camera is, along the floor."""
        return (self.high - HEAD) / float(np.tan(self.down))

    def numbers(self):
        return self.x, self.z, self.turn, self.down, self.high

    def turned(self, turns=None, downs=None):
        """The numbers of the views after it has turned around you, one row for each. downs: and looks that far down then."""
        turns, downs = np.broadcast_arrays(*(np.atleast_1d(old if new is None else new) for new, old in ((turns, self.turn), (downs, self.down))))
        x, z = self.x + np.sin(self.turn) * self.behind, self.z - np.cos(self.turn) * self.behind
        back = self.behind / np.cos(self.down)
        behind = back * np.cos(downs)
        return np.stack([x - np.sin(turns) * behind, z + np.cos(turns) * behind, turns, downs,
                         self.high + back * (np.sin(downs) - np.sin(self.down))], axis=-1)

    def turn_to(self, other):
        """So many degrees it has to turn to the right to look where the other view does."""
        return float(np.degrees(other.turn - self.turn) + 180) % 360 - 180

    def looking(self, turn, down):
        """The view after the camera was turned and tilted that way, by a finger."""
        return replace(self, **dict(zip(("x", "z", "turn", "down", "high"), map(float, self.turned(turn, down)[0]))))

    def after(self, angle):
        """The view after the camera has turned so many degrees to the right."""
        x, z, turn, _, _ = self.turned([self.turn + np.radians(angle)])[0]
        return replace(self, x=float(x), z=float(z), turn=float(turn))

    def eye(self, begin=0.0):
        """How the camera stands, without where that is on the map. begin: how high above the floor you do."""
        return Eye(float(np.degrees(self.down)), float((self.high - HEAD - begin) / np.sin(self.down)), HEAD + begin)

    def you(self):
        """Where you stand: it looks at your head."""
        return _you(self.numbers())

    def on_screen(self, x, z, shape, up=0.0):
        """Where that place on the map, so high above the floor, is in the picture, and how far away. Behind the camera that is less than 1."""
        h, w = shape[:2]
        x, z, sin, cos = np.asarray(x) - self.x, self.z - np.asarray(z), np.sin(self.turn), np.cos(self.turn)
        right, ahead, high = x * cos - z * sin, x * sin + z * cos, self.high - up
        away = ahead * np.cos(self.down) + high * np.sin(self.down)
        deep = np.maximum(away, 1.0)
        below = (high * np.cos(self.down) - ahead * np.sin(self.down)) / deep
        return (right / deep / (HALF_HIGH * w / h) + 1) / 2, (below / HALF_HIGH + 1) / 2, away

    def on_map(self, x, y, shape):
        """The other way round, for a place on the floor."""
        return _on_map(self.numbers(), np.asarray(x), np.asarray(y), shape[1] / shape[0])[:2]

    def away(self, x, y, shape):
        """How far away the floor is at that place in the picture, in studs along it."""
        return float(np.hypot(*np.subtract(self.on_map(x, y, shape), (self.x, self.z))))

    def to(self, x, z):
        """How far the camera would have to turn to the right to have that place in the middle, in degrees."""
        return float((np.degrees(np.arctan2(x - self.x, self.z - z) - self.turn) + 180) % 360 - 180)


def _on_map(view, x, y, wide):
    at_x, at_z, turn, down, high = view
    sin, cos = np.sin(turn), np.cos(turn)
    right, below = (2 * x - 1) * wide * HALF_HIGH, (2 * y - 1) * HALF_HIGH
    slope = np.sin(down) + below * np.cos(down)
    away = high / np.maximum(slope, 0.04)
    right, ahead = away * right, away * (np.cos(down) - below * np.sin(down))
    return at_x + ahead * sin + right * cos, at_z - ahead * cos + right * sin, slope > 0.04


def _you(view):
    x, z, turn, down, high = view
    behind = (high - HEAD) / math.tan(down)
    return x + behind * math.sin(turn), z - behind * math.cos(turn)


def _behind(you, downs=(18, 24, 30), backs=(9, 13, 18, 25), every=10):
    """The views to begin with when somebody stands there: from behind, in every direction."""
    eyes = [Eye(float(down), back) for down in downs for back in backs]
    return [(you[0] - eye.behind * math.sin(turn), you[1] + eye.behind * math.cos(turn), turn, math.radians(eye.down), eye.high)
            for turn in np.radians(np.arange(-180, 180, every)).tolist() for eye in eyes]


def _is_path(x, z):
    path = (np.abs(x) < WIDE) & (z > -2) & (z < LONG)
    for at, side in DOORS:
        path |= (np.abs(z - at) < WIDE) & (x * side > 0) & (x * side < ASIDE)
    return path


class Seen:
    """What a picture shows of the path: at which of the places it is, and at which there is only floor. Whatever stands in front
    of them says nothing."""

    def __init__(self, img):
        self.wide = img.shape[1] / img.shape[0]
        small = cv2.resize(img, (480, round(480 / self.wide)), interpolation=cv2.INTER_AREA)
        hue, strong, light = cv2.split(cv2.cvtColor(small, cv2.COLOR_BGR2HSV))
        path = ((hue >= 114) & (hue <= 134) & (strong > 150)).astype(np.uint8)
        path = cv2.morphologyEx(path, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0
        floor = (hue >= 100) & (hue <= 116) & (strong > 70) & (strong <= 150) & (light < 130)
        at = (Y * small.shape[0]).astype(int), (X * small.shape[1]).astype(int)
        self.path, self.known = path[at], (path | floor)[at]

    def fits(self, view, step=1):
        """How well the path is where it should be if the camera stands there, 0 to 1."""
        x, z, below = _on_map(view, X[::step], Y[::step], self.wide)
        should, path, known = below & _is_path(x, z), self.path[::step], self.known[::step]
        return float((should & path).sum() / max(1, ((should | path) & known).sum()))


def _closer(seen, view, much, times, chance, you=None):
    """(how well it fits, the best view near that one). Each time it tries some around the best ones of the time before, and it
    learns which numbers have to change together. you: where you stand, if that is known."""
    fits = seen.fits if you is None else lambda v: seen.fits(v) - SLIPS * max(0.0, math.dist(_you(v), you) - OFF)
    middle, best, size, form = np.array(view), (fits(view), view), 1.0, np.eye(5)
    for _ in range(times):
        ways = chance.normal(size=(12, 5)) @ np.linalg.cholesky(form + 1e-9 * np.eye(5)).T
        views = middle + ways * size * much * STEP
        well = np.array([fits(tuple(v)) for v in views])
        first = np.argsort(-well)[:4]
        middle = middle + WEIGHTS @ ways[first] * size * much * STEP
        form = 0.75 * form + 0.25 * (ways[first].T * WEIGHTS) @ ways[first]
        if well[first[0]] > best[0]:
            best, size = (float(well[first[0]]), tuple(views[first[0]])), size * 1.05
        else:
            size *= 0.86
        if well[first[0]] < best[0] - 0.05:
            middle = np.array(best[1])
    return best


def _best(seen, begin, chance, you=None):
    """The same, beginning with the best of these views."""
    best = (0.0, None)
    for view in begin:
        best = max(best, _closer(seen, view, 0.6, 14, chance, you), key=lambda one: one[0])
    return _closer(seen, best[1], 0.35, 40, chance, you) if best[0] > SURE - 0.25 else best


def find(img, last=None, still=True, tilts=False, there=None, beside=0.0, *_):
    """The view in this picture, or None if it doesn't show the map. `last` is the one before, and when that is still right it is
    the answer. still: whether the camera has stood still there before. tilts: a finger can have turned the camera any way around you,
    on a phone, and tilted it. there: where it has to look after that, if anything says so, or up to so many degrees beside it."""
    seen = Seen(img)
    if seen.known.mean() < 0.3 or seen.path.mean() < 0.02:
        return None
    before = seen.fits(last.numbers()) if last else 0.0
    if last and before > last.fits - (CHANGED if still else MOVING):
        return last
    chance, you = np.random.default_rng(1), last.you() if last else START
    first = lambda views, many: sorted(views, key=lambda view: -seen.fits(view, 5))[:many]
    best = _best(seen, first(_behind(you), 5), chance, you)            # most likely the camera has only turned
    if tilts and best[0] < SURE:                       # and been tilted
        back = last.behind / math.cos(last.down) if last else BACK
        views = _behind(you, np.arange(TILTED[0], TILTED[1] + 0.1, ROUND[1]), (back,), ROUND[0])
        best = max(best, _best(seen, first(views, 3), chance, you), key=lambda one: one[0])
    if best[0] < SURELY:
        other = _best(seen, ([last.numbers()] if last else []) + first(BEGIN, 3), chance)
        best = other if other[0] > best[0] + BETTER or best[0] < SURE <= other[0] else best
    best = _closer(seen, best[1], 0.15, 25, chance) if best[0] >= SURE else best
    if last and still and before > max(SURE, best[0] - CHANGED / 2):    # there is only more in front of it now
        return last
    view = View(*map(float, best[1]), best[0])
    stands = tilts and math.dist(view.you(), you) < WALKED and not (there and abs(view.turn_to(there)) > beside)
    return view if view.fits >= (THERE if stands else SURE) and HIGH[0] < view.high < HIGH[1] else None


def again(img, before, view):
    """The view in this picture once the camera looks about where it did before your finger turned and tilted it. As long as you haven't
    walked you stand where you did then, and its units are where that view had them."""
    there = before.looking(view.turn, view.down)
    fits = Seen(img).fits(there.numbers())
    return replace(there, fits=fits) if fits > view.fits - CHANGED / 2 else view


def good(worth):
    """How many of these are good places."""
    return int((worth >= GOOD).sum())


@cache
def places():
    """(x, z, worth) of the places where units can stand. What each is worth is how much of the enemies' ways a unit there reaches.
    The last stretch counts most: all of them come by there, and whoever gets past it is through."""
    x, z = np.meshgrid(np.arange(-40, 40, APART) + 0.5, np.arange(10, 134, APART) + 0.5)
    x, z = x.ravel(), z.ravel()
    fine = np.any([(x >= x0) & (x <= x1) & (z >= z0) & (z <= z1) for x0, z0, x1, z1 in FLOOR], axis=0)
    x, z = x[fine], z[fine]
    ways = [(0.0, b, 5 if b < DOORS[-1][0] else (1 + sum(b < at for at, _ in DOORS)) / 2) for b in np.arange(1, LONG, 2.0)]
    ways += [(a * side, at, 0.5) for at, side in DOORS for a in np.arange(1, ASIDE, 2.0)]
    a, b, many = np.array(ways).T
    far = np.hypot(x[:, None] - a, z[:, None] - b)
    worth = (np.clip((FAR - far) / (FAR - NEAR), 0, 1) * many).sum(axis=1)
    return x, z, worth / worth.max()


def reached(units):
    """How much of the enemies' ways each of these units reaches: what the nearest of the places is worth."""
    x, z, worth = places()
    return worth[np.hypot(units[:, :1] - x, units[:, 1:] - z).argmin(axis=1)]
