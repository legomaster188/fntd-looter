"""What the window "What it sees" shows (looter/watch.py): the last picture of the game, and on it what the bot has made out of it.

The bot only tells what it has worked out anyway. Something is made of that when the window asks for it, twice a second, and nothing
at all while it isn't open. A mistake in here never gets to the bot. The drawing knows nothing of any window: a snapshot goes in, and a
picture comes out."""
import functools
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

from . import endless

# Blue, green and red of each kind of mark
PATH, SPOT, POOR, PICKED = (36, 178, 255), (240, 240, 240), (140, 140, 140), (90, 220, 110)
RED, UNIT, CLICK, BOX = (67, 61, 225), (255, 180, 110), (235, 120, 235), (200, 220, 60)
LEGEND = (("Path", PATH), ("Places for a unit", SPOT), ("Its choice", PICKED), ("No room there", RED), ("Its units", UNIT),
          ("Last click", CLICK), ("What it recognised", BOX))
DARK, TEXT = (32, 29, 27), (238, 237, 236)
OLD_S = 5.0                             # so long the places it has weighed stay, if it doesn't weigh any again
CLICK_S = 10.0                          # and so long the last click does
MOST = 120                              # so many of those places are drawn, the best ones: all of them hide the floor
STUDS = 2.0                             # the path of a map it knows is drawn through places so far apart
FONT, EMPTY = cv2.FONT_HERSHEY_SIMPLEX, (360, 640)                 # and how high and wide it is without a picture
NAMES = {"yes": "Play Again", "you_lost": "You lost", "choose_game": "Page for picking a night", "votes": "Votes",
         "lobby_swords": "Lobby button", "popup": "Closes this pop-up", "button": "Reconnect"}


@dataclass(frozen=True)
class Snapshot:
    """One look at the game. Places are fractions of the picture. It never changes, so two threads can have it."""
    img: object = None                  # the picture, None if there is none
    caption: str = ""
    lines: tuple = ()                   # the path on a map it knows, as rows of places,
    pieces: object = ()                 # or the pieces of the floor that are the path as far as it can tell
    spots: tuple = ()                   # the places it has weighed for the next unit, the best first,
    good: int = 0                       # how many of them are good ones,
    picked: tuple = None                # and the one it takes
    tried: tuple = ()                   # where it has held the unit until now: (x, y, "green", "red" or None)
    units: tuple = ()                   # (x, y, slot, level)
    click: tuple = None                 # the last one
    boxes: tuple = ()                   # what it recognised: (x, y, width, height, what that is)


@dataclass
class Plan:
    """What it wants to do next in a match."""
    slot: str                           # the unit to place, or None
    spots: list
    good: int
    up: tuple                           # the unit to upgrade: (slot, level), or None
    side: object                        # where the camera looks,
    at: float                           # and when that was


# ---------------------------------------------------------------- what the bot tells

def _quietly(tells):
    """The bot goes on whatever happens in here. It is said once, so that it can be put right."""
    @functools.wraps(tells)
    def safe(self, bot, *what):
        try:
            tells(self, bot, *what)
        except Exception as ex:
            self.errors += 1
            if self.errors == 1:
                try:
                    bot.log(bot.name, f"What it sees can't show this: {type(ex).__name__}: {ex}")
                except Exception:
                    pass
    return safe


class Seen:
    """What one bot has seen last. ask(), latest() and forget() are for the window, the rest is called by the bot."""

    def __init__(self):
        self.lock = threading.Lock()
        self.on = self.asked = False    # whether the window is open, and whether it waits for a new picture
        self.errors = 0
        self._latest = self.plan = self.clicked = None
        self.tried, self.path = [], (None, (), ())

    def ask(self):
        self.on = self.asked = True

    def latest(self):
        with self.lock:
            return self._latest

    def forget(self):
        """The window is closed."""
        with self.lock:
            self.on = self.asked = False
            self._latest = self.plan = None

    def _show(self, bot, img, **more):
        self.asked = False              # also if that goes wrong: once for each time it is asked is enough
        new = snapshot(bot, self, img, **more)
        with self.lock:
            if self.on:
                self._latest = new

    @_quietly
    def look(self, bot):
        """After each look at the window."""
        if self.asked and (bot.frame is not None or bot.screen == "hidden" or bot._unseen()):
            self._show(bot, bot.frame)

    @_quietly
    def weighed(self, bot, slot, spots, good, up):
        """What it wants to do next. That comes a moment after the look, so the picture of that one gets it, too."""
        if not self.on:
            return
        self.tried = []
        self.plan = Plan(slot and slot.key, spots, good, up and (up.slot, up.level), bot.match.side, time.monotonic())
        shown = self.latest()
        if shown is not None and shown.img is bot.frame:
            self._show(bot, bot.frame)

    @_quietly
    def hold(self, bot, img, slot, p, colour):
        """It holds a unit over a place: that is green, red, or it can't tell."""
        if self.on:
            self.tried.append((p[0], p[1], colour))
            if self.asked and img is not None:
                self._show(bot, img, held=slot.key)

    @_quietly
    def card(self, bot, img, card):
        """It has waited for the card of a unit to open or to close."""
        if self.asked and img is not None:
            self._show(bot, img, card=card)

    @_quietly
    def click(self, bot, x, y):
        h, w = bot.frame.shape[:2]
        self.clicked = time.monotonic(), (x / w, y / h)


def snapshot(bot, seen, img, held=None, card=None):
    """All that the bot knows right now. In its own thread, because it goes on changing that. held: the slot of the unit it has in
    hand. card: the one that is open."""
    now, m, more = time.monotonic(), bot.match if bot.screen == "match" else None, {}
    if img is None:
        return Snapshot(caption=caption(bot, None, None))
    plan = seen.plan if m is not None else None
    if plan is not None and (plan.side is not m.side or not held and now - plan.at > OLD_S):
        plan = None
    if m is not None:
        lines, pieces = _path(m, seen, img.shape)
        if not m.side.astray:                          # else it doesn't know yet where they are now
            more["units"] = tuple((u.fx, u.fy, u.slot, u.level) for u in m.units if u.side == m.at)
        more.update(lines=lines, pieces=pieces)
        if plan is not None and plan.slot:
            more.update(spots=tuple(plan.spots), good=plan.good, picked=plan.spots[0] if plan.spots else None)
        if held:
            more.update(tried=tuple(seen.tried), picked=seen.tried[-1][:2])
    if seen.clicked and now - seen.clicked[0] <= CLICK_S:
        more["click"] = seen.clicked[1]
    boxes = _boxes(bot.hits, bot.frame.shape)
    if card is not None and card.buttons:
        left, _, right, y, w, h = card.buttons
        boxes += _fractions(left, y, right + w - left, h, "The card of a unit", img.shape)
    return Snapshot(img, caption(bot, plan, seen.tried[-1][2] if held else None, held, card), boxes=boxes, **more)


def caption(bot, plan, colour, held=None, card=None):
    """What it thinks is going on, in plain words. It begins like the line in the sidebar."""
    m, state = bot.match, bot.state()
    if bot.screen != "match" or m is None or m.to_sell is not None:
        return state + "."
    money = m.money is not None and not m.blind and f"${m.money:,}"
    units = f"{len(m.units)} unit" + "s" * (len(m.units) != 1) + " down"
    if held:
        then = {"green": f"The unit from slot {held} fits here.", "red": f"No room for the unit from slot {held} here: it is red."}.get(
            colour, f"It holds the unit from slot {held} here, but can't tell whether it fits.")
    elif card is not None:
        then = "The card of a unit is open" + (": it is at its highest level." if card.most else ".")
    elif m.blind:
        then = "It can't read the money."
    elif m.side.walked is None:
        then = "It looks whether enemies come by on this side."
    elif plan is None:
        then = ""
    elif plan.slot:
        then = f"It wants to place a unit from slot {plan.slot}, and " + (
            f"has found {plan.good} good place" + "s" * (plan.good != 1) + "." if plan.good else "only poor places are left.")
    elif plan.up:
        then = f"It wants to upgrade a slot {plan.up[0]} unit to level {plan.up[1] + 1}."
    else:
        then = "There is nothing to buy right now."
    unknown = not m.units and not m.view and not m.side.trail and not m.side.middle and "It hasn't found the path yet."
    return " ".join(part for part in (", ".join(part for part in (state, money, units) if part) + ".", then, unknown) if part)


def _fractions(x, y, w, h, text, shape):
    high, wide = shape[:2]
    return (x / wide, y / high, w / wide, h / high, text),


def _boxes(hits, shape):
    """The buttons and signs it has found at the last look."""
    out = ()
    for name, hit in hits.items():
        text = NAMES.get(name)
        if name == "speed":
            text, hit = f"{hit[0]} speed", hit[1]
        elif name == "games":
            for i, box in enumerate(hit, 1):
                out += _fractions(box.x, box.y, box.w, box.h, f"Game {i}", shape)
        elif name == "yes" and "strange" in hits:
            text = "Play Again should be here"
        if text and hit is not None:
            out += _fractions(hit.x, hit.y, hit.w, hit.h, text, shape)
    return out


def _path(m, seen, shape):
    """(lines, pieces) of the path. Worked out again only when something about it has changed."""
    side = m.side
    key = (m.map, m.view, shape[:2]) if m.view else (side, m.eye, shape[:2], len(side.trail), len(side.drawn), side.middle)
    if seen.path[0] is None or len(seen.path[0]) != len(key) or any(a is not b and (a is side or b is side or a != b)
                                                                    for a, b in zip(seen.path[0], key)):
        seen.path = key, *((_lines(m, shape), ()) if m.view else ((), _pieces(m, shape)))
    return seen.path[1:]


@functools.lru_cache(8)
def _ways(which):
    """The ways of the enemies on a map, as rows of places on it: x and z of each."""
    if which is endless:
        ways = ((0, 0), (0, endless.LONG)), *(((0, at), (side * endless.ASIDE, at)) for at, side in endless.DOORS)
    else:
        ways = which.ways
    out = []
    for way in ways:
        corners = np.array(way, float)
        far = np.append(0, np.cumsum(np.hypot(*np.diff(corners, axis=0).T)))
        at = np.union1d(np.arange(0, far[-1], STUDS), far)
        out.append((np.interp(at, far, corners[:, 0]), np.interp(at, far, corners[:, 1])))
    return out


def _lines(m, shape):
    out = []
    for x, z in _ways(m.map):
        x, y, away = m.view.on_screen(x, z, shape)
        front = away > 1                               # what is behind the camera would be anywhere in the picture
        for row in np.split(np.arange(len(x)), np.flatnonzero(np.diff(front)) + 1):
            if front[row[0]] and len(row) > 1:
                out.append(np.stack([x[row], y[row]], axis=1))
    return tuple(out)


def _pieces(m, shape):
    from .bot import CELL                              # that one begins with this file
    path = m.side.path()
    if not path:
        return ()
    right, ahead = np.array(list(path), float).T * CELL
    front = ahead * m.eye.cos + m.eye.high * m.eye.sin > 1
    return np.stack(m.eye.on_screen(right[front], ahead[front], shape), axis=1)


# ---------------------------------------------------------------- drawing

def size_of(img):
    """How large the marks are in a picture of that size: 1 in the window."""
    h, w = img.shape[:2]
    return max(0.75, min(w / 640, h / 360))


def _at(places, img, parts=1):
    """Those places in pixels, or in so many parts of one. Only what is in the picture or not far beside it: a number can be anything."""
    h, w = img.shape[:2]
    places = np.asarray(places, float).reshape(-1, 2)
    places = places[(np.abs(places) < 20).all(axis=1)] * (w * parts, h * parts)                # not a number isn't less than that either
    return np.round(places).astype(int).tolist()


def _write(img, text, x, y, colour, s):
    """Text that begins at x and stands on y."""
    cv2.putText(img, text, (x, y), FONT, 0.4 * s, colour, max(1, round(0.7 * s)), cv2.LINE_AA)


def _label(img, text, places, colour, s, taken):
    """The same on a dark ground, so that it can be read on anything: at the first of these places that is in the picture and free, or
    the first one if none is. taken: where the labels until now are."""
    (h, w), wide, up, down, gap = img.shape[:2], _wide(text, s), round(11 * s), round(4 * s), round(2 * s)
    boxes = [(x - gap, y - up, x + wide + gap, y + down) for x, y in places]
    free = [one for one in boxes if one[0] >= 0 and one[1] >= 0 and one[2] <= w and one[3] <= h and
            not any(one[0] < x1 and x0 < one[2] and one[1] < y1 and y0 < one[3] for x0, y0, x1, y1 in taken)]
    x0, y0, x1, y1 = (free or boxes)[0]
    taken.append((x0, y0, x1, y1))
    cv2.rectangle(img, (x0, y0), (x1, y1), DARK, -1)
    _write(img, text, x0 + gap, y1 - down, colour, s)


def _wide(text, s):
    return cv2.getTextSize(text, FONT, 0.4 * s, max(1, round(0.7 * s)))[0][0]


def draw(snap, room=None):
    """The picture with all marks on it. room: (width, height) it has to fit into, None for the size it has in the game."""
    if snap.img is None:
        return _nothing(room)
    h, w = snap.img.shape[:2]
    if room:
        less = min(room[0] / w, room[1] / h)
        out = cv2.resize(snap.img, (max(1, round(w * less)), max(1, round(h * less))),
                         interpolation=cv2.INTER_AREA if less < 1 else cv2.INTER_LINEAR)
    else:
        out = snap.img.copy()
    s = size_of(out)
    thin, dot = max(1, round(s)), max(1, round(1.4 * s))
    disc = lambda places, colour, r: [cv2.circle(out, at, r, colour, -1, cv2.LINE_AA) for at in _at(places, out)]
    ring = lambda place, colour, r: [cv2.circle(out, at, r, how, thick, cv2.LINE_AA) for at in _at(place, out)
                                     for how, thick in ((DARK, thin + 2), (colour, thin))]
    for line in snap.lines:
        cv2.polylines(out, [np.array(_at(line, out, 16), np.int32).reshape(-1, 1, 2)], False, PATH, thin, cv2.LINE_AA, 4)
    disc(snap.pieces, PATH, dot + thin)
    disc(snap.spots[snap.good:MOST], POOR, dot)
    disc(snap.spots[:min(snap.good, MOST)], SPOT, dot)
    taken = []
    for x, y, w, h, text in snap.boxes:
        _box(out, _at(((x, y), (x + w, y + h)), out), text, s, thin, taken)
    for x, y, colour in snap.tried:
        if colour == "red":
            for a, b in _at((x, y), out):
                r = round(3 * s)
                cv2.line(out, (a - r, b - r), (a + r, b + r), RED, 2 * thin, cv2.LINE_AA)
                cv2.line(out, (a - r, b + r), (a + r, b - r), RED, 2 * thin, cv2.LINE_AA)
    if snap.picked:
        ring(snap.picked, PICKED, round(7 * s))
        disc(snap.picked, PICKED, dot)
    for x, y, slot, level in snap.units:
        text = slot + (f", level {level}" if level else "")
        aside, wide, under = round(9 * s), _wide(text, s), round(4 * s)
        for a, b in _at((x, y), out):
            _label(out, text, ((a + aside, b + under), (a - aside - wide, b + under), (a - wide // 2, b + round(19 * s)),
                               (a - wide // 2, b - round(12 * s))), UNIT, s, taken)
    for x, y, *_ in snap.units:                        # above the labels of others
        ring((x, y), UNIT, round(4 * s))
        disc((x, y), UNIT, dot)
    if snap.click:
        for a, b in _at(snap.click, out):
            r = round(6 * s)
            for thick, colour in ((thin + 2, DARK), (thin, CLICK)):
                cv2.line(out, (a - r, b), (a + r, b), colour, thick, cv2.LINE_AA)
                cv2.line(out, (a, b - r), (a, b + r), colour, thick, cv2.LINE_AA)
    return out


def _box(img, corners, text, s, thin, taken):
    if len(corners) < 2:
        return
    (x0, y0), (x1, y1) = corners
    cv2.rectangle(img, (x0, y0), (x1, y1), BOX, thin)
    gap = round(4 * s)
    x = max(gap, min(x0 + round(2 * s), img.shape[1] - gap - _wide(text, s)))
    _label(img, text, ((x, y0 - gap - thin), (x, y1 + round(11 * s) + thin)), BOX, s, taken)


def _nothing(room):
    h, w = EMPTY
    if room and room[0] / w < 1:
        w, h = room[0], round(h * room[0] / w)
    out = np.full((h, w, 3), DARK, np.uint8)
    text, s = "No picture", size_of(out)
    _write(out, text, (w - _wide(text, s)) // 2, h // 2, TEXT, s)
    return out


def with_words(snap):
    """The picture for a file: as large as in the game, and below it the caption and what the marks mean."""
    out = draw(snap)
    s = size_of(out)
    w, edge, line = out.shape[1], round(10 * s), round(17 * s)
    rows, row = [], ""
    for word in snap.caption.split():
        if row and _wide(f"{row} {word}", s) > w - 2 * edge:
            rows, row = [*rows, row], word
        else:
            row = f"{row} {word}".strip()
    rows, places, x, y = [*rows, row], [], edge, 0
    for text, colour in LEGEND:
        wide = round(9 * s) + _wide(text, s)
        if x > edge and x + wide > w - edge:
            x, y = edge, y + line
        places.append((text, colour, x, y))
        x += wide + round(14 * s)
    top = edge + line * len(rows) + round(4 * s)
    below = np.full((top + y + line + edge // 2, w, 3), DARK, np.uint8)
    for i, row in enumerate(rows):
        _write(below, row, edge, edge + line * i + round(9 * s), TEXT, s)
    for text, colour, x, y in places:
        cv2.circle(below, (x + round(2 * s), top + y + round(6 * s)), max(2, round(2.5 * s)), colour, -1, cv2.LINE_AA)
        _write(below, text, x + round(9 * s), top + y + round(9 * s), TEXT, s)
    return np.vstack([out, below])
