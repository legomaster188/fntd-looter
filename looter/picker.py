"""The page where a night is picked: what is on it, and the next click towards the night you want.

Only the upper half of that page is on the pictures this was made with. So it goes by what the page always has: a box for
each game under the title, further down a box for each night, both green once picked, the difficulty between two arrows,
all three in the colour of that difficulty, and a wide button to vote, lit once all is picked. After every click it looks
again, and what doesn't work out after a few tries it leaves to you."""
from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np

LEVELS = ("Easy", "Medium", "Hard", "Impossible", "Nightmare")         # the arrows go round: left of Easy is Nightmare
COLOURS = {"Easy": (79, 255, 66), "Medium": (57, 255, 252), "Hard": (45, 41, 255), "Impossible": (21, 19, 139)}     # BGR
NIGHTS = 6                              # the most a game has
CHRISTMAS = {800: 1, 801: 2}            # what its two games are called on the page with the votes
WAITS = {"game": 2.5, "level": 2.0, "night": 3.0, "vote": 5.0, "look": 8.0}       # seconds for a click to show, or for a page to come
TRIES = 3
CLICKS, LIMIT_S = 15, 90.0              # in all. If it isn't done by then, it is going back and forth
SETTLE_S = 0.5                          # after a change, before the next click
ENDLESS_S = 2.5                         # a page without a difficulty for this long is one of Endless
# the digits of the game's two fonts: 8 rows of 8 dots in "Night 1", 5 rows in the boxes of the games
DIGITS = {0: (56, 76, 198, 198, 198, 100, 56, 0), 1: (24, 56, 24, 24, 24, 24, 126, 0), 2: (124, 198, 14, 60, 120, 224, 254, 0),
          3: (126, 12, 24, 60, 6, 198, 124, 0), 4: (28, 60, 108, 204, 254, 12, 12, 0), 5: (252, 192, 252, 6, 6, 198, 124, 0),
          6: (60, 96, 192, 252, 198, 198, 124, 0), 7: (254, 198, 12, 24, 48, 48, 48, 0),
          8: (120, 196, 228, 120, 158, 134, 124, 0), 9: (124, 198, 198, 126, 6, 12, 120, 0)}
BIG_DIGITS = {0: (6, 9, 9, 9, 6), 1: (6, 2, 2, 2, 7), 2: (14, 1, 6, 8, 15), 8: (6, 9, 6, 9, 6)}


def _dots(rows):
    """A digit without the empty rows and columns around it."""
    dots = np.array([[row >> (7 - x) & 1 for x in range(8)] for row in rows], np.float32)
    return dots[dots.any(axis=1)][:, dots.any(axis=0)]


SHAPES = [(d, _dots(rows)) for font in (DIGITS, BIG_DIGITS) for d, rows in font.items()]


def name_of(night):
    """{"game": 1, "night": 2, "level": "Hard"} in words."""
    return f"Game {night['game']}, Night {night['night']}, {night['level']}"


@dataclass
class Box:
    """An outlined box."""
    x: int
    y: int
    w: int
    h: int
    colour: str                         # of its outline: white, green or red

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def inside(self, img):
        """What is on it, without the outline."""
        edge = max(4, int(0.08 * min(self.w, self.h)))
        return img[self.y + edge:self.y + self.h - edge, self.x + edge:self.x + self.w - edge]

    def like(self, other):
        """Whether it is as big as that one."""
        return abs(self.w - other.w) <= 0.12 * other.w + 2 and abs(self.h - other.h) <= 0.12 * other.h + 2

    def has(self, x, y):
        return self.x < x < self.x + self.w and self.y < y < self.y + self.h


@dataclass
class Page:
    games: list = field(default_factory=list)
    nights: list = field(default_factory=list)          # in order. Once a night is picked, its rewards can be among them
    level: str | None = None            # None also for Nightmare, which is black
    arrows: tuple | None = None         # where to click for the difficulty before and after this one
    vote: tuple | None = None           # where to click, as soon as the button is lit


def _bright(part):
    """The parts in white or in a full colour, as a mask."""
    return cv2.bitwise_not(cv2.inRange(part, (0, 0, 0), (130, 130, 130)))


def _boxes(img, top):
    """The outlined boxes below a height, from top to bottom."""
    h, w = img.shape[:2]
    part = img[top:]
    _, labels, stats, _ = cv2.connectedComponentsWithStats(_bright(part), connectivity=8)
    out = []
    for i in range(1, len(stats)):
        x, y, bw, bh, _ = stats[i].tolist()
        if not (0.018 * w < bw < 0.5 * w and 0.018 * w < bh < 0.5 * h):
            continue
        one = labels[y:y + bh, x:x + bw] == i
        sides = one[:3].any(axis=0), one[-3:].any(axis=0), one[:, :3].any(axis=1), one[:, -3:].any(axis=1)
        if min(side.mean() for side in sides) < 0.92:
            continue
        edge = one.copy()
        edge[3:-3, 3:-3] = False
        b, g, r = np.median(part[y:y + bh, x:x + bw][edge], axis=0)
        out.append(Box(x, top + y, bw, bh, "green" if g > 1.5 * max(b, r) else "red" if r > 1.5 * max(b, g) else "white"))
    return sorted(out, key=lambda box: (box.y, box.x))


def _in_order(boxes):
    """Boxes of one size as you read them: row by row, each from left to right."""
    rows = []
    for box in sorted(boxes, key=lambda box: box.y):
        if rows and box.y - rows[-1][0].y < 0.5 * box.h:
            rows[-1].append(box)
        else:
            rows.append([box])
    return [box for row in rows for box in sorted(row, key=lambda box: box.x)]


def _glyphs(part):
    """The letters in a piece of the picture, from left to right, as (x, y, mask)."""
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


def _level(img, top):
    """(difficulty, (left arrow, right arrow)), by the colour all three have. (None, None) if there is none of it."""
    part, s = img[top:], img.shape[1] / 1280
    best, found = 40 * s * s, (None, None)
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
        found = name, tuple((p[0] + p[2] // 2, y) for p in (row[0], row[-1]))
    return found


def read(img, title):
    """What is on the page. title: where CHOOSE GAME stands (a Hit)."""
    page, top = Page(), title.y + title.h
    boxes = _boxes(img, top)
    square = [box for box in boxes if 0.7 < box.w / box.h < 1.4 and box.y - top < 5 * title.h]
    if not square:
        return page
    page.games = sorted((box for box in square if box.like(square[0]) and abs(box.y - square[0].y) < 0.3 * box.h), key=lambda box: box.x)
    rest = [box for box in boxes if box.y > square[0].y + 0.5 * square[0].h]
    page.level, page.arrows = _level(img, square[0].y + square[0].h)
    groups = []
    for box in rest:
        for group in groups:
            if box.like(group[0]):
                group.append(box)
                break
        else:
            groups.append([box])
    groups = [group for group in groups if len(group) >= 3]
    if groups:
        page.nights = _in_order(max(groups, key=lambda group: (any(box.colour == "green" for box in group), len(group), -group[0].y)))
    wide = [box for box in rest if box.w > 1.7 * box.h and box not in page.nights
            and not any(other is not box and box.has(*other.center) for other in rest)
            and not (page.arrows and any(box.y < y < box.y + box.h for _, y in page.arrows))]
    votes = [box.center for box in wide if len(_glyphs(box.inside(img))) == 4]        # VOTE has four letters, Units has five
    page.vote = max(votes, key=lambda at: at[1], default=None)
    return page


def _numbered(img, nights):
    """(the boxes of the nights by their number, whether that is on all of them). If it isn't, their order has to do."""
    seen = {_number(_glyphs(box.inside(img))): box for box in nights}
    if None not in seen and len(seen) == len(nights):
        return seen, True
    return dict(enumerate(nights, 1)), False


def _are_nights(img, boxes):
    """Whether these are the nights, and not rewards: then their numbers go up from 1. Locked ones have none."""
    return sum(_number(_glyphs(box.inside(img))) == i for i, box in enumerate(boxes, 1)) >= 2


def chosen(img):
    """The night that the page with the votes says will be played, as {"game", "night", "level"}, or None when it can't
    (yet) be read. A level of None: Nightmare, or a colour it doesn't know."""
    h, w = img.shape[:2]
    for box in _boxes(img, int(0.2 * h)):
        if not (0.5 < box.w / box.h < 1.7 and abs(box.center[0] - w / 2) < 0.04 * w):
            continue
        game = _number(_glyphs(box.inside(img)))
        below = img[box.y + box.h + 3:box.y + int(2.6 * box.h), max(0, box.x - int(1.5 * box.w)):box.x + int(2.5 * box.w)]
        letters = _glyphs(below)
        if game is None or not letters:
            continue
        tall = max(glyph.shape[0] for _, _, glyph in letters)
        line = min(y + glyph.shape[0] for _, y, glyph in letters if glyph.shape[0] > 0.5 * tall)
        night = _number([letter for letter in letters if abs(letter[1] + letter[2].shape[0] - line) < 0.5 * tall])
        if night is not None:
            return {"game": CHRISTMAS.get(game, game), "night": night, "level": _level(img, box.y + box.h)[0]}
    return None


class Picker:
    """Picks one night in one window, a click at a time."""

    def __init__(self, want, before=None):
        """before: the one that was on this page until now. It may know that the difficulty is Nightmare: that is black, so
        it can't be seen."""
        self.want = want
        self.level = "Nightmare" if before is not None and before.black else None
        self.next_level = None                           # the difficulty the last click leads to
        self.arrows, self.shape = (before.arrows, before.shape) if before is not None else (None, None)
        self.green = self.clean = self.sure = False      # a night is picked; none was before its click; so this is the one
        self.open_at = None                              # since when the chosen game's half of the page is there
        self.step, self.tries, self.until = (None,), 0, 0.0
        self.spent, self.seen = 0.0, None                # seconds it has been at it, and when it was asked last
        self.clicks = Counter()                          # what it has clicked on
        self.failed = None                               # why it leaves this night to you

    def next(self, img, title, now):
        """Where to click now, or None to wait."""
        if img.shape != self.shape:                      # the window has another size now
            self.arrows, self.shape = None, img.shape
        page = read(img, title)
        kind, at, there = self._towards(img, page, now)
        step = kind, self.level, there
        self.spent += min(5, now - (self.seen or now))   # there can be minutes in which it isn't asked: you use the mouse
        self.seen = now
        over = self.spent > LIMIT_S or sum(self.clicks.values()) >= CLICKS
        if step != self.step:                            # something has changed: on with it
            self.step, self.tries, self.until = step, 0, now + (WAITS["look"] if at is None else SETTLE_S)
        if self.failed or now < self.until and (self.tries or not over):
            return None
        if at is None or self.tries >= TRIES or over:
            locked = " can't be picked. Is it unlocked on this account?"
            self.failed = {"game": f"Game {self.want['game']}{locked}", "level": f"{self.want['level']}{locked}",
                           "night": f"Night {self.want['night']}{locked}", "vote": "VOTE doesn't do anything.",
                           "missing": f"This game has no Night {self.want['night']}."}.get(kind, "can't read this page.")
            return None
        return at

    def clicked(self, now):
        """After every click it waits longer: on a slow computer the last one could just not be there yet."""
        kind = self.step[0]
        self.clean = kind == "night" and not self.green
        self.tries, self.clicks[kind] = self.tries + 1, self.clicks[kind] + 1
        self.until = now + WAITS[kind] * self.clicks[kind]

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
            return "look", None, "games"
        game = page.games[want["game"] - 1]
        if game.colour != "green":
            self.open_at, self.sure = None, False
            return "game", game.center, None
        self.open_at = now if self.open_at is None else self.open_at
        if page.level:
            self.level, self.arrows = page.level, page.arrows
        elif self.black or now - self.open_at >= ENDLESS_S and _are_nights(img, page.nights):       # nothing else is black
            self.level = "Nightmare"
        if self.level is None:                           # there is no difficulty on Endless, and no nights
            endless = page.vote and now - self.open_at >= ENDLESS_S
            return ("vote", page.vote, "endless") if endless else ("look", None, "game")
        if self.level != want["level"]:
            if self.arrows is None:
                return "look", None, "game"
            steps = (LEVELS.index(want["level"]) - LEVELS.index(self.level)) % len(LEVELS)
            self.next_level = LEVELS[(LEVELS.index(self.level) + (1 if steps <= 2 else -1)) % len(LEVELS)]
            return "level", self.arrows[1 if steps <= 2 else 0], "game"
        self.green = any(box.colour == "green" for box in page.nights)
        nights, read = _numbered(img, page.nights)
        box = nights.get(want["night"])
        if box is not None and (box.colour == "green" or read):
            self.sure = box.colour == "green"
        else:                                            # the green one may not be in its place: there are rewards now, too
            self.sure = self.green and (self.sure or self.clean)
        if self.sure:
            return ("vote" if page.vote else "look"), page.vote, "night"
        if box is None:
            return "missing" if page.nights else "look", None, "level"
        return "night", box.center, "level"
