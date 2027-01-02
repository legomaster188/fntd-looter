"""What the macro sees: the money and the wave on the HUD, what the units cost, the game's buttons and screens, and
whether a placement preview is green or red. Everything works on a BGR frame of the window's client
area at any size; positions come back in that frame's pixels.

The game's UI scales with the window: at 1280x720 it is 1.0. In a window of another shape a box stretches with it, while
a text or an icon keeps its proportions and gets as big as one side allows: at 800x600 anything from 0.62 to 0.83."""
import functools
import json
import os
import re
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from . import camera, layout

ASSETS = Path(__file__).resolve().parent.parent / "assets"
REF_W, REF_H = 1280, 720
GLYPH = (12, 16)            # (w, h) a glyph is compared at


def load(path, how=cv2.IMREAD_COLOR):
    """A picture of the app's. OpenCV itself can't open one if there is a letter like é in the name of the user's folder."""
    return cv2.imdecode(np.fromfile(path, np.uint8), how)


def ui_scale(img) -> float:
    h, w = img.shape[:2]
    return min(w / REF_W, h / REF_H)


def stretch(img) -> float:
    """How far a window is from the shape of a 1280x720 one: 1.0 is the same, 1.33 for a 4:3 one."""
    h, w = img.shape[:2]
    return max(w / REF_W, h / REF_H) / ui_scale(img)


# ---------------------------------------------------------------- money ($239,223 under the base bar)

def green_text(img, exact=False, least=150):
    """Mask of the HUD's bright green pixel font (money, unit prices). exact: only the very green of the money, which has
    hardly any red in it. The fir tree on the Christmas maps is bright green, too, and stands right behind the money. least: how bright it is."""
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    if exact:
        return ((g > 150) & (5 * r < g) & (5 * b < 2 * g)).astype(np.uint8)
    return ((g > least) & (g - r > 7 * least // 15) & (g - b > 4 * least // 15)).astype(np.uint8)


def _glyph_boxes(mask, s, stretched=1.0):
    """Glyph-sized blobs as (x, y, w, h), left to right. stretched: how far the window is from the usual shape. On an upright monitor the money goes
    by the height, so it is much larger there than the rest."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if (8 if layout.now.touch else 9) * s <= h <= max(34, 18 * stretched) * s and w <= 1.6 * h and area >= 12 * s * s:
            out.append((int(x), int(y), int(w), int(h)))
    return sorted(out)


def _lines(boxes):
    """Boxes grouped into text lines: same height band, small gaps."""
    lines = []
    for bx in sorted(boxes, key=lambda b: (b[1] + b[3] / 2, b[0])):
        cy = bx[1] + bx[3] / 2
        for ln in lines:
            ly = ln[0][1] + ln[0][3] / 2
            if abs(cy - ly) <= ln[0][3] * 0.35 and abs(bx[3] - ln[0][3]) <= ln[0][3] * 0.3:
                ln.append(bx)
                break
        else:
            lines.append([bx])
    out = []
    for ln in lines:
        ln.sort()
        # split where the gap is wider than a glyph
        cur = [ln[0]]
        for b in ln[1:]:
            p = cur[-1]
            if b[0] - (p[0] + p[2]) > 2.0 * p[3]:
                out.append(cur)
                cur = [b]
            else:
                cur.append(b)
        out.append(cur)
    return out


def _norm(mask, box):
    x, y, w, h = box
    g = mask[y:y + h, x:x + w].astype(np.float32)
    return cv2.resize(g, GLYPH, interpolation=cv2.INTER_AREA).ravel()


class MoneyReader:
    """Reads '$12,345' from the HUD by matching each glyph against glyphs cut from real frames
    (assets/glyphs.json, built by tools/build_glyphs.py)."""

    def __init__(self, path=ASSETS / "glyphs.json"):
        self.labels, self.vecs, self.aspects = [], None, None
        if Path(path).exists():
            data = json.loads(Path(path).read_text())
            self.labels = [d["c"] for d in data]
            self.vecs = np.array([d["v"] for d in data], np.float32)
            self.aspects = np.array([d["a"] for d in data], np.float32)

    def classify(self, mask, box):
        if self.vecs is None:
            return "?", 0.0
        v = _norm(mask, box)
        a = box[2] / box[3]
        d = np.abs(self.vecs - v).mean(axis=1) + 0.6 * np.abs(self.aspects - a)
        i = int(d.argmin())
        return self.labels[i], float(d[i])

    def find_line(self, img, region=(0.25, 0.0, 0.75, 0.40), exact=False, behind=False):
        """(mask, boxes, offset) of the money line: the green line that starts with '$'. behind: there may be something green
        to the left of that as well."""
        h, w = img.shape[:2]
        x0, y0, x1, y1 = int(region[0] * w), int(region[1] * h), int(region[2] * w), int(region[3] * h)
        crop = img[y0:y1, x0:x1]
        mask = green_text(crop, exact)
        s = ui_scale(img)
        best = None
        for ln in _lines(_glyph_boxes(mask, s, stretch(img))):
            for i, box in enumerate(ln if behind else ln[:1]):
                c, d = self.classify(mask, box)
                if c == "$" and d <= 0.35 and (best is None or len(ln) - i > len(best)):
                    best = ln[i:]
        return mask, best, (x0, y0)

    below = False               # whether the last picture showed less than nothing: then there is a minus in front of the $

    def read(self, img):
        """The money on screen, or None when it can't be read. Every letter of the font is equally wide, so a digit that
        got lost leaves a hole. That is None as well: a part of the number must not pass for all of it. And so is money below zero."""
        self.below = False
        for behind in (False, True):                 # with something green behind it: a fir tree, or a wall of light
            for exact in (True, False):              # a screen with other colours can make it another green
                mask, line, (x0, _) = self.find_line(img, exact=exact, behind=behind)
                number = self.number(mask, line, middle=img.shape[1] / 2 - x0 if behind else None) if line else None
                if number is not None:
                    self.below = self._minus(img[:mask.shape[0]], line[0], x0)
                    return None if self.below else number
        return None

    @staticmethod
    def _minus(img, dollar, x0):
        """Whether there is a minus right in front of the $. The bar over an enemy is green as well, but its end is longer or shorter, or
        higher up."""
        x, y, w, h = dollar
        left = max(0, x0 + x - round(1.2 * w))
        n, _, stats, _ = cv2.connectedComponentsWithStats(green_text(img[y:y + h, left:x0 + x]), connectivity=8)
        return any(0.45 * w < wide < 0.75 * w and 0.1 * h < high < 0.35 * h and 0.4 * h < top + high / 2 < 0.7 * h
                   and x0 + x - left - at - wide < 0.35 * w and at > 0 for at, top, wide, high, _ in stats[1:].tolist())

    def number(self, mask, line, comma=True, middle=None):
        """The number on a line that starts with $, with a comma in front of every three digits or without any. middle: where
        the middle of that text has to be. Then what doesn't look a lot like a digit doesn't matter: if it was one, the rest
        is too far left."""
        x, _, w, high = line[0]
        step, end, place, digits, commas, seen = w * 13 / 12, x + w, 0, {}, set(), []
        for box in self._after(mask, line[0], step, middle is not None):
            c, d = ("", 0.0) if box[3] < 0.7 * high else self.classify(mask, box)              # "": a comma
            if not c or middle is None or d <= 0.28 and c.isdigit():
                seen.append((box[0] + box[2], c, d))
        # a small $ can be too narrow by a quarter. So it goes by those that stand next to each other
        ends = [end, *(right for right, c, _ in seen if c)]
        near = [b - a for a, b in zip(ends, ends[1:]) if 0.8 * step < b - a < 1.4 * step]
        step = sum(near) / len(near) if near else step
        for right, c, d in seen:
            if not c:
                commas.add(place + 1)
                continue
            place, end = place + round((right - end) / step), right
            if d > 0.35 or not c.isdigit() or place in digits:
                return None
            digits[place] = c
        last = max(digits, default=0)
        due = {p for p in range(1, last + 1) if comma and (last - p) % 4 == 3}          # $1,234,567
        if not last or 1 in due or digits.keys() | due != set(range(1, last + 1)) or digits.keys() & due or commas - due:
            return None
        if middle is not None and abs((x + end) / 2 - middle) > 0.3 * step:
            return None
        return int("".join(digits[p] for p in sorted(digits)))

    @staticmethod
    def _after(mask, dollar, step, behind=False):
        """The boxes of what follows the $ on its line, from left to right. Digits that touch are cut apart. behind: what
        goes on above or below the line is behind it. The letters have a black edge, so they don't touch that."""
        x0, y0, w0, h0 = dollar
        end, top, low = x0 + w0, max(0, y0 - h0 // 4), y0 + h0 + h0 // 2
        if end >= mask.shape[1]:                         # the picture ends there
            return
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask[top:low, end:end + int(13 * step)], connectivity=8)
        for x, y, w, h, _ in sorted((x + x0 + w0, y + top, w, h, area) for x, y, w, h, area in stats[1:n].tolist()):
            if behind and (y <= top or y + h >= low):
                continue
            comma = 0.3 * h0 <= h < 0.7 * h0 and w <= 0.7 * w0 and y > y0 + 0.5 * h0
            if h < 0.7 * h0 and not comma:               # something else that is green
                continue
            if x - end > 2.2 * step:
                break
            parts = 1 if comma else max(1, round((w + step - w0) / step))
            for i in range(parts):
                yield (round(x + i * step), y, w - round((parts - 1) * step), h)
            if not comma:
                end = x + w


# ---------------------------------------------------------------- what a unit costs ($600 on its card)

# the digits of the game's font, 8 rows of 8 dots each
DIGITS = {0: (56, 76, 198, 198, 198, 100, 56, 0), 1: (24, 56, 24, 24, 24, 24, 126, 0), 2: (124, 198, 14, 60, 120, 224, 254, 0),
          3: (126, 12, 24, 60, 6, 198, 124, 0), 4: (28, 60, 108, 204, 254, 12, 12, 0), 5: (252, 192, 252, 6, 6, 198, 124, 0),
          6: (60, 96, 192, 252, 198, 198, 124, 0), 7: (254, 198, 12, 24, 48, 48, 48, 0),
          8: (120, 196, 228, 120, 158, 134, 124, 0), 9: (124, 198, 198, 126, 6, 12, 120, 0)}
DOLLAR = (16, 124, 208, 124, 22, 252, 16, 0)
SLOT = 1.475                # from one unit's price box to the next one, in widths of it
CARD, BLANK, SAME = (36, 24), 10, 0.55       # (w, h) the picture on a card is compared at, how bright one that hasn't come up yet
#                                              is at most, and from where on two of them show the same unit: it's 0.76 and more, else up to 0.28
UNSURE = {"endo": 0.3, "endo_tree": 0.45}    # from here on it may be one that came with the app all the same: half of an Endo covered it's 0.3 to
#                             0.46, and in a window 640 wide 0.42 and more. Two units it learned about can be this much alike (up to 0.48), so
#                             not for those. And a Shadow Freddy or a Toy Freddy is up to 0.37 like the tree
KEPT = 12                   # so many pictures of units that it has learned about are kept at most


class PriceReader:
    """Reads the price at the bottom of every unit card. In a small window its letters are only 5 pixels wide, so it compares
    them with the dots they are made of, and not with pictures of them. And it knows some units by the picture above that."""
    stuck = set()               # files with a wrong picture that couldn't be deleted. No window looks at them any more

    def __init__(self, folder=None):
        self.letters = {}                   # how blurred -> what $ and the digits look like then, a dot being 2 pixels wide
        self.known = [self._plain(load(ASSETS / "boosters" / f"{name}.png").astype(np.float32)) for name in UNSURE]
        self.folder, self.learned = folder, []                 # where it keeps the pictures it learns, and those: (as in known, its file)
        self.seen, self.past = {}, []       # the files as they were when it looked last, and what it had learned until another window forgot it
        self._look()

    def _look(self):
        """The other windows save and delete pictures in that folder as well, so it opens them again when something has changed there."""
        if not self.folder:
            return
        try:
            with os.scandir(self.folder) as files:
                now = {Path(f.path): (f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.name.endswith(".png")}
        except OSError:
            if os.path.exists(self.folder):              # it's there, but can't be opened right now
                return
            now = {}
        now = {path: now[path] for path in sorted(now.keys() - self.stuck)[:KEPT]}
        if now == self.seen:
            return
        self.past += [plain for plain, path in self.learned if path and path not in now]
        before = {path: plain for plain, path in self.learned if path}
        self.learned = [one for one in self.learned if not one[1]]
        for path in now:
            try:
                plain = self._saved(path)
            except OSError:                              # another one is writing it, say: the next time, then. Until then
                now[path] = None                         # what it knew of it holds
                if path in before:
                    self.learned.append((before[path], path))
                continue
            if plain is not None and not self._alike(plain, self.known):
                self.learned.append((plain, path))
        self.seen = now

    def _saved(self, path):
        """The picture in that file, as in known, or None if it is none of those."""
        try:
            picture = load(path)
        except cv2.error:
            return None
        if picture is None or picture.shape != (*CARD[::-1], 3) or picture.max(axis=2).mean() < BLANK:
            return None
        return self._plain(picture.astype(np.float32))

    def read(self, img):
        """{"1": 600, "2": 1000, ...}, one for every unit in the hotbar, with None where the number can't be read. A slot
        without a unit is left out. Empty when the hotbar isn't there."""
        low, row = self.cards(img)
        cost = {slot: box and self._price(low[box[1]:box[1] + box[3], box[0]:box[0] + box[2]]) for slot, box in row.items()}
        return cost if any(cost.values()) else {}

    def boosters(self, img):
        """{"1": False, "2": True, ...}: whether the unit on that card hits nobody, and only makes those around it stronger. None
        as long as its picture isn't there: that comes up some seconds after the price. And None if it can't tell, because something
        covers a part of it or the window is very small."""
        self._look()
        low, row = self.cards(img)
        return {slot: box and self._boosts(self.picture(low, box)) for slot, box in row.items()}

    def cards(self, img):
        """The part of the picture with the hotbar, and where the price box of every unit is in it."""
        low, s = img[int(0.65 * img.shape[0]):], ui_scale(img)
        if not layout.now.touch or img.shape[1] >= layout.NARROW * img.shape[0]:
            return low, self._row(self._boxes(green_text(low)), low, s)
        # there the bar is so small that a frame can be thinner than a pixel, and darker. And the number in it is no frame
        rows = [self._row([box for box in self._boxes(green_text(low, least=least)) if box[3] >= 8], low, s) for least in (150, 100)]
        return low, max(rows, key=lambda row: sum(map(bool, row.values())))

    def places(self, img):
        """{"1": (x, y), ...}: where to tap for the unit in a slot, on its picture above the price. Only for those whose price can be
        seen."""
        low, row = self.cards(img)
        above = img.shape[0] - low.shape[0]
        return {slot: (box[0] + box[2] // 2, above + box[1] - round(1.6 * box[3])) for slot, box in row.items() if box}

    @staticmethod
    def picture(low, box):
        """What is on the card above its price box, or None if there is nothing above it."""
        x, y, w, _ = box
        part = low[max(0, y - round(0.68 * w)):max(0, y - round(0.04 * w)), x + round(0.02 * w):x + round(0.98 * w)]
        return cv2.resize(part, CARD, interpolation=cv2.INTER_AREA).astype(np.float32) if part.size else None

    @staticmethod
    def _covered(img, low, box):
        """Whether another app is known to be in front of that picture. On a phone one can be: a message, or the bubble of a chat."""
        x, y, w, _ = box
        y += len(img) - len(low)
        return any(x0 < x + w and x < x1 and y0 < y and y - 0.68 * w < y1 for x0, y0, x1, y1 in layout.others_on(img) or ())

    def plain(self, img, slot):
        """The picture on that slot's card as it gets compared, or None while there is none: no card, or it hasn't come up yet."""
        low, row = self.cards(img)
        picture = self.picture(low, row[slot]) if row.get(slot) else None
        return None if picture is None or picture.max(axis=2).mean() < BLANK else self._plain(picture)

    @staticmethod
    def _plain(picture):
        """The same, however bright it is and however strong its colours are."""
        out = picture - picture.mean(axis=(0, 1))
        return out / max(1e-6, float(np.linalg.norm(out)))

    @staticmethod
    def _alike(plain, others, limit=SAME):
        return any(float((plain * it).sum()) > limit for it in others)

    def _boosts(self, picture):
        if picture is None or picture.max(axis=2).mean() < BLANK:
            return None
        plain = self._plain(picture)
        if self._alike(plain, [*self.known, *(it for it, _ in self.learned)]):
            return True
        return None if any(self._alike(plain, [it], least) for it, least in zip(self.known, UNSURE.values())) else False

    def learn(self, img, slot):
        """The unit in that slot only makes others stronger, so its picture is one to know from now on, also after a restart. Whether it
        could be seen. When the others look the same, something is in front of all of them."""
        self._look()
        low, row = self.cards(img)
        pictures = {key: self.picture(low, box) for key, box in row.items() if box}
        picture = pictures.pop(slot, None)
        if picture is None or picture.max(axis=2).mean() < BLANK:
            return False
        if self._boosts(picture):
            return True
        plain, path = self._plain(picture), None
        if self._alike(plain, [self._plain(other) for other in pictures.values() if other is not None]) or self._covered(img, low, row[slot]):
            return False
        try:
            if self.folder and len(list(self.folder.glob("*.png"))) < KEPT:
                self.folder.mkdir(parents=True, exist_ok=True)
                data = cv2.imencode(".png", picture.round().astype(np.uint8))[1].tobytes()
                file = self.folder / f"{zlib.crc32(data):08x}.png"
                file.write_bytes(data)
                path, self.seen[file] = file, None       # so it notices when another window deletes it
                self.stuck.discard(file)
        except OSError:                                  # a full disk, say: then it knows that one until it is closed
            pass
        self.learned.append((plain, path))
        return True

    def forget(self, img, slot):
        """The unit in that slot is none of those after all, so every picture of it in the folder was wrong, whichever window saved it.
        Whether there was one, also if another window has forgotten it before."""
        low, row = self.cards(img)
        picture = self.picture(low, row[slot]) if row.get(slot) else None
        if picture is None:
            return False
        self._look()
        plain = self._plain(picture)
        was = self._alike(plain, [*self.past, *(it for it, _ in self.learned)])
        self.learned = [one for one in self.learned if not self._alike(plain, [one[0]])]
        try:
            files = list(self.folder.glob("*.png")) if self.folder else []
        except OSError:
            files = []
        for path in files:
            try:
                saved = self._saved(path)
            except OSError:
                continue
            if saved is not None and self._alike(plain, [saved]):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    self.stuck.add(path)
        return was

    @staticmethod
    def _boxes(mask):
        """(x, y, w, h) of what is outlined in green. The frame of a card can be green as well, like those of the first units
        everybody has, and it touches the box with the price. That box is the part of the two that goes down the furthest."""
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, 3), np.uint8))
        out = _outlines(mask, 3)
        n, parts, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for i, (x, y, w, h, _) in enumerate(stats[1:].tolist(), 1):
            if w < 14 or h < 8 or w >= 1.8 * h:
                continue
            part = parts[y:y + h, x:x + w] == i
            foot = np.flatnonzero(part[-2:].any(axis=0))
            x0, x1 = int(foot[0]), int(foot[-1])
            sides = part[:, x0:x0 + 2].any(axis=1) & part[:, max(0, x1 - 1):x1 + 1].any(axis=1)
            high = h if sides.all() else int(sides[::-1].argmin())             # as far up as both of its sides go
            wide = x1 - x0 + 1
            if high >= 4 and len(foot) > 0.9 * wide and 1.8 * high <= wide <= 5.5 * high:
                out.append((x + x0, y + h - high, wide, high))
        return out

    @staticmethod
    def _row(boxes, img, s):
        """{"1": its price box, ...} out of everything that is outlined in green: as large as each other, side by side, and
        each in the place of a slot. The hotbar is in the middle of the window, and shows the slots without a unit as well:
        black. None when there is a unit whose price is covered by something. One of the boxes can look wider than it is: the frame of
        its card touches it. And one can be missing: what is on the picture of its unit goes down to it, and breaks its frame where that is only a
        pixel thin, or is as green as that. The most that are side by side count: what is left of a box below such a frame looks like one, too."""
        middle, rows = img.shape[1] / 2, []
        for x, y, w, h in boxes:
            row = [b for b in boxes if abs(b[1] - y) <= 2 * s and abs(b[2] - w) <= 0.1 * w and abs(b[3] - h) <= 3 * s]
            _, top, wide, high = np.median(row, axis=0).tolist()
            for slots in (5, 4, 6):
                place = lambda slot: middle + (slot - (slots + 1) / 2) * SLOT * wide
                at = {round((b[0] + b[2] / 2 - middle) / (SLOT * wide) + (slots + 1) / 2): b for b in row}
                if not all(1 <= slot <= slots and abs(b[0] + b[2] / 2 - place(slot)) < 0.12 * w for slot, b in at.items()):
                    continue
                for slot in range(1, slots + 1):
                    left, right = int(place(slot) - 0.4 * wide), int(place(slot) + 0.4 * wide)          # without the frame that an empty one has
                    if slot not in at and (img[max(0, int(top - 2.8 * high)):int(top - high / 2), left:right] > 60).any(axis=2).mean() > 0.02:
                        at[slot] = PriceReader._between(img, place(slot), *map(round, (top, wide, high)))
                if sum(map(bool, at.values())) > 1 or len(at) == 1:
                    rows.append((len(row), {str(slot): at[slot] for slot in sorted(at)}))
                    break
        return max(rows, key=lambda one: one[0], default=(0, {}))[1]

    @staticmethod
    def _between(img, middle, y, w, h):
        """The box that has to be there, going by the others, or None unless both of its sides are: nothing that is on a picture reaches them."""
        near = max(2, round(0.06 * w))
        left = max(0, round(middle - w / 2) - near)
        green = green_text(img[y:y + h + 2, left:left + w + 2 * near], least=100)
        lines = np.flatnonzero(green[:h - 1].mean(axis=0) > 0.8)
        if not len(lines) or lines[0] > 2 * near or lines[-1] < w - 1:
            return None
        lower = np.flatnonzero(green[h - 3:, lines[0]:lines[-1] + 1].mean(axis=1) > 0.8)          # the others can be a row higher or lower
        y += int(lower[-1]) - 2 if len(lower) else 0
        return left + int(lines[0]), y, int(lines[-1] - lines[0]) + 1, h

    def _price(self, box):
        """The number in a price box: $ and what follows it, every letter as wide as the others. It is always a multiple of 50."""
        h, w = box.shape[:2]
        edge, side = max(2, round(h / 7)), max(2, round(0.08 * w))
        b, g, r = cv2.split(box[edge:-edge, side:-side].astype(np.float32))
        light = (g - cv2.max(b, r)).clip(0)
        if min(light.shape) < 4 or light.max() < 80:
            return None
        lit = np.flatnonzero(light.max(axis=0) > 0.4 * light.max())
        wide = {n: (lit[-1] - lit[0] + 1) / (n - 1 / 8) for n in range(3, 8)}            # a letter with the space after it
        found = [self._read_as(light, lit[0], n, f * one) for n, one in wide.items() if (0.1 if layout.now.touch else 0.115) * w < one < 0.16 * w for f in (0.97, 1, 1.03)]
        like, sure, number = max(found, default=(0, 0, 0))
        return number if number >= 50 and (like > 0.6 and sure > 0.1 or like > 0.705 and sure > 0.06) else None

    def _read_as(self, light, left, n, wide):
        """(how much it looks like that, how much less the next best digit does, the number) if it is n letters that begin
        there, each that wide with the space after it."""
        up = 16 / wide
        big = np.pad(cv2.resize(light, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC if up > 1 else cv2.INTER_AREA), 4)
        if big.shape[0] < 18:
            return 0, 0, 0
        looks = np.stack([cv2.matchTemplate(big, letter, cv2.TM_CCOEFF_NORMED) for letter in self._letters(max(1, round(up)))])
        best, start = (0, None), round(left * up) + 2
        for x in range(max(0, start - 3), min(start + 4, looks.shape[2] - 16 * (n - 1))):
            at = looks[:, :, x:x + 16 * n:16].copy()         # letter, height, place
            at[2:, :, -1] = at[2:6, :, -2] = at[7:, :, -2] = -1                       # it ends with 00 or 50
            like = at[0, :, 0] + at[1:, :, 1:].max(axis=0).sum(axis=1)
            y = int(like.argmax())
            if like[y] > best[0]:
                best = like[y], at[1:, y, 1:]
        if best[1] is None:
            return 0, 0, 0
        first, second = np.sort(best[1], axis=0)[:-3:-1]
        return best[0] / n, (first - second).min(), int("".join(map(str, best[1].argmax(axis=0))))

    def _letters(self, blur):
        if blur not in self.letters:
            self.letters[blur] = []
            for rows in (DOLLAR, *DIGITS.values()):
                dots = np.array([[row >> (7 - x) & 1 for x in range(8)] for row in rows], np.float32)
                big = np.kron(np.pad(dots, ((3, 2), (3, 2))), np.ones((2, 2), np.float32))
                self.letters[blur].append(cv2.blur(big, (blur, blur))[4:-4, 4:-4])
        return self.letters[blur]


# ---------------------------------------------------------------- wave (Wave 4/15, or Wave 133/∞ on Endless)

class WaveReader:
    """Reads the wave counter over the base bar: first it looks for the word Wave, then what stands in each place after it. In
    a game in another language there is another word, so then it looks for the / and what stands on both sides of it. Only
    the letters and their black edge count. What is behind them can be as white as they are, like a lamp or a wall of tiles.
    They look like those in a window 720 high (assets/wave.png, built by tools/build_glyphs.py)."""
    LETTERS = "0123456789/∞Wave"
    STEP, EDGE = 18.55, 3                   # so many pixels from one letter to the next, and to the left of each in its picture
    FAR, NEARLY = 0.12, 0.25                # what differs by more isn't read. Up to the second it can be a letter all the same
    SIZES = sorted((k / 100 for k in range(60, 107)), key=lambda k: abs(k - 1))     # in a narrow window the text is smaller
    WORDS = 1.5, 14                         # how long the word can be in another language, with the space after it

    def __init__(self):
        letters = np.hsplit(self._light(load(ASSETS / "wave.png", cv2.IMREAD_GRAYSCALE)), len(self.LETTERS))
        (self.high, self.wide), begins = letters[0].shape, [round(i * self.STEP) for i in range(4)]
        word = np.zeros((self.high, self.wide + begins[-1]), np.float32)
        for x, letter in zip(begins, letters[-4:]):
            word[:, x:x + self.wide] = np.maximum(word[:, x:x + self.wide], letter)
        self.word = self._with_edge(word)
        self.slash = self._with_edge(letters[self.LETTERS.index("/")])
        self.letters, self.where = (np.array(them).reshape(len(them), -1) for them in zip(*map(self._with_edge, letters[:-4])))
        self.size = 1.0                     # how large it was the last time, compared with what the window's height allows
        self.before = self.after = None     # how long the word is, in letters and with the space, and what stood from the / on, as soon as
        #                                     that is known

    @staticmethod
    def _light(grey):
        return ((grey.astype(np.float32) - 60) / 140).clip(0, 1)

    @staticmethod
    def _with_edge(letter):
        """A letter, and where it or its edge is. The edge is 2.5 pixels wide in every window, so this is what is left of it in
        a very large one."""
        where = cv2.dilate((letter > 0.3).astype(np.float32), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        return letter * where, where

    def read(self, img):
        """(wave, waves this night has); None in place of the second is Endless. None when no counter is on screen."""
        (h, w), side = img.shape[:2], max(0, int(img.shape[1] / 2 - 12 * self.STEP * img.shape[0] / REF_H))
        top, low = (int(round(at * h, 6)) for at in layout.now.waves)
        b, g, r = cv2.split(img[top:low, side:w - side])
        grey = cv2.min(cv2.min(b, g), r)
        for size in (self.size, *self.SIZES):
            got = self._read_at(grey, [at * h - top for at in layout.now.slash], size * h / REF_H)
            if got:
                self.size, self.after = size, f"/{got[1] or '∞'}"
                return got
        return None

    def nearest(self, img):
        """For a report about a counter that it can't read: what comes closest to the word and to the /, how large that is and where. It also looks for
        smaller and larger ones here."""
        (h, w), said = img.shape[:2], []
        top, low, left, right = round(layout.now.waves[0] * h), round(layout.now.waves[1] * h), round(0.2 * w), round(0.8 * w)
        grey = img[top:low, left:right].min(axis=2)
        for name, letter in ("Wave", self.word), ("/", self.slash):
            tried = []
            for size in np.arange(0.4, 1.6, 0.04):
                s = size * h / REF_H
                part = cv2.resize(grey, None, fx=1 / s, fy=1 / s, interpolation=cv2.INTER_AREA if s > 1 else cv2.INTER_LINEAR)
                far, x, y = self._best(self._light(part), *letter)
                tried.append((far, size, (left + x * s) / w, (top + y * s) / h))
            said.append("{} fits {:.2f} at {:.2f}, {:.2f} {:.2f}".format(name, *min(tried)))
        return "; ".join(said)

    def _read_at(self, grey, middles, s):
        """The same if the letters are s times as large as in a window 720 high. The text is in the middle of the window, so
        where it begins tells how long it is. middles: between which heights its own middle can be. What is above it is as high in
        every window, so in a large one it is further up."""
        side = max(0, int(grey.shape[1] / 2 - 11 * self.STEP * s))
        part = self._light(cv2.resize(grey[:, side:grey.shape[1] - side], None, fx=1 / s, fy=1 / s,
                                      interpolation=cv2.INTER_AREA if s > 1 else cv2.INTER_LINEAR))
        middle = part.shape[1] / 2
        left = max(0, int(middle - 6.5 * self.STEP))
        begins = part[:, left:int(middle - 4 * self.STEP) + self.word[0].shape[1]]
        if begins.shape[0] < self.high or begins.shape[1] < self.word[0].shape[1]:
            return None
        places = np.lib.stride_tricks.sliding_window_view(part, (self.high, self.wide))
        far, x, y = self._best(begins, *self.word)
        if far <= self.FAR:
            x += left
            got = self._numbers("".join(self._letter(places, x + round(i * self.STEP), y)
                                        for i in range(5, round(2 * (middle - x - self.EDGE) / self.STEP))))
            if got:
                self.before = 5
                return got
        top, low = (max(0, round(at / s - self.high / 2)) for at in middles)
        left = max(0, int(middle - 1.5 * self.STEP))     # with up to three digits on both sides it can't be further to the left
        far, x, y = self._best(part[top:low + self.high, left:int(middle + 9 * self.STEP)], *self.slash)
        return self._around(part, places, x + left, y + top) if far <= self.FAR else None

    def _around(self, part, places, x, y):
        """What stands on both sides of a /, where the word before it is another one."""
        text, whole = "/", True
        for way in (1, -1):
            for i in range(1, 5):
                at = x + way * round(i * self.STEP)
                letter = self._letter(places, at, y) if i < 4 else " "
                if letter in "/? " or letter == "∞" and (way < 0 or i > 1):
                    free = self._is_free(part, at, y)
                    if letter == "?" and not free and text[text.index("/"):] != self.after:
                        return None                      # maybe a digit in another size: 15/15 without the outer two is 5/1. But with the
                    #                                      same after the / as before, the word would be longer than it was, too
                    whole &= free
                    break
                text = text + letter if way > 0 else letter + text
        ends = x + self.EDGE + (len(text) - text.index("/")) * self.STEP
        begins = part.shape[1] - ends                    # it is in the middle, so this is where the word begins
        before = (ends - begins) / self.STEP - len(text)
        # Something plain in front of a digit looks like no digit at all. Then the word isn't where it has to be.
        whole &= not self._is_free(part, x - round((text.index("/") + 2) * self.STEP), y, 6)
        whole &= self._is_free(part, round(begins - self.EDGE - self.STEP), y)
        if not self.WORDS[0] < before < self.WORDS[1] or not whole and abs(before - (self.before or 0)) > 0.3:
            return None
        got = self._numbers(text)
        self.before = before if got else self.before
        return got

    @staticmethod
    def _numbers(text):
        got = re.fullmatch(r"(\d{1,3})/(\d{1,3}|∞)", text)
        return got and (int(got[1]), None if got[2] == "∞" else int(got[2]))

    @staticmethod
    def _best(part, letter, where):
        """(how far off it is, x, y) for the place where that is the most like what is there."""
        if part.shape[0] < letter.shape[0] or part.shape[1] < letter.shape[1]:
            return 1.0, 0, 0
        far = cv2.matchTemplate(part * part, where, cv2.TM_CCORR) - 2 * cv2.matchTemplate(part, letter, cv2.TM_CCORR)
        least, _, (x, y), _ = cv2.minMaxLoc(far)
        return (least + (letter * letter).sum()) / where.sum(), x, y

    def _is_free(self, part, x, y, side=3):
        """Whether no letter stands there. It would be white with a black edge, whatever is behind it. side: so many pixels on
        both sides of the place don't count, because the next letter can reach into them."""
        place = part[y:y + self.high, max(0, x + self.EDGE + side):max(0, x + self.EDGE + 19 - side)]
        return not place.size or place.std() < 0.2

    def _letter(self, places, x, y):
        """What stands there: a digit, / or ∞, a ? for what could be one of them, or a space for anything else."""
        at = places[max(0, y - 1):y + 2, max(0, x - 1):max(0, x + 2)].reshape(-1, self.letters.shape[1])
        far = (at * at) @ self.where.T - 2 * at @ self.letters.T + (self.letters ** 2).sum(axis=1)
        far = (far / self.where.sum(axis=1)).min(axis=0, initial=1)
        return self.LETTERS[int(far.argmin())] if far.min() <= self.FAR else "?" if far.min() <= self.NEARLY else " "


# ---------------------------------------------------------------- buttons and screens

# The buttons of the end screen stand side by side and are as big as each other: green ones to play on, and a red one for the lobby at the right.
# Which of the green ones is Play Again is read off it: on January 2, 2027 alone the game moved it twice, and what stands beside it is as green but
# leads to another night.
END_ROW = 0.2, 0.76, 0.8, 0.91                   # the part of the window where they are: its left side, top, right side and bottom,
END_WIDE, END_HIGH = (0.085, 0.165), (0.042, 0.09)       # and so big is each
PLAY_AGAIN = 111, (0x7e06003c0c0c0007807e0780c303, 0x618600c30330001861801860c3c3, 0x7e0600ff00c0001fe19e1fe0c333,
                   0x600600c300c0001861861860c30f, 0x6007e0c300c0001860781860c303)        # the words in their font, five rows of dots
SAYS_AGAIN = 0.45                                # so much has to look like that. On 27 real ones it was 0.64 to 0.96, and up to 0.22 for the others
# Where that can't be read, their places have to do, here as parts of the window: how far down their middle is, their width and height, and how far to
# the right Play Again and the one for the lobby are. Today those are three, and only on Christmas Endless two. The lower ones are from a few hours
# before: two after a lost night, and three after a won one. A server that was there then shows them for as long as somebody plays on it. And when the
# game can't go on on the same server, it still asks the question from before, with a YES where the first of those is.
ENDS = ((0.841, 0.1391, 0.0653, ((0.3443, 0.6557), (0.425, 0.575))),
        (0.84, 0.1156, 0.0556, ((0.425, 0.575), (0.5, 0.6316))))
SIZES = (1.0, 0.92, 1.08, 0.85, 1.16, 0.78, 1.25)


@dataclass
class Hit:
    x: int
    y: int
    w: int
    h: int
    score: float
    scale: float = 1.0                          # how big it is, compared with its picture from a 1280x720 window

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


@dataclass
class Ending:
    """What can be seen of an end screen's buttons."""
    again: Hit = None           # Play Again,
    lobby: Hit = None           # the red one,
    others: tuple = ()          # and the green ones that lead to another night


def ending(img) -> Ending:
    """The buttons of the end screen. In a match nothing green or red is that big there, or it stands alone and nothing can be read on it."""
    (h, w), green, red = img.shape[:2], [], []
    left, top, right, low = (int(part * (h if i % 2 else w)) for i, part in enumerate(END_ROW))
    parts = cv2.split(img[top:low, left:right])
    for colour, out in (1, green), (2, red):
        lit = _mostly(parts[colour], [part for i, part in enumerate(parts) if i != colour], 60, 255)
        for x, y, wide, high, _ in cv2.connectedComponentsWithStats(lit, connectivity=8)[2][1:].tolist():
            # what goes on at an edge is larger: the green tree on Christmas Endless, of which this shows a piece between its top and the hotbar
            if (END_WIDE[0] < wide / w < END_WIDE[1] and END_HIGH[0] < high / h < END_HIGH[1] and 0 < x < right - left - wide
                    and 0 < y < low - top - high):
                out.append(Hit(left + x, top + y, wide, high, 1.0))
    best, i = max(((_reads_again(img, box), i) for i, box in enumerate(green)), default=(0, 0))
    again = green[i] if best > SAYS_AGAIN else None
    for lobby in red:
        row = sorted((box for box in green if _same_row(box, lobby)), key=lambda box: box.x)
        if again in row:
            return Ending(again, lobby, tuple(box for box in row if box is not again))
        even = bool(row) and abs(row[0].center[0] + lobby.center[0] - w) < 0.02 * w            # as far to the left of the middle as to its right
        apart = (lobby.x - row[-1].x) / lobby.w if row else 0
        if again or not even and not (len(row) == 1 and apart < 1.8 and abs(row[0].center[0] - w / 2) < 0.02 * w):
            continue                                     # the last of these: the first of three is hidden
        # In another language, for instance. Of the three that morning, which were not as high, the first one was Play Next
        first = lobby.h > 0.0655 * (h - 58)
        if even and (first or len(row) > 1 or apart < 1.8):
            again = row[0 if first or len(row) == 1 else 1]
        return Ending(again, lobby, tuple(box for box in row if box is not again))
    at, lobby = _end_places(img), None
    if again is None and not layout.now.touch:           # one alone has to be where it always is. In the middle there is another one now, and on a
        #                                                  phone its place isn't known well enough to tell Play Next from it
        again = next((box for box in green if any(_is_about(box, yes) for yes, _ in at[:3])), None)
    if again is None:
        lobby = next((box for box in red if any(_is_about(box, no) for _, no in at)), None)
    return Ending(again, lobby)


def _end_places(img):
    """Where the two are that are always there, as [(Play Again, the way to the lobby)], the newest first: see ENDS."""
    h, w = img.shape[:2]
    return [tuple(Hit(int((x - wide / 2) * w), int((y - high / 2) * h), int(wide * w), int(high * h), 0.0) for x in two)
            for y, wide, high, both in ENDS for two in both]


def _reads_again(img, box):
    """How much the words on a button look like PLAY AGAIN, from 0 to 1."""
    b, g, r = (part.astype(np.int16) for part in cv2.split(img[box.y:box.y + box.h, box.x:box.x + box.w]))
    lit = np.clip(g - np.maximum(b, r), 0, 255).astype(np.uint8)
    _, pieces, about, _ = cv2.connectedComponentsWithStats((lit > 60).astype(np.uint8), connectivity=8)
    for i, (_, _, wide, high, _) in enumerate(about[1:].tolist(), 1):
        if wide > 0.8 * box.w or high > 0.8 * box.h:     # its outline
            lit[cv2.dilate((pieces == i).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0] = 0
    down, across = np.nonzero(lit > max(60, lit.max() / 2))
    if not down.size:
        return 0.0
    text, (wide, rows) = lit[down.min():down.max() + 1, across.min():across.max() + 1], PLAY_AGAIN
    if not 0.7 < text.shape[1] / text.shape[0] / (wide / 10) < 1.5:
        return 0.0                                       # two lines
    dots = np.repeat([[row >> (wide - 1 - x) & 1 for x in range(wide)] for row in rows], 2, axis=0)
    text = cv2.resize(text.astype(np.float32), dots.shape[::-1], interpolation=cv2.INTER_AREA)
    return float(np.corrcoef(text.ravel(), dots.ravel())[0, 1])


def _same_row(one, other):
    """Whether that is a button in the same row, to the right of the first one."""
    return (one.x + one.w < other.x and abs(one.y - other.y) < 0.15 * one.h and abs(one.w - other.w) < 0.1 * one.w
            and abs(one.h - other.h) < 0.2 * one.h)


def _is_about(box, want):
    """Whether a button is about there, and as big. On a phone the game stays clear of the camera on both sides, so there they are narrower and nearer
    to the middle: 0.86 times as wide on a Pixel 9."""
    least, off = (0.78, 0.35) if layout.now.touch else (0.88, 0.15)
    return (least < box.w / want.w < 1.12 and 0.85 < box.h / want.h < 1.18 and abs(box.center[0] - want.center[0]) < off * want.w
            and abs(box.center[1] - want.center[1]) < 0.4 * want.h)


def yes_places(img):
    """Where Play Again can be while it can't be seen, the newest place first."""
    return [yes for yes, _ in _end_places(img)]


def yes_place(img) -> Hit:
    """Where to press Play Again, whether it can be seen or not. Without any of the buttons that is a place on it in all of today's cases."""
    seen = ending(img)
    if seen.again:
        return seen.again
    if seen.lobby and seen.others:                       # one of three is hidden, and they are around the middle
        return replace(seen.lobby, x=round(1.5 * img.shape[1] - seen.lobby.center[0] - seen.others[0].center[0] - seen.lobby.w / 2))
    if seen.lobby:
        return next(yes for yes, no in _end_places(img) if _is_about(seen.lobby, no))
    today = yes_places(img)[:3]
    left = max(yes.x for yes in today)
    return replace(today[0], x=left, w=min(yes.x + yes.w for yes in today) - left)


def yes_button(img):
    """Play Again, known by its green outline and what stands on it, or None."""
    return ending(img).again


def again_count(img):
    """How many of the players have chosen Play Again: the small green 1/4 above that button, as a mask. None when nothing stands there, as when you
    are alone."""
    yes = yes_button(img)
    if yes is None:
        return None
    b, g, r = cv2.split(img[max(0, yes.y - yes.h):yes.y - yes.h // 6, yes.x:yes.x + yes.w])
    mask = _mostly(g, (b, r), 60, 255)
    return mask if cv2.countNonZero(mask) > 0.2 * yes.h else None


def is_same_count(a, b):
    """Whether the same stands there on both. One digit is a quarter of it at least."""
    if a is None or b is None or a.shape != b.shape:
        return False
    return cv2.countNonZero(a ^ b) < 0.06 * cv2.countNonZero(a | b)


def is_over(img):
    """Whether the end screen is there for sure: Play Again in its green outline, and the way to the lobby in a red one beside it."""
    seen = ending(img)
    return bool(seen.again and seen.lobby)


def _answers(img):
    """Play Again and the way to the lobby on an end screen: for each the channel of its colour, and the other two."""
    seen, again = ending(img), yes_place(img)
    for at, one in (again, 1), (seen.lobby or replace(again, x=img.shape[1] - again.x - again.w), 2):
        box = cv2.split(img[max(0, at.y - 3):at.y + at.h + 3, max(0, at.x - 3):at.x + at.w + 3])
        yield box[one], [c for i, c in enumerate(box) if i != one]


def yes_state(img):
    """What was answered to "Play Again?": "pressed" once YES is lit up. After a night it is Back To Lobby that is lit up at
    first: "waiting". On Endless neither ever is: "dim". On a very bright screen in HDR mode both can seem to be, but the one that is lit up
    is so in more places: at least 3.6 times as many for YES, 1.4 times for Back To Lobby."""
    yes, lobby = (cv2.countNonZero(_mostly(one, others, 180, 255)) / one.size for one, others in _answers(img))
    if max(yes, lobby) > 0.04:
        return "pressed" if yes > 2 * lobby else "waiting" if lobby > 1.25 * yes else "dim"
    return "dim"


# The plain backgrounds of Roblox's own boxes (BGR), how wide they can be, and where the middle of their X can be: from the
# left or the right edge, and from the top.
BOXES = [((61, 59, 58), (400,), ()),                     # lost connections, and maybe other questions
         ((48, 41, 39), (400,), ((42, 24), (-42, 24))),  # pop-ups, and questions such as whether you want to buy something
         ((31, 26, 25), (320, 480, 640), ((-34, 34),))]  # newer pop-ups. The game's end screen has a panel in this colour


def roblox_box(img):
    """A box of Roblox's own in front of the game, or None. ("popup", its X, None), or ("error", its white button, the
    error's number) when the connection is gone, with None for the button where there is only an OK. ("question", None, None)
    is any other: its white button could buy something. These boxes are in the middle, and have the same size in every
    window. Only where Windows shows all things bigger, they are bigger, too."""
    h, w = img.shape[:2]
    mid, half = h // 2, min(w // 2, 840)
    small = 0.72 if layout.now.touch else 0.97       # a tablet has less than a pixel for each of theirs once its picture is 720 high
    if h < 240:
        return None
    for colour, widths, crosses in BOXES:
        def plain(part, axis):
            """Where a whole line of it has the box's colour."""
            return cv2.inRange(part, tuple(c - 7 for c in colour), tuple(c + 7 for c in colour)).min(axis=axis) > 0
        band = plain(img[mid - 50:mid + 50, w // 2 - half:w // 2 + half], 0)
        left, right = band[:half][::-1], band[half:]     # by how far they are from the middle
        for start, end in reversed(_runs(left & right)):
            sizes = sorted(2 * end / wide for wide in widths if small < 2 * end / wide < 2.6)
            if not sizes or end - start < 12:
                continue
            a, b = int(8 * sizes[0]), int(14 * sizes[0])
            if left[end:end + a].all() or right[end:end + a].all():
                continue                                 # its two margins end where the box does, give or take a few pixels
            x, x1 = w // 2 - end, w // 2 + end
            rows = plain(img[:, x + a:x + b], 1) & plain(img[:, x1 - b:x1 - a], 1)
            y, y1 = next((run for run in _runs(rows) if run[1] > mid), (0, 0))
            if y > mid or y1 - y < 110 * sizes[0]:
                continue
            if not crosses:
                return _error(img[y:y1, x:x1], x, y)
            for size in sizes:
                for across, down in crosses:
                    side = int(28 * size)
                    left_of, above = (x if across > 0 else x1) + across * size - side / 2, y + down * size - side / 2
                    at = Hit(int(left_of), int(above), side, side, 1.0, size)
                    if _is_x(img[max(0, at.y):at.y + side, max(0, at.x):at.x + side]):
                        return "popup", at, None
            if len(widths) == 1:
                return "question", None, None
    return None


def _error(box, x, y):
    """What roblox_box says about a box in the colour of the errors, which is at x, y."""
    size = box.shape[1] / 400
    box = cv2.resize(box, (400, int(box.shape[0] / size)), interpolation=cv2.INTER_CUBIC if size < 1 and layout.now.touch else cv2.INTER_AREA)
    number = error_number(box)
    if number is None:
        return "question", None, None
    white = cv2.inRange(box, (235, 235, 235), (255, 255, 255))
    # Reconnect is the one at the right. On a screen in HDR mode the grey one beside it can be as white, and that leaves the game
    for bx, by, wide, high, _ in sorted(cv2.connectedComponentsWithStats(white, connectivity=4)[2][1:].tolist(), reverse=True):
        if 120 < wide < 240 and 28 < high < 46:
            if layout.now.touch and number == LOW_MEMORY:
                bx = 400 - bx - wide                         # the white one leaves the game, the one beside it goes on
            return "error", Hit(*(int(v) for v in (x + bx * size, y + by * size, wide * size, high * size)), 1.0, size), number
    return "error", None, number


LIST = 330, 350                 # Roblox's own list of players, when it is open: so many pixels from the right, and from the top for six of them
LIST_X, LIST_LIKE = (313, 73), 0.46                      # the middle of the X that closes it, from the right and from the top, and how much it has to
#                                 look like one. In 1200 pictures from reports, most of them made smaller, 88 with an open list have 0.52 to 0.9.
#                                 Where the four squares of a chequered wall meet there is an X, too, but much of that is light, and those lines are
#                                 thin. Everything else with so little light has 0.39 at most


def list_open(img, zoom=1.0):
    """Whether Roblox's list of players is open at the top right, by the X in its corner: that one is at the same place in every window and every
    language. zoom: how much larger than usual the system shows everything."""
    w, half, (right, down) = img.shape[1], 11 * zoom + 2, LIST_X
    x, y = w - right * zoom, down * zoom
    part, like = img[max(0, round(y - half)):round(y + half), max(0, round(x - half)):round(x + half)], _list_x(round(22 * zoom))
    if x < half or min(part.shape[:2]) < len(like):
        return False
    part = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY)
    _, best, _, (a, b) = cv2.minMaxLoc(cv2.matchTemplate(part, like, cv2.TM_CCOEFF_NORMED))
    here = part[b:b + len(like), a:a + len(like)]
    top, dark = int(here.max()), float(np.median(here))
    return best >= LIST_LIKE and dark <= 110 and top - dark >= 60 and (here > (top + dark) / 2).mean() <= 0.14


@functools.lru_cache(16)
def _list_x(size):
    """That X as a grey picture of so many pixels, with what is around it."""
    img = np.zeros((440, 440), np.uint8)
    for a, b in ((140, 300), (300, 140)):
        cv2.line(img, (140, a), (300, b), 255, 28, cv2.LINE_AA)
    return cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)


def manager(img):
    """Where SELL ALL of the Unit Manager is, or None while that isn't open: the list of all your units that the key F opens at the right, since
    January 2, 2027. Nothing else in the game has a pink frame that is so much wider than high."""
    h, w = img.shape[:2]
    left, top = w // 2, h // 2
    b, g, r = cv2.split(img[top:, left:])
    pink = (cv2.inRange(r, 120, 255) & cv2.compare(r, cv2.convertScaleAbs(b, alpha=1.1), cv2.CMP_GT)
            & cv2.compare(b, cv2.convertScaleAbs(g, alpha=1.25), cv2.CMP_GT))
    for x, y, wide, high, much in cv2.connectedComponentsWithStats(pink, connectivity=8)[2][1:].tolist():
        if wide > 0.05 * w and 3.4 < wide / high < 5.4 and much < 0.5 * wide * high and _framed(pink, x, y, wide, high) > 0.9:
            return Hit(left + x, top + y, wide, high, 1.0)
    return None


def manager_place(sell, shape):
    """What the Unit Manager covers, by where its SELL ALL is: x0, y0, x1, y1."""
    return sell.x - 1.35 * sell.w, sell.y - 12 * sell.h, shape[1], sell.y + 2.6 * sell.h


CROSS = np.abs(np.subtract.outer(np.arange(15), np.arange(15))) < 2
CROSS = (CROSS | CROSS[::-1]).astype(np.float32)         # two lines from corner to corner


def _is_x(part):
    """Whether there is an X on this piece of a box, and nothing else: a title could be there, too."""
    light = part.min(axis=2) if part.size else np.zeros((1, 1))
    ys, xs = np.nonzero(light > 135)
    if light.max() < 170 or not 0.4 * len(part) < np.ptp(xs) + 1 < 0.9 * len(part) or abs(np.ptp(xs) - np.ptp(ys)) > 0.15 * len(part):
        return False
    shape = (light > 135)[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    return np.corrcoef(cv2.resize(shape, (15, 15), interpolation=cv2.INTER_AREA).ravel(), CROSS.ravel())[0, 1] > 0.7


def _runs(flags):
    """Where the flags are set, as (start, end) from the first to the last."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


# The numbers Roblox has for a connection that is gone, a game it can't join and one it can't teleport to
ERRORS = *range(256, 330), *range(512, 620), *range(768, 780), *range(1024, 1040)
LOW_MEMORY = 292                        # no error yet: a phone or tablet is about to run out of memory. Its buttons are Keep Playing and Leave


def error_number(box):
    """The number in the line "(Error Code: 277)" on a box of Roblox's at its normal size, 400 pixels wide. None without
    that line: a box that asks whether you want to buy something looks the same."""
    gray = cv2.cvtColor(box, cv2.COLOR_BGR2GRAY)
    words = load(ASSETS / "error_code.png", cv2.IMREAD_GRAYSCALE)
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, words, cv2.TM_CCOEFF_NORMED))
    if score >= 0.58 and not layout.now.touch:           # on a phone the letters are 3 % narrower, so its digits aren't so far from the words
        number, clear = _error_digits(gray, x + 88, y, 4)
        return number if number in ERRORS and clear > 0.7 else _error_digits(gray, x + 88, y, 3)[0]
    # In another language it is still the last line, and all of it is in brackets. The number is between a colon and the
    # bracket at the end, or in Arabic the one at the beginning.
    light = gray[60:-60] > 90
    rows = np.flatnonzero(light.any(axis=1))
    if not len(rows):
        return None
    larger = _larger_number(gray[60:-60])
    if larger:
        return larger
    line = light[max(0, rows[-1] - 15):rows[-1] + 1]
    columns = np.flatnonzero(line.any(axis=0))
    a, b = columns[0], columns[-1] + 1
    if b - a < 60 or min(line[:, a:a + 4].any(axis=1).sum(), line[:, b - 4:b].any(axis=1).sum()) < 14:
        return None                                          # nothing else is as high and as narrow as a bracket
    for many in 3, 4:
        wide = round(8.26 * many)
        for x, before in ((b - 4 - wide, line[:, :b - 4 - wide][:, ::-1]), (a + 5, line[:, a + 6 + wide:])):
            number, score = _error_digits(gray, x, 60 + rows[-1] - 15, many)
            if number in ERRORS and score > 0.7 and _is_colon(before):
                return number
    return None


def _larger_number(text):
    """The same for somebody who has chosen larger letters in Roblox's settings. The box is as wide as with others then, only higher. How many
    digits there are and how large they are is told by the room they take, so that none is ever left out: 2771 isn't 771."""
    y0, y1 = _runs((text > 90).any(axis=1))[-1]
    line = text[y0:y1]
    if len(line) < 17:                                       # it is 16 rows high with letters of the usual size
        return None
    signs = [(a, b, _runs((line[:, a:b] > 90).any(axis=1))) for a, b in _runs((line > 125).any(axis=0))]
    if len(signs) < 5:                                       # two brackets, a colon and at least two digits, should others touch each other
        return None
    begin, end = signs[0], signs[-1]
    high = min(parts[-1][1] - parts[0][0] for _, _, parts in (begin, end))
    if high < 0.8 * len(line) or max(begin[1] - begin[0], end[1] - end[0]) > 0.4 * high:
        return None                                          # these are no brackets
    colons = [i for i, (a, b, parts) in enumerate(signs) if len(parts) == 2 and max(b - a, *(stop - start for start, stop in parts)) < 0.3 * high]
    if not colons:
        return None
    for digits, last in (signs[colons[-1] + 1:-1], True), (signs[1:colons[0]], False):       # in Arabic the number is at the beginning
        wide = (end[0] - digits[0][0] if last else digits[-1][1] - begin[1]) if digits else 0
        many = round(wide / high * 16 / 8.26 - 0.12)
        if many not in (3, 4) or len(digits) > many:
            continue
        tries = []
        for by in np.arange(0.95, 1.06, 0.025) * wide / (8.26 * many - 0.3):
            small = cv2.resize(line, None, fx=1 / by, fy=1 / by, interpolation=cv2.INTER_AREA)
            tries.append(_error_digits(small, round(end[0] / by - 8.26 * many if last else begin[1] / by), len(small) - 16, many))
        number, clear = max(tries, key=lambda one: one[1])
        if number in ERRORS and clear > 0.7:
            return number
    return None


def _error_digits(gray, x, y, many):
    """(the number that begins there, how much its least clear digit looks like one)"""
    digits, number, score = load(ASSETS / "error_digits.png", cv2.IMREAD_GRAYSCALE), 0, 1.0
    for k in range(many):
        left = x + round(8.26 * k)
        place = gray[max(0, y - 1):y + 16, max(0, left - 3):left + 11]
        # each digit is there four times, a quarter of a pixel further to the right every time
        likely = [max(cv2.matchTemplate(place, digits[13 * i:13 * i + 13, 10 * d:10 * d + 10], cv2.TM_CCOEFF_NORMED).max()
                      for i in range(4)) for d in range(10)]
        number, score = 10 * number + int(np.argmax(likely)), min(score, max(likely))
    return number, score


def _is_colon(line):
    """Whether the first thing on this piece of a line is two dots. A letter like c or k has two ends, too, but goes on below."""
    begins = next((start for start, _ in _runs(line.any(axis=0))), 0)
    dots = _runs(line[:, begins:begins + 2].any(axis=1))
    if len(dots) != 2 or not all(2 <= end - start <= 4 for start, end in dots):
        return False
    (top, above), (below, end) = dots
    return top > 1 and below > 7 and end < 15 and not line[above + 1:, begins + 2:begins + 4].any(axis=0).all()


# ---------------------------------------------------------------- a screen in HDR mode

_shade = np.arange(256) / 255
LINEAR = np.where(_shade <= 0.04045, _shade / 12.92, ((_shade + 0.055) / 1.055) ** 2.4)      # how much light each shade stands for
NEARLY_WHITE = 236                      # where one of the three colours is as strong as it can be, and the others at least this, it stays as it is.
#                                         Else that one alone stays so strong: the thin line round Nightmare is grey, and was red then
PANEL = 0.35, 0.29, 0.65, 0.61          # where the panel of the end screen is, as parts of the window
MOST_LIGHT = 6.5                        # Windows makes it six times as strong at most. What seems to be more is something else
PANEL_SHADE, UNLIT = 31, 124            # its colour, a grey, and how bright the button is that isn't lit up. On nearly 200 pictures of 40 testers
#                                         the first is always the same, and the second gives 0.5 to 1.4 times the light of the first


@functools.lru_cache(8)
def _evens(light):
    """What becomes of each shade when a picture has so many times less light. White stays white: that is what gets too strong."""
    much = LINEAR / light
    out = np.round(255 * np.where(much <= 0.0031308, much * 12.92, 1.055 * much ** (1 / 2.4) - 0.055)).astype(np.uint8)
    out[255] = 255
    return out


def evened(img, light):
    """The picture of a window on a screen in HDR mode, as it is on others. Windows gives all of it with several times the light: as much as
    white is brighter there, up to six times. On such a screen the panel of the end screen passed for one of Roblox's own boxes."""
    b, g, r = cv2.split(img)
    least, most = cv2.min(cv2.min(b, g), r), cv2.max(cv2.max(b, g), r)
    white = cv2.bitwise_and(cv2.compare(least, NEARLY_WHITE, cv2.CMP_GE), cv2.compare(most, 255, cv2.CMP_EQ))
    return cv2.copyTo(img, white, cv2.LUT(img, _evens(light)))


def panel_light(img):
    """How many times as strong as usual the light of an end screen is, by its panel. Most of that is empty. None if that can't be told, or if
    its buttons don't say about the same: then one of Roblox's own boxes is in front of it, and some of those are a lighter grey."""
    h, w = img.shape[:2]
    part = img[round(PANEL[1] * h):round(PANEL[3] * h), round(PANEL[0] * w):round(PANEL[2] * w)]
    most, least = part.max(axis=2), part.min(axis=2)
    many = np.bincount(most[most - least <= 6], minlength=256).astype(float)
    many = np.convolve(many, (1, 1, 1), "same")
    many[:12] = 0                                    # its frame and the shadows of its icons are black
    light, unlit = float(LINEAR[many.argmax()] / LINEAR[PANEL_SHADE]), 1.0
    for one, others in _answers(img):
        lit = one[_mostly(one, others, 50, 255) > 0]
        unlit = min(unlit, LINEAR[int(np.percentile(lit, 75))] if lit.size > 0.02 * one.size else 0.0)
    return light if many.max() > 0.2 * most.size and unlit / LINEAR[UNLIT] > 0.45 * light and light < MOST_LIGHT else None


AIM, AIM_AROUND = (0.5, 0.38), np.mgrid[:60, :60]


def aims_in_the_middle(img):
    """Whether the small white dot is there at which the game aims when a controller is connected. A unit then goes there and not to where the
    mouse is. It has a thin black edge, and is at the same place in a window of any shape."""
    x, y = AIM[0] * img.shape[1] - 0.5, AIM[1] * img.shape[0] - 0.5
    x0, y0 = round(x) - 30, round(y) - 30
    part = img[max(0, y0):y0 + 60, max(0, x0):x0 + 60]
    if part.shape[:2] != (60, 60):
        return False
    _, spots, about, middles = cv2.connectedComponentsWithStats(cv2.inRange(part, (170, 170, 170), (255, 255, 255)), connectivity=4)
    spot = spots[30, 30]
    wide, high, much = about[spot][2:].tolist()
    size, (mx, my) = (wide + high) / 2, middles[spot]
    if not spot or not 9 <= size <= 45 or abs(wide - high) > 1 + 0.1 * size or not 0.66 < much / (wide * high) < 0.86 or max(
            abs(mx - x + x0), abs(my - y + y0)) > 1.5:
        return False
    away = np.hypot(AIM_AROUND[1] - mx, AIM_AROUND[0] - my) - size / 2
    return float(np.median(part.max(axis=2)[(away > 0.5) & (away < 2)])) < 70


class Templates:
    """assets/templates/<name>.png cut from 1280x720 frames, plus where on screen each one lives
    (assets/templates.json: region as fractions of the window, and threshold)."""

    def __init__(self, folder=ASSETS / "templates"):
        self.folder = Path(folder)
        meta = self.folder.parent / "templates.json"
        self.meta = json.loads(meta.read_text()) if meta.exists() else {}
        self.cache = {}
        self.even = {}

    def light(self, img, name, hit):
        """How many times as strong as usual the light in this picture is, by a button that was found there. It is 1 for everybody, give or take
        a few hundredths, only not on a screen in HDR mode. None if that can't be told, because something shines over it: with the least haze
        its darkest parts gain more than the others."""
        tpl = self._tpl(name)
        if name not in self.even:                    # nothing that gets white, and not the edges, so that it doesn't matter where exactly it is
            edges = cv2.morphologyEx(tpl, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
            self.even[name] = (tpl >= 8) & (tpl < 18) & (edges < 12), (tpl > 20) & (tpl < 105) & (edges < 40)
        part = img[max(0, hit.y):hit.y + hit.h, max(0, hit.x):hit.x + hit.w]
        gray = cv2.resize(cv2.cvtColor(part, cv2.COLOR_BGR2GRAY), tpl.shape[::-1], interpolation=cv2.INTER_AREA)
        darkest, others = (LINEAR[gray[even]] / LINEAR[tpl[even]] for even in self.even[name])
        low, light, high = np.percentile(others, (25, 50, 75))
        return float(light) if high < 1.4 * low and 0.85 < np.median(darkest) / light < 1.11 and light < MOST_LIGHT else None

    def _tpl(self, name):
        if name not in self.cache:
            self.cache[name] = cv2.cvtColor(load(self.folder / f"{name}.png"), cv2.COLOR_BGR2GRAY)
        return self.cache[name]

    def find(self, img, name, threshold=None, region=None):
        """Best match of template `name` in its region, or None below the threshold."""
        tpl = self._tpl(name)
        m = self.meta.get(name, {})
        if region is None and name in layout.now.first:
            found = self.find(img, name, threshold, layout.now.first[name])
            if found:
                return found
        region = region or layout.now.regions.get(name) or m.get("region", (0, 0, 1, 1))
        threshold = threshold or m.get("threshold", 0.8)
        h, w = img.shape[:2]
        x0, y0 = int(region[0] * w), int(region[1] * h)
        x1, y1 = int(region[2] * w), int(region[3] * h)
        gray = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        base, shrunk, sizes = ui_scale(img), 1.0, list(SIZES)
        while sizes[-1] < 1.08 * stretch(img):       # as big as the longer side allows
            sizes.append(sizes[-1] * 1.08)
        if base > 1.05:                              # a big window: nothing is lost by looking at it smaller
            gray, shrunk, base = cv2.resize(gray, None, fx=1 / base, fy=1 / base, interpolation=cv2.INTER_AREA), base, 1.0
        found = self._look(gray, tpl, [base * f for f in sizes], threshold)
        if found is None or found[0] < threshold:
            return None
        score, (x, y), tw, th = found
        return Hit(x0 + int(x * shrunk), y0 + int(y * shrunk), int(tw * shrunk), int(th * shrunk), float(score),
                   tw * shrunk / tpl.shape[1])

    @staticmethod
    def _look(gray, tpl, sizes, threshold):
        """(score, place, width, height) of the best match at any of the sizes. Most templates aren't on screen most
        of the time, so a quick look at half the size comes first and only what is promising gets a proper one."""
        def match(image, s):
            tw, th = max(4, int(tpl.shape[1] * s)), max(4, int(tpl.shape[0] * s))
            if tw >= image.shape[1] or th >= image.shape[0]:
                return None
            t = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
            _, score, _, at = cv2.minMaxLoc(cv2.matchTemplate(image, t, cv2.TM_CCOEFF_NORMED))
            return score, at, tw, th

        half = 2 if sizes[0] * tpl.shape[1] > 100 and sizes[0] * tpl.shape[0] > 16 or sizes[0] > 0.8 else 1
        small = gray if half == 1 else cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        quick = []
        for s in sizes:
            m = match(small, s / half)
            if m and m[0] >= threshold - 0.35:
                quick.append((m[0], s, m[1]))
                if m[0] >= 0.95:
                    break
        best = None
        for _, size, (x, y) in sorted(quick, reverse=True)[:3]:
            x, y = max(0, half * x - 8), max(0, half * y - 8)
            near = gray[y:y + int(tpl.shape[0] * size * 1.04) + 18, x:x + int(tpl.shape[1] * size * 1.04) + 18]
            for s in (size, size * 0.96, size * 1.04):                      # the sizes are far apart for a long text
                m = match(near, s)
                if m and (best is None or m[0] > best[0]):
                    best = m[0], (x + m[1][0], y + m[1][1]), m[2], m[3]
                if best and best[0] >= 0.95:
                    return best
        return best


# ---------------------------------------------------------------- the placement preview

NEAR_IT = 75, 125, 16                   # so far to each side of the spot, above and below it the unit in hand is looked for: some fly.
PAINTED = 100, 12, 14                   # So many pixels in one piece, in so many rows, are it, and no further beside the spot than that


def in_hand(before, after, x, y, scale):
    """("green", "red" or None, its body): the unit in your hand, held over a spot. The game paints all of it green if it can
    stand there, and red if not. The body is where that is in the picture, (y, x) of each pixel. Not the colour round it: there
    is a red block round every other unit, as long as one is in hand. `before` is the same picture without it."""
    h, w = after.shape[:2]
    beside, above, below = (round(size * scale) for size in NEAR_IT)
    left, top = max(0, x - beside), max(0, y - above)
    a, b = (img[top:min(h, y + below), left:min(w, x + beside)].astype(np.int16) for img in (after, before))
    for colour, c, least in ("green", 1, 45), ("red", 2, 110):
        others = [i for i in range(3) if i != c]
        more = (a - b)[..., c] - (a - b)[..., others].sum(axis=2) // 2
        painted = (more >= least) & (a[..., c] >= 60) & (10 * a[..., c] >= 17 * a[..., others].max(axis=2))
        whole = cv2.morphologyEx(painted.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        _, parts, stats, _ = cv2.connectedComponentsWithStats(whole, connectivity=8)
        i = 1 + int(np.argmax(stats[1:, 4])) if len(stats) > 1 else 0
        px, _, wide, high, _ = stats[i]
        body = np.argwhere((parts == i) & painted)
        if i and len(body) >= PAINTED[0] * scale ** 2 and high >= PAINTED[1] * scale and (
                px - PAINTED[2] * scale <= x - left <= px + wide + PAINTED[2] * scale):
            return colour, body + (top, left)
    return preview_verdict(before, after, x, y, round(45 * scale)), np.zeros((0, 2), int)


def is_there(before, after, body):
    """Whether something stands where the body of the unit in hand was, and it isn't in hand any more: that is green."""
    if not len(body):
        return False
    y, x = body.T
    a = after[y, x].astype(np.int16)
    new = np.abs(a - before[y, x]).max(axis=1) > (20 if layout.now.touch else 40)            # a dark one on a dark floor, on a real phone
    return float((new & (10 * a[:, 1] < 17 * a[:, (0, 2)].max(axis=1))).mean()) >= 0.3


SAYS = 0.15, 0.17, 0.85, 0.42           # where the game writes what is wrong, in red letters,
NO_MORE, MORE_MONEY = "place any more of this unit", "need more money to upgrade this unit"      # and what most of that is
RED_WIDE = 9.8                          # pixels: so wide is one of these letters in a window 720 high, once it has stopped growing


@functools.lru_cache(200)
def _in_red(says, wide):
    """That text in the game's font, white on black, with letters so many pixels wide."""
    dots = np.hstack([DOTS[(LETTERS + ":@ ").index(letter)] for letter in says])
    return cv2.resize(np.kron(dots, np.full((8, 8), 255, np.uint8)).astype(np.uint8), (round(len(says) * wide), round(wide)), interpolation=cv2.INTER_AREA)


def _says_no_more(img):
    h, w = img.shape[:2]
    part = img[round(SAYS[1] * h):round(SAYS[3] * h), round(SAYS[0] * w):round(SAYS[2] * w)]
    red, size = ((part[..., 2] > 180) & (part[..., :2].max(axis=2) < 90)).astype(np.uint8), REF_H / h
    rows = np.flatnonzero(np.count_nonzero(np.diff(red, axis=1), axis=1) >= 24)        # so often only letters begin and end in one row
    if not len(rows):
        return False
    red = red[max(0, rows[0] - h // 90):rows[-1] + h // 90]
    red = cv2.resize(red * 255, None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_LINEAR)

    def like(says, wide):
        text = _in_red(says, wide)
        fits = text.shape[0] <= red.shape[0] and text.shape[1] < red.shape[1]
        return float(cv2.matchTemplate(red, text, cv2.TM_CCOEFF_NORMED).max()) if fits else 0.0
    likes = max((like(NO_MORE, wide), wide) for wide in (RED_WIDE * np.geomspace(0.65, 1.2, 40)).round(2).tolist())
    return likes[0] >= 0.42 and likes[0] > like(MORE_MONEY, likes[1])


def no_more(before, after):
    """Whether the game says "You can't place any more of this unit!" now, and didn't before. It says other things there, too:
    "You need more money to upgrade this unit"."""
    return _says_no_more(after) and not _says_no_more(before)


def preview_verdict(before, after, cx, cy, radius):
    """'green', 'red' or None: how the range ball's tint changed the area round the cursor
    between a frame before the unit was picked and one with its preview there."""
    h, w = before.shape[:2]
    x0, x1 = max(0, cx - radius), min(w, cx + radius)
    y0, y1 = max(0, cy - radius), min(h, cy + radius)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    a = before[y0:y1, x0:x1].astype(np.float32)
    b = after[y0:y1, x0:x1].astype(np.float32)
    d = (b - a).reshape(-1, 3).mean(axis=0)          # B, G, R shift
    dg, dr = d[1] - (d[0] + d[2]) / 2, d[2] - (d[0] + d[1]) / 2
    if dg > 6 and dg > dr + 4:
        return "green"
    if dr > 6 and dr > dg + 4:
        return "red"
    return None


# ---------------------------------------------------------------- the card of a clicked unit

def _outlines(mask, slack):
    """(x, y, w, h) of the button-shaped outlines in a mask. Letters on a button can cut its edge: up to `slack`
    pixels of that are bridged."""
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, slack), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    w, h = stats[:, 2], stats[:, 3]
    shaped = (w >= 10) & (h >= 4) & (w >= 1.8 * h) & (w <= 5.5 * h)
    shaped[0] = False                                # the background
    return [tuple(int(v) for v in row[:4]) for row in stats[shaped]]


def _mostly(one, others, low, high):
    """Mask of the pixels where one colour channel is between low and high and at least twice each of the others."""
    mask = cv2.inRange(one, low, high)
    for other in others:
        mask &= cv2.compare(one, cv2.add(other, other), cv2.CMP_GT)
    return mask


@dataclass(frozen=True)
class Card:
    """What an open unit card says."""
    sell: tuple                # the middle of its Sell button (x, y). None if that is out of the picture
    most: bool                 # MAX: there are no more upgrades for this unit
    price: int                 # the next one costs at least that much, going by how many digits it has. 0 if that can't be told
    aside: bool = False        # it is at the side of the screen, not above the unit: a setting of the game
    buttons: tuple = field(default=(), compare=False)      # where the three begin on the left, and their top, width and height
    digits: int = field(default=0, compare=False)          # how many digits it read there, also when no price has so many
    green: object = field(default=None, compare=False, repr=False)       # the picture of the button to upgrade
    exact: bool = field(default=False, compare=False)      # the price is that, to the dollar: all of it could be read

    @property
    def limit(self):
        """The next one costs less than that, going by how many digits it has. 0 if that can't be told."""
        return 10 ** len(str(self.price)) if self.price else 0

    def pays(self, money):
        """Whether that is surely enough for the next one."""
        return 0 < (self.price if self.exact else self.limit) <= money

    @property
    def upgrade(self):
        """The outline of its green button (x, y, w, h), or None if that can't be seen."""
        return (self.buttons[0], *self.buttons[3:]) if self.buttons and self.buttons[0] >= 0 else None


BRIDGE = 11                             # so many pixels of a button's frame may be gone where the letters on it are
FRAMED = 0.6                            # and so much of all of it has to be there
WIDEST = 0.25                           # of the picture. They are up to 0.13 wide, but a whole floor in blue light has a frame, too
LONGEST, SPECK = 6, 0.07                # no price has more of them. And what is lower than that much of a button is no line of text
SQUARE = 2                              # above a unit they are three times as wide as high, on a card at the side less than twice
FAR_OUT, WIDE = 0.02, 4                 # one that the edge cuts through is only read when so much of the picture's height is left of it: next to the
#                                         game's own FEEDBACK button that's 0.014. And they are up to 3.6 times as wide as high
SAME_CARD = 4                           # pixels: a card above a unit that opens so close to where one was belongs to the same one
LONG, HIGH_ASIDE = 2.6, 0.07            # But on the long screen of a folding phone they are up to 2.4 times as wide, and 0.077 of the picture high at
#                                         least. Small ones above a unit can look as wide as that, but they are only up to 0.05 high
MOVES, CHANGES = 2, 0.003               # its frame is read up to so many pixels aside. And so much of a button lights up with a new price


def _buttons(mask):
    """(x, y, w, h) of what may be the frame of a button in a mask. When a bit of something else sticks to it, its upright sides
    tell where it ends."""
    whole = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, BRIDGE), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(whole, connectivity=8)
    out = []
    for x, y, w, h, _ in stats[1:][(stats[1:, 2] >= 10) & (stats[1:, 3] >= 4) & (stats[1:, 2] < 10 * stats[1:, 3])].tolist():
        sides = np.flatnonzero(mask[y:y + h, x:x + w].mean(axis=0) > 255 * FRAMED).tolist() or [0]
        out += [(x + x0, y, x1 - x0 + 1, h) for x0, x1 in {(0, w - 1), (sides[0], sides[-1])}
                if max(10, 0.6 * h) <= x1 - x0 + 1 <= 5 * h]
    return out


def _framed(mask, x, y, w, h, off=1):
    """How much of a button's frame is there, 0 to 1, with every line up to `off` pixels from its place. What is outside of the
    picture doesn't count, and when that is nearly all of it, it is taken to be there."""
    x0, x1 = max(0, x), min(mask.shape[1], x + w)
    if x1 - x0 < w / 4:
        return 1.0
    lines = [mask[max(0, row - off):row + off + 1, x0:x1].any(axis=0) for row in (y, y + h - 1)]
    lines += [mask[y:y + h, max(0, col - off):col + off + 1].any(axis=1) for col in (x, x + w - 1) if x0 <= col < x1]
    return np.concatenate(lines).mean()


def _beside(mask, x, y, w, h, way):
    """(how much of its frame is there, its x) for the button next to that one, on the left if `way` is -1, on the right if 1."""
    places = [x + way * (w + gap) for gap in range(-2, w // 8 + 3)]
    like = [_framed(mask, at, y, w, h) for at in places]
    return max(like), max((at for at, much in zip(places, like) if much == max(like)), key=lambda at: _framed(mask, at, y, w, h, 0))


def _goes_on(mask, x, y, w, h):
    """Whether its colour goes on above or below that button. Then it is none, but a wall or a curtain."""
    column, far = mask[:, max(0, x):max(0, x + w)], max(2, round(h / 8))
    return any(rows.size and rows.mean() > 255 / 2 for rows in (column[max(0, top):max(0, top + far)] for top in (y - 2 * far, y + h + far)))


def _ends(mask, x, y, w, h, way):
    """How wide that button really is, when only its end on the right (way 1) or on the left (-1) is sure, or 0. Next to the FEEDBACK button
    the two lines go on and on."""
    like = [(_framed(mask, at, y, wide, h), _framed(mask, at, y, wide, h, 0), wide)
            for wide in range(max(w, SQUARE * h), 5 * h + 1) for at in (x + w - wide if way > 0 else x,)]
    much, _, wide = max(like, default=(0, 0, 0))
    return wide if much >= FRAMED and wide <= WIDE * h else 0


def unit_card(img, but=()):
    """The open unit card, or None. It has three framed buttons side by side, all the same size: green to upgrade, blue for the
    target, red to sell. Behind the card there can be something green or red that touches those two in the picture. So it looks
    for the blue one, and whether the others are where they have to be. The one to upgrade or to sell can be out of the picture, and the edge
    can cut through the blue one: how wide they are says the third one then. A bit of a blue wall between the game's FEEDBACK button and the
    edge was taken for a card there, or one beside a red curtain. That never closed, so nothing got sold.
    but: where the blue buttons (x, y) of what only looks like a card are."""
    high, wide = img.shape[:2]
    b, g, r = cv2.split(img)
    blue = _mostly(b, (r,), 34, 255) & cv2.compare(cv2.add(g, g), b, cv2.CMP_GT) & cv2.compare(b, g, cv2.CMP_GT)
    middle, found = [button for button in _buttons(blue) if button[2] <= WIDEST * wide and _framed(blue, *button) >= FRAMED], []
    if not middle:
        return None
    green, red = _mostly(g, (r, b), 34, 255), _mostly(r, (g, b), 34, 255)
    for x, y, w, h in middle:
        like, sell = _beside(red, x, y, w, h, 1)
        if like >= FRAMED:
            also, upgrade = _beside(green, x, y, w, h, -1)
            if min(upgrade + w, wide - sell) < w / 4:
                right = upgrade > 0
                there, end = (green, upgrade) if right else (red, sell)
                all_of_it = w if 0 < x and x + w < wide else _ends(there, end, y, w, h, 1 if right else -1)
                if w < FAR_OUT * high or all_of_it < SQUARE * h or _goes_on(there, end, y, w, h):
                    continue
                gap, w, x = x - upgrade - w if right else sell - x - w, all_of_it, x if right else x + w - all_of_it
                upgrade, sell = x - gap - w, x + w + gap
            if all(np.hypot(x - at, y - high_up) >= SAME_CARD for at, high_up in but):
                found.append((min(like, also), upgrade, sell, y, w, h, x))
    if max(found, default=(0,))[0] < FRAMED:
        return None
    _, upgrade, sell, y, w, h, x = max(found)
    aside = min(upgrade + w, wide - sell) >= w / 4 and (w < SQUARE * h or layout.now.touch and w < LONG * h and h > HIGH_ASIDE * high)
    buttons, green = (upgrade, x, sell, y, w, h), img[y:y + h, upgrade:upgrade + w].copy() if upgrade >= 0 else None
    says = _says if not aside else _says_on_phone if layout.now.touch else _says_aside           # above a unit the letters are too small to be told apart
    most, digits = says(green) if green is not None else (False, 0)
    price = exact_price(green) if green is not None and not most else 0
    sell = sell + w // 2, y + h // 2
    return Card(sell if sell[0] + w // 4 < wide else None, most, price or (10 ** (digits - 1) if 0 < digits <= LONGEST else 0), aside,
                buttons, digits, green, price > 0)


def _shines(button):
    """How bright what is green on a button is, by the brightest of that, 0 to 1. The game's round button for the speed can lie on its
    corner, and that is a lot brighter than a card that is just coming up."""
    b, g, r = cv2.split(button)
    green = np.where((g > cv2.add(r, r)) & (g > cv2.add(b, b)), g, 0)
    return green / max(1, green.max(initial=0))


def _lit(button):
    """What is green on a button."""
    return _shines(button) > 0.5


def says_else(card, img):
    """Whether the button to upgrade of a card that was open says something else on that picture: then a level was bought, also when
    there isn't less money. Nothing else on it ever changes, only the card can come to rest a bit further on. One other digit is a few
    dots. Only those count that are lit now and weren't: a message that the game writes across it in red hides some."""
    now = unit_card(img)
    if now is None or card.green is None or max(abs(a - b) for a, b in zip(now.buttons, card.buttons)) > MOVES:
        return False
    (x, _, _, y, _, _), (h, w) = card.buttons, card.green.shape[:2]
    edge, aside = max(MOVES + 1, round(h / 6)), range(-MOVES, MOVES + 1)
    before, after = _shines(card.green)[edge:h - edge, edge:w - edge], _shines(img[y:y + h, x:x + w])
    if after.shape != (h, w) or not before.size:                    # cut off, or a card that is only coming up: too small to say anything
        return False
    news = min(np.count_nonzero(after[edge + dy:h - edge + dy, edge + dx:w - edge + dx] - before > 1 / 3) for dy in aside for dx in aside)
    return news >= max(2, CHANGES * before.size)


def _says(button):
    """(whether a green button says MAX, how many digits the price on it has, or 0). On small ones no letter can be read, but MAX takes
    up a third of the width, and with every digit of a price it is more."""
    edge = max(2, round(button.shape[0] / 7))
    inside = button[edge:-edge, edge + 1:-edge - 1]
    at = np.flatnonzero(_lit(inside).any(axis=0)) if inside.size else ()
    wide = (at[-1] - at[0] + 1) / button.shape[1] if len(at) else 0.0
    return 0.2 < wide < 0.42, next((n for n, least in ((6, 0.81), (5, 0.67), (4, 0.53), (3, 0.42)) if wide >= least), 0)


def _says_aside(button):
    """The same on a card at the side of the screen. There everything is as large as it can be, and $ may have a line of its own. The
    digits are always as wide as high, with one part in eight left free, so a line tells how many it has. Not with $ in it: that is
    higher. But then there is a space behind it. Without a $, and in the middle of the button, it is MAX, in any language."""
    lit, high = _lit(button), len(button)
    edge, cut = max(2, round(min(button.shape[:2]) / 25)), []
    for _ in range(2):                                 # without its frame, first above and below, then on both sides
        line, end = lit.mean(axis=1) > FRAMED, len(lit) // 4
        cut.append(line[:end].cumsum().argmax() + edge)
        lit = lit[cut[-1]:len(lit) - line[:-end - 1:-1].cumsum().argmax() - edge].T
    lines = _text_lines(lit, max(4, SPECK * high))
    if not lines:
        return False, 0
    line = lines[-1]
    tall, middle = np.ptp(line) + 1, cut[0] + (line[0] + line[-1]) / 2
    text = lit[line[0]:line[-1] + 1]
    at = np.flatnonzero(text.any(axis=0))
    words = np.split(at, np.flatnonzero(np.diff(at) > 0.7 * tall) + 1) if len(lines) == 1 else [at]
    if len(words) > 1 and np.ptp(words[0]) + 1 <= 1.3 * tall:                  # the first digit is 13.7 eighths of one behind the $,
        wide = words[-1][-1] - words[1][0] + 1                                 # or 14.7 if it is a 1
        digits = max(1, round((wide * 14.2 / (words[1][0] - words[0][0]) + 1) / 8))
    else:
        digits = round(((at[-1] - at[0] + 1) * 7 / tall + 1) / 8)
        if len(lines) == 1 and abs(middle - high / 2) < SPECK * high:           # the digits below a $ are further down than that
            return digits < 5 or not _begins_higher(text, at), 0
    return False, digits


def _text_lines(lit, thin):
    """The rows of each line of a text. A piece lower than `thin` belongs to the line it is next to, like an accent does. Anywhere else
    it is a bit of the frame."""
    rows, lines = np.flatnonzero(lit.any(axis=1)), []
    for part in np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1) if len(rows) else ():
        if lines and part[0] - lines[-1][-1] <= thin and min(np.ptp(part), np.ptp(lines[-1])) + 1 < thin:
            lines[-1] = np.append(lines[-1], part)
        else:
            lines.append(part)
    return [line for line in lines if np.ptp(line) + 1 >= thin]


def _begins_higher(text, at):
    """Whether the first letter of a line is higher than its last one, as a $ is."""
    letters = np.split(at, np.flatnonzero(np.diff(at) > 1) + 1)
    first, last = (np.ptp(np.flatnonzero(text[:, letter].any(axis=1))) for letter in (letters[0], letters[-1]))
    return first > 1.15 * last


# ---------------------------------------------------------------- whose unit it is

# What the name of an account is made of. These letters of the game's font, and then ":", "@" and a space, have 8 rows of 8 dots each
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"
DOTS = np.unpackbits(np.frombuffer(bytes.fromhex(
    "386cc6c6fec6c600fcc6c6fcc6c6fc003c66c0c0c0663c00f8ccc6c6c6ccf800fec0c0fcc0c0fe00fec0c0fcc0c0c0003e60c0cec6663e00"
    "c6c6c6fec6c6c6007e18181818187e000606060606c67c00c6ccd8f0f8dcce006060606060607e00c6eefefed6c6c600c6e6f6fedecec600"
    "7cc6c6c6c6c67c00fcc6c6c6fcc0c0007cc6c6c6decc7a00fcc6c6cef8dcce0078ccc07c06c67c007e18181818181800c6c6c6c6c6c67c00"
    "c6c6c6ee7c381000c6c6d6fefeeec600c6ee7c387ceec6006666663c18181800fe0e1c3870e0fe0000007c067ec67e00c0c0fcc6c6c67c00"
    "00007ec0c0c07e0006067ec6c6c67e0000007cc6fec07c000e187e181818180000007ec6c67e067cc0c0fcc6c6c6c6001800381818187e00"
    "0c001c0c0c0c0c78c0c0cefcf8dcce003818181818187e000000fcb6b6b6b6000000fcc6c6c6c60000007cc6c6c67c000000fcc6c6fcc0c0"
    "00007ec6c67e060600006e706060600000007cc07c06fc0018187e18181818000000c6c6c6c67e0000006666663c18000000b6b6b6b67e00"
    "0000c6fe38fec6000000c6c6c67e067c0000fe1c3870fe00384cc6c6c66438001838181818187e007cc60e3c78e0fe007e0c183c06c67c00"
    "1c3c6cccfe0c0c00fcc0fc0606c67c003c60c0fcc6c67c00fec60c183030300078c4e4789e867c007cc6c67e060c780000000000000000fe"
    "00303000303000007c82baaabe807c000000000000000000"), np.uint8)).reshape(-1, 8, 8).astype(np.float32)
OWNER = np.hstack([DOTS[(LETTERS + ":@ ").index(letter)] for letter in "Owner: @"])
HALF, ROOM = 15, 5                      # so many letters that line has at most on each side of its middle, with room for its dark edge: a name has
#                                         3 to 20. And it can be so many dots higher or lower than it should be
NARROW = 5.0                            # pixels: narrower letters can't be read
GONE = -4000.0                          # what is out of the picture, or behind the wave and the money. The rest is 0 to 255
CLEAR, UNLIKE, ANOTHER = 0.75, 0.25, 0.4      # a letter can be read if it looks that much like one of the font. Two of them that look so
#                                         much less like the ones of a name, or one that does even less, make it another name


def owner(img, card):
    """Whose unit an open card belongs to. "Owner: @name" stands above the card, in white with a dark edge. Returns how much each letter
    of the name looks like each of LETTERS, 0 to 1, or None if that line can't be read. The larger the card, the larger it is, but at the
    side of the screen it also has to fit in there."""
    if not card.buttons:
        return None
    upgrade, middle, sell, y, w, h = card.buttons
    high, wide = img.shape[:2]
    between = sell - middle if upgrade < 0 else middle - upgrade if sell + w > wide else (sell - upgrade) / 2    # one can be cut off
    x, size = middle + w / 2, between / 8 if not card.aside else 0.36 * w
    y += h / 2 - (12.95 * size if not card.aside else 5.36 * h)
    if card.aside and layout.now.touch:
        x -= 0.015 * w                                 # so much further left the line is on a real phone. With a long name that is a whole dot
    if size < NARROW:
        return None
    x0, x1, y0, y1 = (max(0, round(v)) for v in (x - (HALF + 1) * size, x + (HALF + 1) * size, y - 2 * size, y + 2 * size))
    light = img[y0:y1, x0:x1].min(axis=2).astype(np.float32) if y1 > y0 else np.zeros((0, 0), np.float32)
    if min(light.shape) < size:
        return None
    for a, b, c, d in layout.now.hides:
        light[max(0, round(b * high) - y0):max(0, round(d * high) - y0), max(0, round(a * wide) - x0):max(0, round(c * wide) - x0)] = GONE
    if card.aside:
        size = max(size * np.geomspace(0.35, 1, 36), key=lambda size: _owner_line(light, x - x0, y - y0, size)[0])
    lines = [_owner_line(light, x - x0, y - y0 + down * size / 8, size * more)          # between two dots nothing is white
             for more in (0.985, 0.9925, 1, 1.0075, 1.015) for down in (0, 0.5)]
    names = [_letters(*line[1:]) for line in lines if line[0] >= 0.45 and line[-1] >= NARROW]
    return max((name for name in names if name is not None), key=lambda name: name.max(axis=1).mean(), default=None)


def _soft(dots, size):
    """Dots as they look in letters that are so many pixels wide."""
    return cv2.GaussianBlur(dots, (0, 0), 0.35 * 8 / size) if size < 12 else dots


def _owner_line(light, x, y, size):
    """That line, taken apart into dots: 8 of them are as wide as a letter, that is `size` pixels. (how much it looks like it begins
    with "Owner: @", the dots, the column and the row where the name begins, size). The middle of it is about at (x, y)."""
    dot, wide, high = size / 8, 16 * HALF, 8 + 2 * ROOM
    several = max(1, round(dot))
    way = np.array([[dot, 0, x - (wide / 2 - 1) * dot - 0.5], [0, dot, y - (high - 1) / 2 * dot - 0.5]])
    dots = cv2.warpAffine(cv2.blur(light, (several, several), borderType=cv2.BORDER_REPLICATE), way, (wide, high),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=GONE)
    likes = cv2.matchTemplate(np.maximum(dots, 0)[:, :8 * (HALF + 3)], _soft(np.pad(OWNER, 1), size), cv2.TM_CCOEFF_NORMED)
    _, like, _, (column, row) = cv2.minMaxLoc(likes)
    return like, dots, column + 1 + OWNER.shape[1], row + 1, size


@functools.lru_cache(100)
def _font(size):
    """The letters a name can have, each as one row of numbers with a length of 1."""
    font = np.stack([_soft(np.pad(dots, 1), size)[1:-1, 1:-1] for dots in DOTS[:len(LETTERS)]]).reshape(len(LETTERS), -1)
    font -= font.mean(axis=1, keepdims=True)
    return font / np.linalg.norm(font, axis=1, keepdims=True)


def _letters(dots, column, row, size):
    """How much each letter of the name looks like each of the font. How many there are, tells the place where it begins, because
    the line has its middle where the card has it. None if that is between two numbers, or if there is one more letter after that."""
    many = (dots.shape[1] - 2 * column) / 8 + 8
    if abs(many - round(many)) > 0.3 or not 3 <= round(many) <= 20:
        return None
    many, dots = round(many) + 1, np.pad(dots, ((0, 0), (0, 24)))
    slack = [(up, left) for up in (-1, 0, 1) for left in (-1, 0, 1)]       # it can be a dot beside its place
    each = np.stack([[dots[row + up:row + up + 8, at + left:at + left + 8] for up, left in slack]
                     for at in range(column, column + 8 * many, 8)]).reshape(many, len(slack), 64)
    there = np.sort(each[:, len(slack) // 2], axis=1)
    white = (there[:, 0] >= 0) & (there[:, -6:].mean(axis=1) >= 170) & (there[:, -6:].mean(axis=1) - there[:, :12].mean(axis=1) >= 100)
    each -= each.mean(axis=2, keepdims=True)
    each /= np.maximum(1e-3, np.linalg.norm(each, axis=2, keepdims=True))
    likes = (each @ _font(round(2 * min(size, 12)) / 2).T).max(axis=1) * white[:, None]
    return likes[:-1] if likes[-1].max() < CLEAR else None


def is_name(letters, name):
    """Whether what owner() has read is that name: True, False, or None if it can't tell. Some letters look nearly the same, like l and
    1, and names can differ in a single one, so all of it has to be there for a yes, and a letter has to be clearly another one for a no.
    That there are more or fewer letters is no reason for one: how many there are is only reckoned from where the line begins."""
    if letters is None or not name or not set(name) <= set(LETTERS):
        return None
    many = min(len(name), len(letters))
    best = letters[:many].max(axis=1)
    less, clear = best - letters[range(many), [LETTERS.index(letter) for letter in name[:many]]], best >= CLEAR
    if clear.mean() < 0.6:
        return None                                    # it could be anything
    if (less[clear] > UNLIKE).sum() > 1 or (less[clear] > ANOTHER).any():
        return False
    return True if len(name) == len(letters) and best.min() >= 0.65 and less.max() <= 0.1 else None


def name_in(letters, sure=True):
    """The name that owner() has read, or None if one of its letters isn't clear, or could just as well be another one. If it doesn't have
    to be sure, it is made of what they look like most: is_name() then knows other cards with that name by it."""
    if letters is not None:
        second, best = np.sort(letters, axis=1)[:, -2:].T
        if best.min() >= (CLEAR if sure else 0.5) and (best - second).min() >= (0.04 if sure else 0):
            return "".join(LETTERS[i] for i in letters.argmax(axis=1))


# The digits on that button, in 5 rows of 4 dots. After each of them two more are free, and four between the $ and the first one
ON_CARDS = ("0110 1001 1001 1001 0110", "0110 0010 0010 0010 0111", "1110 0001 0110 1000 1111", "1110 0001 0110 0001 1110",
            "1010 1010 1111 0010 0010", "1111 1000 1110 0001 1110", "0110 1000 1110 1001 0110", "1111 0001 0010 0100 0100",
            "0110 1001 0110 1001 0110", "0110 1001 0111 0001 0110")
PIECES = 4                              # each dot is compared in so many pieces, both ways
LIKELY, CLEARLY = 0.9, 0.05            # so much all digits together have to look like that, and so much less like the next best one each of them


@functools.lru_cache(1)
def _on_cards():
    """What they look like with the free dots around them, sharp and blurred, each as one row of numbers with a length of 1."""
    out = []
    for blur in (1.2, 2.4):
        for digit in ON_CARDS:
            dots = np.pad(np.array([[int(dot) for dot in row] for row in digit.split()], np.float32), 1)
            large = cv2.GaussianBlur(np.kron(dots, np.ones((PIECES, PIECES), np.float32)), (0, 0), blur)
            out.append(((large - large.mean()) / np.linalg.norm(large - large.mean())).ravel())
    return np.stack(out).reshape(2, 10, -1)


def exact_price(button):
    """What a green button on a unit's card says that the next level costs, or 0 if it can't be read for sure: that is so on small ones. A price
    is always a multiple of 50."""
    b, g, r = cv2.split(button.astype(np.float32))
    light, high, cut = (g - cv2.max(b, r)).clip(0), len(button), []
    if min(light.shape) < 10 or light.max() < 25:
        return 0
    lit, edge = light > 0.45 * np.percentile(light, 99), max(1, round(min(light.shape) / 25))
    for _ in range(2):                                 # without its frame, first above and below, then on both sides
        line, end = lit.mean(axis=1) > FRAMED, max(2, len(lit) // 4)
        cut.append(slice(line[:end].cumsum().argmax() + edge, len(lit) - line[:-end - 1:-1].cumsum().argmax() - edge))
        lit = lit[cut[-1]].T
    light = light[tuple(cut)]
    lines = _text_lines(light > 0.5 * np.percentile(light, 99.5), max(3, SPECK * high)) if light.size else ()
    if not lines:
        return 0
    lit, alone = light > 0.5 * np.percentile(light, 99.5), len(lines) == 1           # else the $ has a line of its own
    at, found = np.flatnonzero(lit[lines[-1][0]:lines[-1][-1] + 1].any(axis=0)), []
    for many in range(3, LONGEST + 1):
        for late in (0,) if alone else (0, 1):         # a 1 begins one dot further on
            wide = (np.ptp(at) + 1) / (6 * many + 8 if alone else 6 * many - 2 - late)
            left = at[0] + (10 if alone else -late) * wide
            rows = lines[-1][0] + np.flatnonzero(lit[lines[-1][0]:lines[-1][-1] + 1, max(0, int(left)):].any(axis=1))
            tall = (np.ptp(rows) + 1) / 5 if len(rows) else 0
            if tall and 0.7 < wide / tall < 1.4:
                found.append((_reads_as(light, left, rows[0], many, wide, tall), left, rows[0], many, wide, tall))
    if not found:
        return 0
    _, left, top, many, wide, tall = max(found, key=lambda one: one[0])
    third = (-1 / 3, 0, 1 / 3)
    like, clear, price = max(_reads_as(light, left + aside * wide + (1 - size) * wide * (3 * many - 1), top + down * tall, many, wide * size, tall)
                             for aside in third for down in third for size in (0.97, 1, 1.03))
    return price if like >= LIKELY and clear >= CLEARLY else 0


def _reads_as(light, left, top, many, wide, tall):
    """(how much it looks like that, how much less the next best digit does, the number) if so many digits begin there, each dot of them that
    wide and that high."""
    likes = []
    for x in left + 6 * wide * np.arange(many):
        there = np.float32([[wide / PIECES, 0, x - wide + wide / PIECES / 2 - 0.5], [0, tall / PIECES, top - tall + tall / PIECES / 2 - 0.5]])
        one = cv2.warpAffine(light, there, (6 * PIECES, 7 * PIECES), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP).ravel()
        one = one - one.mean()
        likes.append(max(_on_cards() @ (one / max(1e-3, np.linalg.norm(one))), key=np.max))
    likes = np.array(likes)
    likes[0, 0] = likes[-1, 1:] = likes[-2, 1:5] = likes[-2, 6:] = -1                   # it ends with 00 or 50
    second, best = np.sort(likes, axis=1)[:, -2:].T
    return best.mean(), (best - second).min(), int("".join(map(str, likes.argmax(axis=1))))


SPACE = 0.6                             # the space on a card is wider than that, in heights of its letters. Between two of them it is 0.3


def _says_on_phone(button):
    """The same on a phone. The speed button is on top of a corner there, so the frame isn't complete, and the letters aren't as wide
    as high. But most of the time each stands for itself: the price is what follows the space after $, or the last one of two lines.
    MAX has no space."""
    lit = _lit(button)
    line = lit.mean(axis=1) > FRAMED                   # the frame is as thick on every side
    edge = 3 + max(int(line[:len(lit) // 4].cumsum().argmax()), int(line[:-len(lit) // 4 - 1:-1].cumsum().argmax()))
    lit = lit[edge:-edge, edge:-edge]
    lines = [run for run in _runs(lit.any(axis=1)) if run[1] - run[0] > 0.08 * len(button)]
    if not lines:
        return False, 0
    top, low = lines[-1]
    solid = cv2.morphologyEx(lit[top:low].any(axis=0).astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 3), np.uint8))
    letters = [run for run in _runs(solid[0]) if run[1] - run[0] > 0.03 * button.shape[1]]          # a thin line in one can be missing
    if len(lines) > 1 or not letters:
        return False, len(letters)
    if len(letters) > 1 and letters[1][0] - letters[0][1] > SPACE * (low - top):
        return False, len(letters) - 1
    if (top + low - len(lit)) / 2 > SPECK * len(button):                    # it is the number below a $ that is too thin to be seen
        return False, len(letters)
    middle = (letters[0][0] + letters[-1][1]) / 2
    return len(letters) < 5 and abs(middle - lit.shape[1] / 2) < 0.08 * lit.shape[1], 0


# ---------------------------------------------------------------- what is only there on a phone

CONFIRM = (0.0, 0.79, 0.45, 1.0), (1.03, 4.6), (0.05, 0.2)         # where the button is, how many times as wide as high its inside is, and how high.
#                                         The button to upgrade a unit ends above that, and on a folding phone Confirm is nearly square or small.
#                                         Quite square is the frame of a unit in the bar. It can be green too, and is black until its picture is there
CROSS_AT = 0.27, -4.26                  # where the X of a card is, from the middle of its Sell button, in widths and heights of that,
CROSS_ABOVE = 0.44, -3.75               # and on one right above its unit. That is from a PC: nobody has a picture of such a card on a phone


def confirm_button(img):
    """Confirm, or None. It is there as long as a unit is in hand, and always green, also where the unit can't stand."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = (round(at * size) for at, size in zip(CONFIRM[0], (w, h, w, h)))
    b, g, r = cv2.split(img[y0:y1, x0:x1])
    green = _mostly(g, (r, b), 150, 255)
    # by its black inside: the ring around a unit that can stand there is as green as the frame, and wherever it goes on behind it the two are one
    for x, y, bw, bh, _ in cv2.connectedComponentsWithStats(cv2.bitwise_not(green), connectivity=4)[2][1:].tolist():
        if (CONFIRM[1][0] < bw / bh < CONFIRM[1][1] and CONFIRM[2][0] * h < bh < CONFIRM[2][1] * h and _framed(green, x - 1, y - 1, bw + 2, bh + 2) > 0.9
                and np.median(img[y0 + y:y0 + y + bh, x0 + x:x0 + x + bw].max(axis=2)) < 60):
            return Hit(x0 + x, y0 + y, bw, bh, 1.0)
    return None


def card_close(img, card):
    """The X that closes this open card at the side of the screen. If nothing there looks like one, it is the place where that has to be: nobody
    has seen it on every kind of screen, and a tap there can only hit the card."""
    if card.sell is None or card.upgrade is None:
        return None
    (_, _, w, h), (right, down) = card.upgrade, CROSS_AT if card.aside else CROSS_ABOVE
    cx, cy, near = card.sell[0] + right * w, card.sell[1] + down * h, 0.6 * h
    beside = min(near, 0.4 * w)                        # a narrow card has the unit's name right beside it
    x0, y0 = max(0, int(cx - beside)), max(0, int(cy - near))
    light = (img[y0:max(0, int(cy + near)), x0:max(0, int(cx + beside))].min(axis=2) > 100).astype(np.uint8)
    if not light.size:
        return None
    light = cv2.morphologyEx(light, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))             # it is made of single dots
    best = 0.6, None
    for x, y, bw, bh, _ in cv2.connectedComponentsWithStats(light, connectivity=8)[2][1:].tolist():
        if 0.15 * h < bh < 0.6 * h and abs(bw - bh) <= 0.3 * bh:
            shape = cv2.resize(light[y:y + bh, x:x + bw].astype(np.float32), (15, 15), interpolation=cv2.INTER_AREA)
            like = np.corrcoef(shape.ravel(), CROSS.ravel())[0, 1] if shape.std() else 0.0
            best = max(best, (like, (x0 + x, y0 + y, bw, bh)), key=lambda it: it[0])
    return Hit(*best[1], float(best[0])) if best[1] else Hit(round(cx), round(cy), 1, 1, 0.0)


def open_chat(img, point):
    """The chat's button at the top left while the chat is open, or None. It is filled with white then, else there is only its outline. 44 points
    further left is the one for the menu, with three lines. point: so many pixels one point of the screen has. Roblox's own buttons go by those."""
    light = (img[:round(64 * point), :round(0.4 * img.shape[1])].min(axis=2) > 100).astype(np.uint8)            # behind them it is 34 at most
    parts = [(x + w / 2, y + h / 2, Hit(x, y, w, h, much / (w * h))) for x, y, w, h, much in
             cv2.connectedComponentsWithStats(light, connectivity=8)[2][1:].tolist() if abs(w / point - 20.6) < 3]
    return next((it for x, y, it in parts if abs(it.h / point - 18.8) < 3 and it.score > 0.5 and
                 any(line.h < 3 * point and abs(left + 44 * point - x) < 3 * point and abs(high - y) < 8 * point for left, high, line in parts)), None)


def phone_box(img):
    """Whether something large and plain in the colour of Roblox's own boxes is in the middle. For those that roblox_box doesn't know: this
    only tells that there is one. All of a box is in one and the same colour, and it ends before the edge of the picture. The dark floor of
    a night and the page on which Roblox loads the game can have such a colour, too."""
    h = img.shape[0]
    part = cv2.resize(img[h // 4:h - h // 4], (240, 60), interpolation=cv2.INTER_NEAREST)
    middle, edges = part[:, 60:180], (part[:, :12], part[:, -12:])
    for colour, _, _ in BOXES:
        near = cv2.inRange(middle, tuple(c - 7 for c in colour), tuple(c + 7 for c in colour)) > 0
        if near.mean() < 0.2:
            continue
        own = np.median(middle[near], axis=0)
        plain = lambda part: cv2.inRange(part, own - 2, own + 2) > 0
        rows, columns = plain(middle).mean(axis=1) > 0.4, plain(middle).mean(axis=0) > 0.4
        if rows.mean() > 0.5 and columns.mean() > 0.4 and all(plain(edge).mean() < 0.5 for edge in edges):
            return True
    return False


def in_the_game(img):
    """Whether Roblox's own buttons are at the top left. In the game they always are, 7 bright parts in all. The page on which Roblox loads the
    game has a plain panel in the middle, too, but there is nothing at the top left but an X."""
    h, w = img.shape[:2]
    lit = (img[:h // 6, :w // 3].min(axis=2) > 50).astype(np.uint8)
    return cv2.connectedComponents(lit)[0] > 3           # the first one is the background


# ---------------------------------------------------------------- what an open card says the unit does

# The letters of the lines on a card, 5 rows of dots each. They aren't those of the names above it: these are lower, and not all as wide
SMALL = {c: np.array([[dot == "1" for dot in row] for row in rows.split()], np.float32) for c, rows in {
    "A": "0110 1001 1111 1001 1001", "B": "1110 1001 1110 1001 1110", "C": "0110 1001 1000 1001 0110", "D": "1110 1001 1001 1001 1110",
    "E": "111 100 111 100 111", "G": "0111 1000 1011 1001 0110", "L": "100 100 100 100 111", "M": "10001 11011 10101 10001 10001",
    "N": "10001 11001 10101 10011 10001", "O": "0110 1001 1001 1001 0110", "P": "1110 1001 1110 1000 1000", "R": "1110 1001 1110 1001 1001",
    "S": "0111 1000 0110 0001 1110", "T": "111 010 010 010 010", "U": "1001 1001 1001 1001 0110", "W": "10101 10101 10101 10101 01010",
    "Y": "10001 01010 00100 00100 00100", ":": "0 1 0 1 0", " ": "000 000 000 000 000"}.items()}
STATS = "DAMAGE", "RANGE", "COOLDOWN"   # what a card tells of every unit, and what can be boosted. TYPE is the line below those
FINE = 4                                # a dot is compared at so many pixels
READS, MAYBE = 0.8, 0.75                # a line begins with some words if it looks that much like them. Below the second it surely doesn't:
#                                         the right ones reach 0.85 and more, others up to 0.7
ALIKE = 0.09                            # another letter may look so much more like one of BOOST: it's 0.04 at most, and 0.14 if it is one
THIN, LIT = 0.75, 80                    # a line can't be read when its dots are lower than so many pixels. And a letter is that bright
# How it looks for words with a mouse, and by touch: the letters, how wide a dot can be, in fifths of their height, first for one word, then for
# all of them, how high it is then, in widths of that, and MAYBE. A phone would take a second or two for all of those sizes. But its cards are
# larger, so there the letters can be exact, with the second free dot behind each of them: the right words reach 0.85 and more, others hardly 0.79.
# Small letters can be up to a pixel lower than they are wide for, and only whole rows of them count: so a dot can be 1.17 of those fifths wide
SHAPES = {False: (SMALL, np.linspace(0.95, 1.45, 17), np.linspace(0.95, 1.05, 11), (0.77, 0.86, 0.95), MAYBE),
          True: ({c: np.pad(dots, ((0, 0), (0, int(c != " ")))) for c, dots in SMALL.items()}, np.linspace(0.86, 1.175, 10),
                 np.linspace(0.97, 1.03, 5), (1,), 0.79)}


@functools.lru_cache(500)
def _words(text, wide, high, touch=False):
    """What that looks like on a card where a dot is so many pixels wide and high."""
    dots = np.pad(np.hstack([np.pad(SHAPES[touch][0][c], ((0, 0), (0, 1))) for c in text])[:, :-1], 1)
    return cv2.GaussianBlur(np.kron(dots, np.ones((FINE, FINE), np.float32)), (0, 0), sigmaX=0.65 * FINE / wide, sigmaY=0.65 * FINE / high)


def _begins(line, high, text):
    """How much a line on a card, 0 to 255, looks like it begins with that. Its letters are about `high` pixels high. The first letters
    tell how wide its dots are, and only when those fit it looks at all of it: the longer that is, the more exact it has to be."""
    return _fits(line, high, text)[0]


def _fits(line, high, text):
    """The same, with (the width and the height of a dot, and where those words are on it)."""
    head, best, (letters, first, then, flat, maybe) = text.split()[0], (0.0, 0.0), SHAPES[layout.now.touch]
    for words, sizes in (head, high / 5 * first), (text, None):
        if sizes is None:
            if words == head or best[0] < maybe:
                break
            sizes, best = best[1] * then, (0.0, 0.0)
        room = sum(letters[c].shape[1] + 1 for c in words) + 2
        for wide in np.round(sizes, 2).tolist():
            for tall in (round(wide * f, 2) for f in flat):
                like = _words(words, wide, tall, layout.now.touch)
                big = cv2.resize(line[:, :round(room * wide) + 6], None, fx=FINE / wide, fy=FINE / tall, interpolation=cv2.INTER_LINEAR)
                if big.shape[0] >= like.shape[0] and big.shape[1] >= like.shape[1]:
                    _, much, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(big, like, cv2.TM_CCOEFF_NORMED))
                    if big[y:y + like.shape[0], x:x + like.shape[1]].max() > LIT:                # what is empty looks like everything
                        best = max(best, (much, wide, tall, (x, y)))
    return best


def _says_boost(line, high, stat):
    """How much it looks like a line that begins with DAMAGE BOOST, say. Another word like BURST or BONUS looks nearly the same as a
    whole. So with any of its letters changed into another one it has to look less like it."""
    text = f"{stat} BOOST"
    like, *fit = _fits(line, high, text)
    if like < READS:
        return like
    (wide, tall, (x, y)), (letters, *_, maybe) = fit, SHAPES[layout.now.touch]
    big = cv2.resize(line, None, fx=FINE / wide, fy=FINE / tall, interpolation=cv2.INTER_LINEAR)
    for i in range(len(stat) + 1, len(text)):
        left = FINE * sum(letters[c].shape[1] + 1 for c in text[:i])
        right = left + FINE * (SMALL[text[i]].shape[1] + 2)
        part = big[max(0, y - 1):y + 7 * FINE + 1, max(0, x + left - 3):x + right + 3]              # it can be a bit beside its place
        same = {c: cv2.matchTemplate(part, _words(text[:i] + c + text[i + 1:], wide, tall, layout.now.touch)[:, left:right],
                                     cv2.TM_CCOEFF_NORMED).max() for c in SMALL if c.isalpha() and SMALL[c].shape == SMALL[text[i]].shape}
        if max(same.values()) > same[text[i]] + ALIKE:
            return maybe
    return like


def only_boosts(img, card):
    """Whether the unit with that open card makes others stronger: True, False, or None if it can't tell. For one that does there is a
    line like "DAMAGE BOOST: +12%". For any other one there are DAMAGE, RANGE, COOLDOWN and TYPE, and it takes all four to be sure: some
    of them can come up late, or have something in front of them."""
    if not card.buttons or card.buttons[0] < 0:
        return None
    upgrade, _, sell, y, w, h = card.buttons
    top, right = round(y - 3.05 * h), round(sell + 0.8 * w)
    text = img[max(0, top):round(y - 0.42 * h), round(upgrade + 0.2 * w):right].max(axis=2).astype(np.float32)
    if top < 0 or min(text.shape) < 5:
        return None
    rows = np.flatnonzero(np.diff(np.pad(text.max(axis=1) > LIT, 1).astype(np.int8))).reshape(-1, 2).tolist()
    lines = []
    for a, b in rows[rows[0][0] == 0:] if rows else ():          # without the end of the name above them
        left = max(0, int(np.flatnonzero(text[a:b].max(axis=0) > LIT)[0]) - 3)
        lines.append((np.pad(text[max(0, a - 3):b + 3, left:], ((3, 3), (3, 0))), b - a))
    readable, maybe = [line for line in lines if line[1] >= 5 * THIN], SHAPES[layout.now.touch][-1]
    boost = max((_says_boost(*line, stat) for line in readable for stat in STATS), default=0.0)
    if boost >= READS:
        return True
    if boost >= maybe or len(readable) != len(lines) or len(lines) != 4 or right > img.shape[1]:
        return None
    plain = all(_begins(*line, f"{word}:") >= READS for line, word in zip(lines, (*STATS, "TYPE")))
    return False if plain and _begins(*lines[3], "TYPE: SUPPORT") < maybe else None


# ---------------------------------------------------------------- the enemy path, learned from motion

def _green(img):
    b, g, r = cv2.split(img)
    return cv2.compare(cv2.min(cv2.subtract(g, 90), cv2.subtract(g, cv2.max(b, r))), 60, cv2.CMP_GT)


def health(img):
    """How much of the green bar under the waves is left, 0 to 1. None where there is no such bar. It has a black frame, and is
    all black when nothing is left."""
    (h, w), (narrow, wide) = img.shape[:2], layout.now.base
    (top, low), left = (int(at * h) for at in layout.now.health), int(0.25 * w)
    n, _, stats, _ = cv2.connectedComponentsWithStats(_green(img[top:low, left:w - left]), connectivity=4)
    for x, y, bw, bh, area in stats[1:].tolist():
        x, y = x + left, y + top
        full = w - 2 * x                               # it is in the middle, and what is lost goes on the right
        if (0.022 * h < bh < 0.06 * h and area > 0.5 * bw * bh and narrow < full / w < wide
                and (img[y:y + bh, x - 4:x - 1].max(axis=2) < 70).mean() > 0.7):
            if layout.now.touch:                       # the number on it can be as high as the bar, and cut it in two
                bw = max((a + c for a, b, c, d, _ in stats[1:].tolist() if a + left >= x and a + c + left <= w - x + 2
                          and abs(b + top - y) < 0.3 * bh and d > 0.6 * bh), default=x + bw - left) + left - x          # its end can be covered
            return min(1.0, bw / (full - bh / 5))
    return 0.0 if _empty(img) else None


def _empty(img):
    """Whether that bar is there without any green: a black band that is as wide, with something else beside it, above it and
    below it, and only the white number in its middle."""
    (h, w), (top, low), base = img.shape[:2], layout.now.health, layout.now.base
    wide = base[0] if layout.now.touch else sum(base) / 2                 # on a phone it isn't known, but this wide it is for sure
    y0, y1, x0, x1 = int((top - 0.02) * h), int(low * h), round((1 - wide) / 2 * w), round((1 + wide) / 2 * w)
    n0, n1 = int(0.42 * w), int(0.58 * w)                                 # the number is between these
    black = cv2.inRange(img[y0:y1], (0, 0, 0), (24, 24, 24)) > 0
    rows = np.hstack((black[:, x0 + 2:n0], black[:, n1:x1 - 2])).mean(axis=1) > 0.98
    ends = np.flatnonzero(np.diff(np.r_[False, rows, False]))
    for top, low in zip(ends[::2].tolist(), ends[1::2].tolist()):
        beside = np.hstack((black[top:low, int(0.25 * w):int(0.28 * w)], black[top:low, int(0.72 * w):int(0.75 * w)]))
        number = (img[y0 + top:y0 + low, n0:n1].min(axis=2) > 150).mean()
        if top > 0 and low < len(rows) and 0.022 * h < low - top < 0.08 * h and beside.mean() < 0.5 and 0.02 < number < 0.4:
            return True
    return False


FEET = 2.0                              # so many times as far below the bar as that is wide: 1.7 for small enemies, 2.4 for big ones


def enemies(img):
    """(x, y, wide) of the enemies in the picture, as fractions: where their feet are, and how wide the bar over their head is,
    which tells how far away they are. It is green in a dark frame, with a white number in the middle, and shows through walls.
    Units have none."""
    h, w = img.shape[:2]
    dark = lambda y0, y1, x, bw: (img[y0:y1, x:x + bw].max(axis=2) < 70).any(axis=0).mean() > 0.7
    top = int(0.1 * h)
    green = _green(img[top:int(0.9 * h)])
    left, above, wide, high = cv2.boundingRect(green)            # most of the picture has nothing green, and going through all of it takes longer
    if not wide:                                                 # than the rest of this
        return []
    n, _, stats, _ = cv2.connectedComponentsWithStats(green[above:above + high, left:left + wide], connectivity=4)
    parts = []
    for x, y, bw, bh, area in stats[1:].tolist():
        x, y = x + left, y + above + top
        if (2 <= bh <= h / 45 and max(5, 2.2 * bh) <= bw <= 16 * bh and area > 0.75 * bw * bh
                and dark(y - 2, y, x, bw) and dark(y + bh, y + bh + 2, x, bw)):
            parts.append((x, y, bw, bh))
    bars = []
    for x, y, bw, bh in sorted(parts):
        for bar in bars:
            x0, y0, bw0, bh0 = bar
            if (abs(y0 - y) <= 1 and abs(bh0 - bh) <= 1 and x - x0 - bw0 < 7 * bh and x + bw - x0 <= 17 * bh
                    and _some_white(img[y:y + bh, x0 + bw0:x])):            # the number is between them
                bar[2] = x + bw - x0
                break
        else:
            bars.append([x, y, bw, bh])
    out = []
    for x, y, bw, bh in bars:
        wide = bw + _lost(img[y:y + bh, x + bw:x + 17 * bh], 7 * bh)
        wide = wide if 8 * bh <= wide <= 17 * bh else 11.5 * bh             # otherwise something covers a part of it
        if _some_white(img[y:y + bh, x + round(wide / 4):x + round(3 * wide / 4)]):
            out.append(((x + wide / 2) / w, (y + FEET * wide) / h, wide / w))
    return out


def _some_white(part):
    return part.size > 0 and bool(((part.min(axis=2) > 110) & (np.ptp(part, axis=2) < 50)).any())


def _lost(rest, most):
    """How wide the red part of such a bar is, to the right of the green one: that is the health it has lost. The number may
    cover up to `most` of it."""
    b, g, r = cv2.split(rest.astype(np.int16)) if rest.size else np.zeros((3, 1, 1), np.int16)
    end = 0
    for x in np.flatnonzero(((r > 110) & (r > 2 * g) & (r > 2 * b)).mean(axis=0) > 0.4).tolist():
        if x - end > 2 and not (x - end < most and _some_white(rest[:, end:x])):
            break                                      # that is the next one's
        end = x + 1
    return end


ABOVE, SIDEWAYS, AHEAD = 2, 45, 110     # the floor seen from above: so many pixels for a stud, and so many studs of it
CLOSE = 62                              # up to here it can be told how wide something is
PATH_WIDE, PATH_LEAST = (3.8, 8.3), 130  # how wide the path can seem there, and how much of it has to be there, in square studs
STRONG = (150, 130), (110, 100)         # its colour is stronger than the first, the one of the ground beside it weaker than the second
AROUND = 22                             # studs: so much of the floor around a place tells what the ground looks like there
DIFFERS = 13, 13, 24                    # so much redder, bluer or lighter than that, each from 0 to 255, is something else
BOTH, BESIDE, GAP = 0.5, 2.5, 8         # so much of a path has ground on both sides, so many studs away from its edges. And there
#                                         can be gaps in that of so many studs, at a corner or where somebody stands
CARPET_WIDE = 3.8, 10.0                 # the camera can stand higher or lower than it does most of the time
SQUARES, CHEQUERED = 4.4, 0.5           # studs: two squares of a chequered floor. So much of the floor nearby has to look like one


def drawn_path(img, eye=camera.Eye()):
    """(right, ahead, sure) for places along the middle of the path where it is drawn on the floor, the first two in studs. On the
    Christmas maps it is: a band in a strong colour on white ground. From above it is equally wide everywhere, unlike walls, doors
    and trees. Whatever else has that colour may be part of the path as well, but isn't sure to be."""
    top = _from_above(camera.small(img), eye)
    hue, strong, light = (one.astype(np.int16) for one in cv2.split(cv2.cvtColor(top, cv2.COLOR_BGR2HSV)))
    much, places = PATH_LEAST * ABOVE ** 2, np.zeros(hue.shape, bool)
    path = places
    for least, most in STRONG:
        coloured, white = (strong > np.where(np.abs(hue - 65) < 30, 150, least)) & (light > 45), (strong < most) & (light > 85)
        coloured[:(AHEAD - CLOSE) * ABOVE] = False         # a green that isn't strong is a tree
        for tone in range(0, 180, 10):
            near = np.abs((hue - tone + 90) % 180 - 90) <= 10
            if (near & coloured).sum() < much:
                continue
            band = sum((part for part, half, far in _parts(near & coloured) if _is_band(part, half, far) and _ground_beside(part, white) >= 0.6),
                       np.zeros_like(path))
            if band.sum() >= much:
                much, path = band.sum(), band
                alike = near & (np.abs(strong - np.median(strong[band])) <= 50) & (np.abs(light / np.median(light[band]) - 1) <= 0.35)
                places = np.any([part & (far > 0.6 * half) for part, half, far in _parts(alike | band)], axis=0)
    rows, columns = np.nonzero(places)
    return columns / ABOVE - SIDEWAYS, AHEAD - rows / ABOVE, path[rows, columns]


def carpet(img, eye=camera.Eye()):
    """The same for the other maps. There it is a carpet on a floor that is just as dark, only redder, greener or bluer than the
    ground around it. Or the floor is chequered, and the path a plain dark one: from far away the squares are grey. A path has
    ground on both sides. A wall, or the red edge along its foot, only has some on one."""
    top = _from_above(camera.small(img), eye)
    path, places = _other_ground(top, ((0, 1), (0, -1), (1, 1), (1, -1)))
    if not path.any() and _chequered(top) >= CHEQUERED:
        path, places = _other_ground(cv2.blur(top, (round(SQUARES * ABOVE),) * 2), ((2, -1),))
    rows, columns = np.nonzero(places)
    return columns / ABOVE - SIDEWAYS, AHEAD - rows / ABOVE, path[rows, columns]


def _tints(top):
    """How red, how blue and how light each place is, from 0 to 255. A shadow only changes the last."""
    b, g, r = cv2.split(top.astype(np.float32) + 4)
    tints = 128 + 255 * (r - g) / (b + g + r), 128 + 255 * (b - (r + g) / 2) / (b + g + r), 40 * np.log2((b + g + r) / 12)
    return [cv2.medianBlur(np.clip(one, 0, 255).astype(np.uint8), 3).astype(np.int16) for one in tints]


def _other_ground(top, ways):
    """(the path, the middle of it and of what looks like it further away) as masks of the floor. The ways are what it differs in
    from the ground around it: which of the tints, and whether it has more or less of that."""
    tints, known = _tints(top), top.max(axis=2) > 0
    off = [one - cv2.medianBlur(one.astype(np.uint8), round(AROUND * ABOVE) | 1) for one in tints]
    ground = known & np.all([np.abs(one) < 0.6 * least for one, least in zip(off, DIFFERS)], axis=0)
    ground = cv2.morphologyEx(ground.astype(np.uint8), cv2.MORPH_CLOSE, _round(0.8)) > 0
    much, path = PATH_LEAST * ABOVE ** 2, np.zeros(known.shape, bool)
    places = path
    for i, sign in ways:
        differs = known & (off[i] * sign > DIFFERS[i])
        solid = cv2.blur(differs.astype(np.float32), (3 * ABOVE + 1,) * 2) > 0.97             # chairs are not
        near = differs.copy()
        near[:(AHEAD - CLOSE) * ABOVE] = False
        band = np.zeros_like(path)
        for part, half, far in _parts(near):           # a beam of light is no carpet
            if _is_band(part, half, far, CARPET_WIDE) and np.median(off[2][part]) < DIFFERS[2]:
                middle = _between(part, half, far, ground)
                if middle.sum() >= BOTH * _ridge(part, far).sum():
                    band |= part & _around(middle & solid)
        if band.sum() >= much:
            much, path = band.sum(), band
            alike = differs & np.all([np.abs(one - np.median(one[band])) <= most for one, most in zip(tints, (14, 14, 40))], axis=0)
            places = np.any([part & (far > 0.6 * half) & _around(_between(part, half, far, ground) & solid)
                             for part, half, far in _parts(alike | band)], axis=0)
    return path, places


def _around(middle):
    return cv2.dilate(middle.astype(np.uint8), _round(GAP)) > 0


def _chequered(top):
    """How much of the floor nearby is made of light and dark squares: there every place is about as far from the middle of the two
    as any other."""
    light, size = _tints(top)[2].astype(np.float32), (round(SQUARES * ABOVE),) * 2
    off = (light - cv2.blur(light, size)) ** 2
    much = cv2.blur(off, size)
    squares = (much > 14 ** 2) & (cv2.blur(off * off, size) < 2.2 * much * much)
    near = slice((AHEAD - 45) * ABOVE, (AHEAD - 8) * ABOVE), slice((SIDEWAYS - 25) * ABOVE, (SIDEWAYS + 25) * ABOVE)
    known = top.max(axis=2)[near] > 0
    return squares[near][known].mean() if known.any() else 0.0


@functools.lru_cache(32)
def _places(h, w, eye):
    right, ahead = np.meshgrid(np.arange(-SIDEWAYS, SIDEWAYS, 1 / ABOVE), np.arange(AHEAD, 4, -1 / ABOVE))
    x, y = eye.on_screen(right, ahead, (h, w))
    return (x * w).astype(np.float32), (y * h).astype(np.float32)


def _from_above(img, eye):
    return cv2.remap(img, *_places(*img.shape[:2], eye), cv2.INTER_LINEAR)


def _round(studs):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (round(studs * ABOVE) | 1,) * 2)


def _parts(mask):
    """(it, half of how wide it is, how far each place is from its edge) for all parts of a mask but the tiny ones."""
    mask = cv2.morphologyEx(cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, _round(1.5)), cv2.MORPH_OPEN, _round(1.5))
    n, parts, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    far = cv2.distanceTransform(cv2.copyMakeBorder(mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1]
    for i in np.flatnonzero(stats[1:, 4] >= 12 * ABOVE ** 2) + 1:
        yield parts == i, np.median(far[_ridge(parts == i, far)]), far


def _ridge(part, far):
    return part & (far >= cv2.dilate(far, np.ones((3, 3), np.uint8)) - 0.01)


def _is_band(part, half, far, wide=PATH_WIDE):
    """Whether that part of the floor is as wide as the path everywhere. What stands upright, like a present, turns into a long
    streak that leads away from the camera."""
    if not (wide[0] <= 2 * half / ABOVE <= wide[1] and part.sum() >= 6.4 * half ** 2):
        return False
    rows, columns = np.nonzero(part)
    places = np.stack([columns / ABOVE - SIDEWAYS, AHEAD - rows / ABOVE])
    (across, along), ways = np.linalg.eigh(np.cov(places))
    middle = places.mean(axis=1) / np.linalg.norm(places.mean(axis=1))
    return ((np.abs(far[_ridge(part, far)] - half) < 0.3 * half).mean() >= 0.6
            and not (along > 9 * across and abs(ways[:, 1] @ middle) > np.cos(np.radians(12))))


def _ground_beside(part, ground):
    """How much of what is next to that part of the floor is ground."""
    grown = part.astype(np.uint8)
    return ground[cv2.dilate(grown, _round(4)) > cv2.dilate(grown, _round(1.5))].mean()


def _between(part, half, far, ground):
    """The places in the middle of that band that have ground to their left and to their right, as a mask."""
    middle, away = _ridge(part, far), round(half + BESIDE * ABOVE)
    rows, columns = np.nonzero(middle)
    ground, has = np.pad(ground, away), np.zeros(len(rows), bool)
    for way in np.arange(8) * np.pi / 8:
        y, x = round(away * np.sin(way)), round(away * np.cos(way))
        has |= ground[rows + away + y, columns + away + x] & ground[rows + away - y, columns + away - x]
    middle[rows, columns] = has
    return middle


class PathHeat:
    """Where things move while the camera stands still: the enemies' path (and attack effects,
    which sit next to it anyway). Spots near the most heat are where units do the most."""

    def __init__(self):
        self.prev, self.heat = None, None
        self.still = False                 # whether the camera stood still between the last two pictures

    def add(self, img):
        small = cv2.cvtColor(cv2.resize(img, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        small = small.astype(np.float32)
        before, self.prev, self.still = self.prev, small, False
        if before is None:
            return
        moved = np.abs(small - before) > 18
        if moved.mean() > 0.12:            # the camera moved, or it snows: a median leaves nothing of the flakes
            moved = np.abs(cv2.medianBlur(small, 5) - cv2.medianBlur(before, 5)) > 18
            if moved.mean() > 0.07:        # the camera: this pair says nothing
                return
        self.still = True
        moved = moved.astype(np.float32)
        for x0, y0, x1, y1 in layout.now.others:
            moved[round(90 * y0):round(90 * y1), round(160 * x0):round(160 * x1)] = 0
        self.heat = moved if self.heat is None else self.heat + moved

    def score(self, fx, fy, radius=0.12):
        """Heat within `radius` (fraction of the width) of a spot given as fractions."""
        if self.heat is None:
            return 0.0
        h, w = self.heat.shape
        cx, cy, r = int(fx * w), int(fy * h), max(2, int(radius * w))
        y0, y1, x0, x1 = max(0, cy - r), min(h, cy + r), max(0, cx - r), min(w, cx + r)
        return float(self.heat[y0:y1, x0:x1].sum())
