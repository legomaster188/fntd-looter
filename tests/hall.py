"""A lobby to walk in, for the tests. It is drawn from what was measured on pictures of the real one: where the squares of its floor are, the
round carpet on which everybody comes in, the tables beside it, the arch with the elevators behind it, and the passage to the one for Endless.
Places are as in looter/lobby.py: in studs from the middle of that carpet, x to the right and z ahead of you when you come in, and turns are
in degrees to the right of that."""
import functools
import math
from pathlib import Path

import cv2
import numpy as np

HALF = math.tan(math.radians(35))                       # 70 degrees from top to bottom
DOWN, BACK, HEAD, STEP = 15.0, 12.5, 4.455, 0.4         # how the camera stands behind you, how high your head is, and the platform with the carpet
SPEED = 16.0
SPOTS = [(-2.2, 3.4), (-1.3, 3.3), (1.3, 2.5), (2.7, 3.6), (-2.9, -1.7), (-2.5, -2.8), (-1.5, -5.4), (-4.2, -3.3)]   # where eight real ones came in
WHITE, NAVY, PURPLE, WOOD, GREY = (228, 220, 212), (86, 50, 29), (112, 28, 62), (38, 47, 74), (112, 100, 92)
YELLOW, BLUE, RED, INSIDE, EARTH = (36, 200, 232), (120, 76, 34), (40, 34, 196), (22, 20, 20), (18, 30, 48)
DOORS = {"night": (97.6, 9.0, 19.7), "endless": (163.6, 107.0, 119.7)}          # x, where its front begins, and its middle
WIDE, DEEP, PLACE = 9.0, 22.0, 4.0                      # a door, the room behind it, and how near to the middle it counts you
X0, Z0, X1, Z1, FINE = -60, -62, 200, 142, 10           # what is drawn of the floor, and how fine


def _box(x0, z0, x1, z1, high, colour):
    return [(x0, z0, x1, z0, high, colour), (x1, z0, x1, z1, high, colour), (x1, z1, x0, z1, high, colour), (x0, z1, x0, z0, high, colour)]


def _room(x, front, _):
    a, b, end = x - WIDE / 2, x + WIDE / 2, front + DEEP
    return [(a, front, a, end, 14, INSIDE), (a, end, b, end, 14, INSIDE), (b, end, b, front, 14, INSIDE)]


def _walls(doors):
    (x, front, _), (far, there, _), w = doors["night"], doors["endless"], WIDE / 2
    return [*_box(70.7, -0.8, 82, 5.5, 14, YELLOW), *_box(70.7, -31, 82, -24.7, 14, YELLOW),                             # the arch
            (76, 5.5, 76, 14.6, 20, GREY), (76, 14.6, 69.2, 14.6, 20, GREY), (69.2, 14.6, 69.2, 23.2, 20, GREY), (69.2, 23.2, 80, 23.2, 20, GREY),
            (76, -31, 76, -60, 20, GREY), (82, 5.5, 82, front, 20, GREY), (82, front, x - w, front, 20, GREY), (x + w, front, 158, front, 20, GREY),
            (158, front, 158, -30, 20, GREY), (158, -30, 82, -30, 20, GREY),                                              # behind it
            (80, 23.2, 80, 80, 20, GREY), (80, 80, 178, 80, 20, GREY), (178, 80, 178, there, 20, GREY), (178, there, far + w, there, 20, GREY),
            (far - w, there, 150, there, 20, GREY), (150, there, 150, 94, 20, GREY), (150, 94, 50, 94, 20, GREY),         # the way to Endless
            (50, 94, 50, 67.3, 20, GREY), *_box(50, 32, 60, 42, 20, GREY), (50, 42, 50, 67.3, 20, GREY), (50, 67.3, -58, 67.3, 20, GREY),
            (-58, 67.3, -58, -60, 20, GREY), (-58, -60, 76, -60, 20, GREY),
            *_room(*doors["night"]), *_room(*doors["endless"]),
            *_box(11.6, 4.4, 16.6, 9.8, 2.9, RED), *_box(13, -13.6, 18, -8, 2.9, RED), *_box(-17, 5, -11.5, 10, 2.9, RED), *_box(-18, -13, -13, -8, 2.9, RED),
            *_box(9, 18, 14, 24, 2.9, RED), *_box(-22, 18, -15, 23, 2.9, RED), *_box(24, 25, 33, 33, 2, BLUE)]


@functools.lru_cache
def _floors(door):
    """The squares, and the platform with the carpet, from above. The second one has what isn't on it in black."""
    xs, zs = np.meshgrid(np.arange(X0, X1, 1 / FINE), np.arange(Z1, Z0, -1 / FINE))
    bright = np.sin(2 * np.pi * (xs + 3.27) / 5) * np.sin(2 * np.pi * (zs + 2.345) / 5) > 0
    below = np.where(bright[..., None], np.uint8(WHITE), np.uint8(NAVY))
    for x, front, _ in DOORS.values():                  # in the elevators it is just brown
        below[(np.abs(xs - x - door) < WIDE / 2) & (zs > front) & (zs < front + DEEP)] = EARTH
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
    `counts`: whether it ever takes you. `far`, `late`: a turn goes that many times as far, and a walk begins so many seconds late."""

    def __init__(self, x=0.0, z=0.0, turn=0.0, size=(1280, 720), tall=0.0, door=0.0, light=1.0, people=(), far=1.0, late=0.0, stones=(), swords=(0.943, 0.674)):
        self.x, self.z, self.turn, self.size, self.tall, self.light = x, z, turn, size, tall, light
        self.doors = {kind: (at + door, *more) for kind, (at, *more) in DOORS.items()}
        self.walls, self.people, self.far, self.late, self.swords = _walls(self.doors) + list(stones), list(people), far, late, swords
        self.door = door
        self.now, self.taken, self.away, self.counts, self.seconds = 100.0, 0.0, 0.0, True, 8.0
        self.came = self.inside = None                  # since when you are in an elevator, and since when that counts you
        self.gone, self.way = None, [(x, z)]            # which elevator has taken you, and where you were after each walk
        self.pitch, self.shown = DOWN, (None, None)

    # ---- what happens
    def advance(self, seconds):
        self.now += seconds
        here = next((kind for kind, (x, _, z) in self.doors.items() if math.dist((x, z), (self.x, self.z)) < PLACE), None)
        if here is None or not self.counts or self.now < max(self.taken, self.away):
            self.came = self.inside = None
        else:
            self.came = self.now if self.came is None else self.came
            self.inside = self.now if self.inside is None and self.now - self.came >= 0.3 else self.inside
            if self.inside is not None and self.now - self.inside >= self.seconds:
                self.gone = here

    def rotate(self, angle):
        self.turn = (self.turn + self.far * angle) % 360

    def go(self, angle, seconds):
        """You walk so long, that many degrees beside where the camera looks. Along what is in the way you slide."""
        way, left = math.radians(self.turn + angle), SPEED * max(0.0, seconds - self.late)
        while left > 0:
            step = min(0.25, left)
            left -= step
            for dx, dz in (math.sin(way) * step, math.cos(way) * step), (math.sin(way) * step, 0), (0, math.cos(way) * step):
                if not self.blocked(self.x + dx, self.z + dz):
                    self.x, self.z = self.x + dx, self.z + dz
                    break
        self.way.append((round(self.x, 1), round(self.z, 1)))

    def shut(self):
        """The doors of the elevators, while those are away."""
        return [(x - WIDE / 2, front, x + WIDE / 2, front, 14, GREY) for x, front, _ in self.doors.values()] if self.now < self.away else []

    def blocked(self, x, z):
        """Whether a wall is less than a stud from there."""
        for x0, z0, x1, z1, *_ in self.walls + self.shut():
            wx, wz = x1 - x0, z1 - z0
            part = min(1, max(0, ((x - x0) * wx + (z - z0) * wz) / (wx * wx + wz * wz)))
            if math.dist((x, z), (x0 + part * wx, z0 + part * wz)) < 1:
                return True
        return False

    # ---- what it looks like
    def height(self):
        """How high the floor is where you stand."""
        return STEP if math.hypot(self.x, self.z) < 22.3 or abs(self.z) < 5 and abs(self.x) < 28 else 0.0

    def camera(self):
        """(x, z, height) of it. What is between it and you brings it nearer."""
        a, back = math.radians(self.turn), BACK
        flat = math.cos(math.radians(self.pitch))
        dx, dz = -math.sin(a) * flat, -math.cos(a) * flat
        for x0, z0, x1, z1, high, _ in self.walls + self.shut():
            wx, wz = x1 - x0, z1 - z0
            cross = dx * wz - dz * wx
            if high > 9 and abs(cross) > 1e-9:
                far, part = ((x0 - self.x) * wz - (z0 - self.z) * wx) / cross, ((x0 - self.x) * dz - (z0 - self.z) * dx) / cross
                if 0 < far < back + 0.3 and 0 <= part <= 1:
                    back = max(0.5, far - 0.3)
        return self.x + back * dx, self.z + back * dz, self.height() + HEAD + self.tall + back * math.sin(math.radians(self.pitch))

    def frame(self):
        """The same picture as before as long as nothing in there has changed."""
        what = self.x, self.z, self.turn, self.light, self.inside is None, len(self.shut()), len(self.people)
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
        for floor, up in (below, 0.0), (above, STEP):
            place = np.array([[1 / FINE, 0, X0], [0, 0, up], [0, -1 / FINE, Z1]]) - np.outer([x, high, z], [0, 0, 1])   # a dot of the floor to where that is
            to = twice @ lens @ place
            seen = cv2.warpPerspective(floor, to, (2 * w, 2 * h), flags=cv2.INTER_LINEAR)
            mask = cv2.warpPerspective(plate if up else np.full(floor.shape[:2], 255, np.uint8), to, (2 * w, 2 * h), flags=cv2.INTER_NEAREST) > 0
            mask[:round(2 * (h / 2 - f * math.tan(p))) + 2] = False                    # above the horizon there is none
            out[mask] = seen[mask]
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_AREA)
        ahead = lambda one: math.hypot((one[0] + one[2]) / 2 - x, (one[1] + one[3]) / 2 - z)
        for x0, z0, x1, z1, top, colour in sorted(self._cut(self.walls + self.shut()), key=ahead, reverse=True):
            self._draw(out, turn, lens, (x, high, z), [(x0, 0, z0), (x1, 0, z1), (x1, top, z1), (x0, top, z0)], colour)
        for px, pz, colour in [*sorted(self.people, key=lambda one: -math.dist(one[:2], (x, z))), (self.x, self.z, (60, 70, 160))]:
            side, floor = (1.3 * cos, -1.3 * sin), self.height()
            self._draw(out, turn, lens, (x, high, z), [(px + s * side[0], floor + up, pz + s * side[1]) for s, up in ((-1, 0), (1, 0), (1, 5), (-1, 5))], colour)
        out = np.clip(out * self.light + np.random.default_rng(int(self.now * 100)).normal(0, 2.5, out.shape), 0, 255).astype(np.uint8)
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
        if self.inside is not None:
            leave(out)


def leave(img, x=0.5, y=0.77, size=None, colour=(0, 0, 255), text="EXIT"):
    """The button that is there as long as an elevator counts you: red letters in a red frame, black inside."""
    h, w = img.shape[:2]
    size = h / 720 if size is None else size
    wide, high = round(122 * size), round(43 * size)
    x0, y0 = round(x * w - wide / 2), round(y * h - high / 2)
    cv2.rectangle(img, (x0, y0), (x0 + wide - 1, y0 + high - 1), (0, 0, 0), -1)
    cv2.rectangle(img, (x0 + 1, y0 + 1), (x0 + wide - 2, y0 + high - 2), colour, 3)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.62 * size, max(1, round(2 * size)))
    cv2.putText(img, text, (x0 + (wide - tw) // 2, y0 + (high + th) // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.62 * size, colour, max(1, round(2 * size)), cv2.LINE_AA)
    return x0 + wide / 2, y0 + high / 2
