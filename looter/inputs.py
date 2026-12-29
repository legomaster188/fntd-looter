"""The macro's hands: moves, clicks and the few keys it may press. Also notices when the person at the
computer takes the mouse, so the macro can back off, and that nothing goes into a window of another program."""
import math
import threading
import time
from contextlib import contextmanager

from . import camera, layout, system


COVERED, YOURS = (("something else is in front of the game, so it waits until that is gone",
                   "You have touched the game, so it waits until you leave it alone for 5 seconds.") if layout.now.touch else
                  ("another window is in front of this one, so it waits until it can go on here",
                   "The mouse is yours, so it waits until you leave it alone for 5 seconds."))


HELD = "something else holds the mouse, so it can't click here. Is another macro or a remote desktop program running?"
SOON_S, QUIET_S = 10.0, 3.0             # when Windows refuses twice in this time to bring a window to the front, it closes what is in the way, once
#                                         nobody has pressed anything for so long
FAR, LATE = 12, 30                      # so many pixels from where it was sent, and still so after that many looks, each a hundredth of a second later

WAYS = "W", "WD", "D", "SD", "S", "SA", "A", "WA"        # what to hold to walk, each an eighth of a circle further to the right
STEP_S = 0.05                           # and meanwhile it asks so often whether it still may


class HandsOff(Exception):
    """It was stopped, the person took the mouse, or another window came to the front, in the middle of a step."""


class Unseen(HandsOff):
    """On a phone: it can't take that unit, because something is in front of it. The others may be free."""


class Hands:
    """Input for one window at a time. `user_active()` is True for a few seconds after the
    cursor moved somewhere the macro didn't put it. From then on, and once `go()` says no, every
    move, click and key is refused with HandsOff. So is what would go into another window than the
    one that focus() brought to the front. Only what is done in anyway() doesn't wait for the person."""

    PAUSE_S = 5.0
    knows_turns = True               # how far the camera turns
    eight = True                     # it only walks in the eight directions that there are keys for
    walked = turned = held = 0.0     # so many seconds the last walk really was, so many degrees the last turn, and so long the keys were down

    def __init__(self, go=lambda: True):
        self.go = go
        self.window = None           # the one that all of it is for
        self.left_at = ()            # where the macro last sent the cursor, and where it was right after. Or where you left it
        self.user_at = -self.PAUSE_S
        self.why = YOURS             # why it waits
        self.firm = False            # whether it goes on although you use the mouse
        self.tells = lambda what, *at: None      # gets to know what it did, and where
        self.covered_at = -self.PAUSE_S          # when something was in the way in one window. Only that one waits then
        self.clicking = threading.RLock()        # held while it clicks, so that nobody takes that for a click of yours
        self.last_click = -1.0, (0, 0)           # when that was, and where
        self.refused = self.quiet_at = -60.0     # when Windows last wouldn't bring a window to the front, and since when nobody has pressed anything

    def begin(self):
        """You have pressed Start: it goes on right away, wherever you have put the mouse until now."""
        self.left_at, self.user_at = (), -self.PAUSE_S

    def waits(self):
        """Why it does nothing for these few seconds, or None."""
        return self.why if time.monotonic() - max(self.user_at, self.covered_at) < self.PAUSE_S else None

    def yours(self):
        """You do something at the computer yourself, so it begins to wait."""
        self.user_at, self.why, self.left_at = time.monotonic(), YOURS, ()

    def user_active(self) -> bool:
        now, (x, y) = time.monotonic(), system.cursor()
        if self.left_at and all(abs(x - a) > 3 or abs(y - b) > 3 for a, b in self.left_at):
            self.yours()
        waits = now - self.user_at < self.PAUSE_S
        if waits and not self.left_at:
            self.left_at = ((x, y),)            # when you move it again, that begins anew
        return waits

    def notices(self):
        """From here on it can tell by the cursor that you use the mouse. A click of its own does that, too, but not every step has one."""
        self.left_at = self.left_at or (system.cursor(),)

    def rests(self):
        """How long ago you moved the mouse, as user_active() has noticed it."""
        return time.monotonic() - self.user_at

    @contextmanager
    def anyway(self):
        """For the few things that can't wait, like Play Again: in here it takes the mouse for a moment also while you use it. After that
        the cursor and the window that was in front are back where you had them."""
        back, self.firm = system.comes_back(), True
        try:
            yield
        finally:
            self.firm = False
            back()
            self.left_at = (system.cursor(),)

    def _may(self):
        if not self.go() or not self.firm and self.user_active():
            raise HandsOff

    def _reaches(self, *at):
        """The same, and what it does now gets to its window: that is still in front, and nothing is on top of it there."""
        self._may()
        if self.window is not None and (system.front() != self.window or at and system.covered(self.window, *at)):
            self._waits_for(COVERED + ".")
            if system.front() != self.window:        # that was you, so all of them wait
                self.user_at = self.covered_at
            raise HandsOff(COVERED)

    def _waits_for(self, why):
        """From now on, but only in this one window. The others may be free."""
        self.covered_at, self.why = time.monotonic(), why[0].upper() + why[1:]

    def covered(self, x, y):
        """Whether something of another program is on top of its window there."""
        return self.window is not None and system.covered(self.window, x, y)

    def focus(self, hwnd) -> bool:
        """Bring the window in front. All that comes next is for that one. While the start menu is open, or the search or another one of those
        that go away as soon as you click elsewhere, Windows lets no program do that. So the next time it presses Esc, or if something else is in
        the way, it clicks on the window's title bar. But not while you type in there."""
        self._may()
        now = time.monotonic()
        again = now - self.refused < SOON_S
        if again and now - system.used() > self.refused + 0.1:     # else that was its own last try, which presses Alt
            self.quiet_at = now - system.used()
        there, now = system.focus(hwnd), time.monotonic()
        if not there and not again:
            self.quiet_at = now
        elif not there and (self.firm or now - self.quiet_at >= QUIET_S):
            self._may()                          # Windows takes half a second and more to refuse
            there = system.closes_menu() and system.focus(hwnd) or self._takes_its_title(hwnd)
        self.refused = -60.0 if there else time.monotonic()
        self.window = hwnd if there else None
        return there

    def _takes_its_title(self, hwnd):
        """That click. Whether the window is in front then."""
        at = system.title(hwnd)
        if at is None:
            return False
        self._may()                              # that takes a while, too
        with self.clicking:
            system.press(*at, 0.03)
            system.clicked()                     # that one is known now
            self.last_click = time.monotonic(), at
        self.left_at = at, system.cursor()
        self.tells("title", *at)
        for _ in range(20):
            if system.front() == hwnd:
                time.sleep(0.15)                 # the game takes that in first
                return True
            time.sleep(0.03)
        return False

    def move(self, x, y):
        self._reaches(x, y)
        system.move(x, y)
        self.left_at = (x, y), system.cursor()
        if not self.firm:                            # else each click takes the cursor there itself
            self._arrives(x, y)

    def _arrives(self, x, y):
        """Waits until the cursor is there. If it stays away, nothing may be clicked: never on what just happens to be where it is."""
        for _ in range(LATE):
            at = system.cursor()
            if max(abs(at[0] - x), abs(at[1] - y)) <= FAR or not system.on_screen(x, y):       # what is outside it can't reach, so it stops at the edge
                return
            self._may()
            time.sleep(0.01)
        self.tells("the mouse stays", *at)
        self._waits_for(HELD)
        raise HandsOff(HELD)

    def click(self, x=None, y=None, hold=0.06):
        if x is not None:
            self.move(x, y)
            time.sleep(0.06)
        at = (x, y) if self.firm and x is not None else system.cursor()
        self._reaches(*at)
        with self.clicking:
            if self.firm:
                system.press(*at, hold)
            else:
                system.button(True)
                time.sleep(hold)
                system.button(False)
            system.clicked()                     # that one is known now
            self.last_click = time.monotonic(), system.cursor()
        self.tells("click", *at)

    def has_clicked(self):
        """Whether a click that is noticed now may still be its own. A busy computer can be late to tell about it."""
        (when, place), at = self.last_click, system.cursor()
        gone = time.monotonic() - when
        return gone < 0.3 or gone < 1 and all(abs(a - b) <= 3 for a, b in zip(place, at))

    def key(self, name, hold=0.05):
        """Only the keys the system files list: X (sell) isn't one of them."""
        self._reaches()
        system.key(name, True)
        time.sleep(hold)
        system.key(name, False)
        self.tells(name)

    def walk(self, angle, seconds):
        """Walks for so long, that many degrees to the right of where the camera looks. Only in the lobby: in a match you have to stay where it
        has begun. Returns how long it really was. That is in `walked` as well, for when it had to stop."""
        self.walked = 0.0
        try:
            self._hold(WAYS[round(angle / 45) % 8], seconds)
        finally:
            self.walked = self.held
        return self.walked

    def turn(self, angle):
        """Turns the camera so many degrees to the right, or to the left if that is less than 0. In the lobby: in a match see key(). How far it
        really was is in `turned`, for when it had to stop."""
        name, self.turned = "RIGHT" if angle > 0 else "LEFT", 0.0
        try:
            self._hold((name,), camera.hold(angle))
        finally:
            self.turned = math.copysign(max(0.0, self.held - camera.LATE_S) * camera.DEGREES_S, angle)
        self.tells(name)

    def _hold(self, keys, seconds):
        """Holds these keys for so long, or until it has to let go. How long it really was is in `held`."""
        self.held = 0.0
        self._keeps_the_mouse_in_mind()
        self._reaches()
        began = time.monotonic()
        try:
            for name in keys:
                system.key(name, True)
            while (left := seconds - (time.monotonic() - began)) > 1e-4:
                time.sleep(min(STEP_S, left))
                self._reaches()
        finally:
            for name in keys[::-1]:
                system.key(name, False)
            self.held = time.monotonic() - began

    def _keeps_the_mouse_in_mind(self):
        """In the lobby it moves no mouse. So it has to know where that is to notice that you do."""
        self.left_at = self.left_at or (system.cursor(),)

    def went(self, angle):
        """So far it has really turned. With a key that is the same on every computer."""

    def sell(self, is_open, hold=0.05):
        """X, which sells the unit whose card is open. It can't be taken back, so is_open() has a look right before whether there still is
        such a card. Without one it isn't pressed. Returns whether it was."""
        self._reaches()
        if not is_open():
            return False
        self._reaches()                          # looking takes a moment
        system.sell(True)
        time.sleep(hold)
        system.sell(False)
        self.tells("X")
        return True
