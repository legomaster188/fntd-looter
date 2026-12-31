"""A phone for the tests: `Bridge` is what the app's Java part is for the macro, and on the screen there is a saved picture or a match
on the practice map, with the game's buttons where a Galaxy A55 has them."""
import importlib
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

import shapes
from looter import vision
from practice import Christmas, Endless, Practice

SHOTS = Path(__file__).resolve().parent / "phone"
PARTS = ("android", "bot", "camera", "config", "enchant", "endless", "inputs", "layout", "lobby", "maps", "phone", "picker", "plans", "reports", "ring", "runner",
         "system", "touch", "vision")
LEFT_OUT = "windows", "mac", "ui", "updates"            # see android/app/build.gradle
SIZE, POINT = (1561, 720), 1.875                        # an A55's screen when it is made 720 high, and one of its points there
CHAT = 0.05, 0.165, 0.415, 0.63                         # where Roblox's chat is while it is open
SIDE, TOP = 59, 109                                     # Roblox keeps so much free beside the camera's hole, and at the top


def _gone(*_, **__):
    raise cv2.error("Implementation has been removed due original code license conflict/issues")


def _only_ransac(at, to, lens, how, *more, real=cv2.findEssentialMat):
    assert how == cv2.RANSAC, "on a phone the others can end the whole app"
    try:
        return real(at, to, lens, how, *more)
    except cv2.error:                                   # since 5.1 it gives up when five of the points can't tell it. The one on phones tries five others
        return real(at, to, lens, cv2.USAC_DEFAULT, *more)


def _never_so_narrow(do):
    """On the processor of a phone these have code of their own, and with a picture one pixel wide that reads on and on beside it. A PC doesn't."""
    def does(img, *more, **names):
        assert img.shape[1] != 1 or img.dtype != np.uint8, "on a phone this ends the whole app"
        return do(img, *more, **names)
    return does


# the app has OpenCV 4.5.1. This is what isn't in it, or doesn't work there
OLDER = {"createLineSegmentDetector": _gone, "findEssentialMat": _only_ransac,
         **{name: _never_so_narrow(getattr(cv2, name)) for name in ("dilate", "erode", "morphologyEx")}}


@contextmanager
def on_android(home):
    """The package as it is on a phone. It finds out where it runs while it gets imported, so that is done once more for this."""
    mine = lambda: [name for name in sys.modules if name.split(".")[0] == "looter"]
    before, had = {name: sys.modules.pop(name) for name in mine()}, os.environ.get("HOME")
    sys.getandroidapilevel, os.environ["HOME"] = lambda: 36, str(home)
    sys.modules.update({"looter." + name: None for name in LEFT_OUT})          # so nothing can import them
    try:
        with mock.patch.multiple(cv2, **OLDER):
            with mock.patch.object(sys, "platform", "linux"):          # as on a phone. This part goes by it, also when the tests run on Windows
                importlib.import_module("looter.system")
            app = SimpleNamespace(**{name: importlib.import_module("looter." + name) for name in PARTS})
            app.reports.ADDRESS = ""                    # no test ever reaches the real receiver,
            app.phone.Mail.TRIES = 0,                   # or leaves one behind that tries it again later: by then another test runs, with its own clock
            yield app
    finally:
        del sys.getandroidapilevel
        os.environ.pop("HOME") if had is None else os.environ.update(HOME=had)
        for name in mine():
            del sys.modules[name]
        sys.modules.update(before)


def play(app, monkeypatch, world, seconds, until=lambda: False, christmas=False, slow=0.0, **settings):
    """Plays so long there, or until something is reached. slow: how long the phone takes to read a picture."""
    monkeypatch.setattr(time, "sleep", world.advance)
    monkeypatch.setattr(time, "monotonic", lambda: world.now)
    if not hasattr(world, "runner"):
        world.said, world.bridge = [], Bridge(world, getattr(world, "point", POINT), slow=slow)
        app.android.begin(world.bridge)
        world.runner = app.runner.Runner({**app.config.DEFAULTS, **settings}, lambda who, text: world.said.append((round(world.now, 1), text)))
        world.runner.refresh()
        world.bot = world.runner.bots[app.android.GAME.hwnd]
        world.bot.christmas = christmas
        world.runner.toggle()
    end = world.now + seconds
    while world.now < end and not until():
        world.runner.turn()
        world.runner._rest()
    slips = [text for _, text in world.said if re.match(r"\w+ failed: \w+: ", text)]
    assert not slips, (slips, world.said)               # the macro goes on after a mistake of its own, so nothing else would show it
    return world


def shot(name):
    return cv2.imread(str(SHOTS / f"{name}.jpg"))


def event(img, size):
    """Roblox's Join Event in front, as wide as on a PC in Roblox's points, and as high as there is room for, less 84 of them.
    (the picture, where its X is, where the box is)"""
    piece = cv2.imread(str(SHOTS.parent / "screens" / "match_popup_over_end.jpg"))[178:600, 440:840]
    piece = np.vstack([piece[:280 - max(0, 422 - round(img.shape[0] / size - 84))], piece[280:]])
    piece = cv2.resize(piece, None, fx=size, fy=size, interpolation=cv2.INTER_LINEAR)
    (h, w), (high, wide), out = img.shape[:2], piece.shape[:2], img.copy()
    x, y = (w - wide) // 2, round((h + 58 * size - high) / 2)
    out[y:y + high, x:x + wide] = piece[:h - y]
    return out, (x + 42 * size, y + 24 * size), (x, y, x + wide, y + high)


class Picture:
    """One as it comes from Java: four bytes for each pixel, and maybe some more at the end of each line."""

    def __init__(self, img, left=0, top=0, age=0, more=0, over=""):
        self.high, self.wide = img.shape[:2]
        self.over = over
        self.left, self.top, self.age, self.row = left, top, age, 4 * self.wide + more
        lines = np.full((self.high, self.row), 7, np.uint8)
        lines[:, :4 * self.wide] = cv2.cvtColor(img, cv2.COLOR_BGR2RGBA).reshape(self.high, -1)
        self.pixels = lines.tobytes()


class Bridge:
    """Does what the macro asks for, in a world that has a clock (`now`, `advance`), a picture (`frame`), and minds taps (`on_tap`)
    and swipes (`on_swipe`)."""
    APART, LATE = 0.34, 0.03                            # Android allows three pictures a second, and each takes a moment

    def __init__(self, world, point=POINT, left=0, top=0, more=0, slow=0.0):
        self.world, self.point, self.place, self.slow = world, point, (left, top, more), slow      # so long it takes to read a picture
        self.done, self.lit, self.said = [], [], []     # what it was asked to do
        self.there = True                               # the game is in front
        self.yours, self.asked = -1e6, -1e6             # when the player touched it last, and when the last picture was taken
        self.cancels = 0                                # the player's finger gets in the way of so many of the next ones
        self.above = []                                 # what else is on the screen: (x0, y0, x1, y1), each in pixels of the screen
        self.unsure = False                             # nobody can tell where that can be seen

    def picture(self):
        if not self.there:
            return None
        self.world.advance(max(0.001, self.asked + self.APART - self.world.now))
        self.asked, img = self.world.now, self.world.frame()
        self.world.advance(self.LATE + self.slow)
        left, top, more = self.place
        return Picture(img, left, top, round(1000 * (self.LATE + self.slow)), more, self.over())

    def front(self):
        return self.there

    def covered(self, x, y):
        assert type(x) is int and type(y) is int
        return not self.there or any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in self.above)

    def over(self):
        return None if self.unsure or not self.there else " ".join(str(at) for one in self.above for at in one)

    def log(self):
        return "\n".join(line for line in self.said if isinstance(line, str))

    def touched(self):
        return round(1000 * (self.world.now - self.yours))

    def density(self):
        return self.point

    def awake(self, on):
        self.lit.append(on)

    def show(self, text, playing):
        self.said.append((text, playing))

    def note(self, text):
        self.said.append(text)

    def tap(self, x, y, ms):
        return self._touch(("tap", x, y), ms, self.world.on_tap)

    def swipe(self, x0, y0, x1, y1, ms):
        return self._touch(("swipe", x0, y0, x1, y1), ms, self.world.on_swipe)

    def walk(self, x0, y0, x1, y1, ms):
        assert ms < 60_000                              # Android allows no longer ones
        return self._touch(("walk", x0, y0, x1, y1), ms, lambda *at: self.world.on_walk(*at, ms / 1000))

    def _touch(self, what, ms, then):
        assert all(type(at) is int and at >= 0 for at in what[1:]) and type(ms) is int, what              # else Android throws an error
        self.world.advance(ms / 1000 + 0.02)
        if self.cancels:
            self.cancels, self.yours = self.cancels - 1, self.world.now
            return False
        if self.there:
            assert not self.covered(*what[1:3]), f"{what} is on something else"
            self.done.append(what)
            left, top, _ = self.place
            then(*(at - (top if i % 2 else left) for i, at in enumerate(what[1:])))
        return self.there


class Shown:
    """A screen with a saved picture. Every tap brings the next one, if there is one."""

    def __init__(self, *names):
        self.now, self.all = 100.0, [shot(one) if isinstance(one, str) else one for one in names]

    def advance(self, seconds):
        self.now += seconds

    def frame(self):
        return self.all[0]

    def on_tap(self, x, y):
        self.all = self.all[1:] or self.all

    def on_swipe(self, *at):
        pass

    def on_walk(self, *at):
        pass


# ---------------------------------------------------------------- a match
LETTERS = {**shapes.DOTS, ",": (0, 0, 0, 0, 0, 24, 24, 48)}
CARD = 66, 228, 434, 590                                # where the A55's pictures show these: x0, y0, x1, y1
PIECES = {"roblox": ("full", (85, 20, 372, 110)), "feedback": ("full", (1262, 16, 1490, 70)), "bar": ("full", (550, 598, 1011, 718)),
          "jump": ("full", (1198, 548, 1458, 686)), "corner": ("full", (0, 612, 146, 720)), "1x": ("full", (72, 556, 146, 626)),
          "1.5x": ("enemies", (72, 556, 146, 626)), "confirm": ("green", (164, 592, 435, 698)), "card_800": ("card_800", CARD),
          "card_1200": ("card_1200", CARD)}
HANGS = {"bar": 535.5, "1x": 554.4, "1.5x": 554.4, "corner": 646}               # as far down on an A55 these begin, or what they hang on
_cut = {}


def _piece(name, size):
    """size: how many times as large as on an A55. If those are two, as wide and as high."""
    if (name, size) not in _cut:
        source, (x0, y0, x1, y1) = PIECES[name]
        img = shot(source)
        img = cv2.resize(img, SIZE, interpolation=cv2.INTER_AREA)[y0:y1, x0:x1].copy()
        across, down = size if isinstance(size, tuple) else (size, size)
        _cut[name, size] = img if across == down == 1 else cv2.resize(img, None, fx=across, fy=down, interpolation=cv2.INTER_AREA if min(across, down) < 1 else cv2.INTER_CUBIC)
    return _cut[name, size]


class PhoneMap(Practice):
    """A match that only knows touches. side, top: so much is free on both sides, and at the top. point: a point of the screen in pixels.
    far: how many times as far as it should a swipe turns the camera. resting: whether Roblox's thumbstick still rests in its corner."""
    bar = 0.367
    PRICES = {"1": 5000, "2": 600, "3": 500, "4": 7500, "5": 1000}
    UPGRADES = {"1": (8000, 9500, 12000), "2": (800, 1200, 1500), "3": (750, 1200, 1400), "4": (9000, 12000, 15000), "5": (900, 1200, 1300)}
    does = {}                                           # what stands on the card of a unit from a slot, if that isn't what they do in the pictures

    def __init__(self, paths, size=SIZE, point=POINT, side=SIDE, far=1.0, caps=None, chatting=False, resting=False, **more):
        super().__init__(paths, size=size, **more)
        self.chatting, self.swallowed = chatting, []    # whether Roblox's chat is open, and the taps that went to it
        self.resting, self.left_at = resting, -9.0      # and when that went away
        self.point, self.side, self.top, self.far = point, side, 58 * point, far
        self.cap = caps or dict.fromkeys(self.PRICES, 9)
        self.broad, self.tall = (size[0] - 2 * side) / (SIZE[0] - 2 * SIDE), (size[1] - self.top) / (SIZE[1] - TOP)     # its room, in those of an A55
        self.speed, self.wrong = "1x", []               # what was tapped that shouldn't have been
        self.asked, self.sold = [], []                  # the units whose Sell was tapped, and the slots of those that are gone
        self.swiped, self.last = [], None               # every turn: how far, and where it began

    # ---- where things are
    def spot(self, x, y):
        """The place on this phone of what is there on an A55."""
        if y < TOP:                                     # Roblox's own buttons, and FEEDBACK
            return self.side + (x - SIDE) * self.point / POINT if x < SIZE[0] / 2 else self.w - self.side - (SIZE[0] - SIDE - x) * self.point / POINT, y * self.point / POINT
        return (self.side + (x - SIDE) * (self.w - 2 * self.side) / (SIZE[0] - 2 * SIDE),
                self.top + (y - TOP) * (self.h - self.top) / (SIZE[1] - TOP))

    def box(self, name):
        """(x, y, w, h) of one of its pieces."""
        x0, y0, x1, y1 = PIECES[name][1]
        x, y = self.spot((x0 + x1) / 2, (y0 + y1) / 2)
        img = _piece(name, self._size(name))
        if name in HANGS:                               # it hangs on a part of the height, and how far down it goes from there is up to its size
            y = self.spot(0, HANGS[name])[1] + ((y0 + y1) / 2 - HANGS[name]) * self._size(name)[1]
        return round(x - img.shape[1] / 2), round(y - img.shape[0] / 2), img.shape[1], img.shape[0]

    def _size(self, name):
        """How many times as wide and as high as on an A55. In the windows of PCs, that come in every shape between 0.83 and 2.5 to 1, the units'
        bar and the two buttons on the left have a part of the height, until that is too wide. A card has a part of the width and one of the height,
        so in a narrow window it is narrow and high. Nobody has seen Confirm there: here it does the same. The others are Roblox's: they go by points."""
        if name in HANGS:
            size = [min((1.22 if name == "bar" else 1.14) * self.broad, self.tall)] * 2
        else:
            size = (self.broad, self.tall) if name in ("card_800", "card_1200", "confirm") else [self.point / POINT] * 2
        return tuple(round(at, 3) for at in size)

    def hits(self, name, x, y, part=None):
        """Whether a tap there is on that piece, or on a part of it: x0, y0, x1, y1 on an A55."""
        left, top, w, h = self.box(name)
        x0, y0, x1, y1 = PIECES[name][1]
        a, b, c, d = part or (x0, y0, x1, y1)
        across, down = w / (x1 - x0), h / (y1 - y0)
        return left + (a - x0) * across <= x <= left + (c - x0) * across and top + (b - y0) * down <= y <= top + (d - y0) * down

    def _hud(self, x, y):
        """Where the map puts what it draws over itself: the base's bar and the red text are further down here."""
        if y < 200:
            return round(self.w / 2 + (x - 640) * self.k), round(self.spot(0, 214 if y == 177 else 152 + (y - 108) * 38 / 36)[1])
        return super()._hud(x, y)

    # ---- what it looks like
    def frame(self):
        img = super().frame()
        for name in ("roblox", "feedback", "jump", *([self._card()] if self.selected else []), *(["confirm"] if self.holding else []),
                     "bar", self.speed, "corner"):
            if name == "bar":
                self._stick(img)                        # it lies over all but those
            x, y, w, h = self.box(name)
            x0, y0 = max(0, x), max(0, y)
            part = img[y0:y + h, x0:x + w]
            part[:] = _piece(name, self._size(name))[y0 - y:y0 - y + part.shape[0], x0 - x:x0 - x + part.shape[1]]
        if self.selected:
            card, price = self._card(), self.costs(self.selected)
            lines = _in_lines(f"$ {price}", *self._size(card)) if price else ["MAX"]
            if lines != [card.replace("card_", "$ ")]:
                priced(img, lines, *self.box(card)[:2], self._size(card))
        self._write(img, _waves(f"Wave {self.wave}/{self.waves or '∞'}", min(16.9 * self.tall, 33.5 * self.broad)), 135, (255, 255, 255))
        if self.purse() is not None:
            self._write(img, _line(f"${self.purse():,}", 11.3 * self.tall), 207, (60, 235, 40))
        if self.chatting:                               # it lies on top of all that, and its button is filled
            x0, y0, x1, y1 = (round(part * s) for part, s in zip(CHAT, (self.w, self.h) * 2))
            img[y0:y1, x0:x1] = (img[y0:y1, x0:x1] * 0.35).astype(img.dtype)
            (x0, y0), (x1, y1) = (map(round, self.spot(*at)) for at in ((299.5, 46.7), (338.2, 82)))
            img[y0:y1, x0:x1] = 255
            for down in 0.28, 0.48:
                img[y0 + round(down * (y1 - y0)):y0 + round((down + 0.1) * (y1 - y0)), x0 + (x1 - x0) // 5:x1 - (x1 - x0) // 5] = 40
        return img

    def _stick(self, img):
        """Roblox's thumbstick: a grey ball in a dark disc. The first touch there takes it away, and for a moment that part of the screen is darker."""
        if self.resting:
            at, over = (round(self.side + 66 * self.point), round(self.h - 56 * self.point)), img.copy()
            for wide, light in (37, 0), (18, 255):
                cv2.circle(over, at, round(wide * self.point), (light,) * 3, -1)
            img[:] = cv2.addWeighted(over, 0.5, img, 0.5, 0)
        since = self.now - self.left_at
        if since < 0.6:
            x, y = self._sticks()
            img[y:, :x] = (img[y:, :x] * (1 - 0.42 * min(since, 0.6 - since) / 0.3)).astype(img.dtype)

    def _sticks(self):
        """Left of here and below here a touch belongs to that."""
        return round(self.side + 0.4 * (self.w - 2 * self.side)), round(self.top + (self.h - self.top) / 3)

    def _write(self, img, light, y, colour):
        """Letters (0 to 1) in the middle, that far down on an A55, with a black edge."""
        light = np.pad(light, 4)
        x0, y0 = round((self.w - light.shape[1]) / 2), round(self.spot(0, y)[1] - light.shape[0] / 2)
        part = img[y0:y0 + light.shape[0], x0:x0 + light.shape[1]]
        black = np.clip(3.5 - cv2.distanceTransform((light < 0.5).astype(np.uint8), cv2.DIST_L2, 5), 0, 1)
        part[:] = part * (1 - np.maximum(black, light))[..., None] + light[..., None] * colour

    def costs(self, u):
        return (*self.UPGRADES[u["slot"] if u["slot"] in self.UPGRADES else "2"], 0)[u["level"] - 1]

    def _card(self):
        return "card_800" if self.selected["level"] == 1 else "card_1200"

    # ---- what touches do
    def on_tap(self, x, y):
        self.last = x, y
        if self.resting and x < self._sticks()[0] and y > self._sticks()[1] and not any(self.hits(name, x, y) for name in ("bar", self.speed, "corner")):
            self.resting, self.left_at = False, self.now
        if self.hits("roblox", x, y, (290, 38, 348, 92)):
            self.chatting = not self.chatting
        elif self.chatting and CHAT[0] * self.w <= x <= CHAT[2] * self.w and CHAT[1] * self.h <= y <= CHAT[3] * self.h:
            self.swallowed.append((round(self.now), round(x / self.w, 2), round(y / self.h, 2)))
        elif self.selected and self.hits(self._card(), x, y):
            if self.hits(self._card(), x, y, (378, 246, 414, 292)):
                self.selected = None
            elif self.hits(self._card(), x, y, (88, 504, 190, 566)) and not self.hits(self.speed, x, y):
                self.on_key("E")
            elif self.waves is None and self.hits(self._card(), x, y, (310, 505, 411, 565)):
                self._sell()
            else:
                self.wrong.append(("card", x, y))
        elif self.holding and self.hits("confirm", x, y):
            if not self.free(self.to_floor(*self.cursor)):
                self.wrong.append(("confirm on red", *self.cursor))
            self.on_click()
        elif slot := next((str(n + 1) for n in range(5) if self.hits("bar", x, y, (569 + 84.5 * n, 606, 653 + 84.5 * n, 712))), None):
            self._take(slot, x, y)
        elif self.hits(self.speed, x, y):
            self.speed = "1.5x" if self.speed == "1x" else "1x"
        elif any(self.hits(name, x, y) for name in ("roblox", "feedback", "bar", "jump", "corner")):
            self.wrong.append(("button", x, y))
        elif self.holding:
            self.cursor = x, y                          # the one in hand goes there
        else:
            self.cursor, before = (x, y), self.selected
            self.on_click()
            self.selected = self.selected or before     # nobody knows yet whether a tap on the floor closes a card, so it doesn't

    def _take(self, slot, x, y):
        self.holding, self.selected = None if self.holding == slot else slot, None
        self.cursor = x, y

    def _sell(self):
        """Only on Endless anything is ever sold. The card closes at once, also when the game then refuses: somebody else's unit stays."""
        u = self.selected
        self.asked.append(u)
        if u.get("theirs"):
            self.selected = None
        else:
            self._sells()
            self.sold.append(u["slot"])

    def on_click(self):
        """The game takes a unit out of your hand when there isn't enough money for it."""
        short = self.holding and self.money < self.PRICES[self.holding]
        super().on_click()
        if short:
            self.holding = None

    def on_swipe(self, x0, y0, x1, y1):
        for name in ("roblox", "feedback", "bar", "jump", "corner", self.speed):
            if self.hits(name, x0, y0):
                return self.wrong.append(("swipe on a button", x0, y0))
        if x0 < 0.4 * self.w:
            return self.wrong.append(("walks", x0, y0))
        if not self.holding:
            before, self.cursor = self.selected, (x0, y0)
            self.on_click()                             # one that begins on a unit opens its card
            self.selected = self.selected or before
        angle = (x1 - x0) / self.point * self.far
        self.swiped.append((angle, x0, y0))
        if self.turns:
            self.yaw += angle * (1 + next(self.slip))


class PhoneEndless(PhoneMap, Endless):
    """The map of Endless on a phone. The first number is how the camera stands, as for Endless."""


class PhoneChristmas(PhoneMap, Christmas):
    """Christmas Endless on a phone. The first two numbers are where you stand, as for Christmas."""


def _letters_on(lines, across, down):
    """How large the letters on a card's button are there."""
    return min(18 * min(across, down), 81 * across / max(map(len, lines)), 23.5 * down / len(lines))


def _in_lines(text, across, down):
    """That text as the game writes it on a card's button of this size: $ gets a line of its own where the letters are larger then."""
    return max([text], text.split(), key=lambda lines: _letters_on(lines, across, down))


def priced(img, lines, x=CARD[0], y=CARD[1], size=1.0, wide=0.78):
    """Writes something else over the price on a card that begins at (x, y). There is no picture of one at its highest level on a phone, for
    example. wide: how wide its letters are, compared with those on a PC. There they nearly touch each other."""
    across, down = size if isinstance(size, tuple) else (size, size)
    a, b, c, d = (round(at * by) for at, by in zip((94 - CARD[0], 510 - CARD[1], 184 - CARD[0], 556 - CARD[1]), (across, down) * 2))
    part = img[y + b:y + d, x + a:x + c]
    part[:] = 14
    large = _letters_on(lines, across, down)
    for i, line in enumerate(lines):
        for j, letter in enumerate(line):
            one = shapes._written(letter, large)
            one = cv2.resize(one, (max(1, round(wide * one.shape[1])), one.shape[0]), interpolation=cv2.INTER_AREA)
            left = round(part.shape[1] / 2 + (j - len(line) / 2 + 0.5) * large - one.shape[1] / 2)
            top = round(part.shape[0] / 2 + (i - len(lines) / 2 + 0.5) * 1.45 * large - one.shape[0] / 2)
            there = part[top:top + one.shape[0], left:left + one.shape[1]]
            there[:] = np.maximum(there, (one[..., None] * (16, 250, 16)).astype(np.uint8))
    return img


# What stands on the open card of a unit that hits somebody, and of one that only makes others stronger. And more letters than the macro
# has to know, in rows of dots like those in vision.SMALL
HITS = "DAMAGE: 10 -> 12.5", "RANGE: 20 -> 22", "COOLDOWN: 0.5 -> 0.5", "TYPE: SINGLE"
BOOSTS = "DAMAGE BOOST: +16.5% -> +22.2%", "RANGE: 20 -> 20", "COOLDOWN: 1 -> 1", "TYPE: SUPPORT (DAMAGE BOOST)"
SMALL = {**vision.SMALL, **{c: np.array([[dot == "1" for dot in row] for row in rows.split()], np.float32) for c, rows in {
    "0": "0110 1001 1001 1001 0110", "1": "110 010 010 010 111", "2": "1110 0001 0110 1000 1111", "5": "1111 1000 1110 0001 1110",
    "6": "0110 1000 1110 1001 0110", "I": "1 1 1 1 1", ".": "0 0 0 0 1", "-": "000 000 111 000 000", ">": "100 010 001 010 100",
    "+": "000 010 111 010 000", "%": "11001 11010 00100 01011 10011", "(": "01 10 10 10 01", ")": "10 01 01 01 10"}.items()}}


def says(card, lines, lower=0):
    """Writes these four lines on the picture of an open card, as the game does it: each is as large as its room allows, in more than one
    line if that makes it larger. lower: by so many pixels the letters are lower than they are wide for that."""
    (h, w), high = card.shape[:2], 0.1155 * card.shape[0]
    card[round(0.27 * h):round(0.7 * h), round(0.1 * w):round(0.9 * w)] = 14
    for text, down, colour in zip(lines, (0.336, 0.449, 0.5455, 0.6475), ((30, 14, 235), (255, 150, 20), (215, 180, 160), (215, 180, 160))):
        size, rows = next((size, rows) for size in range(round(high), 0, -1) for rows in [_rows(text, 0.749 * w * 9.65 / size)]
                          if rows is not None and len(rows) * size <= high)
        for i, row in enumerate(rows):                  # a line is 9.65 dots high, and the letters are 5 of them
            dot, light = size / 9.65, np.kron(_dots(row), np.ones((8, 8), np.float32))
            light = cv2.resize(light, (round(light.shape[1] / 8 * dot), round(5 * dot - lower)), interpolation=cv2.INTER_AREA)[..., None]
            x, y = round(0.128 * w), round(down * h + (i - len(rows) / 2 + 0.5) * size - 2.5 * dot)
            card[y:y + light.shape[0], x:x + light.shape[1]] = 14 + light * (np.array(colour) - 14)


def _dots(text):
    """A line of them. Between two letters there are two free dots, and a space is two more."""
    return np.hstack([np.pad(SMALL[c] if c != " " else np.zeros((5, 2), np.float32), ((0, 0), (0, 2))) for c in text])[:, :-2]


def _rows(text, room):
    """That text in lines of at most so many dots, or None if there is no room for one of its words."""
    rows = []
    for word in text.split():
        if rows and _dots(f"{rows[-1]} {word}").shape[1] <= room:
            rows[-1] += f" {word}"
        else:
            rows.append(word)
    return rows if all(_dots(row).shape[1] <= room for row in rows) else None


def _line(text, size):
    """A line in the game's letters. Every one of them is as wide as it is high."""
    dots = np.array([[LETTERS[c][y] >> (7 - x) & 1 for c in text for x in range(8)] for y in range(8)], np.float32)
    big = cv2.dilate(cv2.resize(dots, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST), np.ones((3, 5)))        # a little bolder
    return cv2.resize(big, (round(size * len(text)), round(size)), interpolation=cv2.INTER_AREA)


def _waves(text, size):
    """The same for the wave counter, where they are bolder."""
    out = np.zeros((round(1.5 * size), round((len(text) + 1) * size)), np.float32)
    for i, c in enumerate(text):
        if c != " ":
            one, x = shapes._bold(c, size), round((i + 0.5 - 1 / 8) * size)
            place = out[:one.shape[0], x:x + one.shape[1]]
            place[:] = np.maximum(place, one)
    return out
