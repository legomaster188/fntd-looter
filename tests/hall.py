"""A lobby to walk in, for the tests. It is drawn from what was measured on pictures of the real one: where the squares of its floor are, the
round carpet on which everybody comes in, the tables beside it, the arch with the elevators behind it, and the passage to the one for Endless.
Places are as in looter/lobby.py: in studs from the middle of that carpet, x to the right and z ahead of you when you come in, and turns are
in degrees to the right of that.

At Christmas a door in there leads to another place, with snow on the ground and a big tree in the middle. That one is drawn from what was measured
on pictures of it as well: the planks on the ground, and where you come out and the elevators are."""
import functools
import math
from pathlib import Path

import cv2
import numpy as np

HALF = math.tan(math.radians(35))                       # 70 degrees from top to bottom
DOWN, BACK, HEAD, STEP = 15.0, 12.5, 4.455, 0.4         # how the camera stands behind you, how high your head is, and the platform with the carpet
SPEED = 24.0                                            # so many studs you walk in a second, at 60 pictures a second. With only a few it is about 16
SPOTS = [(-2.2, 3.4), (-1.3, 3.3), (1.3, 2.5), (2.7, 3.6), (-2.9, -1.7), (-2.5, -2.8), (-1.5, -5.4), (-4.2, -3.3), (4.7, -2.8), (-5.0, -6.2)]   # where ten real ones came in
WHITE, NAVY, PURPLE, WOOD, GREY = (228, 220, 212), (86, 50, 29), (112, 28, 62), (38, 47, 74), (112, 100, 92)
YELLOW, BLUE, RED, INSIDE, EARTH = (36, 200, 232), (120, 76, 34), (40, 34, 196), (22, 20, 20), (18, 30, 48)
DOORS = {"night": (97.4, 5.2, 14.9), "endless": (164.1, 105.1, 114.8)}          # x, where its front begins, and its middle
WIDE, DEEP, PLACE = 9.0, 19.5, 8.0                      # a door, the room behind it, and how near to the middle it counts you
STALL = (48, 17.4), (55, 32.4), (40, 39.4), (33, 24.4)  # who comes in between these is asked what they want to buy
X0, Z0, X1, Z1, FINE = -60, -62, 200, 142, 10           # what is drawn of the floor, and how fine

GATE = 59.8, -40.8, 150.0, 6.2                          # the door to the snow: its middle, which way you go in there, and how wide it is
SNOW, PLANK, GLOW, GREEN = (196, 216, 231), (70, 88, 124), (205, 190, 200), (60, 110, 50)
# from here on places are in studs from the middle of the tree. You come out at one of two, both times behind the same three planks
COMES_OUT = {"north": (3.3, 50.1), "south": (-3.3, -42.0)}
STEPS = [(-0.95, -0.8, 6.6), (-0.7, 4.1, 20.2), (-1.0, 9.2, 9.6)]                              # x, z and how many degrees they are turned
ROUND = [(-8.3, 18.3, 101.3), (-11.4, 17.7, 76.5), (-3.9, 17.6, 86.9), (0.5, 16.7, 100.5), (5.6, 16.2, 90.6), (11.2, 16.8, 105.3), (15.7, 19.2, 136),
         (18, 24.1, 121.7), (24, 25.2, 137), (25.5, 29.4, 157), (25.6, 35.6, 8), (-16.4, 21.3, 50.7), (-20.1, 23.6, 60), (-22.3, 27.8, 46.5),
         (-26, 30.5, 48), (-29.5, 33.4, 32), (-29, 38.1, 176)]                                 # those round the tree, from the one in the south
LIFTS = [("christmas", -30.7, 55.0), ("christmas", 31.5, -47.0), ("four", -31.5, -47.0), ("four", 30.7, 55.0)]     # one of them is for four players
YARD, REACH = (-75, -100, 75, 110), 6.0                 # what is drawn of the ground there, and how near to its middle an elevator counts you


def _box(x0, z0, x1, z1, high, colour):
    return [(x0, z0, x1, z0, high, colour), (x1, z0, x1, z1, high, colour), (x1, z1, x0, z1, high, colour), (x0, z1, x0, z0, high, colour)]


def _room(x, front, _):
    a, b, end = x - WIDE / 2, x + WIDE / 2, front + DEEP
    return [(a, front, a, end, 14, INSIDE), (a, end, b, end, 14, INSIDE), (b, end, b, front, 14, INSIDE)]


def _gate(*parts):
    """What is at the door to the snow: (so far to the right of its middle, and to where) as walls."""
    x, z, turn, _ = GATE
    dx, dz = math.cos(math.radians(turn)), -math.sin(math.radians(turn))
    return [(x + a * dx, z + a * dz, x + b * dx, z + b * dz, high, colour) for a, b, high, colour in parts]


def _walls(doors):
    (x, front, _), (far, there, _), w = doors["night"], doors["endless"], WIDE / 2
    return [*_gate((-10, -GATE[3] / 2, 16, RED), (GATE[3] / 2, 10, 16, RED)),
            *_box(70.7, -0.8, 82, 4, 14, YELLOW), *_box(70.7, -30, 82, -25, 14, YELLOW),                                  # the arch
            (77, 2, 77, 13, 20, GREY), *_box(67.9, 12.9, 77, 26, 20, GREY),
            (77, -27.7, 77, -58, 20, GREY), (79, front, x - w, front, 20, GREY), (x + w, front, 151.4, front, 20, GREY),
            (151.4, front, 151.4, -30.6, 20, GREY), (151.4, -30.6, 79, -30.6, 20, GREY),                                  # behind it
            (76, 26, 76, 69, 20, GREY), *_box(69.8, 69, 87.3, 78.4, 20, GREY), (87.3, 69, 92, 69, 20, GREY), (92, 69, 92, 50, 20, GREY),
            (92, 50, 141, 50, 20, GREY), (141, 50, 141, 73.5, 20, GREY), *_box(136.8, 70.1, 148, 75.2, 14, YELLOW),       # the way to Endless
            *_box(136.8, 98.9, 148, 104, 14, YELLOW), (147, 69.1, 181, 69.1, 20, GREY), (181, 69.1, 181, there, 20, GREY),
            (181, there, far + w, there, 20, GREY), (far - w, there, 147, there, 20, GREY), (141, 102.4, 141, 125, 20, GREY),
            (141, 125, 62, 125, 20, GREY), (62, 125, 62, 103, 20, GREY), *_box(98.9, 97.7, 104.8, 103.6, 20, GREY),
            *_box(52, 95.5, 76.3, 103, 20, GREY), (53, 95.5, 53, 50, 20, GREY), *_box(46, 46.6, 57.6, 50, 20, GREY), *_box(50, 29.5, 57.6, 47, 20, GREY),
            (50, 47, 25, 67.3, 20, GREY), (25, 67.3, -58, 67.3, 20, GREY), (-58, 67.3, -58, -58, 20, GREY), (-58, -58, 77, -58, 20, GREY),
            *_room(*doors["night"]), *_room(*doors["endless"]), *_box(38.5, 22.6, 47.6, 34, 4, BLUE),
            *(wall for a, b, c, d in ((11.2, 5, 18.7, 11.5), (5.1, 11.8, 12.7, 18.6), (11.9, -13, 18.3, -5.4), (4.7, -19.1, 11.2, -11.3)) for wall in     # the tables
              _box(a, b, c, d, 2.9, RED) + _box(-c - 0.5, b, -a - 0.5, d, 2.9, RED)),
            *_box(22.4, -58, 30.8, -21.7, 5.3, BLUE), *_box(38.9, -58, 47.3, -21.7, 5.3, BLUE), *_box(28.5, -58, 41.1, -15.1, 3.8, BLUE)]            # the stage


def _houses():
    """What stands in the snow."""
    out = [*_box(-7, -7, 7, 7, 28, GREEN), *_box(27, -30, 42, -14, 5, WOOD), *_box(-42, -30, -30, -16, 5, WOOD)]
    for _, x, z in LIFTS:                               # an arch, and a house behind it
        side = math.copysign(1, x)
        a, b = sorted((x + side * 7, x + side * 24))
        out += _box(a, z - 9, b, z + 9, 14, RED)
    for x, z, end in (-9, 84, 99), (17.5, 84, 99), (-17, -91, -76), (9, -91, -76):
        out += _box(x - 8, z, x + 8, end, 14, RED)
    for x, z in (-20, 65.5), (-20, 69.5), (28.5, 66), (28, 70), (2, 76), (5, 76):              # the posts of a fence
        out += _box(x - 0.3, z - 0.3, x + 0.3, z + 0.3, 4, INSIDE)
    return out


@functools.lru_cache
def _ground():
    """The ground there, from above."""
    x0, z0, x1, z1 = YARD
    img = np.empty(((z1 - z0) * FINE, (x1 - x0) * FINE, 3), np.uint8)
    img[:] = SNOW
    dot = lambda x, z: (round((x - x0) * FINE), round((z1 - z) * FINE))
    cv2.circle(img, dot(0, 0), 20 * FINE, GLOW, -1)
    for _, x, z in LIFTS:
        cv2.circle(img, dot(x - math.copysign(4.5, x), z + 2), 5 * FINE, (222, 226, 140), 6)

    def plank(x, z, angle, long=6.6, wide=1.15, colour=PLANK):
        box = cv2.boxPoints((dot(x, z), (long * FINE, wide * FINE), -angle))
        cv2.fillPoly(img, [np.round(16 * box).astype(np.int32)], colour, cv2.LINE_AA, 4)
    for x, z in COMES_OUT.values():
        for dx, dz, angle in STEPS:
            plank(x + dx, z + dz, angle)
    x, z = COMES_OUT["south"]
    for dx, dz, angle in ROUND:
        plank(x + dx, z + dz, angle)
    x, z = COMES_OUT["north"]
    for dx, dz, angle in (-12.2, 23.7, 16.2), (14.2, 24.0, -12.5):                             # in front of the houses for two and three
        for i in range(-1, 3):
            plank(x + dx, z + dz + 1.2 * i - 0.6, angle, 13.5, 1.0, tuple(c - 12 for c in PLANK))
    for _, x, z in LIFTS:
        for i in range(5):
            plank(x + (i - 0.7) * 2.6 * -math.copysign(1, x), z + 0.5, 83, 9, 1.8, tuple(c - 15 for c in PLANK))
    return img


@functools.lru_cache
def _floors(door):
    """The squares, and the platform with the carpet, from above. The second one has what isn't on it in black."""
    xs, zs = np.meshgrid(np.arange(X0, X1, 1 / FINE), np.arange(Z1, Z0, -1 / FINE))
    bright = np.sin(2 * np.pi * (xs + 3.27) / 5) * np.sin(2 * np.pi * (zs + 2.345) / 5) > 0
    below = np.where(bright[..., None], np.uint8(WHITE), np.uint8(NAVY))
    for x, front, _ in DOORS.values():                  # in the elevators it is just brown
        below[(np.abs(xs - x - door) < WIDE / 2) & (zs > front) & (zs < front + DEEP)] = EARTH
    drift = [(57.5, -26), (64, -24.5), (74, -27), (74, -46), (64, -36), (61, -31)]             # some snow has blown in
    cv2.fillPoly(below, [np.round([((x - X0) * FINE, (Z1 - z) * FINE) for x, z in drift]).astype(np.int32)], SNOW)
    away, (a, b) = np.hypot(xs, zs), (np.abs(xs), np.abs(zs))
    carpet = (away < 11.2) | (b < 4) & (a < 26.3) | (a < 4) & (zs > 0) & (zs < 26)
    plate = (away < 22.3) | (b < 5) & (a < 28)
    dots = cv2.resize(np.random.default_rng(3).integers(0, 255, (len(xs) // 4, xs.shape[1] // 4, 3), np.uint8), xs.shape[::-1], interpolation=cv2.INTER_NEAREST)
    many = cv2.resize(np.random.default_rng(4).random((len(xs) // 4, xs.shape[1] // 4)), xs.shape[::-1], interpolation=cv2.INTER_NEAREST) > 0.9
    above = np.where(carpet[..., None], np.where(many[..., None], dots, np.uint8(PURPLE)), np.uint8(WOOD))
    return below, np.where(plate[..., None], above, 0).astype(np.uint8), (plate * 255).astype(np.uint8)


@functools.lru_cache
def _swords():
    return cv2.imread(str(Path(__file__).resolve().parent / "screens" / "lobby_1.jpg"))[438:534, 1160:1260]


class Hall:
    """You in there, as a picture (`frame`), and what comes of walking and turning. `door`: so much further to the right than measured both
    elevators are. `taken`: until then somebody else is in the elevator, `away`: and until then it hasn't come back, with its door shut.
    `counts`: whether it ever takes you. `far`, `late`: a turn goes that many times as far, and a walk begins so many seconds late.
    `speed`: how many studs you walk in a second: a game that runs slowly makes less than usual. `side`: where you come out in the snow, after so many seconds (`slow`), and `keeps`: whether the camera still looks the same way then.
    `closed`: so often that door doesn't let you through. `news`: when the window opens that tells what is new, and `stays`: whether its X doesn't work.
    `follows`: the camera turns with you when you walk to the side, which is Roblox's own setting for touch: it is behind you like on a rope then,
    unless you have turned it in the last two seconds."""

    def __init__(self, x=0.0, z=0.0, turn=0.0, size=(1280, 720), tall=0.0, door=0.0, light=1.0, people=(), far=1.0, late=0.0, stones=(), swords=(0.943, 0.674),
                 side="north", slow=0.7, keeps=True, closed=0, news=math.inf, stays=False, speed=SPEED, follows=False):
        self.x, self.z, self.turn, self.size, self.tall, self.light = x, z, turn, size, tall, light
        self.doors = {kind: (at + door, *more) for kind, (at, *more) in DOORS.items()}
        self.walls, self.people, self.far, self.late, self.swords = _walls(self.doors) + list(stones), list(people), far, late, swords
        self.door, self.speed = door, speed
        self.now, self.taken, self.away, self.counts, self.seconds = 100.0, 0.0, 0.0, True, 8.0
        self.came = self.inside = None                  # since when you are in an elevator, and since when that counts you
        self.gone, self.way = None, [(x, z)]            # which elevator has taken you, and where you were after each walk
        self.snow, self.side, self.slow, self.keeps, self.closed, self.leaves = False, side, slow, keeps, closed, None
        self.asked = False                              # whether it was ever asked what it wants to buy
        self.news, self.stays, self.clicks = news, stays, []
        self.pitch, self.shown, self.follows, self.turned_at = DOWN, (None, None), follows, -100.0

    # ---- what happens
    def advance(self, seconds):
        self.now += seconds
        if self.leaves is not None and self.now >= self.leaves:
            self.comes_out()
        lifts, near = (LIFTS, REACH) if self.snow else ([(kind, x, z) for kind, (x, _, z) in self.doors.items()], PLACE)
        here = next((kind for kind, x, z in lifts if math.dist((x, z), (self.x, self.z)) < near), None)
        if here is None or not self.counts or self.now < max(self.taken, self.away):
            self.came = self.inside = None
        else:
            self.came = self.now if self.came is None else self.came
            self.inside = self.now if self.inside is None and self.now - self.came >= 0.3 else self.inside
            if self.inside is not None and self.now - self.inside >= self.seconds and here != "four":              # that one waits for the others
                self.gone = here

    def rotate(self, angle):
        self.turn, self.turned_at = (self.turn + self.far * angle) % 360, self.now

    def go(self, angle, seconds):
        """You walk so long, that many degrees beside where the camera looks. Along what is in the way you slide."""
        way, left, then = math.radians(self.turn + angle), self.speed * max(0.0, seconds - self.late), self.now
        while left > 0:
            if self.at_gate() and self.leaves is None:
                self.leaves = self.now + self.slow
                if not self.slow:
                    self.comes_out()
                    way = math.radians(self.turn + angle)
            step, look = min(0.25, left), math.radians(self.turn)
            behind = self.x - BACK * math.sin(look), self.z - BACK * math.cos(look)
            left, then = left - step, then + step / self.speed
            for dx, dz in (math.sin(way) * step, math.cos(way) * step), (math.sin(way) * step, 0), (0, math.cos(way) * step):
                if not self.blocked(self.x + dx, self.z + dz):
                    self.x, self.z = self.x + dx, self.z + dz
                    break
            more = (math.degrees(math.atan2(self.x - behind[0], self.z - behind[1])) - self.turn + 180) % 360 - 180
            if self.follows and then - self.turned_at > 2 and abs(more) > math.degrees(0.4) * step / self.speed:
                self.turn = (self.turn + more) % 360
                way = math.radians(self.turn + angle)
            self.asked |= not self.snow and cv2.pointPolygonTest(np.float32(STALL), (self.x, self.z), True) > -1
        self.way.append((round(self.x, 1), round(self.z, 1)))
        if self.closed and not self.snow and math.dist(GATE[:2], (self.x, self.z)) < 3:
            self.closed -= 1

    def click(self, x, y):
        self.clicks.append((x, y))
        (h, w), size = self.size[::-1], self.size[1] / 720
        if self.now >= self.news and not self.stays and math.dist((x, y), (w / 2 + 321 * size, h / 2 - 201 * size)) < 24 * size:
            self.news = math.inf

    def at_gate(self):
        if self.snow or self.closed:
            return False
        turn, dx, dz = math.radians(GATE[2]), self.x - GATE[0], self.z - GATE[1]
        return abs(dx * math.sin(turn) + dz * math.cos(turn)) < 1.5 and abs(dx * math.cos(turn) - dz * math.sin(turn)) < GATE[3] / 2

    def comes_out(self):
        self.snow, self.leaves, (self.x, self.z) = True, None, COMES_OUT[self.side]
        self.turn = self.turn if self.keeps else 0.0

    def shut(self):
        """The doors of the elevators, while those are away."""
        return [(x - WIDE / 2, front, x + WIDE / 2, front, 14, GREY) for x, front, _ in self.doors.values()] if self.now < self.away else []

    def around(self):
        """All the walls where you are now."""
        return _houses() if self.snow else self.walls + self.shut() + _gate((-GATE[3] / 2, GATE[3] / 2, 11, GREY if self.closed else INSIDE))

    def blocked(self, x, z):
        """Whether a wall is less than a stud from there."""
        for x0, z0, x1, z1, *_ in self.around() if self.snow or self.closed else self.around()[:-1]:
            wx, wz = x1 - x0, z1 - z0
            part = min(1, max(0, ((x - x0) * wx + (z - z0) * wz) / (wx * wx + wz * wz)))
            if math.dist((x, z), (x0 + part * wx, z0 + part * wz)) < 1:
                return True
        return False

    # ---- what it looks like
    def height(self):
        """How high the floor is where you stand."""
        return STEP if not self.snow and (math.hypot(self.x, self.z) < 22.3 or abs(self.z) < 5 and abs(self.x) < 28) else 0.0

    def camera(self):
        """(x, z, height) of it. What is between it and you brings it nearer."""
        a, back = math.radians(self.turn), BACK
        flat = math.cos(math.radians(self.pitch))
        dx, dz = -math.sin(a) * flat, -math.cos(a) * flat
        for x0, z0, x1, z1, high, _ in self.around():
            wx, wz = x1 - x0, z1 - z0
            cross = dx * wz - dz * wx
            if high > 9 and abs(cross) > 1e-9:
                far, part = ((x0 - self.x) * wz - (z0 - self.z) * wx) / cross, ((x0 - self.x) * dz - (z0 - self.z) * dx) / cross
                if 0 < far < back + 0.3 and 0 <= part <= 1:
                    back = max(0.5, far - 0.3)
        return self.x + back * dx, self.z + back * dz, self.height() + HEAD + self.tall + back * math.sin(math.radians(self.pitch))

    def frame(self):
        """The same picture as before as long as nothing in there has changed."""
        what = self.x, self.z, self.turn, self.light, self.inside is None, len(self.shut()), len(self.people), self.snow, self.closed, self.now >= self.news
        if what != self.shown[0]:
            self.shown = what, self._drawn()
        return self.shown[1]

    def _drawn(self):
        (w, h), (x, z, high) = self.size, self.camera()
        f, a, p = h / 2 / HALF, math.radians(self.turn), math.radians(self.pitch)
        sin, cos, down, flat = math.sin(a), math.cos(a), math.sin(p), math.cos(p)
        turn = np.array([[cos, 0, -sin], [-sin * down, -flat, -cos * down], [sin * flat, -down, cos * flat]])          # (x, up, z) to right, down, ahead
        lens = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]) @ turn
        out = np.full((2 * h, 2 * w, 3), 96, np.uint8)
        twice, (below, above, plate) = np.diag([2, 2, 1.0]), _floors(self.door)
        for floor, up, x0, z1 in [(_ground(), 0.0, YARD[0], YARD[3])] if self.snow else [(below, 0.0, X0, Z1), (above, STEP, X0, Z1)]:
            place = np.array([[1 / FINE, 0, x0], [0, 0, up], [0, -1 / FINE, z1]]) - np.outer([x, high, z], [0, 0, 1])   # a dot of the floor to where that is
            to = twice @ lens @ place
            seen = cv2.warpPerspective(floor, to, (2 * w, 2 * h), flags=cv2.INTER_LINEAR)
            mask = cv2.warpPerspective(plate if up else np.full(floor.shape[:2], 255, np.uint8), to, (2 * w, 2 * h), flags=cv2.INTER_NEAREST) > 0
            mask[:round(2 * (h / 2 - f * math.tan(p))) + 2] = False                    # above the horizon there is none
            out[mask] = seen[mask]
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_AREA)
        ahead = lambda one: math.hypot((one[0] + one[2]) / 2 - x, (one[1] + one[3]) / 2 - z)
        for x0, z0, x1, z1, top, colour in sorted(self._cut(self.around()), key=ahead, reverse=True):
            self._draw(out, turn, lens, (x, high, z), [(x0, 0, z0), (x1, 0, z1), (x1, top, z1), (x0, top, z0)], colour)
        for px, pz, colour in [*sorted(self.people, key=lambda one: -math.dist(one[:2], (x, z))), (self.x, self.z, (60, 70, 160))]:
            side, floor = (1.3 * cos, -1.3 * sin), self.height()
            self._draw(out, turn, lens, (x, high, z), [(px + s * side[0], floor + up, pz + s * side[1]) for s, up in ((-1, 0), (1, 0), (1, 5), (-1, 5))], colour)
        out = np.clip(out * self.light + np.random.default_rng(int(self.now * 100)).normal(0, 2.5, out.shape), 0, 255).astype(np.uint8)
        if self.now >= self.news:                       # all behind it is blurred
            out = cv2.resize(cv2.resize(out, (w // 40, h // 40), interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_CUBIC)
        self._buttons(out)
        return out

    def _cut(self, walls):
        """Long walls in pieces, so that the nearer ones can be drawn last."""
        for x0, z0, x1, z1, high, colour in walls:
            many = max(1, math.ceil(math.dist((x0, z0), (x1, z1)) / 6))
            for i in range(many):
                a, b = i / many, (i + 1) / many
                yield x0 + a * (x1 - x0), z0 + a * (z1 - z0), x0 + b * (x1 - x0), z0 + b * (z1 - z0), high, tuple(c * (0.9 + 0.2 * (i % 2)) for c in colour)

    @staticmethod
    def _draw(out, turn, lens, eye, corners, colour):
        points, near = [np.subtract(corner, eye) for corner in corners], 0.4
        inside = []                                     # only what is in front of the camera
        for one, other in zip(points, points[1:] + points[:1]):
            a, b = turn[2] @ one, turn[2] @ other
            if a > near:
                inside.append(one)
            if (a > near) != (b > near):
                inside.append(one + (near - a) / (b - a) * (other - one))
        if len(inside) >= 3:
            at = np.array(inside) @ lens.T
            at = np.clip(at[:, :2] / at[:, 2:], -30000, 30000)
            cv2.fillPoly(out, [np.round(16 * at).astype(np.int32)], colour, cv2.LINE_AA, 4)

    def _buttons(self, out):
        h, w = out.shape[:2]
        part = lambda x0, y0, x1, y1, colour: cv2.rectangle(out, (round(x0 * w), round(y0 * h)), (round(x1 * w), round(y1 * h)), colour, -1)
        part(0.31, 0.82, 0.69, 0.99, (12, 12, 12))
        for y in 0.34, 0.51, 0.67:
            part(0.012, y - 0.06, 0.09, y + 0.06, (45, 38, 34))
        size = h / 720
        if self.swords:
            button = cv2.resize(_swords(), None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_LINEAR)
            (bh, bw), left, top = button.shape[:2], round(self.swords[0] * w - 50 * size), round(self.swords[1] * h - 48 * size)
            out[top:top + bh, left:left + bw] = button[:h - top, :w - left]
        if self.now >= self.news:
            news(out)
        if self.inside is not None:
            leave(out, start=True)


def news(img):
    """The window that tells what is new in the game, with its X at the top right."""
    (h, w), size = img.shape[:2], img.shape[0] / 720
    at = lambda x, y: (round(w / 2 + x * size), round(h / 2 + y * size))
    cv2.rectangle(img, at(-301, -223), at(337, 208), (22, 17, 17), -1)
    cv2.rectangle(img, at(-278, -200), at(312, 184), (60, 34, 40), -1)
    for i in range(8):
        cv2.putText(img, "- SOMETHING IS NEW IN HERE", at(-262, -130 + 34 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55 * size, (235, 235, 235), max(1, round(size)), cv2.LINE_AA)
    cv2.rectangle(img, at(295, -227), at(347, -175), (0, 0, 255), -1)
    cv2.rectangle(img, at(299, -223), at(343, -179), (9, 9, 9), -1)
    for i in range(5):
        for j in {i, 4 - i}:
            cv2.rectangle(img, at(310 + 4.4 * i, -212 + 4.4 * j), at(314.4 + 4.4 * i, -207.6 + 4.4 * j), (0, 0, 255), -1)


def leave(img, x=0.5, y=0.77, size=None, colour=(0, 0, 255), text="EXIT", start=False):
    """The button that is there as long as an elevator counts you: red letters in a red frame, black inside. start: with START beside it."""
    h, w = img.shape[:2]
    size = h / 720 if size is None else size
    if start:
        leave(img, x - 74 * size / w, y, size, (47, 255, 116), "START")
        x += 74 * size / w
    wide, high = round(122 * size), round(43 * size)
    x0, y0 = round(x * w - wide / 2), round(y * h - high / 2)
    cv2.rectangle(img, (x0, y0), (x0 + wide - 1, y0 + high - 1), (0, 0, 0), -1)
    cv2.rectangle(img, (x0 + 1, y0 + 1), (x0 + wide - 2, y0 + high - 2), colour, 3)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.62 * size, max(1, round(2 * size)))
    cv2.putText(img, text, (x0 + (wide - tw) // 2, y0 + (high + th) // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.62 * size, colour, max(1, round(2 * size)), cv2.LINE_AA)
    return x0 + wide / 2, y0 + high / 2
