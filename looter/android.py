"""The same for a phone. The app around it is written in Java and hands over its `bridge` when it starts: that takes the pictures, taps,
swipes, and knows which app is in front. Here everything is in pixels of the game's picture, and that is always as high."""
import ssl
import time
import weakref
from collections import deque

import cv2
import numpy as np

HIGH = 720                              # so high every picture is made: what reads them was made for that
FRESH_S = 2.0                           # so old the last picture may be to look at it once more,
SHOWS_S = 0.05                          # and so long after a touch it has to be taken to show what came of that
NOW_S = 0.35                            # so old it may be to do instead of a new one, which takes as long
SLIDES_S = 0.5                          # so long something that comes up or goes away can be somewhere else than Android says
EDGE = 8                                # so much around another app counts as part of it
NEVER = 1e9

bridge = None                           # what the app handed over, see Bridge.java
last, last_at = None, -NEVER            # the last picture, and when it was taken
upright = False                         # whether that was one of Roblox's own pages: the game is never held upright
newest = None                           # the same, but kept when there is none any more
over, changed_at = None, -NEVER         # where something of other apps lies on top of the game, as the app says it, and when that was somewhere else
known = []                              # where that is on the pictures that are still in use: (a weak link to one, the areas). Only on those where it is sure
touch_at = -NEVER                       # when the macro's own last touch ended
twos = None                             # which old pixels each new one is made of, see _by_twos
waiting = 0.0                           # for how many seconds it has waited for pictures so far
pace = deque(maxlen=40)                 # and how long for each of the last ones, with how old it was then


def _never_so_narrow(do):
    """OpenCV has code of its own for the processor of a phone. With a picture one pixel wide, that reads on and on beside it until Android ends the
    whole app, up to OpenCV 5. With the same column twice the result is the same, and nothing goes wrong."""
    def does(img, *more, **names):
        return do(img, *more, **names) if img.shape[1] != 1 else do(np.repeat(img, 2, axis=1), *more, **names)[:, :1]
    return does


cv2.dilate, cv2.erode, cv2.morphologyEx = map(_never_so_narrow, (cv2.dilate, cv2.erode, cv2.morphologyEx))


class Window:
    """The game. There is only one on a phone."""
    hwnd, pid, title = 1, 0, "Roblox"
    size = 0, 0                         # how wide and high its picture is,
    left, top, scale = 0, 0, 1.0        # where that begins on the screen, and how many pixels of the screen one of it is

    def alive(self) -> bool:
        return True

    def client_rect(self):
        return 0, 0, *self.size

    def minimized(self) -> bool:
        """Whether something else is there: another app, one of Roblox's own pages, or nothing because the screen is off."""
        return upright or not bridge.front()


GAME = Window()


def begin(b):
    """The app has started, and this is what it hands over."""
    global bridge, last, last_at, upright, touch_at, newest, over, changed_at
    bridge, last, last_at, upright, touch_at, newest, over, changed_at = b, None, -NEVER, False, -NEVER, None, None, -NEVER


def roblox_windows():
    return [GAME]


def grab(win=GAME):
    """A new picture of the game, or None: there is none while something else is in front, and now and then Android gives none.
    It allows three a second, so this can take a moment."""
    global last, last_at, upright, waiting, newest
    began = time.monotonic()
    shot = bridge.picture()
    waiting += time.monotonic() - began
    at = time.monotonic() - (shot.age / 1000 if shot is not None else 0)
    if shot is not None:
        pace.append((time.monotonic() - began, shot.age / 1000))
    _compare(shot.over if shot is not None else None, at)
    upright = shot is not None and shot.high > shot.wide
    if shot is None or upright:
        last, last_at = None, -NEVER
        return None
    lines = np.frombuffer(shot.pixels, np.uint8, shot.high * shot.row).reshape(shot.high, shot.row)
    img = lines[:, :4 * shot.wide].reshape(shot.high, shot.wide, 4)
    if 2 * shot.high == 3 * HIGH:
        img = _by_twos(img)
    img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    GAME.left, GAME.top, GAME.scale = shot.left, shot.top, shot.high / HIGH
    if len(img) != HIGH:
        img = cv2.resize(img, (round(shot.wide / GAME.scale), HIGH), interpolation=cv2.INTER_AREA if shot.high > HIGH else cv2.INTER_LINEAR)
    GAME.size = img.shape[1::-1]
    last = newest = img
    last_at = at
    if over is not None and at - changed_at >= SLIDES_S:
        known.append((weakref.ref(img), _areas()))
    return img


def _by_twos(img):
    """Two thirds of its size, which is what most phones' pictures need. Each new pixel is made of two by two old ones then, and looking up which
    gives the same picture as INTER_AREA in half the time. That took longer than anything else that is done with a picture."""
    global twos
    size = img.shape[1] // 3 * 2, HIGH
    if twos is None or twos[0].shape[1::-1] != size:
        twos = cv2.convertMaps(*np.meshgrid(*(np.float32([1.5 * i + (1 / 6 if i % 2 else 1 / 3) for i in range(n)]) for n in size)), cv2.CV_16SC2)
    return cv2.remap(img, *twos, cv2.INTER_LINEAR)


def _compare(now, at):
    """Where other apps are now. When that has changed, the picture before can show them on their way already."""
    global known, over, changed_at
    same = now is not None and now == over
    known = [(one, areas) for one, areas in known if one() is not None and (same or one() is not newest)]
    if not same and newest is not None:
        changed_at = at
    over = now


def _areas():
    """The same in pixels of the picture."""
    at = [int(one) for one in (over or "").split()]
    return [((x0 - GAME.left) / GAME.scale - EDGE, (y0 - GAME.top) / GAME.scale - EDGE, (x1 - GAME.left) / GAME.scale + EDGE,
             (y1 - GAME.top) / GAME.scale + EDGE) for x0, y0, x1, y1 in zip(*[iter(at)] * 4)]


def others_on(img):
    """Where something of other apps is on that picture: (x0, y0, x1, y1) each. None if nobody can tell. Only right a moment after it was
    taken: what comes up then can be on it already."""
    if img is None or img is newest and bridge.over() != over:
        return None
    return next((areas for one, areas in known if one() is img), None)


def fresh():
    """The last picture as long as it shows what is there now, else a new one."""
    return last if last is not None and last_at >= touch_at + SHOWS_S and age() <= FRESH_S else grab()


def now(seen=None, after=SHOWS_S):
    """What can be seen now. A new picture takes a third of a second, so the last one does if it was taken so long after the last touch, and if it
    isn't the one that has been looked at already."""
    return last if last is not None and last is not seen and last_at >= touch_at + after and age() <= NOW_S else grab()


def waited():
    """How many seconds of all this were only waiting for a picture."""
    return waiting


def age():
    """How many seconds ago the last picture was taken."""
    return time.monotonic() - last_at


# ---- touching the screen
def point():
    """How many pixels of the picture one point of the screen is. In points everything is about as large on every phone."""
    return bridge.density() / GAME.scale


def touched():
    """How many seconds ago the player has touched the game."""
    return bridge.touched() / 1000


def tap(x, y, ms=60) -> bool:
    """Taps there. False if Android has cancelled it, which it does when the player touches the screen, or if the game isn't in front."""
    return _touch(bridge.tap, *_on_screen(x, y), ms)


def swipe(x0, y0, x1, y1, ms) -> bool:
    return _touch(bridge.swipe, *_on_screen(x0, y0), *_on_screen(x1, y1), round(ms))


def walk(x0, y0, x1, y1, ms) -> bool:
    """Holds Roblox's thumbstick for so long: the touch begins at the first place, and you walk in the direction of the second one."""
    return _touch(bridge.walk, *_on_screen(x0, y0), *_on_screen(x1, y1), round(ms))


def _on_screen(x, y):
    (w, h), scale = GAME.size, GAME.scale
    return (GAME.left + int((min(max(x, 0), w - 1) + 0.5) * scale), GAME.top + int((min(max(y, 0), h - 1) + 0.5) * scale))


def _touch(how, *what):
    global touch_at
    try:
        return bool(how(*what))
    finally:
        touch_at = time.monotonic()


# ---- the rest of what windows.py and mac.py have
def front():
    """The window in front, if that is the game."""
    return GAME.hwnd if bridge.front() else None


def focus(hwnd) -> bool:
    """The app itself opens the game again if something has come up while nobody is there, see LooterService."""
    return front() == hwnd


def front_program():
    """What is in front instead stands in the log already, see LooterService."""
    return ""


def zoom(win):
    """The chat's place is a part of the picture here, however large Android shows everything."""
    return 1.0


def stay_awake(on):
    bridge.awake(bool(on))


def covered(hwnd, x, y) -> bool:
    """Whether a tap there would go to something else, like a message that has just popped up. This app's own bar lets it through."""
    return bool(bridge.covered(*_on_screen(x, y)))


def under(hwnd) -> bool:
    """Whether others lie over the game, so that there is no picture of it. Here there is one whenever it is in front."""
    return False


def cursor():
    return 0, 0


def comes_back():
    """There is no mouse to give back, and no window."""
    return lambda: None


def clicked() -> bool:
    """Where the player taps can't be seen here, only that."""
    return False


def log_of(win):
    return None


def other_font(win):
    """Nothing gives Roblox another font on a phone."""
    return False


def flashes() -> bool:
    return False


def from_screen(on):
    pass


def several_windows(on):
    return True


def memory():
    return 0, None


def swapped() -> bool:
    return False


def trusted():
    """Who may say that they are the one a report is for. Python brings the list of those along here."""
    return ssl.create_default_context()
