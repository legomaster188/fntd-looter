"""The game's screens in windows of other shapes. There are only pictures of 1280x720 windows, so these are put together
again the way Roblox lays them out: boxes stretch with the window, a text keeps its proportions and is as big as its box
allows, outlines are 3 pixels thick at any size. The places of the YES button are known from windows of five sizes."""
import functools
import json
import math
from pathlib import Path

import cv2
import numpy as np

from looter import vision
from looter.vision import DIGITS, DOLLAR

SCREENS = Path(__file__).parent / "screens"
BOXES = Path(__file__).parent / "boxes"                 # Roblox's own error messages, as they were on a screen
W, H = 1280, 720
YES = (470, 585, 618, 625)                      # its outline: x0, y0, x1, y1
LOBBY = (662, 585, 810, 625)

# what windows people really have: Roblox's normal window, maximized on small and big screens, half of a screen, ...
WINDOWS = [(816, 638), (800, 599), (784, 561), (1024, 768), (1000, 700), (1280, 720), (1280, 984), (1366, 705), (1366, 768), (858, 1000), (1080, 1857),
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


def brighter(img, light):
    """What Windows gives as the picture of a window on a screen in HDR mode: all light in it is so many times as strong. Measured on a
    tester's, with 3.8 times as much. What gets too strong for a picture is white."""
    much = np.arange(256) / 255
    much = np.where(much <= 0.04045, much / 12.92, ((much + 0.055) / 1.055) ** 2.4) * light
    much = np.where(much <= 0.0031308, much * 12.92, 1.055 * np.minimum(much, 1) ** (1 / 2.4) - 0.055)
    return cv2.LUT(img, np.round(255 * much).astype(np.uint8))


def dot(img, size=1.0, off=(0, 0)):
    """The small white dot at which the game aims when a controller is connected. size: how much bigger Windows shows all things."""
    out, (h, w) = img.copy(), img.shape[:2]
    at = [round(16 * v) for v in (0.5 * w - 0.5 + off[0], 0.38 * h - 0.5 + off[1])]
    for much, colour in ((8.6, (8, 8, 8)), (6.9, (222, 222, 222))):
        cv2.circle(out, at, round(16 * much * size), colour, -1, cv2.LINE_AA, 4)
    return out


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


# The buttons of the end screen and how far to the right their middles are: since January 2, 2027, on Christmas Endless ("two"), and in the first
# hours of that day's update after a night that was won ("next") or lost ("again"). Green ones for all answers but the way to the lobby.
ENDS = {"different": {"again": 0.3443, "different": 0.5, "lobby": 0.6557}, "two": {"again": 0.425, "lobby": 0.575},
        "next": {"next": 0.3684, "again": 0.5, "lobby": 0.6316}, "again": {"again": 0.425, "lobby": 0.575}}


def layout_of(won=True, two=False, morning=False):
    """Which of these an end screen has."""
    return ("next" if won else "again") if morning else "two" if two else "different"


def ended(w, h, won=True, shown=None, votes=None, two=False, morning=False, foreign=False):
    """The end screen since January 2, 2027: a button for each answer and no question, all of them lit up. Beside Play Again is one that leads to
    another night. shown: what of it isn't covered. votes: how many of the players have chosen Play Again, like "1/4". That stands above it unless you
    are alone. two: as on Christmas Endless. morning: as it was in the first hours. foreign: other words on the buttons, as in another language."""
    which = layout_of(won, two, morning)
    src = cv2.imread(str(SCREENS / {"next": "end_won_next.jpg", "again": "end_lost_again.jpg"}.get(which, "end_lost_different.jpg")))
    titled = cv2.imread(str(SCREENS / ("end_won_next.jpg" if won else "end_lost_again.jpg")))
    (high, wide), sx, sy = src.shape[:2], w / W, h / src.shape[0]
    bw, bh, y, words_at = (0.1156, 0.0556, 0.8366, 0.8366) if morning else (0.1391, 0.071 * (1 - 58 / h), (58 + 0.827 * (h - 58)) / h, 0.8417)
    out = np.full((h, w, 3), 24, np.uint8)
    cv2.rectangle(out, (round(0.345 * w), round(0.34 * h)), (round(0.655 * w), round(0.675 * h)), (30, 30, 30), -1)
    if shown is None or "title" in shown:
        at = 0.161 if won else 0.214                                                # higher up when the time it took stands below
        part = titled[round((at - 0.04) * titled.shape[0]):round((at + 0.04) * titled.shape[0]), round(0.36 * wide):round(0.64 * wide)]
        _put(out, _bigger(part, min(sx, h / titled.shape[0])), 0.5, at)
    for name, x in ENDS[which].items():
        if shown is None or name in shown:
            _outlined(out, [(x - bw / 2) * W, (y - bh / 2) * H, (x + bw / 2) * W, (y + bh / 2) * H], (35, 31, 238) if name == "lobby" else (19, 250, 20))
            at = ENDS["different" if which == "two" else which][name]
            words = src[round((words_at - 0.0153) * high):round((words_at + 0.0153) * high), round((at - 0.43 * bw) * wide):round((at + 0.43 * bw) * wide)]
            _put(out, _bigger(words[::-1, ::-1] if foreign else words, min(sx, sy)), x, y)
        if votes and name in ("next", "again", "different"):
            text = np.hstack([[[(DOTS | WAVE)[c][row] >> (7 - i) & 1 for i in range(8)] for row in range(8)] for c in (votes if name == "again" else "0" + votes[1:])])
            lines = cv2.resize(text.astype(np.float32), None, fx=sx, fy=sx, interpolation=cv2.INTER_AREA if sx < 1 else cv2.INTER_LINEAR)
            _put(out, np.round(24 + lines[..., None] * (np.array([12, 224, 12]) - 24)).astype(np.uint8), x, y - bh / 2 - 0.0228)
    return out


def page(w, h):
    """The page of the night picker keeps its shape. Where its middle is in a w x h window, and how big it is compared with
    the one in a 1280x720 window. In real ones from 1916x547 to 858x1000 it was in the middle of the window."""
    return 0.5 * w, 0.5 * h, min(w / 1280, h * 0.755 / 462)


def choose(w, h, how=None):
    """The first page of the night picker."""
    x, y, size = page(w, h)
    out, src = np.zeros((h, w, 3), np.uint8), _bigger(cv2.imread(str(SCREENS / "choose_1.jpg"))[125:597, 150:1130], size)
    _put(out, src, x / w, y / h)
    return out


def votes(w, h, how="height", src=None):
    """What everyone picked, before the night starts. The box with the number of the game stays a square, as in a real window of 1658x1001."""
    src = cv2.imread(str(SCREENS / "votes_1.jpg")) if src is None else src
    texts = [(412, 96, 866, 134), (404, 658, 876, 682), (540, 256, 732, 292), (540, 428, 740, 458), (490, 474, 790, 512)]
    game, bare = (597, 317, 683, 402), src.copy()
    for x0, y0, x1, y1 in (*texts, game):
        bare[y0 - 1:y1 + 1, x0 - 1:x1 + 1] = src[y0 - 2, x0 - 2]
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    for text in (*texts, game):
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


def _bold(c, size):
    """A letter of the wave counter, 0 to 1, with room for one more dot on every side. The game has them bolder there."""
    dots = np.array([[(DOTS | WAVE)[c][y] >> (7 - x) & 1 for x in range(8)] for y in range(8)], np.uint8)
    big = cv2.dilate(np.kron(np.pad(dots, 1), np.ones((16, 16), np.uint8)), np.ones((8, 8), np.uint8))
    return cv2.resize(big.astype(np.float32), None, fx=size / 128, fy=size / 128, interpolation=cv2.INTER_AREA)


def window(w, h, text, behind, scale=1.0, hidden=None):
    """The top of a match in a w x h window, with that wave counter in front of a colour, or of a picture of the same width.
    Only the letters get larger with the window. The room above them always has 58 pixels, and their black edge 2.5: that was
    measured in windows 599, 697, 720, 1009, 1080 and 1440 high. scale: how much bigger Windows shows everything, in 991 it
    was 1.25. hidden: the first and the last letter that have something plain in front of them."""
    out, bar = np.zeros((h, w, 3), np.uint8), 58 * scale
    top = out[:h // 4]
    top[:] = behind if np.ndim(behind) == 1 else behind[:h // 4]
    size, white = min(0.0277 * (h - bar), 0.0232 * w), np.zeros(top.shape[:2], np.float32)
    for i, c in enumerate(text):
        letter = _bold(c, size) if c != " " else np.zeros((1, 1), np.float32)
        x, y = round(w / 2 + (i - len(text) / 2 - 1 / 8) * size), round(bar + 0.0428 * (h - bar) - 0.58 * size)
        place = white[y:y + letter.shape[0], x:x + letter.shape[1]]
        place[:] = np.maximum(place, letter)
    black = np.clip(2.5 * scale + 1 - cv2.distanceTransform((white < 0.5).astype(np.uint8), cv2.DIST_L2, 5), 0, 1)
    top[:] = top * (1 - np.maximum(black, white))[..., None] + 255 * white[..., None]
    if hidden:
        begins, ends = (max(0, round(w / 2 + (i - len(text) / 2) * size)) for i in (hidden[0], hidden[1] + 1))
        top[:, begins:ends] = 25, 25, 25
    return out


def _last_line(box, text, down=0):
    """Writes the last line on one of Roblox's boxes, in the middle, with its own brackets, colons and digits. Of the letters it
    only counts that there are some, so the ones that OpenCV doesn't have are a few strokes."""
    real, digits = (cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                    for path in (BOXES / "error_529.png", BOXES.parent.parent / "assets" / "error_digits.png"))
    signs = {"(": (142, 148, 5.0), ")": (253, 259, 5.0), ":": (221, 226, 4.1), "：": (221, 226, 14), " ": (60, 63, 3.3)}
    wide = [8.26 if c.isdigit() else signs[c][2] if c in signs else cv2.getTextSize(c, 0, 0.42, 1)[0][0] if c.isascii() else 14
            for c in text]
    box = box[down:]
    box[134:154, 25:375] = plain = np.median(box[60 - down:76 - down, 30:370].reshape(-1, 3), axis=0)
    for i, c in enumerate(text):
        x = 200 - sum(wide) / 2 + sum(wide[:i])
        left, quarter = int(x), int(x % 1 * 4)
        line = np.full((20, 400), int(plain[0]), np.uint8)
        if c.isdigit():                                 # they are there a quarter of a pixel further to the right every time
            line[2:15, left - 1:left + 9] = digits[13 * quarter:13 * quarter + 13, 10 * int(c):10 * int(c) + 10]
        elif c in signs:
            begins, ends, _ = signs[c]
            line[:, left:left + ends - begins] = real[134:154, begins:ends]
        elif c.isascii():
            cv2.putText(line, c, (left, 14), 0, 0.42, 189, 1, cv2.LINE_AA)
        else:
            for x0, y0, x1, y1 in np.random.default_rng(ord(c)).integers((1, 0, 1, 0), (13, 18, 13, 18), (4, 4)).tolist():
                cv2.line(line, (left + x0, y0), (left + x1, y1), 189, 1, cv2.LINE_AA)
        box[134:154] = np.maximum(box[134:154], line[..., None])


def error(img, number=278, size=1.0, words=None, base=529):
    """Roblox's own box when something went wrong: 400 x 250 pixels in the middle of a window of any size, over a darker
    game. Three of them are real: 278 and 529 have a white button to go on with, 267 has only an OK. words: its last line in
    another language, with a # for the number, on the box with that other one."""
    known = BOXES / f"error_{number}.png"
    box = cv2.imread(str(known)) if known.exists() and not words else None
    if words:
        box = cv2.imread(str(BOXES / f"error_{base}.png"))
        _last_line(box, words.replace("#", str(number)), 20 * (base == 267))
    if box is None:                                                 # another number, written over a real one
        box, digits = cv2.imread(str(BOXES / "error_529.png")), cv2.imread(str(BOXES.parent.parent / "assets" / "error_digits.png"))
        plain, bracket, more = np.median(box[60:90, 30:370].reshape(-1, 3), axis=0), box[132:154, 254:262].copy(), len(str(number)) - 3
        box[136:149, 229:254] = box[132:154, 254:262] = plain
        box[132:154, 254 + 8 * more:262 + 8 * more] = bracket
        for k, d in enumerate(map(int, str(number))):
            place = box[136:149, 229 + round(8.26 * k):239 + round(8.26 * k)]
            place[:] = np.maximum(place, digits[:13, 10 * d:10 * d + 10])
    out = (img * 0.5).astype(np.uint8)
    _put(out, _bigger(box, size), 0.5, 0.5)
    return out


# Somebody can choose larger letters in Roblox's settings. boxes/larger_letters.png has these lines in each of those sizes, below each other. They are
# drawn with the font that Roblox takes in that box, which is a free one (Source Sans).
LARGER = 1.22, 1.44, 1.667
ERROR_LINES = {"(Error Code: 273)": 273, "(Error Code: 1026)": 1026, "(Fehlercode: 264)": 264, "(Código de error: 277)": 277, "(Code d'erreur : 529)": 529,
               "(278 :rorrE)": 278}
OTHER_LINES = ["(Gems: 1277)", "(Gems: 2771)", "(Gems: 1,277)", "(Gems: 277 Robux)", "(Gems: 199)", "Gems (277)", "(277)"]
LINES = ["to use this device.", *ERROR_LINES, *OTHER_LINES]


def larger(img, line, letters, size=1.0):
    """That box with larger letters: it is as wide as with others, and higher. line: the last one of its text."""
    box, strip = cv2.imread(str(BOXES / "error_529.png")), cv2.imread(str(BOXES / "larger_letters.png"), 0)
    high, step = len(strip) // len(LARGER) // len(LINES), round(20 * letters)
    text = np.full((step + high + 14, 400, 3), np.median(box[60:90, 30:370].reshape(-1, 3), axis=0))
    for i, one in enumerate((LINES[0], line)):
        row = (LARGER.index(letters) * len(LINES) + LINES.index(one)) * high
        covered, part = strip[row:row + high, :, None] / 255, text[7 + i * step:7 + i * step + high, 35:365]
        part[:] = part * (1 - covered) + 190 * covered
    out = (img * 0.5).astype(np.uint8)
    _put(out, _bigger(np.vstack([box[:60], text.astype(np.uint8), box[190:]]), size), 0.5, 0.5)
    return out


def purchase(img, size=1.0, old=False, last=None):
    """Roblox's question whether you want to buy something. It has no X, and its white button buys it. old: in the colour of
    the errors, and not in that of the pop-ups. last: one more line below the question."""
    box = cv2.imread(str(BOXES / "error_529.png"))
    for y0, y1, text in ((12, 40, "Buy Item"), (90, 156, "Would you like to buy this for 199 Robux?")):
        box[y0:y1, 25:375] = np.median(box[60:90, 30:370].reshape(-1, 3), axis=0)
        cv2.putText(box, text, (45, y1 - (32 if last and y0 == 90 else 12)), 0, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
    if last:
        _last_line(box, last)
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


def manager(img):
    """The same picture with the Unit Manager open: the list of all your units at the right, as it is since January 2, 2027."""
    out, (h, w) = img.copy(), img.shape[:2]
    _put(out, _bigger(cv2.imread(str(BOXES / "unit_manager.png")), min(w / 1280, h / 600)), 1078 / 1280, 356 / 672)
    return out


def people(img, rows=4, size=1.0):
    """Roblox's own list of players, open at the top right: 320 pixels wide in a window of any size, with the real head of it. What is
    behind it shines through."""
    out, w = img.copy(), img.shape[1]
    head, (left, top) = cv2.imread(str(SCREENS / "list_of_players.png")), (w - round(324 * size), round(62 * size))
    part = out[top:top + round((43 + 41 * rows) * size), left:w - round(4 * size)]
    part[:] = part * 0.3 + 11
    head = head if size == 1 else cv2.resize(head, None, fx=size, fy=size, interpolation=cv2.INTER_CUBIC)
    part[:head.shape[0], :head.shape[1]] = np.maximum(part[:head.shape[0], :head.shape[1]], np.where(head > 60, head, 0))
    for i in range(rows):
        cv2.putText(out, f"Somebody_{i + 1}", (left + round(56 * size), top + round((64 + 41 * i) * size)), 0, 0.5 * size, (235,) * 3, 1, cv2.LINE_AA)
    return out


# ---- the card of a unit at the side of the screen: the game's settings can put it there. Seen in one window of 958 x 599
DOTS = {"M": (198, 238, 254, 254, 214, 198, 198, 0), "A": (56, 108, 198, 198, 254, 198, 198, 0), "X": (198, 238, 124, 56, 124, 238, 198, 0),
        "F": (254, 192, 192, 252, 192, 192, 192, 0), "I": (126, 24, 24, 24, 24, 24, 126, 0), "R": (252, 198, 198, 206, 248, 220, 206, 0),
        "S": (120, 204, 192, 124, 6, 198, 124, 0), "T": (126, 24, 24, 24, 24, 24, 24, 0), "E": (254, 192, 192, 252, 192, 192, 254, 0),
        "L": (96, 96, 96, 96, 96, 96, 126, 0), ":": (0, 24, 24, 0, 24, 24, 0, 0), " ": (0,) * 8, "$": DOLLAR, **{str(n): rows for n, rows in DIGITS.items()}}


WAVE = {"W": (198, 198, 214, 254, 254, 238, 198, 0), "a": (0, 0, 124, 6, 126, 198, 126, 0), "v": (0, 0, 102, 102, 102, 60, 24, 0),
        "e": (0, 0, 124, 198, 254, 192, 124, 0), "/": (2, 4, 8, 16, 32, 64, 128, 0), "∞": (0, 0, 108, 146, 146, 108, 0, 0)}


HIGHER = 16, 126, 208, 208, 124, 22, 22, 252, 16, 16         # the $ on a card: nearly half as high again as the digits


def _written(line, size):
    """A line in the game's letters, 0 to 1. Every one of them is as wide as it is high, only a space is narrower. Above and below
    there is room for the ends of the $."""
    rows = {c: HIGHER if c == "$" else (0, *DOTS[c], 0) for c in line}
    dots = np.array([[rows[c][y] >> (7 - x) & 1 for c in line for x in range(6 if c == " " else 8)] for y in range(10)], np.float32)
    big = cv2.resize(dots, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    return cv2.resize(big, (round(size * dots.shape[1] / 8), round(size * 10 / 8)), interpolation=cv2.INTER_AREA)


def side_card(w, h, price="$ 2200", left=False, many=None):
    """That card in a window of w x h: (its picture, where that begins, where the middle of its Sell button is). What is written on a
    button is as large as it can be there, in two lines if that makes it larger, or the price in as many as `many` says."""
    wide, high = round(0.2505 * w), round(0.526 * h)
    out = np.full((high, wide, 3), 14, np.uint8)
    cv2.rectangle(out, (wide // 11, high // 10), (wide - wide // 11, round(0.73 * high)), (250, 250, 250), 3)
    bw, bh, top = round(0.275 * wide), round(0.171 * high), round(0.771 * high)
    for x, text, colour in ((0.054, price, (16, 250, 16)), (0.3625, "FIRST", (250, 184, 22)), (0.671, "SELL: $ 1700", (14, 10, 240))):
        x = round(x * wide)
        cv2.rectangle(out, (x + 1, top + 1), (x + bw - 3, top + bh - 3), colour, 4)
        ways = [[text]] + ([text.rsplit(" ", 1)] if " " in text else [])
        fits = lambda lines: min(0.79 * bw / max(map(len, lines)), 0.55 * bh / 1.45 / len(lines))  # noqa: E731
        lines = max(ways, key=fits) if x > 0.1 * wide or not many or len(ways) < many else ways[many - 1]
        size = fits(lines)
        for i, line in enumerate(lines):
            letters = _written(line, size)
            x0 = x + round(bw / 2 - letters.shape[1] / 2)
            y0 = top + round(bh / 2 + (i - len(lines) / 2 + 0.5) * 1.45 * size - size * 5 / 8)
            part = out[y0:y0 + letters.shape[0], x0:x0 + letters.shape[1]]
            part[:] = np.maximum(part, (letters[..., None] * colour).astype(np.uint8))
    x0, y0 = (round(0.008 * w) if left else w - wide - round(0.008 * w)), round(0.275 * h)
    return out, (x0, y0), (x0 + round(0.671 * wide) + bw // 2, y0 + top + bh // 2)


def in_red(img, says, middle, y, size):
    """Writes what is wrong the way the game does, in red letters `size` pixels wide with a dark edge, its middle at (middle, y)."""
    dots = np.hstack([vision.DOTS[(vision.LETTERS + ":@ ").index(letter)] for letter in says])
    shape = round(size * len(says)), round(size)
    red = np.pad(cv2.resize(np.kron(dots, np.ones((8, 8), np.float32)), shape, interpolation=cv2.INTER_AREA), 2)
    dark, x0, y0 = cv2.dilate(red, np.ones((3, 3), np.uint8)), round(middle - shape[0] / 2) - 2, round(y - size / 2) - 2
    place = img[y0:y0 + red.shape[0], x0:x0 + red.shape[1]]
    place[:] = place * (1 - dark[..., None]) + red[..., None] * (0, 0, 255)


def owner(img, name, x, y, size):
    """Writes whose unit it is above its card, with the middle of that line at (x, y): in white with a dark edge, `size` pixels a letter."""
    dots = np.hstack([vision.DOTS[(vision.LETTERS + ":@ ").index(letter)] for letter in f"Owner: @{name}"])
    edge, shape = max(1, round(size / 12)), (round(size * dots.shape[1] / 8), round(size))
    white = np.pad(cv2.resize(np.kron(dots, np.ones((8, 8), np.float32)), shape, interpolation=cv2.INTER_AREA), edge + 1)
    dark = cv2.dilate(white, np.ones((2 * edge + 1, 2 * edge + 1), np.uint8))
    x0, y0 = round(x - white.shape[1] / 2), round(y - white.shape[0] / 2)
    place = img[max(0, y0):max(0, y0 + white.shape[0]), max(0, x0):max(0, x0 + white.shape[1])]
    white, dark = (part[max(0, -y0):, max(0, -x0):][:place.shape[0], :place.shape[1], None] for part in (white, dark))
    place[:] = (place * (1 - dark) + 255 * white).astype(np.uint8)


def owned_above(img, name, card, x, y, size=1):
    """Puts a card on a picture as it is above a unit, with its owner above it: in the middle over the blue button, and all of it grows
    with the card."""
    card = cv2.resize(card, None, fx=size, fy=size, interpolation=cv2.INTER_CUBIC if size > 1 else cv2.INTER_AREA)
    h, w = card.shape[:2]
    part = img[max(0, y):max(0, y + h), max(0, x):max(0, x + w)]
    part[:] = card[max(0, -y):, max(0, -x):][:part.shape[0], :part.shape[1]]
    owner(img, name, x + 0.483 * w, y - 0.13 * h, 0.0351 * w)


def owned(img, name, price="$ 2200", left=False):
    """Puts side_card() on a picture, with its owner above it. That line is as large as it can be there: hardly wider than the card."""
    card, (x, y), sell = side_card(*img.shape[1::-1], price, left)
    img[y:y + card.shape[0], x:x + card.shape[1]] = card
    bw, bh = 0.275 * card.shape[1], 0.171 * card.shape[0]
    owner(img, name, sell[0] - 0.3085 * card.shape[1], sell[1] - 5.36 * bh, min(0.41 * bh, 3.78 * bw / len(f"Owner: @{name}")))
    return card, (x, y), sell
