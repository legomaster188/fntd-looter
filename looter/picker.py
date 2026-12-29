"""The page where a night is picked: what is on it, and the next click towards the night you want.

Under the title there is a box for each game. The nights are beside them, on the right, in rows one below the other. What is
picked turns green. Below the nights stands the difficulty between two arrows, all three in the colour of that difficulty,
and then the button to vote, green once all is picked. After every click it looks again, and what doesn't work out after a
few tries it leaves to you.

Endless has a page of its own, with nothing to pick but the game. There the texts have other places and sizes, so it is known
by the boxes of its two games, wherever they are. Once one is picked, the rewards, the best players and VOTE show up."""
from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import layout
from .vision import DIGITS, Hit, ui_scale

LEVELS = ("Easy", "Medium", "Hard", "Impossible", "Nightmare")         # the arrows go round: left of Easy is Nightmare
COLOURS = {"Easy": (79, 255, 66), "Medium": (57, 255, 252), "Hard": (45, 41, 255), "Impossible": (21, 19, 139)}     # BGR
NIGHTS = 6                              # the most a game has
CHRISTMAS = {800: 1, 801: 2}            # what its two games are called on the page with the votes
WAITS = {"game": 2.5, "level": 2.0, "night": 3.0, "vote": 5.0, "look": 8.0}       # seconds for a click to show, or for a page to come
LOADS_S = 12.0                          # on a small phone the games can come up so long after the title of the page
NIGHTS_HERE = "This is not the page of Endless."          # why it stops when it only knows the game, and there are nights after all
UNREAD = "can't read this page."
WHITE = 200                                              # so bright the numbers are at least. Behind something dark the frames are lost before them
BARE = "Roblox doesn't draw the frames of the buttons."   # a phone with little memory left did that until Roblox was opened again
BARE_AT = (-0.29, -0.016), 0.11, 0.255                    # where the numbers of the games are then: how far the left edges of their boxes are from the
#                                         middle of the title, how far those are below it, and how wide they are, in widths of the title
COLOUR = "can't read which difficulty is chosen."     # a filter on the screen can give it a colour that none of them has
TRIES = 3
CLICKS, LIMIT_S = 15, 90.0              # in all. If it isn't done by then, it is going back and forth
SETTLE_S = 0.5                          # after a change, before the next click
ENDLESS_S = 2.5                         # a page without a difficulty for this long is one of Endless
ARROWS_X, ARROWS_Y = (0.06, 0.94), 1.3  # where the arrows are below the first night, in widths of its row
STEP = 0.17                             # from one night to the next, in widths of a row
ALIKE, AHEAD = 0.35, 0.2                # the numbers on the rows have to look so much like those from there on, and so much more than
#                                         like any others. In windows of all sizes it was 0.6 and 0.4 at least, with up to 3 rows hidden
# "Night 1" is in the font of all the game's texts, and these are the 5 rows of dots of the digits in the boxes of the games
BIG_DIGITS = {0: (6, 9, 9, 9, 6), 1: (6, 2, 2, 2, 7), 2: (14, 1, 6, 8, 15), 3: (14, 1, 6, 1, 14), 4: (10, 10, 15, 2, 2),
              5: (15, 8, 14, 1, 14), 6: (6, 8, 14, 9, 6), 7: (15, 1, 2, 4, 4), 8: (6, 9, 6, 9, 6)}
# VOTE and Vote in the font of the texts, VOTE in the other one, and the sign that Endless has in place of a game's number
VOTE = ((32, (0xC67C7EFE, 0xC6C618C0, 0xC6C618C0, 0xEEC618FC, 0x7CC618C0, 0x38C618C0, 0x107C18FE)),
        (32, (0xC6001800, 0xC6001800, 0xC67C7E7C, 0xEEC618C6, 0x7CC618FE, 0x38C618C0, 0x107C187C)),
        (17, (0x12677, 0x12924, 0x12927, 0x12924, 0x0C627)))
INFINITY = 16, (0x383C, 0x7EE6, 0xC783, 0xC383, 0xC383, 0xC6C6, 0x7C7E, 0x0038)
ENDLESS = 0                             # what this app calls the game that has it
GAMES = 0.22, 0.1, 0.9                  # where the boxes of the games can be on a page that is known by nothing else: this far
#                                         from the left and the right, and between these heights
TOP = 0.15                              # above this height are the buttons of Roblox and of the game
COLOURFUL = 80                          # so far apart are the strongest and the weakest part of what has a colour
HUES = {"Easy": (95, 170), "Medium": (40, 85), "Hard": (-25, 25)}       # degrees. Every screen shows them a little differently: a Mac's, or one
#                                         with a filter. Impossible is red as well, but dark: it has less than this part of the brightness of white
DIM = 0.77
THIN = 90                               # what is brighter is an outline: in a small window a thin one isn't white, but grey


def _dots(rows, wide=8):
    """A digit or a word without the empty rows and columns around it."""
    dots = np.array([[row >> (wide - 1 - x) & 1 for x in range(wide)] for row in rows], np.float32)
    down, across = np.flatnonzero(dots.any(axis=1)), np.flatnonzero(dots.any(axis=0))
    return dots[down[0]:down[-1] + 1, across[0]:across[-1] + 1]


SHAPES = [(d, _dots(rows)) for font in (DIGITS, BIG_DIGITS) for d, rows in font.items()]
ON_ROWS = [_dots(BIG_DIGITS[d]) for d in range(1, NIGHTS + 1)]


def name_of(night):
    """{"game": 1, "night": 2, "level": "Hard"} in words. On Endless there is only a game."""
    return f"Game {night['game']}, Night {night['night']}, {night['level']}" if "night" in night else f"Endless, Game {night['game']}"


def _cut(img, x0, y0, x1, y1):
    """The part of a picture between these, without what is outside of it. That can be nothing at all: while a window changes its size, a
    page can end anywhere, and below its last box there is no picture any more. OpenCV refuses such a part, so whoever gets it has to
    ask for its size first."""
    return img[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]


@dataclass
class Box:
    """An outlined box."""
    x: int
    y: int
    w: int
    h: int
    colour: str                         # of its outline: white, green or red. Or hidden: something is in front of it

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def inside(self, img):
        """What is on it, without the outline."""
        edge = max(4, int(0.08 * min(self.w, self.h)))
        return _cut(img, self.x + edge, self.y + edge, self.x + self.w - edge, self.y + self.h - edge)

    def like(self, other):
        """Whether it is as big as that one."""
        return abs(self.w - other.w) <= 0.12 * other.w + 2 and abs(self.h - other.h) <= 0.12 * other.h + 2

    def has(self, x, y):
        return self.x < x < self.x + self.w and self.y < y < self.y + self.h


@dataclass
class Page:
    games: list = field(default_factory=list)
    nights: list = field(default_factory=list)          # from the first one on
    level: str | None = None            # None also for Nightmare, which is black
    coloured: bool = False              # whether there is a colour in its place that belongs to none of them
    arrows: tuple | None = None         # where to click for the difficulty before and after this one
    placed: bool = False                # whether both of them were seen where they belong
    vote: tuple | None = None           # where to click, as soon as the button is lit
    bare: bool = False                  # whether the numbers of the games are there without their boxes


def _bright(part):
    """The parts in white or in a full colour, as a mask."""
    return cv2.bitwise_not(cv2.inRange(part, (0, 0, 0), (130, 130, 130)))


def _colour(pixels):
    b, g, r = np.median(pixels, axis=0)
    return "green" if g > 1.5 * max(b, r) else "red" if r > 1.5 * max(b, g) else "white"


def _green(part):
    """The parts in the green of what is picked, as a mask. It is a paler one on the screen of a Mac."""
    b, g, r = cv2.split(part)
    return cv2.bitwise_and(cv2.threshold(g, 149, 255, cv2.THRESH_BINARY)[1], cv2.compare(g, cv2.convertScaleAbs(cv2.max(b, r), alpha=1.5), cv2.CMP_GT))


def _lines(part):
    """All that could be an outline, as a mask."""
    return cv2.bitwise_not(cv2.inRange(part, (0, 0, 0), (THIN, THIN, THIN)))


def _boxes(img, top, least=0.92, small=None, parts=_bright):
    """The outlined boxes below a height, from top to bottom. least: how much of each side has to be there. small: how many
    pixels each has to be long."""
    h, w = img.shape[:2]
    part, small = img[max(0, top):], small or 0.018 * w
    if not part.size:
        return []
    _, labels, stats, _ = cv2.connectedComponentsWithStats(parts(part), connectivity=8)
    out, (wide, high) = [], stats[1:, 2:4].T
    for i in np.flatnonzero((small < wide) & (wide < 0.5 * w) & (small < high) & (high < 0.5 * h)).tolist():
        x, y, bw, bh, _ = stats[i + 1].tolist()
        one = labels[y:y + bh, x:x + bw] == i + 1
        sides = one[:3].any(axis=0), one[-3:].any(axis=0), one[:, :3].any(axis=1), one[:, -3:].any(axis=1)
        if min(side.mean() for side in sides) < least:
            continue
        edge = one.copy()
        edge[3:-3, 3:-3] = False
        out.append(Box(x, top + y, bw, bh, _colour(part[y:y + bh, x:x + bw][edge])))
    return sorted(out, key=lambda box: (box.y, box.x))


def _rows(img, title):
    """The rows of the nights, from top to bottom: somewhere on the right below the title. In a small window their outline is
    so thin that it is grey, and it touches the one around them all. So this looks for the long lines above and below each."""
    s, left, top = title.w / 272, title.center[0], title.y + title.h
    part = _cut(img, left, top, img.shape[1], top + int(360 * s))
    if not part.size:
        return []
    seen = cv2.bitwise_not(cv2.inRange(part, (0, 0, 0), (60, 60, 60)))
    lines = cv2.morphologyEx(seen, cv2.MORPH_OPEN, np.ones((1, int(110 * s)), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(lines, connectivity=8)
    out, over = [], None
    for x, y, w, h, _ in sorted(stats[1:].tolist(), key=lambda line: line[1]):
        if not (140 * s < w < 200 * s and h < 5 * s + 1):
            continue
        if over and abs(x - over[0]) < 9 * s and 17 * s < y + h - over[1] < 31 * s:
            x0, y0, w0, h0 = over
            across = part[y0:y0 + h0, x0:x0 + w0].reshape(-1, 3)
            out.append(Box(left + x0, top + y0, w0, y + h - y0, _colour(across[across.max(axis=1) > 60])))
            over = None
        else:
            over = x, y, w, h
    return out


def _last_sign(img, row):
    """What stands on a row after the last wide space, by how bright it is, up to 1. None if there is nothing like that."""
    edge = max(2, round(0.12 * row.h))
    part = _cut(img, row.x + 3 * edge, row.y + edge, row.x + row.w - 3 * edge, row.y + row.h - edge)
    if not part.size:
        return None
    part = part.max(axis=2).astype(np.float32)
    lit = part > 0.45 * max(THIN, part.max())
    at = np.flatnonzero(lit.any(axis=0))
    spaces = np.diff(at)
    if not len(spaces) or spaces.max() < 2:
        return None
    left = at[np.flatnonzero(spaces == spaces.max())[-1] + 1]
    down = np.flatnonzero(lit[:, left:at[-1] + 1].any(axis=1))
    return part[down[0]:down[-1] + 1, left:at[-1] + 1] / part.max()


def _similar(sign, dots):
    """How much that looks like a digit in dots, up to 1. It can be so small that no dot is as big as one of the picture."""
    if sign is None or np.ptp(sign) < 0.1:
        return 0.0
    (h, w), size = sign.shape, (24, 28)
    seen = cv2.resize(sign, size, interpolation=cv2.INTER_AREA if h > size[1] else cv2.INTER_LINEAR)
    dots, wide = cv2.resize(dots, size, interpolation=cv2.INTER_NEAREST), w / h * dots.shape[0] / dots.shape[1]
    dots = cv2.GaussianBlur(dots, (0, 0), size[1] / 2 / h)
    return float(np.corrcoef(seen.ravel(), dots.ravel())[0, 1]) - abs(np.log(wide)) / 2


def _places(rows):
    """How many rows below the first of them each is."""
    return [round((row.y - rows[0].y) / (STEP * rows[0].w)) for row in rows]


def _first_night(img, rows):
    """How many nights come before the first of these rows, by the numbers on them, or None if they don't tell. In a small window
    none of them can be read alone, but they go up by one from row to row, so together they tell it."""
    at, signs = _places(rows), [_last_sign(img, row) for row in rows]
    like = sorted(((np.mean([_similar(sign, ON_ROWS[first + k]) for k, sign in zip(at, signs)]), first)
                   for first in range(NIGHTS - at[-1])), reverse=True)
    return like[0][1] if like and like[0][0] > ALIKE and (len(like) < 2 or like[0][0] > like[1][0] + AHEAD) else None


def _from_the_first(img, rows):
    """The rows of all nights from the first one on. Something can be in front of some: another window, or the mouse. Where those
    are is known by the others, and which ones these are by their numbers."""
    step, at, first = STEP * rows[0].w, _places(rows), _first_night(img, rows) or 0
    if at[-1] >= NIGHTS:
        return rows
    there = {first + k: row for k, row in zip(at, rows)}
    x, y, w, h = rows[0].x, rows[0].y - first * step, rows[0].w, rows[0].h
    return [there.get(n) or Box(x, round(y + n * step), w, h, "hidden") for n in range(first + at[-1] + 1)]


def _glyphs(part):
    """The letters in a piece of the picture, from left to right, as (x, y, mask)."""
    if not part.size:
        return []
    _, labels, stats, _ = cv2.connectedComponentsWithStats(_bright(part), connectivity=8)
    out = [(x, y, labels[y:y + h, x:x + w] == i + 1) for i, (x, y, w, h, area) in enumerate(stats[1:].tolist())
           if h >= 5 and area >= 8 and w <= 1.8 * h]
    return sorted(out, key=lambda glyph: glyph[0])


def _digit(glyph):
    """The digit that a letter is, or None."""
    h, w = glyph.shape
    best, digit = 0.2, None
    for d, dots in SHAPES:
        if abs(w / h - dots.shape[1] / dots.shape[0]) < 0.25:
            off = np.abs(cv2.resize(glyph.astype(np.float32), dots.shape[::-1], interpolation=cv2.INTER_AREA) - dots).mean()
            if off < best:
                best, digit = off, d
    return digit


def _number(glyphs):
    """The number that a line of letters ends with, or None."""
    text, left = "", None
    for x, _, glyph in reversed(glyphs):
        d = _digit(glyph)
        if d is None or left is not None and left - (x + glyph.shape[1]) > 0.6 * glyph.shape[0]:
            break                                        # the word before it
        text, left = str(d) + text, x
    return int(text) if text else None


def _is_padlock(glyph):
    """Whether that is a padlock: a block, and on top of it a bow that isn't as wide."""
    h, w = glyph.shape
    return 0.5 < w / h < 1.2 and glyph[h // 2:].mean() > 0.7 and 0.25 < glyph[:h // 10 + 1].any(axis=0).mean() < 0.85


def _inside(img, box):
    """What is on a box, without its outline: that can be a thick one. None if there is nothing but outline."""
    part = _cut(img, box.x, box.y, box.x + box.w, box.y + box.h)
    if not part.size:
        return None
    for _ in range(4):                                   # one side after the other
        side = (_lines(part) > 0).mean(axis=1) > 0.5
        first = int(np.argmax(side))
        part = np.rot90(part[first + int(np.argmin(side[first:])) + 1:]).copy()
        if min(part.shape[:2]) < 0.3 * min(box.w, box.h):
            return None
    return part


def _cut_out(lit):
    """The piece of a mask that has something on it, or None."""
    down, across = np.flatnonzero(lit.any(axis=1)), np.flatnonzero(lit.any(axis=0))
    return lit[down[0]:down[-1] + 1, across[0]:across[-1] + 1] if len(down) else None


def _stands_on(img, box):
    """What stands on the box of a game: its number, "locked", or None if that is something else."""
    part = _inside(img, box)
    glyph = None if part is None else _cut_out(_bright(part) > 0)       # as a whole: in a big window the dots of a 2 don't touch
    if glyph is None or glyph.shape[0] < 0.2 * box.h:
        return None
    return "locked" if _is_padlock(glyph) else _digit(glyph)


def two_games(img, known=()):
    """The boxes of the two games on a page without the title, or []: two outlined squares of the same size side by side, in
    the middle of the window across, with a 1 on the left one and a 2 or a padlock on the right one. The mouse can be in front
    of one of them, so the other one's number is enough. known: where they were before. Then it doesn't need any."""
    h, w = img.shape[:2]
    left, top, low = int(GAMES[0] * w), int(GAMES[1] * h), int(GAMES[2] * h)
    part, half = img[top:low, left:w - left], 2 if ui_scale(img) > 1.3 else 1
    if half > 1:                                         # nothing is lost in a big window, and it is a lot quicker
        part = cv2.resize(part, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    lines = _lines(part)
    if cv2.countNonZero(lines) > 0.5 * lines.size:       # it is a dark page
        return []
    square = [Box(left + half * box.x, top + half * box.y, half * box.w, half * box.h, box.colour)
              for box in _boxes(part, 0, small=0.02 * w / half, parts=lambda _: lines) if 0.85 < box.w / box.h < 1.18]
    for one in square:
        row = sorted((box for box in square if box.like(one) and abs(box.y - one.y) < 0.15 * one.h), key=lambda box: box.x)
        if len(row) != 2 or not 0 < row[1].x - row[0].x - 0.9 * one.w < 1.6 * one.w or abs(row[0].x + row[1].x + one.w - w) > 0.3 * w:
            continue
        there = all(any(box.like(old) and abs(box.x - old.x) + abs(box.y - old.y) < 0.2 * box.w for old in known) for box in row)
        if there or _stands_on(img, row[0]) == 1 or _stands_on(img, row[1]) == 2:
            return row
    return []


def _looks_like(part, rows):
    """How much what stands on a piece of the picture looks like those dots, from 0 to 1."""
    light, dots = part.max(axis=2), _dots(rows[1], rows[0])
    text = _cut_out(np.where(light > max(130, light.max() / 2), light, 0))
    if text is None or not 0.75 < text.shape[1] / text.shape[0] * dots.shape[0] / dots.shape[1] < 1.33:
        return 0.0
    text = cv2.resize(text.astype(np.float32), dots.shape[::-1], interpolation=cv2.INTER_AREA)
    return float(np.corrcoef(text.ravel(), dots.ravel())[0, 1])


def _vote_button(img, games):
    """Where to click to vote on the page of Endless, or None. The rewards and their headers look like buttons, too. So it goes
    by the text, or else by the green of what is picked, with four letters or in the middle below the games: it is another
    word where the game isn't in English."""
    best, at, middle = 0.6, None, (games[0].center[0] + games[1].center[0]) / 2
    for box in _boxes(img, 0, parts=_lines) + _boxes(img, 0, parts=_green):                  # it can be on the edge of something
        part = _inside(img, box) if 1.7 < box.w / box.h < 5 and not any(box.has(*game.center) for game in games) else None
        if part is None:
            continue
        like, letters = max(_looks_like(part, word) for word in VOTE), _glyphs(part)
        below = box.y > games[0].y + games[0].h and abs(box.center[0] - middle) < 0.3 * games[0].w
        if box.colour == "green" and (below and len(letters) > 1 or len(letters) == 4 and _number(letters) is None):
            like = max(like, 0.61)
        if like > best:
            best, at = like, box.center
    return at


def _level(img, left, top, right, bottom):
    """(difficulty, (left arrow, right arrow)), by the colour all three have in that part of the page. (None, None) if there is none of it: Nightmare
    is black. Below its line is the button to vote, and on a screen in HDR mode a part of that has the colour of Easy."""
    part, s = _cut(img, left, top, right, bottom), img.shape[1] / 1280
    best, found = 40 * s * s, (None, None)
    if not part.size:
        return found
    for name, colour in COLOURS.items():
        mask = cv2.inRange(part, tuple(max(0, c - 28) for c in colour), tuple(min(255, c + 28) for c in colour))
        if cv2.countNonZero(mask) <= best:
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        pieces = [row for row in stats[1:].tolist() if row[4] >= 4 * s * s]
        if not pieces:
            continue
        tall = max(pieces, key=lambda row: row[4])
        row = sorted(p for p in pieces if abs((p[1] + p[3] / 2) - (tall[1] + tall[3] / 2)) < 0.8 * tall[3])
        y = top + tall[1] + tall[3] // 2
        best = cv2.countNonZero(mask)
        found = name, tuple((left + p[0] + p[2] // 2, y) for p in (row[0], row[-1]))
    return found


def _white(part):
    """What white looks like in that part of the page: blue, green, red. Where there is none, because all of it is red or green, that can't be told,
    and all three are as strong as what is brightest there."""
    dots = part.reshape(-1, 3)
    bright = dots[dots.max(axis=1, initial=0) > 100]
    plain = bright[2.0 * bright.min(axis=1, initial=255) > bright.max(axis=1, initial=0)]
    if len(plain) > 20:
        return np.percentile(plain, 90, axis=0)
    return np.full(3, np.percentile(bright.max(axis=1), 90) if len(bright) else 255.0)


def _by_hue(img, part, white):
    """The difficulty by the kind of colour in that part of the page. None if there is none: Nightmare is black in a white outline. "" for one
    that none of them has. With a filter on the screen that can be, and it must not be taken for Nightmare. white: a part with something white.
    Some screens show that a bit blue or yellow, and everything else with it."""
    part = np.clip(part * (255 / _white(white).clip(100)), 0, 255).astype(np.uint8)
    strong = part[np.ptp(part, axis=2) > COLOURFUL] if part.size else part.reshape(-1, 3)
    if len(strong) <= 40 * (img.shape[1] / 1280) ** 2:
        return None
    hue, _, bright = cv2.cvtColor(strong[None], cv2.COLOR_BGR2HSV_FULL)[0].astype(int).T
    hue = (hue * 360 / 256 + 180) % 360 - 180
    name = next((name for name, (low, high) in HUES.items() if np.mean((low < hue) & (hue < high)) > 0.8), "")
    dark = name == "Hard" and np.percentile(bright, 90) < DIM * 255
    return "Impossible" if dark else name


def read(img, title=None, known=()):
    """What is on the page. title: where CHOOSE GAME stands on the page for nights (a Hit). Without it this goes by the boxes
    of the two games, and known is where those were before."""
    if title is None:
        games = two_games(img, known)
        if not games:
            return Page()
        s, middle = games[0].w / 67, (games[0].x + games[1].x + games[1].w) / 2        # it may be the page for nights after all:
        title = Hit(int(middle - 128.5 * s), int(games[0].y - 51 * s), int(272 * s), int(28 * s), 0.0, s)    # there it would be here
        page = read(img, title)
        return page if _are_nights(img, page.nights) or page.placed else Page(games, vote=_vote_button(img, games))
    page, top = Page(), title.y + title.h
    boxes = _boxes(img, top, small=0.4 * title.h)
    square = [box for box in boxes if 0.7 < box.w / box.h < 1.4 and box.h > title.h and box.y - top < 5 * title.h
              and abs(box.center[0] - title.center[0]) < 0.6 * title.w]
    if not square:
        lefts, below, wide = BARE_AT
        places = [Box(*(round(at) for at in (title.center[0] + left * title.w, top + below * title.w, wide * title.w, wide * title.w)), "") for left in lefts]
        page.bare = [_stands_on(img, place) for place in places] in ([1, 2], [1, "locked"]) and all(
            _inside(img, place).min(axis=2).max() > WHITE for place in places)
        return page
    page.games = sorted((box for box in square if box.like(square[0]) and abs(box.y - square[0].y) < 0.3 * box.h), key=lambda box: box.x)
    page.nights = _rows(img, title)
    below = square[0].y + square[0].h
    buttons = [box for box in _boxes(img, below, small=0.4 * title.h, parts=_green) if 1.7 < box.w / box.h < 5]    # it is on an edge
    if len(page.nights) < 2:                             # Endless has none
        page.nights = []
        buttons += [box for box in boxes if box.y > below and 1.7 < box.w / box.h < 5]
        votes = [box.center for box in buttons if len(_glyphs(box.inside(img))) == 4]        # VOTE has four letters, Units has five
    else:
        page.nights = _from_the_first(img, page.nights)
        first, last = page.nights[0], page.nights[-1]
        right, y, high = first.x + first.w, first.y + int(ARROWS_Y * first.w), 0.045 * first.w
        places = [(first.x + int(x * first.w), y) for x in ARROWS_X]
        level, seen = _level(img, first.x, int(y - 1.5 * high), right, int(y + 1.5 * high) + 1)
        there = [seen is not None and max(abs(at - to) for at, to in zip(seen[i], place)) < 0.1 * first.w for i, place in enumerate(places)]
        page.placed = all(there)
        page.arrows = tuple(seen[i] if there[i] else place for i, place in enumerate(places))        # else that is a letter of the word
        beside = round(0.05 * first.w)                    # there the frame round the list is, and that is always white
        list_ = _cut(img, first.x - beside, first.y, right + beside, last.y + last.h)
        kind = _by_hue(img, _cut(img, first.x, int(y - high), right, int(y + high) + 1), list_)
        page.level, page.coloured = kind or level, kind == "" and level is None
        votes = [box.center for box in buttons if box.y > last.y + last.h and first.x < box.center[0] < first.x + first.w]
    page.vote = max(votes, key=lambda at: at[1], default=None)
    return page


def is_beside(img, title, known, x, y):
    """Whether a click there picks nothing for sure. Where the page can't be read well enough for that, it is no."""
    page, aside = read(img, title, known), lambda box: abs(x - box.center[0]) > 0.6 * box.w
    if not page.games or y < TOP * img.shape[0] or not all(aside(box) or abs(y - box.center[1]) > 0.6 * box.h for box in page.games):
        return False
    if page.nights:                                      # below them are the difficulty and VOTE
        return aside(page.nights[0])
    return all(box.colour != "green" for box in page.games)


def _are_nights(img, boxes):
    """Whether these are the nights, and nothing on the page of Endless: then their numbers go up from 1. In a small window it takes
    three of them to tell."""
    if sum(_number(_glyphs(box.inside(img))) == i for i, box in enumerate(boxes, 1)) >= 2:
        return True
    seen = [box for box in boxes if box.colour != "hidden"]
    return len(seen) > 2 and _first_night(img, seen) == boxes.index(seen[0])


def chosen(img):
    """The night that the page with the votes says will be played, as {"game", "night", "level"}, or None when it can't
    (yet) be read. A level of None: Nightmare, or a colour it doesn't know."""
    game, night, level = _card(img) or (None, None, None)
    return {"game": CHRISTMAS.get(game, game), "night": night, "level": level} if game and night and night <= NIGHTS else None


def endless_game(img):
    """Which game of Endless will be played, by the page with the votes. None if that isn't Endless, or can't be read (yet)."""
    game, night, _ = _card(img) or (None, None, None)
    return night if game == ENDLESS else None


def is_votes(img):
    """Whether that is the page with the votes, whatever its title is."""
    return _card(img) is not None


def is_christmas(img):
    """Whether that is a night of the Christmas event."""
    return (_card(img) or (None,))[0] in CHRISTMAS


def _mended(part):
    """The bright parts, as a mask, with a box in the middle in one piece. Its number can be as wide as it is, and in a small
    window the black edge of that cuts through both sides: then there are two parts as wide, one above the other."""
    seen, middle = _bright(part), part.shape[1] / 2
    rows = cv2.connectedComponentsWithStats(seen, connectivity=8)[2][1:]
    rows = rows[(rows[:, 2] > 0.2 * middle) & (abs(rows[:, 0] + rows[:, 2] / 2 - middle) < 0.2 * rows[:, 2])].tolist()
    for x, y, w, h, _ in rows:
        for x2, y2, w2, h2, _ in rows:
            if abs(x - x2) + abs(w - w2) < 3 and 0 < y2 - y - h < h + h2:
                seen[y:y2 + h2, [x, x + w - 1]] = 255
    return seen


def _card(img):
    """(game, night, difficulty) on the page with the votes, or None. On Endless the night is the number of the game, and on
    Christmas it is None if it can't be read."""
    (h, w), side = img.shape[:2], img.shape[1] // 3        # it is in the middle
    for box in _boxes(img[:, side:w - side], int(0.2 * h), 0.5, 0.018 * w, _mended):       # 800 covers a part of its box
        box.x += side
        if not (0.5 < box.w / box.h < 1.7 and abs(box.center[0] - w / 2) < 0.2 * box.w):       # Endless has two beside the middle
            continue
        edge = max(4, int(0.08 * box.h))
        inside = _cut(img, box.x - box.w // 5, box.y + edge, box.x + box.w + box.w // 5, box.y + box.h - edge)
        letters = [letter for letter in _glyphs(inside) if letter[2].shape[1] > 0.06 * box.w]            # not its sides
        game = _number(letters)
        if game is not None and len(str(game)) < len(letters):       # without the 8, 800 would be Endless and 801 the first game
            continue
        sign = _inside(img, box) if game is None else None
        if sign is not None and _looks_like(sign, INFINITY) > 0.7:
            game = ENDLESS
        high = max(box.h, 0.116 * h)                     # the box is a square, but how far apart the lines are goes by the height of the window
        below = _cut(img, box.x - int(1.5 * box.w), box.y + box.h + 3, box.x + int(2.5 * box.w), box.y + int(2.6 * high))
        letters = [letter for letter in _glyphs(below) if letter[2].shape[0] < 0.8 * below.shape[0]]     # nor the sides of its card
        if game is None or not letters:
            continue
        tall = max(glyph.shape[0] for _, _, glyph in letters)
        line = min(y + glyph.shape[0] for _, y, glyph in letters if glyph.shape[0] > 0.5 * tall)
        night = _number([letter for letter in letters if abs(letter[1] + letter[2].shape[0] - line) < 0.5 * tall])
        if night is not None or game in CHRISTMAS:           # in some languages the number comes first
            (x, _), y = box.center, box.y + box.h
            line = x - int(1.7 * box.w), y + int(0.7 * high), x + int(1.7 * box.w), y + int(2.2 * high)
            return game, night, _by_hue(img, _cut(img, *line), _cut(img, box.x, box.y, box.x + box.w, y)) or _level(img, *line)[0]
    return None


class Picker:
    """Picks one night in one window, a click at a time."""

    def __init__(self, want, before=None):
        """before: the one that was on this page until now. It may know that the difficulty is Nightmare: that is black, so
        it can't be seen."""
        self.want = want                                 # only the game on Endless, or if nothing else was chosen for it
        self.level = "Nightmare" if before is not None and before.black else None
        self.next_level = None                           # the difficulty the last click leads to
        self.open_at = None                              # since when the chosen game's part of the page is there
        self.step, self.tries, self.until = (None,), 0, 0.0
        self.games = before.games if before is not None else []            # where their boxes were on a page without the title
        self.spent, self.seen = 0.0, None                # seconds it has been at it, and when it was asked last
        self.ready = False                               # whether it only waits for the mouse: that doesn't count
        self.clicks = Counter()                          # what it has clicked on
        self.failed = None                               # why it leaves this night to you
        self.page = Page()                               # what it saw last

    def next(self, img, title, now):
        """Where to click now, or None to wait. title: None on a page without the one of the page for nights."""
        page = self.page = read(img, title, self.games)
        self.games = page.games or self.games
        kind, at, there = self._towards(img, page, now)
        step = kind, self.level, there
        if not self.ready:                               # there can be minutes in which it isn't asked: you use the mouse
            self.spent += min(5, now - (self.seen or now))
        self.seen, self.ready = now, False
        over = self.spent > LIMIT_S or sum(self.clicks.values()) >= CLICKS
        if kind == "nights":
            self.failed = NIGHTS_HERE
        if step != self.step:                            # something has changed: on with it
            loads = LOADS_S if layout.now.touch and not page.games else WAITS["look"]
            self.step, self.tries, self.until = step, 0, now + (loads if at is None else SETTLE_S)
        if self.failed or now < self.until and (self.tries or not over):
            return None
        if at is None or self.tries >= TRIES or over:
            locked, night = " can't be picked. Is it unlocked on this account?", self.want.get("night")
            self.failed = {"game": f"Game {self.want['game']}{locked}", "level": f"{self.want.get('level')}{locked}",
                           "night": f"Night {night}{locked}", "vote": "VOTE doesn't do anything.",
                           "missing": f"There is no Night {night} on the page. Is it unlocked on this account?",
                           "colour": COLOUR, "bare": BARE}.get(kind, UNREAD)
            return None
        self.ready = True
        return at

    def clicked(self, now):
        """After every click it waits longer: on a slow computer the last one could just not be there yet."""
        kind, self.ready = self.step[0], False
        self.tries, self.clicks[kind] = self.tries + 1, self.clicks[kind] + 1
        self.until = now + WAITS[kind] * self.clicks[kind]

    def story(self):
        """What it saw on the page last and what it has done there, for a report."""
        page, colours = self.page, lambda boxes: ", ".join(box.colour for box in boxes) or "none"
        did = ", ".join(f"{kind} {times}" for kind, times in self.clicks.items()) or "nothing"
        level = page.level or ("an unknown colour" if page.coloured else f"no colour, so {self.level or 'not known yet'}")
        return (f"wants {name_of(self.want)}. The page: games {colours(page.games)}; nights {colours(page.nights)}; difficulty {level}; "
                f"VOTE {'lit' if page.vote else 'not lit'}. It clicked on: {did}. Its next step: {self.step[0]}"
                + (f". Gave up: {self.failed}" if self.failed else ""))

    @property
    def voted(self):
        return self.step[0] == "vote" and self.tries > 0

    @property
    def black(self):
        """Whether the difficulty is Nightmare as long as none can be read: that was so, or its last click leads there."""
        return self.level == "Nightmare" or self.step[0] == "level" and self.tries > 0 and self.next_level == "Nightmare"

    def _towards(self, img, page, now):
        """(what is to be done next, where to click for it or None to wait, what is picked so far)"""
        want = self.want
        if len(page.games) < want["game"]:
            return "bare" if page.bare else "look", None, "games"
        if "night" not in want and (page.nights or page.level):
            return "nights", None, None
        game = page.games[want["game"] - 1]
        if game.colour != "green":
            self.open_at = None
            return "game", game.center, None
        self.open_at = now if self.open_at is None else self.open_at
        if page.level:
            self.level = page.level
        elif page.coloured:
            return "colour", None, "game"
        elif self.black or now - self.open_at >= ENDLESS_S and _are_nights(img, page.nights):       # nothing else is black
            self.level = "Nightmare"
        if self.level is None:                           # there is no difficulty on Endless, and no nights
            endless = page.vote and now - self.open_at >= ENDLESS_S
            return ("vote", page.vote, "endless") if endless else ("look", None, "game")
        if self.level != want["level"]:
            if page.arrows is None:
                return "look", None, "game"
            steps = (LEVELS.index(want["level"]) - LEVELS.index(self.level)) % len(LEVELS)
            self.next_level = LEVELS[(LEVELS.index(self.level) + (1 if steps <= 2 else -1)) % len(LEVELS)]
            return "level", page.arrows[1 if steps <= 2 else 0], "game"
        if len(page.nights) < want["night"]:
            return "missing" if page.nights else "look", None, "level"
        box, colours = page.nights[want["night"] - 1], [box.colour for box in page.nights]
        if box.colour == "hidden" and page.vote and "green" not in colours and (self.clicks["night"] or colours.count("hidden") == 1):
            return "vote", page.vote, "night"            # VOTE is only lit when one is picked, and it is none of the others
        if box.colour == "green":
            return ("vote" if page.vote else "look"), page.vote, "night"
        return "night", box.center, "level"
