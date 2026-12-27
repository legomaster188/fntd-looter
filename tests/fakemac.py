"""A pretend Mac for test_mac.py: the few Apple functions looter/mac.py calls, under their real names
and numbers (from PyObjC's own tables), working on a small list of windows. It behaves like a Mac where
that matters: pictures come in screen pixels with the title bar (and a shadow unless told not to), a held
key sticks to new events, the cursor arrives a moment late, and a background app can't just push another
one to the front."""
import contextlib
import importlib
import sys
import threading
import types

import cv2
import numpy as np

SHADOW = 40
TO_P3 = np.array([[0.8224621, 0.1775380, 0.0], [0.0331941, 0.9668058, 0.0], [0.0170827, 0.0723974, 0.9105199]])


def on_a_wide_screen(img):
    """The same picture in the numbers of a screen that shows more colours than the standard ones (Display P3), as the own
    screen of every MacBook and iMac of the last years: pure green, 0 255 0, is 117 251 76 there."""
    part = img[:, :, ::-1] / 255.0
    light = np.where(part <= 0.04045, part / 12.92, ((part + 0.055) / 1.055) ** 2.4) @ TO_P3.T
    part = np.where(light <= 0.0031308, 12.92 * light, 1.055 * np.clip(light, 0, 1) ** (1 / 2.4) - 0.055)
    return np.round(255 * np.clip(part, 0, 1)).astype(np.uint8)[:, :, ::-1]


def _rect(x, y, w, h):
    return types.SimpleNamespace(origin=types.SimpleNamespace(x=float(x), y=float(y)),
                                 size=types.SimpleNamespace(width=float(w), height=float(h)))


class Win:
    """A window: `frame` is (x, y, w, h) in points, `picture` its pixels (or a function that makes them)."""

    def __init__(self, number, pid, frame, picture=None, layer=0, onscreen=True):
        self.number, self.pid, self.frame, self.picture = number, pid, frame, picture
        self.layer, self.onscreen = layer, onscreen
        self.title = "Roblox"
        self.docked = False                     # minimized to the Dock
        self.closed = False                     # but kept by its app
        self.on_its_way = []                    # the sizes it is reported in while it comes out of the Dock

    def info(self):
        x, y, w, h = self.on_its_way.pop(0) if self.on_its_way else self.frame
        return {"kCGWindowName": self.title, "kCGWindowNumber": self.number, "kCGWindowOwnerPID": self.pid, "kCGWindowLayer": self.layer,
                "kCGWindowOwnerName": f"App {self.pid}",
                "kCGWindowBounds": {"X": float(x), "Y": float(y), "Width": float(w), "Height": float(h)}}

    def pixels(self, shadow):
        img = self.picture() if callable(self.picture) else self.picture
        return cv2.copyMakeBorder(img, SHADOW, SHADOW, SHADOW, SHADOW, cv2.BORDER_CONSTANT) if shadow else img


class FakeMac:
    def __init__(self):
        self.windows = []                       # front to back
        self.apps = {}                          # pid -> bundle id
        self.active = None                      # pid of the app that gets the keys
        self.screens = [(0, 0, 2560, 1440)]
        self.at, self.arriving, self.lag = (0.0, 0.0), None, 0
        self.held = 0                           # modifier keys the person is holding
        self.posted = []                        # every event the macro sent
        self.on_event = lambda event: None
        self.screen_ok = self.access_ok = True
        self.this_desktop_only = False          # macOS 26+: ScreenCaptureKit refuses windows on another desktop
        self.wide = False                       # its screen shows more colours than the standard ones
        self.asked = []
        self.on_for_another = set()             # what System Settings shows as switched on, though that was for the version before this one,
        #                                         so there is nothing to switch on when it asks
        self.keeps_focus = False                # macOS 14+: the app in front doesn't give way
        self.looter_in_front = False
        self.hot = {}
        self.semaphores = set()                 # names that exist
        self.started = {}                       # pid -> when, in seconds since 1970
        self.hidden = set()                     # apps hidden with Cmd+H

    # ---- helpers for the tests
    def window(self, number):
        return next((w for w in self.windows if w.number == number), None)

    def put_away(self, w):
        return w.docked or w.closed or w.pid in self.hidden

    def to_front(self, pid):
        self.active = pid
        self.hidden.discard(pid)
        self.windows.sort(key=lambda w: w.pid != pid)

    # ---- Quartz
    def _copy_info(self, option, number):
        if option & 8:                          # leaves out what is put away, but not what is on another desktop
            seen = [w.info() for w in self.windows if w.number == number and not self.put_away(w)]
        else:
            seen = [w.info() for w in self.windows if not option & 1 or w.onscreen and not self.put_away(w)]
        if not self.screen_ok:                  # and tells no titles then
            for one in seen:
                del one["kCGWindowName"]
        return seen

    def _create_image(self, _rect_, option, number, flags):
        if number == 0:                         # a corner of the whole screen: before macOS 11 that makes it ask
            return self.asked.append("screen") if not self.screen_ok else np.zeros((1, 1, 3), np.uint8)
        w = self.window(number)
        assert option == 8, "only the one window"
        return w.pixels(shadow=not flags & 1) if w and self.screen_ok and not self.put_away(w) else None

    def _draw(self, ctx, rect, image):
        w, h = int(rect.size.width), int(rect.size.height)
        assert (w, h) == (ctx.w, ctx.h)
        small = cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)
        np.frombuffer(ctx.buf, np.uint8).reshape(h, w, 4)[:, :, :3] = small

    def _location(self, _event):
        if self.arriving and self.lag <= 0:
            self.at, self.arriving = self.arriving, None
        self.lag -= 1
        return types.SimpleNamespace(x=float(self.at[0]), y=float(self.at[1]))

    def _post(self, tap, event):
        assert tap == 0
        if event.get("kind") == 5:
            self.arriving = event["at"]
            if self.lag <= 0:
                self.at, self.arriving = event["at"], None
        self.posted.append(dict(event))
        self.on_event(event)

    def quartz(self):
        def context(buf, w, h, bits, stride, space, info):
            assert not memoryview(buf).readonly and (bits, stride, info) == (8, w * 4, 6 | 8192)
            assert space == "kCGColorSpaceSRGB"
            return types.SimpleNamespace(buf=buf, w=w, h=h)

        return dict(
            kCGWindowListOptionAll=0, kCGWindowListOptionOnScreenOnly=1, kCGWindowListOptionIncludingWindow=8,
            kCGWindowListExcludeDesktopElements=16, kCGWindowImageBoundsIgnoreFraming=1,
            kCGWindowImageNominalResolution=16, kCGNullWindowID=0, CGRectNull=_rect(0, 0, 0, 0),
            kCGWindowNumber="kCGWindowNumber", kCGWindowOwnerPID="kCGWindowOwnerPID", kCGWindowOwnerName="kCGWindowOwnerName",
            kCGWindowLayer="kCGWindowLayer", kCGWindowBounds="kCGWindowBounds", kCGWindowName="kCGWindowName",
            kCGWindowImageDefault=0,
            kCGEventSourceStateCombinedSessionState=0,
            CGEventSourceCounterForEventType=lambda state, kind: sum(e.get("kind") == kind for e in self.posted),
            kCGHIDEventTap=0, kCGEventLeftMouseDown=1, kCGEventLeftMouseUp=2, kCGEventMouseMoved=5,
            kCGMouseButtonLeft=0, kCGImageAlphaNoneSkipFirst=6, kCGBitmapByteOrder32Little=8192,
            kCGColorSpaceSRGB="kCGColorSpaceSRGB",
            CGWindowListCopyWindowInfo=self._copy_info, CGWindowListCreateImage=self._create_image,
            CGGetActiveDisplayList=lambda n, a, b: (0, tuple(range(len(self.screens))), len(self.screens)),
            CGDisplayBounds=lambda i: _rect(*self.screens[i]),
            CGColorSpaceCreateWithName=lambda name: name, CGBitmapContextCreate=context,
            CGRectMake=_rect, CGContextDrawImage=self._draw,
            CGEventCreate=lambda source: {}, CGEventGetLocation=self._location,
            CGEventCreateMouseEvent=lambda source, kind, at, button: {"kind": kind, "at": tuple(at), "flags": self.held},
            CGEventCreateKeyboardEvent=lambda source, code, down: {"key": code, "down": down, "flags": self.held},
            CGEventSetFlags=lambda event, flags: event.update(flags=flags), CGEventPost=self._post,
            CGPreflightScreenCaptureAccess=lambda: self.screen_ok,
            CGRequestScreenCaptureAccess=lambda: self.asks("screen", "ScreenCapture"))

    # ---- AppKit and Accessibility
    def appkit(self):
        mac = self

        class App:
            def __init__(self, pid):
                self.pid = pid

            def bundleIdentifier(self):
                return mac.apps[self.pid]

            def launchDate(self):
                at = mac.started.get(self.pid)
                return at and types.SimpleNamespace(timeIntervalSince1970=lambda: at)

            def isActive(self):
                return mac.active == self.pid

            def isHidden(self):
                return self.pid in mac.hidden

            def activateWithOptions_(self, options):
                if not mac.keeps_focus:
                    mac.to_front(self.pid)
                return not mac.keeps_focus

        _, _, wide, high = self.screens[0]
        screen = types.SimpleNamespace(frame=lambda: _rect(0, 0, wide, high),               # AppKit's y goes upwards
                                       visibleFrame=lambda: _rect(0, 70, wide, high - 25 - 70))
        return dict(NSScreen=types.SimpleNamespace(screens=lambda: [screen]), NSRunningApplication=types.SimpleNamespace(
                        runningApplicationWithProcessIdentifier_=lambda pid: App(pid) if pid in mac.apps else None,
                        currentApplication=lambda: types.SimpleNamespace(isActive=lambda: mac.looter_in_front)),
                    NSApplicationActivateAllWindows=1, NSApplicationActivateIgnoringOtherApps=2)

    def accessibility(self):
        def set_value(what, name, value):
            if not self.access_ok:
                return -25211                   # kAXErrorAPIDisabled
            if isinstance(what, Win):
                assert (name, value) == ("AXMinimized", False)
                if what.docked:
                    x, y, w, h = what.frame
                    what.docked, what.on_its_way = False, [(x, y, w + wider, h) for wider in range(300, 0, -30)]
                return 0
            assert (name, value) == ("AXFrontmost", True)
            self.to_front(what)
            return 0

        def get_value(what, name, nothing):
            assert nothing is None
            if not self.access_ok:
                return -25211, None
            if isinstance(what, Win):
                assert name == "AXMinimized"
                return 0, what.docked
            assert name == "AXWindows"
            return 0, [w for w in self.windows if w.pid == what and not w.closed]

        def trusted(options):
            if options.get("AXTrustedCheckOptionPrompt") and not self.access_ok:
                self.asks("accessibility", "Accessibility")
            return self.access_ok

        return dict(AXUIElementCreateApplication=lambda pid: pid, AXUIElementSetAttributeValue=set_value,
                    AXUIElementCopyAttributeValue=get_value, kAXWindowsAttribute="AXWindows",
                    kAXMinimizedAttribute="AXMinimized",
                    kAXFrontmostAttribute="AXFrontmost", AXIsProcessTrustedWithOptions=trusted,
                    kAXTrustedCheckOptionPrompt="AXTrustedCheckOptionPrompt")

    # ---- ScreenCaptureKit (macOS 14+): answers come later, from another thread
    def capture_kit(self):
        mac = self

        def later(answer, *what):
            threading.Thread(target=answer, args=what).start()

        class Filter:
            @classmethod
            def alloc(cls):
                return cls()

            def initWithDesktopIndependentWindow_(self, window):
                self.number = window.windowID()
                return self

        class Settings:
            shadow = True
            w, h = 1920, 1080
            space = None

            @classmethod
            def alloc(cls):
                return cls()

            def init(self):
                return self

            def setWidth_(self, w):
                self.w = w

            def setHeight_(self, h):
                self.h = h

            def setShowsCursor_(self, on):
                self.cursor = on

            def setIgnoreShadowsSingleWindow_(self, on):
                self.shadow = not on

            def setColorSpaceName_(self, name):
                self.space = name

        def content(_no_desktop, _onscreen_only, answer):
            if not mac.screen_ok:
                return later(answer, None, "not allowed")
            found = [types.SimpleNamespace(windowID=lambda n=w.number: n) for w in mac.windows]
            later(answer, types.SimpleNamespace(windows=lambda: found), None)

        def shoot(flt, settings, answer):
            w = mac.window(flt.number)
            if w is None or not mac.screen_ok or mac.this_desktop_only and not w.onscreen:
                return later(answer, None, "no such window")
            if mac.put_away(w):
                return None                     # the real one never answers then
            picture = cv2.resize(w.pixels(settings.shadow), (settings.w, settings.h), interpolation=cv2.INTER_AREA)
            if mac.wide and settings.space != "kCGColorSpaceSRGB":           # "the output buffer uses the same color space as the display"
                picture = on_a_wide_screen(picture)
            later(answer, picture, None)

        return dict(
            SCShareableContent=types.SimpleNamespace(
                getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_=content),
            SCContentFilter=Filter, SCStreamConfiguration=Settings,
            SCScreenshotManager=types.SimpleNamespace(captureImageWithFilter_configuration_completionHandler_=shoot))

    # ---- semaphores, from Python's own library
    def semaphore_module(self):
        def unlink(name):
            if name not in self.semaphores:
                raise FileNotFoundError(2, "No such file or directory", name)
            self.semaphores.remove(name)
        return dict(sem_unlink=unlink)

    # ---- hotkeys
    def hotkey_package(self):
        def quick(*, virtualKey, modifierMask):
            def register(handler):
                handler.register = handler.unregister = lambda: None     # the real one does this: no bound methods
                self.hot[virtualKey, modifierMask] = handler
                return handler
            return register
        return dict(quickHotKey=quick)

    def asks(self, for_what, name):
        self.asked.append(for_what + ", but it is on already" * (name in self.on_for_another))

    def tool(self, args, **_):
        """subprocess.run on this Mac."""
        tccutil, reset, what, app = args
        assert (tccutil, reset, app) == ("/usr/bin/tccutil", "reset", "io.github.legomaster188.fntd-looter-2"), args
        self.on_for_another.discard(what)

    def load(self, monkeypatch, old=False, before_11=False):
        """looter/mac.py, running on this Mac. `old`: macOS 13, without the new screenshot call. `before_11`: it can't be asked
        either whether pictures are allowed."""
        kit, quartz = self.capture_kit(), self.quartz()
        if old or before_11:
            del kit["SCScreenshotManager"]
        if before_11:
            del quartz["CGPreflightScreenCaptureAccess"], quartz["CGRequestScreenCaptureAccess"]
        pool = dict(autorelease_pool=contextlib.nullcontext)
        for name, names in (("Quartz", quartz), ("AppKit", self.appkit()), ("objc", pool),
                            ("ApplicationServices", self.accessibility()), ("ScreenCaptureKit", kit),
                            ("quickmachotkey", self.hotkey_package()), ("_multiprocessing", self.semaphore_module())):
            module = types.ModuleType(name)
            module.__dict__.update(names)
            monkeypatch.setitem(sys.modules, name, module)
        monkeypatch.delitem(sys.modules, "looter.mac", raising=False)
        return importlib.import_module("looter.mac")
