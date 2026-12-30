"""The maps of the nights. Each one is always the same, you always begin at the same place on it, and the camera stands behind you. So
all it takes to know the whole path is how the camera is turned: it lays the map over the picture in every direction, and looks
whether the path is on one side of its edges and the floor on the other. On every map those two have their own colours.

Places on a map are in studs from where you begin: x to the right and z towards you, for somebody who looks along the map's
straight pieces."""
from dataclasses import dataclass, replace
from functools import cache, cached_property

import cv2
import numpy as np

from . import layout
from .camera import HALF_HIGH, HEAD, TILTED
from .endless import GOOD, REACH, View

HIGH = 360                              # pictures are looked at so high
WIDE, CLOSE, CLOSER = 1.5, 0.8, 0.5     # studs from the edge of the path to the places it compares on both sides of it: at first, when
#                                         it knows about where the edge is, and to find that out exactly
EVERY, MANY = 1.0, 360                  # those are so many studs apart, and so many of them are enough
FAR = 75.0                              # edges further away than that don't count
DOWN, BACK, HEADS = (17.5, 30.5), (12.0, 20.5), (4.0, 5.8)     # how the camera can stand: degrees, and studs from and up to your head
MOVED = 2.5                             # you can be so far beside the place where you begin
LITTLE = 0.15                           # with so much of all edges in sight half of what they say counts
SAID, SURE, SURER, CLEARLY = 0.4, 0.45, 0.53, 1.3    # it is that map if so much of its edges is where it should be: when the page with the
#                                         votes said so, when only that night was chosen, and when nobody knows. Then also so many times more
#                                         than on any other map. On 311 pictures that was so for the right one of ten on 200, never for a wrong one
AS_WELL = 1.15                          # and so many times more than on any map that says too little by itself. That costs one of those 200
HIDDEN = 0.4                            # after a finger it still stands like that if it is so much of what it was before: in 295 moves the old
#                                         view was 0.39 of that at most, and with units and enemies in front of the path never less than 0.4
TILTS, ALONE, APART_BY, SAME = 0.3, 1.5, (8, 4), 0.9    # on a phone a finger tilts it as well. A tilted view only has to fit so much, with
#                                         units and enemies in front of the path, but so many times as well as any that is more than so many degrees
#                                         away, by its turn or by its tilt. Else it was only turned, if that fits nearly as well as the best tilted
#                                         one: so much of it. Of 295 moves that found 238 again, 8 a little beside where it is, 2 wrong, and 44 not at all
THERE, CHANCE = 0.15, 0.25              # late in a match hardly anything of the path is left to be seen. So where the camera has to look, because
#                                         it did so before or has just been turned there, a view only has to fit so much. Others get that by chance
CLEAR, AWAY = 1.2, 0.35                 # after it has turned the camera itself, and that looks somewhere else than it should: so many times better
#                                         than every other direction, and so much of the path where it should be. On 110 real pictures the right
#                                         direction was always the best, on 106 of them by that much, and with a wall in front it was 0.3 at most
KEEPS, AGAIN, BETTER = 0.6, 0.4, 1.4    # the camera still stands like that if it is so much of what it was before. Else it has turned if
#                                         another direction is that good, and so many times better than this one
APART, BESIDE = 2.0, 1.1                # places for units are so many studs apart, and so far from the edge of the path
LATER = 1.0                             # the end of a way counts so much more than where the enemies come in
NEARER = None, (40.0, 0.45), (30.0, 0.35)      # once a night went well, units come nearer to the entrance, in these steps. A piece of the way
#                                         that is so many studs further along only counts a third as much then, and a place has to be worth so much
#                                         as the best one is without that. In pretend nights the first step takes a tenth to a half less
#                                         time with units that are 1.2 times as strong as they have to be, the second one a little less again
STILL, FAIR = 0.5, 0.3                  # with units that are 1.9 times as strong. What a place is worth without that still counts so much then,
#                                         and one that is worth so much without it doesn't get worse than that: else it would run out of good places
EXIT = -1                               # and that is the first step from the other end: near to where the enemies go out
MIDDLE = -2                             # the middle of the map, if the path goes round a tree there. Units inside that ring reach across it, so what
INSIDE, ASIDE = (15.0, 27.0), 0.7       # counts is how much of the path is so near, see REACH, and any other place is only worth so much of that then
PATIENCE = 5                            # after a night in which that went wrong it takes so many times as many good ones until the next try
NOBODY = 0.05                           # and a way that nobody takes yet only counts so much
RANGE = 20.0                            # studs: so far units reach on a night, as their cards say. The first ones meet the first enemies there
WOOD = 0.4                              # until the lamps are on the path looks like the wood that it lies on where it is higher than the floor. So
#                                         edges there can also count so much less. On 20 pictures of such nights 0.25 and 0.6 did worse
PARTS, TOGETHER = 18, 80                # a picture is worked out in so many parts, and so many views are laid over it at once: what doesn't
#                                         fit into the quick memory of a processor takes it two to four times as long, and there is a
#                                         look at the map three times a second
STEPS = np.log2(np.arange(256, dtype=np.float32) + 3)          # how bright each colour from 0 to 255 is, in steps like the eye's


class Seen:
    """What a picture shows: how bright and how red and blue it is at each place, in steps like the eye's, and what of it is map."""

    def __init__(self, img):
        h, w = img.shape[:2]
        self.h, self.w = HIGH, round(HIGH * w / h)
        small = cv2.GaussianBlur(cv2.resize(img, (self.w, self.h), interpolation=cv2.INTER_AREA), (0, 0), 0.7)
        look = []
        for lines in np.array_split(small, PARTS):
            b, g, r = cv2.split(cv2.LUT(lines, STEPS))
            look.append(cv2.merge([(b + g + r) / 3, 1.5 * (r - g), 1.5 * (b - (r + g) / 2)]).reshape(-1, 3))
        fine = np.ones((self.h, self.w), bool)
        for x0, y0, x1, y1 in layout.front_of(img):
            fine[round(y0 * self.h):round(y1 * self.h), round(x0 * self.w):round(x1 * self.w)] = False
        self.look = np.vstack([*look, np.zeros((1, 3), np.float32)])                       # the last one is for all that is nowhere
        self.fine = np.append(fine.ravel(), False)

    def places(self, points, views):
        """The number of the dot in the picture at which each of these places on the map is, for each of those views."""
        x, z, turn, down, high = (np.float32(v)[:, None] for v in views.T)
        sin, cos, s, c = np.sin(turn), np.cos(turn), np.sin(down), np.cos(down)
        if len(points) > 2:                                                         # so much nearer to the camera's height they are
            high = high - points[2]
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
    since: tuple = ()                   # the first wave that takes each way, where that isn't the first one for all of them
    more: tuple = ()                    # what else of the floor looks like the path, as the corners of ways that nobody takes
    ups: tuple = ()                     # how high above the floor the path is at each corner of each way, where it isn't flat
    begin: float = 0.0                  # how high above the floor you begin
    shown: tuple = ()                   # what of the path can be seen, where walls hide the rest or it is too dark. Empty: all of the ways
    unseen: tuple = ()                  # or, the other way round, where houses and doors hide it: x and z of two corners
    nearer: int = len(NEARER) - 1       # the last step of NEARER that makes sense there: too near they reach next to nothing of some way
    squares: float = 0.0                # the floor has light and dark squares that are so wide, and looks says how the path differs from the mean
    first: float = 0.0                  # hardly anything of the path is in sight where you begin: so far the camera has to turn to the right
    tree: tuple = ()                    # something large stands there: x, z, how far it reaches to the sides, and how high it is, like a cone

    @cached_property
    def pieces(self):
        return self._pieces(self.ways + self.more)

    def _pieces(self, ways):
        """The straight pieces of the path: the four corners of each, one after the other. They have square ends, but where the way turns
        by anything else than 90 degrees both go on until their edges meet: that makes a pointed corner."""
        out = set()
        for way in ways:
            way = np.array(way, float)
            go = np.diff(way, axis=0)
            if self.ups:                                                        # where only its height changes it goes straight on
                way = way[[True, *(np.abs(go[:-1, 0] * go[1:, 1] - go[:-1, 1] * go[1:, 0]) > 0.01), True]]
                go = np.diff(way, axis=0)
            go /= np.hypot(*go.T)[:, None]
            for a, b, before, along, after in zip(way, way[1:], (go[0], *go), go, (*go[1:], go[-1])):
                piece, across = [], np.array([-along[1], along[0]])
                for at, end, other, side in (a, -1, before, -1), (b, 1, after, -1), (b, 1, after, 1), (a, -1, before, 1):
                    turns, same = other[0] * along[1] - other[1] * along[0], other @ along      # the turn's sine and cosine
                    more = side * turns / (1 + same) if abs(turns * same) > 0.01 else end       # so far this edge goes on, in halves
                    piece.append(tuple(at + self.half * (side * across + more * along)))
                first = piece.index(min(piece))                                 # so a piece that two ways share is there once
                out.add(tuple(piece[first:] + piece[:first]))
        return np.array(sorted(out))

    def _beyond(self, x, z, pieces=None):
        """How far those places are beyond each of the four sides of each piece, less than 0 on the piece's side of it."""
        pieces = self.pieces if pieces is None else pieces
        go = np.roll(pieces, -1, axis=1) - pieces
        go /= np.linalg.norm(go, axis=2, keepdims=True)
        return go[..., 1:] * (x - pieces[..., :1]) - go[..., :1] * (z - pieces[..., 1:])

    def hidden(self, points, views):
        """Which of these places on the floor are behind the tree, one row for each of those views."""
        x, z, wide, high = self.tree
        x0, z0, _, _, up = (np.float32(v)[:, None] for v in np.asarray(views).T)
        a, b, x0, z0 = np.float32(points[0]) - x0, np.float32(points[1]) - z0, x0 - np.float32(x), z0 - np.float32(z)
        k = np.clip(-(x0 * a + z0 * b) / np.maximum(1e-6, a * a + b * b), 0, 1)                 # there the line to that place is nearest to it
        reach = np.maximum(0, wide * (1 - up * (1 - k) / high))
        return (x0 + k * a) ** 2 + (z0 + k * b) ** 2 < reach * reach

    def is_path(self, x, z, pieces=None):
        return (self._beyond(x, z, pieces) <= 0).all(axis=1).any(axis=0)

    def up(self, x, z):
        """How high above the floor the path is where it is nearest to those places."""
        near, out = np.full(np.shape(x), np.inf), np.zeros(np.shape(x))
        for way, ups in zip(self.ways, self.ups):
            for (ax, az), (bx, bz), low, high in zip(way, way[1:], ups, ups[1:]):
                along = np.clip(((x - ax) * (bx - ax) + (z - az) * (bz - az)) / ((bx - ax) ** 2 + (bz - az) ** 2), 0, 1)
                far = np.hypot(ax + along * (bx - ax) - x, az + along * (bz - az) - z)
                near, out = np.minimum(near, far), np.where(far < near, low + along * (high - low), out)
        return out

    @cache
    def edges(self, away):
        """Places along the edges of the path, so far from them on it and beside it: (x, z) of each, twice. And how high the path is there, if
        it isn't flat."""
        within, beside, pieces = [], [], self._pieces(self.shown + self.more) if self.shown else self.pieces
        for piece in pieces.tolist():
            for side in zip(piece, piece[1:] + piece[:1]):
                a, b = np.array(sorted(side))
                long = np.hypot(*(b - a))
                go = (b - a) / long
                at, out = a + np.arange(EVERY / 2, long, EVERY)[:, None] * go, away * np.array([go[1], -go[0]])
                within += [at - out, at + out]                                  # only one of the two has the path on the right side
                beside += [at + out, at - out]
        within, beside = np.vstack(within).T, np.vstack(beside).T
        fine = self.is_path(*within, pieces) & ~self.is_path(*beside, pieces) & (np.hypot(*within) < FAR)             # nobody sees the
        fine &= ~self.is_path(*beside)                                          # others from where you begin. And no edge where it goes on
        for x0, z0, x1, z1 in self.unseen:
            fine &= ~((within[0] > x0) & (within[0] < x1) & (within[1] > z0) & (within[1] < z1))
        _, one = np.unique(np.round(np.vstack([within, beside])[:, fine] * 4), axis=1, return_index=True)                 # pieces overlap
        one = one[::max(1, round(len(one) / MANY))]
        within, beside = within[:, fine][:, one], beside[:, fine][:, one]
        if self.ups:
            up = self.up(*within)
            within, beside = np.vstack([within, up]), np.vstack([beside, up])
        return np.float32(within), np.float32(beside)

    def fits(self, seen, away, views, few=1):
        """How much of the path's edges is where it should be, for each of those views, 0 to 1. few: only every so manyth place."""
        if len(views) > TOGETHER:
            return np.concatenate([self.fits(seen, away, views[i:i + TOGETHER], few) for i in range(0, len(views), TOGETHER)])
        within, beside = (side[:, ::few] for side in self.edges(away))
        a, b = seen.places(within, views), seen.places(beside, views)
        there, floor = seen.fine[a] & seen.fine[b], seen.look.take(b, axis=0)
        if self.tree:
            there &= ~self.hidden(within, views)
        if self.squares:                                # there and on the next square
            c = seen.places(beside + (beside - within)[::-1] * np.float32([[-1], [1]]) * self.squares / (2 * away), views)
            there, floor = there & seen.fine[c], (floor + seen.look.take(c, axis=0)) / 2
        apart, size = seen.look.take(a, axis=0) - floor, np.linalg.norm(self.looks)
        same = apart @ np.float32(np.array(self.looks) / size)
        light, red, blue = np.moveaxis(apart ** 2, -1, 0)
        other = np.sqrt(np.maximum(0, light + red + blue - same ** 2))
        good = np.clip((2 * same - other) / size, 0, 1) * there
        out = good.sum(axis=1) / (there.sum(axis=1) + LITTLE * there.shape[1])
        if len(within) > 2 and within[2].any():
            counts = np.where(within[2] > 0, np.float32(WOOD), np.float32(1))
            out = np.maximum(out, good @ counts / (there @ counts + LITTLE * counts.sum()))
        return out

    @cached_property
    def _steps(self):
        """Places along each way, a stud apart: x and z, how far along they are, and how long the way is."""
        out = []
        for way in self.ways:
            corners = np.array(way, float)
            long = np.append(0, np.cumsum(np.hypot(*np.diff(corners, axis=0).T)))
            at = np.arange(0.5, long[-1])
            out.append((np.interp(at, long, corners[:, 0]), np.interp(at, long, corners[:, 1]), at, long[-1]))
        return out

    def _reached(self, x, z, counts=lambda at, long: 1 + LATER * at / long, reach=None):
        """How much of each way units at these places reach, one row for each way. counts: how much the pieces of it count that are so far
        along a way that is so long. reach: how far units reach."""
        reach = reach or (REACH if self.tree else (REACH[0], RANGE))
        return np.stack([(np.clip((reach[1] - np.hypot(x[:, None] - a, z[:, None] - b)) / (reach[1] - reach[0]), 0, 1) * counts(at, long)).sum(axis=1)
                         for a, b, at, long in self._steps])

    @cache
    def places(self):
        """(x, z, worth) of the places where units can stand. What each is worth is how much of the enemies' ways a unit there reaches,
        and a little more for the end of them."""
        a, b = np.hstack([way[:2] for way in self._steps])
        x, z = (v.ravel() for v in np.meshgrid(np.arange(a.min() - REACH[1], a.max() + REACH[1], APART),
                                               np.arange(b.min() - REACH[1], b.max() + REACH[1], APART)))
        out = np.maximum(0, self._beyond(x, z))                                 # beyond the tip of a pointed corner it is even further
        fine = (np.hypot(out[:, ::2].max(axis=1), out[:, 1::2].max(axis=1)) >= BESIDE).all(axis=0)
        if self.floor:
            fine &= np.any([(x >= x0) & (x <= x1) & (z >= z0) & (z <= z1) for x0, z0, x1, z1 in self.floor], axis=0)
        x, z = x[fine], z[fine]
        worth = self._reached(x, z).sum(axis=0)
        fine = worth > 0
        return x[fine], z[fine], worth[fine] / worth.max()

    @cache
    def shares(self, near=0):
        """How much of each way a unit at each of those places reaches, one row for each way: 1 at the best place there is for it. near: the
        step of NEARER, or EXIT or MIDDLE."""
        x, z, _ = self.places()
        if near == MIDDLE:
            out = self._reached(x, z, reach=INSIDE)
        elif not near:
            out = self._reached(x, z)
        else:
            out = self._reached(x, z, lambda at, long: np.exp(-(at if near > 0 else long - at) / NEARER[abs(near)][0]))
        return out / np.maximum(1e-9, out.max(axis=1, keepdims=True))

    def worth(self, units, wave=None, near=0):
        """What each of those places is worth when these units stand there already, as (x, z, level). They have to stop the enemies on every
        way, so the one that they reach least counts most. wave: the one that it is in. A way that nobody takes in this one or the next
        counts for next to nothing then. near: the step of NEARER, or EXIT or MIDDLE."""
        if near == MIDDLE:
            if not self.tree:                          # there the middle is where they reach most
                return self.worth(units, wave)
            out = self._worth(units, wave, near) * np.where(self.inside, 1, ASIDE)
            return out / out.max()
        if near:
            all_of_it = self.worth(units, wave)
            early = self._worth(units, wave, near) * (all_of_it >= NEARER[abs(near)][1])
            early = early / early.max()
            out = FAIR + (1 - FAIR) * np.maximum(early, STILL * all_of_it)
            return np.where(np.maximum(early, all_of_it) >= FAIR, out, all_of_it)
        comes = self._comes(wave)
        return self.places()[2] if len(self.ways) < 2 or not units and np.all(comes == 1) else self._worth(units, wave)

    def _comes(self, wave):
        return 1.0 if wave is None else np.where(np.array(self.since or [0] * len(self.ways)) > wave + 1, NOBODY, 1.0)

    def _worth(self, units, wave, near=0):
        x, z, level = np.array(units, float).reshape(-1, 3).T
        there = np.hypot(self.places()[0][:, None] - x, self.places()[1][:, None] - z).argmin(axis=0)
        have = self.shares(near)[:, there] @ level
        out = (self._comes(wave) / (1 + have)) @ self.shares(near)
        return out / out.max()

    @cached_property
    def begins(self):
        """How far the enemies have come before a unit at each of those places reaches them, in studs: the mean of all ways."""
        x, z, _ = self.places()
        near = [(np.hypot(x[:, None] - a, z[:, None] - b) <= RANGE, at, long) for a, b, at, long in self._steps]
        return np.mean([np.where(one.any(axis=1), at[one.argmax(axis=1)], long) for one, at, long in near], axis=0)

    @cached_property
    def inside(self):
        """Which of those places are nearer to the tree than the path comes anywhere."""
        away = lambda x, z: np.hypot(x - self.tree[0], z - self.tree[1])
        return away(*self.places()[:2]) < min(away(*way[:2]).min() for way in self._steps)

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

    def find(self, img, last, still=True, tilts=False, there=None, beside=2.0, tilt=None, nearly=None):
        """The view in this picture after the one before it, and that is the answer as long as it can be right: what hides the path goes
        away again. Turning the camera changes nothing but the direction. None if it has turned and the path isn't to be seen. tilts:
        a finger has been on the game, on a phone. That turns the camera and tilts it as well. there: where it has to look after that,
        if anything says so, or up to so many degrees beside it. tilt: how steeply it looks down, if the picture says that. nearly: a list for
        the best tilted view, and what the picture shows, when that isn't sure because another one fits nearly as well."""
        seen = Seen(img)
        now, found = float(self.fits(seen, CLOSE, last.turned())[0]), None
        if there:
            found = self._near(seen, there, there, beside)
            if found.fits >= max(now, KEEPS * there.fits):
                return found
        if now >= KEEPS * last.fits and not (found and found.fits > now):
            return last
        tilted = 0.0
        if tilts:
            if not there and now >= max(CHANCE, HIDDEN * last.fits):               # the finger has only tapped. Units and enemies are in front
                return last                                                        # of the path
            tilted, other, view = self._tilted(seen, last, tilt)                   # that takes ten times as long as looking for a turn
            found = found or self._near(seen, last, last)
            if there and abs(view.turn_to(there)) < beside:                        # the best one of all looks there as well
                found = max(found, self._near(seen, there, view), key=lambda one: one.fits)
            if found.fits >= max(THERE, tilted / ALONE if there else tilted):
                return last if not there and now >= SAME * found.fits else found
            if tilted >= max(TILTS, BETTER * now, ALONE * other):
                back = last.behind / np.cos(last.down)         # and now exactly: a small mistake in the last view gets larger with each turn
                near = np.array([[view.turn, view.down, back, view.high - back * np.sin(view.down), 0.0]])
                return max(view, _exactly(seen, self, np.degrees(view.down), near)[1], key=lambda one: one.fits)
            if nearly is not None and tilted >= TILTS:
                nearly.append((view, seen))
        turns = np.radians(np.arange(0, 360, 3.0))
        first = turns[np.argsort(-self.fits(seen, WIDE, last.turned(turns)))[:4]]
        turns = (first[:, None] + np.radians(np.arange(-2, 2.01, 0.25))).ravel()
        much = self.fits(seen, CLOSE, last.turned(turns))
        best = int(np.argmax(much))
        if much[best] >= max(AGAIN, BETTER * now, SAME * tilted):                  # no tilted one fits better, so it was only turned
            return Stands(*map(float, last.turned(turns[best:best + 1])[0]), float(much[best]), last.behind)
        return last if still else None

    def by_both(self, img, view, was, other, angle, beside):
        """The view in this picture: this one, or the one that it has if that other view was right in an earlier picture, so many degrees before.
        Hardly anything of the path may be in sight in one of them, and there a wrong view can fit better. Only the right one fits in both."""
        here, there = (self._near(seen, one, one, beside) for seen, one in ((Seen(img), other.after(angle)), (was, view.after(-angle))))
        better = here.fits > view.fits / 2 and here.fits + other.fits > view.fits + there.fits
        return here if better and abs(here.turn_to(view)) > APART_BY[0] else view

    def again(self, img, before, view):
        """The view in this picture once the camera looks about where it did before your finger turned and tilted it. As long as you haven't
        walked you stand where you did then, and its units are where that view had them."""
        return self._near(Seen(img), before, view)

    def swiped(self, img, there, beside):
        """The view in this picture after a swipe that should have turned the camera to there, up to so many degrees beside it. None if the path
        doesn't fit there. Half of what it was before is enough: from there less of the path can be in sight."""
        found = self._near(Seen(img), there, there, beside)
        return found if found.fits >= max(CHANCE, there.fits / 2) else None

    def anywhere(self, img, there, beside):
        """The view in this picture after it has turned the camera itself, so that this should look there, up to so many degrees beside it. On a
        busy computer the key can come up late, and then it looks anywhere. You still stand where you did, so this tries every direction.
        None if no one is clearly the best."""
        seen, turns = Seen(img), np.radians(np.arange(0, 360, 3.0))
        near = self._near(seen, there, there, beside)
        found = [near]
        for k in np.argsort(-self.fits(seen, WIDE, there.turned(turns))):
            one = there.looking(float(turns[k]), there.down)
            if len(found) <= 6 and all(abs(one.turn_to(other)) > 8 for other in found[1:]):
                found.append(self._near(seen, one, one, 3.0))
        best, enough = max(found, key=lambda one: one.fits), max(CHANCE, there.fits / 2)
        if abs(best.turn_to(there)) > beside + 10 and best.fits < CLEAR * near.fits:
            best = near                                # as good as any, and that is where it should look
        if abs(best.turn_to(there)) > beside + 10:
            enough = max(enough, AWAY, *(CLEAR * one.fits for one in found if abs(one.turn_to(best)) > 8))
        return best if best.fits >= enough else None

    def _near(self, seen, before, view, wide=2.0):
        """That, when the camera looks up to so many degrees beside where it does in that view."""
        turns, downs = np.array([view.turn]), np.array([view.down])
        for wide, high, step in (wide, 1.5, 0.5), (0.5, 0.5, 0.125):
            turns, downs = _around(turns, downs, wide, high, step)
            views = before.turned(turns, downs)
            much = self.fits(seen, CLOSE, views)
            best = int(np.argmax(much))
            turns, downs = turns[best:best + 1], downs[best:best + 1]
        was = float(self.fits(seen, CLOSE, view.turned())[0])
        if BETTER * much[best] < was:                  # you have walked as well
            return replace(view, fits=was)
        return replace(before.looking(*views[best][2:4]), fits=float(much[best]))

    def _tilted(self, seen, last, tilt=None):
        """The best view after the camera was turned around you and tilted as well, which is what a finger does: (how well it fits, how well
        the best one does that stands somewhere else, that view). It stays as far from your head as it was. When you have walked away, some
        view fits by chance: on real pictures 13 of 137, and only 3 when those don't count that aren't tilted as the picture says."""
        low, most = np.radians(TILTED)
        downs = np.arange(low, most + 0.01, np.radians(2.0)) if tilt is None else np.clip(np.radians([tilt - 2, tilt, tilt + 2]), low, most)
        turns, downs = (v.ravel() for v in np.meshgrid(np.radians(np.arange(0, 360, 3.0)), downs))
        best = np.argsort(-self.fits(seen, WIDE, last.turned(turns, downs), 2))[:6]
        turns, downs = _around(turns[best], downs[best], 2.0, 1.5, 0.5)
        much = self.fits(seen, CLOSE, last.turned(turns, downs))
        best = int(np.argmax(much))
        apart = np.abs((turns - turns[best] + np.pi) % (2 * np.pi) - np.pi) > np.radians(APART_BY[0])
        if tilt is None:
            apart |= np.abs(downs - downs[best]) > np.radians(APART_BY[1])
        other = float(much[apart].max(initial=0.0))
        turns, downs = _around(turns[best:best + 1], downs[best:best + 1], 0.5, 0.5, 0.125)
        views = last.turned(turns, downs)
        much = self.fits(seen, CLOSE, views)
        best = int(np.argmax(much))
        return float(much[best]), other, Stands(*map(float, views[best]), float(much[best]), float(last.behind / np.cos(last.down) * np.cos(downs[best])))


@dataclass(frozen=True)
class Stands(View):
    """Where the camera stands on the map of a night, and how far that is behind you."""
    behind: float = 0.0

    def looking(self, turn, down):
        return replace(super().looking(turn, down), behind=float(self.behind / np.cos(self.down) * np.cos(down)))


def _around(turns, downs, wide, high, step):
    """All directions up to so many degrees beside and above those, so many degrees apart."""
    a, b = np.meshgrid(np.radians(np.arange(-wide, wide + 0.01, step)), np.radians(np.arange(-high, high + 0.01, step)))
    return (turns[:, None] + a.ravel()).ravel(), np.clip((downs[:, None] + b.ravel()).ravel(), *np.radians(TILTED))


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
    every = np.stack(np.meshgrid(np.radians(np.arange(0, 360, 3.0)), np.radians(downs), (13.0, 15.5, 18.0), (HEAD + one.begin,), (0.0,)), axis=-1)
    every = every.reshape(-1, 5)
    much = one.fits(seen, WIDE, stand(*every.T), 2)
    best = np.argsort(-much)[:12]
    return much[best], every[best]


def _exactly(seen, one, tilt, best):
    """The best view near those: (how well it fits, that view)."""
    chance, step = np.random.default_rng(1), np.array([np.radians(1.5), np.radians(0.8), 1.2, 0.25, 0.8])
    low = np.array([-99, np.radians(tilt - 1.3 if tilt else DOWN[0]), BACK[0], HEADS[0] + one.begin, -MOVED])
    high = np.array([99, np.radians(tilt + 1.3 if tilt else DOWN[1]), BACK[1], HEADS[1] + one.begin, MOVED])
    for k in range(6):
        more = np.repeat(best, 24, axis=0) + chance.normal(size=(24 * len(best), 5)) * step * 0.62 ** k
        every = np.vstack([best, np.clip(more, low, high)])
        much = one.fits(seen, WIDE if k < 2 else CLOSE if k < 4 else CLOSER, stand(*every.T))
        best = every[np.argsort(-much)[:12 if k < 2 else 6]]
    view = stand(*best[0])
    fits = float(one.fits(seen, CLOSE, view[None])[0])
    return fits, Stands(*map(float, view), fits, float(best[0][2] * np.cos(best[0][1])))


def nearest(img, maps, tilt=None):
    """The two of these maps that fit the picture best: (how well, how the camera stands on it, which map). tilt: how far down the camera
    looks, in degrees, if that is known."""
    seen = Seen(img)
    rough = sorted(((*_roughly(seen, one, tilt), one) for one in maps), key=lambda it: -it[0][0])
    return sorted(((*_exactly(seen, one, tilt, best), one) for _, best, one in rough[:2]), key=lambda it: -it[0])


def find(img, maps, tilt=None, sure=SURE, others=()):
    """(which of these maps the picture shows, how the camera stands on it), or None. sure: how well it has to fit. others: maps that it
    can show just as well, but that say too little by themselves."""
    if not maps:
        return None
    found = nearest(img, maps, tilt)
    if found[0][0] < sure or len(found) > 1 and found[0][0] < CLEARLY * found[1][0]:
        return None
    if others and found[0][0] < AS_WELL * nearest(img, others, tilt)[0][0]:
        return None
    return found[0][2], found[0][1]
