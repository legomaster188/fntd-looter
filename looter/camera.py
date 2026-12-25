"""Turning the camera, and finding the way back. The arrow keys turn it round you, so everything in the picture moves: what is
far away a lot, what is next to you hardly at all."""
import cv2
import numpy as np

from . import layout

SIDES = 5                               # directions to look in, a fifth of a circle apart
SIDE = 360 / SIDES
DEGREES_S, LATE_S = 120.0, 0.026        # how fast an arrow key turns it, and how long that takes to begin
HALF_HIGH = np.tan(np.radians(35))      # the picture shows 70 degrees from top to bottom
WIDE = 640                              # pictures are compared at this width
ENOUGH = 20                             # so many things have to agree. By chance up to 14 did, on two different maps
NEAR = 8                                # and so many around a place tell where it is now
DOWN = np.radians(24)                   # how it stands in a match, more or less: this far looking down,
HIGH, BEHIND = 11.0, 14.6               # this many studs above the floor, and behind you
FAR = 0.08                              # so little below the horizon a place is as far away as it gets


def hold(angle):
    """How long to hold an arrow key to turn that far."""
    return abs(angle) / DEGREES_S + LATE_S


def ground(x, y, shape):
    """About where that place of the picture is on the floor, in studs to the right of the camera and ahead of it."""
    h, w = shape[:2]
    right, below = (2 * np.asarray(x) - 1) * w / h * HALF_HIGH, (2 * np.asarray(y) - 1) * HALF_HIGH
    away = HIGH / np.maximum(FAR, np.sin(DOWN) + below * np.cos(DOWN))
    return away * right, away * (np.cos(DOWN) - below * np.sin(DOWN))


def stud(y):
    """About how large a stud on the floor is at that height of the picture, as a fraction of the height."""
    return np.maximum(FAR, np.sin(DOWN) + (2 * np.asarray(y) - 1) * HALF_HIGH * np.cos(DOWN)) / (2 * HALF_HIGH * HIGH)


def on_screen(right, ahead, shape):
    """The other way round: where a place on the floor is in the picture. It has to be in front of the camera."""
    h, w = shape[:2]
    away = ahead * np.cos(DOWN) + HIGH * np.sin(DOWN)
    x, y = right / away / (HALF_HIGH * w / h), (HIGH * np.cos(DOWN) - ahead * np.sin(DOWN)) / away / HALF_HIGH
    return (x + 1) / 2, (y + 1) / 2


def direction(right, ahead):
    """How far the camera has to turn to the right to have that place on the floor in the middle."""
    return float(np.degrees(np.arctan2(right, ahead - BEHIND)))


def on_floor(area, shape, apart, least):
    """Places in that part of the picture (x0, y0, x1, y1) that are as far apart on the floor as `apart` says, in studs. Far away
    that is next to nothing in the picture: there they are `least` of its height apart."""
    (x0, y, x1, top), out = (area[0], area[3], area[2], area[1]), []
    while y > top:
        right, ahead = ground(1.0, y, shape)
        step = max(least, apart / (2 * float(right)))  # to its right edge it is half of what can be seen there
        out += [(0.5 + i * step, y) for i in range(-int((0.5 - x0) / step), int((x1 - 0.5) / step) + 1)]
        ahead = float(ahead) + apart
        below = (HIGH * np.cos(DOWN) - ahead * np.sin(DOWN)) / (ahead * np.cos(DOWN) + HIGH * np.sin(DOWN))
        y = min(y - least, float((below / HALF_HIGH + 1) / 2))
    return out


def from_side(x, y, shape, steps):
    """How far to the right that place is on the picture after turning so many sides to the right, as a fraction. None if it is
    behind the camera then."""
    h, w = shape[:2]
    right, ahead = ground(x, y, shape)
    a = np.radians(steps * SIDE)
    right, ahead = right * np.cos(a) - (ahead - BEHIND) * np.sin(a), right * np.sin(a) + (ahead - BEHIND) * np.cos(a) + BEHIND
    away = ahead * np.cos(DOWN) + HIGH * np.sin(DOWN)
    return 0.5 + right / away / (2 * HALF_HIGH * w / h) if away > 1 else None


def small(img):
    """The picture at the size at which others are compared with it."""
    h, w = img.shape[:2]
    return cv2.resize(img, (WIDE, round(h * WIDE / w)), interpolation=cv2.INTER_AREA)


def _things(img):
    h, w = img.shape[:2]
    mask = np.full((h, w), 255, np.uint8)
    for x0, y0, x1, y1 in layout.now.still:
        mask[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = 0
    return cv2.SIFT_create(1500, contrastThreshold=0.015).detectAndCompute(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), mask)


def _angle(turn):
    """How many degrees to the right that is. None if it isn't a turn of this camera: that only turns about an upright axis."""
    axis = np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]])
    angle = np.degrees(np.arccos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))
    if angle < 0.4 or abs(axis[1]) < 0.75 * np.linalg.norm(axis):
        return None
    return float(angle if axis[1] < 0 else -angle)


# ---- on a phone the way from one picture to the other is found without MAGSAC: that can crash in the older OpenCV there
def _around(angle):
    """What the camera does when it goes so many degrees around you to the right: (its turn, the direction it has moved in)."""
    up, ahead = np.array([0, -np.cos(DOWN), -np.sin(DOWN)]), np.array([0, -np.sin(DOWN), np.cos(DOWN)])
    turn = cv2.Rodrigues(np.radians(angle) * up)[0]
    way = ahead - turn @ ahead
    return turn, way / np.linalg.norm(way)


def _off(turn, way, a, b):
    """How far each point on the second picture is from where it can be after that."""
    x, y, z = way
    both = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]]) @ turn
    to_b, to_a = a @ both.T, b @ both
    return (to_b * b).sum(axis=1) / np.sqrt(np.maximum(1e-12, (to_b[:, :2] ** 2).sum(axis=1) + (to_a[:, :2] ** 2).sum(axis=1)))


def _bad(d):
    """How badly all of them fit. What is more than 3 pixels off isn't on the map, so it doesn't matter how much more."""
    return np.minimum(d * d, 9).sum()


def _better(turn, way, off):
    """Moves both until the points fit as well as they can from there on: (how badly they fit, the turn, which ones do)."""
    d = off(turn, way)
    for _ in range(20):
        across = np.linalg.svd(way[None])[2][1:]

        def moved(by):
            new = way + by[3:] @ across
            return cv2.Rodrigues(by[:3])[0] @ turn, new / np.linalg.norm(new)
        slopes = np.array([(off(*moved(by)) - d) / 1e-4 for by in 1e-4 * np.eye(5)]).T
        weight = np.sqrt((d * d < 9) / (1 + d * d))
        step = np.linalg.lstsq(slopes * weight[:, None], d * weight, rcond=None)[0]
        new = next((how for much in (1, 0.5, 0.25, 0.1) for how in [moved(-much * step)] if _bad(off(*how)) < 0.999 * _bad(d)), None)
        if new is None:
            break
        turn, way = new
        d = off(turn, way)
    return _bad(d), turn, np.abs(d) < 1


def _on_a_phone(at, to, lens):
    """(how the camera has turned, which points say so), or None. It begins with what RANSAC takes from five of the points, and with
    the three ways around you that fit best. The best one of what becomes of those is it."""
    back = np.linalg.inv(lens).T
    a, b = (np.c_[places, np.ones(len(places))] @ back for places in (at, to))
    off = lambda turn, way: lens[0, 0] * _off(turn, way, a, b)
    starts = sorted((_around(angle) for angle in range(-60, 61, 3) if angle), key=lambda how: _bad(off(*how)))[:3]
    how, fits = cv2.findEssentialMat(at, to, lens, cv2.RANSAC, 0.999, 1.0)
    if how is not None and fits is not None and fits.sum() >= ENOUGH:
        _, turn, way, _ = cv2.recoverPose(how[:3], at, to, lens, mask=fits.copy())
        starts.append((turn, way.ravel()))
    ends = [_better(*start, off) for start in starts]
    ends = [end for end in ends if end[2].sum() >= ENOUGH and _angle(end[1]) is not None]
    return min(ends, key=lambda end: end[0])[1:] if ends else None


class Change:
    """What the camera did between two small pictures: `angle` is how many degrees it has turned to the right, or None if they
    don't show the same place. Things may have moved in between, as long as most of the others are still to be seen."""

    def __init__(self, a, b):
        self.angle, self.size, self.at = None, (a.shape[1], a.shape[0]), np.zeros((0, 2))
        (ka, da), (kb, db) = _things(a), _things(b)
        if a.shape != b.shape or da is None or db is None or len(kb) < 2:
            return
        pairs = [m[0] for m in cv2.BFMatcher().knnMatch(da, db, k=2) if m[0].distance < 0.75 * m[1].distance]
        if len(pairs) < 15:
            return
        at, to = np.float64([ka[m.queryIdx].pt for m in pairs]), np.float64([kb[m.trainIdx].pt for m in pairs])
        still = np.linalg.norm(at - to, axis=1) < 2.0  # that is half a degree
        if self._spread(at[still]) > 0.5 * self._spread([k.pt for k in ka]):
            self.angle = 0.0
            return
        at, to = at[~still], to[~still]                # what is left of those isn't on the map: an open chat, a list of players
        if len(at) < 15:
            return
        w, h = self.size
        f = h / 2 / HALF_HIGH
        lens = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]])
        found = _on_a_phone(at, to, lens) if layout.now.touch else self._found(at, to, lens)
        self.angle = found and _angle(found[0])
        if self.angle is None:
            return
        fits = found[1].ravel() > 0
        self.at, self.moved = at[fits], (to - at)[fits]

    @staticmethod
    def _found(at, to, lens):
        """How it has turned, and which points say so. None if too few do."""
        try:
            how, fits = cv2.findEssentialMat(at, to, lens, cv2.USAC_MAGSAC, 0.999, 1.0)
        except cv2.error:                              # not every OpenCV was built with what that needs
            how, fits = cv2.findEssentialMat(at, to, lens, cv2.RANSAC, 0.999, 1.0)
        if how is None or fits is None or fits.sum() < ENOUGH:
            return None
        return cv2.recoverPose(how[:3], at, to, lens, mask=fits.copy())[1], fits

    def _spread(self, places):
        """In how many parts of the picture there are some of these places."""
        return len(np.unique(np.reshape(places, (-1, 2)) // (self.size[0] / 8), axis=0))

    def place(self, x, y):
        """Where a place is on the second picture that was at (x, y) on the first one, as fractions."""
        if not len(self.at):
            return x, y
        far = np.linalg.norm(self.at - (x * self.size[0], y * self.size[1]), axis=1)
        dx, dy = np.median(self.moved[np.argsort(far)[:NEAR]], axis=0)
        return x + dx / self.size[0], y + dy / self.size[1]
