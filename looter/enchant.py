"""Auto enchant. On the game's Enchant page every press of ENCHANT costs a Soul, and by chance the unit there gets another enchant. This presses it
until that is one of those you have chosen, or until your Souls run out or as many are gone as you allow.

It begins only when you press Start with that page open and a unit on it. It presses nothing but ENCHANT, and YES when the game asks whether a rare
one may go: right beside those, Souls are sold for Robux. A good one that is rolled away is gone. So it never presses before it knows what came of the
press before, and when it can't read what the unit has now, it stops."""
import functools
import math
from dataclasses import dataclass

import cv2
import numpy as np

from .vision import DOTS, LETTERS, Hit

# How often each of them comes, in percent, by the game's own list. This is how the page writes them
CHANCES = {"Damage I": 16.99, "Range I": 16.99, "Speed I": 16.893, "Damage II": 9.709, "Range II": 9.709, "Speed II": 9.709, "Damage III": 5.825,
           "Range III": 5.825, "Speed III": 5.825, "Withered": 0.971, "Boss Killer": 0.971, "Puppet's Nightmare": 0.485, "Shadow": 0.097}
NONE, LONG = "None", "Puppet's Nightmare"       # a unit without one, and the only name that can stand in two lines
ASKS = 1                                # percent: before one that is as rare as that goes, the game asks

# Where things are on the page, in pixels of a window of 1024 x 576, from the middle of the ENCHANT button. The page keeps its shape in other windows.
# An update of the game can move all of it, as the one of December 26 did. Then it still finds the title, and says that it can't read the rest
BUTTON, TITLE, TITLED = (151, 37), (-105, -132.5), (139, 39)
PRESS = 62, 0                           # it is pressed beside its text, so that the mouse doesn't lie on top of that
NAME, SOULS = (-228.6, 58.3), (-84.2, -79.6)                # the middle of the enchant's name, and where the number of your Souls ends
UNIT, CALLED = (-228.8, -6.4, 74, 74), (1, -32.7, 184, 22)  # the picture of the unit, and its name
NOBODY = 1, -34.5, 184, 34              # there it says No Tower Selected, in one line or in two
AUTO = 0, 60, 152, 33                   # the game's own auto enchant. While that rolls it is red and says STOP ENCHANTING
ROLLED = -95, 97, 330, 40               # "Successfuly Rolled Enchant!", in green, for a second after each roll. It is somewhere in there
NO, YES, ASKED = (-168, 76), (-39, 76), (70, 66)            # the answers to "Are you sure?", and how far from there they can be
SIZE, TITLES, NAMED, NUMBER = 11.8, 14.9, 15.1, 15.9        # how wide the letters are in ENCHANT, ENCHANTS, the enchant's name and the number, at most:
SIZES = np.geomspace(1.05, 0.85, 14)    # the game rounds that down, and on a phone in steps of several pixels

FINE = 2                                # a dot of a letter is compared at so many points across and down
SLACK = 2                               # a line can be so many dots beside its place
DARK = 60                               # letters are brighter than that
LIKE, EACH, CLEAR = 0.68, 0.45, 0.1     # so much a line looks like a text that it is, all of it and each letter, and so much less like any other
DIGIT, OTHER = 0.6, 0.05                # so much a digit does, and so much less it looks like the next one
FONT = {**dict(zip(LETTERS, DOTS)), " ": np.zeros((8, 8), np.float32),
        "'": np.unpackbits(np.frombuffer(bytes.fromhex("3030200000000000"), np.uint8)).reshape(8, 8).astype(np.float32)}
SAME = 14                               # grey levels: two looks at the same unit differ by less


def takes(names):
    """How many Souls it takes until one of these comes: (on average, what is enough in nine of ten cases). None without any."""
    chance = min(sum(CHANCES[name] for name in names) / 100, 0.999)
    if not chance:
        return None
    many = 1 / chance, math.log(0.1) / math.log(1 - chance)
    return _rounded(many[0]), _rounded(many[1]) if many[1] >= 20 else math.ceil(many[1])


def how_many(names):
    """That as a sentence."""
    usual, nine = takes(names)
    return f"about {usual:,} Soul{'s' * (usual != 1)} on average, and 9 times out of 10 at most {nine:,}"


def advice(names):
    """What the page for the settings says about the ones that are chosen there."""
    if not names:
        return "Choose the enchants you want. As long as there is none, it never presses ENCHANT."
    says = how_many(names)
    return f"{says[0].upper()}{says[1:]}, for one of these."


def _rounded(many):
    """With two digits that count: it is a matter of luck."""
    more = 10 ** max(0, len(str(round(many))) - 2)
    return max(1, round(many / more) * more)


# ---------------------------------------------------------------- what is on the page

@dataclass
class Page:
    button: Hit                         # ENCHANT
    name: str                           # what the unit has now: one of CHANCES, or "None". None if that can't be read
    souls: int                          # how many you have. None if that can't be read
    unit: object                        # what the unit looks like, to tell it from another one. None without a unit
    rolled: bool                        # whether it says that there was a roll just now
    auto: bool = False                  # whether the game rolls by itself. ENCHANT does nothing then


@functools.lru_cache(2000)
def _shape(text, soft=0.0, beside=8):
    """What a text looks like, with so many free dots on both sides of it, and a free row of them above and below. soft: how blurred it is."""
    dots = np.pad(np.hstack([FONT[letter] for letter in text]), ((1, 1), (beside, beside)))
    dots = np.kron(dots, np.ones((FINE, FINE), np.float32))
    return cv2.GaussianBlur(dots, (0, 0), soft * FINE) if soft else dots


def _soft(size):
    """Letters that are only so many pixels wide have no sharp edges."""
    return round(0.35 * 8 / size, 1) if size < 16 else 0.0


def _strip(light, x, y, size, many):
    """That line of the picture, with `many` letters of so many pixels: its middle is at (x, y). Each dot of them becomes FINE points."""
    step, wide, high = size / 8 / FINE, FINE * (8 * many + 2 * SLACK), FINE * (10 + 2 * SLACK)
    x0, y0 = x - wide / 2 * step, y - high / 2 * step
    left, top, several = max(0, int(x0) - 3), max(0, int(y0) - 3), max(1, round(step))
    part = light[top:max(top, int(y0 + high * step) + 4), left:max(left, int(x0 + wide * step) + 4)]
    if min(part.shape) < 4:
        return np.zeros((high, wide), np.float32)
    way = np.array([[step, 0, x0 - left + step / 2 - 0.5], [0, step, y0 - top + step / 2 - 0.5]])
    return cv2.warpAffine(cv2.blur(part, (several, several)) if several > 1 else part, way, (wide, high),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)


def _even(strip):
    """What is bright there becomes 1, whatever its colour: the names go from one colour to another."""
    return strip / np.maximum(cv2.dilate(strip, np.ones((2 * len(strip) + 1, 12 * FINE + 1), np.uint8)), DARK)


def _alike(a, b):
    """How much each of these pictures is like the one next to it in the other row, -1 to 1."""
    a, b = (one.reshape(len(one), -1) - one.reshape(len(one), -1).mean(axis=1, keepdims=True) for one in (a, b))
    return (a * b).sum(axis=1) / np.maximum(1e-3, np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))


def _likes(strip, text, size):
    """(how much the middle of that strip looks like a text, how much each of its letters does)"""
    like, none = _shape(text, _soft(size)), np.zeros(1)
    beside = (strip.shape[1] - like.shape[1]) // 2 - FINE * SLACK
    part = strip[:, beside:strip.shape[1] - beside] if beside > 0 else strip
    if part.shape[1] < like.shape[1] or part.std() < 0.05:
        return 0.0, none
    _, much, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(part, like, cv2.TM_CCOEFF_NORMED))
    if much < LIKE - 0.1:
        return much, none
    wide, letters = 8 * FINE, [i + 1 for i, letter in enumerate(text) if letter not in " '"]
    there = part[y:y + like.shape[0], x:x + like.shape[1]]
    return much, _alike(*(np.stack([one[:, i * wide:(i + 1) * wide] for i in letters]) for one in (there, like)))


def _find(light, text, sizes):
    """(how much it looks like that text, the middle of it, how wide its letters are) at the best place in that part of a picture."""
    best = 0.0, (0, 0), 0.0
    for size in sizes:
        more, like = 8 * FINE / size, _shape(text, _soft(size), 2)
        part = cv2.resize(light, None, fx=more, fy=more, interpolation=cv2.INTER_AREA if more < 1 else cv2.INTER_LINEAR).astype(np.float32)
        if part.shape[0] < like.shape[0] or part.shape[1] < like.shape[1]:
            continue
        _, much, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(part, like, cv2.TM_CCOEFF_NORMED))
        if much > best[0]:
            best = much, ((x + like.shape[1] / 2) / more, (y + like.shape[0] / 2) / more), size
    return best


def _name(light, x, y, s):
    """Which enchant it says there, or None when that isn't sure: maybe an update has brought a new one."""
    much, each = dict.fromkeys((NONE, *CHANCES), 0.0), dict.fromkeys((NONE, *CHANCES), 0.0)

    def tried(name, *how):
        if min(one[0] for one in how) > much[name]:
            much[name], each[name] = min(one[0] for one in how), min(one[1].min() for one in how)

    for size in NAMED * s * SIZES:
        strip = _even(_strip(light, x, y, size, 13))
        for name in much:
            if name != LONG:
                tried(name, _likes(strip, name, size))
    first, second = LONG.split()
    for size in NAMED * s * np.geomspace(1, 0.65, 24) if max(much.values()) < LIKE else ():          # it is too long for the letters of the others
        tried(LONG, _likes(_even(_strip(light, x, y, size, 20)), LONG, size))
        tried(LONG, *(_likes(_even(_strip(light, x, y + way * 0.58 * size, size, 11)), line, size) for way, line in ((-1, first), (1, second))))
    best, other = sorted(much, key=much.get)[:-3:-1]
    return best if much[best] >= LIKE and each[best] >= EACH and much[best] - much[other] >= CLEAR else None


def _number(light, x, y, s, most=7):
    """The number that ends at x, or None when one of its digits isn't sure."""
    best, wide = (0.0, ()), 8 * FINE
    for size in NUMBER * s * SIZES:
        strip = _strip(light, x - most / 2 * size, y, size, most)
        strip, like = strip / max(2 * DARK, strip.max()), [_shape(digit, _soft(size), 0)[FINE:-FINE] for digit in "0123456789"]
        found, top, left, room = [], FINE * (1 + SLACK), strip.shape[1] - FINE * SLACK - wide, FINE * SLACK
        while left >= room:                             # from the last digit on. Each stands right beside the one before
            part = strip[max(0, top - room):top + wide + room, left - room:left + wide + room]
            fits = np.stack([cv2.matchTemplate(part, one, cv2.TM_CCOEFF_NORMED) for one in like])
            dy, dx = np.unravel_index(fits.max(axis=0).argmax(), fits.shape[1:])
            found.append(fits[:, dy, dx])
            top, left, room = max(0, top - room) + dy, left - room + dx - wide, 1
            if left < 0 or strip[top:top + wide, left + FINE:left + wide - FINE].max() < 0.25:
                break                                   # there is nothing before that one
        if found and np.mean([one.max() for one in found]) > best[0]:
            best = np.mean([one.max() for one in found]), found
    if not best[1] or not all(one.max() >= DIGIT and one.max() - np.sort(one)[-2] >= OTHER for one in best[1]):
        return None
    return int("".join(str(one.argmax()) for one in best[1][::-1]))


def _says(light, text, x, y, size, hidden=0):
    """Whether that text stands there. hidden: so many of its letters can be behind the mouse."""
    much, each = max((_likes(_even(_strip(light, x, y, one, len(text) + 2)), text, one) for one in size * SIZES), key=lambda one: one[0])
    return much >= LIKE - 0.1 and (each < EACH).sum() <= hidden


def _title(img):
    """The white box with ENCHANTS in it, or None."""
    h, w = img.shape[:2]
    left, top = int(0.3 * w), int(0.1 * h)
    part = img[top:int(0.6 * h), left:int(0.7 * w)]
    white = cv2.inRange(part, (150, 150, 150), (255, 255, 255))
    for x, y, wide, high, much in cv2.connectedComponentsWithStats(white, connectivity=8)[2][1:].tolist():
        if wide < 60 or not 0.75 < wide / high / (TITLED[0] / TITLED[1]) < 1.35 or much > 0.5 * wide * high:
            continue
        s = min(wide / TITLED[0], high / TITLED[1])
        if _says(part[y:y + high, x:x + wide].max(axis=2), "ENCHANTS", wide / 2, high / 2 + 2 * s, TITLES * s):
            return Hit(left + x, top + y, wide, high, 1.0)
    return None


def is_open(img):
    """Whether that page is there, even when it can't be read: its button is behind something, or an update of the game has changed it."""
    return _title(img) is not None


def _part(img, x, y, sx, sy, place):
    """That part of the page: (its middle, its size)."""
    cx, cy, w, h = place
    x0, y0 = max(0, round(x + (cx - w / 2) * sx)), max(0, round(y + (cy - h / 2) * sy))
    return img[y0:max(y0, round(y + (cy + h / 2) * sy)), x0:max(x0, round(x + (cx + w / 2) * sx))]


def read(img):
    """What the Enchant page says, or None when it isn't there or its button is behind something."""
    title = _title(img)
    if title is None:
        return None
    tx, ty, wide, high = title.x + title.w / 2, title.y + title.h / 2, title.w / TITLED[0], title.h / TITLED[1]
    left, right = (max(0, round(tx + (way * BUTTON[0] - TITLE[0]) * wide)) for way in (-1, 1))
    top, bottom = (max(0, round(ty + (way * 2 * BUTTON[1] - TITLE[1]) * high)) for way in (-1, 1))
    b, _, r = cv2.split(img[top:bottom, left:right])
    blue = cv2.inRange(b, 140, 255) & cv2.inRange(cv2.subtract(b, r), 90, 255)
    for x, y, w, h, much in cv2.connectedComponentsWithStats(blue, connectivity=8)[2][1:].tolist():
        if not 0.08 < much / (w * h) < 0.6:
            continue
        button = Hit(left + x, top + y, w, h, 1.0)
        x, y = button.x + w / 2, button.y + h / 2
        sx, sy = (x - tx) / -TITLE[0], (y - ty) / -TITLE[1]        # the button can be a bit larger while the mouse is on it
        if not (0.85 < sx * BUTTON[0] / w < 1.12 and 0.85 < sy * BUTTON[1] / h < 1.12):
            continue
        x0, y0, s = max(0, int(x - 345 * sx)), max(0, int(y - 165 * sy)), min(sx, sy)
        there = img[y0:int(y + 120 * sy), x0:int(x + 100 * sx)]
        light, x, y = there.max(axis=2), x - x0, y - y0
        if not _says(light, "ENCHANT", x, y, SIZE * s, hidden=3):
            continue
        green, red = (_part(there, x, y, sx, sy, place) for place in (ROLLED, AUTO))
        return Page(button, _name(light, x + NAME[0] * sx, y + NAME[1] * sy, s), _number(light, x + SOULS[0] * sx, y + SOULS[1] * sy, s),
                    _unit(there, light, x, y, sx, sy), _coloured(green, 1) > 0.02, _coloured(red, 2, 150) > 0.06)          # gold is reddish, too
    return None


def _coloured(img, which, by=70):
    """How much of that part is green (1) or red (2): so much brighter than the other two colours."""
    if not img.size:
        return 0.0
    this, one, other = (img[..., i].astype(np.int16) for i in (which, (which + 1) % 3, (which + 2) % 3))
    return ((this > 130) & (this - np.maximum(one, other) > by)).mean()


def _unit(img, light, x, y, sx, sy):
    """What the unit there looks like, and its name does: numbers to compare. None if none is chosen."""
    picture, called = _part(img, x, y, sx, sy, UNIT), _part(light, x, y, sx, sy, CALLED)
    if not picture.size or not called.size or _find(_part(light, x, y, sx, sy, NOBODY), "Tower", min(sx, sy) * np.geomspace(8, 16, 18))[0] > LIKE:
        return None
    return [cv2.resize(one, size, interpolation=cv2.INTER_AREA).astype(np.float32) for one, size in ((picture, (12, 12)), (called, (46, 6)))]


def same_unit(a, b):
    if a is None or b is None:
        return False
    picture, called = (np.abs(one - other) for one, other in zip(a, b))
    parts = np.sort(picture.mean(axis=2), axis=None)    # a quarter of it can be behind something, like the button that takes the enchant off
    return parts[:len(parts) * 3 // 4].mean() < SAME and called.mean() < SAME


def asks(img, button):
    """YES, when the game asks whether you are sure, or None. button: where ENCHANT was before that. The question lies on top of it."""
    s, (x, y) = button.w / BUTTON[0], button.center
    x0, y0 = max(0, round(x + (NO[0] - ASKED[0]) * s)), max(0, round(y + (NO[1] - ASKED[1]) * s))
    part = img[y0:round(y + (YES[1] + ASKED[1]) * s), x0:round(x + (YES[0] + ASKED[0]) * s)]
    if min(part.shape[:2]) < 10:
        return None
    light, half = part.max(axis=2), part.shape[1] // 2
    much, (yx, yy), size = _find(light[:, half:], "YES", s * np.geomspace(10, 34, 26))
    if much < LIKE:
        return None
    like, (nx, ny), _ = _find(light[:, :half], "NO", size * np.linspace(0.9, 1.1, 7))
    if like < LIKE or abs(yy - ny) > size:
        return None
    there = [part[max(0, int(cy - size)):int(cy + size), max(0, int(cx - 2 * size)):int(cx + 2 * size)] for cx, cy in ((half + yx, yy), (nx, ny))]
    if _coloured(there[0], 1) < 0.02 or _coloured(there[1], 2) < 0.02:
        return None
    return Hit(round(x0 + half + yx - 1.5 * size), round(y0 + yy - size / 2), round(3 * size), round(size), float(much))


# ---------------------------------------------------------------- rolling

PRESS_S, SURE_S = 1.2, 1.0              # the button ignores what comes sooner after a press, and YES what comes sooner after the question
AGAIN_S, VAIN = 10.0, 3                 # nothing has come of a press for so long: it presses again, so often in a row
SETTLES_S, LATE_S = 0.7, 2.0            # the Souls are gone for so long, and the name is still the same: then that has come once more. The second one
#                                         is for when the page doesn't say that there was a roll
UNREAD_S = 4.0                          # so long something can be in the way of what it has to read
AWAY_S, YOURS_S = 3.0, 60.0             # the page isn't there for so long: you have closed it. With a question on it that it left to you, for so long
ASKS_YOU = "Press YES yourself"
TELLS = 25                              # Souls: so often it says how far it is


class Enchanter:
    """One go at it: from when you press Start until it has come to an end."""

    def __init__(self, page, want, most, say, now):
        self.want, self.most, self.say = [name for name in CHANCES if name in want], most, say
        least = min(CHANCES[name] for name in self.want)
        self.keeps = {name for name, chance in CHANCES.items() if name in self.want or chance < least}
        self.over = self.wrong = None                  # how it has ended, in a few words, and what a report says if that wasn't as it should be
        self.button, self.unit = page.button, page.unit
        self.name, self.souls, self.spent = None, None, 0            # what the unit has, and your Souls, as far as that is sure
        self.seen, self.seen_at = None, now            # the last look at the page, and when that was
        self.agrees = False                            # whether the look before says the same
        self.unread_at = self.other_at = None          # since when it can't read something, or there is another unit
        self.waits, self.pressed_at, self.vain = False, -PRESS_S, 0            # for what came of the last press
        self.fell_at = self.changed_at = None          # since when the Souls are fewer, and the name is another one, after that press
        self.green = False                             # the page still says that there was a roll, and means the one before
        self.sure, self.asked_at, self.yes_at, self.nods = None, None, -AGAIN_S, 0                # nods: how often in a row it has pressed YES

    def look(self, page, sure, now):
        """What has come of it. page: what the page says now, None if it isn't there. sure: YES, if the game asks whether you are sure."""
        self.sure = sure
        if page or sure:
            self.seen_at = now
        if self.over:
            return
        if sure:
            self.agrees, self.asked_at = False, self.asked_at or now
            if not self.rare() or self.name in self.keeps:
                self._ends("Can't read the enchant", f"the game says that this enchant is rare, but it takes it for {self.name}. So it rolls no more, "
                                                     "and leaves the question to you", "the game asks before an enchant goes that isn't rare")
            return
        self.asked_at = None
        if page is None:
            self.agrees = False
            if self.waits and self.rare() and now - self.seen_at > AWAY_S - 1:
                self._ends(ASKS_YOU, "it can't see the answers to the game's question whether you are sure, so press YES yourself and then "
                                                 "Start again", "can't find YES when the game asks before a rare enchant goes")
            return
        if page.auto:
            self._ends("The game rolls", "the game's own auto enchant is on, so it leaves that to the game. To roll with this app, press STOP ENCHANTING "
                                         "there first, and then Start again")
            return
        self.button, before, self.seen = page.button, self.seen, page
        self.agrees = before is not None and (before.name, before.souls) == (page.name, page.souls)
        if self._is_wrong(page, now) or not self.agrees:
            return
        self._count(page, now)
        if not self.waits and self.name is not None:
            self._decide()

    def _is_wrong(self, page, now):
        """Whether there is something that it doesn't know, or another unit. That can be over in a moment."""
        self.unread_at = (self.unread_at or now) if page.name is None or page.souls is None else None
        self.other_at = (self.other_at or now) if not same_unit(page.unit, self.unit) else None
        if self.other_at is not None and now > self.other_at:
            self._ends("Another unit", f"there is another unit on the page now{self._after()}, so it stops. To roll for that one, press Start again")
        elif self.unread_at is not None and now - self.unread_at > UNREAD_S:
            what = "the enchant" if page.name is None else "your Souls"
            self._ends(f"Can't read {what}", f"it can't read {what} on that page{self._after()}, so it stops before it rolls something good away",
                       f"can't read {what}")
        return self.over or self.unread_at is not None or self.other_at is not None

    def _count(self, page, now):
        """How many Souls are gone, and whether it is known what the last press has brought: the game shows both, one right after the other."""
        if self.souls is not None and page.souls < self.souls:
            before, self.spent = self.spent, self.spent + self.souls - page.souls
            self.fell_at = now
            if self.spent // TELLS > before // TELLS:
                self.say(f"{self.spent} Souls so far, {page.souls} left")
        self.souls = page.souls                        # more of them: you have bought some
        self.green = self.green and page.rolled
        if not self.waits:
            self.name = page.name
            return
        self.changed_at = (self.changed_at or now) if page.name != self.name else None
        fell, changed = (math.inf if at is None else now - at for at in (self.fell_at, self.changed_at))
        there = self.fell_at is not None and (self.changed_at is not None or page.rolled and not self.green
                                              or fell >= (SETTLES_S if page.rolled else LATE_S))
        if there or self.changed_at is not None and changed >= LATE_S:
            self.name, self.waits, self.vain, self.nods, self.yes_at = page.name, False, 0, 0, -AGAIN_S

    def _decide(self):
        """Whether that was it."""
        souls = f"{self.spent} Soul{'s' * (self.spent != 1)}"
        if self.name in self.keeps:
            self._ends(f"Got {self.name}", f"got {self.name} after {souls}" + (
                "" if self.name in self.want else ". You didn't choose that one, but it is rarer than those, so it stays") if self.spent else
                f"this unit has {self.name} already, so it rolls nothing. To roll on, press ENCHANT once yourself, and then Start")
        elif self.souls == 0:
            self._ends("No Souls left", f"no Souls left{self._after()}, and none of what you chose has come" if self.spent else "you have no Souls to roll with")
        elif self.most and self.spent >= self.most:
            self._ends(f"Spent {souls}", f"spent {souls}, as many as you allow, and none of what you chose has come")

    def _after(self):
        return f" after {self.spent} Soul{'s' * (self.spent != 1)}" if self.spent else ""

    def _ends(self, how, line, wrong=None):
        self.over, self.wrong, self.waits = how, wrong, False
        self.say(line)

    def next(self, now):
        """Where to press now, or None. pressed() has to be told when that is done."""
        if self.over:
            return None
        if self.sure is not None:
            if now - self.asked_at < SURE_S or now - self.yes_at < AGAIN_S:              # it may stay until the server has answered
                return None
            if self.nods >= VAIN:
                self._ends(ASKS_YOU, f"YES does nothing, it has pressed it {VAIN} times in a row. So press it yourself and then Start again",
                           "YES does nothing")
                return None
            return self.sure.center
        if not self.agrees or self.seen_at < self.pressed_at or now - self.pressed_at < (AGAIN_S if self.waits else PRESS_S):
            return None
        if self.waits and self.vain >= VAIN:
            self._ends("ENCHANT does nothing", f"ENCHANT does nothing, it has pressed it {VAIN} times in a row", "ENCHANT does nothing")
            return None
        (x, y), s = self.button.center, self.button.w / BUTTON[0]
        return round(x + PRESS[0] * s), round(y + PRESS[1] * s)

    def pressed(self, now):
        if self.sure is not None:
            self.nods, self.yes_at, self.pressed_at = self.nods + 1, now, now            # the roll only begins now
            return
        self.vain, self.waits, self.pressed_at = self.vain + 1, True, now
        self.fell_at = self.changed_at = None
        self.green = self.seen.rolled

    def rare(self):
        """Whether the game asks before what the unit has now goes."""
        return CHANCES.get(self.name, 100) <= ASKS

    def gone(self, now):
        """Whether the page has been closed."""
        return now - self.seen_at > (YOURS_S if self.over == ASKS_YOU else AWAY_S)

    def closed(self):
        if not self.over:
            self.say(f"the Enchant page was closed{self._after()}, so it has stopped rolling")

    def state(self):
        return self.over or "Enchanting" + (f", {self.spent} Soul{'s' * (self.spent != 1)}" if self.spent else "")

    def story(self):
        """How it stands, for a report."""
        return [f"enchanting: wants {', '.join(self.want)}; the unit has {self.name}; {self.souls} Souls, {self.spent} spent, "
                f"{self.vain} presses without an answer; {self.over or 'goes on'}"]
