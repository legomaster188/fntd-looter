"""From the lobby back into an elevator. Nothing on the screen says where you are there, but the floor does: how its black and white squares
lie tells to a fifth of a stud where the camera is, and where it looks. Only not on which of the squares: they all look the same. So it begins
where everybody comes in, on a round carpet whose edges tell that, and it looks at the floor again before it has got as far as the next square
that looks the same.

At Christmas a door in there leads to another place, with snow on the ground. You come out at one of two spots, with an elevator for one player
36 studs to the side. On the snow lie planks, and those tell where you are. A second door there leads into a room with the elevators for Christmas
Endless, and in that one it goes by the way out: a bear with a bright orange line round it.

Places are in studs from the middle of that carpet, or from where you come out in the snow or come into that room, x to the right and z ahead of
you when you come in, and turns are in degrees to the right of that. All of it was measured on pictures of the lobby in December 2026. When something doesn't look like
that, it stops and leaves it to you."""
import dataclasses
import itertools
import math
from collections import deque

import cv2
import numpy as np

from . import camera, layout
from .camera import HALF_HIGH
from .vision import Hit

# the way to each elevator. The last place is in the elevator, and the one before is in front of its door
WAYS = {"night": ((7, -1), (20, -1.5), (45, -9), (97.6, -9), (97.6, 19.7)),
        "endless": ((7, -1), (64, -3), (64, 87), (164, 87), (164, 119.7)),
        "christmas": ((7, -0.5), (22, -1.5), (48, -14), (53.5, -25), (61.5, -43.9))}       # this one goes round the stage, and ends behind the door to
WAYS["christmas endless"] = WAYS["christmas"]
FRONT = {"night": 4.4, "endless": 104.3}                # the snow: that has to be touched. FRONT: so far ahead you get when its door is shut
PAIR, SQUARES = 5.0, (3.27, 2.345)      # so wide are two squares, and sin(2 pi (x + 3.27) / 5) sin(2 pi (z + 2.345) / 5) is above 0 on the white ones
DOWN, BEHIND = 15.0, 12.07              # the camera looks down so many degrees there, from so many studs behind you,
HIGHS = np.arange(7.1, 8.95, 0.15)      # and when you come in it is somewhere so high above the squares: that depends on how tall you are
WALL = np.arange(1.0, 10.6)             # a wall behind you brings it so much nearer to you, and lower with that
LOWER, NEARER = math.sin(math.radians(DOWN)), math.cos(math.radians(DOWN))
STEP, PLATE = 0.4, (22.3, 28.0, 5.0)    # what the carpet is on is so much higher than the squares: a circle, and a strip to both sides. Nearer to its
EDGE = 4.0                              # edge than that it can be both
CARPET = 11.2, 4.0, 26.0                # the carpet is a circle, too, with strips so wide to both sides and so far, and one ahead
CAME_IN = 6.0, 7.0                      # nobody comes in further from its middle: to the side, and ahead or back
SURE, BETTER = 0.15, 0.08              # so much of the carpet has to be where it should, and so much more than for any other place
SEES, AGREE, CLEAR = 40.0, 0.8, 0.9     # so many square studs of the floor have to be seen, and to agree about where that is. When they agree so well there
#                                         is no wall behind you, and it is the right height: with a wrong one it is about 0.6
SOME = 15.0                             # and so many in the middle of the picture before a finger does anything,
CARPETED = 0.35, 0.25                   # or at least so much of the carpet there has to be purple, and at most so much of what is beside that
ALONG, BESIDE = 1.7, 1.1                # after a turn it is at most so far from where it should be: the next place that looks the same is 3.5 away
SHORTER, LONGER = 0.15, 0.2             # and after some steps every stud less than it should be counts so much, and every one more. It is rather less: a game
#                                         that stands still for a moment doesn't walk, or walks on when it does so at the end. But nobody walks backwards, so
#                                         that counts another
BACKWARDS = 0.15, 3.0                   # so much a stud, from so far on
SPEED, MOST = 24.0, 17.5                # you walk so fast, or less when the game runs slowly, and in the snow so far at most before it looks again
STEPPING, REACH = (2.7, 2.0), (4.2, 2.8)                # in the lobby so far, and it must never get further than REACH: else it can end on a square that
#                                         looks like the one it came from. The second ones are for when it goes across the squares: there the next one is nearer
UNEVEN, SHORTEST = 1.3, 1.0             # it can begin to walk earlier still than it ever did in the last few steps, by so many times what that was earlier.
#                                         But where that differs a lot, only shorter steps than SHORTEST never go too far, and most of those go nowhere
SHORT, ASIDE = (1.5, 2.5, 4), (2.5, 3.5, 5)             # a place is reached when it isn't further ahead than that, or not further away. The second ones are for the snow:
BY = 0.6, 1.5                           # there is more room, and it knows less well where it is. And it may go past it by so much. The last ones are for the
#                                         room behind that: there only the direction of its first steps matters
OFF, FINE, WORST = 6.0, 3.0, 8.0        # it turns when it looks so far past where it has to go, on a phone and on a computer. When that didn't help twice,
#                                         so much will do, and after four times twice as much: what it reads can change a little with where it looks
TRY, LEAST, FURTHEST = 30.0, 0.4, 2.5   # the first turn on a phone, and how many times as far or less far that can go
REST_S, LOOKS_S = 0.4, 0.7              # after a step the picture has to stand still. When it isn't sure what it sees, it looks again after so long
CROSS = np.eye(5, dtype=bool) | np.eye(5, dtype=bool)[::-1]              # an X in the game's letters
STILL_S = 2.5                           # before it begins you must have stood still for so long: you may be walking yourself
KNOWS_S, AGAIN_S = 30.0, 20.0           # when it doesn't know after so long where you are, it only has a look now and then
COUNTS_S = 4.0                          # so long after you are in it the elevator counts you, if it does
YOURS_S, CLOSES = 10.0, 3               # a window that is open in the game before it begins can be yours: it closes it after so long, and tries that so often
WAITS_S, TRIES = 8.0, 8                 # else somebody else is in it, or it is away. So long it waits, and so often it tries that
LEAVES_S = 90.0                         # an elevator that has counted you leaves after 8 seconds
BLIND, LOOKS_FOR = 45.0, 10             # so far it goes without seeing the floor, and by touch it only looks for that so often, once a second
BY_DOOR = 12.0                          # so near to the door to the snow a step that goes too far can have taken it through that
AHEAD = 15.0                            # when you walk further aside than that, Roblox's own camera for touch turns with you. But not for two seconds
#                                         after a swipe, and no walk takes so long
STEPS = 240                             # so many turns and walks are enough for one try. To the one for Endless it takes about 100
TOLD, LATELY = (15, 45), 9              # a report tells of so many things that it did and saw at first, and of so many at last. LATELY: and the log
LAST = {"night": 18.5, "endless": 18.5, "christmas": 6.8, "christmas endless": 6.8}    # so far from the end of the way it walks the rest at once, through the door
BACK = 4.5                              # the back of the elevator is so far behind the end of the way
STANDS, AGAIN = 10, 4                   # so often it tries to walk on when it stays where it is, and so often it has another look when it isn't sure
LATER, LATE = 0.04, 0.35                # the game begins to walk a little late. It walks at most so many seconds longer for that after each step, and never
#                                         more than that
NAMES = {"night": "nights", "endless": "Endless", "christmas": "Christmas nights", "christmas endless": "Christmas Endless"}

# in the snow: the planks round the big tree and those in front of the elevators, as (x, z, how many degrees they are turned) from where you come
# out in the south. Some more lie there under the snow
_SMALL = ((0.4, -7.1, 177), (-0.7, 5.1, 20), (-1, 10.1, 10), (5.7, 17.5, 91), (0.7, 18, 100), (11.3, 18.1, 106), (-3.9, 19, 87), (-11.6, 19.1, 77),
          (-8.3, 19.7, 102), (-16.7, 22.9, 50), (-20.4, 25, 61), (-22.6, 29.5, 47), (25.6, 30.7, 156), (-26.2, 32.1, 47), (-29.7, 34.5, 32), (25.6, 36.7, 7),
          (-29.1, 39.3, 175), (-39.4, 42, 106), (-52.7, 42.1, 77), (-48.6, 42.9, 92), (30, 43, 70), (-35.2, 43.1, 96), (-44.1, 43.6, 92), (39.2, 44.1, 83),
          (34.9, 44.2, 83), (26, 44.5, 80), (-29.5, 44.6, 6), (44.3, 44.9, 98), (29.6, 53.7, 22), (27.3, 56.1, 47), (-27.1, 57.7, 156), (25.3, 60.1, 32),
          (23.5, 64.4, 45), (-20.4, 66.5, 137), (21, 68.8, 36), (17.7, 71.7, 50), (7.8, 73.1, 66), (13.1, 73.9, 80), (-7.7, 74.8, 106), (-1.7, 75.7, 87),
          (3.6, 77.4, 82), (0.4, 83.9, 177), (-0.7, 86.9, 22), (-0.9, 91.4, 7), (-0.7, 96.1, 20), (-1, 101.1, 10))
_LARGE = ((-13.4, -32.1, 167), (17.1, -32, 17), (-13.1, -29.6, 169), (16.2, -29.6, 19), (14.6, -27.4, 14), (-13.3, -26.9, 164), (14.4, -24.6, 19),
          (-12.1, -24.4, 169), (-10.8, -22.4, 167), (14.5, -22.2, 17), (-34.5, -6.8, 102), (32, -6.1, 79), (-32.1, -6, 104), (37.2, -5.8, 82),
          (34.7, -5.7, 84), (29.4, -5.1, 84), (-24.6, -5, 102), (-29.7, -4.7, 99), (-27, -4.7, 104), (27.3, -4, 82), (-24.8, 96.2, 82), (29.4, 96.9, 104),
          (32.2, 96.9, 99), (27, 97.2, 102), (-26.9, 97.3, 84), (-32.2, 97.9, 84), (-34.8, 98, 82), (34.6, 98.2, 104), (-29.5, 98.3, 79), (37, 99, 102),
          (-12, 114.4, 17), (13.3, 114.5, 167), (14.6, 116.6, 169), (-12, 116.8, 19), (15.8, 119.1, 164))
PLANKS = {"south": (*((*plank, 6.55, 1.14) for plank in _SMALL), *((*plank, 12.96, 1.84) for plank in _LARGE))}         # and how long and wide those are
PLANKS["north"] = tuple((x, z - 92, *more) for x, z, *more in PLANKS["south"])              # the other spot is so far ahead of that one
ROOM = "room"
# from there the way. Out of the elevators they put you at the first of these places. The one to the second door goes round the calendar, that is
# the tree: who comes too near to that gets a window in front of all this. It ends up some steps, behind the door
LIFTS = {"christmas": {"north": ((-17, 2.5), (-33.8, 4.9)), "south": ((17, -2.4), (34.8, -5))},
         "christmas endless": {"north": ((-20, -8.5), (-29.5, -28), (-39, -42.5), (-56, -48.7), (-77, -48.7)),
                               "south": ((-15, 6), (-27.2, 25), (-39.7, 34.7), (-56, 43.3), (-77, 43.3)),
                               ROOM: ((9.5, -15), (20, -23.5), (33, -33.5))}}             # between some presents and Santa's shop, which opens a window, too
HOUSE, MIDST = 10.5, {"north": (-6, 14), "south": (3, 17), ROOM: (-2, 15.7)}               # nearer to the last one you are in it. MIDST: round there most
LOOKS, ROUGH = 8.0, 26.0                # of the planks lie, and there the bear is. With the camera turned so far both elevators in the snow are straight to
#                                         the side, and all of that in sight. With so much more or less it still is
# a finger only goes by the middle of the picture, and by the steps to the second door no planks are left in that. So from the second of these places it
# walks the rest at once. On the way to there, and in the room behind it, the camera looks so far to the side, or so much more or less
EARLY, ASKEW, LESS = {"north": ((-38, -45.5), (-47, -47.5)), "south": ((-39.7, 34.7), (-47, 40.5))}, (14.0, -20.0), 8.0
FAR = 52.0                              # no plank that is further away can be seen
# the bear: its body, its ears and the door in it are round, so (x, how high the middle is, how far the line is from there, from which angle to which)
BEAR = ((-1.7, 1.5, 16.5, 0, 38), (-1.7, 1.5, 16.5, 71, 111), (-1.7, 1.5, 16.5, 142, 181), (-13, 16.8, 5.3, 0, 251), (9, 16.8, 5.3, -70, 180),
        (-1.5, 1.4, 10.65, 0, 181))
BEAR_Z, ORANGE = 15.7, ((6, 131, 151), (18, 255, 255))                 # so far ahead it is, and of that hue, fullness and light
FITS = 0.55, 0.3, 50                    # so much of the line has to be there, so much more than beside it, and so many studs of it in sight
INDOORS = (0, 0), (5, -8), (10, -15), (18, -22), (27, -29)             # round these places you can stand in there, or round those when that door has
STRAYED = tuple((i, 0) for i in (-20, -10, 0, 10))                     # let you in as you were already walking on
USUAL = 8.09                            # so high the camera is for most: for when you have walked in there yourself
WOOD = 0.345, 0.38, 0.475               # so much blue, green and red the planks have of what the snow round them has, whatever the light is
KNOWN = 0.45, 80, 0.15                  # they have to fit so well, 1 is all of them, with so many square studs of them in sight, and so much better than
#                                         those at the other spot
STILL = 0.34, 40                        # as well and as many are enough when it knows about where it is,
TURNED = 0.08                           # and where the camera looks as far as it can beside where it should, they have to fit that much better,
SLIPS = 5.0                             # so far from that it can be then, to each side
QUICK = (0, 0), (2, -5)                 # and round these places when it has just come out: a fast computer lets you through at once, and then the rest of
#                                         that step goes on behind the door
OUT_S, THROUGH_S = 2.5, 6.0             # so long it takes until you are there. When you still stand in front of the door after so long, it has let nobody
SHUT, AT_DOOR = 5, (59.1, -39.4)        # through. So often that may be, and there you stand then,
AT_SECOND, DARK = -69.0, 16             # or so far to the side at the second one. DARK: while it takes you there, no more light than that is in the picture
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


def _in_short(diary):
    """What is in there several times in a row is there only once, with how often that was."""
    rows = [(what, len([*same])) for what, same in itertools.groupby(diary)]
    return [f"{many} x {what}" if many > 1 else what for what, many in rows]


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


def _off(spot, x, z, way=None):
    """How far that place is from where it should be. More than 1 can't be. way: it has just walked, (so many degrees beside where the camera looks,
    so far)."""
    far, beside = spot.way_to(x, z)
    if way is None:
        return math.hypot(far * math.cos(math.radians(beside)) / ALONG, far * math.sin(math.radians(beside)) / BESIDE)
    ahead, aside = (far * part(math.radians(beside - way[0])) for part in (math.cos, math.sin))
    back = max(0.0, -(ahead + way[1]) - BACKWARDS[0]) * BACKWARDS[1]
    return math.hypot(ahead * (LONGER if ahead > 0 else SHORTER), aside / BESIDE) + back


def _reads(img, about, highs, wide=18.0, way=None, least=SEES):
    """Where you are by what the floor looks like: the place that is nearest to `about` of all that look like that, and how far off it is, see
    _off. None if there is no such floor, or less than `least` of it. highs: so high the camera may be above it, and what fits best tells. wide: up
    to so many degrees it looks somewhere else."""
    grey, turns = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), np.arange(about.turn - wide, about.turn + wide + 0.1, 2)

    def from_(high, near):
        best = _squares(grey, high - near * LOWER, turns, 1.0, 45)
        if best[0] < SEES:                              # in a small window the carpet and what stands on it can hide nearly all of that
            best = max(best, _squares(grey, high - near * LOWER, turns, 1.0, 60))
        for much in (1.0, 0.5, 0.25, 0.12) if best[0] else ():
            best = _squares(grey, high - near * LOWER, (best[4] - much, best[4], best[4] + much), 1.0 if much > 0.5 else 0.5, 60)
        much, agree, x, z, turn = best
        if much < least or agree < AGREE:
            return None
        you = Spot(x, z, turn).ahead(BEHIND - near * NEARER)
        x, z = min(_alike(you.x, you.z, 7, 7, (about.x, about.z)), key=lambda at: _off(about, *at, way))
        return Spot(x, z, turn % 360), _off(about, x, z, way), much * agree ** 2, agree
    best = lambda reads: max(filter(None, reads), key=lambda read: (read[1] <= 1, read[2]), default=None)
    usual = best(from_(high, 0.0) for high in highs)
    if usual and usual[1] <= 1 and usual[3] >= CLEAR:
        return usual[:2]

    def fits(high, near):
        much, agree, _, _, turn = _squares(grey, high - near * LOWER, turns, 1.0, 45)
        return much * agree ** 2, high, near, turn
    _, high, near, turn = max(fits(high, near) for high in highs for near in WALL)
    for by in 0.5, 0.25:
        turns = turn - 2 * by, turn, turn + 2 * by
        _, _, near, turn = max(fits(high, one) for one in (near - by, near, near + by))
    read = best((usual, from_(high, near)))
    return read and read[:2]


def _middle(img):
    """Only the part of a picture where one of the game's own pages would be."""
    where, part = _page(*img.shape[:2]), np.zeros_like(img)
    part[where] = img[where]
    return part


def _page(h, w):
    half = max(0.35 * w, 0.62 * h)                      # they are as wide as on 16 to 9 where the screen isn't
    return slice(round(0.1 * h), round(0.9 * h)), slice(max(0, round(w / 2 - half)), round(w / 2 + half))      # in front of a door only the floor at your feet is left


def look(img, about, high):
    """Where you are, if you are about there and the camera is that high above the floor. None if it can't see that, or that can't be."""
    read = _reads(img, about, (high,))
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
    light = np.maximum(blue + green + red, 15)
    carpet = can & _purple(blue, green, red, light)
    wood = can & (red - blue > 0.04 * light) & (red >= green)                                   # and brown round it

    def fits(at):
        a, b = xs + at[0], zs + at[1] - BEHIND
        there = _carpet(a, b)
        beside = ~there & (np.hypot(a, b) < PLATE[0] - 1)
        good, bad = (carpet & there | wood & beside).sum(), (carpet & beside | wood & there).sum()
        return float(good - 2.0 * bad) / max(1, (can & (there | beside)).sum())
    best = sorted(((fits(at), at) for at in _alike(you.x, you.z, *CAME_IN)), reverse=True)
    if not best or best[0][0] < SURE or len(best) > 1 and best[0][0] - best[1][0] < BETTER:
        return None
    much, (x, z) = best[0]
    if max(fits((x + i, z + j)) for i in (-1.5, 1.5) for j in (-0.5, 0.5)) > much + 0.05:
        return None                                     # it looks back: from there the carpet lies like that on the squares
    return Spot(x, z)


def _purple(blue, green, red, light):
    return ((red + blue) / 2 - green > 0.05 * light) & (blue > 0.95 * red)


def _carpet(x, z):
    """Which of these places are on the carpet."""
    circle, strip, long = CARPET
    return (np.hypot(x, z) < circle) | (np.abs(z) < strip) & (np.abs(x) < long) | (np.abs(x) < strip) & (z > 0) & (z < long)


def _carpeted(img, you, high):
    """Whether the carpet is where it has to be in the middle of the picture. On a screen that isn't so wide there can be hardly any squares in that from
    where you come in."""
    where, high = _page(*img.shape[:2]), high - STEP
    only = np.zeros(img.shape[:2], np.uint8)
    only[where] = 255
    seen, can, xs, zs = _from_above(img, high, 0.5, 20, 5, 30)
    can &= _from_above(only, high, 0.5, 20, 5, 30)[0] == 255
    blue, green, red = np.moveaxis(seen.astype(np.float32), 2, 0)
    at, sin, cos = you.ahead(-BEHIND), math.sin(math.radians(you.turn)), math.cos(math.radians(you.turn))
    there, light = _carpet(at.x + xs * cos + zs * sin, at.z + zs * cos - xs * sin), blue + green + red
    purple = _purple(blue, green, red, light) & (light > 12)
    much = lambda part: float((purple & part).sum()) / max(1, part.sum())
    return (can & there).sum() / 4 > SEES and much(can & there) > CARPETED[0] and much(can & ~there) < CARPETED[1]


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
    near = [plank for plank in PLANKS[side] if math.dist(plank[:2], (about.x, about.z)) < FAR]
    planks, snow = _drawn(near, about.turn, x - 30 - SLIPS, z - BEHIND + 5 - SLIPS, (can.shape[0] + 2 * n, can.shape[1] + 2 * n))
    over = lambda what, seen: cv2.matchTemplate(what, seen, cv2.TM_CCORR)
    many = over(planks, can)
    much = over(planks, wood) / np.maximum(many, 1) - over(snow, wood) / np.maximum(over(snow, can), 1)
    much[many / 4 < least] = -1
    i, j = np.unravel_index(much.argmax(), much.shape)
    x, z = x + j / 2 - SLIPS, z + i / 2 - SLIPS
    return float(much[i, j]), float(many[i, j]) / 4, Spot(x * cos + z * sin, z * cos - x * sin, about.turn)


def on_snow(img, high, side=None, about=(), wide=20, follows=False):
    """(at which of the two spots in the snow, where you are from there) by the planks on the ground. None if it can't see them, or isn't sure.
    high: that high the camera is above the ground. side, about: there you should be, about at one of these places, and the camera looks at most so
    `wide` beside that. Else it has to look about where LOOKS is, because the planks are there. follows: by touch the camera turns along while you walk,
    so it says nothing there where it has looked before."""
    grounds = [_wood(img, high + more) for more in (0, -0.25, 0.25)]                          # for some it is a little lower or higher there

    def best(side, about, wide, least, beside=0.0):
        def worth(fit):
            return fit[0] - beside * abs(fit[2].turn - about[0].turn) / wide

        def lie(ground, spots, turns=(0,)):
            return max((_lie(*ground, side, dataclasses.replace(spot, turn=spot.turn + turn), least) for spot in spots for turn in turns), key=worth)
        spot = lie(grounds[0], about, range(-wide, wide + 1, 4))[2:]
        fit = lie(max(grounds, key=lambda ground: worth(lie(ground, spot))), spot, range(-3, 4))
        return worth(fit), *fit[1:]
    if about:
        much, _, spot = best(side, about, wide, STILL[1], 0.0 if follows else TURNED)
        return (side, spot) if much >= STILL[0] else None
    about = [Spot(*at, LOOKS) for at in QUICK]
    (much, _, spot, side), other = sorted(((*best(one, about, 36, KNOWN[1]), one) for one in PLANKS), key=lambda fit: -fit[0])
    away = min(max(abs(spot.x - x), abs(spot.z - z)) for x, z in QUICK)
    sure = much >= KNOWN[0] and much - other[0] >= KNOWN[2] and away < SLIPS + 1 and abs(spot.turn - LOOKS) <= ROUGH
    return (side, spot) if sure else None


def _line(more=0.0):
    """Places on the line round the bear, a stud from each other, or that far outside of it: (how far to the right, how high)."""
    return np.array([(x + (far + more) * math.cos(at), up + (far + more) * math.sin(at)) for x, up, far, a, b in BEAR
                     for at in np.radians(np.arange(a, b, 57.3 / far))])


def in_room(img, high, about=tuple(Spot(*at) for at in INDOORS), wide=36, middle=False):
    """Where you are in the room with the elevators for Christmas Endless, by the orange line round the bear. None if it can't see that. high: that
    high the camera is above the floor. about: you are no further from one of these places than SLIPS, and the camera looks at most so `wide` beside that.
    middle: it only goes by the part of the picture where one of the game's own pages would be."""
    h, w = img.shape[:2]
    (y0, y1), (x0, x1) = ((b.start, b.stop) if middle else (0, end) for b, end in zip(_page(h, w), (h, w)))
    line = cv2.inRange(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), *ORANGE)
    if not line.any():
        return None
    away, lens = cv2.distanceTransform(255 - line, cv2.DIST_L2, 3), h / 2 / HALF_HIGH

    def lies(spots, near, more=0.0):
        """How much of the line is there for each of these (x, z, turn), and how much of it is in sight. A dot of it may be `near` studs off."""
        x, z, turn = (part[:, None] for part in np.float64(spots).T)
        sin, cos, line = np.sin(np.radians(turn)), np.cos(np.radians(turn)), _line(more)
        right, ahead, up = line[:, 0] - x, BEAR_Z - z, line[:, 1] - high
        right, ahead = right * cos - ahead * sin, right * sin + ahead * cos + BEHIND
        deep = np.maximum(ahead * NEARER - up * LOWER, 0.1)
        i, j = h / 2 - lens * (up * NEARER + ahead * LOWER) / deep, w / 2 + lens * right / deep
        can = (deep > 2) & (i >= y0) & (j >= x0) & (i < y1) & (j < x1)
        off = away[np.clip(i, 0, h - 1).astype(int), np.clip(j, 0, w - 1).astype(int)] * deep / lens
        many = can.sum(1)
        return np.where(many >= FITS[2], (np.clip(1 - off / near, 0, 1) * can).sum(1) / np.maximum(many, 1), 0)

    best = [(spot.x, spot.z, spot.turn) for spot in about]
    for far, step, wide, by, near in (SLIPS, 2.5, wide, 3, 2.5), (2, 0.8, 3, 1, 1), (0.8, 0.3, 1, 0.5, 0.5):              # ever finer
        steps, turns = np.arange(-far, far + 0.01, step), np.arange(-wide, wide + 0.01, by)
        spots = [(x + a, z + b, turn + c) for x, z, turn in best for a in steps for b in steps for c in turns]
        best = [spots[lies(spots, near).argmax()]]
    much = lies(best, 0.6)[0]
    return Spot(*map(float, best[0])) if much >= FITS[0] and much - max(lies(best, 0.6, more)[0] for more in (-1.5, 1.5)) >= FITS[1] else None


def _red_buttons(img, columns, rows, high, wide):
    """The buttons in that part of the picture that are red in a red frame, and black inside, with what is red in each: those that are so high, as a
    share of the picture, and so many times as wide. What is behind them can be red as well, so it goes by the black."""
    h, w = img.shape[:2]
    left, top = round(columns[0] * w), round(rows[0] * h)
    part = img[top:round(rows[1] * h), left:round(columns[1] * w)]
    b, g, r = cv2.split(part)
    other = cv2.max(b, g)
    red, black = (r > 150) & (cv2.subtract(r, other) > 110), cv2.max(other, r) < 90
    if not red.any():
        return
    many, _, stats, _ = cv2.connectedComponentsWithStats(black.astype(np.uint8), connectivity=4)
    for x, y, across, down, _ in stats[1:]:
        if not (high[0] < down / h < high[1] and wide[0] < across / down < wide[1]):
            continue
        edge = max(2, round(0.12 * down))
        (x0, y0), (x1, y1) = (x - edge, y - edge), (x + across + edge, y + down + edge)
        if x0 < 0 or y0 < 0 or x1 > part.shape[1] or y1 > part.shape[0]:
            continue
        sides = (red[y0:y, x:x + across], 0), (red[y1 - edge:y1, x:x + across], 0), (red[y:y + down, x0:x], 1), (red[y:y + down, x1 - edge:x1], 1)
        inside = slice(y, y + down), slice(x, x + across)
        if min(side.any(axis=way).mean() for side, way in sides) > 0.9 and 0.03 < red[inside].mean() < 0.4 and black[inside].mean() > 0.5:
            yield Hit(left + int(x0), top + int(y0), int(x1 - x0), int(y1 - y0), 1.0, 1.0), red[inside]


def leave_button(img):
    """The button EXIT that is there as long as an elevator counts you, above the units' bar: in the middle, or right of it with START beside it."""
    for button, _ in _red_buttons(img, (0.4, 0.7), (0.58, 0.88), (0.028, 0.11), (2.4, 4.2)):
        aside = button.x + button.w / 2 - img.shape[1] / 2
        if abs(aside) < 0.04 * img.shape[1] or 0.5 < aside / button.w < 0.75:
            return button
    return None


def close_button(img):
    """The X that closes a window of the game which is open in front of the lobby. There is one that tells what is new: that opens by itself when you
    come in for the first time after an update, and all behind it is blurred."""
    for button, red in _red_buttons(img, (0.5, 0.97), (0.02, 0.6), (0.03, 0.12), (0.85, 1.18)):
        x, y, wide, high = cv2.boundingRect(red.astype(np.uint8))
        if not (0.8 < wide / high < 1.25 and 0.3 < wide / red.shape[1] < 0.75):
            continue
        cross = cv2.resize(red[y:y + high, x:x + wide].astype(np.uint8) * 255, (5, 5), interpolation=cv2.INTER_AREA)
        if cross[CROSS].min() > 70 and cross[~CROSS].mean() < 90:
            return button
    return None


# ---- the way
class Way:
    """Takes you to an elevator of that kind. `see` is for every picture, and `step` for the moments when it has the hands."""

    def __init__(self, kind, say, now, touch=False):
        self.kind, self.say, self.touch = kind, say, touch
        self.late, self.lags = 0.0, deque(maxlen=12)    # so many seconds a walk begins late: as it usually was the last few times. lates: and all of
        self.lates = []                                 # them, for the log
        self.knows_not = False                          # it doesn't know where you are, so it needs you
        self.failed = None
        self.steps, self.diary = 0, []                  # what it did and saw, for a report
        self._anew(now)

    def _anew(self, now):
        """It has to find out where you are."""
        self.began = now
        self.spot = self.high = None                    # where you are, and how high the camera is there above the squares
        self.first, self.look_at = None, now            # where you stood at the first look, and since when. And when it has the next one
        self.todo, self.from_ = [], None                # where it still has to go, and the place it went on from
        self.before, self.went, self.wide = None, 0.0, 18.0             # where you were before the last step, and how far that was,
        self.walks = None                               # and (how many degrees beside where the camera looked, how far)
        self.asked = None                               # the turn before the last look, and whether that was one to find out how far it goes
        self.saw, self.same = None, 0                   # some dots of the picture before the last step, and how often it still looked like that
        self.next_at = 0.0
        self.turns = self.stuck = self.lost = self.tries = 0
        self.blind, self.unseen = 0.0, 0                # so far it has gone since it saw the floor, and so often it has looked for that since then
        self.stood = None                               # what it looked like here when you took the hands
        self.in_at = self.inside = self.seen_at = None  # since when it should be in the elevator, since when that counts you, and when it did last
        self.side = None                                # at which of the two spots in the snow it has come out, or that it is in the room behind that
        self.out_at, self.looks = None, 0               # since when it should be there, and how often it turned the camera to see where
        self.trail, self.unsure = [], False             # where it should have been there since it last saw that, and whether it can be anywhere on that
        self.deep = self.short = False                  # whether it has gone as far into the elevator as it goes, and may not have got as far as that
        self.refused = 0                                # so often the door to it didn't let it through
        self.window, self.closed = None, 0              # since when a window of the game has been open in front of all that, and how often it closed one

    def story(self):
        diary = _in_short(self.diary)
        cut = len(diary) - sum(TOLD)                    # how it began, and what it did last
        what = diary if cut <= 0 else [*diary[:TOLD[0]], f"({cut} more)", *diary[-TOLD[1]:]]
        return [f"the way to the elevator for {NAMES[self.kind]}: {self.failed or self.state()}. " + "; ".join(what)]

    def state(self):
        if self.failed or self.knows_not:
            return "In the lobby"
        if self.inside is not None:
            return "In the elevator"
        return "Looking around" if self.spot is None else "Waits for the elevator" if self.tries else "Going to an elevator"

    def _fails(self, why):
        self.failed = why
        self.say("the last steps to the elevator: " + "; ".join(_in_short(self.diary)[-LATELY:]))
        self.say(f"it couldn't get into an elevator: {why}. Walk into one yourself")

    # ---- without the hands
    def see(self, img, now):
        if self.failed:
            return
        self.window = (self.window or now) if self.inside is None and close_button(img) else None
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
        if now < self.look_at or self.window is not None:
            return
        found, side = come_in(img), None
        if not found and self.kind in LIFTS and (there := self._behind(img, USUAL - STEP)):                # you have gone through the door yourself
            side, found = there[0], (there[1], USUAL)
        if not found:
            self.first = None
        elif self.first is None or math.dist((found[0].x, found[0].z), self.first[0]) > (1.2 if side else 0.4):
            self.first = (found[0].x, found[0].z), now
        elif now - self.first[1] >= STILL_S:
            (self.spot, self.high), self.side, self.knows_not = found, side, False
            self.todo, self.from_, self.trail = list(self._way()), (self.spot.x, self.spot.z), [self.spot]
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
        if self.side is None:
            return WAYS[self.kind]
        way = LIFTS[self.kind][self.side]
        return (*way[:2], *EARLY[self.side], way[-1]) if self.touch and self._to_a_door() else way

    def turns_to(self, kind):
        """You have chosen another elevator, and it is on its way. In the lobby it goes back as far as both ways are the same, and on from there. Gives
        whether that can be done from where it is."""
        old, new = WAYS[self.kind], WAYS[kind]
        been = old[:len(old) - len(self.todo)]
        if self.side or self.failed or self.refused or self.in_at or self.out_at or [*old[len(been):]] != self.todo:
            return False
        if old != new:
            same = next((i for i, (a, b) in enumerate(zip(been, new)) if a != b), len(been))
            self.todo, self.from_ = [*been[max(same - 1, 0):][::-1], *new[same:]], (self.spot.x, self.spot.z)
        self.kind = kind
        self.say(f"goes to the elevator for {NAMES[kind]} instead")
        return True

    def _to_a_door(self):
        """Whether the way ends behind a door here, and not in an elevator."""
        return self.kind in LIFTS and (self.side is None or self.side != ROOM and ROOM in LIFTS[self.kind])

    def _to_look(self):
        """Which way the camera looks behind these doors."""
        inside = self.side == ROOM
        return ASKEW[inside] if self.touch and ROOM in LIFTS[self.kind] else -LOOKS if inside else LOOKS

    def _behind(self, img, high):
        """(at which of the two spots in the snow, or in the room behind that, where you are there)."""
        snow = on_snow(img, high) if self.side is None else None
        spot = in_room(img, high) if not snow and ROOM in LIFTS[self.kind] else None
        return (ROOM, spot) if spot else snow

    def _comes_out(self, img, now):
        """It has gone through a door. Now it has to find out where it has come out: in the snow that is one of two spots."""
        if now < self.look_at:
            return
        self.look_at = now + 0.5
        if found := self._behind(img, self.high - STEP):
            self._is_out(*found)

    def _is_out(self, side, spot):
        self.side, self.spot, self.out_at, self.asked, self.went, self.blind, self.turns = side, spot, None, None, 0.0, 0.0, 0
        self.trail, self.looks, self.refused, self.unsure, self.stuck = [spot], 0, 0, False, 0
        self.todo, self.from_ = list(self._way()), (spot.x, spot.z)
        self.diary.append(f"comes out in the {side} at {spot.x:.1f} {spot.z:.1f} {spot.turn:.0f}")

    def wants(self, now):
        """Whether it wants the hands now."""
        if self.failed or self.inside is not None or now < self.next_at:
            return False
        if self.window is not None:
            return self.spot is not None or now - self.window >= YOURS_S
        return self.spot is not None and (self.in_at is None or now - self.in_at >= COUNTS_S)

    # ---- with them
    def step(self, hands, img, now):
        """A look at the floor, then a turn or some steps. hands: see inputs.Hands. img: a picture from after the last step."""
        button = close_button(img)
        if self.spot is None or button and not (hands.eight and self.side == ROOM and CLOSES - 1 <= self.closed < CLOSES + 3):
            return self._shuts(hands, button, now)
        stood, self.stood = self.stood, None
        if stood is not None and camera.Change(camera.small(stood), camera.small(img)).angle != 0:
            self.diary.append("you have walked")
            self.say("you have walked on yourself meanwhile, so it has to find out anew where you stand in the lobby")
            return self._anew(now)
        self.closed, dots = self.closed + 1 if button else 0, img[::16, ::16].copy()
        self.same = self.same + 1 if self.went and self.saw is not None and np.array_equal(dots, self.saw) and not button else 0
        if 0 < self.same < AGAIN:
            self.next_at = now + LOOKS_S                # the game stands still, so this picture is from before the step
            return
        self.saw = dots
        if button:                                      # Santa's shop, which is open as long as you stand near it. Its X hasn't helped twice, so with keys it
            #                                             walks on. A finger would swipe on what is sold there
            self.blind, self.went = self.blind + self.went, 0.0
        elif self.out_at is not None:
            self._not_out(hands, img, now)
        elif self.in_at is not None:
            self._not_in(hands, img, now)
        elif self.asked is not None or self.went or not hands.eight:                 # a finger never does anything without a look
            (self._finds if self.side else self._corrects)(hands, img, now)
        if self.failed or self.next_at > now:
            return
        what, angle, far, last = self._next(hands)
        self.steps += 1
        if self.steps > STEPS:
            self._fails("it takes too long")
        if self.failed:
            return
        self.diary.append(f"{what} {angle:.0f}" + (f" for {far:.1f}" if far else ""))
        self.before, self.went, self.wide = self.spot, 0.0, 18.0
        self.walks = (angle, far) if what == "walk" else (-angle, 2 * BACK) if self.short else None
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
        self.turns, self.asked, self.wide = 0, None, 6.0
        if abs(angle) > AHEAD and not hands.eight:
            hands.key("SIGN")
        try:
            hands.walk(angle, far / SPEED + self.late)
        finally:                                        # you can stop it in the middle
            self.went = max(0.0, hands.walked - self.late) * SPEED
            self.spot = self.spot.ahead(self.went, angle)
            self.trail.append(self.spot)
        self.next_at = now + hands.walked + REST_S
        if last and self.went > 0.9 * far:
            if self.lates and layout.now.touch:              # that differs from phone to phone
                began = sorted(self.lates)
                self.say(f"there after {self.steps} steps, which began {began[0]:.2f} to {began[-1]:.2f} s late, mostly {began[len(began) // 2]:.2f}")
                self.lates = []
            if not self._to_a_door():
                self.in_at = now + hands.walked
            else:
                self.out_at, self.looks = now + hands.walked, 0
                self.next_at = self.out_at + OUT_S

    def _turns(self, hands, angle, about=1.0):
        """about: how many times as far that goes, as long as nobody knows."""
        try:
            hands.turn(angle)
        finally:                                        # you can stop it in the middle
            self.spot = dataclasses.replace(self.spot, turn=self.spot.turn + about * hands.turned)

    def _shuts(self, hands, button, now):
        """A window of the game is open in front of all that, mostly the one that tells what is new."""
        if button is None:
            return
        self.closed += 1
        if self.closed > CLOSES:
            return self._fails("it can't close the window that is open in the game")
        self.diary.append("closes a window")
        hands.click(*button.center)
        self.next_at, self.window = now + LOOKS_S, None
        self.began = now if self.spot is None else self.began

    def _next(self, hands):
        """("turn", how many degrees, 0) or ("walk", how many degrees beside where the camera looks, how far), and whether that takes it in."""
        where = 0 if not self.side else 2 if self.side == ROOM else 1
        while len(self.todo) > 1:
            (x, z), leg = self.todo[0], math.dist(self.todo[0], self.from_)
            ahead = ((x - self.spot.x) * (x - self.from_[0]) + (z - self.spot.z) * (z - self.from_[1])) / max(leg, 1e-6)
            if ahead > SHORT[where] and math.dist((x, z), (self.spot.x, self.spot.z)) > ASIDE[where]:
                break
            self.from_ = self.todo.pop(0)
        far, angle = self.spot.way_to(*self.todo[0])
        turn, walk = angle, angle
        if self.side:                                   # there the camera goes on looking ahead, at the planks, and it walks to the side
            off, walk = _within(self.spot.turn - self._to_look()), 45 * round(angle / 45) if hands.eight else angle
            if abs(off + angle - walk) > (LESS if self.touch and ROOM in LIFTS[self.kind] else ROUGH):    # that way the camera would look too far beside them
                walk = 45 * round((angle + off) / 45) if hands.eight else angle + off
            turn = angle - walk
        fine = WORST * (self.turns // 2) if self.turns >= 2 else FINE if hands.eight else OFF
        if abs(turn) > max(fine, math.degrees(math.atan2(BY[bool(self.side)], far))):
            if self.turns >= 5:
                self._fails("the camera doesn't turn as it should")
            return "turn", turn, 0.0, False
        ends = len(self.todo) == 1
        if self.side:
            return "walk", walk, far if ends else far / math.ceil(far / MOST), ends
        left = far - LAST[self.kind] if ends else far
        if ends and (left < 1 or self.deep):
            return "walk", angle, float(far), True
        across = abs((self.spot.turn + angle) % 90 - 45) < 15
        more = UNEVEN * SPEED * max(0.0, self.late - min(self.lags, default=self.late))    # so much further it can get
        return "walk", angle, float(left / math.ceil(left / min(STEPPING[across], max(SHORTEST, REACH[across] - more)))), False

    def _sees_none(self, hands, now, what):
        """There is nothing to go by. Keys do no harm then, so with them it goes on for a while. A finger waits: one of the game's own pages could be
        in front, and even a short swipe on a button presses that."""
        self.blind, self.unseen = self.blind + self.went * hands.eight, self.unseen + 1
        if self.blind > BLIND if hands.eight else self.unseen > LOOKS_FOR:
            self._fails(f"it can't see {what} any more")
        elif not hands.eight:
            self.next_at = now + 1

    def _heights(self):
        """How high the camera can be above the squares about there. A wall behind you makes it lower as well, so it matters which of them that is."""
        far, (x, z) = math.hypot(self.spot.x, self.spot.z), (abs(self.spot.x), abs(self.spot.z))
        on, beside = (far < PLATE[0] + more or x < PLATE[1] + more and z < PLATE[2] + more for more in (-EDGE, EDGE))
        return (self.high,) if on else (self.high, self.high - STEP) if beside else (self.high - STEP,)

    def _corrects(self, hands, img, now):
        """Where it is now, by what it sees."""
        way = self.walks and (self.walks[0], self.walks[1] + self.blind)
        least = SEES if hands.eight else 0.6 * SEES     # on a tablet there is less of it in front of the first door, and a finger can't go on without a look
        for wide in (self.wide, 18.0)[self.wide == 18.0:]:
            read = _reads(img, self.spot, self._heights(), wide, way, least)
            if read and read[1] <= 1:
                break
        clear = read and (hands.eight or _reads(_middle(img), read[0], self._heights(), 4.0, None, SOME) or _carpeted(img, read[0], self.high))
        self.diary.append("sees no floor" if not read else f"at {read[0].x:.1f} {read[0].z:.1f} {read[0].turn:.0f}, {read[1]:.1f} off" if clear else
                          "nothing in the middle")      # a page of the game is in front, and there is only floor beside that
        if not clear:
            self._sees_none(hands, now, "the floor")
            if not (read or hands.eight) and self.unseen > 1 and self._to_a_door() and math.dist((self.spot.x, self.spot.z), AT_DOOR) < BY_DOOR:
                self.diary.append("may be through the door already")
                self.out_at, self.looks, self.unseen, self.next_at = now, 0, 0, now + OUT_S
            return
        spot, off = read
        if off > 1:
            self.lost += 1
            self.next_at = now + LOOKS_S
            if self.lost >= AGAIN:
                self._fails("it isn't where it should be")
            return
        if self.asked:
            hands.went(_within(spot.turn - self.before.turn))
        elif self.went > 1 and not self.blind:          # it begins to walk a little later than it should, or earlier
            far, beside = self.spot.way_to(spot.x, spot.z)
            short = -far * math.cos(math.radians(beside - self.walks[0]))
            if short < self.went - 0.5:
                self.stuck = 0
                self.lags.append(self.late + short / SPEED)
                self.lates.append(self.lags[-1])
            else:
                self.stuck += 1
                if self.stuck == AGAIN:                 # the game has become slower, so what it knew about that says nothing any more
                    self.lags.clear()
            usual = sorted(self.lags)[(len(self.lags) - 1) // 2] if self.lags else LATE
            self.late = min(usual, self.late + LATER, LATE)
        self.spot, self.blind, self.unseen, self.lost, self.short = spot, 0.0, 0, 0, False
        if self.stuck >= STANDS:
            self._fails("something is in the way")

    def _finds(self, hands, img, now):
        """The same in the snow, by the planks, and in the room by the bear. When a step was cut short, it is somewhere on the way there."""
        about = [Spot(*self._way()[0], self.spot.turn)] if self.unsure else []
        for one, other in zip(self.trail[:1] + self.trail, self.trail):
            many = max(1, math.ceil(math.dist((one.x, one.z), (other.x, other.z)) / (1.7 * SLIPS)))
            about += [Spot(one.x + i * (other.x - one.x) / many, one.z + i * (other.z - one.z) / many, self.spot.turn) for i in range(1, many + 1)]
        if self.refused:                                # it may not have got as far as that door. Then it has gone back further than it thinks
            about += [Spot(self.trail[0].x + i, self.trail[0].z, self.spot.turn) for i in np.arange(1, 4) * 1.7 * SLIPS]
        wide = max(8, round(self.wide))
        if self.side == ROOM:
            found = in_room(img, self.high - STEP, about, wide, not hands.eight)
        else:
            found = (on_snow(img if hands.eight else _middle(img), self.high - STEP, self.side, about, wide, not hands.eight) or (0, None))[1]
        self.diary.append(f"at {found.x:.1f} {found.z:.1f} {found.turn:.0f}" if found else f"sees no {'bear' if self.side == ROOM else 'planks'}")
        if not found:
            if self.refused and self.side != ROOM and (found := in_room(img, self.high - STEP, [Spot(*at) for at in STRAYED], middle=not hands.eight)):
                return self._is_out(ROOM, found)        # the second door has let it through after all
            if not hands.eight and not self.unsure:
                return self._sees_none(hands, now, "the bear" if self.side == ROOM else "the planks in the snow")
            self.blind, self.went = self.blind + self.went, 0.0
            if self.unsure or self.blind > BLIND:
                self._looks_for_them(hands, now)
            elif self.refused and self.spot.x > self.todo[0][0] - ASIDE[1]:                # it goes further back until it sees them
                self.todo[0] = self.spot.x + ASIDE[1] + LOOKS, self.todo[0][1]
            return
        if self.blind and not self.unsure:              # it can be on another part of the way than it thought
            self.todo, self.from_ = self._left(found)
        self.spot, self.trail, self.blind, self.unseen, self.looks = found, [found], 0.0, 0, 0
        if self.unsure:
            self.unsure, self.stuck, self.from_, (out, end) = False, 0, (self.spot.x, self.spot.z), self._way()[-2:]
            self.todo = [out, end] if math.dist(end, self.from_) < HOUSE else [end]            # out, and then in again
            return
        self.stuck = self.stuck + 1 if self.went > 6 and math.dist((self.spot.x, self.spot.z), (self.before.x, self.before.z)) < self.went / 3 else 0
        if self.stuck >= STANDS:
            self._fails("something is in the way")

    def _left(self, spot):
        """What is left of the way from there, and the place where that part of it began."""
        way = [(0.0, 0.0), *self._way()]

        def beside(i):
            (x0, z0), (x1, z1) = way[i], way[i + 1]
            along = ((spot.x - x0) * (x1 - x0) + (spot.z - z0) * (z1 - z0)) / math.dist(way[i], way[i + 1]) ** 2
            along = min(1.0, max(0.0, along))
            return math.dist((spot.x, spot.z), (x0 + along * (x1 - x0), z0 + along * (z1 - z0)))
        i = min(reversed(range(len(way) - 1)), key=beside)
        return way[i + 1:], way[i]

    def _looks_for_them(self, hands, now):
        """It has to know where it is, and sees no planks or no bear. So it looks there where that should be, and then all around."""
        self.looks += 1
        if self.looks > ROUND:
            return self._fails(f"it can't see the {'bear' if self.side == ROOM else 'planks in the snow'} any more")
        self._looks(hands, self.spot.way_to(*MIDST[self.side])[1] if self.looks == 1 else 45.0, now)

    def _looks(self, hands, angle, now):
        self.diary.append(f"looks round {angle:.0f}")
        self._turns(hands, angle)
        self.asked, self.wide = (angle, 0.0), 18.0
        self.look_at = self.next_at = now + abs(angle) / 120 + REST_S

    def _not_out(self, hands, img, now):
        """It still doesn't see any planks, or the bear. Either the door hasn't let it through, or the camera looks the other way there."""
        if self.side:
            return self._not_through(img, now)
        far, way = Spot(self.before.x, self.before.z, self.spot.turn).way_to(*AT_DOOR)
        read = _reads(img, Spot(*AT_DOOR, self.spot.turn), (self.high - STEP,), way=(way, far))           # at the door, or not as far as that
        spot = read[0] if read and read[1] <= 1 else None
        if spot and now - self.out_at < THROUGH_S:
            self.next_at = now + 1
        elif spot:
            self.refused += 1
            self.diary.append("still in front of the door")
            if self.refused >= SHUT:
                return self._fails("the door to the elevators for Christmas doesn't let it through")
            self.spot, self.out_at, self.asked, self.went = spot, None, None, 0.0
            self.todo, self.from_ = list(self._way()[-min(self.refused, 2):]), (spot.x, spot.z)    # after the first time it goes back a little before
        else:
            self.looks += 1
            if self.looks > ROUND:
                return self._fails("it can't tell where it has come out in the snow")
            self._looks(hands, _within(self._to_look() - self.spot.turn) if self.looks == 1 else 45.0, now)     # it should still look the same way as before
            self.next_at += SEEN_S

    def _not_through(self, img, now):
        """And it is the second door. From the steps in front of that it can't see where it is. It may not have got as far as the door, so it walks on.
        And every other time it goes down again until it sees where it is, and up once more."""
        if now - self.out_at < THROUGH_S or img.mean() < DARK and now - self.out_at < 5 * THROUGH_S:
            self.next_at = now + 1
            return
        self.refused += 1
        self.diary.append("still in front of the second door")
        if self.refused > SHUT:
            return self._fails("the door to the elevators for Christmas Endless doesn't let it through")
        self.out_at = self.asked = None
        foot, door = self._way()[-2:]
        self.todo, at = ([door], foot) if self.refused % 2 else ([foot, door], (AT_SECOND, door[1]))
        self.spot, self.from_, self.went, self.blind = Spot(*at, self.spot.turn), at, 0.0, 0.0
        self.trail = [*self.trail[:1], self.spot]

    def _not_in(self, hands, img, now):
        """It has walked in, and the elevator doesn't count you. When the floor can be seen, that is away and its door is shut. Else somebody
        else is in there, or it got stuck on the way."""
        self.tries, self.in_at, self.steps = self.tries + 1, None, 0
        self.diary.append("not taken")
        if self.tries > (CROWD if self.side else TRIES):
            return self._fails("no elevator has taken it")
        if self.side:
            self.unsure = True
            return self._finds(hands, img, now)
        out, (x, z) = self._way()[-2:]
        read = _reads(img, Spot(x, FRONT[self.kind], self.spot.turn), (self.high - STEP,))
        self.went, self.asked, self.blind, self.from_, self.todo = 0.0, None, 0.0, (self.spot.x, self.spot.z), [(x, z)]
        if read and abs(_within(read[0].turn)) < 12:
            self.spot, self.deep, self.next_at = read[0], False, now + WAITS_S
        elif not self.deep:                             # it may have come no further than the door. The wall at the back stops it
            self.spot, self.todo, self.deep = dataclasses.replace(self.spot, z=float(FRONT[self.kind])), [(x, z + BACK)], True
        else:
            self.todo, self.deep, self.short = [out, (x, z)], False, True  # out, and then in again

