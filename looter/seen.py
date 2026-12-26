"""What the window "What it sees" shows (looter/watch.py): the last picture of the game, and on it what the bot has made out of it.

The bot only tells what it has worked out anyway. Something is made of that when the window asks for it, twice a second, and nothing
at all while it isn't open. A mistake in here never gets to the bot. The drawing knows nothing of any window: a snapshot goes in, and a
picture comes out."""
import functools
import os
import sys
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

from . import endless

# Blue, green and red of each kind of mark. The place it takes is a place like the others, only larger and with a ring
PATH, SPOT, POOR, PICKED = (100, 226, 64), (51, 201, 255), (158, 153, 150), (51, 201, 255)
RED, UNIT, CLICK, BOX = (67, 61, 220), (230, 119, 22), (235, 120, 235), (255, 255, 255)
LEGEND = (("Path", "path"), ("Good places", "spot"), ("Its choice", "picked"), ("No room", "red"), ("Its units", "unit"),
          ("Last click", "click"), ("Recognised", "box"))             # what each mark means, and which one it is
OF = {"path": PATH, "spot": SPOT, "picked": PICKED, "red": RED, "unit": UNIT, "click": CLICK, "box": BOX}
DARK, GROUND, EDGE = (32, 29, 27), (39, 35, 32), (22, 20, 18)        # the window, a place without a picture, the edge of a mark
TEXT, DIM, WHITE = (238, 237, 236), (166, 161, 155), (255, 255, 255)
PARTS, SHIFT = 16, 4                    # a mark is drawn to a 16th of a pixel, so that a small one isn't a little off
SIGN = 20                               # how wide the place of a mark is in the list of what they mean
FACES = {}                              # the fonts it has asked for
SMALL, FINE, MORE = 3.0, 4, 8           # OpenCV gives a disc of less than about that many pixels four corners. Those are put
STAMPS = {}                             # together here instead, to a quarter of a pixel, and kept. It also draws every disc
#                                         half a pixel larger than it was asked to, so these are that much larger too
OLD_S = 5.0                             # so long the places it has weighed stay, if it doesn't weigh any again
CLICK_S = 10.0                          # and so long the last click does
MOST = 120                              # so many of those places are drawn, the best ones: all of them hide the floor
STUDS = 2.0                             # the path of a map it knows is drawn through places so far apart
FONT, EMPTY = cv2.FONT_HERSHEY_SIMPLEX, (360, 640)                 # and how high and wide it is without a picture
NAMES = {"yes": "Play Again", "you_lost": "You lost", "choose_game": "Page for picking a night", "votes": "Votes",
         "lobby_swords": "Lobby button", "enchant": "Rolls here", "popup": "Closes this pop-up", "button": "Reconnect"}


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
    """The ways of the enemies on a map, as rows of places on it: x and z of each, and how high above the floor it is."""
    if which is endless:
        ways, ups = (((0, 0), (0, endless.LONG)), *(((0, at), (side * endless.ASIDE, at)) for at, side in endless.DOORS)), ()
    else:
        ways, ups = which.ways, which.ups
    out = []
    for k, way in enumerate(ways):
        corners = np.array(way, float)
        far = np.append(0, np.cumsum(np.hypot(*np.diff(corners, axis=0).T)))
        at = np.union1d(np.arange(0, far[-1], STUDS), far)
        out.append((np.interp(at, far, corners[:, 0]), np.interp(at, far, corners[:, 1]), np.interp(at, far, ups[k]) if ups else 0.0))
    return out


def _lines(m, shape):
    out = []
    for x, z, up in _ways(m.map):
        x, y, away = m.view.on_screen(x, z, shape, up)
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
    """How large the marks are in a picture of that size: 1 in one that is 640 wide."""
    h, w = img.shape[:2]
    return max(0.75, min(w / 640, h / 360))


def _at(places, img, parts=1):
    """Those places in pixels, or in so many parts of one. Only what is in the picture or not far beside it: a number can be anything."""
    h, w = img.shape[:2]
    places = np.asarray(places, float).reshape(-1, 2)
    places = places[(np.abs(places) < 20).all(axis=1)] * (w * parts, h * parts)                # not a number isn't less than that either
    return np.round(places).astype(int).tolist()


def _along(line, img, gap):
    """The path as dots: places that many pixels apart along a row of them, in parts of a pixel. Only those in the picture."""
    h, w = img.shape[:2]
    line = np.asarray(line, float).reshape(-1, 2)
    line = line[(np.abs(line) < 20).all(axis=1)] * (w, h)
    if len(line) < 2:
        return []
    far = np.append(0, np.cumsum(np.hypot(*np.diff(line, axis=0).T)))
    at = np.arange(gap / 2, far[-1], gap) if far[-1] > gap else far[-1:] / 2
    x, y = np.interp(at, far, line[:, 0]), np.interp(at, far, line[:, 1])
    inside = (x > -gap) & (x < w + gap) & (y > -gap) & (y < h + gap)
    return np.round(np.stack([x[inside], y[inside]], axis=1) * PARTS).astype(int).tolist()


def _once(rows, least):
    """The dots of several ways as one row. Where a way runs together with one before it, its own dots would lie between the
    others: those nearer than that to a dot of another way are left out."""
    kept, cells = [], {}
    for row in rows:
        new = [(x, y) for x, y in row
               if not any((x - a) ** 2 + (y - b) ** 2 < least ** 2
                          for i in (-1, 0, 1) for j in (-1, 0, 1) for a, b in cells.get((x // least + i, y // least + j), ()))]
        for x, y in new:                               # only now: the dots of one way are as far apart as they should be
            cells.setdefault((x // least, y // least), []).append((x, y))
        kept += new
    return kept


def _face(bold):
    """The font of the app, for OpenCV. None where it can't draw with one, as before its version 5: then the letters are thin lines."""
    if bold not in FACES:
        FACES[bold] = None
        names = ["sans"]                               # the one that OpenCV has in itself
        if sys.platform == "win32":
            names.insert(0, os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguisb.ttf" if bold else "segoeui.ttf"))
        for name in names:
            try:
                face = getattr(cv2, "FontFace")()      # the OpenCV on phones doesn't have it, and release.py looks there for all that is written with a dot
                if face.set(name):
                    FACES[bold] = face
                    break
            except Exception:
                pass
    return FACES[bold]


def _thin(s, bold):
    """How large and how thick the letters of thin lines are for a line of text 1 high."""
    return s / 30, max(1, round((1.1 if bold else 0.7) * s))


def _write(img, text, x, y, colour, s, bold=False, size=12):
    """Text that begins at x and stands on y. size: how high a line of it is where the marks are 1 large."""
    face = _face(bold)
    if face is not None:
        try:
            cv2.putText(img, text, (x, y), colour, face, max(5, round(size * s)), 600 if bold else 400)
            return
        except Exception:                              # from now on without it
            FACES[bold] = None
    large, thick = _thin(size * s, bold)
    cv2.putText(img, text, (x, y), FONT, large, colour, thick, cv2.LINE_AA)


def _wide(text, s, bold=False, size=12):
    face = _face(bold)
    if face is not None:
        try:
            return cv2.getTextSize((0, 0), text, (0, 0), face, max(5, round(size * s)), 600 if bold else 400)[2]
        except Exception:
            FACES[bold] = None
    return cv2.getTextSize(text, FONT, *_thin(size * s, bold))[0][0]


def _stamp(inner, outer, colour, right, down):
    """A small dot as it lies on the pixels: how much of each one stays, and what comes on top. inner, outer: how large the dot
    and its dark edge are, in parts of a pixel (no edge: 0). right, down: how far its middle is from the middle of a pixel."""
    key = inner, outer, colour, right, down
    if key not in STAMPS:
        if len(STAMPS) > 2000:                         # each size of picture has its own
            STAMPS.clear()
        half, each = (max(inner, outer) + MORE) // PARTS + 2, 8
        at = (np.arange((2 * half + 1) * each) + 0.5) / each - 0.5 - half      # 8 x 8 places in each pixel
        far = np.hypot(at[None, :] - right / FINE, at[:, None] - down / FINE)
        dot, edge = ((far * PARTS <= r + MORE if r else far < 0).reshape(2 * half + 1, each, 2 * half + 1, each).mean(axis=(1, 3))
                     for r in (inner, outer))
        paint = dot[..., None] * np.array(colour, float) + ((1 - dot) * edge)[..., None] * np.array(EDGE, float)
        STAMPS[key] = half, ((1 - dot) * (1 - edge))[..., None].astype(np.float32), (paint + 0.5).astype(np.float32)
    return STAMPS[key]


def _disc(img, at, r, colour, s, rim=True):
    """A dot with a dark edge, so that it is seen on any ground. at: in parts of a pixel. r: where the marks are 1 large."""
    inner, outer = round(r * s * PARTS), round((r * s + max(1.0, 0.8 * s)) * PARTS) if rim else 0
    if inner >= SMALL * PARTS:
        if rim:
            cv2.circle(img, at, outer, EDGE, -1, cv2.LINE_AA, SHIFT)
        cv2.circle(img, at, inner, colour, -1, cv2.LINE_AA, SHIFT)
        return
    x, y = (round(part * FINE / PARTS) for part in at)
    half, keep, paint = _stamp(inner, outer, colour, x % FINE, y % FINE)
    x, y, (h, w) = x // FINE - half, y // FINE - half, img.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + 2 * half + 1, w), min(y + 2 * half + 1, h)
    if x0 < x1 and y0 < y1:
        there = img[y0:y1, x0:x1]
        there[:] = there * keep[y0 - y:y1 - y, x0 - x:x1 - x] + paint[y0 - y:y1 - y, x0 - x:x1 - x]


def _strokes(img, s, colour, thick, rings=(), lines=()):
    """Circles and straight lines with that dark edge. All edges first, so that none lies on the line of another."""
    thick = max(1, round(thick * s))
    for how, wide in ((EDGE, thick + 2 * max(1, round(0.7 * s))), (colour, thick)):
        for at, r in rings:
            cv2.circle(img, at, r, how, wide, cv2.LINE_AA, SHIFT)
        for a, b in lines:
            cv2.line(img, a, b, how, wide, cv2.LINE_AA, SHIFT)


def _choice(img, at, s, r=4.2):
    """The place it takes: a larger dot with a ring round it."""
    _strokes(img, s, PICKED, 1.5, rings=[(at, round(1.95 * r * s * PARTS))])
    _disc(img, at, r, PICKED, s)


def _cross(img, at, s, r=4.0):
    """No room there."""
    (x, y), r = at, round(r * s * PARTS)
    _strokes(img, s, RED, 2.0, lines=[((x - r, y - r), (x + r, y + r)), ((x - r, y + r), (x + r, y - r))])


def _aim(img, at, s, r=5.4):
    """The last click."""
    (x, y), near, far = at, round(r * s * PARTS), round(1.75 * r * s * PARTS)
    _strokes(img, s, CLICK, 1.5, rings=[(at, near)],
             lines=[((x + a * near, y + b * near), (x + a * far, y + b * far)) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))])
    _disc(img, at, 0.24 * r, CLICK, s, rim=False)


def _unit(img, x, y, slot, level, s, r=7.4):
    """One of its units, with its middle on that pixel: the number of its slot, and under it a dot for each level it has."""
    at, white = (x * PARTS, y * PARTS), r + 1.4
    _disc(img, at, white, WHITE, s)
    _disc(img, at, r, UNIT, s, rim=False)
    size = 1.5 * r
    wide = _wide(slot, s, True, size)
    if wide > 1.5 * r * s:                             # a slot with two digits
        size *= 1.5 * r * s / wide
        wide = _wide(slot, s, True, size)
    _write(img, slot, round(x - wide / 2), round(y + 0.36 * size * s), WHITE, s, True, size)
    try:
        dots = max(0, min(int(level or 0), 6))
    except (TypeError, ValueError, OverflowError):     # it is only shown
        dots = 0
    if dots:
        step, low = 3.8 * s * PARTS, at[1] + round((white + 3.8) * s * PARTS)
        row = [(round(at[0] + (i - (dots - 1) / 2) * step), low) for i in range(dots)]
        cv2.line(img, row[0], row[-1], EDGE, max(3, round(5.2 * s)), cv2.LINE_AA, SHIFT)
        for dot in row:
            _disc(img, dot, 1.3, WHITE, s, rim=False)


def _box(img, corners, text, s, taken):
    """Something it has recognised: a line round it, and what it is."""
    if len(corners) < 2:
        return
    (x0, y0), (x1, y1) = corners
    thin = max(1, round(1.3 * s))
    cv2.rectangle(img, (x0, y0), (x1, y1), EDGE, thin + 2)
    cv2.rectangle(img, (x0, y0), (x1, y1), BOX, thin)
    if text:
        _tag(img, text, x0 - (thin + 1) // 2, y0 - (thin + 1) // 2, y1 + thin // 2 + 1, s, taken)


def _tag(img, text, x, above, below, s, taken):
    """A name on a white ground: over that line or under the other one, where it is in the picture and free, else over it. It
    begins at x, or as far left of it as it takes to stay in the picture. taken: where the names until now are."""
    (h, w), size, pad, high = img.shape[:2], 11, round(5 * s), round(16 * s)
    wide = _wide(text, s, True, size) + 2 * pad
    x = max(0, min(x, w - wide))
    boxes = [(x, y, x + wide, y + high) for y in (above - high, below)]
    free = [one for one in boxes if one[1] >= 0 and one[3] <= h and
            not any(one[0] < x1 and x0 < one[2] and one[1] < y1 and y0 < one[3] for x0, y0, x1, y1 in taken)]
    x0, y0, x1, y1 = (free or boxes)[0]
    taken.append((x0, y0, x1, y1))
    cv2.rectangle(img, (x0 - 1, y0 - 1), (x1, y1), EDGE, 1)
    cv2.rectangle(img, (x0, y0), (x1 - 1, y1 - 1), BOX, -1)
    _write(img, text, x0 + pad, y0 + round(high / 2 + 0.36 * size * s), DARK, s, True, size)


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
    for at in _once([_along(line, out, 9 * s) for line in snap.lines], round(0.6 * 9 * s * PARTS)):
        _disc(out, at, 2.3, PATH, s)
    for at in _at(snap.pieces, out, PARTS):
        _disc(out, at, 2.3, PATH, s)
    for at in _at(snap.spots[snap.good:MOST], out, PARTS):
        _disc(out, at, 1.6, POOR, s)
    for at in _at(snap.spots[:min(snap.good, MOST)], out, PARTS):
        _disc(out, at, 2.3, SPOT, s)
    taken = []
    for x, y, wide, high, text in snap.boxes:
        _box(out, _at(((x, y), (x + wide, y + high)), out), text, s, taken)
    for x, y, colour in snap.tried:
        if colour == "red":
            for at in _at((x, y), out, PARTS):
                _cross(out, at, s)
    if snap.picked:
        for at in _at(snap.picked, out, PARTS):
            _choice(out, at, s)
    for x, y, slot, level in snap.units:
        for a, b in _at((x, y), out):
            _unit(out, a, b, str(slot), level, s)
    if snap.click:
        for at in _at(snap.click, out, PARTS):
            _aim(out, at, s)
    return out


def _nothing(room):
    """What is there without a picture: as large as the room, or as a small picture of the game."""
    w, h = room or EMPTY[::-1]
    out = np.full((max(1, h), max(1, w), 3), GROUND, np.uint8)
    text, s = "No picture", size_of(out)
    _write(out, text, (w - _wide(text, s, size=13)) // 2, h // 2 + round(4 * s), DIM, s, size=13)
    return out


def _sign(img, kind, x, y, s):
    """The mark of that kind as it is in the list of what they mean: smaller, with its middle there."""
    at = round(x * PARTS), round(y * PARTS)
    if kind == "path":
        for step in (-1, 0, 1):
            _disc(img, (at[0] + round(step * 6 * s * PARTS), at[1]), 2.0, PATH, s)
    elif kind == "spot":
        _disc(img, at, 2.6, SPOT, s)
    elif kind == "picked":
        _choice(img, at, s, 3.0)
    elif kind == "red":
        _cross(img, at, s, 3.4)
    elif kind == "unit":
        _unit(img, round(x), round(y), "1", None, s, 5.4)
    elif kind == "click":
        _aim(img, at, s, 3.6)
    elif kind == "box":
        half, thin = (round(7 * s), round(5 * s)), max(1, round(1.3 * s))
        corners = (round(x) - half[0], round(y) - half[1]), (round(x) + half[0], round(y) + half[1])
        cv2.rectangle(img, *corners, EDGE, thin + 2)
        cv2.rectangle(img, *corners, BOX, thin)


def sign(kind, s, ground=DARK):
    """That mark alone, as a small picture on that ground: for the window, next to what it means."""
    out = np.full((round(16 * s), round(SIGN * s), 3), ground, np.uint8)
    _sign(out, kind, out.shape[1] / 2, out.shape[0] / 2, s)
    return out


def with_words(snap):
    """The picture for a file: as large as in the game, and below it the caption and what the marks mean."""
    out = draw(snap)
    s = size_of(out)
    w, edge, line = out.shape[1], round(12 * s), round(19 * s)
    rows, row = [], ""
    for word in snap.caption.split():
        if row and _wide(f"{row} {word}", s, size=13) > w - 2 * edge:
            rows, row = [*rows, row], word
        else:
            row = f"{row} {word}".strip()
    rows, places, x, y = [*rows, row], [], edge, 0
    for text, kind in LEGEND:
        wide = round((SIGN + 5) * s) + _wide(text, s)
        if x > edge and x + wide > w - edge:
            x, y = edge, y + line
        places.append((text, kind, x, y))
        x += wide + round(16 * s)
    top = edge + line * len(rows) + round(6 * s)
    below = np.full((top + y + line + edge // 2, w, 3), DARK, np.uint8)
    for i, row in enumerate(rows):
        _write(below, row, edge, edge + line * i + round(11 * s), TEXT, s, size=13)
    for text, kind, x, y in places:
        _sign(below, kind, x + SIGN * s / 2, top + y + 8 * s, s)
        _write(below, text, x + round((SIGN + 5) * s), top + y + round(12 * s), DIM, s)
    return np.vstack([out, below])
