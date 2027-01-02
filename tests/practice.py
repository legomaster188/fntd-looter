"""A small map in 3D to practise on. You stand in the middle of it and the arrow keys turn the camera round you, like in the
game: what is far away moves a lot in the picture, what is next to you hardly at all. Enemies walk along paths, units stand
where they were put, and the base loses health for everybody who gets through. Sizes are studs, angles are degrees."""
import functools
import math
from dataclasses import replace

import cv2
import numpy as np
import shapes

from looter import ring
from looter.maps import Stands
from looter.vision import ASSETS, Card, load

EYES = 4.5                                              # the camera turns round your head
KEY_LATE, KEY_SPEED = 0.026, 120.0


def at(angle, away):
    """The place on the floor in that direction from you."""
    return away * math.sin(math.radians(angle)), away * math.cos(math.radians(angle))


def hotbar(w, h):
    """Where that is in a window of this size, as measured in the real game: x0, y0, x1, y1, and how large a dot of 1280 x 720 is on it. It goes by
    the width of a window that is narrower than that, so there it is smaller, and further up."""
    s, foot = min(w / 1280, h / 720), (0.696 + 0.162 * min(w / h, 1.7)) * h                 # foot: there the prices end
    return round(w / 2 - 246 * s), round(foot - 112 * s), round(w / 2 + 246 * s), round(foot + 13 * s), s


def _noise(rng, high, wide):
    out = np.zeros((high, wide), np.float32)
    for size, much in ((12, 45), (48, 30), (200, 18)):
        rough = rng.normal(0, much, (max(2, size * high // wide), size)).astype(np.float32)
        out += cv2.resize(rough, (wide, high), interpolation=cv2.INTER_CUBIC)
    return out


class Practice:
    WALL = 75.0                                         # how far away the wall is
    bar = 0.375                                         # how wide that of the base is, in widths of the window
    PRICES, UPGRADES = {"1": 200, "2": 800}, (300, 500, 700)
    BOX = 3.5, 2.3, 6.5                                 # studs: how wide, how deep and how tall the box is that a click has to meet
    BOOSTERS, BOOST = (), 15.0                          # slots whose unit does nothing but make those so close to it stronger
    pictures = 3.0                                      # so many seconds after their prices the pictures come up on the cards
    last_ones = None                                    # the background is the same for all of them
    doors = 18

    def __init__(self, paths, money=600, income=25.0, slip=0.0, turns=True, strong=True, caps=(4, 9), down=24, back=16.0,
                 hidden=None, size=(1280, 720), reach=16.0, chat=None, blocked=(), drawn=None, tough=None, flies=(), late=0.0,
                 shy=0.0, falls=0.0, on=(225, 229, 233), squares=None, lamp=None, begins=8.0):
        self.lamp, self.begins = lamp, begins           # something flickers there, all the time. And when the first enemies come out
        self.falls = falls                              # it takes you so long to fall down to the map, from high above it
        self.flies, self.late, self.shy = flies, late, shy                  # slots whose unit hovers above its place. So much later
        #                                                 than the mouse the one in hand gets somewhere, and so long after a click nobody
        #                                                 can read the money
        self.tough = tough                              # so many seconds of one unit's fire it takes, or one is enough for all at once
        self.hidden = hidden                            # between these two angles the money can't be read
        (self.w, self.h), self.k = size, size[1] / 720
        self.lens = self.h / 2 / math.tan(math.radians(35))
        self.reach, self.blocked = reach, blocked       # how far a unit shoots, and the circles (x, z, how large) nothing can stand in
        self.chat, self.typed, self.writing = chat, "", False               # it is open from the top left corner to here. What
        #                                                 was typed into it, and whether that is where the keys go now
        self.down, self.back = math.radians(down), back                     # how far the camera looks down, and is behind you
        self.paths, self.money, self.income = [np.array(p, float) for p in paths], money, income
        self.slip = iter(slip) if isinstance(slip, (list, tuple)) else iter(lambda: slip, None)       # how wrong each turn is
        self.turns, self.strong, self.cap = turns, strong, dict(zip("123", caps))
        self.now, self.yaw, self.wave, self.waves, self.lives = 0.0, 0.0, 0, 15, 100.0
        self.enemies, self.units, self.born = [], [], 0.0
        self.been, self.holding, self.selected, self.held, self.lost_at = [(0.0, (0, 0))], None, None, 0.0, []
        self.told, self.placed = [], -100.0             # when the game said that a unit is at its limit, and when one was placed last
        if Practice.last_ones is None:
            rng = np.random.default_rng(8)
            Practice.last_ones = _noise(rng, 1024, 1024) + 120, _noise(rng, 256, 2048) + 90, {}
        self.floor, self.wall, self.seen = Practice.last_ones
        self.drawn = drawn                              # the colour of the paths on the ground, that is white like on the maps of
        if drawn:                                       # Christmas, or has another colour, and a second one in every other square
            self.seen, self.ground = {}, np.full((1024, 1024, 3), on, np.uint8)
            if squares:
                self.ground[np.indices((1024, 1024)).__floordiv__(15).sum(axis=0) % 2 > 0] = squares
            for path in self.paths:
                cv2.polylines(self.ground, [np.int32((path / self.WALL + 1) * 511)], False, drawn, round(5 * 511 / self.WALL))

    def resize(self, size):
        """You make the window larger or smaller. As much can be seen from top to bottom as before."""
        (self.w, self.h), self.k = size, size[1] / 720
        self.lens, self.seen = self.h / 2 / math.tan(math.radians(35)), {}

    def purse(self):
        """The money, as far as it can be read."""
        looks = (self.yaw + 180) % 360 - 180
        lost = self.hidden and self.hidden[0] <= looks <= self.hidden[1] or self.now - self.placed < self.shy
        return None if lost else int(self.money)

    @property
    def cursor(self):
        return self.been[-1][1]

    @cursor.setter
    def cursor(self, place):
        self.been = [*self.been[-20:], (self.now, place)]

    # ---- time
    def advance(self, seconds):
        for _ in range(max(1, round(seconds / 0.05))):
            self._step(seconds / max(1, round(seconds / 0.05)))

    def _step(self, dt):
        self.now += dt
        self.money += self.income * dt
        self.wave = 0 if self.now < self.begins else 1 + int(self.now - self.begins) // 15
        if self.wave and self.now - self.born > 2.2:
            self.born = self.now
            self.enemies += [[path, 0.0, 0.0] for path in self.paths]
        walking = []
        for path, far, hit in self.enemies:
            far += 6 * dt
            x, z = self.along(path, far)
            near = self.strong and sum(self.power(u) for u in self.units if math.hypot(x - u["x"], z - u["z"]) < self.reach)
            hit += dt * (near if self.tough else min(near, 1))
            if far >= self.length(path):
                self.lives = max(0.0, self.lives - 1.5)
                self.lost_at.append(self.now)
            elif hit < (self.tough or 0.8):
                walking.append([path, far, hit])
        self.enemies = walking

    def boosted(self, u):
        return any(math.hypot(u["x"] - b["x"], u["z"] - b["z"]) < self.BOOST for b in self.units if b["slot"] in self.BOOSTERS)

    def power(self, u):
        return 0 if u["slot"] in self.BOOSTERS else 1.24 if self.boosted(u) else 1

    def between(self):
        """Which share of the units that hit somebody are close enough to one that makes them stronger."""
        return np.mean([self.boosted(u) for u in self.units if u["slot"] not in self.BOOSTERS] or [0])

    @staticmethod
    def length(path):
        return float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())

    @staticmethod
    def along(path, far):
        for a, b in zip(path, path[1:]):
            step = float(np.linalg.norm(b - a))
            if far <= step:
                return tuple(a + (b - a) * far / step)
            far -= step
        return tuple(path[-1])

    def covered(self, i):
        """Whether a unit stands where it reaches the enemies on that path."""
        points = [self.along(self.paths[i], s) for s in np.arange(0, self.length(self.paths[i]), 1.0)]
        return any(math.hypot(x - u["x"], z - u["z"]) < self.reach for x, z in points for u in self.units)

    def reaches(self, u, i, begin=0.0, end=1.0):
        """How much of a part of that path the unit reaches, in studs."""
        long = self.length(self.paths[i])
        points = [self.along(self.paths[i], s) for s in np.arange(begin * long, end * long, 1.0)]
        return sum(math.hypot(x - u["x"], z - u["z"]) < self.reach for x, z in points)

    def away(self, u):
        """How far that unit is from the nearest path."""
        return min(math.hypot(*(np.array(self.along(p, s)) - (u["x"], u["z"]))) for p in self.paths
                   for s in np.arange(0, self.length(p), 0.5))

    # ---- the camera
    def _camera(self):
        a, down = math.radians(self.yaw), self.down
        ahead = np.array([math.sin(a) * math.cos(down), -math.sin(down), math.cos(a) * math.cos(down)])
        right = np.array([math.cos(a), 0.0, -math.sin(a)])
        up = np.array([math.sin(a) * math.sin(down), math.cos(down), math.cos(a) * math.sin(down)])
        return np.array([self.me[0], EYES + self._high(), self.me[1]]) - self.back * ahead, ahead, right, up

    me = 0.0, 0.0                                       # how far you have walked since the match began

    def walk(self, x, z):
        self.me, self.seen = (self.me[0] + x, self.me[1] + z), {}

    def off(self, units):
        """How many dots beside where it stands the macro thinks each of its units is, in the picture."""
        there = [self.to_screen(u["x"], 0, u["z"]) for u in self.units]
        return [round(math.dist((u.fx * self.w, u.fy * self.h), at[:2])) if at else math.inf for u, at in zip(units, there)]

    def _high(self):
        """How far above the map you still are."""
        return round(25 * max(0.0, 1 - self.now / self.falls), 1) if self.falls else 0.0

    def to_screen(self, x, y, z):
        """(x, y, depth) in the picture, or None behind the camera."""
        eye, ahead, right, up = self._camera()
        v = np.array([x, y, z]) - eye
        deep = float(v @ ahead)
        return ((self.w / 2 + self.lens * float(v @ right) / deep, self.h / 2 - self.lens * float(v @ up) / deep, deep)
                if deep > 1 else None)

    def to_floor(self, sx, sy):
        """The place on the floor under a point of the picture, or None on the wall and the sky, and where a unit is in front of it."""
        eye, ahead, right, up = self._camera()
        ray = ahead + (sx - self.w / 2) / self.lens * right - (sy - self.h / 2) / self.lens * up
        if ray[1] >= 0:
            return None
        x, _, z = eye - ray * eye[1] / ray[1]
        return (float(x), float(z)) if math.hypot(x, z) < self.WALL and not self._hides(eye, x, z) else None

    def _hides(self, eye, x, z):
        """Whether a unit stands between that place on the floor and the camera, so that the mouse is on the unit."""
        dx, dz, long = x - eye[0], z - eye[2], math.dist((x, 0, z), eye)
        for u in self.units:
            fx, fz, a = eye[0] - u["x"], eye[2] - u["z"], dx * dx + dz * dz
            b, room = fx * dx + fz * dz, 1.9 ** 2 - fx * fx - fz * fz
            if b * b + a * room >= 0:
                root = math.sqrt(b * b + a * room)
                enters, leaves = max(0.0, (-b - root) / a), min(1 - 1.2 / long, (-b + root) / a)
                if enters <= leaves and eye[1] * (1 - leaves) <= 6.5:
                    return True
        return False

    def _background(self):
        key = round(self.yaw % 360, 1), self.down, self.back, self.w, self.h, self._high()
        if key not in self.seen:
            eye, ahead, right, up = self._camera()
            px, py = np.meshgrid(np.arange(1, self.w, 2, np.float32), np.arange(1, self.h, 2, np.float32))
            ray = [ahead[i] + (px - self.w / 2) / self.lens * right[i] - (py - self.h / 2) / self.lens * up[i] for i in range(3)]
            with np.errstate(divide="ignore"):
                down = np.where(ray[1] < 0, -eye[1] / ray[1], np.inf)
            a, b = ray[0] ** 2 + ray[2] ** 2, eye[0] * ray[0] + eye[2] * ray[2]
            out = (-b + np.sqrt(b * b - a * (eye[0] ** 2 + eye[2] ** 2 - self.WALL ** 2))) / a
            far = np.minimum(down, out)
            x, y, z = (eye[i] + far * ray[i] for i in range(3))
            grey = cv2.remap(self.floor, ((x / self.WALL + 1) * 511).astype(np.float32), ((z / self.WALL + 1) * 511).astype(np.float32),
                             cv2.INTER_LINEAR)
            wall = cv2.remap(self.wall, ((np.arctan2(x, z) / np.pi + 1) * 1023).astype(np.float32),
                             np.clip(y * 6, 0, 255).astype(np.float32), cv2.INTER_LINEAR)
            grey = np.where(down < out, grey, wall)
            grey = cv2.resize(np.clip(grey, 25, 215).astype(np.uint8), (self.w, self.h), interpolation=cv2.INTER_LINEAR)
            self.seen[key] = np.dstack([grey, (grey * 0.9).astype(np.uint8), (grey * 0.8).astype(np.uint8)])
            if self.drawn:
                ground = cv2.remap(self.ground, ((x / self.WALL + 1) * 511).astype(np.float32), ((z / self.WALL + 1) * 511).astype(np.float32),
                                   cv2.INTER_LINEAR)
                near = cv2.resize((down < out).astype(np.uint8), (self.w, self.h), interpolation=cv2.INTER_NEAREST) > 0
                self.seen[key][near] = cv2.resize(ground, (self.w, self.h), interpolation=cv2.INTER_LINEAR)[near]
            self._paint(self.seen[key], x, z, down < out)
            self._doors(self.seen[key])
        return self.seen[key].copy()

    def _doors(self, img):
        """Something upright all round, along the wall: that shows how far the camera looks down."""
        for i in range(self.doors):
            a, colour = math.radians(360 / self.doors * i + 7), (70, 62, 58) if i % 2 else (168, 160, 150)
            x, z = at(math.degrees(a), self.WALL - 3)
            corners = [self.to_screen(x + side * 2.5 * math.cos(a), y, z - side * 2.5 * math.sin(a))
                       for side, y in ((-1, 0), (1, 0), (1, 16), (-1, 16))]
            if all(corners):
                cv2.fillPoly(img, [np.int32([c[:2] for c in corners])], colour)

    def _paint(self, img, x, z, floor):
        """What else is on the ground. x and z are the places in the picture at half its size."""

    def _up(self, x, z):
        """How high above the floor the enemies walk there."""
        return 0.0

    def _box(self, x, z, tall, wide, above=0.0):
        """The rectangle something that stands there fills in the picture, and how large a stud is there."""
        foot, head = self.to_screen(x, above, z), self.to_screen(x, above + tall, z)
        if foot is None or head is None:
            return None
        stud = self.lens / foot[2]
        return [round(foot[0] - wide / 2 * stud), round(head[1]), round(foot[0] + wide / 2 * stud), round(foot[1])], stud, foot[2]

    def _hud(self, x, y):
        """The place of something in the middle of the picture that is there in a window of 1280 x 720."""
        return round(self.w / 2 + (x - 640) * self.k), round(y * self.k)

    @staticmethod
    @functools.lru_cache
    def _cards(wide, high, s):
        """The five cards of the hotbar: a frame with the name of the unit in it, what it looks like, and its price below."""
        img, put = np.full((high, wide, 3), 12, np.uint8), lambda x, y: (round(x * s), round(y * s))
        for i, (price, colour) in enumerate([("$30000", (190, 80, 30)), ("$600", (60, 60, 60)), ("$25000", (200, 40, 210)), ("$15000", (150, 70, 90)),
                                             ("$1000", (70, 65, 75))]):
            x = 23 + 91 * i
            cv2.rectangle(img, put(x, 21), put(x + 80, 90), (70, 60, 230), 1)
            cv2.ellipse(img, put(x + 40, 68), put(30, 18), 20 * i, 0, 360, colour, -1)
            cv2.circle(img, put(x + 32, 60), put(5, 0)[0], (245, 245, 245), -1)
            for y, name in (28, "PUPPETS"), (40, "NIGHTMARE"):
                cv2.putText(img, name, put(x + 6, y), cv2.FONT_HERSHEY_PLAIN, 0.95 * s, (240, 200, 215), 1)
            cv2.rectangle(img, put(x + 9, 92), put(x + 71, 112), (12, 12, 12), -1)
            cv2.rectangle(img, put(x + 9, 92), put(x + 71, 112), (40, 225, 30), 1)
            cv2.putText(img, price, put(x + 16, 106), cv2.FONT_HERSHEY_PLAIN, 0.95 * s, (40, 225, 30), 1)
        return img

    def _body(self, x, z, slot):
        return self._box(x, z, 2, 5, 3.5) if slot in self.flies else self._box(x, z, 5, 2.2)

    def _meets(self, x, y, u):
        """How far away the line of sight through that place of the picture meets the box of a unit, or None if it goes past it. As in the real
        game that box is larger than what you see of the unit, and turns with it: they look at the enemies."""
        eye, ahead, right, up = self._camera()
        turn = math.radians(37 * int(u["x"] + 3 * u["z"]) + 47 * int(self.now / 4))
        sight, away = ahead + (x - self.w / 2) / self.lens * right - (y - self.h / 2) / self.lens * up, eye - (u["x"], self.BOX[2] / 2, u["z"])
        near, far = 0.0, math.inf
        for side, large in zip([(math.cos(turn), 0, math.sin(turn)), (-math.sin(turn), 0, math.cos(turn)), (0, 1, 0)], self.BOX):
            goes, at = float(sight @ side) or 1e-9, float(away @ side)
            enters, leaves = sorted(((-large / 2 - at) / goes, (large / 2 - at) / goes))
            near, far = max(near, enters), min(far, leaves)
        return near if near <= far else None

    def frame(self):
        img, things = self._background(), []
        for u in self.units:
            things.append((self._body(u["x"], u["z"], u["slot"]), (150, 60, 170) if u["slot"] == "1" else (40, 120, 230), False))
            block = self._box(u["x"], u["z"], 6.5, 3.8) if self.holding else None
            if block:                                   # as long as a unit is in hand there is a red one round every other
                things.append(((block[0], block[1], block[2] - 0.01), None, False))
        if self.holding:                                # and the one in hand is all green or all red
            over = next((p for t, p in reversed(self.been) if t <= self.now - self.late), None) or self.been[0][1]
            spot = self.to_floor(*over)
            body = self._body(*spot, self.holding) if spot else ([over[0] - 9, over[1] - 40, over[0] + 9, over[1]], 8, 60)
            things.append((body, (40, 225, 30) if self.free(spot) else (25, 20, 235), False))
        for path, far, hit in self.enemies:
            at = self.along(path, far)
            things.append((self._box(*at, 6.2, 2.6, self._up(*at)), (25, 215, 235), True))
        if self.lamp:
            things.append((self._box(*self.lamp, 6, 5), (235, 190, 90) if round(self.now * 5) % 2 else (70, 50, 40), False))
        for (box, stud, deep), colour, enemy in sorted([t for t in things if t[0]], key=lambda t: -t[0][2]):
            if colour is None:
                part = img[max(0, box[1]):max(0, box[3]), max(0, box[0]):max(0, box[2])]
                part[:] = (0.62 * part + (0, 0, 0.38 * 255)).astype(np.uint8)
                continue
            cv2.rectangle(img, tuple(box[:2]), tuple(box[2:]), colour, -1)
            cv2.rectangle(img, tuple(box[:2]), tuple(box[2:]), (20, 20, 20), max(1, round(stud / 12)))
            high = round(0.3 * stud)
            if enemy and high >= 2:                     # the bar over its head, with a number on it
                x, y, wide = (box[0] + box[2]) // 2, round(box[1] - 1.5 * stud), round(4.05 * stud)
                cv2.rectangle(img, (x - wide // 2 - 2, y - 2), (x + wide // 2 + 1, y + high + 1), (15, 15, 15), -1)
                cv2.rectangle(img, (x - wide // 2, y), (x + wide // 2 - 1, y + high - 1), (60, 205, 45), -1)
                cv2.rectangle(img, (x - wide // 6, y), (x + wide // 6, y + high - 1), (235, 235, 235), -1)
        cv2.rectangle(img, self._hud(612, 340), self._hud(668, 480), (60, 190, 230), -1)        # you
        x0, y0, x1, y1, s = hotbar(self.w, self.h)
        img[y0:y1, x0:x1] = self._cards(x1 - x0, y1 - y0, s)
        x, wide = round((1 - self.bar) / 2 * self.w), self.bar * self.w                         # what the base has left
        (_, y), (_, bottom) = self._hud(0, 112), self._hud(0, 140)
        cv2.rectangle(img, (x - 4, y - 4), (self.w - x + 3, bottom + 4), (10, 10, 10), -1)
        cv2.rectangle(img, (x, y), (round(x - 1 + wide * self.lives / 100), bottom), (70, 235, 90), -1)
        if self.told and self.now - self.told[-1] < 1:
            shapes.in_red(img, "You can t place any more of this unit", *self._hud(640, 191), 9.8 * self.k)
        return img

    # ---- what the keys and the mouse do
    def in_chat(self):
        return bool(self.chat) and self.cursor[0] < self.chat[0] and self.cursor[1] < self.chat[1]

    def free(self, spot):
        if spot is None or math.hypot(*spot) < 2 or any(math.dist(spot, (x, z)) < large for x, z, large in self.blocked):
            return False
        for path in self.paths:
            for a, b in zip(path, path[1:]):
                t = np.clip((np.array(spot) - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
                if np.linalg.norm(a + (b - a) * t - spot) < 2.2:
                    return False
        return all(math.hypot(spot[0] - u["x"], spot[1] - u["z"]) > 2.4 for u in self.units)

    def on_key(self, k):
        if self.writing:
            self.typed += k
        elif k in ("LEFT", "RIGHT"):
            angle = max(0.0, self.held - KEY_LATE) * KEY_SPEED
            self.advance(self.held)
            if self.turns:
                self.yaw += (angle * (1 + next(self.slip))) * (1 if k == "RIGHT" else -1)
        elif k in self.PRICES:
            self.holding = k
        elif k == "Q":
            self.holding, self.selected = None, None
        elif k == "X":
            self._sells()
        elif k == "E" and self.selected and self.selected["level"] < 4:
            price = self.costs(self.selected)
            if self.money >= price:
                self.money -= price
                self.selected["level"] += 1

    def costs(self, u):
        """What the next level of a unit costs, and 0 when it has all of them."""
        return (*self.UPGRADES, 0)[u["level"] - 1]

    def _sells(self):
        """The unit that is open is gone, and half of what it has cost comes back."""
        if self.selected in self.units:
            levels = sum(self.costs({**self.selected, "level": level}) for level in range(1, self.selected["level"]))
            self.money += (self.PRICES.get(self.selected["slot"], 0) + levels) // 2
            self.units.remove(self.selected)
        self.selected = None

    def card(self):
        """The card of the unit that is open, as far as it isn't behind the wave and what the base has left."""
        price, at = self.selected and self.costs(self.selected), self.button()
        return Card(at, not price, 10 ** (len(str(price)) - 1) if price else 0) if at and not self.hides(*at) else None

    def hides(self, x, y):
        """Whether the wave or what the base has left is in front of a button there."""
        edge = (1 - self.bar) / 2 * self.w
        return edge - 4 <= x <= self.w - edge + 4 and self._hud(0, 70)[1] <= y <= self._hud(0, 144)[1]

    def button(self):
        """Where the Sell button is on the card of the unit that is open."""
        box = self.selected and self._box(self.selected["x"], self.selected["z"], 5, 2.2)
        return (box[0][0], box[0][1] - 40) if box else None

    def on_click(self):
        k, (x, y) = self.holding, self.cursor
        self.writing = self.in_chat()
        if self.writing:
            return
        if self.selected and self.button() == (x, y):
            return self._sells()
        if k:
            spot = self.to_floor(x, y)
            if self.free(spot) and self.money >= self.PRICES[k]:
                if sum(u["slot"] == k for u in self.units) < self.cap[k]:
                    self.money -= self.PRICES[k]
                    self.units.append({"x": spot[0], "z": spot[1], "slot": k, "level": 1, "born": self.now})
                    self.placed = self.now
                else:
                    self.told.append(self.now)          # and it is out of your hand
                self.holding = None
            return
        there = [(far, i) for i, u in enumerate(self.units) for far in [self._meets(x, y, u)] if far is not None]
        self.selected = self.units[min(there)[1]] if there else None


class Endless(Practice):
    """The map of Endless in its real size: four more ways in join the long one to the exit, from the left and the right in turns.
    You stand where the game puts you, and look about there. On the map the exit is at (0, 0), and the long way ends there."""
    WALL = 140.0
    YOU = 22.0, 99.0
    DOORS = (0, 142), (-50, 106), (50, 86.6), (-50, 64.7), (50, 45.4)
    FLOOR = ((-34, 10, -3.4, 61), (-40, 68.3, -3.4, 102.8), (-18, 109.6, -3.4, 132.6), (3.4, 10.4, 14.4, 41.8), (14, 28.2, 39, 41.8),
             (9, 10, 39, 18.4), (3.4, 49, 39, 83), (3.4, 90.2, 37.6, 111.2), (3.4, 111, 22.6, 132.6))      # where units can stand

    def __init__(self, yaw=-42.0, later=None, **more):
        x, z = self.YOU
        ways = [[(a, b), (0, b), (0, 0)] if a else [(a, b), (0, 0)] for a, b in self.DOORS]
        super().__init__([[(a - x, z - b) for a, b in way] for way in ways], **more)
        self.yaw, self.later, self.waves, self.seen = yaw, later, None, {}  # when the first wave comes, the game may turn the camera

    def _step(self, dt):
        super()._step(dt)
        if self.wave and self.later is not None:
            self.yaw, self.later = self.later, None

    def on_map(self, x, z):
        return x + self.YOU[0], self.YOU[1] - z

    def _paint(self, img, x, z, floor):
        a, b = self.on_map(x, z)
        far = np.where((b > 0) & (b < 142), abs(a), 99)
        for way, at_ in self.DOORS[1:]:
            far = np.minimum(far, np.where((a * way > 0) & (abs(a) < 50), abs(b - at_), 99))
        rng = np.random.default_rng(4)
        colour = np.zeros((*x.shape, 3), np.float32) + (66, 46, 36) + rng.normal(0, 4, x.shape)[..., None]
        path = far < 3.1
        colour[path] = (62, 13, 16)
        dots = path & (rng.random(x.shape) < 0.05)
        colour[dots] = rng.integers(40, 230, (int(dots.sum()), 3))
        colour[(far >= 3.1) & (far < 3.45)] = 235
        near = cv2.resize(floor.astype(np.uint8), img.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0
        img[near] = cv2.resize(np.clip(colour, 0, 255).astype(np.uint8), img.shape[1::-1], interpolation=cv2.INTER_LINEAR)[near]

    def free(self, spot):
        if spot is None or not any(x0 < a < x1 and y0 < b < y1 for a, b in [self.on_map(*spot)] for x0, y0, x1, y1 in self.FLOOR):
            return False
        return (all(math.hypot(spot[0] - u["x"], spot[1] - u["z"]) > 2.4 for u in self.units)
                and all(math.dist(spot, (x, z)) >= large for x, z, large in self.blocked))

    def to_the_exit(self, u):
        """(how far that unit is from the last stretch, where all of them come by, how far it is from the exit)."""
        a, b = self.on_map(u["x"], u["z"])
        return math.hypot(a, b - min(45.4, max(0, b))), math.hypot(a, b)


class Christmas(Practice):
    """The map of Christmas Endless in its real size: a ring round a tree, and a door at each of its six corners. You can begin anywhere on
    it. `one` is that map with the middle of it where you stand."""
    WALL = 140.0
    LIGHT = {"dark": 0.55, "fog": 0.65, "bright": 1.0, "glow": 0.4}
    OPENS, MOVES = 1.5, 3.0                             # when it asks, and when it puts you somewhere else, if it does
    CARDS = (0.273, 0.353, 0.481, 0.69), (0.517, 0.353, 0.728, 0.69)      # naughty and nice: a click there is a vote, as long as it asks

    def __init__(self, you=(45, -27), looks=238.0, light="bright", asks=0.0, first=None, friends=False, deaf=0, glows=False, **more):
        """asks: until when the game asks. It stops once you have voted, unless you have friends there. deaf: so many of your clicks get lost.
        glows: there is light all round what shines, and the doors look brown in that of the lamps, as the game draws it when its graphics are
        set high enough."""
        self.first = Christmas(*first, light, glows=glows, **more) if first else None          # where the game puts you until it asks
        self.glows = glows or light == "glow"
        self.one = ring.here(Stands(*you, 0.0, 0.4, 5.0, 1.0, 0.0))[0]
        self.light, self.asks, self.votes, self.friends, self.deaf = light, asks, [], friends, deaf
        super().__init__([[(x, -z) for x, z in way] for way in self.one.ways], **{"on": (86, 100, 146), "drawn": (66, 95, 58), **more})
        self.yaw, self.waves = looks, None
        for grow, colour in (0.55, (55, 45, 150)), (0.0, (66, 95, 58)):         # a thin red border runs along the carpet
            for piece in replace(self.one, half=self.one.half + grow).pieces:
                cv2.fillPoly(self.ground, [np.int32((piece * (1, -1) / self.WALL + 1) * 511)], colour)
        if self.first:
            self._swap()

    def _doors(self, img):
        super()._doors(img)
        x0, z0, wide, high = self.one.tree
        things = [(self._flat(x, z, high, corner, side, red), (x, z)) for red in (0, 1) for corner in range(6) if red == (corner == ring.OUT)
                  for side in (-1, 1) for far, aside, high in [ring.DOTS[red]] for x, z in [ring._at(corner, far, side * aside)]]
        things = [(door, math.dist((x + x0, z + z0), self._eye())) for door, (x, z) in things]
        a = math.radians(self.yaw)
        cone = [self.to_screen(x0 + k * wide * math.cos(a), y, -z0 - k * wide * math.sin(a)) for k, y in ((-1, 1.5), (0, high), (1, 1.5))]
        things.append(([(cone, (60, 125, 50))], math.dist((x0, z0), self._eye())))
        fog, light = self.light == "fog", self.LIGHT[self.light]
        img[:] = ((img * 0.8 + np.float32((20, 15, 12)) if fog else img) * light).astype(np.uint8)
        lamps = np.zeros_like(img)
        for parts, away in sorted(things, key=lambda it: -it[1]):
            hides = min(0.6, away / 170) if fog else 0.0            # the further away, the more fog is in front of it
            for corners, colour, *shines in parts:                  # what shines is as bright in the dark, and the fog hides little of it
                if all(corners):
                    corners, less = [np.int32([c[:2] for c in corners])], hides / 4 if shines else hides
                    colour = tuple(c * (1 - less) * (1 if shines else light) + f * less * light for c, f in zip(colour, (105, 85, 70)))
                    cv2.fillPoly(img, corners, colour)
                    cv2.fillPoly(lamps, corners, colour if shines else (0, 0, 0))
        if self.glows:
            glow = cv2.convertScaleAbs(cv2.GaussianBlur(lamps, (0, 0), 0.02 * self.h), alpha=2.5)
            img[:] = np.where(lamps.any(axis=-1, keepdims=True), img, cv2.add(img, glow))

    def _eye(self):
        x, _, z = self._camera()[0]
        return x, -z

    def _flat(self, x, z, high, corner, side, red):
        """Half of a door with a dot on it: the corners of both in the picture, and their colours."""
        x0, z0, *_ = self.one.tree
        turn = math.radians(60 * corner + 64 * side)    # the doors stand open
        there = lambda aside, y: self.to_screen(x0 + x - aside * math.sin(turn), y, -(z0 + z + aside * math.cos(turn)))
        door = [there(a, high + b) for a, b in ((-3.4, -high), (3.4, -high), (3.4, 4), (-3.4, 4))]
        dot = [there(1.4 * math.cos(t), high + 1.4 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 24)]
        return [(door, (137, 159, 206) if self.glows else (212, 208, 206)), (dot, (62, 42, 252) if red else (225, 150, 6), True)]

    def frame(self):
        img = super().frame()
        if self.asking():
            img[:] = img // 2
            for x0, y0, x1, y1 in self.CARDS:
                cv2.rectangle(img, (round(x0 * self.w), round(y0 * self.h)), (round(x1 * self.w), round(y1 * self.h)), (8, 8, 8), -1)
            title = cv2.resize(load(ASSETS / "templates" / "naughty_or_nice.png"), None, fx=self.k, fy=self.k)
            x, y = self._hud(463, 200)
            img[y:y + title.shape[0], x:x + title.shape[1]] = title
        return img

    def asking(self):
        return self.OPENS * bool(self.first) <= self.now < self.asks

    def _step(self, dt):
        super()._step(dt)
        if self.first and self.now >= self.MOVES:
            self._swap()
            self.first = None

    def _swap(self):
        for name in "one", "ground", "paths", "yaw":
            mine, other = getattr(self, name), getattr(self.first, name)
            setattr(self, name, other)
            setattr(self.first, name, mine)
        self.seen = {}

    def on_click(self):
        x, y = self.cursor[0] / self.w, self.cursor[1] / self.h
        if self.asking() and self.deaf:
            self.deaf -= 1
        elif self.asking():
            self.votes += [i for i, (x0, y0, x1, y1) in enumerate(self.CARDS) if x0 < x < x1 and y0 < y < y1]
            if self.votes and not self.friends:
                self.asks, self.begins = self.now, min(self.begins, self.now + 7)
        else:
            super().on_click()

    def free(self, spot):
        x0, z0, *_ = self.one.tree
        return (super().free(spot) and self.one.away(spot[0], -spot[1]) > self.one.half + 0.8 and not self.one.is_path(spot[0], -spot[1]).any()
                and math.hypot(spot[0] - x0, -spot[1] - z0) > 11.5 and max(abs(spot[0] - x0), abs(-spot[1] - z0)) < 48)
