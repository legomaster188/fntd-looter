"""The maps of the nights. Each one is always the same, you always begin at the same place on it, and the camera stands behind you. So
all it takes to know the whole path is how the camera is turned: it lays the map over the picture in every direction, and sees
where the edges of the path are edges in the picture.

Places on a map are in studs from where you begin: x to the right and z towards you, for somebody who looks along the map's
straight pieces."""
from dataclasses import dataclass, replace
from functools import cache, cached_property

import cv2
import numpy as np

from .camera import HALF_HIGH, HEAD
from .endless import GOOD, REACH, View

HIGH = 360                              # pictures are looked at so high
INSIDE, OUTSIDE = 1.5, 1.5              # studs from the edge of the path to the places it compares on both sides of it at first,
CLOSE_IN, CLOSE_OUT = 0.8, 0.8          # and when it knows about where the edge is
EVERY = 1.0                             # those are so many studs apart
FAR = 75.0                              # edges further away than that don't count
DOWN, BACK, HEADS = (17.5, 30.5), (12.0, 20.5), (4.0, 5.8)     # how the camera can stand: degrees, and studs from and up to your head
MANY = 360                              # so many of those places are enough
ENOUGH = 0.1                            # with so much of all edges in sight half of what they say counts
NOISE = 0.02                            # and differences smaller than that say nothing
SURE, AGAIN = 1.2, 1.0                  # it is that map if it fits so well, and less is enough to find it again after the camera has turned.
#                                         On other maps it is less than 0.9
CLEARLY = 1.8                           # so many times better than any other map
KEEPS, BETTER = 0.6, 1.5                # it still stands like that if it fits so well compared with before, or if no other way is so many
#                                         times better: enemies and units stand in front of the path, and the light changes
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
        there = (deep > 4) & (ahead < FAR) & (u > 2) & (u < self.w - 3) & (v > 2) & (v < self.h - 3)
        return np.where(there, v * self.w + u, self.h * self.w)


@dataclass(frozen=True)
class Map:
    name: str
    nights: tuple = ()                  # (whether it is one of the event, the game, the night)
    ways: tuple = ()                    # the corners of each way the enemies walk, from where they come in to where they get out
    faces: tuple = (0.0, 360.0)         # how far to the right the camera can look when a match begins, in degrees: the game turns it
    #                                     towards the middle of the map, but 4 to 14 degrees beside it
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

    def edges(self, inside, outside):
        """Places along the edges of the path, on it and beside it: (x, z) of each, twice."""
        within, beside = [], []
        for x0, z0, x1, z1 in self.pieces:
            along, across = np.arange(x0 + EVERY / 2, x1, EVERY), np.arange(z0 + EVERY / 2, z1, EVERY)
            for z, way in (z0, -1), (z1, 1):
                within.append((along, np.full(len(along), z - way * inside)))
                beside.append((along, np.full(len(along), z + way * outside)))
            for x, way in (x0, -1), (x1, 1):
                within.append((np.full(len(across), x - way * inside), across))
                beside.append((np.full(len(across), x + way * outside), across))
        within, beside = np.hstack(within), np.hstack(beside)
        fine = self.is_path(*within) & ~self.is_path(*beside)
        _, one = np.unique(np.round(np.vstack([within, beside])[:, fine] * 4), axis=1, return_index=True)                 # pieces overlap
        one = one[::max(1, round(len(one) / MANY))]
        return np.float32(within[:, fine][:, one]), np.float32(beside[:, fine][:, one])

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
        """The view in this picture after the one before it. That is the answer as long as it is right. Turning the camera changes
        nothing but the direction. None if the path isn't to be seen."""
        seen, before = Seen(img), np.array([last.numbers()])
        now = float(fits(seen, self.fine_edges, before)[0])
        if now >= KEEPS * last.fits:
            return last
        behind = np.hypot(last.x, last.z)
        turn = lambda a: np.stack([-np.sin(a) * behind, np.cos(a) * behind, a, np.full(len(a), last.down), np.full(len(a), last.high)], axis=-1)
        turns = np.radians(np.arange(0, 360, 3.0))
        first = turns[np.argsort(-fits(seen, self.wide_edges, turn(turns)))[:4]]
        turns = (first[:, None] + np.radians(np.arange(-2, 2.01, 0.25))).ravel()
        much = fits(seen, self.fine_edges, turn(turns))
        best = int(np.argmax(much))
        if max(now, much[best]) < AGAIN:
            return None
        if much[best] < BETTER * now:
            return replace(last, fits=now)
        return View(*map(float, turn(turns[best:best + 1])[0]), float(much[best]))

    @cached_property
    def wide_edges(self):
        return self.edges(INSIDE, OUTSIDE)

    @cached_property
    def fine_edges(self):
        return self.edges(CLOSE_IN, CLOSE_OUT)


def fits(seen, edges, views):
    """How well the edges of the path are where they should be, for each of those views. That is how much the floor on one side of
    them differs from the other, compared with how much that varies from place to place."""
    a, b = (seen.places(side, views) for side in edges)
    fine = seen.fine[a] & seen.fine[b]
    apart, many = (seen.look[a] - seen.look[b]) * fine[..., None], np.maximum(1, fine.sum(axis=1))
    mean = apart.sum(axis=1) / many[:, None]
    varies = np.einsum("kni,knj->kij", apart, apart) / many[:, None, None] - mean[:, :, None] * mean[:, None] + NOISE * np.eye(3)
    much = np.einsum("ki,kij,kj->k", mean, np.linalg.inv(varies), mean)
    return much * many / (many + ENOUGH * len(edges[0][0]))


def stand(turn, down, back, head=HEAD):
    """The view of a camera behind somebody who stands where you begin: (x, z, turn, down, high), one row for each."""
    turn, down, back, head = np.broadcast_arrays(*map(np.float64, (turn, down, back, head)))
    behind = back * np.cos(down)
    return np.stack([-np.sin(turn) * behind, np.cos(turn) * behind, turn, down, head + back * np.sin(down)], axis=-1)


def lay(seen, one, tilt=None, turned=0.0, chance=None):
    """The best view of that map in this picture: (how well it fits, how the camera stands: turn, down, back, head)."""
    chance = chance or np.random.default_rng(1)
    downs = (tilt - 0.7, tilt + 0.7) if tilt else (18.5, 21, 23.5, 26, 28.5)
    first = np.stack(np.meshgrid(np.radians(np.arange(one.faces[0], one.faces[1] + 1, 3.0) + turned), np.radians(downs), (13.0, 15.5, 18.0), (HEAD,)), axis=-1).reshape(-1, 4)
    much = fits(seen, tuple(side[:, ::2] for side in one.wide_edges), stand(*first.T))
    best = first[np.argsort(-much)[:12]]
    step = np.array([np.radians(1.5), np.radians(0.8), 1.2, 0.25])
    low = np.array([-99, np.radians(tilt - 1.3 if tilt else DOWN[0]), BACK[0], HEADS[0]])
    high = np.array([99, np.radians(tilt + 1.3 if tilt else DOWN[1]), BACK[1], HEADS[1]])
    for k in range(6):
        more = np.repeat(best, 24, axis=0) + chance.normal(size=(24 * len(best), 4)) * step * 0.62 ** k
        every = np.vstack([best, np.clip(more, low, high)])
        much = fits(seen, one.wide_edges if k < 2 else one.fine_edges, stand(*every.T))
        order = np.argsort(-much)
        best = every[order[:12 if k < 2 else 6]]
    return float(much[order[0]]), best[0]


def find(img, maps, tilt=None, turned=0.0):
    """(which of these maps the picture shows, how the camera stands on it), or None. turned: how far that has turned to the right since
    the match began, in degrees."""
    if not maps:
        return None
    seen, found = Seen(img), []
    for one in maps:
        much, how = lay(seen, one, tilt, turned)
        found.append((much, one, how))
    found.sort(key=lambda it: -it[0])
    if found[0][0] < SURE or len(found) > 1 and found[0][0] < CLEARLY * found[1][0]:
        return None
    much, one, how = found[0]
    return one, View(*map(float, stand(*how)), much)
