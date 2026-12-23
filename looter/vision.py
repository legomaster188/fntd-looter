"""What the macro sees: the money and the wave on the HUD, what the units cost, the game's buttons and screens, and
whether a placement preview is green or red. Everything works on a BGR frame of the window's client
area at any size; positions come back in that frame's pixels.

The game's UI scales with the window: at 1280x720 it is 1.0. In a window of another shape a box stretches with it, while
a text or an icon keeps its proportions and gets as big as one side allows: at 800x600 anything from 0.62 to 0.83."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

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

def green_text(img, exact=False):
    """Mask of the HUD's bright green pixel font (money, unit prices). exact: only the very green of the money, which has
    hardly any red in it. The fir tree on the Christmas maps is bright green, too, and stands right behind the money."""
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    if exact:
        return ((g > 150) & (5 * r < g) & (5 * b < 2 * g)).astype(np.uint8)
    return ((g > 150) & (g - r > 70) & (g - b > 40)).astype(np.uint8)


def _glyph_boxes(mask, s):
    """Glyph-sized blobs as (x, y, w, h), left to right."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if 9 * s <= h <= 34 * s and w <= 1.6 * h and area >= 12 * s * s:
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
        for ln in _lines(_glyph_boxes(mask, s)):
            for i, box in enumerate(ln if behind else ln[:1]):
                c, d = self.classify(mask, box)
                if c == "$" and d <= 0.35 and (best is None or len(ln) - i > len(best)):
                    best = ln[i:]
        return mask, best, (x0, y0)

    def read(self, img):
        """The money on screen, or None when it can't be read. Every letter of the font is equally wide, so a digit that
        got lost leaves a hole. That is None as well: a part of the number must not pass for all of it."""
        for behind in (False, True):                 # with something green behind it: a fir tree, or a wall of light
            for exact in (True, False):              # a screen with other colours can make it another green
                mask, line, (x0, _) = self.find_line(img, exact=exact, behind=behind)
                number = self.number(mask, line, middle=img.shape[1] / 2 - x0 if behind else None) if line else None
                if number is not None:
                    return number
        return None

    def number(self, mask, line, comma=True, middle=None):
        """The number on a line that starts with $, with a comma in front of every three digits or without any. middle: where
        the middle of that text has to be. Then what doesn't look a lot like a digit doesn't matter: if it was one, the rest
        is too far left."""
        x, _, w, _ = line[0]
        step, end, place, digits, commas = w * 13 / 12, x + w, 0, {}, set()
        for box in self._after(mask, line[0], step, middle is not None):
            if box[3] < 0.7 * line[0][3]:
                commas.add(place + 1)
                continue
            right = box[0] + box[2]
            c, d = self.classify(mask, box)
            if middle is not None and (d > 0.28 or not c.isdigit()):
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

class PriceReader(MoneyReader):
    """Reads the price at the bottom of every unit card, in the same font as the money but smaller."""

    def read(self, img):
        """{"1": 600, "2": 1000, ...}, one for every card in the hotbar, with None where the number can't be read.
        Empty when the hotbar isn't there, or something covers a part of it."""
        h, w = img.shape[:2]
        top = int(0.65 * h)
        low = img[top:]
        row = self._row(self._boxes(green_text(low)), w, ui_scale(img))
        return {str(i): self._price(low[y:y + bh, x:x + bw]) for i, (x, y, bw, bh) in enumerate(row, 1)}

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
    def _row(boxes, wide, s):
        """The price boxes out of everything that is outlined in green: as large as each other, side by side with the
        same gap, in the middle of the window."""
        for x, y, w, h in boxes:
            row = sorted(b for b in boxes if abs(b[1] - y) <= 2 * s and abs(b[2] - w) <= 0.1 * w and abs(b[3] - h) <= 3 * s)
            at = [b[0] + b[2] / 2 for b in row]
            gaps = [b - a for a, b in zip(at, at[1:])]
            if gaps and max(gaps) <= 1.1 * min(gaps) and max(gaps) < 2 * w and abs(at[0] + at[-1] - wide) < 0.2 * w:
                return row
        return []

    def _price(self, box):
        """The number in a price box, looked at four times as large. Every price in the game is a multiple of 50."""
        edge = max(2, round(box.shape[0] / 7))
        text = box[edge:-edge, edge:-edge]
        if min(text.shape[:2]) < 4:
            return None
        mask = green_text(cv2.resize(text, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC))
        first = _glyph_boxes(mask, 4 * text.shape[0] / 34)[:1]
        if not first or self.classify(mask, first[0])[0] != "$":
            return None
        n = self.number(mask, first, comma=False)
        return n if n and n >= 50 and n % 50 == 0 else None


# ---------------------------------------------------------------- wave (Wave 4/15, or Wave 133/∞ on Endless)

def white_text(img):
    """Mask of the HUD's white pixel font. Its black edge keeps the letters apart from what is behind them."""
    return cv2.inRange(img, (201, 201, 201), (255, 255, 255)) // 255


class WaveReader(MoneyReader):
    """Reads the wave counter over the base bar, glyph by glyph like the money (assets/wave_glyphs.json)."""

    def __init__(self, path=ASSETS / "wave_glyphs.json"):
        super().__init__(path)

    @staticmethod
    def lines(mask, s):
        """Every run of blobs that could be the counter: a tall first letter, then what stands level with it."""
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        boxes = sorted(tuple(int(v) for v in r) for r in stats[1:n] if 5 * s <= r[3] <= 40 * s and r[4] >= 12 * s * s)
        for x, y, w, h, _ in boxes:
            if not 0.7 * h <= w <= 1.4 * h:
                continue
            line, slack = [(x, y, w, h)], 0.15 * h
            for bx, by, bw, bh, _ in boxes:
                if bx <= x or by < y - slack or by + bh > y + h + slack:
                    continue
                if bx - (line[-1][0] + line[-1][2]) > 2 * h:
                    break
                line.append((bx, by, bw, bh))
            if len(line) >= 7:                       # W a v e 1 / 1
                yield line

    def read(self, img):
        """(wave, waves this night has); None in place of the second is Endless. None when no counter is on screen."""
        h, w = img.shape[:2]
        mask = white_text(img[:int(0.25 * h), int(0.3 * w):int(0.7 * w)])
        for line in self.lines(mask, ui_scale(img)):
            text = ""
            for box in line:
                c, d = self.classify(mask, box)
                if d <= (0.42 if c == "/" else 0.35):
                    text += c
                elif box[3] > 0.6 * line[0][3]:          # lower ones are bits of a white floor between two letters
                    text += "?"
            got = re.match(r"Wave(\d{1,3})/(\d{1,2}|∞)(?!\d)", text)
            if got:
                return int(got[1]), None if got[2] == "∞" else int(got[2])
        return None


# ---------------------------------------------------------------- buttons and screens

YES = (0.425, 0.84, 0.1156, 0.0556)              # the outline of the end screen's YES as fractions: middle, width, height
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


def yes_place(img) -> Hit:
    """Where YES under "Play Again?" is, whether it can be seen or not: over 10,000 nights, won and lost, in windows of
    five shapes it was always at the same place."""
    h, w = img.shape[:2]
    cx, cy, bw, bh = YES[0] * w, YES[1] * h, YES[2] * w, YES[3] * h
    return Hit(int(cx - bw / 2), int(cy - bh / 2), int(bw), int(bh), 0.0)


def yes_button(img):
    """YES under "Play Again?", known by its green outline, or None. In a match nothing green is that big there."""
    want = yes_place(img)
    x0, y0 = want.x - want.w // 4, want.y - want.h // 2
    b, g, r = cv2.split(img[y0:y0 + 2 * want.h, x0:x0 + want.w * 3 // 2])
    _, _, boxes, _ = cv2.connectedComponentsWithStats(_mostly(g, (r, b), 60, 255), connectivity=8)
    for x, y, w, h, _ in boxes[1:]:              # the first one is the background
        if 0.88 < w / want.w < 1.12 and 0.8 < h / want.h < 1.25:
            return Hit(int(x0 + x), int(y0 + y), int(w), int(h), 1.0)
    return None


def yes_state(img):
    """What was answered to "Play Again?": "pressed" once YES is lit up. After a night it is Back To Lobby that is lit up at
    first: "waiting". On Endless neither ever is: "dim"."""
    yes, w = yes_place(img), img.shape[1]
    for name, x, one in (("pressed", yes.x, 1), ("waiting", w - yes.x - yes.w, 2)):
        box = cv2.split(img[max(0, yes.y - 3):yes.y + yes.h + 3, max(0, x - 3):x + yes.w + 3])
        if cv2.countNonZero(_mostly(box[one], [c for i, c in enumerate(box) if i != one], 180, 255)) > 0.04 * box[0].size:
            return name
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
    if h < 240:
        return None
    for colour, widths, crosses in BOXES:
        def plain(part, axis):
            """Where a whole line of it has the box's colour."""
            return cv2.inRange(part, tuple(c - 7 for c in colour), tuple(c + 7 for c in colour)).min(axis=axis) > 0
        band = plain(img[mid - 50:mid + 50, w // 2 - half:w // 2 + half], 0)
        left, right = band[:half][::-1], band[half:]     # by how far they are from the middle
        for start, end in reversed(_runs(left & right)):
            sizes = sorted(2 * end / wide for wide in widths if 0.97 < 2 * end / wide < 2.6)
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
    box = cv2.resize(box, (400, int(box.shape[0] / size)), interpolation=cv2.INTER_AREA)
    number = error_number(box)
    if number is None:
        return "question", None, None
    white = cv2.inRange(box, (235, 235, 235), (255, 255, 255))
    for bx, by, wide, high, _ in cv2.connectedComponentsWithStats(white, connectivity=4)[2][1:].tolist():
        if 120 < wide < 240 and 28 < high < 46:
            return "error", Hit(*(int(v) for v in (x + bx * size, y + by * size, wide * size, high * size)), 1.0, size), number
    return "error", None, number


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


def error_number(box):
    """The number in the line "(Error Code: 277)" on a box of Roblox's at its normal size, 400 pixels wide. None without
    that line: a box that asks whether you want to buy something looks the same."""
    gray = cv2.cvtColor(box, cv2.COLOR_BGR2GRAY)
    words, digits = (load(ASSETS / f"error_{name}.png", cv2.IMREAD_GRAYSCALE) for name in ("code", "digits"))
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, words, cv2.TM_CCOEFF_NORMED))
    if score < 0.58:
        return None
    number = 0
    for k in range(3):
        left = x + round(88 + 8.26 * k)
        place = gray[max(0, y - 1):y + 16, left - 3:left + 11]
        # each digit is there four times, a quarter of a pixel further to the right every time
        likely = [max(cv2.matchTemplate(place, digits[13 * i:13 * i + 13, 10 * d:10 * d + 10], cv2.TM_CCOEFF_NORMED).max()
                      for i in range(4)) for d in range(10)]
        number = 10 * number + int(np.argmax(likely))
    return number


class Templates:
    """assets/templates/<name>.png cut from 1280x720 frames, plus where on screen each one lives
    (assets/templates.json: region as fractions of the window, and threshold)."""

    def __init__(self, folder=ASSETS / "templates"):
        self.folder = Path(folder)
        meta = self.folder.parent / "templates.json"
        self.meta = json.loads(meta.read_text()) if meta.exists() else {}
        self.cache = {}

    def _tpl(self, name):
        if name not in self.cache:
            self.cache[name] = cv2.cvtColor(load(self.folder / f"{name}.png"), cv2.COLOR_BGR2GRAY)
        return self.cache[name]

    def find(self, img, name, threshold=None, region=None):
        """Best match of template `name` in its region, or None below the threshold."""
        tpl = self._tpl(name)
        m = self.meta.get(name, {})
        region = region or m.get("region", (0, 0, 1, 1))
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


def unit_card(img):
    """The open unit card, or None. It has three outlined buttons side by side, all the same size: green to upgrade, blue for
    the target, red to sell."""
    b, g, r = cv2.split(img)
    slack = max(3, img.shape[1] // 180)

    def beside(one, others):
        """The outline right of this one, level with it and just as big."""
        x, y, w, h = one
        for ox, oy, ow, oh in others:
            if abs(oy - y) <= 0.3 * h + 1 and abs(oh - h) <= 0.3 * h + 1 and abs(ow - w) <= 0.2 * w + 1 and -2 <= ox - (x + w) <= 0.25 * w:
                return ox, oy, ow, oh
        return None

    mask = _mostly(g, (r, b), 34, 255)
    green = _outlines(mask, slack)
    if not green:
        return None
    teal = _mostly(b, (r,), 34, 255) & cv2.compare(cv2.add(g, g), b, cv2.CMP_GT) & cv2.compare(b, g, cv2.CMP_GT)
    blue, red = _outlines(teal, slack), _outlines(_mostly(r, (g, b), 34, 255), slack)
    for one in green:
        target = beside(one, blue)
        if not target:
            continue
        (x, y, w, h), sell = one, beside(target, red)
        framed = all(mask[row:row + 2, x:x + w].any(axis=0).mean() > 0.8 for row in (y, y + h - 2))        # and no glitter
        if sell or framed and target[0] + 2.1 * target[2] > img.shape[1]:
            wide = _text_width(img[y:y + h, x:x + w])
            digits = next((n for n, least in ((6, 0.81), (5, 0.67), (4, 0.53), (3, 0.42)) if wide >= least), 0)
            return Card(sell and (sell[0] + sell[2] // 2, sell[1] + sell[3] // 2), bool(0.2 < wide < 0.42), 10 ** (digits - 1) if digits else 0)
    return None


def _text_width(button):
    """How much of the width of a green button is written on. On small ones no letter can be read, but MAX takes up a third,
    and with every digit of a price it is more."""
    edge = max(2, round(button.shape[0] / 7))
    b, g, r = cv2.split(button[edge:-edge, edge:-edge])
    lit = (g > g.max() // 2) & (g > cv2.add(r, r)) & (g > cv2.add(b, b))
    at = np.flatnonzero(lit.any(axis=0))
    return (at[-1] - at[0] + 1) / button.shape[1] if len(at) else 0.0


# ---------------------------------------------------------------- the enemy path, learned from motion

def _green(img):
    b, g, r = cv2.split(img)
    return cv2.compare(cv2.min(cv2.subtract(g, 90), cv2.subtract(g, cv2.max(b, r))), 60, cv2.CMP_GT)


def health(img):
    """How much of the green bar under the waves is left, 0 to 1. None where there is no such bar. It has a black frame."""
    h, w = img.shape[:2]
    top, left = int(0.08 * h), int(0.25 * w)
    n, _, stats, _ = cv2.connectedComponentsWithStats(_green(img[top:int(0.27 * h), left:w - left]), connectivity=4)
    for x, y, bw, bh, area in stats[1:].tolist():
        x, y = x + left, y + top
        full = w - 2 * x                               # it is in the middle, and what is lost goes on the right
        if (0.022 * h < bh < 0.06 * h and area > 0.5 * bw * bh and 11 * bh < full < 20 * bh
                and (img[y:y + bh, x - 4:x - 1].max(axis=2) < 70).mean() > 0.7):
            return min(1.0, bw / (full - bh / 5))
    return None


def enemies(img):
    """(x, y, wide) of the enemies in the picture, as fractions: where their feet are, and how wide the bar over their head is,
    which tells how far away they are. It is green in a dark frame, with a white number in the middle, and shows through walls.
    Units have none."""
    h, w = img.shape[:2]
    dark = lambda y0, y1, x, bw: (img[y0:y1, x:x + bw].max(axis=2) < 70).any(axis=0).mean() > 0.7
    top = int(0.1 * h)
    n, _, stats, _ = cv2.connectedComponentsWithStats(_green(img[top:int(0.9 * h)]), connectivity=4)
    parts = []
    for x, y, bw, bh, area in stats[1:].tolist():
        y += top
        if (2 <= bh <= h / 45 and max(5, 2.2 * bh) <= bw <= 16 * bh and area > 0.75 * bw * bh
                and dark(y - 2, y, x, bw) and dark(y + bh, y + bh + 2, x, bw)):
            parts.append((x, y, bw, bh))
    bars = []
    for x, y, bw, bh in sorted(parts):
        if bars and abs(bars[-1][1] - y) <= 1 and abs(bars[-1][3] - bh) <= 1 and x - bars[-1][0] - bars[-1][2] < 5 * bh:
            bars[-1] = bars[-1][0], y, x + bw - bars[-1][0], bh            # the number was between them
        else:
            bars.append((x, y, bw, bh))
    out = []
    for x, y, bw, bh in bars:
        wide = bw if 11 * bh <= bw <= 16 * bh else 13.5 * bh               # some health is missing, and that on the right
        number = img[y:y + bh, x + round(wide / 4):x + round(3 * wide / 4)]
        least, most = number.min(axis=2), number.max(axis=2)
        if ((least > 110) & (most - least < 50)).any():
            out.append(((x + wide / 2) / w, (y + 1.25 * wide) / h, wide / w))
    return out


class PathHeat:
    """Where things move while the camera stands still: the enemies' path (and attack effects,
    which sit next to it anyway). Spots near the most heat are where units do the most."""

    # what moves there is never an enemy: the top line, wave and base and money, the hotbar, the speed button, and you
    OTHERS = ((0, 0, 1, 0.08), (0.29, 0, 0.71, 0.2), (0.42, 0.2, 0.58, 0.26), (0.29, 0.8, 0.71, 1), (0, 0.73, 0.07, 1),
              (0.45, 0.42, 0.55, 0.72))

    def __init__(self):
        self.prev, self.heat = None, None

    def add(self, img):
        small = cv2.cvtColor(cv2.resize(img, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        small = small.astype(np.float32)
        before, self.prev = self.prev, small
        if before is None:
            return
        moved = np.abs(small - before) > 18
        if moved.mean() > 0.12:            # the camera moved, or it snows: a median leaves nothing of the flakes
            moved = np.abs(cv2.medianBlur(small, 5) - cv2.medianBlur(before, 5)) > 18
            if moved.mean() > 0.07:        # the camera: this pair says nothing
                return
        moved = moved.astype(np.float32)
        for x0, y0, x1, y1 in self.OTHERS:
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
