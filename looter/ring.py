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
ROUND, OPEN = 1.4, 64                   # a dot is so many studs from its middle to its edge, and both halves of a door stand open by so many degrees
SHINES = 170, 210                       # a blue one is at least so bright, and a red one: in the dark and in the fog too, because they shine
LEAST, MOST, FULL = 24, 0.05, 0.88      # it is so many dots of the picture, at most so much of all of it, and fills so much of a round shape
WIDER, HIGHER = 1.45, 1.3               # so many times as wide and as high as it should look from there it can be, or the other way round
OFF, PULLS, LESS = 2.2, 0.1, 0.12       # and so many studs from where it should be. The dots make a view more exact: one that is a stud beside its
#                                         place counts so much against it then, but the path can only fit so much less there
GREY = 80                               # how strong the door's colour can be at most
FAR, CLEAR, DOOR_IS = 115.0, 3.0, 1.25  # dots further away than that are too small, and it is good at them when a stud is so many dots of the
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
SURE = 1.05                             # and with this much it needn't look for you anywhere else: in real matches no wrong place had more than 0.99
SAME = 4.0                              # you still stand where you did if it is less than that
COUNTS, TREE_IS, GREEN = 0.06, 0.2, 12  # each dot that is where it should be counts so much more than the path does, and so much the tree being there
#                                         or not. It is that much greener than it is blue or red
BEGAN, AGAIN = 0.15, 0.1                # and so much that a match can begin there, and that it has found the same place in another direction
MORE, OTHER = 3, 14                     # how often it turns the camera to a door that it knows nothing about, after once round, and so many degrees
#                                         further it is another direction
RED, BLUE, NONE = 3, -2, 1              # what each of the first two dots of a door says about the way out being there, and what each of two looks at
#                                         a door without blue ones does
TELLS, LIKELY = 2, 1                    # so far ahead of all others the right one has to be, and so far when there is no time for another look: of 64
#                                         of those in real matches 62 were right
BEGUN = 1, 2                            # what it says that a match can begin there: later you can have walked, but not right after it has begun
NEARBY, FAR_OFF = 14.0, 30.0            # when you may have walked on, it looks so many studs round the last place first. And as long as nothing else tells,
#                                         it is the side you were on, unless you have come further than that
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


def on_ring(view, one):
    """That view on MAP again. one: the map that it is on, from here()."""
    return replace(view, x=view.x - one.tree[0], z=view.z - one.tree[1])


def turned_round(view, times):
    """The same view from another one of the six sides."""
    turn = math.radians(60 * times)
    sin, cos = math.sin(turn), math.cos(turn)
    return replace(view, x=view.x * cos - view.z * sin, z=view.x * sin + view.z * cos, turn=view.turn + turn)


def _from_start(view):
    """How far you are from the nearest place where a match begins, if the way out is at each of the corners."""
    return np.array([min(math.dist(turned_round(view, OUT - k).you(), one) for one in STARTS) for k in range(6)])


def _in_picture(views, x, z, high, shape):
    """Where that place on the map is in the picture for each of those views, and how many dots of the picture a stud is there: a negative number
    if it is behind the camera."""
    at_x, at_z, turn, down, up = views
    (h, w), sin, cos, s, c = shape[:2], np.sin(turn), np.cos(turn), np.sin(down), np.cos(down)
    dx, dz, below = x - at_x, at_z - z, up - high
    right, ahead = dx * cos - dz * sin, dx * sin + dz * cos
    stud = h / 2 / HALF_HIGH / (ahead * c + below * s)
    return right * stud + w / 2, (below * c - ahead * s) * stud + h / 2, stud


def _dots(view, shape):
    """Every dot that is in front of the camera if it stands like that: (red or not, corner, which half of the door, x, z, height, where it is in
    the picture, how many dots of the picture a stud is there)."""
    nearest, furthest = (shape[0] / 2 / HALF_HIGH / far for far in (8, FAR))
    for red, (far, aside, high) in enumerate(DOTS):
        for corner in range(6):
            for side in -1, 1:
                x, z = _at(corner, far, side * aside)
                u, v, stud = map(float, _in_picture(view.numbers(), x, z, high, shape))
                if furthest < stud < nearest:
                    yield red, corner, side, (x, z), high, (u, v), stud


def _shining(img):
    """Every spot in the picture that shines as blue or as red as a dot and is about as round: (red or not, x, y, how wide it is, how high)."""
    b, g, r = cv2.split(img)
    more = lambda one, other, times: cv2.compare(one, cv2.convertScaleAbs(other, alpha=times), cv2.CMP_GT)
    out = []
    for red, mask in enumerate((cv2.compare(b, SHINES[0], cv2.CMP_GT) & more(b, r, 2.2) & more(g, r, 1.3) & more(b, g, 1.1),
                                cv2.compare(r, SHINES[1], cv2.CMP_GT) & more(r, g, 2.2) & more(r, b, 2.2))):
        _, those, about, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
        _, _, wide, high, size = about.T
        for k in np.flatnonzero((size >= LEAST) & (size < MOST * mask.size) & (wide < 2.2 * high) & (high < 9 * wide)):
            x, y, wide, high, size = about[k]
            m = cv2.moments((those[y:y + high, x:x + wide] == k).astype(np.uint8), True)
            across, up, slants = m["mu20"] / size + 1 / 12, m["mu02"] / size + 1 / 12, m["mu11"] / size
            if k and size > FULL * 4 * math.pi * math.sqrt(max(across * up - slants * slants, 1e-9)):
                out.append((red, x + m["m10"] / size, y + m["m01"] / size, 2 * math.sqrt(across), 2 * math.sqrt(up)))
    return out


def _which_are(spots, view, shape):
    """Which of those spots are dots on the doors, if the camera stands like that: the place in the list, and (how many studs beside where it should
    be, red or not, corner, which half of the door, the place on the map). Each belongs to the door that it is nearest to."""
    out = {}
    for red, corner, side, (x, z), high, (u, v), stud in _dots(view, shape):
        near = [(math.hypot(a - u, b - v) / stud, k, wide, tall) for k, (other, a, b, wide, tall) in enumerate(spots) if other == red]
        near = [one for one in near if one[0] < OFF + 2 / stud]
        if near:
            turn = math.radians(60 * corner + OPEN * side)                      # so far this half of the door stands open
            (p, q, _), (m, n, _) = (_in_picture(view.numbers(), *at, shape) for at in ((x - math.sin(turn), z + math.cos(turn), high), (x, z, high + 1)))
            wide, tall = ROUND * math.hypot(p - u, m - u), ROUND * math.hypot(q - v, n - v)
        for off, k, *size in near:
            if _alike(size[0], wide, WIDER) and _alike(size[1], tall, HIGHER) and (k not in out or off < out[k][0]):
                out[k] = off, red, corner, side, (x, z, high)
    return out


def _sees(img, spots, view):
    """For each corner, if the camera stands like that: how many blue and how many red dots are where they should be, and whether there are doors
    without blue dots. spots: all that shines there."""
    h, w = img.shape[:2]
    out, found = np.zeros((3, 6)), {one[1:4] for one in _which_are(spots, view, img.shape).values()}
    floor = DOOR_IS * float(np.median(img[int(0.55 * h):int(0.75 * h), int(0.2 * w):int(0.8 * w)].max(axis=-1)))
    for red, corner, side, _, _, (u, v), stud in _dots(view, img.shape):
        if (red, corner, side) in found:
            out[red, corner] += 1
        elif not red:
            out[2, corner] += _is_bare(img, u, v, stud, floor)
    out[2] = (out[2] == 2) & (out[0] == 0)
    return out


def _alike(one, other, times):
    """Whether that is about as large as the other: a dot of the picture more or less doesn't matter."""
    return other / times - 1 < one < other * times + 1


def _would_see(view, shape, corners):
    """How much it would find out there about which of those corners has the way out, if the camera stands like that."""
    h, w = shape[:2]
    clear = {(red, corner) for red, corner, _, (x, z), high, (u, v), stud in _dots(view, shape)
             if corner in corners and stud >= CLEAR and _in_plain_sight(u / w, v / h, SHOWN * stud / h, view, x, high, z)}
    return sum((1 if red else len(corners) - 1) / len(corners) for red, _ in clear)


def _in_plain_sight(u, v, room, view, x, high, z):
    """Whether nothing is in front of that place: neither the tree nor something of the game's own."""
    x0, y0, x1, y1 = layout.now.play
    if not (x0 + room < u < x1 - room and room < v < y1) or any(a - room < u < c + room and b - room < v < d + room
                                                                for a, b, c, d in (*layout.now.hud, *layout.now.front)):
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


class Ring:
    """Where the camera stands on this map. There can be too few dots in sight to tell the way out, so it remembers what it has seen in the
    other directions: you stay where you are. facing: how many degrees the camera has been turned to the right since the beginning.
    was: where you stood before, if you may have walked on from there."""

    def __init__(self, was=None):
        self.view, self.worth, self.dots, self.was = None, 0.0, np.zeros((3, 6)), was
        self.facing, self.seen = 0.0, []                # where it looked in that view, and all directions into which it has looked
        self.shape, self.begins = None, False

    def look(self, img, tilt=None, facing=0.0, begins=False, ahead=TELLS):
        """The view in this picture, or None as long as it isn't sure of it, or nothing of the path is in sight there. tilt: how far down the
        camera looks, in degrees, if that is known. begins: the match has just begun, so you still stand where the game has put you. ahead: how
        far the right side has to be ahead of all others. When there is nothing left to find out it takes the likeliest one.
        To look for you anywhere else takes a slow phone some seconds more, so when a match begins it doesn't as long as one of the places
        where the game puts you fits."""
        seen, spots, best, self.shape, new = Seen(img), _shining(img), (ALL_SAY,), img.shape, self._is_new(facing)
        self.begins |= begins
        self.seen += [facing] * new
        there = self._now(facing)
        for places in _beside(self.was) if self.was else _starts(), _spots():          # to go through all of them takes a slow computer seconds
            views = _views(img, seen, tilt, places)
            if there:
                views.append(_closely(seen, _numbers(there), tilt))
            best = max([best, *(self._worth(img, spots, view) for view in views)], key=lambda one: one[0])
            if max(best[0], self.worth) >= (CERTAIN if begins or self.was else SURE):
                break
        if len(best) > 1 and (best[3] or best[0] > self.worth):
            worth, view, dots, same = best
            self.view, self.dots, self.facing = _finer(seen, view, tilt, spots, self.shape), self._more(dots, new) if same else dots, facing
            self.worth = max(worth, self.worth) + AGAIN if same and new else max(worth - 2 * COUNTS, self.worth) if same else worth
            if not self._which(TELLS) and not self._next(facing):              # there is nothing left to find out, so it can only guess
                ahead = 0
            return self._which(ahead) if self.worth > CERTAIN or ahead < TELLS else None
        if there and not layout.now.touch:              # nothing of the path is in sight there, but maybe a door. A key turns it by just so much
            self.dots = self._more(_sees(img, spots, there), new)
        return None

    def _worth(self, img, spots, view):
        """(how much speaks for that view, the same one from the side that it has thought to be the right one, its dots, whether you stand where you did in
        the last one)."""
        dots, same = _sees(img, spots, view), False
        if self.view:
            turned = [turned_round(view, k) for k in range(6)]
            k = min(range(6), key=lambda k: math.dist(turned[k].you(), self.view.you()))
            if math.dist(turned[k].you(), self.view.you()) < SAME:
                view, dots, same = turned[k], np.roll(dots, k, axis=1), True
        worth = view.fits + COUNTS * dots[:2].sum() + TREE_IS * _tree(img, [view.numbers()])[0]
        worth += BEGAN * (not self.was and _from_start(view).min() < START)
        return worth + 2 * COUNTS * same, view, dots, same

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
        says = RED * red + BLUE * blue + NONE * none * (blue == 0)
        if not self.was:
            return says + BEGUN[self.begins] * np.clip(START - _from_start(self.view), 0, 1)
        far = np.array([math.dist(turned_round(self.view, OUT - k).you(), self.was) for k in range(6)])
        return says + TELLS * ((far == far.min()) & (far < FAR_OFF))

    def _which(self, ahead):
        """That view from the right side, if it is so far ahead."""
        says = self._says()
        first, second = np.sort(says)[:-3:-1]
        return turned_round(self.view, OUT - int(np.argmax(says))) if first - second >= ahead else None

    def _next(self, facing):
        """How many degrees to the right it finds out most about which side is the right one. None if there is nothing left to find out."""
        says = self._says()
        corners = [k for k in range(6) if says.max() - says[k] < TELLS]
        if len(corners) < 2 or len(self.seen) >= camera.SIDES + MORE:
            return None
        new = [a for a in range(-180, 180, 10) if self._is_new(facing + a)]
        much = {a: _would_see(self._now(facing + a), self.shape, corners) for a in new}
        best = max(much, key=lambda a: (round(much[a], 2), -abs(a)), default=None)
        return best if best is not None and much[best] > 0 else None

    def knows(self):
        """For the report: how sure it is of the place, and how much it has seen of each door."""
        return f"{self.worth:.2f} sure, " + ", ".join(f"{what} {' '.join(f'{n:.0f}' for n in seen)}" for what, seen in
                                                      zip(("blue dots", "red dots", "doors without"), self.dots))

    def looks(self):
        """How often it turns the camera at most: once round, then to the doors that it knows nothing about yet, and back to the path."""
        return camera.SIDES + (MORE + 1 if self.view else 0)

    def turns(self, facing):
        """How many degrees to the right it has to look next: where it finds out most, or to the path all round the tree when it knows enough."""
        angle = self.view and (self._next(facing) or self._now(facing).to(0.0, 0.0))
        return angle if angle and abs(angle) > OTHER else camera.SIDE


def _numbers(view):
    """What _stand makes that view of."""
    back = view.behind / math.cos(view.down)
    return np.array([view.turn, view.down, back, view.high - back * math.sin(view.down), *view.you()])


def _on_one_side(places):
    """Those of these places that are on one of the six sides."""
    return places[(np.hypot(*places.T) <= ROOM) & (np.abs(np.arctan2(places[:, 1], places[:, 0])) <= math.radians(31))]


def _starts():
    """The places where a match begins, seen from all six sides."""
    turns, (x, z) = np.radians(np.arange(0, 360, 60))[:, None], np.array(STARTS).T
    return _on_one_side(np.stack([x * np.cos(turns) - z * np.sin(turns), x * np.sin(turns) + z * np.cos(turns)], axis=-1).reshape(-1, 2))


def _spots():
    """All places where you can stand. Those where a match begins come first."""
    places = np.stack([v.ravel() for v in np.meshgrid(*[np.arange(-ROOM, ROOM + 0.1, SPOTS)] * 2)], axis=-1)
    return np.vstack([_starts(), _on_one_side(places)])


def _beside(you):
    """The places all round that one."""
    x, z = (v.ravel() for v in np.meshgrid(*[np.arange(-NEARBY, NEARBY + 0.1, SPOTS)] * 2))
    near = np.hypot(x, z) <= NEARBY
    return np.stack([x[near], z[near]], axis=-1) + you


def _views(img, seen, tilt, spots):
    """The views from those places that fit the picture best, and stand apart from each other."""
    turns = np.radians(np.arange(0, 360, TURNS))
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


def _closely(seen, one, tilt, rounds=(WIDE, WIDE, CLOSE, CLOSE, CLOSER, CLOSER), many=60, off=lambda views: 0.0):
    """The best view near that one. off: what else speaks against each of some views."""
    chance, step = np.random.default_rng(1), np.array([math.radians(2.5), math.radians(1.0), 1.5, 0.3, 1.3, 1.3])
    low, high = (math.radians(tilt - 1.3 if tilt else 17), 11, HEAD - 0.6), (math.radians(tilt + 1.3 if tilt else 31), 20.5, HEAD + 0.8)
    for k, away in enumerate(rounds):
        more = one + chance.normal(size=(many, 6)) * step * 0.62 ** k
        more[0] = one
        more[:, 1:4] = np.clip(more[:, 1:4], low, high)
        views = _stand(more)
        one = more[int(np.argmax(MAP.fits(seen, away, views) - off(views)))]
    view = _stand(one[None])[0]
    return Stands(*map(float, view), float(MAP.fits(seen, CLOSE, view[None])[0]), float(one[2] * math.cos(one[1])))


def _finer(seen, view, tilt, spots, shape):
    """The same view a little more exact, with the path and the dots where they are in the picture."""
    dots = [(*spots[k][1:3], *one[-1]) for k, one in _which_are(spots, view, shape).items()]

    def off(views):
        out = np.zeros(len(views))
        for a, b, x, z, high in dots:
            u, v, stud = _in_picture(views.T, x, z, high, shape)
            out += PULLS * np.minimum(np.hypot(u - a, v - b) / stud, OFF) ** 2
        return out
    better = _closely(seen, _numbers(view), tilt, (CLOSE,) * 3 + (CLOSER,) * 5, 200, off)
    return better if better.fits >= view.fits - LESS * bool(dots) else view
