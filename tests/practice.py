"""A small map in 3D to practise on. You stand in the middle of it and the arrow keys turn the camera round you, like in the
game: what is far away moves a lot in the picture, what is next to you hardly at all. Enemies walk along paths, units stand
where they were put, and the base loses health for everybody who gets through. Sizes are studs, angles are degrees."""
import math

import cv2
import numpy as np

from looter.vision import Card

EYES = 4.5                                              # the camera turns round your head
WALL = 75.0                                             # how far away the wall is
KEY_LATE, KEY_SPEED = 0.026, 120.0


def at(angle, away):
    """The place on the floor in that direction from you."""
    return away * math.sin(math.radians(angle)), away * math.cos(math.radians(angle))


def _noise(rng, high, wide):
    out = np.zeros((high, wide), np.float32)
    for size, much in ((12, 45), (48, 30), (200, 18)):
        rough = rng.normal(0, much, (max(2, size * high // wide), size)).astype(np.float32)
        out += cv2.resize(rough, (wide, high), interpolation=cv2.INTER_CUBIC)
    return out


class Practice:
    PRICES, UPGRADES = {"1": 200, "2": 800}, (300, 500, 700)
    last_ones = None                                    # the background is the same for all of them

    def __init__(self, paths, money=600, income=25.0, slip=0.0, turns=True, strong=True, caps=(4, 9), down=24, back=16.0,
                 hidden=None, size=(1280, 720), reach=16.0, chat=None, blocked=(), drawn=None):
        self.hidden = hidden                            # between these two angles the money can't be read
        (self.w, self.h), self.k = size, size[1] / 720
        self.lens = self.h / 2 / math.tan(math.radians(35))
        self.reach, self.blocked = reach, blocked       # how far a unit shoots, and the circles (x, z, how large) nothing can stand in
        self.chat, self.typed, self.writing = chat, "", False               # it is open from the top left corner to here. What
        #                                                 was typed into it, and whether that is where the keys go now
        self.down, self.back = math.radians(down), back                     # how far the camera looks down, and is behind you
        self.paths, self.money, self.income = [np.array(p, float) for p in paths], money, income
        self.slip = iter(slip) if isinstance(slip, (list, tuple)) else iter(lambda: slip, None)       # how wrong each turn is
        self.turns, self.strong, self.cap = turns, strong, dict(zip("12", caps))
        self.now, self.yaw, self.wave, self.waves, self.lives = 0.0, 0.0, 0, 15, 100.0
        self.enemies, self.units, self.born = [], [], 0.0
        self.cursor, self.holding, self.selected, self.held, self.lost_at = (0, 0), None, None, 0.0, []
        if Practice.last_ones is None:
            rng = np.random.default_rng(8)
            Practice.last_ones = _noise(rng, 1024, 1024) + 120, _noise(rng, 256, 2048) + 90, {}
        self.floor, self.wall, self.seen = Practice.last_ones
        self.drawn = drawn                              # the colour of the paths on white ground, like on the maps of Christmas
        if drawn:
            self.seen, self.ground = {}, np.full((1024, 1024, 3), (225, 229, 233), np.uint8)
            for path in self.paths:
                cv2.polylines(self.ground, [np.int32((path / WALL + 1) * 511)], False, drawn, 34)

    def purse(self):
        """The money, as far as it can be read."""
        looks = (self.yaw + 180) % 360 - 180
        return None if self.hidden and self.hidden[0] <= looks <= self.hidden[1] else int(self.money)

    # ---- time
    def advance(self, seconds):
        for _ in range(max(1, round(seconds / 0.05))):
            self._step(seconds / max(1, round(seconds / 0.05)))

    def _step(self, dt):
        self.now += dt
        self.money += self.income * dt
        self.wave = 0 if self.now < 8 else 1 + int(self.now - 8) // 15
        if self.wave and self.now - self.born > 2.2:
            self.born = self.now
            self.enemies += [[path, 0.0, 0.0] for path in self.paths]
        walking = []
        for path, far, hit in self.enemies:
            far += 6 * dt
            x, z = self.along(path, far)
            if self.strong and any(math.hypot(x - u["x"], z - u["z"]) < self.reach for u in self.units):
                hit += dt
            if far >= self.length(path):
                self.lives = max(0.0, self.lives - 1.5)
                self.lost_at.append(self.now)
            elif hit < 0.8:
                walking.append([path, far, hit])
        self.enemies = walking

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
        return np.array([0.0, EYES, 0.0]) - self.back * ahead, ahead, right, up

    def to_screen(self, x, y, z):
        """(x, y, depth) in the picture, or None behind the camera."""
        eye, ahead, right, up = self._camera()
        v = np.array([x, y, z]) - eye
        deep = float(v @ ahead)
        return ((self.w / 2 + self.lens * float(v @ right) / deep, self.h / 2 - self.lens * float(v @ up) / deep, deep)
                if deep > 1 else None)

    def to_floor(self, sx, sy):
        """The place on the floor under a point of the picture, or None on the wall and the sky."""
        eye, ahead, right, up = self._camera()
        ray = ahead + (sx - self.w / 2) / self.lens * right - (sy - self.h / 2) / self.lens * up
        if ray[1] >= 0:
            return None
        x, _, z = eye - ray * eye[1] / ray[1]
        return (float(x), float(z)) if math.hypot(x, z) < WALL else None

    def _background(self):
        key = round(self.yaw % 360, 1), self.down, self.back, self.w, self.h
        if key not in self.seen:
            eye, ahead, right, up = self._camera()
            px, py = np.meshgrid(np.arange(1, self.w, 2, np.float32), np.arange(1, self.h, 2, np.float32))
            ray = [ahead[i] + (px - self.w / 2) / self.lens * right[i] - (py - self.h / 2) / self.lens * up[i] for i in range(3)]
            with np.errstate(divide="ignore"):
                down = np.where(ray[1] < 0, -eye[1] / ray[1], np.inf)
            a, b = ray[0] ** 2 + ray[2] ** 2, eye[0] * ray[0] + eye[2] * ray[2]
            out = (-b + np.sqrt(b * b - a * (eye[0] ** 2 + eye[2] ** 2 - WALL ** 2))) / a
            far = np.minimum(down, out)
            x, y, z = (eye[i] + far * ray[i] for i in range(3))
            grey = cv2.remap(self.floor, ((x / WALL + 1) * 511).astype(np.float32), ((z / WALL + 1) * 511).astype(np.float32),
                             cv2.INTER_LINEAR)
            wall = cv2.remap(self.wall, ((np.arctan2(x, z) / np.pi + 1) * 1023).astype(np.float32),
                             np.clip(y * 6, 0, 255).astype(np.float32), cv2.INTER_LINEAR)
            grey = np.where(down < out, grey, wall)
            grey = cv2.resize(np.clip(grey, 25, 215).astype(np.uint8), (self.w, self.h), interpolation=cv2.INTER_LINEAR)
            self.seen[key] = np.dstack([grey, (grey * 0.9).astype(np.uint8), (grey * 0.8).astype(np.uint8)])
            if self.drawn:
                ground = cv2.remap(self.ground, ((x / WALL + 1) * 511).astype(np.float32), ((z / WALL + 1) * 511).astype(np.float32),
                                   cv2.INTER_LINEAR)
                near = cv2.resize((down < out).astype(np.uint8), (self.w, self.h), interpolation=cv2.INTER_NEAREST) > 0
                self.seen[key][near] = cv2.resize(ground, (self.w, self.h), interpolation=cv2.INTER_LINEAR)[near]
        return self.seen[key].copy()

    def _box(self, x, z, tall, wide):
        """The rectangle something that stands there fills in the picture, and how large a stud is there."""
        foot, head = self.to_screen(x, 0, z), self.to_screen(x, tall, z)
        if foot is None or head is None:
            return None
        stud = self.lens / foot[2]
        return [round(foot[0] - wide / 2 * stud), round(head[1]), round(foot[0] + wide / 2 * stud), round(foot[1])], stud, foot[2]

    def _hud(self, x, y):
        """The place of something in the middle of the picture that is there in a window of 1280 x 720."""
        return round(self.w / 2 + (x - 640) * self.k), round(y * self.k)

    def frame(self):
        img, things = self._background(), []
        for u in self.units:
            things.append((self._box(u["x"], u["z"], 5, 2.2), (150, 60, 170) if u["slot"] == "1" else (40, 120, 230), False))
        for path, far, hit in self.enemies:
            things.append((self._box(*self.along(path, far), 6.2, 2.6), (25, 215, 235), True))
        for (box, stud, deep), colour, enemy in sorted([t for t in things if t[0]], key=lambda t: -t[0][2]):
            cv2.rectangle(img, tuple(box[:2]), tuple(box[2:]), colour, -1)
            cv2.rectangle(img, tuple(box[:2]), tuple(box[2:]), (20, 20, 20), max(1, round(stud / 12)))
            high = round(0.3 * stud)
            if enemy and high >= 2:                     # the bar over its head, with a number on it
                x, y, wide = (box[0] + box[2]) // 2, round(box[1] - 1.5 * stud), round(4.05 * stud)
                cv2.rectangle(img, (x - wide // 2 - 2, y - 2), (x + wide // 2 + 1, y + high + 1), (15, 15, 15), -1)
                cv2.rectangle(img, (x - wide // 2, y), (x + wide // 2 - 1, y + high - 1), (60, 205, 45), -1)
                cv2.rectangle(img, (x - wide // 6, y), (x + wide // 6, y + high - 1), (235, 235, 235), -1)
        cv2.rectangle(img, self._hud(612, 340), self._hud(668, 480), (60, 190, 230), -1)        # you
        if self.holding:
            x, y = self.cursor
            channel = 1 if self.free(self.to_floor(x, y)) else 2
            far = round(60 * self.k)
            patch = img[max(0, y - far):y + far, max(0, x - far):x + far]
            patch[..., channel] = np.minimum(255, patch[..., channel].astype(int) + 60)
        cv2.rectangle(img, self._hud(396, 108), self._hud(883, 144), (10, 10, 10), -1)          # what the base has left
        (x, y), (right, bottom) = self._hud(400, 112), self._hud(399 + 4.8 * self.lives, 140)
        cv2.rectangle(img, (x, y), (right, bottom), (70, 235, 90), -1)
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
        elif k == "E" and self.selected and self.selected["level"] < 4:
            price = self.UPGRADES[self.selected["level"] - 1]
            if self.money >= price:
                self.money -= price
                self.selected["level"] += 1

    def card(self):
        """The card of the unit that is open."""
        level = self.selected and self.selected["level"]
        return Card(self.button(), level == 4, 0 if level == 4 else 10 ** (len(str(self.UPGRADES[level - 1])) - 1)) if self.button() else None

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
            self.units.remove(self.selected)
            self.selected = None
            return
        if k:
            spot = self.to_floor(x, y)
            if self.free(spot) and self.money >= self.PRICES[k] and sum(u["slot"] == k for u in self.units) < self.cap[k]:
                self.money -= self.PRICES[k]
                self.units.append({"x": spot[0], "z": spot[1], "slot": k, "level": 1})
                self.holding = None
            return
        hit = [(b[2], u) for u in self.units for b in [self._box(u["x"], u["z"], 5, 2.2)]
               if b and b[0][0] <= x <= b[0][2] and b[0][1] <= y <= b[0][3]]
        self.selected = min(hit, key=lambda h: h[0])[1] if hit else None
