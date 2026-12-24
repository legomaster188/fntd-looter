"""The maps of the nights. Each one is always the same, you always begin at the same place on it, and the camera stands behind you. So
all it takes to know the whole path is how the camera is turned: it lays the map over the picture in every direction, and looks
whether the path is on one side of its edges and the floor on the other. On every map those two have their own colours.

Places on a map are in studs from where you begin: x to the right and z towards you, for somebody who looks along the map's
straight pieces."""
from dataclasses import dataclass, replace
from functools import cache, cached_property

import cv2
import numpy as np

from .camera import HALF_HIGH, HEAD
from .endless import GOOD, REACH, View

HIGH = 360                              # pictures are looked at so high
WIDE, CLOSE, CLOSER = 1.5, 0.8, 0.5     # studs from the edge of the path to the places it compares on both sides of it: at first, when
#                                         it knows about where the edge is, and to find that out exactly
EVERY, MANY = 1.0, 360                  # those are so many studs apart, and so many of them are enough
FAR = 75.0                              # edges further away than that don't count
DOWN, BACK, HEADS = (17.5, 30.5), (12.0, 20.5), (4.0, 5.8)     # how the camera can stand: degrees, and studs from and up to your head
MOVED = 2.5                             # you can be so far beside the place where you begin
LITTLE = 0.15                           # with so much of all edges in sight half of what they say counts
SURE, SURER, CLEARLY = 0.45, 0.5, 1.3   # it is that map if so much of its edges is where it should be, or so much if nobody knows which
#                                         night it is, and so many times more than on any other map. On 139 pictures that was so for the
#                                         right one of nine on 130, and never for a wrong one
KEEPS, AGAIN, BETTER = 0.6, 0.4, 1.4    # the camera still stands like that if it is so much of what it was before. Else it has turned if
#                                         another direction is that good, and so many times better than this one
APART, BESIDE = 2.0, 1.1                # places for units are so many studs apart, and so far from the edge of the path
LATER = 1.0                             # the end of a way counts so much more than where the enemies come in
# what isn't part of the map in a picture: the top line, waves and base and money, the buttons, the units, you
FIXED = ((0, 0, 1, 0.08), (0.29, 0, 0.71, 0.21), (0.42, 0.2, 0.58, 0.26), (0.29, 0.79, 0.71, 1), (0, 0.73, 0.07, 1), (0.85, 0.9, 1, 1),
         (0.45, 0.33, 0.55, 0.72))


class Seen:
    """What a picture shows: how bright and how red and blue it is at each place, in steps like the eye's, and what of it is map."""

    def __init__(self, img):
        h, w = img.shape[:2]
        self.h, self.w = HIGH, round(HIGH * w / h)
        small = cv2.GaussianBlur(cv2.resize(img, (self.w, self.h), interpolation=cv2.INTER_AREA), (0, 0), 0.7)
        b, g, r = np.moveaxis(np.log2(small.astype(np.float32) + 3), 2, 0)
        look = np.stack([(b + g + r) / 3, 1.5 * (r - g), 1.5 * (b - (r + g) / 2)], axis=-1)
        fine = np.ones((self.h, self.w), bool)
        for x0, y0, x1, y1 in FIXED:
            fine[round(y0 * self.h):round(y1 * self.h), round(x0 * self.w):round(x1 * self.w)] = False
        self.look = np.vstack([look.reshape(-1, 3), np.zeros((1, 3), np.float32)])         # the last one is for all that is nowhere
        self.fine = np.append(fine.ravel(), False)

    def places(self, points, views):
        """The number of the dot in the picture at which each of these places on the map is, for each of those views."""
        x, z, turn, down, high = (np.float32(v)[:, None] for v in views.T)
        sin, cos, s, c = np.sin(turn), np.cos(turn), np.sin(down), np.cos(down)
        dx, dz = points[0] - x, z - points[1]
        right, ahead = dx * cos - dz * sin, dx * sin + dz * cos
        deep = ahead * c + high * s
        safe, lens = np.maximum(deep, 1), self.h / 2 / HALF_HIGH
        u = (right / safe * lens + self.w / 2).astype(np.int32)
        v = ((high * c - ahead * s) / safe * lens + self.h / 2).astype(np.int32)
        there = (deep > 1.5) & (deep < FAR) & (u >= 0) & (u < self.w) & (v >= 0) & (v < self.h)
        return np.where(there, v * self.w + u, self.w * self.h)


@dataclass(frozen=True)
class Map:
    name: str
    nights: tuple = ()                  # (whether it is one of the event, the game, the night)
    ways: tuple = ()                    # the corners of each way the enemies walk, from where they come in to where they get out
    looks: tuple = (0, 0, 0)            # how the path differs from the floor beside it: how bright, how red and how blue it is
    floor: tuple = ()                   # where units can stand: x and z of two corners. Empty if that isn't known
    half: float = 3.1                   # half of how wide the path is

    @cached_property
    def pieces(self):
        """The straight pieces of the path: x and z of two corners of each."""
        out = set()
        for way in self.ways:
            for a, b in zip(way, way[1:]):
                (x0, x1), (z0, z1) = sorted((a[0], b[0])), sorted((a[1], b[1]))
                out.add((x0 - self.half, z0 - self.half, x1 + self.half, z1 + self.half))
        return np.array(sorted(out))

    def is_path(self, x, z):
        x0, z0, x1, z1 = self.pieces.T[:, :, None]
        return ((x >= x0) & (x <= x1) & (z >= z0) & (z <= z1)).any(axis=0)

    @cache
    def edges(self, away):
        """Places along the edges of the path, so far from them on it and beside it: (x, z) of each, twice."""
        within, beside = [], []
        for x0, z0, x1, z1 in self.pieces:
            along, across = np.arange(x0 + EVERY / 2, x1, EVERY), np.arange(z0 + EVERY / 2, z1, EVERY)
            for z, way in (z0, -1), (z1, 1):
                within.append((along, np.full(len(along), z - way * away)))
                beside.append((along, np.full(len(along), z + way * away)))
            for x, way in (x0, -1), (x1, 1):
                within.append((np.full(len(across), x - way * away), across))
                beside.append((np.full(len(across), x + way * away), across))
        within, beside = np.hstack(within), np.hstack(beside)
        fine = self.is_path(*within) & ~self.is_path(*beside)
        _, one = np.unique(np.round(np.vstack([within, beside])[:, fine] * 4), axis=1, return_index=True)                 # pieces overlap
        one = one[::max(1, round(len(one) / MANY))]
        return np.float32(within[:, fine][:, one]), np.float32(beside[:, fine][:, one])

    def fits(self, seen, away, views, few=1):
        """How much of the path's edges is where it should be, for each of those views, 0 to 1. few: only every so manyth place."""
        a, b = (seen.places(side[:, ::few], views) for side in self.edges(away))
        there, apart, size = seen.fine[a] & seen.fine[b], seen.look[a] - seen.look[b], np.linalg.norm(self.looks)
        same = apart @ np.float32(np.array(self.looks) / size)
        other = np.sqrt(np.maximum(0, (apart ** 2).sum(axis=-1) - same ** 2))
        return (np.clip((2 * same - other) / size, 0, 1) * there).sum(axis=1) / (there.sum(axis=1) + LITTLE * there.shape[1])

    @cache
    def places(self):
        """(x, z, worth) of the places where units can stand. What each is worth is how much of the enemies' ways a unit there reaches,
        and a little more for the end of them."""
        steps, many = [], []
        for way in self.ways:
            corners = np.array(way, float)
            long = np.append(0, np.cumsum(np.abs(np.diff(corners, axis=0)).sum(axis=1)))
            at = np.arange(0.5, long[-1])
            steps.append(np.stack([np.interp(at, long, corners[:, 0]), np.interp(at, long, corners[:, 1])]))
            many.append(1 + LATER * at / long[-1])
        (a, b), many = np.hstack(steps), np.concatenate(many)
        x, z = (v.ravel() for v in np.meshgrid(np.arange(a.min() - REACH[1], a.max() + REACH[1], APART),
                                               np.arange(b.min() - REACH[1], b.max() + REACH[1], APART)))
        x0, z0, x1, z1 = self.pieces.T[:, :, None]
        fine = (np.hypot(np.maximum(0, np.maximum(x0 - x, x - x1)), np.maximum(0, np.maximum(z0 - z, z - z1))) >= BESIDE).all(axis=0)
        if self.floor:
            fine &= np.any([(x >= x0) & (x <= x1) & (z >= z0) & (z <= z1) for x0, z0, x1, z1 in self.floor], axis=0)
        x, z = x[fine], z[fine]
        far = np.hypot(x[:, None] - a, z[:, None] - b)
        worth = (np.clip((REACH[1] - far) / (REACH[1] - REACH[0]), 0, 1) * many).sum(axis=1)
        fine = worth > 0
        return x[fine], z[fine], worth[fine] / worth.max()

    @cached_property
    def middle(self):
        """The middle of the good places."""
        x, z, worth = self.places()
        return float(x[worth >= GOOD].mean()), float(z[worth >= GOOD].mean())

    def away(self, x, z):
        """How far that place is from the middle of the path."""
        out = []
        for way in self.ways:
            for a, b in zip(way, way[1:]):
                a, b, p = np.array(a), np.array(b), np.array((x, z))
                out.append(np.linalg.norm(a + (b - a) * np.clip((p - a) @ (b - a) / max(1e-9, (b - a) @ (b - a)), 0, 1) - p))
        return float(min(out))

    def find(self, img, last, still=True):
        """The view in this picture after the one before it, and that is the answer as long as it can be right: what hides the path goes
        away again. Turning the camera changes nothing but the direction. None if it has turned and the path isn't to be seen."""
        seen = Seen(img)
        now = float(self.fits(seen, CLOSE, last.turned())[0])
        if now >= KEEPS * last.fits:
            return last
        turns = np.radians(np.arange(0, 360, 3.0))
        first = turns[np.argsort(-self.fits(seen, WIDE, last.turned(turns)))[:4]]
        turns = (first[:, None] + np.radians(np.arange(-2, 2.01, 0.25))).ravel()
        much = self.fits(seen, CLOSE, last.turned(turns))
        best = int(np.argmax(much))
        if much[best] >= max(AGAIN, BETTER * now):
            return Stands(*map(float, last.turned(turns[best:best + 1])[0]), float(much[best]), last.behind)
        return last if still else None


@dataclass(frozen=True)
class Stands(View):
    """Where the camera stands on the map of a night, and how far that is behind you."""
    behind: float = 0.0

    def turned(self, turns=None):
        """The numbers of the views after it has turned around you, one row for each."""
        turns = np.array([self.turn]) if turns is None else np.asarray(turns)
        x, z = self.x + np.sin(self.turn) * self.behind, self.z - np.cos(self.turn) * self.behind
        return np.stack([x - np.sin(turns) * self.behind, z + np.cos(turns) * self.behind, turns, np.full(len(turns), self.down),
                         np.full(len(turns), self.high)], axis=-1)


def stand(turn, down, back, head=HEAD, beside=0.0):
    """The view of a camera behind somebody who stands where you begin, or a little to the right of that: (x, z, turn, down, high), one
    row for each."""
    turn, down, back, head, beside = np.broadcast_arrays(*map(np.float64, (turn, down, back, head, beside)))
    behind = back * np.cos(down)
    return np.stack([np.cos(turn) * beside - np.sin(turn) * behind, np.cos(turn) * behind + np.sin(turn) * beside, turn, down,
                     head + back * np.sin(down)], axis=-1)


def _roughly(seen, one, tilt):
    """The best views of that map in this picture, every few degrees: (how well they fit, turn, down, back, head, beside)."""
    downs = (tilt - 0.7, tilt + 0.7) if tilt else (18.5, 21, 23.5, 26, 28.5)
    every = np.stack(np.meshgrid(np.radians(np.arange(0, 360, 3.0)), np.radians(downs), (13.0, 15.5, 18.0), (HEAD,), (0.0,)), axis=-1)
    every = every.reshape(-1, 5)
    much = one.fits(seen, WIDE, stand(*every.T), 2)
    best = np.argsort(-much)[:12]
    return much[best], every[best]


def _exactly(seen, one, tilt, best):
    """The best view near those: (how well it fits, that view)."""
    chance, step = np.random.default_rng(1), np.array([np.radians(1.5), np.radians(0.8), 1.2, 0.25, 0.8])
    low = np.array([-99, np.radians(tilt - 1.3 if tilt else DOWN[0]), BACK[0], HEADS[0], -MOVED])
    high = np.array([99, np.radians(tilt + 1.3 if tilt else DOWN[1]), BACK[1], HEADS[1], MOVED])
    for k in range(6):
        more = np.repeat(best, 24, axis=0) + chance.normal(size=(24 * len(best), 5)) * step * 0.62 ** k
        every = np.vstack([best, np.clip(more, low, high)])
        much = one.fits(seen, WIDE if k < 2 else CLOSE if k < 4 else CLOSER, stand(*every.T))
        best = every[np.argsort(-much)[:12 if k < 2 else 6]]
    view = stand(*best[0])
    fits = float(one.fits(seen, CLOSE, view[None])[0])
    return fits, Stands(*map(float, view), fits, float(best[0][2] * np.cos(best[0][1])))


def find(img, maps, tilt=None, sure=SURE):
    """(which of these maps the picture shows, how the camera stands on it), or None. tilt: how far down the camera looks, in degrees,
    if that is known. sure: how well it has to fit."""
    if not maps:
        return None
    seen = Seen(img)
    rough = sorted(((*_roughly(seen, one, tilt), one) for one in maps), key=lambda it: -it[0][0])
    found = sorted(((*_exactly(seen, one, tilt, best), one) for _, best, one in rough[:2]), key=lambda it: -it[0])
    if found[0][0] < sure or len(found) > 1 and found[0][0] < CLEARLY * found[1][0]:
        return None
    return found[0][2], found[0][1]
