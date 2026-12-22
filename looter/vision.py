"""What the macro sees: the money on the HUD, the game's buttons and screens, and whether a
placement preview is green or red. Everything works on a BGR frame of the window's client
area at any size; positions come back in that frame's pixels.

The game's UI scales with the window: at 1280x720 it is 1.0, at 800x600 about 0.62, so
everything is searched at a few scales round min(w/1280, h/720)."""
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ASSETS = Path(__file__).resolve().parent.parent / "assets"
REF_W, REF_H = 1280, 720
GLYPH = (12, 16)            # (w, h) a glyph is compared at


def ui_scale(img) -> float:
    h, w = img.shape[:2]
    return min(w / REF_W, h / REF_H)


# ---------------------------------------------------------------- money ($239,223 under the base bar)

def green_text(img):
    """Mask of the HUD's bright green pixel font (money, unit prices)."""
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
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

    def find_line(self, img, region=(0.25, 0.0, 0.75, 0.40)):
        """(mask, boxes, offset) of the money line: the green line that starts with '$'."""
        h, w = img.shape[:2]
        x0, y0, x1, y1 = int(region[0] * w), int(region[1] * h), int(region[2] * w), int(region[3] * h)
        crop = img[y0:y1, x0:x1]
        mask = green_text(crop)
        s = ui_scale(img)
        best = None
        for ln in _lines(_glyph_boxes(mask, s)):
            if len(ln) < 2:
                continue
            c, _ = self.classify(mask, ln[0])
            if c != "$":
                continue
            if best is None or len(ln) > len(best):
                best = ln
        return mask, best, (x0, y0)

    def read(self, img):
        """The money on screen, or None when it can't be read."""
        mask, line, _ = self.find_line(img)
        if not line:
            return None
        digits = ""
        for box in line[1:]:
            c, d = self.classify(mask, box)
            if d > 0.35:
                return None
            if c.isdigit():
                digits += c
        return int(digits) if digits else None


# ---------------------------------------------------------------- buttons and screens

@dataclass
class Hit:
    x: int
    y: int
    w: int
    h: int
    score: float

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


class Templates:
    """assets/templates/<name>.png cut from 1280x720 frames, plus where on screen each one lives
    (assets/templates.json: region as fractions of the window, threshold)."""

    def __init__(self, folder=ASSETS / "templates"):
        self.folder = Path(folder)
        meta = self.folder.parent / "templates.json"
        self.meta = json.loads(meta.read_text()) if meta.exists() else {}
        self.cache = {}

    def _tpl(self, name):
        if name not in self.cache:
            im = cv2.imread(str(self.folder / f"{name}.png"))
            self.cache[name] = None if im is None else cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        return self.cache[name]

    def find(self, img, name, threshold=None, region=None):
        """Best match of template `name` in its region, or None below the threshold."""
        tpl = self._tpl(name)
        if tpl is None:
            return None
        m = self.meta.get(name, {})
        region = region or m.get("region", (0, 0, 1, 1))
        threshold = threshold or m.get("threshold", 0.8)
        h, w = img.shape[:2]
        x0, y0 = int(region[0] * w), int(region[1] * h)
        x1, y1 = int(region[2] * w), int(region[3] * h)
        gray = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        base = ui_scale(img)
        best = None
        for f in (1.0, 0.92, 1.08, 0.85, 1.16, 0.78, 1.25):
            s = base * f
            tw, th = max(4, int(tpl.shape[1] * s)), max(4, int(tpl.shape[0] * s))
            if tw >= gray.shape[1] or th >= gray.shape[0]:
                continue
            t = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
            res = cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if best is None or score > best.score:
                best = Hit(x0 + loc[0], y0 + loc[1], tw, th, float(score))
            if score >= 0.95:
                break
        return best if best and best.score >= threshold else None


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


# ---------------------------------------------------------------- the enemy path, learned from motion

class PathHeat:
    """Where things move while the camera stands still: the enemies' path (and attack effects,
    which sit next to it anyway). Spots near the most heat are where units do the most."""

    def __init__(self):
        self.prev, self.heat = None, None

    def add(self, img):
        small = cv2.cvtColor(cv2.resize(img, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        small = small.astype(np.float32)
        if self.prev is not None:
            moved = (np.abs(small - self.prev) > 18).astype(np.float32)
            if moved.mean() > 0.12:        # the camera moved: this pair says nothing
                self.prev = small
                return
            self.heat = moved if self.heat is None else self.heat + moved
        self.prev = small

    def score(self, fx, fy, radius=0.12):
        """Heat within `radius` (fraction of the width) of a spot given as fractions."""
        if self.heat is None:
            return 0.0
        h, w = self.heat.shape
        cx, cy, r = int(fx * w), int(fy * h), max(2, int(radius * w))
        y0, y1, x0, x1 = max(0, cy - r), min(h, cy + r), max(0, cx - r), min(w, cx + r)
        return float(self.heat[y0:y1, x0:x1].sum())
