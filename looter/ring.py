"""The map of Christmas Endless: a ring round a tree, with a door at each of its six corners. The enemies come in through five of them, walk
round the ring, and leave through the sixth. Those from the door just behind that one go round it either way. You can begin anywhere on the
map, and it looks the same from six sides. So the path tells where the camera stands, and only the dots on the doors from which of those
sides: those of the way out are red, all others are blue."""
import math
from dataclasses import replace

import cv2
import numpy as np

from . import camera, layout
from .camera import HALF_HIGH, HEAD
from .maps import CLOSE, CLOSER, WIDE, Map, Seen, Stands, stand

SIDE, DOOR, STAIRS = 28.7, 22.0, 12.5   # studs from the middle to each corner, from there to the door, and to where the way out goes up
HALF = 2.95                             # and half of how wide the path is
OUT, BEGINS = 3, (4, 5, 0, 1, 2)        # the corners are counted the way the enemies walk. The one at the way out, and where they come in
DOTS = (20.4, 6.9, 8.4), (22.0, 6.4, 13.4)      # where the dots are at a blue and at a red door: from the corner, to both sides of the way, and
#                                         how high above the floor
INSIDE, BESIDE = 1.0, (2.7, 3.5)        # so far from its middle all of it has the dot's colour, and there is the door, which is light grey
SIZE, OFF = (3.8, 16.0), 2.2            # how large a dot can look, in square studs, and how far it can be from where it should be
GREY, DARK = 80, 45                     # how strong the door's colour can be at most, and how dark it can be: that is before the first wave
OWN, GLOW = 0.75, 0.6                   # on all but the lowest graphics a dot shines onto all that is beside it. All of the dot has more than so
#                                         much of its strongest colour, and the door has at least so much of the dot's colour as of the others
FAR, CLEAR, DOOR_IS = 115.0, 4.5, 1.25  # dots further away than that are too small, and it is good at them when a stud is so many dots of the
#                                         picture. A door is so much lighter than the floor
CONE = 9.0, 16.5                        # how far the tree reaches to the sides, and how high it is
TREE, PRESENTS = 12.5, 9.0              # so near to the middle no unit can stand, there are the tree and its presents: to the sides, and slanting
HOUSES = 40.0                           # and beyond that are the houses
STARTS = (45, -25.8), (43.4, 22.1), (-0.7, 40.2), (-38.2, 37), (-38.3, -35.6), (-0.4, -36), (-52.2, 18.5), (-15.1, -8.9), (15.8, 8.5)
START = 2.8                             # the game puts you at about one of these places. You still stand there if it is less than that
ROOM, SPOTS, TURNS = 74.0, 3.0, 5.0     # so far from the middle you can have walked. It looks at places so many studs apart, in directions so
#                                         many degrees apart
BACKS, DOWNS = (13.5, 17.0), (19.5, 23.0, 26.5)         # and with the camera so far from your head, looking down like that if it doesn't know better
FIRST, KEPT, APART = 1500, 10, (4.0, 8.0)       # the best of them, with the tree where it should be, are looked at closely: so many, and so many
#                                         studs or degrees from each other
ALL_SAY, CERTAIN = 0.65, 0.8            # so much the path, the dots and the tree have to be worth together for it to say where you are, and so much
#                                         to be certain at the first look
SAME = 4.0                              # you still stand where you did if it is less than that
COUNTS, TREE_IS, GREEN = 0.06, 0.2, 12  # each dot that is where it should be counts so much more than the path does, and so much the tree being there
#                                         or not. It is that much greener than it is blue or red
BEGAN, AGAIN = 0.15, 0.1                # and so much that a match can begin there, and that it has found the same place in another direction
MORE, OTHER = 3, 14                     # how often it turns the camera to a door that it knows nothing about, after once round, and so many degrees
#                                         further it is another direction
RED, BLUE, NONE, TELLS = 3, -2, 1, 2    # what each of the first two dots of a door says about the way out being there, and what each of two looks at
#                                         a door without blue ones does. And so far ahead of all others the right one has to be
BEGUN = 1, 2                            # what it says that a match can begin there: later you can have walked, but not right after it has begun
SHOWN = 1.4                             # so many studs round its middle a dot has to be in sight


def _at(corner, out=0.0, aside=0.0):
    """The place so far outside of that corner, and so far to the side of the way there."""
    turn = math.radians(60 * corner)
    return (SIDE + out) * math.cos(turn) - aside * math.sin(turn), (SIDE + out) * math.sin(turn) + aside * math.cos(turn)


def _way(first, back=False):
    """The way of those who come in at that corner. back: the short one, against the way that all others walk."""
    corners = [_at(k % 6) for k in ((first, OUT) if back else range(first, OUT + 1 + 6 * (first > OUT)))]
    return tuple((round(x, 1), round(z, 1)) for x, z in (_at(first, DOOR), *corners, _at(OUT, STAIRS)))


def _floor():
    """Where units can stand: all round the tree, up to where the houses begin."""
    near, far = PRESENTS, TREE
    sides = (-HOUSES, -HOUSES, HOUSES, -far), (-HOUSES, far, HOUSES, HOUSES), (-HOUSES, -far, -far, far), (far, -far, HOUSES, far)
    return sides + tuple((min(x, y), min(z, w), max(x, y), max(z, w)) for x, y in ((-far, -near), (near, far)) for z, w in ((-far, -near), (near, far)))


MAP = Map("Christmas Endless", ways=(*(_way(k) for k in BEGINS), _way(BEGINS[0], True)), looks=(-0.25, -1.6, 0.37), half=HALF, floor=_floor(),
          tree=(0.0, 0.0, *CONE))


def here(view):
    """The map the way all others are, with the middle of it where you stand, and that view on it."""
    x, z = (round(n, 1) for n in view.you())
    ways = tuple(tuple((round(a - x, 1), round(b - z, 1)) for a, b in way) for way in MAP.ways)
    floor = tuple((a - x, b - z, c - x, d - z) for a, b, c, d in MAP.floor)
    return replace(MAP, ways=ways, floor=floor, tree=(-x, -z, *CONE)), replace(view, x=view.x - x, z=view.z - z)


def turned_round(view, times):
    """The same view from another one of the six sides."""
    turn = math.radians(60 * times)
    sin, cos = math.sin(turn), math.cos(turn)
    return replace(view, x=view.x * cos - view.z * sin, z=view.x * sin + view.z * cos, turn=view.turn + turn)


def _from_start(view):
    """How far you are from the nearest place where a match begins, if the way out is at each of the corners."""
    return np.array([min(math.dist(turned_round(view, OUT - k).you(), one) for one in STARTS) for k in range(6)])


def _dots(view, shape):
    """Every dot that is in front of the camera if it stands like that: (red or not, corner, x, z, height, where it is in the picture, how many
    dots of the picture a stud is there)."""
    h, w = shape[:2]
    lens = h / 2 / HALF_HIGH
    sin, cos, s, c = math.sin(view.turn), math.cos(view.turn), math.sin(view.down), math.cos(view.down)
    for red, (far, aside, high) in enumerate(DOTS):
        for corner in range(6):
            for side in -aside, aside:
                x, z = _at(corner, far, side)
                dx, dz, below = x - view.x, view.z - z, view.high - high
                right, ahead = dx * cos - dz * sin, dx * sin + dz * cos
                deep = ahead * c + below * s
                if 8 < deep < FAR:
                    yield red, corner, (x, z), high, (right / deep * lens + w / 2, (below * c - ahead * s) / deep * lens + h / 2), lens / deep


def _sees(img, view):
    """For each corner, if the camera stands like that: how many blue and how many red dots are where they should be, and whether there are doors
    without blue dots."""
    h, w = img.shape[:2]
    out, found = np.zeros((3, 6)), []
    floor = DOOR_IS * float(np.median(img[int(0.55 * h):int(0.75 * h), int(0.2 * w):int(0.8 * w)].max(axis=-1)))
    for red, corner, _, _, (u, v), stud in _dots(view, img.shape):
        dot = _dot(img, u, v, stud, red)
        if dot:
            found.append((*dot, red, corner, stud))
        elif not red:
            out[2, corner] += _is_bare(img, u, v, stud, floor)
    taken = []
    for _, x, y, red, corner, stud in sorted(found):                            # each belongs to the door that it is nearest to
        if all(red != other or math.hypot(x - a, y - b) > stud for a, b, other in taken):
            taken.append((x, y, red))
            out[red, corner] += 1
    out[2] = (out[2] == 2) & (out[0] == 0)
    return out


def _would_see(view, shape, corners):
    """How much it would find out there about which of those corners has the way out, if the camera stands like that."""
    h, w = shape[:2]
    clear = {(red, corner) for red, corner, (x, z), high, (u, v), stud in _dots(view, shape)
             if corner in corners and stud >= CLEAR and _in_plain_sight(u / w, v / h, SHOWN * stud / h, view, x, high, z)}
    return sum((1 if red else len(corners) - 1) / len(corners) for red, _ in clear)


def _in_plain_sight(u, v, room, view, x, high, z):
    """Whether nothing is in front of that place: neither the tree nor something of the game's own."""
    x0, y0, x1, y1 = layout.now.play
    if not (x0 + room < u < x1 - room and room < v < y1) or any(a - room < u < c + room and b - room < v < d + room for a, b, c, d in layout.now.hud):
        return False
    dx, dz = x - view.x, z - view.z
    k = min(1.0, max(0.0, -(view.x * dx + view.z * dz) / (dx * dx + dz * dz)))              # there the line to that place is nearest to the tree
    return math.hypot(view.x + k * dx, view.z + k * dz) > CONE[0] * (1 - (view.high + k * (high - view.high)) / CONE[1])


def _tree(img, views):
    """For each of those views: 1 if the tree is where it should be, -1 if something else is there, 0 if it can't be seen from there. A tree is
    green, and what is beside it isn't: so it is seen in the dark and in the fog too."""
    h, w = img.shape[:2]
    high, side = (n.ravel() for n in np.meshgrid(np.linspace(3, 12, 8), (-0.7, -0.35, 0, 0.35, 0.7, -1.9, -1.6, 1.6, 1.9)))
    x, z, turn, down, up = (n[:, None] for n in np.asarray(views).T)
    right, ahead, below = -x * np.cos(turn) - z * np.sin(turn), -x * np.sin(turn) + z * np.cos(turn), up - high
    deep = ahead * np.cos(down) + below * np.sin(down)
    lens = 0.5 / HALF_HIGH / np.maximum(deep, 4)
    u = 0.5 + (right + side * CONE[0] * (1 - high / CONE[1])) * lens * h / w
    v = 0.5 + (below * np.cos(down) - ahead * np.sin(down)) * lens
    fine = (deep > 4) & (u > 0.01) & (u < 0.99) & (v > layout.now.play[1] + 0.04) & (v < layout.now.play[3])
    for x0, y0, x1, y1 in layout.now.hud:
        fine &= (u < x0) | (u > x1) | (v < y0) | (v > y1)
    b, g, r = np.moveaxis(img[(np.clip(v, 0, 0.999) * h).astype(int), (np.clip(u, 0, 0.999) * w).astype(int)].astype(np.float32), -1, 0)
    green, tree = (g - np.maximum(b, r) > GREEN) & fine, np.abs(side) < 1
    there, beside = fine[:, tree].sum(axis=1), fine[:, ~tree].sum(axis=1)
    more = green[:, tree].sum(axis=1) / np.maximum(there, 1) - green[:, ~tree].sum(axis=1) / np.maximum(beside, 1)
    return np.where((there > 11) & (beside > 7) & (np.hypot(x, z)[:, 0] > CONE[0]), np.clip((more - 0.3) / 0.1, -1, 1), 0)


def _is_bare(img, u, v, stud, light):
    """Whether there is a door without a dot at that place: light grey, and nothing blue about it."""
    h, w = img.shape[:2]
    part = img[max(0, round(v - stud)):round(v + stud) + 1, max(0, round(u - stud)):round(u + stud) + 1].reshape(-1, 3).astype(np.float32) + 3
    x0, y0, x1, y1 = layout.now.play
    if stud < 3 or not (x0 < u / w < x1 and y0 < v / h < y1) or any(a < u / w < c and b < v / h < d for a, b, c, d in layout.now.hud):
        return False
    much = part.max(axis=1)
    return bool(np.mean((255 * (1 - part.min(axis=1) / much) < GREY) & (much > light)) > 0.85)


def _dot(img, u, v, stud, red):
    """The dot of that colour at about that place of the picture: how many studs beside it, and its middle. None if there is none. stud: how many
    dots of the picture a stud is there."""
    h, w = img.shape[:2]
    if not (0 <= u < w and 0 <= v < h):
        return None
    wide = BESIDE[1] * stud + 2
    x0, y0, x1, y1 = (int(round(n)) for n in (max(0, u - wide), max(0, v - wide), min(w, u + wide + 1), min(h, v + wide + 1)))
    part = img[y0:y1, x0:x1].astype(np.float32) + 3
    b, g, r = np.moveaxis(part, -1, 0)
    coloured = (r > 2.2 * g) & (r > 2.2 * b) if red else (b > 2.2 * r) & (g > 1.3 * r) & (b > 1.1 * g)
    least = max(6, int(SIZE[0] * stud ** 2))
    if coloured.sum() < least:
        return None
    strong = r - np.maximum(g, b) if red else b - r
    most = np.partition(strong[coloured], -least)[-least]                       # the smallest dot is all as strong as that
    _, own, sizes, middles = cv2.connectedComponentsWithStats((coloured & (strong > OWN * most)).astype(np.uint8), connectivity=4)
    off = np.hypot(middles[1:, 0] + x0 - u, middles[1:, 1] + y0 - v)
    fine = (sizes[1:, 4] >= least) & (sizes[1:, 4] <= SIZE[1] * stud ** 2) & (off <= OFF * stud + 2)
    if not fine.any():
        return None
    k = int(np.argmin(np.where(fine, off, np.inf)))
    (x, y), dot = middles[k + 1], own == k + 1
    far = np.hypot(np.arange(y1 - y0)[:, None] - y, np.arange(x1 - x0) - x) / stud
    inside, beside = far <= max(INSIDE, 1 / stud), (far >= BESIDE[0]) & (far <= BESIDE[1])
    if dot[inside].mean() < 0.85 or beside.sum() < 8 or dot[beside].mean() > 0.12:
        return None
    door = part[beside]
    others, its = (door[:, :2], door[:, 2]) if red else (door[:, 1:], door[:, 0])           # the glow adds only to its own colour
    light = others.max(axis=1)
    grey = np.median(255 * (1 - others.min(axis=1) / light)) < GREY and np.median(light) > DARK and np.median(its / light) >= GLOW
    return (off[k] / stud, x0 + x, y0 + y) if grey else None


class Ring:
    """Where the camera stands on this map. There can be too few dots in sight to tell the way out, so it remembers what it has seen in the
    other directions: you stay where you are. facing: how many degrees the camera has been turned to the right since the beginning."""

    def __init__(self):
        self.view, self.worth, self.dots = None, 0.0, np.zeros((3, 6))
        self.facing, self.seen = 0.0, []                # where it looked in that view, and where it has looked at all
        self.shape, self.begins = None, False

    def look(self, img, tilt=None, facing=0.0, begins=False):
        """The view in this picture, or None as long as it isn't sure of it. tilt: how far down the camera looks, in degrees, if that is known.
        begins: the match has just begun, so you still stand where the game has put you."""
        seen, best, self.shape, new = Seen(img), (ALL_SAY,), img.shape, self._is_new(facing)
        self.begins |= begins
        self.seen.append(facing)
        views = _views(img, tilt)
        there = self._now(facing)
        if there:
            views.append(_closely(seen, _numbers(there), tilt))
        for n, view in enumerate(views):
            dots, same = _sees(img, view), False
            if self.view:
                turned = [turned_round(view, k) for k in range(6)]
                k = min(range(6), key=lambda k: math.dist(turned[k].you(), self.view.you()))
                if math.dist(turned[k].you(), self.view.you()) < SAME:
                    view, dots, same = turned[k], np.roll(dots, k, axis=1), True
            worth = view.fits + COUNTS * dots[:2].sum() + TREE_IS * _tree(img, [view.numbers()])[0] + BEGAN * (_from_start(view).min() < START)
            best = max(best, (worth + 2 * COUNTS * same, -n, view, dots, same))
        if len(best) > 1 and (best[4] or best[0] > self.worth):
            worth, _, view, dots, same = best
            self.view, self.dots, self.facing = _finer(seen, view, tilt), self._more(dots, new) if same else dots, facing
            self.worth = max(worth, self.worth) + AGAIN if same and new else max(worth - 2 * COUNTS, self.worth) if same else worth
            return self._which() if self.worth > CERTAIN else None
        if there and not layout.now.touch:              # nothing of the path is in sight there, but maybe a door. A key turns it by just so much
            self.dots = self._more(_sees(img, there), new)
            return self._which(view=there)
        return None

    def _is_new(self, facing):
        """Whether it hasn't looked there yet."""
        return all(abs((facing - one + 180) % 360 - 180) > OTHER for one in self.seen)

    def _more(self, dots, new):
        """What it knows about the doors with these dots. A second look into the same direction says nothing new."""
        return self.dots + dots if new else np.maximum(self.dots, dots)

    def _now(self, facing):
        """The same view after the camera has been turned."""
        if not self.view:
            return None
        x, z, turn, down, high = self.view.turned([self.view.turn + math.radians(facing - self.facing)])[0]
        return Stands(x, z, turn, down, high, 0.0, self.view.behind)

    def _says(self):
        """For each corner: how much speaks for the way out being there."""
        blue, red, none = np.minimum(self.dots, 2)
        return RED * red + BLUE * blue + NONE * none * (blue == 0) + BEGUN[self.begins] * np.clip(START - _from_start(self.view), 0, 1)

    def _which(self, sure=TELLS, view=None):
        """That view from the right side."""
        says = self._says()
        first, second = np.sort(says)[:-3:-1]
        return turned_round(view or self.view, OUT - int(np.argmax(says))) if first - second >= sure else None

    def guess(self, facing):
        """The most likely view, once it has looked into every direction. None if it doesn't even know where on the map you are."""
        return self._which(0, self._now(facing)) if self.view else None

    def knows(self):
        """For the report: how sure it is of the place, and how much it has seen of each door."""
        return f"{self.worth:.2f} sure, " + ", ".join(f"{what} {' '.join(f'{n:.0f}' for n in seen)}" for what, seen in
                                                      zip(("blue dots", "red dots", "doors without"), self.dots))

    def looks(self):
        """How often it turns the camera at most: once round, and then to the doors that it knows nothing about yet."""
        return camera.SIDES + (MORE if self.view else 0)

    def turns(self, facing):
        """How many degrees to the right it has to look next to find out most."""
        if not self.view:
            return camera.SIDE
        says, now = self._says(), self._now(facing)
        corners = [k for k in range(6) if says.max() - says[k] < TELLS]
        new = [a for a in range(-180, 180, 10) if self._is_new(facing + a)]
        much = {a: _would_see(self._now(facing + a), self.shape, corners) for a in new}
        best = max(much, key=lambda a: (round(much[a], 2), -abs(a)), default=None)
        return best if best is not None and much[best] > 0 else camera.SIDE


def _numbers(view):
    """What _stand makes that view of."""
    back = view.behind / math.cos(view.down)
    return np.array([view.turn, view.down, back, view.high - back * math.sin(view.down), *view.you()])


def _spots():
    """The places where you can stand, on one of the six sides. Those where a match begins come first."""
    places = np.stack([v.ravel() for v in np.meshgrid(*[np.arange(-ROOM, ROOM + 0.1, SPOTS)] * 2)], axis=-1)
    turns = np.radians(np.arange(0, 360, 60))[:, None]
    starts = np.array(STARTS)[None]
    starts = np.stack([starts[..., 0] * np.cos(turns) - starts[..., 1] * np.sin(turns), starts[..., 0] * np.sin(turns) + starts[..., 1] * np.cos(turns)], axis=-1)
    places = np.vstack([starts.reshape(-1, 2), places])
    return places[(np.hypot(*places.T) <= ROOM) & (np.abs(np.arctan2(places[:, 1], places[:, 0])) <= math.radians(31))]


def _views(img, tilt):
    """The views that fit the picture best, and stand apart from each other."""
    seen = Seen(img)
    spots, turns = _spots(), np.radians(np.arange(0, 360, TURNS))
    every = np.stack(np.meshgrid(turns, np.radians([tilt] if tilt else DOWNS), BACKS, [HEAD], np.arange(len(spots))), axis=-1).reshape(-1, 5)
    many = np.hstack([every[:, :4], spots[every[:, 4].astype(int)]])
    views, kept = _stand(many), []
    much = MAP.fits(seen, WIDE, views, 4)
    first = np.argsort(-much)[:FIRST]
    for k in first[np.argsort(-(much[first] + TREE_IS * _tree(img, views[first])))]:
        one = many[k]
        if all(math.dist(one[4:], other[4:]) > APART[0] or abs(math.remainder(one[0] - other[0], 2 * math.pi)) > math.radians(APART[1]) for other in kept):
            kept.append(one)
            if len(kept) == KEPT:
                break
    out = [_closely(seen, one, tilt) for one in kept]
    return sorted(out, key=lambda view: -view.fits)


def _stand(many):
    """The views of a camera behind somebody who stands there: turn, down, back, head, x, z of each."""
    out = np.atleast_2d(stand(*many[:, :4].T))
    out[:, :2] += many[:, 4:]
    return out


def _closely(seen, one, tilt, rounds=(WIDE, WIDE, CLOSE, CLOSE, CLOSER, CLOSER), many=60, wide=1.0):
    """The best view near that one."""
    chance, step = np.random.default_rng(1), wide * np.array([math.radians(2.5), math.radians(1.0), 1.5, 0.3, 1.3, 1.3])
    low, high = (math.radians(tilt - 1.3 if tilt else 17), 11, HEAD - 0.6), (math.radians(tilt + 1.3 if tilt else 31), 20.5, HEAD + 0.8)
    for k, away in enumerate(rounds):
        more = one + chance.normal(size=(many, 6)) * step * 0.62 ** k
        more[0] = one
        more[:, 1:4] = np.clip(more[:, 1:4], low, high)
        one = more[int(np.argmax(MAP.fits(seen, away, _stand(more))))]
    view = _stand(one[None])[0]
    return Stands(*map(float, view), float(MAP.fits(seen, CLOSE, view[None])[0]), float(one[2] * math.cos(one[1])))


def _finer(seen, view, tilt):
    """The same view a little more exact."""
    better = _closely(seen, _numbers(view), tilt, (CLOSE,) * 3 + (CLOSER,) * 5, 200)
    return better if better.fits >= view.fits else view
