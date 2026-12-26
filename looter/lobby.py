"""From the lobby back into an elevator. Nothing on the screen says where you are there, but the floor does: how its black and white squares
lie tells to a fifth of a stud where the camera is, and where it looks. Only not on which of the squares: they all look the same. So it begins
where everybody comes in, on a round carpet whose edges tell that, and after every few steps it looks at the floor again.

At Christmas a door in there leads to another place, with snow on the ground. You come out at one of two spots, with an elevator for one player
36 studs to the side. On the snow lie planks, and those tell where you are.

Places are in studs from the middle of that carpet, or from where you come out in the snow, x to the right and z ahead of you when you come in,
and turns are in degrees to the right of that. All of it was measured on pictures of the lobby in December 2026. When something doesn't look like
that, it stops and leaves it to you."""
import dataclasses
import math
from collections import deque

import cv2
import numpy as np

from . import camera
from .camera import HALF_HIGH
from .vision import Hit

# the way to each elevator. The last place is in the elevator, and the one before is in front of its door
WAYS = {"night": ((7, -1), (31, -1), (62, -7), (97.6, -7), (97.6, 19.7)),
        "endless": ((7, -1), (31, -1), (45, 14), (64, 28), (67, 45), (67, 72), (66, 86), (110, 87), (149, 87), (163.6, 92), (163.6, 119.7)),
        "christmas": ((7, -1), (18.6, 0), (44.6, -24), (54.6, -28.3), (60, -37.8))}        # this one ends just behind the door to the snow
FRONT = {"night": 8.0, "endless": 106.0}                # so far ahead you get when its door is shut
PAIR, SQUARES = 5.0, (3.27, 2.345)      # so wide are two squares, and sin(2 pi (x + 3.27) / 5) sin(2 pi (z + 2.345) / 5) is above 0 on the white ones
DOWN, BEHIND = 15.0, 12.07              # the camera looks down so many degrees there, from so many studs behind you,
HIGHS = np.arange(7.1, 8.95, 0.15)      # and when you come in it is somewhere so high above the squares: that depends on how tall you are
WALL = np.arange(1.0, 9.0)              # a wall behind you brings it so much nearer to you, and lower with that
LOWER, NEARER = math.sin(math.radians(DOWN)), math.cos(math.radians(DOWN))
STEP, PLATE = 0.4, (22.3, 28.0, 5.0)    # what the carpet is on is so much higher than the squares: a circle, and a strip to both sides
CARPET = 11.2, 4.0, 26.0                # the carpet is a circle, too, with strips so wide to both sides and so far, and one ahead
CAME_IN = 6.0, 7.0                      # nobody comes in further from its middle: to the side, and ahead or back
SURE, BETTER = 0.15, 0.08              # so much of the carpet has to be where it should, and so much more than for any other place
SEES, AGREE, SOME = 40.0, 0.8, 15.0     # so many square studs of the floor have to be seen, and to agree about where that is. SOME: in the middle
ALONG, BESIDE = 1.7, 1.1                # after some steps it is at most so far from where it should be: the next place that looks the same is 3.5 away
SPEED, MOST = 16.0, 17.5                # you walk so fast, and so far at most before it looks again
SHORT, ASIDE = 1.5, 2.5                 # a place is reached when it isn't further ahead than that, or not further away
OFF, FINE, WORST = 6.0, 3.0, 8.0        # it turns when it looks so far past where it has to go, on a phone and on a computer. When that didn't help twice,
#                                         so much will do
TRY, LEAST, FURTHEST = 30.0, 0.4, 2.5   # the first turn on a phone, and how many times as far or less far that can go
REST_S = 0.4                            # after a step the picture has to stand still
STILL_S = 2.5                           # before it begins you must have stood still for so long: you may be walking yourself
KNOWS_S, AGAIN_S = 30.0, 20.0           # when it doesn't know after so long where you are, it only has a look now and then
COUNTS_S = 4.0                          # so long after you are in it the elevator counts you, if it does
WAITS_S, TRIES = 8.0, 8                 # else somebody else is in it, or it is away. So long it waits, and so often it tries that
LEAVES_S = 90.0                         # an elevator that has counted you leaves after 8 seconds
BLIND, LOOKS_FOR = 45.0, 10             # so far it goes without seeing the floor, and by touch it only looks for that so often, once a second
AHEAD = 15.0                            # by touch it looks where it goes, when that is further aside: Roblox's own camera turns with you from about 17 on
STEPS = 60                              # so many turns and walks are enough for one try. To the one for Endless it takes about 30
NAMES = {"night": "nights", "endless": "Endless", "christmas": "Christmas nights"}

# in the snow: the planks in front of where you come out, as (x, z, how many degrees they are turned, how long, how wide), and from there the way
_FIRST = (-0.95, -0.83, 6.6, 6.6, 1.15), (-0.75, 4, 20.2, 6.6, 1.15), (-1.1, 9.13, 9.4, 6.6, 1.15)
_ROUND = ((-8.3, 18.3, 101), (-11.4, 17.7, 76.5), (-3.9, 17.6, 87), (0.55, 16.7, 100.5), (5.6, 16.2, 90.6), (11.2, 16.8, 105), (15.6, 19.2, 136), (17.9, 24, 122),
          (23.9, 25.1, 137), (25.4, 29.3, 157), (25.5, 35.5, 8), (-16.4, 21.3, 51), (-20, 23.6, 60), (-22.2, 27.8, 46.5), (-25.9, 30.5, 48), (-29.4, 33.3, 33), (-28.8, 38, 173))
PLANKS = {"north": (*_FIRST, (-12.2, 23.7, 16.2, 14, 4.2), (14.2, 24, -12.5, 14, 4.7)),    # those are in front of the elevators for two and for three
          "south": (*_FIRST, *((x, z, turned, 6.5, 1.15) for x, z, turned in _ROUND))}      # and those lie round the big tree
LIFTS = {"north": ((-17, 2.5), (-33.8, 4.9)), "south": ((17, -2.4), (34.8, -5))}
LOOKS, ROUGH = 8.0, 26.0                # with the camera turned so far both elevators are straight to the side, and the planks in sight. With so much
#                                         more or less they still are
USUAL = 8.09                            # so high the camera is for most: for when you have walked in there yourself
WOOD = 0.345, 0.38, 0.475               # so much blue, green and red the planks have of what the snow round them has, whatever the light is
KNOWN = 0.45, 80, 0.15                  # they have to fit so well, 1 is all of them, with so many square studs of them in sight, and so much better than
#                                         those at the other spot
STILL = 0.34, 40                        # as well and as many are enough when it knows about where it is,
SLIPS = 5.0                             # so far from that it can be then, to each side
OUT_S, THROUGH_S = 2.5, 6.0             # so long it takes until you are there. When you still stand in front of the door after so long, it has let nobody
SHUT, AT_DOOR = 3, (58.2, -34.7)        # through. So often that may be, and there you stand then
ROUND, SEEN_S = 9, 1.2                  # so often it turns the camera there to find out where it is, and so long it looks each time
CROWD = 50                              # so often it tries to get into the elevator there: many want to, and there are only two


@dataclasses.dataclass(frozen=True)
class Spot:
    x: float
    z: float
    turn: float = 0.0

    def ahead(self, studs, angle=0.0):
        """After walking so far, that many degrees beside where the camera looks."""
        way = math.radians(self.turn + angle)
        return Spot(self.x + studs * math.sin(way), self.z + studs * math.cos(way), self.turn)

    def way_to(self, x, z):
        """(how far that is, how many degrees to the right of where the camera looks)."""
        return math.dist((x, z), (self.x, self.z)), _within(math.degrees(math.atan2(x - self.x, z - self.z)) - self.turn)


def _within(angle):
    return (angle + 180) % 360 - 180


# ---- reading the floor
def _from_above(img, high, fine, wide, near, far):
    """The floor as it is from above when the camera is that high above it. (that, what of it can be seen, and for each dot how far to
    the right of the camera and ahead of it that is)"""
    (h, w), sin, cos, high = img.shape[:2], math.sin(math.radians(DOWN)), math.cos(math.radians(DOWN)), float(high)
    xs, zs = np.meshgrid(np.arange(-wide, wide, fine, np.float32), np.arange(near, far, fine, np.float32))
    away = zs * cos + high * sin
    f = h / 2 / float(HALF_HIGH)
    x, y = w / 2 + f * xs / away, h / 2 + f * (high * cos - zs * sin) / away
    return cv2.remap(img, x, y, cv2.INTER_LINEAR), (x > 0) & (x < w - 1) & (y > 0) & (y < h - 1), xs, zs


def _squares(grey, high, turns, fine=0.5, far=72):
    """How well the floor fits those squares for each of these turns: the best (how many square studs of it do, how much they agree, x and z of
    the camera up to whole squares, the turn)."""
    seen_from, can, xs, zs = _from_above(grey, high, fine, 45, 5, far)
    size = int(2 * PAIR / fine) | 1
    mean = lambda what: cv2.blur(what, (size, size))
    much = mean(can.astype(np.float32))
    enough, much = much > 0.7, np.maximum(much, 1e-3)
    light = np.where(can, seen_from.astype(np.float32), 0)
    middle = mean(light) / much
    strong = np.sqrt(np.maximum(mean(light * light) / much - middle ** 2, 9))          # of a dark floor there may be only this left
    light, best = np.where(can, light - middle, 0), (0.0, 0.0, 0.0, 0.0, 0.0)
    for turn in turns:
        sin, cos, waves = math.sin(math.radians(turn)), math.cos(math.radians(turn)), []
        x, z = xs * cos + zs * sin, zs * cos - xs * sin
        for part in x + z, x - z:                      # the squares are two waves across each other
            part = part * (2 * np.pi / PAIR)
            waves.append((mean(light * np.cos(part)) - 1j * mean(light * np.sin(part))) / much / strong)
        fits = enough & (np.minimum(np.abs(waves[0]), np.abs(waves[1])) > 0.2)
        if fits.sum() * fine ** 2 < 10:
            continue
        one, two = (wave[fits].sum() for wave in waves)
        agree = (abs(one) / np.abs(waves[0][fits]).sum() + abs(two) / np.abs(waves[1][fits]).sum()) / 2
        a, b = (float(np.angle(wave)) * PAIR / 4 / np.pi for wave in (-one, two))
        best = max(best, (math.sqrt(abs(one) * abs(two)) * fine ** 2, float(agree), a + b - SQUARES[0], a - b - SQUARES[1], float(turn)))
    return best


def _alike(x, z, wide, deep, at=(0.0, 0.0)):
    """The places that look the same as that one, and are not further than that from `at`."""
    half = PAIR / 2
    for i in range(math.ceil((at[0] - wide - x) / half), math.floor((at[0] + wide - x) / half) + 1):
        for j in range(math.ceil((at[1] - deep - z) / half), math.floor((at[1] + deep - z) / half) + 1):
            if (i + j) % 2 == 0:
                yield x + i * half, z + j * half


def _off(spot, x, z):
    """How far that place is from where it should be. More than 1 can't be."""
    far, beside = spot.way_to(x, z)
    return math.hypot(far * math.cos(math.radians(beside)) / ALONG, far * math.sin(math.radians(beside)) / BESIDE)


def _reads(img, about, high, wide=18.0, least=SEES):
    """Where you are by what the floor looks like: the place that is nearest to `about` of all that look like that, and how far off it is, see
    _off. None if there is no such floor, or less than `least` of it. wide: up to so many degrees it looks somewhere else."""
    grey, turns = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), np.arange(about.turn - wide, about.turn + wide + 0.1, 2)

    def from_(near):
        best = _squares(grey, high - near * LOWER, turns, 1.0, 45)
        for much in (1.0, 0.5, 0.25, 0.12) if best[0] else ():
            best = _squares(grey, high - near * LOWER, (best[4] - much, best[4], best[4] + much), 1.0 if much > 0.5 else 0.5, 60)
        much, agree, x, z, turn = best
        if much < least or agree < AGREE:
            return None
        you = Spot(x, z, turn).ahead(BEHIND - near * NEARER)
        x, z = min(_alike(you.x, you.z, 5, 5, (about.x, about.z)), key=lambda at: _off(about, *at))
        return Spot(x, z, turn % 360), _off(about, x, z)
    usual = from_(0.0)
    if usual and usual[1] <= 1:
        return usual
    _, near = max((_squares(grey, high - near * LOWER, turns, 1.0, 45)[0], near) for near in WALL)
    _, near = max((_squares(grey, high - near * LOWER, turns, 1.0, 45)[0], near) for near in (near - 0.5, near, near + 0.5))
    other = from_(near)
    return other if other and other[1] <= 1 else usual or other


def _middle(img):
    """Only the part of a picture where one of the game's own pages would be."""
    (h, w), part = img.shape[:2], np.zeros_like(img)
    where = slice(round(0.1 * h), round(0.8 * h)), slice(round(0.15 * w), round(0.85 * w))
    part[where] = img[where]
    return part


def look(img, about, high):
    """Where you are, if you are about there and the camera is that high above the floor. None if it can't see that, or that can't be."""
    read = _reads(img, about, high)
    return read[0] if read and read[1] <= 1 else None


def come_in(img):
    """(where you stand, how high the camera is above the squares) if you have just come into the lobby. None if that isn't sure."""
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    much, high = max((_squares(grey, high, (0,), 1.0, 60)[0], high) for high in HIGHS)
    if much < SEES:
        return None
    for by in 0.08, 0.04, 0.02:
        _, high = max((_squares(grey, one, (0,), 1.0, 72)[0], one) for one in (high - by, high, high + by))
    much, agree, x, z, turn = _squares(grey, high, (-1, -0.5, 0, 0.5, 1))
    if much < 2 * SEES or agree < AGREE + 0.05 or abs(turn) > 0.6:
        return None
    img, you = cv2.GaussianBlur(img, (0, 0), len(img) / 480), Spot(x, z).ahead(BEHIND)
    seen, can, xs, zs = _from_above(img, high, 0.5, 40, 30, 60)
    white = seen[can & (np.sin(2 * np.pi * (xs + x + SQUARES[0]) / PAIR) * np.sin(2 * np.pi * (zs + z + SQUARES[1]) / PAIR) > 0.5)]
    white = np.maximum(np.median(white, axis=0), 1) if len(white) else np.ones(3)
    for light in np.ones(3), np.clip(white.mean() / white, 0.5, 2.5):             # as it is, and as if the white squares were white
        if spot := _on_carpet(img, high, you, light):
            return dataclasses.replace(spot, turn=turn), float(high)
    return None


def _on_carpet(img, high, you, light):
    """Which of the places that look like `you` it is, by the carpet and the wood round it. None if that isn't sure. light: what each colour has to
    be taken times to be as it is by day."""
    seen, can, xs, zs = _from_above(img, high - STEP, 0.5, 20, 9, 40)
    blue, green, red = (seen[..., i] * np.float32(light[i]) for i in range(3))
    light, (circle, strip, long) = np.maximum(blue + green + red, 15), CARPET
    carpet = can & ((red + blue) / 2 - green > 0.05 * light) & (blue > 0.95 * red)              # purple
    wood = can & (red - blue > 0.04 * light) & (red >= green)                                   # and brown round it

    def fits(at):
        a, b = np.abs(xs + at[0]), zs + at[1] - BEHIND
        away = np.hypot(a, b)
        there = (away < circle) | (np.abs(b) < strip) & (a < long) | (a < strip) & (b > 0) & (b < long)
        beside = ~there & (away < PLATE[0] - 1)
        good, bad = (carpet & there | wood & beside).sum(), (carpet & beside | wood & there).sum()
        return float(good - 2.0 * bad) / max(1, (can & (there | beside)).sum())
    best = sorted(((fits(at), at) for at in _alike(you.x, you.z, *CAME_IN)), reverse=True)
    if not best or best[0][0] < SURE or len(best) > 1 and best[0][0] - best[1][0] < BETTER:
        return None
    much, (x, z) = best[0]
    if max(fits((x + i, z + j)) for i in (-1.5, 1.5) for j in (-0.5, 0.5)) > much + 0.05:
        return None                                     # it looks back: from there the carpet lies like that on the squares
    return Spot(x, z)


def _drawn(planks, turn, x0, z0, size):
    """Those planks from above, with the camera turned like that: (they, a stud all around them). The corner is at x0 and z0."""
    sin, cos, out = math.sin(math.radians(turn)), math.cos(math.radians(turn)), []
    for more in 0.0, 1.0:
        img = np.zeros((2 * size[0], 2 * size[1]), np.uint8)
        for x, z, turned, long, wide in planks:
            s, c, corners = math.sin(math.radians(turned)), math.cos(math.radians(turned)), []
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                a, b = a * (long / 2 + more), b * (wide / 2 + more)
                px, pz = x + a * c - b * s, z + a * s + b * c
                corners.append((4 * (px * cos - pz * sin - x0) - 0.5, 4 * (px * sin + pz * cos - z0) - 0.5))
            cv2.fillPoly(img, [np.round(np.array(corners) * 256).astype(np.int32)], 255, cv2.LINE_AA, 8)
        out.append(cv2.resize(img, size[::-1], interpolation=cv2.INTER_AREA).astype(np.float32) / 255)
    return out[0], np.maximum(out[1] - out[0], 0)


def _wood(img, high):
    """The ground from above: (how much each dot of it is wood and not snow, from 0 to 1, what of it is in sight). A dot that is neither is
    somebody, or something else that stands there."""
    seen, can, _, _ = _from_above(img, high, 0.5, 30, 5, 46)
    seen = np.where(can[..., None], seen, 0).astype(np.float32)
    snow = cv2.morphologyEx(seen, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    less, full = 1 - seen / np.maximum(snow, 10), 1 - np.float32(WOOD)
    much = less @ full / (full @ full)
    can &= (np.linalg.norm(less - much[..., None] * full, axis=2) < 0.12) & (much < 1.35)
    return np.where(can, np.clip(much, 0, 1), 0).astype(np.float32), can.astype(np.float32)


def _lie(wood, can, side, about, least):
    """How well the planks fit there: (how much more wood there is than round them, how many square studs of them are in sight, where you are for
    that). about: a Spot, and it is up to SLIPS away from that, but looks exactly there. least: so many of them have to be in sight."""
    sin, cos, n = math.sin(math.radians(about.turn)), math.cos(math.radians(about.turn)), round(2 * SLIPS)
    x, z = about.x * cos - about.z * sin, about.x * sin + about.z * cos                    # as the camera sees it
    planks, snow = _drawn(PLANKS[side], about.turn, x - 30 - SLIPS, z - BEHIND + 5 - SLIPS, (can.shape[0] + 2 * n, can.shape[1] + 2 * n))
    over = lambda what, seen: cv2.matchTemplate(what, seen, cv2.TM_CCORR)
    many = over(planks, can)
    much = over(planks, wood) / np.maximum(many, 1) - over(snow, wood) / np.maximum(over(snow, can), 1)
    much[many / 4 < least] = -1
    i, j = np.unravel_index(much.argmax(), much.shape)
    x, z = x + j / 2 - SLIPS, z + i / 2 - SLIPS
    return float(much[i, j]), float(many[i, j]) / 4, Spot(x * cos + z * sin, z * cos - x * sin, about.turn)


def on_snow(img, high, side=None, about=None):
    """(at which of the two spots in the snow, where you are from there) by the planks on the ground. None if it can't see them, or isn't sure.
    high: that high the camera is above the ground. side, about: there you should be, about. Else the camera has to look about where LOOKS is,
    because the planks are there."""
    grounds = [_wood(img, high + more) for more in (0, -0.25, 0.25)]                          # for some it is a little lower or higher there

    def best(side, about, wide, least):
        def lie(ground, spot, turns=(0,)):
            return max((_lie(*ground, side, dataclasses.replace(spot, turn=spot.turn + turn), least) for turn in turns), key=lambda fit: fit[0])
        spot = lie(grounds[0], about, range(-wide, wide + 1, 4))[2]
        return lie(max(grounds, key=lambda ground: lie(ground, spot)[0]), spot, range(-3, 4))
    if about:
        much, _, spot = best(side, about, 20, STILL[1])
        return (side, spot) if much >= STILL[0] else None
    (much, _, spot, side), other = sorted(((*best(one, Spot(0, 0, LOOKS), 36, KNOWN[1]), one) for one in PLANKS), key=lambda fit: -fit[0])
    sure = much >= KNOWN[0] and much - other[0] >= KNOWN[2] and max(abs(spot.x), abs(spot.z)) < SLIPS and abs(spot.turn - LOOKS) <= ROUGH
    return (side, spot) if sure else None


def leave_button(img):
    """The button EXIT that is there as long as an elevator counts you: red letters in a red frame, black inside, above the units' bar. What is
    behind it can be red as well, so it goes by the black."""
    h, w = img.shape[:2]
    left, top = round(0.4 * w), round(0.58 * h)
    part = img[top:round(0.88 * h), left:round(0.6 * w)].astype(np.int16)
    red = (part[..., 2] > 150) & (part[..., 2] - part[..., :2].max(axis=2) > 110)
    black = part.max(axis=2) < 90
    many, _, stats, _ = cv2.connectedComponentsWithStats(black.astype(np.uint8), connectivity=4)
    for x, y, wide, high, _ in stats[1:]:
        if not (0.028 < high / h < 0.11 and 2.4 < wide / high < 4.2 and abs(left + x + wide / 2 - w / 2) < 0.04 * w):
            continue
        edge = max(2, round(0.12 * high))
        (x0, y0), (x1, y1) = (x - edge, y - edge), (x + wide + edge, y + high + edge)
        if x0 < 0 or y0 < 0 or x1 > part.shape[1] or y1 > part.shape[0]:
            continue
        sides = (red[y0:y, x:x + wide], 0), (red[y1 - edge:y1, x:x + wide], 0), (red[y:y + high, x0:x], 1), (red[y:y + high, x1 - edge:x1], 1)
        inside = slice(y, y + high), slice(x, x + wide)
        if min(side.any(axis=across).mean() for side, across in sides) > 0.9 and 0.03 < red[inside].mean() < 0.4 and black[inside].mean() > 0.5:
            return Hit(left + int(x0), top + int(y0), int(x1 - x0), int(y1 - y0), 1.0, 1.0)
    return None


# ---- the way
class Way:
    """Takes you to an elevator of that kind. `see` is for every picture, and `step` for the moments when it has the hands."""

    def __init__(self, kind, say, now):
        self.kind, self.say = kind, say
        self.late = 0.0                                 # so many seconds a walk begins late
        self.knows_not = False                          # it doesn't know where you are, so it needs you
        self.failed = None
        self.steps, self.diary = 0, deque(maxlen=60)    # what it did and saw, for a report
        self._anew(now)

    def _anew(self, now):
        """It has to find out where you are."""
        self.began = now
        self.spot = self.high = None                    # where you are, and how high the camera is there above the squares
        self.first, self.look_at = None, now            # where you stood at the first look, and since when. And when it has the next one
        self.todo, self.from_ = [], None                # where it still has to go, and the place it went on from
        self.before, self.went, self.wide = None, 0.0, 18.0             # where you were before the last step, and how far that was
        self.asked = None                               # the turn before the last look, and whether that was one to find out how far it goes
        self.next_at = 0.0
        self.turns = self.stuck = self.lost = self.tries = 0
        self.blind, self.unseen = 0.0, 0                # so far it has gone since it saw the floor, and so often it has looked for that since then
        self.stood = None                               # what it looked like here when you took the hands
        self.in_at = self.inside = self.seen_at = None  # since when it should be in the elevator, since when that counts you, and when it did last
        self.side = None                                # at which of the two spots in the snow it has come out
        self.out_at, self.looks = None, 0               # since when it should be there, and how often it turned the camera to see where
        self.refused = 0                                # so often the door to it didn't let it through

    def story(self):
        return [f"the way to the elevator for {NAMES[self.kind]}: {self.failed or self.state()}. " + "; ".join(self.diary)]

    def state(self):
        if self.failed or self.knows_not:
            return "In the lobby"
        if self.inside is not None:
            return "In the elevator"
        return "Looking around" if self.spot is None else "Waits for the elevator" if self.tries else "Going to an elevator"

    def _fails(self, why):
        self.failed = why
        self.say(f"it couldn't get into an elevator: {why}. Walk into one yourself")

    # ---- without the hands
    def see(self, img, now):
        if self.failed:
            return
        if self.spot is None:
            return self._begins(img, now)
        if self.out_at is not None:
            return self._comes_out(img, now)
        if leave_button(img):
            self.inside, self.seen_at = self.inside or now, now
            if now - self.inside > LEAVES_S:
                self._fails("it is in one, but that doesn't leave")
        elif self.inside is not None and now - self.seen_at > COUNTS_S:         # it was put out again
            self.inside, self.in_at = None, self.in_at and now

    def _begins(self, img, now):
        """It begins when it knows where you are, and you have stood there for a moment."""
        if now < self.look_at:
            return
        found, side = come_in(img), None
        if not found and self.kind == "christmas" and (there := on_snow(img, USUAL - STEP)):               # you have gone through the door yourself
            side, found = there[0], (there[1], USUAL)
        if not found:
            self.first = None
        elif self.first is None or math.dist((found[0].x, found[0].z), self.first[0]) > (1.2 if side else 0.4):
            self.first = (found[0].x, found[0].z), now
        elif now - self.first[1] >= STILL_S:
            (self.spot, self.high), self.side, self.knows_not = found, side, False
            self.todo, self.from_ = list(self._way()), (self.spot.x, self.spot.z)
            self.diary.append(f"in at {self.spot.x:.1f} {self.spot.z:.1f}, {self.high:.2f} high")
            self.say(f"goes to the elevator for {NAMES[self.kind]} by itself")
            return
        self.look_at = now + 0.6
        if found is None and now - self.began > KNOWS_S:
            if not self.knows_not:
                self.say("it can't tell where you stand in the lobby, so walk into an elevator yourself. It only finds the way from where you "
                         "come in")
            self.look_at, self.knows_not = now + AGAIN_S, True

    def yours(self, img):
        """The hands are yours for now, and this is what it looks like. Afterwards that tells whether you have walked, or opened a page of the game."""
        if self.spot is not None and self.stood is None:
            self.stood = img

    def _way(self):
        return LIFTS[self.side] if self.side else WAYS[self.kind]

    def _comes_out(self, img, now):
        """It has gone through the door to the snow. Now it has to find out at which of the two spots that was."""
        if now < self.look_at:
            return
        self.look_at = now + 0.5
        if found := on_snow(img, self.high - STEP):
            (self.side, self.spot), self.out_at, self.asked, self.went, self.blind, self.turns = found, None, None, 0.0, 0.0, 0
            self.todo, self.from_ = list(self._way()), (self.spot.x, self.spot.z)
            self.diary.append(f"comes out in the {self.side} at {self.spot.x:.1f} {self.spot.z:.1f} {self.spot.turn:.0f}")

    def wants(self, now):
        """Whether it wants the hands now."""
        return (self.spot is not None and not self.failed and self.inside is None and now >= self.next_at
                and (self.in_at is None or now - self.in_at >= COUNTS_S))

    # ---- with them
    def step(self, hands, img, now):
        """A look at the floor, then a turn or some steps. hands: see inputs.Hands. img: a picture from after the last step."""
        stood, self.stood = self.stood, None
        if stood is not None and camera.Change(camera.small(stood), camera.small(img)).angle != 0:
            self.diary.append("you have walked")
            self.say("you have walked on yourself meanwhile, so it has to find out anew where you stand in the lobby")
            return self._anew(now)
        if self.out_at is not None:
            self._not_out(hands, img, now)
        elif self.in_at is not None:
            self._not_in(img, now)
        elif self.asked is not None or self.went or not hands.eight:                 # a finger never does anything without a look
            (self._finds if self.side else self._corrects)(hands, img, now)
        if self.failed or self.next_at > now:
            return
        what, angle, far = self._next(hands)
        self.steps += 1
        if self.steps > STEPS:
            self._fails("it takes too long")
        if self.failed:
            return
        self.diary.append(f"{what} {angle:.0f}" + (f" for {far:.1f}" if far else ""))
        self.before, self.went, self.wide = self.spot, 0.0, 18.0
        if what == "turn":
            self.turns += 1
            self.asked = angle, 0.0
            if not hands.knows_turns and abs(angle) > TRY:                 # it can go a lot further than it should, or less far
                angle = math.copysign(TRY, angle)
                self.asked = angle, 1.0
            self.wide = TRY * (FURTHEST - LEAST) / 2 if self.asked[1] else self.wide
            self._turns(hands, angle, (LEAST + FURTHEST) / 2 if self.asked[1] else 1.0)
            self.next_at = now + abs(angle) / 120 + REST_S
            return
        self.turns, self.asked, last = 0, None, len(self.todo) == 1
        there = now + self._walks(hands, angle, far)
        self.next_at = there + REST_S
        if last and self.went > 0.9 * far:
            if self.kind in FRONT or self.side:
                self.in_at = there
            else:                                       # that was the door to the snow
                self.out_at, self.looks = there, 0
                self.next_at = self.out_at + OUT_S

    def _turns(self, hands, angle, about=1.0):
        """about: how many times as far that goes, as long as nobody knows."""
        try:
            hands.turn(angle)
        finally:                                        # you can stop it in the middle
            self.spot = dataclasses.replace(self.spot, turn=self.spot.turn + about * hands.turned)

    def _walks(self, hands, angle, far):
        """Returns how long that takes. By touch Roblox's own camera turns with you when you walk to the side, and then nobody knows where that leads.
        So there it looks that way first, and back afterwards."""
        aside = angle if abs(angle) > AHEAD and not hands.eight else 0.0
        if aside:
            self._turns(hands, aside)
        try:
            hands.walk(angle - aside, far / SPEED + self.late)
        finally:                                        # you can stop it in the middle
            self.went = max(0.0, hands.walked - self.late) * SPEED
            self.spot = self.spot.ahead(self.went, angle - aside)
        if aside:
            self._turns(hands, -aside)
        return hands.walked + 2 * abs(aside) / 120

    def _next(self, hands):
        """("turn", how many degrees, 0) or ("walk", how many degrees beside where the camera looks, how far)."""
        while len(self.todo) > 1:
            (x, z), leg = self.todo[0], math.dist(self.todo[0], self.from_)
            ahead = ((x - self.spot.x) * (x - self.from_[0]) + (z - self.spot.z) * (z - self.from_[1])) / max(leg, 1e-6)
            if ahead > SHORT and math.dist((x, z), (self.spot.x, self.spot.z)) > ASIDE:
                break
            self.from_ = self.todo.pop(0)
        far, angle = self.spot.way_to(*self.todo[0])
        turn, walk = angle, angle
        if self.side:                                   # there the camera goes on looking ahead, at the planks, and it walks to the side
            turn, walk = _within(LOOKS - self.spot.turn), 45 * round(angle / 45) if hands.eight else angle
            turn = angle - walk if abs(turn) <= ROUGH else turn
        if abs(turn) > (WORST if self.turns >= 2 else FINE if hands.eight else OFF):
            if self.turns >= 5:
                self._fails("the camera doesn't turn as it should")
            return "turn", turn, 0.0
        if self.side:
            return "walk", walk, far / math.ceil(far / MOST) if len(self.todo) > 1 else far
        if len(self.todo) > 1:
            far /= math.ceil(far / MOST)
            # when it can't get any further there, that has to look different from having walked so far
            far = next((far - less for less in np.arange(0, 2.6, 0.5) if far - less > 2 and min(
                _off(Spot(0, 0, self.spot.turn), *at) for at in _alike(*_moved(self.spot, far - less, angle), 5, 5)) > 1.2), far)
        return "walk", angle, float(far)

    def _above(self, spot):
        """How high the camera is above the squares when you stand there."""
        away, (circle, long, strip) = math.hypot(spot.x, spot.z), PLATE
        return self.high - (0.0 if away < circle or abs(spot.x) < long and abs(spot.z) < strip else STEP)

    def _sees_none(self, hands, now, what):
        """There is nothing to go by. Keys do no harm then, so with them it goes on for a while. A finger waits: one of the game's own pages could be
        in front, and even a short swipe on a button presses that."""
        self.blind, self.unseen = self.blind + self.went, self.unseen + 1
        if self.blind > BLIND if hands.eight else self.unseen > LOOKS_FOR:
            self._fails(f"it can't see {what} any more")
        elif not hands.eight:
            self.next_at = now + 1

    def _corrects(self, hands, img, now):
        """Where it is now, by what it sees."""
        high = self._above(self.spot)
        read = max(filter(None, (_reads(img, self.spot, one, self.wide) for one in (high, 2 * self.high - STEP - high)[:1 if self.asked else 2])),
                   key=lambda read: -read[1], default=None)
        self.diary.append(f"at {read[0].x:.1f} {read[0].z:.1f} {read[0].turn:.0f}, {read[1]:.1f} off" if read else "sees no floor")
        if read and not hands.eight and not any(_reads(_middle(img), read[0], one, 4.0, SOME) for one in (high, 2 * self.high - STEP - high)):
            read = None                                 # a page of the game is in front, and there is only floor beside that
            self.diary.append("nothing in the middle")
        if read is None:
            return self._sees_none(hands, now, "the floor")
        (spot, off), asked = read, self.asked
        if off <= 1:
            if asked:
                hands.went(_within(spot.turn - self.before.turn))
            elif self.went > 4:                         # it begins to walk a little later than it should, or earlier
                far, beside = self.spot.way_to(spot.x, spot.z)
                self.late = min(0.25, max(-0.1, self.late - 0.6 * far * math.cos(math.radians(beside)) / SPEED))
            self.spot, self.blind, self.unseen, self.stuck, self.lost = spot, 0.0, 0, 0, 0
            return
        still = _reads(img, self.before, self._above(self.before))
        if self.went and still and still[1] < 0.35:
            self.stuck, self.spot = self.stuck + 1, still[0]
            if self.stuck >= 3:
                self._fails("something is in the way")
            return
        self.lost += 1
        if self.lost >= 2:
            self._fails("it isn't where it should be")

    def _finds(self, hands, img, now):
        """The same in the snow, by the planks."""
        found = on_snow(img if hands.eight else _middle(img), self.high - STEP, self.side, self.spot)
        self.diary.append(f"at {found[1].x:.1f} {found[1].z:.1f} {found[1].turn:.0f}" if found else "sees no planks")
        if not found:
            return self._sees_none(hands, now, "the planks in the snow")
        self.spot, self.blind, self.unseen = found[1], 0.0, 0
        self.stuck = self.stuck + 1 if self.went > 6 and math.dist((self.spot.x, self.spot.z), (self.before.x, self.before.z)) < self.went / 3 else 0
        if self.stuck >= 3:
            self._fails("something is in the way")

    def _not_out(self, hands, img, now):
        """It still doesn't see any planks. Either the door hasn't let it through, or the camera looks the other way there."""
        reads = (_reads(img, Spot(*at, self.spot.turn), self.high - STEP) for at in ((self.spot.x, self.spot.z), AT_DOOR))
        spot = next((read[0] for read in reads if read and read[1] <= 1), None)
        if spot and now - self.out_at < THROUGH_S:
            self.next_at = now + 1
        elif spot:
            self.refused += 1
            self.diary.append("still in front of the door")
            if self.refused >= SHUT:
                return self._fails("the door to the elevators for Christmas doesn't let it through")
            self.spot, self.out_at, self.asked, self.went = spot, None, None, 0.0
            self.todo, self.from_ = list(self._way()[-2:]), (spot.x, spot.z)
        else:
            self.looks += 1
            if self.looks > ROUND:
                return self._fails("it can't tell where it has come out in the snow")
            angle = _within(LOOKS - self.spot.turn) if self.looks == 1 else 45.0           # the camera should still look the same way as before
            self.diary.append(f"looks round {angle:.0f}")
            hands.turn(angle)
            self.spot = dataclasses.replace(self.spot, turn=self.spot.turn + angle)
            self.look_at, self.next_at = now + abs(angle) / 120 + REST_S, now + abs(angle) / 120 + REST_S + SEEN_S

    def _not_in(self, img, now):
        """It has walked in, and the elevator doesn't count you. When the floor can be seen, that is away and its door is shut. Else somebody
        else is in there."""
        self.tries, self.in_at, self.steps = self.tries + 1, None, 0
        self.diary.append("not taken")
        if self.tries > (CROWD if self.side else TRIES):
            return self._fails("no elevator has taken it")
        read = None
        if not self.side:
            front = Spot(self.todo[0][0], FRONT[self.kind], self.spot.turn)
            read = _reads(img, front, self._above(front))
        self.went, self.asked, self.blind = 0.0, None, 0.0
        if read and abs(_within(read[0].turn)) < 12:
            self.spot, self.next_at = read[0], now + WAITS_S
        else:
            self.todo.insert(0, self._way()[-2])        # out, and then in again
            self.from_ = self.spot.x, self.spot.z


def _moved(spot, far, angle):
    there = Spot(0, 0, spot.turn).ahead(far, angle)
    return there.x, there.z
