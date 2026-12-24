"""Turning the camera, and finding the way back. The arrow keys turn it round you, so everything in the picture moves: what is
far away a lot, what is next to you hardly at all."""
import cv2
import numpy as np

SIDES = 5                               # directions to look in, a fifth of a circle apart
SIDE = 360 / SIDES
DEGREES_S, LATE_S = 120.0, 0.026        # how fast an arrow key turns it, and how long that takes to begin
HALF_HIGH = np.tan(np.radians(35))      # the picture shows 70 degrees from top to bottom
WIDE = 640                              # pictures are compared at this width
# what stays in its place when the camera turns: the top line, waves and base and money, the buttons, the hotbar, you
FIXED = ((0, 0, 1, 0.08), (0.27, 0, 0.73, 0.27), (0, 0.73, 0.08, 1), (0.28, 0.79, 0.72, 1), (0.8, 0.9, 1, 1), (0.43, 0.3, 0.57, 0.8))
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
    for x0, y0, x1, y1 in FIXED:
        mask[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = 0
    return cv2.SIFT_create(1500, contrastThreshold=0.015).detectAndCompute(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), mask)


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
        how, fits = cv2.findEssentialMat(at, to, lens, cv2.USAC_MAGSAC, 0.999, 1.0)
        if how is None or fits is None or fits.sum() < ENOUGH:
            return
        _, turn, _, _ = cv2.recoverPose(how[:3], at, to, lens, mask=fits.copy())
        axis = np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]])
        angle = np.degrees(np.arccos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))
        if angle < 0.4 or abs(axis[1]) < 0.75 * np.linalg.norm(axis):      # it only turns about an upright axis
            return
        self.angle = float(angle if axis[1] < 0 else -angle)
        fits = fits.ravel() > 0
        self.at, self.moved = at[fits], (to - at)[fits]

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
