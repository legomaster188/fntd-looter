"""Everything that talks to Windows: finding the Roblox windows and taking their picture, letting several
of them run, the mouse, the keys and the F keys. mac.py has the same functions for a Mac.

Windows is asked for the picture of a window (PrintWindow), so that one can be watched while it sits behind other windows.
On some computers the game turns white for a moment then, so there it is copied where that can be done, see `grab`.
Input is SendInput, the way Roblox wants it: the window in front, the cursor really moved there,
keys as scan codes."""
import ctypes
import os
import re
import threading
import time
from ctypes import wintypes as wt
from dataclasses import dataclass
from pathlib import Path

import numpy as np

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
dwm = ctypes.windll.dwmapi
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
kbase = ctypes.WinDLL("kernelbase")
nt = ctypes.WinDLL("ntdll")
try:
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2: real pixels
except Exception:
    pass

PW_RENDERFULLCONTENT = 2
STILL_S, OWN_AGAIN_S = 5.0, 10.0        # a copied picture that doesn't change for so long gets compared, and one that was wrong again
#                                         after that long
ALIKE, FLAT = 6.0, 4.0                  # so far apart the brightness of two pictures of the same game can be, and with less contrast
#                                         than that there is nothing to compare
FLASHED, WITHIN_S, WHITE = 3, 60.0, 250  # white pictures in how many seconds mean that Roblox flashes here, and how bright those are
ASK_S, SOON_S = 3.0, 1.0                # a window that flashes is asked no more often than that while it can be seen, and at the end of a
#                                         night, when Play Again can come up any moment
ANSWER_S = 3.0                          # so long it waits for a window to answer. One that hangs doesn't
OLD_S = 10.0                            # and so old the answer can be that tells what lies under a window on top of the game
ROBLOX = "robloxplayerbeta.exe"
LOGS = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "logs"

# handles are pointer sized: declare them, or ctypes cuts them to 32 bits
_vp = ctypes.c_void_p
for fn, res, args in (
    (u32.GetDC, _vp, [wt.HWND]),
    (u32.ReleaseDC, ctypes.c_int, [wt.HWND, _vp]),
    (u32.PrintWindow, wt.BOOL, [wt.HWND, _vp, wt.UINT]),
    (u32.WindowFromPoint, wt.HWND, [wt.POINT]),
    (u32.MonitorFromPoint, _vp, [wt.POINT, wt.DWORD]),
    (u32.GetAncestor, wt.HWND, [wt.HWND, wt.UINT]),
    (u32.GetWindowRect, wt.BOOL, [wt.HWND, _vp]),
    (u32.SetWindowPos, wt.BOOL, [wt.HWND, _vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]),
    (dwm.DwmGetWindowAttribute, ctypes.c_long, [wt.HWND, wt.DWORD, _vp, wt.DWORD]),
    (u32.SendMessageTimeoutW, _vp, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, _vp]),
    (g32.CreateCompatibleDC, _vp, [_vp]),
    (g32.CreateCompatibleBitmap, _vp, [_vp, ctypes.c_int, ctypes.c_int]),
    (g32.SelectObject, _vp, [_vp, _vp]),
    (g32.DeleteObject, wt.BOOL, [_vp]),
    (g32.DeleteDC, wt.BOOL, [_vp]),
    (g32.BitBlt, wt.BOOL, [_vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, _vp, ctypes.c_int, ctypes.c_int, wt.DWORD]),
    (g32.GetDIBits, ctypes.c_int, [_vp, _vp, wt.UINT, wt.UINT, _vp, _vp, wt.UINT]),
    (k32.OpenProcess, _vp, [wt.DWORD, wt.BOOL, wt.DWORD]),
    (k32.CloseHandle, wt.BOOL, [_vp]),
    (k32.QueryFullProcessImageNameW, wt.BOOL, [_vp, wt.DWORD, wt.LPWSTR, _vp]),
    (k32.K32EnumProcesses, wt.BOOL, [_vp, wt.DWORD, _vp]),
    (k32.CreateMutexW, _vp, [_vp, wt.BOOL, wt.LPCWSTR]),
    (k32.OpenEventW, _vp, [wt.DWORD, wt.BOOL, wt.LPCWSTR]),
    (k32.GetCurrentProcess, _vp, []),
    (k32.SetPriorityClass, wt.BOOL, [_vp, wt.DWORD]),
    (k32.DuplicateHandle, wt.BOOL, [_vp, _vp, _vp, _vp, wt.DWORD, wt.BOOL, wt.DWORD]),
    (kbase.CompareObjectHandles, wt.BOOL, [_vp, _vp]),
    (nt.NtQuerySystemInformation, ctypes.c_ulong, [ctypes.c_int, _vp, wt.ULONG, _vp]),
):
    fn.restype, fn.argtypes = res, args


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


@dataclass
class Window:
    hwnd: int
    pid: int
    title: str
    soon: bool = False                  # whether there is something in it now that must not be missed

    def alive(self) -> bool:
        return bool(u32.IsWindow(self.hwnd))

    def client_rect(self):
        """(x, y, w, h) of the client area in screen pixels."""
        r = wt.RECT()
        u32.GetClientRect(self.hwnd, ctypes.byref(r))
        p = wt.POINT(0, 0)
        u32.ClientToScreen(self.hwnd, ctypes.byref(p))
        return p.x, p.y, r.right, r.bottom

    def minimized(self) -> bool:
        return bool(u32.IsIconic(self.hwnd))


def roblox_windows():
    """Every visible Roblox player window, in z-order. Also one that hangs: Windows hides it meanwhile."""
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd) and not u32.IsHungAppWindow(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(hwnd, cls, 64)
        if buf.value == "Roblox" and cls.value != "ApplicationFrameWindow":
            pid = wt.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if _exe(pid.value) == ROBLOX:
                found.append(Window(hwnd, pid.value, buf.value))
        return True

    u32.EnumWindows(cb, 0)
    return found


def _exe(pid):
    """The file name of a running program, in small letters."""
    return os.path.basename(_path(pid)).lower()


def other_font(win):
    """Whether this Roblox shows all its texts in a font that you chose in Bloxstrap, or in a program made from it. They have the list of
    each kind of letters point to that file. The file itself stays there when you take it out again, so it tells nothing."""
    path = _path(win.pid)
    try:
        kind = Path(path).parent / "content" / "fonts" / "families" / "PressStart2P.json"          # what the game uses
        return bool(path) and "CustomFont" in kind.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _path(pid):
    """Where a running program is, or ""."""
    h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wt.DWORD(520)
        k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        return buf.value
    finally:
        k32.CloseHandle(h)


@dataclass
class Own:
    """What is known about a window's own surface: whether the game draws right into it."""
    size: tuple
    works: bool = False
    again_at: float = 0.0      # when to find out next
    last: object = None        # some of its points, and since when they are like that
    since: float = 0.0
    seen: bool = False         # whether the picture before was one


_own, _screen = {}, False                            # window -> Own, and whether pictures come from the screen
_asked, _flashed = {}, []                            # window -> when it was asked for its picture, and when one was white instead
_waiting = {}                                        # window that hangs -> the thread that still waits for its picture
_under = set()                                       # windows that others lay over when their picture was to be copied from the screen
_rest = {}                                           # window in front with something on top of it -> when it last gave a picture, and that
_apart = set()                                       # windows of this app that stay open while it plays


def from_screen(on):
    """With this on the picture of a window is copied from the screen. One that is under others still gets asked for it, but only
    now and then if a part of it can be seen."""
    global _screen
    if not on and _screen:
        _flashed.clear(), _under.clear(), _rest.clear()
    _screen = on


def under(hwnd) -> bool:
    """Whether its picture can't be copied from the screen, because windows of other programs or other games lie over it. Then it is
    only seen now and then, or not at all, until it comes to the front."""
    return hwnd in _under


def apart(frame):
    """A window of this app that may lie on a game for hours, like the one that shows what it sees. What the app's own windows cover
    is black in a picture from the screen. That is right before Start, when the app itself is in front, but behind this one the game
    would never be seen. So with it on top the game is asked for its picture, as under the window of another program. frame: what Tk
    calls that window, a number in hex."""
    _apart.add(int(frame, 16))


def flashes() -> bool:
    """Whether Roblox shows white here whenever it is asked for its picture. Some of the pictures are plain white then."""
    return len(_flashed) >= FLASHED and _flashed[-1] - _flashed[-FLASHED] < WITHIN_S


def grab(win: Window):
    """The window's client area as a BGR array, or None (minimized, gone, or a black or white frame).

    Where the game draws into its window the old way, the window's own surface has the picture, too, and that gets copied: such
    a game shows white for a moment whenever Windows is asked for the picture."""
    if not win.alive() or win.minimized():
        return None
    x, y, w, h = win.client_rect()
    if w < 100 or h < 100:
        return None
    img = _on_the_screen(win.hwnd, x, y, w, h, SOON_S if win.soon else ASK_S) if _screen else _its_picture(win.hwnd, w, h)
    if img is None or img.max() < 8:                 # a black frame: the window isn't drawing
        return None
    return img


def _on_the_screen(hwnd, x, y, w, h, every=ASK_S):
    """What this app's own windows cover is black in it: before Start they are in front of the game. But not one that stays open
    while it plays, see apart."""
    over = [_in_front(hwnd, x + 2 + (w - 5) * i / 15, y + 2 + (h - 5) * j / 11) for j in range(12) for i in range(16)]
    ours = [one not in _apart and _of_this_app(one) for one in set(over) if one]
    if None in over and all(ours):
        _under.discard(hwnd), _rest.pop(hwnd, None)
        img = _copy(w, h, at=(x, y))
        for left, top, right, bottom in ours if img is not None else ():
            img[max(0, top - y):max(0, bottom - y), max(0, left - x):max(0, right - x)] = 0
        return img
    if None in over and front() == hwnd:
        _under.discard(hwnd)
        return _around(hwnd, x, y, w, h, [_where(one) for one in set(over) if one], every)
    _under.add(hwnd)
    now = time.monotonic()
    if None in over and now - _asked.get(hwnd, -every) < every:
        return None
    _asked[hwnd] = now
    return _ask(hwnd, w, h)


def _around(hwnd, x, y, w, h, over, every):
    """The picture of a game that is in front, with windows on top of it that stay there, like a small one with a video. Around them it is copied
    from the screen. What lies under them is from when the game was last asked for its picture, and black once that is too long ago."""
    now, img = time.monotonic(), _copy(w, h, at=(x, y))              # that comes first, because the game shows white when it is asked
    for one, (when, _) in list(_rest.items()):
        if now - when > OLD_S:                                       # a button that was there would stay there, and so would closed windows
            _rest.pop(one, None)
    if now - _asked.get(hwnd, -every) >= every:
        _asked[hwnd], got = now, _ask(hwnd, w, h)
        if got is not None:
            _rest[hwnd] = now, got
            return got.copy()
    if img is None:
        return None
    under = [(slice(max(0, r[1] - y), max(0, r[3] - y)), slice(max(0, r[0] - x), max(0, r[2] - x))) for r in over if r]
    for part in under:
        img[part] = 255
    if img[::8, ::8].min() >= WHITE:                                 # it still does
        return None
    _, rest = _rest.get(hwnd, (0, None))
    for part in under:
        img[part] = rest[part] if rest is not None and rest.shape == img.shape else 0
    return img


def _ask(hwnd, w, h):
    """The picture a window gives when it is asked for it, or None if it is plain white."""
    img = _in_time(hwnd, w, h)
    if img is not None and img[::8, ::8].min() >= WHITE:
        if _own.setdefault(hwnd, Own((w, h))).seen:                  # not while it starts
            _flashed.append(time.monotonic())
            _own[hwnd].seen = False
        return None
    if img is not None:
        _own.setdefault(hwnd, Own((w, h))).seen = True
    return img


def _in_time(hwnd, w, h):
    """That picture, or None if it takes too long. The window paints itself for it, and until that is done Windows keeps whoever
    has asked waiting. With one that hangs that would be all the accounts, so a thread of its own does it."""
    if hwnd in _waiting and _waiting[hwnd].is_alive():
        return None
    got = []

    def ask():
        try:
            got.append(_copy(w, h, hwnd, ask=True))
        except Exception as ex:                      # that belongs into the log, so it goes on below
            got.append(ex)
    asks = threading.Thread(target=ask, daemon=True)
    asks.start()
    asks.join(ANSWER_S)
    if not got:
        _waiting[hwnd] = asks
        return None
    if isinstance(got[0], Exception):
        raise got[0]
    return got[0]


def _its_picture(hwnd, w, h):
    now, own = time.monotonic(), _own.get(hwnd)
    if own is None or own.size != (w, h):
        own = _own[hwnd] = Own((w, h))
    if own.works:
        img = _copy(w, h, hwnd)
        some = None if img is None else img[::16, ::16]
        if some is not None and not np.array_equal(some, own.last):
            own.last, own.since = some.copy(), now
        if some is not None and now - own.since < STILL_S:
            return img
    img = _ask(hwnd, w, h)
    if img is not None and (own.works or now >= own.again_at):
        own.works = _alike(img, _copy(w, h, hwnd))
        own.again_at, own.since = now + OWN_AGAIN_S, now
    return img


def _alike(img, other):
    """Whether two pictures taken right after each other show the same."""
    if other is None or img.std() < FLAT:
        return False
    a, b = (one[::4, ::4].astype(np.int16) for one in (img, other))
    return float(np.abs(a - b).mean()) < ALIKE


def _copy(w, h, hwnd=None, at=(0, 0), ask=False):
    """What a window has drawn itself, or what is there on the screen, as a BGR array. With `ask` the window is asked for its
    picture instead, that also has what the game hands over without drawing it into the window."""
    dc = u32.GetDC(hwnd)
    mdc = g32.CreateCompatibleDC(dc)
    bmp = g32.CreateCompatibleBitmap(dc, w, h)
    old = g32.SelectObject(mdc, bmp)
    try:
        # flag 1 = client area only, 2 = render DirectX content too
        if not (u32.PrintWindow(hwnd, mdc, 1 | PW_RENDERFULLCONTENT) if ask else g32.BitBlt(mdc, 0, 0, w, h, dc, *at, 0x00CC0020)):
            return None
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = (ctypes.c_ubyte * (w * h * 4))()
        g32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        return np.frombuffer(buf, np.uint8).reshape(h, w, 4)[:, :, :3].copy()
    finally:
        g32.SelectObject(mdc, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mdc)
        u32.ReleaseDC(hwnd, dc)


_wrote = {}                                          # log file -> the thread that wrote its first line


def log_of(win):
    """The log file Roblox writes for this window, or None. Its first line is from the thread that made the window."""
    thread, found = u32.GetWindowThreadProcessId(win.hwnd, None), None
    for path in LOGS.glob("*_Player_*.log"):
        try:
            if path.name not in _wrote:
                with open(path, "rb") as f:
                    first = re.search(rb"(?m)^\d{4}-\d\d-\d\dT[^,\n]*,[^,\n]*,([0-9a-f]+),", f.read(8192))
                if first is None:                    # just begun
                    continue
                _wrote[path.name] = int(first[1], 16)
            if _wrote[path.name] == thread:          # numbers come back once a thread is gone: the newest log is it
                found = max(found or path, path, key=lambda p: p.stat().st_mtime)
        except OSError:
            continue
    return found


CLOSED = b"shutDown: (stage"                         # Roblox writes that when its window gets closed, by whoever. After a crash its log just breaks off


def crashed(win, path):
    """Whether the Roblox that this window belonged to has crashed, or something has ended it from outside. path: its log. None if that can't be told."""
    if _exe(win.pid) == ROBLOX:                      # it goes on without a window, next to the clock
        return False
    try:
        with open(path or "", "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - 65536))
            return CLOSED not in f.read()
    except OSError:
        return None


def work_area():
    """(left, top, right, bottom) of the main screen without the taskbar."""
    r = wt.RECT()
    u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


def undisturbed() -> bool:
    """Whether a new window of this app would take the keyboard from nobody. On Windows it never does."""
    return True


def front():
    """The window in front."""
    return u32.GetForegroundWindow()


def front_program() -> str:
    """The file name of the program whose window is in front. If Windows doesn't tell that, what kind of window it is, and "" if there is none,
    as on its lock screen. Both for Explorer: the taskbar is one of its windows, and so is each folder."""
    hwnd, pid, kind = u32.GetForegroundWindow(), wt.DWORD(), ctypes.create_unicode_buffer(60)
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name, kind = _exe(pid.value) if pid.value else "", kind.value if u32.GetClassNameW(hwnd, kind, 60) else ""
    return f"{name} ({kind})" if name == "explorer.exe" and kind else name or kind


def zoom(win) -> float:
    """How much larger than usual Windows shows everything on the screen that window is on: 1.25 where it is set to 125%. Roblox
    draws its chat and its own buttons that much larger too. 1 where Windows doesn't tell."""
    try:
        return min(3.0, max(1.0, u32.GetDpiForWindow(win.hwnd) / 96))
    except (AttributeError, OSError):                # a Windows from before 2016
        return 1.0


def covered(hwnd, x, y) -> bool:
    """Whether a click there would go to another program, because a window of that one is on top."""
    return bool(_on_top(hwnd, x, y))


def _on_top(hwnd, x, y):
    """The window of another program that is on top of this one there, None if there is none, and 0 beside the screen."""
    ours, theirs, there = wt.DWORD(), wt.DWORD(), u32.WindowFromPoint(wt.POINT(int(x), int(y)))
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(ours))
    u32.GetWindowThreadProcessId(there, ctypes.byref(theirs))
    return None if theirs.value == ours.value else u32.GetAncestor(there, 2) if theirs.value else 0


def _in_front(hwnd, x, y):
    """As _on_top, but only where that window hides this one. Around its frame Windows gives a window some pixels that take its
    clicks and show nothing: of two that stand side by side, the one clicked last lies that much over the other."""
    over = _on_top(hwnd, x, y)
    return over if not over or _shows(over, x, y) else None


EDGE = 32                               # a window reaches at most so many pixels further than what it shows, on each side


def _shows(hwnd, x, y) -> bool:
    """Whether that window can be seen there: inside the frame that it shows. If Windows doesn't say, it can. So it can further
    inside the window than such an edge is wide: there the frame isn't counted in the same pixels as the window, as on a PC where
    this app can't count in real ones."""
    shown, all_of_it = wt.RECT(), wt.RECT()
    if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(shown), ctypes.sizeof(shown)) or not u32.GetWindowRect(hwnd, ctypes.byref(all_of_it)):
        return True
    if shown.left <= x < shown.right and shown.top <= y < shown.bottom:
        return True
    return min(x - all_of_it.left, all_of_it.right - 1 - x, y - all_of_it.top, all_of_it.bottom - 1 - y) >= EDGE


def _where(hwnd):
    """Where a window is on the screen, as (left, top, right, bottom), or None if it is gone."""
    r = wt.RECT()
    return (r.left, r.top, r.right, r.bottom) if u32.GetWindowRect(hwnd, ctypes.byref(r)) else None


def _of_this_app(hwnd):
    """The same if this app has made that window, else None."""
    pid = wt.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _where(hwnd) if pid.value == os.getpid() else None


# ---------------------------------------------------------------- several Roblox windows

ONE_WINDOW = "ROBLOX_singletonEvent"                 # the first Roblox makes an event with this name; the next one
_held = None                                         # finds it there, and one of the two closes

_ROW = np.dtype([("object", "u8"), ("pid", "u8"), ("handle", "u8"), ("access", "u4"), ("trace", "u2"),
                 ("kind", "u2"), ("flags", "u4"), ("spare", "u4")])


def several_windows(on):
    """Lets any number of Roblox windows run, one per account. True while it does.

    With a mutex of ours under the event's name, Roblox can't make its event and every window runs on its own.
    A Roblox that was open first has the event already, so that gets closed. Ours lasts until this app closes."""
    global _held
    if not on:
        if _held:
            k32.CloseHandle(_held)
        _held = None
        return False
    if not _held:
        _held = k32.CreateMutexW(None, False, ONE_WINDOW)
    if not _held:
        _close_event()
        _held = k32.CreateMutexW(None, False, ONE_WINDOW)
    return bool(_held)


def _close_event():
    """Closes the event in every open Roblox. It is the one that is the same thing as our own handle to it."""
    ours = k32.OpenEventW(0x100000, False, ONE_WINDOW)       # SYNCHRONIZE
    if not ours:
        return
    rows = _all_handles()
    kind = rows["kind"][(rows["pid"] == os.getpid()) & (rows["handle"] == ours)]
    for pid in _roblox_processes():
        process = k32.OpenProcess(0x40, False, pid)          # PROCESS_DUP_HANDLE
        if not process:
            continue
        for handle in rows["handle"][(rows["pid"] == pid) & np.isin(rows["kind"], kind)].tolist():
            copy = _vp()
            if k32.DuplicateHandle(process, handle, k32.GetCurrentProcess(), ctypes.byref(copy), 0, False, 2):
                same = kbase.CompareObjectHandles(copy, ours)
                k32.CloseHandle(copy)
                if same:
                    k32.DuplicateHandle(process, handle, None, None, 0, False, 1)      # DUPLICATE_CLOSE_SOURCE
        k32.CloseHandle(process)
    k32.CloseHandle(ours)


def _all_handles():
    """Every handle open on this computer: which program has it, its number there, and what kind of thing it is."""
    size, need = 1 << 24, wt.ULONG()
    while True:
        memory = ctypes.create_string_buffer(size)
        status = nt.NtQuerySystemInformation(64, memory, size, ctypes.byref(need))     # SystemExtendedHandleInformation
        if status != 0xC0000004:                             # STATUS_INFO_LENGTH_MISMATCH: the list didn't fit
            break
        size = need.value + (1 << 20)
    count = int(np.frombuffer(memory, "u8", 1)[0]) if status == 0 else 0
    return np.frombuffer(memory, _ROW, count, 16)


def _roblox_processes():
    """Every running Roblox, also the one without a window that sits next to the clock."""
    pids, size = (wt.DWORD * 8192)(), wt.DWORD()
    k32.K32EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(size))
    return [pid for pid in pids[:size.value // 4] if _exe(pid) == ROBLOX]


# ---------------------------------------------------------------- mouse and keys

# keys the macro may press. X (sell) is deliberately missing: that is sell(), and only Hands.sell() uses it
SCAN = {"1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06, "6": 0x07, "E": 0x12, "Q": 0x10, "F": 0x21, "LEFT": 0x4B, "RIGHT": 0x4D,
        "W": 0x11, "A": 0x1E, "S": 0x1F, "D": 0x20}      # these are for walking in the lobby, see Hands.walk


MENUS = {"searchhost.exe", "searchapp.exe", "searchui.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "shellhost.exe"}
OVERVIEW = {"XamlExplorerHostIslandWindow", "Windows.UI.Core.CoreWindow", "MultitaskingViewFrame"}      # those of Explorer's that show all windows


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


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
MOVE, LDOWN, LUP, RDOWN, RUP, ABSOLUTE, VDESK = 0x1, 0x2, 0x4, 0x8, 0x10, 0x8000, 0x4000
K_SCAN, K_UP, K_ARROW = 0x8, 0x2, 0x1            # without the last one an arrow is a key of the number pad


def _send(*items):
    arr = (INPUT * len(items))(*items)
    u32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def _mouse(flags, dx=0, dy=0):
    return INPUT(0, _U(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0)))


def cursor():
    p = wt.POINT()
    u32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def used() -> float:
    """How many seconds ago somebody last used the mouse or the keyboard. What this app does with them counts as well."""
    last = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO))
    return ((k32.GetTickCount() - last.dwTime) & 0xFFFFFFFF) / 1000 if u32.GetLastInputInfo(ctypes.byref(last)) else 3600.0


def on_screen(x, y) -> bool:
    """Whether that spot is on one of the screens. The cursor can't leave them."""
    return bool(u32.MonitorFromPoint(wt.POINT(int(x), int(y)), 0))


def swapped() -> bool:
    """Whether left and right are swapped, the way left-handed people may have it. What is sent to Windows and asked from it
    are the buttons of the mouse itself, so the main one is on the right then."""
    return bool(u32.GetSystemMetrics(23))


_was_down = False
u32.GetAsyncKeyState.restype = ctypes.c_short


def _state(key):
    """Whether a key or a button is down now, and whether it went down since the last time this was asked."""
    state = u32.GetAsyncKeyState(key)
    return bool(state & 0x8000), bool(state & 1)


def clicked() -> bool:
    """Whether the main mouse button went down since the last time this was asked."""
    global _was_down
    down, since = _state(2 if swapped() else 1)
    went_down, _was_down = since or down and not _was_down, down
    return went_down


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                ("rest", ctypes.c_uint64 * 5)]


def memory():
    """How much memory this computer has, and how much of it is free, in GB. (0, None) if that can't be told."""
    now = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
    return (now.ullTotalPhys / 2 ** 30, now.ullAvailPhys / 2 ** 30) if k32.GlobalMemoryStatusEx(ctypes.byref(now)) else (0, None)


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("faults", wt.DWORD), ("rest", ctypes.c_size_t * 8), ("private", ctypes.c_size_t)]


def own_memory():
    """How much memory this app itself has, and how much all programs together can still get, with the page file, in GB. That can be at its end
    while some of the computer's own memory is free. (None, None) if it can't be told."""
    now, mine = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX)), PROCESS_MEMORY_COUNTERS_EX(cb=ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX))
    told = k32.GlobalMemoryStatusEx(ctypes.byref(now)) and k32.K32GetProcessMemoryInfo(wt.HANDLE(-1), ctypes.byref(mine), mine.cb)
    return (mine.private / 2 ** 30, now.rest[1] / 2 ** 30) if told else (None, None)


def share_the_processor():
    """It gets as much of it as a game does. With a lower priority it only got what they left, and when they left nothing its window went
    white. It has to say so, because it has the priority of whatever started it."""
    k32.SetPriorityClass(k32.GetCurrentProcess(), 0x20)                      # NORMAL_PRIORITY_CLASS


def stay_awake(on):
    """As long as this is on, the computer doesn't go to sleep and the screen doesn't switch off by itself, as with a video. It
    counts for the thread that asks, and ends with it."""
    k32.SetThreadExecutionState(0x80000003 if on else 0x80000000)            # ES_CONTINUOUS, with _SYSTEM_ and _DISPLAY_REQUIRED


def focus(hwnd) -> bool:
    """Bring the window in front. Windows only lets a background program do this right after
    a key event, so an Alt tap goes first (the classic workaround)."""
    if u32.GetForegroundWindow() == hwnd:
        return True
    if u32.IsIconic(hwnd):
        if not u32.SendMessageTimeoutW(hwnd, 0, 0, 0, 2, int(1000 * ANSWER_S), None):                # SMTO_ABORTIFHUNG
            return False                             # it hangs, and what comes next would wait for it
        u32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    _send(INPUT(1, _U(ki=KEYBDINPUT(0x12, 0, 0, 0, 0))), INPUT(1, _U(ki=KEYBDINPUT(0x12, 0, K_UP, 0, 0))))
    u32.SetForegroundWindow(hwnd)
    for _ in range(20):
        if u32.GetForegroundWindow() == hwnd:
            time.sleep(0.15)                         # let Roblox take the focus before input
            return True
        time.sleep(0.03)
    return False


def closes_menu() -> bool:
    """While the start menu, the search, quick settings, the notifications or the overview of all windows are open, Windows lets no program bring
    a window to the front. Esc closes them. Pressed only if one of them is in front. Whether it has gone."""
    hwnd, program, kind = u32.GetForegroundWindow(), front_program(), ctypes.create_unicode_buffer(60)
    if program not in MENUS and not (program.startswith("explorer.exe") and u32.GetClassNameW(hwnd, kind, 60) and kind.value in OVERVIEW):
        return False
    for up in 0, K_UP:
        _send(INPUT(1, _U(ki=KEYBDINPUT(0, 0x01, K_SCAN | up, 0, 0))))
        time.sleep(0.05)
    for _ in range(25):
        if u32.GetForegroundWindow() != hwnd:
            return True
        time.sleep(0.02)
    return False


def title(hwnd):
    """A place on the title bar of this window to click, or None. In full screen it has none. If a large window hides all of it, this one goes above
    that first. Windows lets a program do so at any time, only not take the front."""
    inside, frame, part, places = wt.POINT(0, 0), wt.RECT(), ctypes.c_size_t(), []
    if u32.IsIconic(hwnd) or not u32.GetClientRect(hwnd, ctypes.byref(frame)) or not u32.ClientToScreen(hwnd, ctypes.byref(inside)):
        return None
    y = inside.y - 8                                 # right above the game. A title bar is 23 pixels high and more
    for share in 0.5, 0.35, 0.65, 0.2, 0.8:
        x = inside.x + int(share * frame.right)
        if (on_screen(x, y) and u32.SendMessageTimeoutW(hwnd, 0x84, 0, (y & 0xFFFF) << 16 | x & 0xFFFF, 2, 200, ctypes.byref(part))
                and part.value == 2):                # WM_NCHITTEST says HTCAPTION: no button and no edge
            places.append((x, y))
    for look in range(25 * bool(places)):
        for at in places:
            if _on_top(hwnd, *at) is None:
                return at
        if look == 0:
            for above in -1, -2:                     # HWND_TOPMOST, and HWND_NOTOPMOST right after it, or it would stay above all others
                u32.SetWindowPos(hwnd, above, 0, 0, 0, 0, 0x4013)          # keeps its place, its size and who is in front, and doesn't wait for a game
        time.sleep(0.02)                             # that hangs
    return None


def comes_back():
    """Takes note of where the cursor is and which window is in front. What it returns brings both back."""
    hwnd, (x, y) = u32.GetForegroundWindow(), cursor()

    def back():
        u32.SetCursorPos(x, y)
        if hwnd:
            focus(hwnd)
    return back


def _to(x, y):
    vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
    vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
    ax = int((x - vx) * 65535 / max(1, vw - 1))
    ay = int((y - vy) * 65535 / max(1, vh - 1))
    return _mouse(MOVE | ABSOLUTE | VDESK, ax, ay)


def move(x, y):
    """The cursor to a spot in screen pixels."""
    _send(_to(x, y))
    time.sleep(0.02)
    if max(abs(a - b) for a, b in zip(cursor(), (x, y))) > 3:
        u32.ClipCursor(None)                         # a game that turns its camera with the mouse keeps it in a box meanwhile, and that can stay
        u32.SetCursorPos(int(x), int(y))
    _send(_mouse(MOVE, 1, 0))                        # a relative nudge: Roblox updates hover on a real move
    time.sleep(0.02)
    _send(_mouse(MOVE, -1, 0))


def _main(down):
    return _mouse((RDOWN if down else RUP) if swapped() else LDOWN if down else LUP)


def button(down):
    """The main mouse button, down or up."""
    _send(_main(down))


def press(x, y, hold):
    """A click there, for so many seconds, that also lands while somebody moves the mouse. What is sent in one go nothing can get in
    between of, so the cursor goes there again together with the button, and stays until that is up."""
    _send(_to(x, y), _main(True))
    until = time.monotonic() + hold
    while time.monotonic() < until:
        time.sleep(0.01)
        _send(_to(x, y))
    _send(_to(x, y), _main(False))


def key(name, down):
    """A key, down or up. KeyError for anything not allowed (X)."""
    how = K_SCAN | (0 if down else K_UP) | (K_ARROW if len(name) > 1 else 0)
    _send(INPUT(1, _U(ki=KEYBDINPUT(0, SCAN[name], how, 0, 0))))


def sell(down):
    """The key X, down or up. It sells the unit whose card is open."""
    _send(INPUT(1, _U(ki=KEYBDINPUT(0, 0x2D, K_SCAN | (0 if down else K_UP), 0, 0))))


# ---------------------------------------------------------------- the app

F_KEYS = {"f1": 0x70, "f6": 0x75, "f7": 0x76}
WITH = 0x11, 0x12, 0x5B, 0x5C                        # Ctrl, Alt and both Windows keys: with one of them it is another shortcut


class Keys:
    """Notices the F keys, every press once. It asks for each of them, like for your clicks: so a quick press also counts when
    the computer is busy and this comes late, and it doesn't matter which other keys you hold down to walk."""

    def __init__(self, actions):
        self.actions = actions
        self.held = {name: _state(F_KEYS[name])[0] for name in actions}      # what was pressed before this doesn't count

    def look(self):
        for name, action in self.actions.items():
            down, since = _state(F_KEYS[name])
            pressed, self.held[name] = (down or since) and not self.held[name], down
            if pressed and not any(_state(key)[0] for key in WITH):
                action()


def hotkeys(actions):
    """F keys that work in every program: {"f1": function, ...}."""
    keys = Keys(actions)

    def listen():
        while True:
            keys.look()
            time.sleep(0.02)
    threading.Thread(target=listen, daemon=True).start()


def to_allow(anew=False):
    """Permissions the person still has to give (none on Windows)."""
    return []


# ---------------------------------------------------------------- the app itself

def already_running(name, wait=0) -> bool:
    """True if a copy of the app is open, also after `wait` seconds. Then its window comes to the front."""
    until = time.monotonic() + wait
    while True:
        mine = k32.CreateMutexW(None, False, name)       # kept until the app ends
        if ctypes.get_last_error() not in (183, 5):      # 5: the other copy was opened as administrator
            return False
        mine and k32.CloseHandle(mine)                   # or it would still be there when the other copy has closed
        if time.monotonic() >= until:
            break
        time.sleep(0.2)
    window = u32.FindWindowW(None, name)
    if window:
        u32.ShowWindow(window, 9)
        u32.SetForegroundWindow(window)
    return True
