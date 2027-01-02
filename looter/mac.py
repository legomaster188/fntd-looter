"""Everything that talks to macOS: finding the Roblox windows and taking their picture, letting several of them
run, the mouse, the keys and the F keys. windows.py has the same functions for Windows.

Positions are in points, the Mac's own screen unit, and pictures are made at one pixel per point. So a
Retina screen needs no extra maths: a spot in the picture is a spot on the screen."""
import calendar
import functools
import os
import platform
import subprocess
import sys
import threading
import time
from _multiprocessing import sem_unlink
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import objc
import Quartz as Q
from AppKit import (NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps, NSRunningApplication,
                    NSScreen)
from ApplicationServices import (AXIsProcessTrustedWithOptions, AXUIElementCopyAttributeValue,
                                 AXUIElementCreateApplication, AXUIElementSetAttributeValue, kAXFrontmostAttribute,
                                 kAXMinimizedAttribute, kAXTrustedCheckOptionPrompt, kAXWindowsAttribute)

try:                                    # macOS 14 and newer
    from ScreenCaptureKit import SCContentFilter, SCScreenshotManager, SCShareableContent, SCStreamConfiguration
except Exception:                       # not always an ImportError: before macOS 12.3 there is nothing to import at all
    SCScreenshotManager = None

ROBLOX, APP = "com.roblox.robloxplayer", "io.github.legomaster188.fntd-looter-2"
LOGS = Path.home() / "Library" / "Logs" / "Roblox"
TITLE_BAR = 22 if platform.mac_ver()[0].startswith("10.15") else 28       # points. A few off does no harm: picture and clicks
                                        # use the same number
DOCK = 20                               # the level of the Dock's window. Ordinary ones are on 0
SRGB = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)

# keys the macro may press, by their Mac number. X (sell) is deliberately missing: that is sell(), and only Hands.sell() uses it
KEYS = {"1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "E": 14, "Q": 12, "F": 3, "LEFT": 123, "RIGHT": 124,
        "W": 13, "A": 0, "S": 1, "D": 2}         # these are for walking in the lobby, see Hands.walk
F_KEYS = {"f1": 122, "f6": 97, "f7": 98}

_known = {}                             # window number -> Window, for every Roblox window that is open


def _pool(function):
    """Lets go of what Apple's functions hand out. A background thread never does that by itself, and a
    picture every 0.15 s would fill the memory."""
    @functools.wraps(function)
    def run(*args):
        with objc.autorelease_pool():
            return function(*args)
    return run


# ---------------------------------------------------------------- windows

@dataclass
class Window:
    hwnd: int                           # the Mac calls it the window number
    pid: int
    source: object = None               # what ScreenCaptureKit takes pictures of
    soon: bool = False                  # only for Windows, see there

    def frame(self):
        """(x, y, w, h) of the whole window, or None when it is closed, in the Dock or hidden."""
        return _frame(Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionIncludingWindow, self.hwnd))

    def client_rect(self):
        """(x, y, w, h) of the game itself, without the title bar. All 0 when it has just closed, as on Windows."""
        x, y, w, h = self.frame() or (0, 0, 0, 0)
        bar = _title_bar(y, h) if h else 0
        return x, y + bar, w, h - bar

    @_pool
    def minimized(self) -> bool:
        """Minimized, or on another desktop."""
        return all(int(w[Q.kCGWindowNumber]) != self.hwnd for w in _on_screen())


def _frame(info):
    if not info:
        return None
    b = info[0][Q.kCGWindowBounds]
    return int(b["X"]), int(b["Y"]), int(b["Width"]), int(b["Height"])


def _title_bar(y, h):
    """0 in full screen, where the window is as tall as the screen."""
    for screen in Q.CGGetActiveDisplayList(16, None, None)[1]:
        r = Q.CGDisplayBounds(screen)
        if (y, h) == (r.origin.y, r.size.height):
            return 0
    return TITLE_BAR


def _on_screen():
    """The ordinary windows on screen, front to back."""
    every = Q.CGWindowListCopyWindowInfo(
        Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID)
    return [w for w in every or [] if w[Q.kCGWindowLayer] == 0]


def _is_roblox(pid):
    """Roblox itself or a copy of it for another account, which has something added to its name. Not the helper
    in the menu bar."""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    name = (app.bundleIdentifier() or "").lower() if app is not None else ""
    return (name + ".").startswith(ROBLOX + ".") and not name.endswith(".menubar")


@_pool
def roblox_windows():
    """Every open Roblox window. One that is minimized or on another desktop still counts once it was seen."""
    for w in _on_screen():
        number, pid, size = int(w[Q.kCGWindowNumber]), int(w[Q.kCGWindowOwnerPID]), w[Q.kCGWindowBounds]
        if number not in _known and size["Width"] >= 300 and size["Height"] >= 200 and _is_roblox(pid):
            _known[number] = Window(number, pid)
    for win in list(_known.values()):
        if win.frame() is None and not _put_away(win.pid):
            del _known[win.hwnd]
    return list(_known.values())


def other_font(win):
    """Whether this Roblox shows all its texts in another font. On a Mac nobody has met that yet."""
    return False


def _put_away(pid):
    """Is this Roblox hidden with Cmd+H, or its window in the Dock? Otherwise a window without a frame is closed."""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return app is not None and (app.isHidden() or any(
        AXUIElementCopyAttributeValue(one, kAXMinimizedAttribute, None)[1] for one in _its_windows(pid)))


def _its_windows(pid):
    return AXUIElementCopyAttributeValue(AXUIElementCreateApplication(pid), kAXWindowsAttribute, None)[1] or ()


def _bring_back(win):
    """Takes a window out of the Dock and waits until it is there: on its way it is reported in other sizes, and clicks
    planned from those would miss."""
    every = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionAll, Q.kCGNullWindowID) or []
    place = _frame([w for w in every if w[Q.kCGWindowNumber] == win.hwnd])
    for one in _its_windows(win.pid):
        AXUIElementSetAttributeValue(one, kAXMinimizedAttribute, False)
    for _ in range(100):
        if win.frame() == place:
            break
        time.sleep(0.03)


@_pool
def log_of(win):
    """The log file Roblox writes for this window, or None. It is the first one begun after that Roblox was started,
    and the time is in its name: 0.7.1_20261222T223621Z_Player_31544_last.log"""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(win.pid)
    date = app.launchDate() if app is not None else None
    if date is None:
        return None
    start, begun = int(date.timeIntervalSince1970()), {}
    for path in LOGS.glob("*_Player_*.log"):
        try:
            begun[calendar.timegm(time.strptime(path.name.split("_")[1], "%Y%m%dT%H%M%SZ"))] = path
        except ValueError:
            continue
    return begun.get(min((t for t in begun if start <= t < start + 30), default=None))


@_pool
def work_area():
    """(left, top, right, bottom) of the main screen without the menu bar and the Dock."""
    screen = NSScreen.screens()[0]
    free, high = screen.visibleFrame(), screen.frame().size.height          # AppKit counts from the bottom up
    left, bottom = free.origin.x, high - free.origin.y
    return int(left), int(bottom - free.size.height), int(left + free.size.width), int(bottom)


def undisturbed() -> bool:
    """Whether a new window of this app would take the keyboard from nobody. On a Mac all of the app comes to the front with it,
    so only while it is there already."""
    return bool(NSRunningApplication.currentApplication().isActive())


@_pool
def front():
    """The Roblox window in front, or 0. Goes by app: in full screen the game has a second, thin window on top."""
    top = next((w[Q.kCGWindowOwnerPID] for w in _on_screen()), None)
    return next((win.hwnd for win in list(_known.values()) if win.pid == top), 0)


@_pool
def front_program() -> str:
    """The name of the app whose window is in front, or ""."""
    return next((str(w.get(Q.kCGWindowOwnerName) or "") for w in _on_screen()), "")


def zoom(win) -> float:
    """A Mac hands over the picture with one pixel for each point, whatever its screen has: nothing in it is larger than usual."""
    return 1.0


def covered(hwnd, x, y) -> bool:
    """Whether another program is on top of that window there. On a Mac the app in front is on top with all of its windows."""
    return False


@_pool
def focus(hwnd) -> bool:
    """Bring the game to the front. Since macOS 14 an app in the background can't do that just by asking, so
    Accessibility, which the macro needs for the mouse anyway, does it as well."""
    win = _known.get(hwnd)
    if win is None:
        return False
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(win.pid)
    if app is None:
        return False
    if front() == hwnd and app.isActive():
        return True
    app.activateWithOptions_(NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps)
    AXUIElementSetAttributeValue(AXUIElementCreateApplication(win.pid), kAXFrontmostAttribute, True)
    if win.frame() is None:
        _bring_back(win)
    for _ in range(50):
        if front() == hwnd:
            time.sleep(0.15)            # let Roblox take the focus before input
            return True
        time.sleep(0.03)
    return False


# ---------------------------------------------------------------- several Roblox windows

ONE_WINDOW = ("/robloxPlayerStartedEvent", "/RobloxPlayerUniq")     # the semaphore's name now, and an older one


def several_windows(on):
    """Lets any number of Roblox windows run, one per account. True while it does.

    An open Roblox waits on a semaphore, and the next one signals it by name to make the first one quit. With the
    name gone it finds nothing to signal. Every new Roblox makes the name again, so call this again and again."""
    for name in ONE_WINDOW if on else ():
        try:
            sem_unlink(name)
        except OSError:
            pass                        # not there
    return bool(on)


# ---------------------------------------------------------------- pictures

@_pool
def grab(win):
    """The game's picture as a BGR array, or None (closed, black, or not allowed to look)."""
    frame = win.frame()
    if frame is None:
        return None
    _, y, w, h = frame
    bar = _title_bar(y, h)
    if w < 100 or h - bar < 100:
        return None
    image = _picture(win, w, h)
    if image is None:
        return None
    # drawn into our own memory it is one pixel per point and plain BGR, whatever the screen uses
    memory = bytearray(w * h * 4)
    canvas = Q.CGBitmapContextCreate(memory, w, h, 8, w * 4, SRGB,
                                     Q.kCGImageAlphaNoneSkipFirst | Q.kCGBitmapByteOrder32Little)
    Q.CGContextDrawImage(canvas, Q.CGRectMake(0, 0, w, h), image)
    img = np.frombuffer(memory, np.uint8).reshape(h, w, 4)[bar:, :, :3].copy()
    return img if img.max() >= 8 else None


def _picture(win, w, h):
    """The whole window, title bar included, as Apple hands it out."""
    image = _new_picture(win, w, h) if SCScreenshotManager is not None else None
    if image is None:                   # macOS 13, or since macOS 26 a full screen game on another desktop
        image = Q.CGWindowListCreateImage(Q.CGRectNull, Q.kCGWindowListOptionIncludingWindow, win.hwnd,
                                          Q.kCGWindowImageBoundsIgnoreFraming | Q.kCGWindowImageNominalResolution)
    return image


def _new_picture(win, w, h):
    if win.source is None:
        content = _answer(SCShareableContent.
                          getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_, True, False)
        for one in content.windows() if content else []:
            if one.windowID() == win.hwnd:
                win.source = SCContentFilter.alloc().initWithDesktopIndependentWindow_(one)
    if win.source is None:
        return None
    look = SCStreamConfiguration.alloc().init()
    look.setWidth_(w)
    look.setHeight_(h)
    look.setShowsCursor_(False)
    look.setIgnoreShadowsSingleWindow_(True)
    # Without this the picture comes in the numbers of the screen. A MacBook's own shows more colours than the standard ones, and
    # there the green of a picked night is 117 251 76 and no difficulty has a colour that the night picker knows
    look.setColorSpaceName_(Q.kCGColorSpaceSRGB)
    image = _answer(SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_, win.source, look)
    if image is None:
        win.source = None               # look the window up again next time
    return image


def _answer(ask, *args):
    """Calls one of Apple's functions that answer later and waits for it. None when it fails or takes too long."""
    got, done = [], threading.Event()

    def answer(result, error):
        got.append(result)
        done.set()

    ask(*args, answer)
    return got[0] if done.wait(3) else None


# ---------------------------------------------------------------- mouse and keys

def _post(event):
    Q.CGEventSetFlags(event, 0)         # forget keys the person is holding: with Cmd down, Q would quit the game
    Q.CGEventPost(Q.kCGHIDEventTap, event)


def _mouse(kind, x, y):
    _post(Q.CGEventCreateMouseEvent(None, kind, (x, y), Q.kCGMouseButtonLeft))


def cursor():
    p = Q.CGEventGetLocation(Q.CGEventCreate(None))
    return p.x, p.y


def on_screen(x, y) -> bool:
    """Whether that spot is on one of the screens. The cursor can't leave them."""
    for screen in Q.CGGetActiveDisplayList(16, None, None)[1]:
        r = Q.CGDisplayBounds(screen)
        if 0 <= x - r.origin.x < r.size.width and 0 <= y - r.origin.y < r.size.height:
            return True
    return False


def memory():
    """How much memory this Mac has, in GB. How much of it is free can't be told: macOS fills it with what it may throw away again."""
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30, None


def swapped() -> bool:
    """Here the main button is always called the left one, also when somebody has it on the right."""
    return False


_clicks = None


def clicked() -> bool:
    """Whether the left mouse button went down since the last time this was asked."""
    global _clicks
    count = Q.CGEventSourceCounterForEventType(Q.kCGEventSourceStateCombinedSessionState, Q.kCGEventLeftMouseDown)
    before, _clicks = _clicks, count
    return before is not None and count != before


def share_the_processor():
    """When it is busy, Roblox gets more of it than this does. A Mac always leaves something for everybody."""
    os.nice(5)


def from_screen(on):
    """Nothing to do: looking at a window doesn't disturb it on a Mac."""


def apart(frame):
    """Nothing to do, either: what lies on a window isn't in its picture here."""


def flashes() -> bool:
    return False


def under(hwnd) -> bool:
    """Whether other windows keep it from seeing that one. On a Mac they never do."""
    return False


def stay_awake(on):
    """Not on a Mac yet: there it depends on the settings for the battery and the screen."""


def move(x, y):
    """The cursor to a spot. In two steps: Roblox updates what is under the cursor on a real move."""
    _mouse(Q.kCGEventMouseMoved, x + 1, y)
    time.sleep(0.02)
    _mouse(Q.kCGEventMouseMoved, x, y)
    for _ in range(20):                 # it gets there a moment later
        time.sleep(0.01)
        at = cursor()
        if abs(at[0] - x) < 1 and abs(at[1] - y) < 1:
            break


def button(down):
    """The left mouse button, down or up."""
    _mouse(Q.kCGEventLeftMouseDown if down else Q.kCGEventLeftMouseUp, *cursor())


def press(x, y, hold):
    """A click there, for so many seconds, that also lands while somebody moves the mouse: it says itself where it is."""
    _mouse(Q.kCGEventLeftMouseDown, x, y)
    time.sleep(hold)
    _mouse(Q.kCGEventLeftMouseUp, x, y)


@_pool
def comes_back():
    """Takes note of where the cursor is and which app is in front. What it returns brings both back."""
    pid, (x, y) = next((w[Q.kCGWindowOwnerPID] for w in _on_screen()), None), cursor()

    @_pool
    def back():
        _mouse(Q.kCGEventMouseMoved, x, y)
        app = None if pid is None else NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if app is not None:
            app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
            AXUIElementSetAttributeValue(AXUIElementCreateApplication(pid), kAXFrontmostAttribute, True)
    return back


def key(name, down):
    """A key, down or up. KeyError for anything not allowed (X)."""
    _post(Q.CGEventCreateKeyboardEvent(None, KEYS[name], down))


def sell(down):
    """The key X, down or up. It sells the unit whose card is open."""
    _post(Q.CGEventCreateKeyboardEvent(None, 7, down))


# ---------------------------------------------------------------- the app

def hotkeys(actions):
    """F keys that work in every program: {"f1": function, ...}. Call it from the main thread once the app has its
    window. It needs no permission, and the game doesn't get the key."""
    from quickmachotkey import quickHotKey      # importing it already hooks into the running app
    for name, action in actions.items():
        quickHotKey(virtualKey=F_KEYS[name], modifierMask=0)(lambda run=action: run())


def _may_look() -> bool:
    """Whether pictures of other programs are allowed. Before macOS 11 no function tells, but then the titles of their windows
    are missing."""
    if hasattr(Q, "CGPreflightScreenCaptureAccess"):
        return Q.CGPreflightScreenCaptureAccess()
    every = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly, Q.kCGNullWindowID) or []
    return any(w.get(Q.kCGWindowName) for w in every if w[Q.kCGWindowLayer] in (0, DOCK) and w[Q.kCGWindowOwnerPID] != os.getpid())


def _ask_to_look():
    if hasattr(Q, "CGRequestScreenCaptureAccess"):
        Q.CGRequestScreenCaptureAccess()
    else:                               # there it asks when somebody tries to
        Q.CGWindowListCreateImage(Q.CGRectMake(0, 0, 1, 1), Q.kCGWindowListOptionOnScreenOnly, Q.kCGNullWindowID,
                                  Q.kCGWindowImageDefault)


def _forget(what):
    """macOS takes every version of this for another app. What you have allowed for the one before still shows as switched on then, but doesn't
    count, and there would be nothing to switch on."""
    try:
        subprocess.run(["/usr/bin/tccutil", "reset", what, APP], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass                            # then you have to take it off that list yourself


def to_allow(anew=False):
    """What still has to be switched on under System Settings > Privacy & Security. macOS asks for it, too. anew: also if it was switched on
    for another version of this app."""
    missing, anew = [], anew and getattr(sys, "frozen", False)                 # else it is Terminal that needs it
    if not _may_look():
        if anew:
            _forget("ScreenCapture")
        _ask_to_look()
        missing.append("Screen Recording")
    if not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: not anew}):
        if anew:
            _forget("Accessibility")
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        missing.append("Accessibility")
    return missing


# ---------------------------------------------------------------- the app itself

def already_running(name, wait=0) -> bool:
    """A Mac doesn't open the same app twice by itself."""
    return False
