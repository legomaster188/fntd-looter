"""The macro's hands: moves, clicks and the few keys it may press. Also notices when the person at the
computer takes the mouse, so the macro can back off."""
import threading
import time

from . import system


class HandsOff(Exception):
    """It was stopped, or the person took the mouse, in the middle of a step."""


class Hands:
    """Input for one window at a time. `user_active()` is True for a few seconds after the
    cursor moved somewhere the macro didn't put it. From then on, and once `go()` says no, every
    move, click and key is refused with HandsOff."""

    PAUSE_S = 5.0

    def __init__(self, go=lambda: True):
        self.go = go
        self.left_at = ()            # where the macro last sent the cursor, and where it was right after
        self.user_at = -self.PAUSE_S
        self.clicking = threading.RLock()        # held while it clicks, so that nobody takes that for a click of yours
        self.last_click = -1.0, (0, 0)           # when that was, and where

    def user_active(self) -> bool:
        now = time.monotonic()
        if self.left_at:
            x, y = system.cursor()
            if all(abs(x - a) > 3 or abs(y - b) > 3 for a, b in self.left_at):
                self.user_at = now
                self.left_at = ()
        return now - self.user_at < self.PAUSE_S

    def _may(self):
        if not self.go() or self.user_active():
            raise HandsOff

    def focus(self, hwnd) -> bool:
        """Bring the window in front."""
        self._may()
        return system.focus(hwnd)

    def move(self, x, y):
        self._may()
        system.move(x, y)
        self.left_at = (x, y), system.cursor()

    def click(self, x=None, y=None, hold=0.06):
        if x is not None:
            self.move(x, y)
            time.sleep(0.06)
        self._may()
        with self.clicking:
            system.button(True)
            time.sleep(hold)
            system.button(False)
            system.clicked()                     # that one is known now
            self.last_click = time.monotonic(), system.cursor()

    def has_clicked(self):
        """Whether a click that is noticed now may still be its own. A busy computer can be late to tell about it."""
        (when, place), at = self.last_click, system.cursor()
        gone = time.monotonic() - when
        return gone < 0.3 or gone < 1 and all(abs(a - b) <= 3 for a, b in zip(place, at))

    def key(self, name, hold=0.05):
        """Only the keys the system files list: X (sell) isn't one of them."""
        self._may()
        system.key(name, True)
        time.sleep(hold)
        system.key(name, False)
