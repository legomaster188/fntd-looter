"""The macro's hands: moves, clicks and the few keys it may press. Also notices when the person at the
computer takes the mouse, so the macro can back off."""
import time

from . import system


class Hands:
    """Input for one window at a time. `user_active()` is True for a few seconds after the
    cursor moved somewhere the macro didn't put it."""

    PAUSE_S = 5.0

    def __init__(self):
        self.left_at = None          # where the macro last left the cursor
        self.user_at = 0.0

    def user_active(self) -> bool:
        now = time.monotonic()
        if self.left_at is not None:
            x, y = system.cursor()
            if abs(x - self.left_at[0]) > 3 or abs(y - self.left_at[1]) > 3:
                self.user_at = now
                self.left_at = None
        return now - self.user_at < self.PAUSE_S

    def focus(self, hwnd) -> bool:
        """Bring the window in front."""
        return system.focus(hwnd)

    def move(self, x, y):
        system.move(x, y)
        self.left_at = system.cursor()

    def click(self, x=None, y=None, hold=0.06):
        if x is not None:
            self.move(x, y)
            time.sleep(0.06)
        system.button(True)
        time.sleep(hold)
        system.button(False)
        self.left_at = system.cursor()

    def key(self, name, hold=0.05):
        """Only the keys the system files list: X (sell) isn't one of them."""
        system.key(name, True)
        time.sleep(hold)
        system.key(name, False)
