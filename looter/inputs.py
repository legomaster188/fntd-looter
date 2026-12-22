"""Real mouse and keyboard input (SendInput), the way Roblox wants it: the window in front,
the cursor really moved there, keys as scan codes. Also notices when the person at the PC
takes the mouse, so the macro can back off."""
import ctypes
import time
from ctypes import wintypes as wt

u32 = ctypes.WinDLL("user32", use_last_error=True)

# keys the macro may press. X (sell) is deliberately missing.
SCAN = {"1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06, "6": 0x07, "E": 0x12, "Q": 0x10}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


u32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
MOVE, LDOWN, LUP, ABSOLUTE, VDESK = 0x1, 0x2, 0x4, 0x8000, 0x4000
K_SCAN, K_UP = 0x8, 0x2


def _send(*items):
    arr = (INPUT * len(items))(*items)
    u32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def _mouse(flags, dx=0, dy=0):
    return INPUT(0, _U(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0)))


def cursor():
    p = wt.POINT()
    u32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


class Hands:
    """Input for one window at a time. `user_active()` is True for a few seconds after the
    cursor moved somewhere the macro didn't put it."""

    PAUSE_S = 5.0

    def __init__(self):
        self.left_at = None          # where the macro last left the cursor
        self.user_at = 0.0

    # ---- the person at the PC
    def user_active(self) -> bool:
        now = time.monotonic()
        if self.left_at is not None:
            x, y = cursor()
            if abs(x - self.left_at[0]) > 3 or abs(y - self.left_at[1]) > 3:
                self.user_at = now
                self.left_at = None
        return now - self.user_at < self.PAUSE_S

    # ---- focus
    def focus(self, hwnd) -> bool:
        """Bring the window in front. Windows only lets a background program do this right after
        a key event, so an Alt tap goes first (the classic workaround)."""
        if u32.GetForegroundWindow() == hwnd:
            return True
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)                      # SW_RESTORE
        _send(INPUT(1, _U(ki=KEYBDINPUT(0x12, 0, 0, 0, 0))), INPUT(1, _U(ki=KEYBDINPUT(0x12, 0, K_UP, 0, 0))))
        u32.SetForegroundWindow(hwnd)
        for _ in range(20):
            if u32.GetForegroundWindow() == hwnd:
                time.sleep(0.15)                         # let Roblox take the focus before input
                return True
            time.sleep(0.03)
        return False

    # ---- mouse (screen pixels)
    def move(self, x, y):
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        ax = int((x - vx) * 65535 / max(1, vw - 1))
        ay = int((y - vy) * 65535 / max(1, vh - 1))
        _send(_mouse(MOVE | ABSOLUTE | VDESK, ax, ay))
        time.sleep(0.02)
        _send(_mouse(MOVE, 1, 0))                        # a relative nudge: Roblox updates hover on a real move
        time.sleep(0.02)
        _send(_mouse(MOVE, -1, 0))
        self.left_at = cursor()

    def click(self, x=None, y=None, hold=0.06):
        if x is not None:
            self.move(x, y)
            time.sleep(0.06)
        _send(_mouse(LDOWN))
        time.sleep(hold)
        _send(_mouse(LUP))
        self.left_at = cursor()

    # ---- keys
    def key(self, name, hold=0.05):
        sc = SCAN[name]                                  # KeyError for anything not allowed (X)
        _send(INPUT(1, _U(ki=KEYBDINPUT(0, sc, K_SCAN, 0, 0))))
        time.sleep(hold)
        _send(INPUT(1, _U(ki=KEYBDINPUT(0, sc, K_SCAN | K_UP, 0, 0))))
