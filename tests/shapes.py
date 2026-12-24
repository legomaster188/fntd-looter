"""The game's screens in windows of other shapes. There are only pictures of 1280x720 windows, so these are put together
again the way Roblox lays them out: boxes stretch with the window, a text keeps its proportions and is as big as its box
allows, outlines are 3 pixels thick at any size. The places of the YES button are known from windows of five sizes."""
import functools
import json
import math
from pathlib import Path

import cv2
import numpy as np

from looter.vision import DIGITS, DOLLAR

SCREENS = Path(__file__).parent / "screens"
BOXES = Path(__file__).parent / "boxes"                 # Roblox's own error messages, as they were on a screen
W, H = 1280, 720
YES = (470, 585, 618, 625)                      # its outline: x0, y0, x1, y1
LOBBY = (662, 585, 810, 625)

# what windows people really have: Roblox's normal window, maximized on small and big screens, half of a screen, ...
WINDOWS = [(816, 638), (800, 599), (784, 561), (1024, 768), (1000, 700), (1280, 720), (1280, 984), (1366, 705), (1366, 768),
           (1536, 793), (1600, 837), (1920, 1017), (1920, 1080), (960, 1017), (683, 705), (2560, 1377), (2560, 1440),
           (3440, 1377), (3440, 1440), (3840, 2097)]


def _bigger(im, s):
    return cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)


def _put(out, piece, cx, cy):
    """Pastes a piece with its middle at a place given as fractions."""
    h, w = out.shape[:2]
    ph, pw = piece.shape[:2]
    x, y = int(round(cx * w - pw / 2)), int(round(cy * h - ph / 2))
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w, x + pw), min(h, y + ph)
    out[y0:y1, x0:x1] = piece[y0 - y:y1 - y, x0 - x:x1 - x]


def _text(out, src, box, size):
    """Copies a text over at `size` times its size, to the same fractions of the window."""
    x0, y0, x1, y1 = box
    _put(out, _bigger(src[y0:y1, x0:x1], size), (x0 + x1) / 2 / W, (y0 + y1) / 2 / H)


def _outlined(out, box, color, thick=3):
    h, w = out.shape[:2]
    x0, y0, x1, y1 = (int(round(v)) for v in (box[0] / W * w, box[1] / H * h, box[2] / W * w, box[3] / H * h))
    out[y0:y1, x0:x1] = color
    out[y0 + thick:y1 - thick, x0 + thick:x1 - thick] = 0


def _icons(out, src, size):
    """Speed and settings: round in every window, and as big as its width allows."""
    for y in (575, 666):
        _put(out, _bigger(src[y - 33:y + 33, 12:80], size), 46 / W, y / H)


def _sizes(w, h, how):
    """How big a text may turn out: held back by the window's width, or by its height."""
    sx, sy = w / W, h / H
    return {"width": min(sx, 1.6 * sy), "height": min(sy, 1.6 * sx)}[how]


def buttons(img, pressed):
    """YES and Back To Lobby on an end screen, both as bright as they are. The pictures show them after YES was pressed: it
    is lit up and the other one is half as bright. pressed: False before that, None on Endless, where both stay dim."""
    h, w = img.shape[:2]
    out, light = img.copy(), {True: (1, 1), False: (0.5, 2), None: (0.5, 1)}[pressed]
    for (x0, y0, x1, y1), much in zip((YES, LOBBY), light):
        box = out[round((y0 - 6) / H * h):round((y1 + 6) / H * h), round((x0 - 6) / W * w):round((x1 + 6) / W * w)]
        box[:] = np.clip(box * float(much), 0, 255)
    return out


def end(w, h, how="height", won=False, shown=("title", "again", "yes"), pressed=True, foreign=False, at=169 / H):
    """The end screen in a w x h window. `how`: what holds the size of its texts back. foreign: the title is in another language.
    at: how far down that is, as a part of the height."""
    src = cv2.imread(str(SCREENS / "end_lost_1.jpg"))
    s, sx, sy = _sizes(w, h, how), w / W, h / H
    bare = src.copy()
    for x0, y0, x1, y1 in ((430, 140, 850, 236), (525, 500, 752, 535), (465, 580, 815, 630), (548, 650, 732, 672), (5, 540, 85, 702)):
        bare[y0:y1, x0:x1] = np.median(bare[y0:y1, x0:x1].reshape(-1, 3), axis=0)
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    _icons(out, src, sx)
    if "title" in shown:
        title = src[143:195, 432:848].copy()
        if won:                                                     # the same letters in another order and colour
            title = np.hstack([title[:, 200:], title[:, :200]])[:, :, [2, 2, 0]]
        if foreign:                                                 # letters that stand on their heads, and fewer of them
            title = title[::-1, 60:330].copy()
        _put(out, _bigger(title, s), 0.5, at)
        _text(out, src, (600, 214, 690, 234), s)
    if "again" in shown:
        _text(out, src, (527, 505, 750, 533), s)
    if "yes" in shown:
        _outlined(out, YES, (0, 250, 0))
        _text(out, src, (521, 595, 568, 616), min(sy, sx * 117 / 44))           # its own box holds it back: 117 x 25
        _outlined(out, LOBBY, (20, 20, 120))
        _text(out, src, (677, 598, 794, 613), min(sx, sy * 25 / 15))
    _text(out, src, (550, 652, 730, 670), s)
    return buttons(out, pressed) if "yes" in shown else out


def page(w, h):
    """The page of the night picker keeps its shape. Where its middle is in a w x h window, and how big it is compared with
    the one in a 1280x720 window: that is known from there and from a window as wide as those of 21:9 screens."""
    size = min(w / 1280, h * 0.755 / 462)
    return 0.5 * w, 0.638 * h - 0.213 * 462 * size, size


def choose(w, h, how=None):
    """The first page of the night picker."""
    x, y, size = page(w, h)
    out, src = np.zeros((h, w, 3), np.uint8), _bigger(cv2.imread(str(SCREENS / "choose_1.jpg"))[125:597, 150:1130], size)
    _put(out, src, x / w, y / h)
    return out


def votes(w, h, how="height", src=None):
    """What everyone picked, before the night starts."""
    src = cv2.imread(str(SCREENS / "votes_1.jpg")) if src is None else src
    texts = [(412, 96, 866, 134), (404, 658, 876, 682), (540, 256, 732, 292), (620, 334, 662, 388), (560, 428, 720, 458), (584, 476, 694, 510)]
    bare = src.copy()
    for x0, y0, x1, y1 in texts:
        bare[y0:y1, x0:x1] = src[y0, x0]
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    for text in texts:
        _text(out, src, text, _sizes(w, h, how))
    return out


def match(img, w, h, counter, money=None):
    """A picture of a match, or any other. `counter` and `money`: where the waves and the money stand in it. In a real
    800x599 window the first are as high as the window allows, the second is in between."""
    bare = img.copy()
    bare[540:702, 5:85] = np.median(img[540:702, 5:85].reshape(-1, 3), axis=0)
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    _icons(out, img, w / W)
    for place, size in ((counter, _sizes(w, h, "height")), (money, (w / W + h / H) / 2)):
        if place:
            ys, xs = place
            _text(out, img, (xs.start, ys.start, xs.stop, ys.stop), size)
    return out


def _places(text):
    """Where the letters of a wave counter are in a 1280x720 window, with their black edge: (letter, x) for each."""
    left = math.ceil(W / 2 - len(text) * 18.55 / 2) - 3
    return [(c, left + round(i * 18.55)) for i, c in enumerate(text) if c != " "]


@functools.cache
def _letters():
    """{letter: (what it looks like, where it and its edge are)}, from the saved frames."""
    frames, out = SCREENS.parent / "frames", {}
    for name, answer in json.loads((frames / "waves.json").read_text(encoding="utf-8")).items():
        img = cv2.imread(str(frames / f"match_{name}.png"))
        for c, x in _places("Wave " + answer) if img.shape[1] == W else ():
            part = img[75:102, x:x + 24]
            _, parts, stats, _ = cv2.connectedComponentsWithStats(cv2.inRange(part, (150,) * 3, (255,) * 3), connectivity=8)
            own = (parts == 1 + stats[1:, 4].argmax()).astype(np.uint8)
            out[c] = part, cv2.dilate(own, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) > 0
    return out


def counter(img, waves, word="Wave"):
    """Writes a wave counter, like "167/∞", on a 1280x720 picture. word: what stands before it, in letters of "Wave"."""
    for c, x in _places(f"{word} {waves}"):
        letter, where = _letters()[c]
        img[75:102, x:x + 24][where] = letter[where]
    return img


def error(img, number=278, size=1.0):
    """Roblox's own box when something went wrong: 400 x 250 pixels in the middle of a window of any size, over a darker
    game. Three of them are real: 278 and 529 have a white button to go on with, 267 has only an OK."""
    known = BOXES / f"error_{number}.png"
    box = cv2.imread(str(known)) if known.exists() else None
    if box is None:                                                 # another number, written over a real one
        box, digits = cv2.imread(str(BOXES / "error_529.png")), cv2.imread(str(BOXES.parent.parent / "assets" / "error_digits.png"))
        box[136:149, 229:254] = np.median(box[60:90, 30:370].reshape(-1, 3), axis=0)
        for k, d in enumerate(map(int, str(number))):
            place = box[136:149, 229 + round(8.26 * k):239 + round(8.26 * k)]
            place[:] = np.maximum(place, digits[:13, 10 * d:10 * d + 10])
    out = (img * 0.5).astype(np.uint8)
    _put(out, _bigger(box, size), 0.5, 0.5)
    return out


def purchase(img, size=1.0, old=False):
    """Roblox's question whether you want to buy something. It has no X, and its white button buys it. old: in the colour of
    the errors, and not in that of the pop-ups."""
    box = cv2.imread(str(BOXES / "error_529.png"))
    for y0, y1, text in ((12, 40, "Buy Item"), (90, 156, "Would you like to buy this for 199 Robux?")):
        box[y0:y1, 25:375] = np.median(box[60:90, 30:370].reshape(-1, 3), axis=0)
        cv2.putText(box, text, (45, y1 - 12), 0, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
    if not old:
        box = np.where(box > 200, box, np.maximum(box.astype(int) - (13, 18, 19), 0)).astype(np.uint8)
    out = (img * 0.5).astype(np.uint8)
    _put(out, _bigger(box, size), 0.5, 0.5)
    return out


def _cross():
    """The X of the real Join Event pop-up, and how much of each pixel it covers."""
    part = cv2.imread(str(SCREENS / "match_popup_over_end.jpg"))[186:220, 464:500].min(axis=2)
    return np.clip((part.astype(np.float32) - 50) / 180, 0, 1)[..., None]


def dialog(img, width=480, height=280, size=1.0, x=True, behind=0.25):
    """Roblox's newer boxes, drawn after their published layout: 320, 480 or 640 pixels wide, nearly black, with a thin line
    around them and the X on the right. behind: how bright the game still is."""
    box = np.full((height, width, 3), (31, 26, 25), np.uint8)
    cv2.rectangle(box, (0, 0), (width - 1, height - 1), (58, 54, 53), 1)
    if x:
        part = box[17:51, width - 52:width - 16]
        part[:] = part + _cross() * (np.array((248, 247, 247)) - part)
    cv2.putText(box, "Join Community", (24, 44), 0, 0.7, (248, 247, 247), 1, cv2.LINE_AA)
    cv2.putText(box, "You will be a member of this group", (24, 96), 0, 0.42, (200, 195, 190), 1, cv2.LINE_AA)
    for x0, colour in ((24, (60, 52, 50)), (width // 2 + 6, (255, 95, 51))):
        cv2.rectangle(box, (x0, height - 60), (x0 + width // 2 - 30, height - 24), colour, -1)
    out = (img * behind).astype(np.uint8)
    _put(out, _bigger(box, size), 0.5, 0.5)
    return out


def prompt(img, title="Join Community", height=300, size=1.0, x="left"):
    """Another one of Roblox's pop-ups: made like Join Event, but with something else in it. x: on which side its X is, or
    "none". The title is in the middle, or on the left if there is no X."""
    box = np.full((height, 400, 3), (48, 41, 39), np.uint8)
    box[:50] = cv2.imread(str(SCREENS / "match_popup_over_end.jpg"))[178:228, 440:840]
    box[8:42, 140:260] = (48, 41, 39)
    if x != "left":
        cross = box[8:42, 24:60].copy()
        box[8:42, 24:60] = (48, 41, 39)
        if x == "right":
            box[8:42, 340:376] = cross
    cv2.putText(box, title, (130 if x == "left" else 24, 32), 0, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.rectangle(box, (24, 70), (120, 160), (200, 160, 40), -1)
    cv2.rectangle(box, (24, height - 56), (376, height - 20), (255, 95, 51), -1)
    out = img.copy()
    _put(out, _bigger(box, size), 0.5, 0.5)
    return out


def popup(img, size=1.0):
    """Roblox's own Join Event pop-up on top of a picture: 400 x 426 pixels in a window of any size, in the middle of what is
    below Roblox's own buttons."""
    out, h = img.copy(), img.shape[0]
    piece = _bigger(cv2.imread(str(SCREENS / "match_popup_over_end.jpg"))[176:602, 438:842], size)
    _put(out, piece, 0.5, max((h + 58) / 2, piece.shape[0] / 2) / h)
    return out


# ---- the card of a unit at the side of the screen: the game's settings can put it there. Seen in one window of 958 x 599
DOTS = {"M": (198, 238, 254, 254, 214, 198, 198, 0), "A": (56, 108, 198, 198, 254, 198, 198, 0), "X": (198, 238, 124, 56, 124, 238, 198, 0),
        "F": (254, 192, 192, 252, 192, 192, 192, 0), "I": (126, 24, 24, 24, 24, 24, 126, 0), "R": (252, 198, 198, 206, 248, 220, 206, 0),
        "S": (120, 204, 192, 124, 6, 198, 124, 0), "T": (126, 24, 24, 24, 24, 24, 24, 0), "E": (254, 192, 192, 252, 192, 192, 254, 0),
        "L": (96, 96, 96, 96, 96, 96, 126, 0), ":": (0, 24, 24, 0, 24, 24, 0, 0), " ": (0,) * 8, "$": DOLLAR, **{str(n): rows for n, rows in DIGITS.items()}}


def _written(line, size):
    """A line in the game's letters, 0 to 1. Every one of them is as wide as it is high."""
    dots = np.array([[DOTS[c][y] >> (7 - x) & 1 for c in line for x in range(8)] for y in range(8)], np.float32)
    big = cv2.resize(dots, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    return cv2.resize(big, (round(size * len(line)), round(size)), interpolation=cv2.INTER_AREA)


def side_card(w, h, price="$ 2200", left=False):
    """That card in a window of w x h: (its picture, where that begins, where the middle of its Sell button is). What is written on a
    button is as large as it can be there, in two lines if that makes it larger."""
    wide, high = round(0.2505 * w), round(0.526 * h)
    out = np.full((high, wide, 3), 14, np.uint8)
    cv2.rectangle(out, (wide // 11, high // 10), (wide - wide // 11, round(0.73 * high)), (250, 250, 250), 3)
    bw, bh, top = round(0.275 * wide), round(0.171 * high), round(0.771 * high)
    for x, text, colour in ((0.054, price, (16, 250, 16)), (0.3625, "FIRST", (250, 184, 22)), (0.671, "SELL: $ 1700", (14, 10, 240))):
        x = round(x * wide)
        cv2.rectangle(out, (x + 1, top + 1), (x + bw - 3, top + bh - 3), colour, 4)
        ways = [[text]] + ([text.rsplit(" ", 1)] if " " in text else [])
        fits = lambda lines: min(0.79 * bw / max(map(len, lines)), 0.55 * bh / 1.45 / len(lines))  # noqa: E731
        lines = max(ways, key=fits)
        size = fits(lines)
        for i, line in enumerate(lines):
            letters = _written(line, size)
            x0 = x + round(bw / 2 - letters.shape[1] / 2)
            y0 = top + round(bh / 2 + (i - len(lines) / 2 + 0.5) * 1.45 * size - size / 2)
            part = out[y0:y0 + letters.shape[0], x0:x0 + letters.shape[1]]
            part[:] = np.maximum(part, (letters[..., None] * colour).astype(np.uint8))
    x0, y0 = (round(0.008 * w) if left else w - wide - round(0.008 * w)), round(0.275 * h)
    return out, (x0, y0), (x0 + round(0.671 * wide) + bw // 2, y0 + top + bh // 2)
