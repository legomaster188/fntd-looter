"""Where the camera stands, turning it, and finding the way back. The arrow keys turn it round you, so everything in the picture
moves: what is far away a lot, what is next to you hardly at all."""
import dataclasses

import cv2
import numpy as np

from . import layout

SIDES = 5                               # directions to look in, a fifth of a circle apart
SIDE = 360 / SIDES
DEGREES_S, LATE_S = 120.0, 0.026        # how fast an arrow key turns it, and how long that takes to begin
HALF_HIGH = np.tan(np.radians(35))      # the picture shows 70 degrees from top to bottom
WIDE = 640                              # pictures are compared at this width
ENOUGH = 20                             # so many things have to agree. By chance up to 14 did, on two different maps
FLAT, LOWER = 0.6, 0.38                 # on a phone: so much of what has moved lies on one plane, if that is the floor. It is looked for below
#                                         this part of the picture's height
TURNED = 0.55                           # after a finger a turn is one if so much of what has moved fits it. A tilt looks like a small turn, too, but to
#                                         0.48 of it at most. Of 13 real turns by a finger the least was 0.59
NEAR = 8                                # and so many around a place tell where it is now
STILL = 2.0                             # what has moved by less than so many dots hasn't. That is half a degree
STAYS = 8, 0.4, 0.2                     # the camera stands as it did when so many things are where they were, so much of all that it finds
#                                         again, and in so much of the picture. When it has turned at most two were
BESIDE = 3                              # and so many of them have to be beside the place of the chat, if that may be open
HEAD = 4.5                              # it looks at your head, so many studs above the floor
FAR = 0.08                              # so little below the horizon a place is as far away as it gets
ANGLES = np.arange(10, 45.1, 0.5)       # how far it could look down, in degrees,
MOSTLY = 16.5, 31.5                     # and what is more likely than the rest
DOWN = 17.5, 30.5                       # what it really does, because the game picks 18 to 30. On a phone a finger that turns the
TILTED = 10.5, 44.5                     # camera tilts it as well, so there it can be anything
UPRIGHT = 14, 60                        # how long an edge has to be to count, and how long one counts the most, in a small picture
LEANS = 1.2                             # so many degrees an upright one leans more or less than it should
SPEAKS = 50, 2.4                        # so much of them has to fit, and so many times what fits the other angles,
PLACES, APART = 3, 1 / 15               # at so many places, which are so far apart from left to right, in heights of the picture
MOST, WALL, NEARER = 80.0, 120.0, 0.55  # a phone looks for turns of up to so many degrees. What is to be seen is that many studs away at
#                                         most, and at least that much of the way to the floor behind it
AGREE, SHARE = 10, 1 / 3                # so many things have to say the same about that, and that many of all. By chance up to 8 did


def hold(angle):
    """How long to hold an arrow key to turn that far."""
    return abs(angle) / DEGREES_S + LATE_S


@dataclasses.dataclass(frozen=True)
class Eye:
    """How the camera stands: it looks down so many degrees, from so many studs behind your head. The game picks both anew for
    every match, 18 to 30 degrees and 13 to 19 studs."""
    down: float = 24.0
    back: float = 16.0
    head: float = HEAD                  # so high above the floor your head is. On some maps you begin on something

    def __post_init__(self):
        down = np.radians(self.down)
        for name, value in (("sin", np.sin(down)), ("cos", np.cos(down)), ("high", self.head + self.back * np.sin(down)),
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

    def passes(self, x, y, fx, fy, shape, tall):
        """How close, in studs, the line of sight through that place of the picture passes the middle of something as tall as that, which stands
        upright at (fx, fy). And how far away from the camera that is, over the floor. x and y can be many at once. In the picture it only looks
        upright in the middle: further out it leans outwards, because the camera looks down."""
        h, w = shape[:2]
        across, below = (2 * np.asarray(x) - 1) * w / h * HALF_HIGH, (2 * np.asarray(y) - 1) * HALF_HIGH
        ahead, sinks = self.cos - below * self.sin, np.maximum(1e-9, self.sin + below * self.cos)      # with every step along it
        (right, deep), far = self.ground(fx, fy, shape), across * across + ahead * ahead
        at = np.clip((right * across + deep * ahead) / far, max(0.0, self.high - tall) / sinks, self.high / sinks)     # from there on it is low enough
        return np.hypot(right - across * at, deep - ahead * at), np.sqrt(far) * at

    def stops(self, dot, thing, tall):
        """How close the line of sight to a dot (so many studs to the right of the camera, ahead of it and above the floor) passes the middle of
        something as tall as that, which stands upright at `thing`, and how many studs before it gets to the dot. All of them can be many at once."""
        (right, ahead, up), (x, z) = dot, thing
        far, sinks = right * right + ahead * ahead, np.maximum(1e-9, self.high - up)
        at = np.clip((x * right + z * ahead) / far, max(0.0, self.high - tall) / sinks, self.high / sinks)
        return np.hypot(x - right * at, z - ahead * at), (1 - at) * np.sqrt(far)

    def direction(self, right, ahead):
        """How far the camera has to turn to the right to have that place on the floor in the middle."""
        return float(np.degrees(np.arctan2(right, ahead - self.behind)))

    def turned(self, right, ahead, angle):
        """Where a place on the floor is, in studs to the right of the camera and ahead of it, once that has turned so many degrees to the right, all
        around your head."""
        sin, cos, ahead = np.sin(np.radians(angle)), np.cos(np.radians(angle)), ahead - self.behind
        return right * cos - ahead * sin, right * sin + ahead * cos + self.behind

    def after(self, x, y, shape, angle):
        """And where it is in the picture then."""
        return self.on_screen(*self.turned(*self.ground(x, y, shape), angle), shape)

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
        """Where that place is on the picture after turning so many sides to the right, as fractions. None if it is behind the camera
        then."""
        right, ahead = self.turned(*self.ground(x, y, shape), steps * SIDE)
        return self.on_screen(right, ahead, shape) if ahead * self.cos + self.high * self.sin > 1 else None


def small(img):
    """The picture at the size at which others are compared with it."""
    h, w = img.shape[:2]
    return cv2.resize(img, (WIDE, round(h * WIDE / w)), interpolation=cv2.INTER_AREA)


def _moves(shape, but=None):
    """Where the map is in a picture, as a mask, and not something that stays in its place."""
    h, w = shape[:2]
    mask = np.full((h, w), 255, np.uint8)
    for x0, y0, x1, y1 in but or layout.now.still_in(w, h):
        mask[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = 0
    return mask


def upright(img):
    """How much speaks for each of ANGLES to be how far the camera looks down, and at how many places. All that stands upright, doors and
    walls and posts, points at one place below the picture: the further down it looks, the nearer that is."""
    front = layout.front_of(img) if layout.now.touch else None                 # there the buttons hide so much that every bit counts
    img = small(img)
    (h, w), grey = img.shape[:2], cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mask = _moves(img.shape, front)
    lines = _edges(grey, mask) if layout.now.touch else cv2.createLineSegmentDetector().detect(grey)[0]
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


# ---- on a phone OpenCV has nothing to find straight edges with: the older one there only says that it was taken out
STRONG, THIN = 4.0, 1.0                 # an edge is so strong in a small picture, from 0 to 255 for each dot, and so many dots wide
LEAN, ALIKE = range(-32, 33, 8), 12     # its dots lean about as much as one of these, in degrees, and at most so much more or less


def _edges(grey, mask):
    """The straight edges in a small picture that stand more or less upright: (x0, y0, x1, y1) of each, or None. Dots next to each
    other that lean about as much are one edge, and where that really is, all of them tell together."""
    soft, (h, w) = cv2.GaussianBlur(grey, (0, 0), 0.6), grey.shape
    right, down = cv2.Sobel(soft, cv2.CV_32F, 1, 0, scale=1 / 8), cv2.Sobel(soft, cv2.CV_32F, 0, 1, scale=1 / 8)
    much, found, longest = cv2.magnitude(right, down), [], np.zeros(2 * h * w)
    fine = (mask > 0) & (much > STRONG) & (np.abs(down) < np.abs(right))
    lean = np.degrees(np.arctan(down / np.where(fine, right, 1)))
    # what is lighter to its right is another edge than what is darker there, also where they touch: so the picture is there twice
    fine, lean, much = np.hstack([fine & (right > 0), fine & (right < 0)]), np.hstack([lean, lean]), np.hstack([much, much]).ravel()
    at = np.flatnonzero(fine)                          # few dots are on an edge. Going through all the others nine times takes longer
    lean = lean.ravel()[at]                            # than the rest of this
    for middle in LEAN:
        dots, alike = at[np.abs(lean - middle) <= ALIKE], np.zeros(fine.shape, np.uint8)
        alike.flat[dots] = 1
        n, parts, stats, _ = cv2.connectedComponentsWithStats(alike, connectivity=8)
        large = (stats[:, 3] >= 0.7 * UPRIGHT[0]) & (np.arange(n) > 0)         # the first one is all the rest
        edge = parts.ravel()[dots]
        dots, edge = dots[large[edge]], (np.cumsum(large) - 1)[edge[large[edge]]]
        if not len(dots):
            continue
        y, x = np.divmod(dots, 2 * w)
        mean = lambda what: np.bincount(edge, much[dots] * what) / np.bincount(edge, much[dots])
        x, x0, y0 = x % w, mean(x % w), mean(y)
        x, y = x - x0[edge], y - y0[edge]
        turn = np.arctan2(2 * mean(x * y), mean(x * x) - mean(y * y)) / 2
        go_x, go_y, begins, ends = np.cos(turn), np.sin(turn), np.zeros(len(turn)), np.zeros(len(turn))
        along, beside = x * go_x[edge] + y * go_y[edge], y * go_x[edge] - x * go_y[edge]
        np.minimum.at(begins, edge, along)
        np.maximum.at(ends, edge, along)
        long = ends - begins
        longest[dots] = np.maximum(longest[dots], long[edge])
        found.append((dots, edge, long, mean(beside ** 2) < THIN ** 2,
                      np.stack([x0 + begins * go_x, y0 + begins * go_y, x0 + ends * go_x, y0 + ends * go_y], axis=1)))
    # most edges are there for two or three of LEAN: of those the longest one counts
    out = [ends[thin & (np.bincount(edge, longest[dots] == long[edge]) > np.bincount(edge) / 2)] for dots, edge, long, thin, ends in found]
    return np.vstack(out) if out else None


def tilt(speaks):
    """How far down it looks, in degrees, going by that. None if it isn't sure."""
    (much, places), (least, most) = speaks, TILTED if layout.now.touch else DOWN
    if not layout.now.touch:
        much = much * np.where((ANGLES >= MOSTLY[0]) & (ANGLES <= MOSTLY[1]), 1, 0.5)
    best = int(np.argmax(much))
    if not least <= ANGLES[best] <= most or places[best] < PLACES:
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
    then. over: parts of the picture (x0, y0, x1, y1) that don't count, because what is there stays in its place, like an open chat.
    chat: (x, y), if there may be one from the top left corner up to there. Then what is beside that has to say the same."""

    def __init__(self, img, over=(), chat=(0, 0)):
        self.shape, self.things, self.chat = img.shape, _things(img, over), chat

    def stays(self, other):
        """Whether the camera stands there as it does here."""
        if self.shape != other.shape:
            return False
        at, to = _pairs(self.things, other.things)
        fits, beside, (least, much, parts) = np.linalg.norm(at - to, axis=1) < STILL, (at >= self.chat).any(axis=1), STAYS
        still = at[fits]
        return (len(still) >= max(least, much * len(at)) and (fits & beside).sum() >= max(BESIDE, much * beside.sum())
                and _parts(still, self.shape[1]) >= parts * _parts([k.pt for k in self.things[0]], self.shape[1]))


def _angle(turn):
    """How many degrees to the right that is. None if it isn't a turn of this camera: that only turns about an upright axis."""
    axis = np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]])
    angle = np.degrees(np.arccos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))
    if angle < 0.4 or abs(axis[1]) < 0.75 * np.linalg.norm(axis):
        return None
    return float(angle if axis[1] < 0 else -angle)


# ---- on a phone the way from one picture to the other is found without MAGSAC: that can crash in the older OpenCV there
def _around_you(at, to, lens, eyes, angles):
    """How the camera has turned if it did nothing but go around you, as it does while you stand still. Then all of the floor has just one
    place to be, and what stands there is a little nearer. The best of those eyes and angles: (that eye, that angle, which points fit)."""
    f, middle, ways = lens[0, 0], lens[:2, 2], []
    rays = np.c_[(at - middle) / f, np.ones(len(at))]
    for eye in eyes:
        up, you, ends = np.array([0, -eye.cos, -eye.sin]), np.array([0, 0, eye.back]), []
        floor = np.minimum(eye.high / np.maximum(-rays @ up, 1e-3), WALL)[:, None] * rays
        turns = np.stack([cv2.Rodrigues(np.radians(angle) * up)[0].T for angle in angles])
        for much in NEARER, 1:
            now = (much * floor - you) @ turns + you
            ends.append(now[..., :2] / np.maximum(now[..., 2:], 1e-3) * f + middle)
        way = ends[1] - ends[0]
        much = np.clip(((to - ends[0]) * way).sum(-1) / np.maximum((way * way).sum(-1), 1e-9), 0, 1)
        off = np.linalg.norm(ends[0] + much[..., None] * way - to, axis=-1) / 1.5
        bad = np.minimum(off * off, 1).sum(axis=1)
        best = int(np.argmin(bad))
        ways.append((bad[best], eye, float(angles[best]), off[best] < 1))
    return min(ways, key=lambda way: way[0])[1:]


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


def _by_ransac(at, to, lens):
    """How the camera has moved, and which points say so. (None, None) when they can't tell it: some versions of OpenCV stop with an error then."""
    try:
        return cv2.findEssentialMat(at, to, lens, cv2.RANSAC, 0.999, 1.0)
    except cv2.error:
        return None, None


def _on_a_phone(at, to, lens, eye, finger):
    """(how many degrees the camera has turned to the right, which points say so), or None. If it isn't known how the camera stands, it
    tries whatever that can be. When you have walked meanwhile, or your finger has tilted it as well, it takes what RANSAC finds, but
    a few things agree on that by chance."""
    angles, near = np.arange(-MOST, MOST + 0.1, 0.5), lambda *more: [dataclasses.replace(eye, down=eye.down + much) for much in more]
    if eye is None:
        eye, angle, _ = _around_you(at, to, lens, [Eye(down) for down in range(12, 46, 4)], angles)
        eye, angle, _ = _around_you(at, to, lens, near(*range(-3, 4)), angle + np.arange(-4, 4.1, 0.25))
    else:
        eye, angle, _ = _around_you(at, to, lens, [eye], angles)
    _, angle, fits = _around_you(at, to, lens, near(-0.5, 0, 0.5), angle + np.arange(-0.6, 0.61, 0.05))
    if fits.sum() >= max(AGREE, (TURNED if finger else SHARE) * len(at)):
        return float(angle), fits
    how, fits = _by_ransac(at, to, lens)
    if how is None or fits is None or fits.sum() < ENOUGH:
        return None
    _, turn, way, _ = cv2.recoverPose(how[:3], at, to, lens, mask=fits.copy())
    back = np.linalg.inv(lens).T
    a, b = (np.c_[places, np.ones(len(places))] @ back for places in (at, to))
    _, turn, fits = _better(turn, way.ravel(), lambda turn, way: lens[0, 0] * _off(turn, way, a, b))
    angle = _angle(turn)
    return None if angle is None or fits.sum() < 2 * ENOUGH else (angle, fits)


class Change:
    """What the camera did between two small pictures: `angle` is how many degrees it has turned to the right, or None if they
    don't show the same place. Things may have moved in between, as long as most of the others are still to be seen. On a phone it
    helps to know how the camera stands (eye), and that your finger has moved it."""

    def __init__(self, a, b, eye=None, finger=False):
        self.angle, self.size, self.at = None, (a.shape[1], a.shape[0]), np.zeros((0, 2))
        self.floor, self.share = None, 0.0             # on a phone: how what lies on the floor has moved. And how much of all that has
        #                                                moved fits the turn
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
        if layout.now.touch:                           # a finger tilts the camera as well. That is no turn around you, but the floor
            self._on_the_floor(at, to)                 # is still there
        found = _on_a_phone(at, to, lens, eye, finger) if layout.now.touch else self._found(at, to, lens)
        self.angle = found and (found[0] if layout.now.touch else _angle(found[0]))
        if self.angle is None:
            return
        fits = found[1].ravel() > 0
        self.share = float(fits.mean())
        self.at, self.moved = at[fits], (to - at)[fits]

    @staticmethod
    def _found(at, to, lens):
        """How it has turned, and which points say so. None if too few do."""
        try:
            how, fits = cv2.findEssentialMat(at, to, lens, cv2.USAC_MAGSAC, 0.999, 1.0)
        except cv2.error:                              # not every OpenCV was built with what that needs
            how, fits = _by_ransac(at, to, lens)
        if how is None or fits is None or fits.sum() < ENOUGH:
            return None
        return cv2.recoverPose(how[:3], at, to, lens, mask=fits.copy())[1], fits

    def _on_the_floor(self, at, to):
        """Keeps how the things have moved that lie on one plane, if most of them do: that is the floor. It says where a place on the floor
        is now, however the camera was moved, to within a few pixels. A turn alone, measured by what is near a place, was off by up to a
        fifth of the picture's height after 25 degrees."""
        low = at[:, 1] > LOWER * self.size[1]           # further up there are walls, and those are other planes
        if low.sum() < ENOUGH:
            return
        at, to = at[low], to[low]
        how, fits = cv2.findHomography(at, to, cv2.RANSAC, 3.0)
        if how is not None and fits is not None and fits.sum() >= max(ENOUGH, FLAT * len(at)):
            self.floor, self.at, self.moved = how, at[fits.ravel() > 0], (to - at)[fits.ravel() > 0]

    def place(self, x, y):
        """Where a place is on the second picture that was at (x, y) on the first one, as fractions."""
        if self.floor is not None:
            to = self.floor @ (x * self.size[0], y * self.size[1], 1.0)
            return float(to[0] / to[2] / self.size[0]), float(to[1] / to[2] / self.size[1])
        if not len(self.at):
            return x, y
        far = np.linalg.norm(self.at - (x * self.size[0], y * self.size[1]), axis=1)
        dx, dy = np.median(self.moved[np.argsort(far)[:NEAR]], axis=0)
        return x + dx / self.size[0], y + dy / self.size[1]
