"""Where the camera stands, turning it, and finding the way back. The arrow keys turn it round you, so everything in the picture
moves: what is far away a lot, what is next to you hardly at all."""
import dataclasses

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
STILL = 2.0                             # what has moved by less than so many dots hasn't. That is half a degree
STAYS = 8, 0.4, 0.2                     # the camera stands as it did when so many things are where they were, so much of all that it finds
#                                         again, and in so much of the picture. When it has turned at most two were
HEAD = 4.5                              # it looks at your head, so many studs above the floor
FAR = 0.08                              # so little below the horizon a place is as far away as it gets
ANGLES = np.arange(10, 45.1, 0.5)       # how far it could look down, in degrees,
MOSTLY = 16.5, 31.5                     # and what is more likely than the rest
DOWN = 17.5, 30.5                       # what it really does, because the game picks 18 to 30
UPRIGHT = 14, 60                        # how long an edge has to be to count, and how long one counts the most, in a small picture
LEANS = 1.2                             # so many degrees an upright one leans more or less than it should
SPEAKS = 50, 2.4                        # so much of them has to fit, and so many times what fits the other angles,
PLACES, APART = 3, 1 / 15               # at so many places, which are so far apart from left to right, in heights of the picture


def hold(angle):
    """How long to hold an arrow key to turn that far."""
    return abs(angle) / DEGREES_S + LATE_S


@dataclasses.dataclass(frozen=True)
class Eye:
    """How the camera stands: it looks down so many degrees, from so many studs behind your head. The game picks both anew for
    every match, 18 to 30 degrees and 13 to 19 studs."""
    down: float = 24.0
    back: float = 16.0

    def __post_init__(self):
        down = np.radians(self.down)
        for name, value in (("sin", np.sin(down)), ("cos", np.cos(down)), ("high", HEAD + self.back * np.sin(down)),
                            ("behind", self.back * np.cos(down))):             # so high above the floor, so far behind you
            object.__setattr__(self, name, float(value))

    def ground(self, x, y, shape):
        """About where that place of the picture is on the floor, in studs to the right of the camera and ahead of it."""
        h, w = shape[:2]
        right, below = (2 * np.asarray(x) - 1) * w / h * HALF_HIGH, (2 * np.asarray(y) - 1) * HALF_HIGH
        away = self.high / np.maximum(FAR, self.sin + below * self.cos)
        return away * right, away * (self.cos - below * self.sin)

    def stud(self, y):
        """About how large a stud on the floor is at that height of the picture, as a fraction of the height."""
        return np.maximum(FAR, self.sin + (2 * np.asarray(y) - 1) * HALF_HIGH * self.cos) / (2 * HALF_HIGH * self.high)

    def on_screen(self, right, ahead, shape):
        """The other way round: where a place on the floor is in the picture. It has to be in front of the camera."""
        h, w = shape[:2]
        away = ahead * self.cos + self.high * self.sin
        x, y = right / away / (HALF_HIGH * w / h), (self.high * self.cos - ahead * self.sin) / away / HALF_HIGH
        return (x + 1) / 2, (y + 1) / 2

    def direction(self, right, ahead):
        """How far the camera has to turn to the right to have that place on the floor in the middle."""
        return float(np.degrees(np.arctan2(right, ahead - self.behind)))

    def on_floor(self, area, shape, apart, least):
        """Places in that part of the picture (x0, y0, x1, y1) that are as far apart on the floor as `apart` says, in studs. Far
        away that is next to nothing in the picture: there they are `least` of its height apart."""
        (x0, y, x1, top), out = (area[0], area[3], area[2], area[1]), []
        while y > top:
            right, ahead = self.ground(1.0, y, shape)
            step = max(least, apart / (2 * float(right)))                      # to its right edge it is half of what can be seen there
            out += [(0.5 + i * step, y) for i in range(-int((0.5 - x0) / step), int((x1 - 0.5) / step) + 1)]
            y = min(y - least, float(self.on_screen(0, float(ahead) + apart, shape)[1]))
        return out

    def from_side(self, x, y, shape, steps):
        """How far to the right that place is on the picture after turning so many sides to the right, as a fraction. None if it
        is behind the camera then."""
        h, w = shape[:2]
        right, ahead = self.ground(x, y, shape)
        a, ahead = np.radians(steps * SIDE), ahead - self.behind
        right, ahead = right * np.cos(a) - ahead * np.sin(a), right * np.sin(a) + ahead * np.cos(a) + self.behind
        away = ahead * self.cos + self.high * self.sin
        return 0.5 + right / away / (2 * HALF_HIGH * w / h) if away > 1 else None


def small(img):
    """The picture at the size at which others are compared with it."""
    h, w = img.shape[:2]
    return cv2.resize(img, (WIDE, round(h * WIDE / w)), interpolation=cv2.INTER_AREA)


def _moves(shape):
    """Where the map is in a picture, as a mask, and not something that stays in its place."""
    h, w = shape[:2]
    mask = np.full((h, w), 255, np.uint8)
    for x0, y0, x1, y1 in FIXED:
        mask[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = 0
    return mask


def upright(img):
    """How much speaks for each of ANGLES to be how far the camera looks down, and at how many places. All that stands upright, doors and
    walls and posts, points at one place below the picture: the further down it looks, the nearer that is."""
    img = small(img)
    (h, w), mask = img.shape[:2], _moves(img.shape)
    lines = cv2.createLineSegmentDetector().detect(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))[0]
    if lines is None:
        return np.zeros((2, len(ANGLES)))
    ends = lines.reshape(-1, 4).astype(float)
    across, along = ends[:, 2] - ends[:, 0], ends[:, 3] - ends[:, 1]
    x, y, long = (ends[:, 0] + ends[:, 2]) / 2, (ends[:, 1] + ends[:, 3]) / 2, np.hypot(across, along)
    fine = (long >= UPRIGHT[0]) & (np.abs(across) < 0.7 * np.abs(along))
    fine &= mask[np.clip(y, 0, h - 1).astype(int), np.clip(x, 0, w - 1).astype(int)] > 0
    leans, x, y, long = np.degrees(np.arctan(across[fine] / along[fine])), x[fine] - w / 2, y[fine] - h / 2, long[fine]
    below = h / 2 / HALF_HIGH / np.tan(np.radians(ANGLES))
    off = leans - np.degrees(np.arctan2(-x, below[:, None] - y))
    places, last = np.zeros(len(ANGLES)), np.full(len(ANGLES), -np.inf)
    for i in np.argsort(x):                            # from left to right, because both sides of one thing are no two places
        more = (np.abs(off[:, i]) <= LEANS) & (x[i] - last >= APART * h)
        places[more], last[more] = places[more] + 1, x[i]
    return np.stack([(np.minimum(long, UPRIGHT[1]) * np.exp(-0.5 * (off / LEANS) ** 2)).sum(axis=1), places])


def tilt(speaks):
    """How far down it looks, in degrees, going by that. None if it isn't sure."""
    much, places = speaks
    much = much * np.where((ANGLES >= MOSTLY[0]) & (ANGLES <= MOSTLY[1]), 1, 0.5)
    best = int(np.argmax(much))
    if not DOWN[0] <= ANGLES[best] <= DOWN[1] or places[best] < PLACES:
        return None
    return float(ANGLES[best]) if much[best] >= max(SPEAKS[0], SPEAKS[1] * np.median(much)) else None


def _things(img, over=()):
    mask = _moves(img.shape)
    for x0, y0, x1, y1 in over:
        mask[round(y0):round(y1), round(x0):round(x1)] = 0
    return cv2.SIFT_create(1500, contrastThreshold=0.015).detectAndCompute(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), mask)


def _pairs(a, b):
    """The things of the first picture that are on the second one, too: where they are on both."""
    (ka, da), (kb, db) = a, b
    pairs = [] if da is None or db is None or len(kb) < 2 else [
        m[0] for m in cv2.BFMatcher().knnMatch(da, db, k=2) if m[0].distance < 0.75 * m[1].distance]
    return tuple(np.float64([k[i].pt for i in which]).reshape(-1, 2)
                 for k, which in ((ka, [m.queryIdx for m in pairs]), (kb, [m.trainIdx for m in pairs])))


def _parts(places, wide):
    """In how many parts of a picture that is so wide there are some of these places."""
    return len(np.unique(np.reshape(places, (-1, 2)) // (wide / 8), axis=0))


class Sight:
    """What a small picture shows, to find out later whether the camera stands as it did there, whatever has come in front of it until
    then. over: parts of the picture (x0, y0, x1, y1) that don't count, because what is there stays in its place, like an open chat."""

    def __init__(self, img, over=()):
        self.shape, self.things = img.shape, _things(img, over)

    def stays(self, other):
        """Whether the camera stands there as it does here."""
        if self.shape != other.shape:
            return False
        at, to = _pairs(self.things, other.things)
        still, (least, much, parts) = at[np.linalg.norm(at - to, axis=1) < STILL], STAYS
        return (len(still) >= max(least, much * len(at))
                and _parts(still, self.shape[1]) >= parts * _parts([k.pt for k in self.things[0]], self.shape[1]))


class Change:
    """What the camera did between two small pictures: `angle` is how many degrees it has turned to the right, or None if they
    don't show the same place. Things may have moved in between, as long as most of the others are still to be seen."""

    def __init__(self, a, b):
        self.angle, self.size, self.at = None, (a.shape[1], a.shape[0]), np.zeros((0, 2))
        things = _things(a), _things(b)
        at, to = _pairs(*things)
        if a.shape != b.shape or len(at) < 15:
            return
        still = np.linalg.norm(at - to, axis=1) < STILL
        if _parts(at[still], a.shape[1]) > 0.5 * _parts([k.pt for k in things[0][0]], a.shape[1]):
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

    def place(self, x, y):
        """Where a place is on the second picture that was at (x, y) on the first one, as fractions."""
        if not len(self.at):
            return x, y
        far = np.linalg.norm(self.at - (x * self.size[0], y * self.size[1]), axis=1)
        dx, dy = np.median(self.moved[np.argsort(far)[:NEAR]], axis=0)
        return x + dx / self.size[0], y + dy / self.size[1]
