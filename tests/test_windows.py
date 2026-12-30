"""Freeing Roblox's one-window lock on Windows. A small program stands in for Roblox and the lock gets a
made-up name, so no real Roblox window is ever touched."""
import ctypes
import os
import subprocess
import sys
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import windows  # noqa: E402

# what Roblox does when it starts: make the event, and see whether another window already had it
STAND_IN = """
import ctypes, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateEventW.restype = ctypes.c_void_p
event = k.CreateEventW(None, False, False, sys.argv[1])
error = ctypes.get_last_error()
print("alone" if not event else "second" if error == 183 else "first", flush=True)
sys.stdin.read()
"""


class Roblox:
    """A started stand-in: `window` is "first", "second" (Roblox would close one of the two) or "alone"
    (it couldn't make the event, so it runs on its own)."""

    def __init__(self, name):
        self.process = subprocess.Popen([sys.executable, "-c", STAND_IN, name], text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.window = self.process.stdout.readline().strip()

    def running(self):
        return self.process.poll() is None

    def close(self):
        self.process.communicate("")


@pytest.mark.parametrize("font, other", [("PressStart2P-Regular.ttf", False), ("CustomFont.ttf", True), (None, False)])
def test_tells_whether_roblox_has_been_given_another_font(tmp_path, monkeypatch, font, other):
    """Bloxstrap has every kind of letters point to the font that you chose. It leaves that one there when you take it out again."""
    kinds = tmp_path / "content" / "fonts" / "families"
    kinds.mkdir(parents=True)
    (kinds.parent / "CustomFont.ttf").write_bytes(b"")
    if font:
        (kinds / "PressStart2P.json").write_text('{"name": "Press Start 2P", "faces": [{"name": "Regular", "weight": 400, "style": "normal", '
                                                 f'"assetId": "rbxasset://fonts/{font}"}}]}}')
    monkeypatch.setattr(windows, "_path", lambda pid: str(tmp_path / "RobloxPlayerBeta.exe"))
    assert windows.other_font(windows.Window(0, 7, "Roblox")) is other
    monkeypatch.setattr(windows, "_path", lambda pid: "")                 # Windows doesn't say where that program is
    assert windows.other_font(windows.Window(0, 7, "Roblox")) is False


@pytest.fixture
def lock(monkeypatch):
    """A lock with its own name; `open()` starts a stand-in, and those count as Roblox."""
    started = []

    class Lock:
        name = f"fntd-test-{uuid.uuid4()}"

        def open(self, roblox=True):
            one = Roblox(self.name)
            started.append((one, roblox))
            return one

    monkeypatch.setattr(windows, "ONE_WINDOW", Lock.name)
    monkeypatch.setattr(windows, "_held", None)
    monkeypatch.setattr(windows, "_roblox_processes", lambda: [r.process.pid for r, yes in started if yes and r.running()])
    yield Lock()
    windows.several_windows(False)
    for one, _ in started:
        one.close()


def test_knows_a_program_by_its_file_name(monkeypatch):
    import os
    monkeypatch.setattr(windows, "ROBLOX", os.path.basename(sys.executable).lower())
    assert os.getpid() in windows._roblox_processes()


@pytest.mark.parametrize("program, kind, menu", [
    ("searchhost.exe", "Windows.UI.Core.CoreWindow", True), ("searchapp.exe", "Windows.UI.Core.CoreWindow", True),
    ("startmenuexperiencehost.exe", "Windows.UI.Core.CoreWindow", True), ("shellexperiencehost.exe", "Windows.UI.Core.CoreWindow", True),
    ("shellhost.exe", "ControlCenterWindow", True), ("explorer.exe", "XamlExplorerHostIslandWindow", True),
    ("explorer.exe", "Windows.UI.Core.CoreWindow", True), ("explorer.exe", "CabinetWClass", False), ("explorer.exe", "Progman", False),
    ("explorer.exe", "Shell_TrayWnd", False), ("chrome.exe", "Chrome_WidgetWin_1", False), ("robloxplayerbeta.exe", "WINDOWSCLIENT", False),
    ("lockapp.exe", "Windows.UI.Core.CoreWindow", False), ("", "", False)])
def test_presses_esc_only_for_a_menu_of_windows(monkeypatch, program, kind, menu):
    """Anywhere else that could close what you are working on, or open the menu of the game."""
    class U32:
        front = 99

        def GetForegroundWindow(self):
            return self.front

        def GetClassNameW(self, hwnd, name, size):
            name.value = kind
            return len(kind)
    fake, sent = U32(), []

    def sends(what):
        sent.append((what.u.ki.wScan, what.u.ki.dwFlags))
        fake.front = 98
    monkeypatch.setattr(windows, "u32", fake)
    monkeypatch.setattr(windows, "front_program", lambda: f"{program} ({kind})" if program == "explorer.exe" else program)
    monkeypatch.setattr(windows, "_send", sends)
    monkeypatch.setattr(windows.time, "sleep", lambda s: None)
    assert windows.closes_menu() is menu
    assert sent == ([(1, 8), (1, 10)] if menu else [])


def test_knows_when_somebody_last_pressed_something():
    """Whoever types in the start menu keeps it."""
    before = windows.used()
    time.sleep(0.3)
    after = windows.used()
    assert before >= 0 and (0.2 < after - before < 5 or after < 0.5)                      # or that was just now


def test_names_the_program_in_front(monkeypatch):
    """If Windows doesn't tell that, it names the kind of window. And there is no name on the lock screen, where no window is in front."""
    class User:
        def GetForegroundWindow(self):
            return 7

        def GetClassNameW(self, hwnd, kind, size):
            kind.value = "a kind of its own" if owner else ""
            return len(kind.value)

        def GetWindowThreadProcessId(self, hwnd, pid):
            pid._obj.value = owner if hwnd == 7 else 0
    monkeypatch.setattr(windows, "u32", User())
    owner = os.getpid()
    assert windows.front_program() == os.path.basename(sys.executable).lower()
    monkeypatch.setattr(windows, "_exe", lambda pid: "explorer.exe")                      # the taskbar is one of its windows, and so is each folder
    assert windows.front_program() == "explorer.exe (a kind of its own)"
    monkeypatch.setattr(windows, "_exe", lambda pid: "")
    assert windows.front_program() == "a kind of its own"
    owner = 0
    assert windows.front_program() == ""


@pytest.mark.parametrize("dpi, zoom", [(96, 1.0), (120, 1.25), (144, 1.5), (480, 3.0), (0, 1.0), (72, 1.0)])
def test_knows_how_much_larger_windows_shows_everything(monkeypatch, dpi, zoom):
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetDpiForWindow=lambda hwnd: dpi))
    assert windows.zoom(SimpleNamespace(hwnd=7)) == zoom
    monkeypatch.setattr(windows, "u32", SimpleNamespace())                       # older than that
    assert windows.zoom(SimpleNamespace(hwnd=7)) == 1.0


def test_without_help_a_second_window_clashes(lock):
    assert [lock.open().window, lock.open().window] == ["first", "second"]


def test_windows_opened_afterwards_all_run_on_their_own(lock):
    assert windows.several_windows(True)
    assert [lock.open().window for _ in range(3)] == ["alone"] * 3


def test_frees_the_lock_of_a_roblox_that_was_open_first(lock):
    first = lock.open()
    assert first.window == "first"
    assert windows.several_windows(True)
    assert first.running()                          # it stays open, only its lock is gone
    assert lock.open().window == "alone"


def test_leaves_other_programs_alone(lock):
    other = lock.open(roblox=False)
    assert not windows.several_windows(True)
    assert lock.open(roblox=False).window == "second" and other.running()


def test_takes_it_once_the_other_program_is_gone(lock):
    other = lock.open(roblox=False)
    assert not windows.several_windows(True)
    other.close()
    assert windows.several_windows(True)


def test_switched_off_roblox_gets_its_lock_back(lock):
    windows.several_windows(True)
    assert not windows.several_windows(False)
    assert [lock.open().window, lock.open().window] == ["first", "second"]


def test_asking_again_and_again_keeps_only_one_handle(lock):
    windows.several_windows(True)
    held = windows._held
    assert windows.several_windows(True) and windows._held == held


def test_gets_the_processor_as_often_as_the_games():
    """With a lower priority Windows only gives it what they leave. With four games on a slow computer its window went white, and for a
    minute and a half nobody looked at one of them. The versions before this one had such a priority, and so has what they start: this
    one, after an update."""
    ask = ("import ctypes, sys; sys.path.insert(0, '.')\nfrom looter import windows\nk32, me = ctypes.WinDLL('kernel32'), ctypes.c_void_p(-1)\n"
           "k32.SetPriorityClass(me, 0x4000); before = k32.GetPriorityClass(me); windows.share_the_processor()\n"
           "print(hex(before), hex(k32.GetPriorityClass(me)))")
    done = subprocess.run([sys.executable, "-c", ask], cwd=ROOT, text=True, capture_output=True)
    assert done.stdout.split() == ["0x4000", "0x20"], done.stderr


def test_the_computer_does_not_fall_asleep():
    ask = ("import ctypes, sys; sys.path.insert(0, '.')\nfrom looter import windows\nask = ctypes.WinDLL('kernel32').SetThreadExecutionState\n"
           "ask.restype = ctypes.c_uint\nwindows.stay_awake(True); on = ask(0x80000000)\n"
           "windows.stay_awake(True); windows.stay_awake(False); print(hex(on), hex(ask(0x80000000)))")
    done = subprocess.run([sys.executable, "-c", ask], cwd=ROOT, text=True, capture_output=True)
    assert done.stdout.split() == ["0x80000003", "0x80000000"], done.stdout + done.stderr


def test_notices_a_click_once(monkeypatch):
    """0x8000: the button is down. 1: it went down since the last look, also when it is up again already."""
    states = iter([0, 0x8001, 0x8000, 0x8000, 0, 1, 0, 0x8000, 0])
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetAsyncKeyState=lambda k: next(states), GetSystemMetrics=lambda n: 0))
    assert [windows.clicked() for _ in range(9)] == [False, True, False, False, False, True, False, True, False]


def test_the_left_button_can_be_the_right_one(monkeypatch):
    asked = []
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetAsyncKeyState=lambda k: asked.append(k) or 0,
                                                        GetSystemMetrics=lambda n: int(n == 23)))
    windows.clicked()
    assert asked == [2]


class Keyboard:
    """What Windows answers when it is asked for a key. It also tells whether that one was pressed since the last time."""

    def __init__(self):
        self.down, self.since = set(), set()

    def press(self, key):
        """Also what a key does again and again while it is held."""
        self.down.add(key), self.since.add(key)

    def tap(self, key):
        self.press(key), self.down.discard(key)

    def GetAsyncKeyState(self, key):
        since = key in self.since
        self.since.discard(key)
        return (-0x8000 if key in self.down else 0) | since


@pytest.fixture
def keys(monkeypatch):
    """keys.look() is what the app does all the time; it returns what came of it."""
    keyboard, did = Keyboard(), []
    monkeypatch.setattr(windows, "u32", keyboard)
    keyboard.tap(0x70)                                              # from before the app was there
    listener = windows.Keys({name: lambda name=name: did.append(name) for name in ("f1", "f6", "f7")})

    def look():
        listener.look()
        now, did[:] = did[:], []
        return now
    keyboard.look = look
    assert look() == []
    return keyboard


def test_a_quick_press_of_f1_counts(keys):
    """It is over before the app gets to look: that happens on a busy computer."""
    keys.tap(0x70)
    assert keys.look() == ["f1"] and keys.look() == []
    keys.tap(0x76)
    assert keys.look() == ["f7"]


def test_f1_counts_while_you_walk(keys):
    keys.press(ord("W")), keys.press(0x10)
    keys.press(0x70)
    assert keys.look() == ["f1"]


def test_f1_counts_once_until_you_let_go(keys):
    did = []
    for _ in range(9):
        keys.press(0x70)
        did += keys.look()
    keys.press(0x70), keys.down.clear()
    assert did + keys.look() + keys.look() == ["f1"]
    keys.tap(0x70)
    assert keys.look() == ["f1"]


@pytest.mark.parametrize("other", [0x11, 0x12, 0x5B, 0x5C], ids=["Ctrl", "Alt", "Windows", "Windows on the right"])
def test_f1_with_ctrl_or_alt_is_for_somebody_else(keys, other):
    """Alt F1 takes a picture of the screen, for example."""
    keys.press(other), keys.press(0x70)
    assert keys.look() == []
    keys.down.discard(other)                                        # you let go of that one first
    keys.press(0x70)
    assert keys.look() == []
    keys.down.clear(), keys.look()
    keys.tap(0x70)
    assert keys.look() == ["f1"]


def test_listens_to_the_keys_all_the_time(monkeypatch):
    keyboard, did = Keyboard(), []
    monkeypatch.setattr(windows, "u32", keyboard)
    windows.hotkeys({"f1": lambda: did.append("f1")})
    for n in (1, 2):
        time.sleep(0.1)
        keyboard.tap(0x70)
        until = time.monotonic() + 5
        while len(did) < n and time.monotonic() < until:
            time.sleep(0.01)
    assert did == ["f1", "f1"]


def test_x_is_a_function_of_its_own(monkeypatch):
    """The keys it may press at any time are in a list, and X isn't there."""
    sent = []
    monkeypatch.setattr(windows, "_send", lambda *items: sent.extend((i.type, i.u.ki.wScan, i.u.ki.dwFlags) for i in items))
    with pytest.raises(KeyError):
        windows.key("X", True)
    assert sent == [] and 0x2D not in windows.SCAN.values()
    windows.sell(True)
    windows.sell(False)
    assert sent == [(1, 0x2D, windows.K_SCAN), (1, 0x2D, windows.K_SCAN | windows.K_UP)]


@pytest.mark.parametrize("swapped, right", [(0, [0x2, 0x4]), (1, [0x8, 0x10])], ids=["as usual", "for the left hand"])
def test_clicks_with_the_main_button(monkeypatch, swapped, right):
    """What is sent is a button of the mouse itself. Where left and right are swapped, the main one is on the right."""
    sent = []
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetSystemMetrics=lambda n: swapped if n == 23 else 0))
    monkeypatch.setattr(windows, "_send", lambda *items: sent.extend(i.u.mi.dwFlags for i in items))
    windows.button(True), windows.button(False)
    assert sent == right


@pytest.mark.parametrize("swapped, down, up", [(0, 0x2, 0x4), (1, 0x8, 0x10)], ids=["as usual", "for the left hand"])
def test_a_click_that_lands_while_you_move_the_mouse(monkeypatch, swapped, down, up):
    """The cursor goes there in one go with the button, and again and again until that is up: so there is no moment for you to get in."""
    sent, there = [], windows.MOVE | windows.ABSOLUTE | windows.VDESK
    screen = {23: swapped, 76: -100, 77: 0, 78: 2001, 79: 1001}
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetSystemMetrics=screen.get))
    monkeypatch.setattr(windows, "_send", lambda *items: sent.append([(i.u.mi.dwFlags, i.u.mi.dx, i.u.mi.dy) for i in items]))
    windows.press(900, 500, 0.06)
    at = there, 32767, 32767
    assert sent[0] == [at, (down, 0, 0)] and sent[-1] == [at, (up, 0, 0)]
    assert 2 <= len(sent[1:-1]) <= 8 and all(one == [at] for one in sent[1:-1])


def test_tells_what_is_on_one_of_the_screens():
    wide, high = (windows.u32.GetSystemMetrics(n) for n in (0, 1))         # the main one begins at 0, 0
    assert all(windows.on_screen(*at) for at in ((0, 0), (wide - 1, high - 1), (wide / 2, high / 3)))
    assert not any(windows.on_screen(*at) for at in ((-90000, 5), (5, 90000), (90000, 90000)))


@pytest.mark.parametrize("held", [False, True], ids=["free", "in a box"])
def test_gets_the_mouse_out_of_a_box(monkeypatch, held):
    """A game keeps it in one while it turns the camera with the mouse, and now and then it doesn't let go of it again. What is sent to
    Windows then moves nothing, but it still clicks."""
    at, did = [1824, 40], []

    def send(*items):
        if items[0].u.mi.dwFlags & windows.ABSOLUTE and not held:
            at[:] = 700, 400
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetSystemMetrics={76: 0, 77: 0, 78: 1920, 79: 1080}.get, ClipCursor=did.append,
                                                        SetCursorPos=lambda x, y: did.append((x, y)) or at.__setitem__(slice(None), (x, y))))
    monkeypatch.setattr(windows, "_send", send)
    monkeypatch.setattr(windows, "cursor", lambda: tuple(at))
    windows.move(700, 400)
    assert at == [700, 400] and did == [None, (700, 400)] * held


@pytest.mark.parametrize("front", [55, None])
def test_brings_back_what_you_had(monkeypatch, front):
    did = []
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetForegroundWindow=lambda: front, SetCursorPos=lambda *at: did.append(at)))
    monkeypatch.setattr(windows, "cursor", lambda: (30, 40))
    monkeypatch.setattr(windows, "focus", did.append)
    back = windows.comes_back()
    monkeypatch.setattr(windows, "cursor", lambda: (700, 800))
    assert did == []
    back()
    assert did == [(30, 40)] + [55] * bool(front)


# where the windows of these tests are. The parts of the tests that run side by side share one screen: each has its own place
PART = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])
LEFT, TOP = 20 + 110 * (PART % 8), 200 + 110 * (PART // 8 % 4)
MIDDLE = LEFT + 50, TOP + 50


def _window():
    """One of our own, above all others. With SS_NOTIFY, because without it a Static lets clicks through to what is under it."""
    return windows.u32.CreateWindowExW(0x08000008, "Static", "test", 0x90000100, LEFT, TOP, 100, 100, None, None, None, None)


def test_finds_a_free_place_on_a_title_bar():
    """Two of our own windows: one with a title bar, and one above all others that hides more and more of that."""
    u32 = windows.u32
    game = u32.CreateWindowExW(0x08000008, "#32770", "with a title", 0x90CF0000, LEFT, TOP, 400, 100, None, None, None, None)      # a Static has none
    bare = _window()
    over = None
    try:
        inside = windows.Window(game, 0, "").client_rect()
        x, y = windows.title(game)
        assert LEFT + 150 < x < LEFT + 250 and TOP < y < inside[1]                  # in the middle
        assert windows.title(bare) is None                                          # as in full screen: all of it is the game
        over = subprocess.Popen([sys.executable, "-c", OTHER, "0", str(x - 50), str(TOP)], stdout=subprocess.PIPE, text=True)
        assert over.stdout.readline().strip() == "there"
        other = windows.title(game)
        assert other is not None and not x - 50 <= other[0] < x + 50 and windows._on_top(game, *other) is None
        u32.ShowWindow(game, 6)
        assert windows.title(game) is None
    finally:
        over and (over.kill(), over.wait())              # its window is only gone with it, and could be in front of the next test's
        u32.DestroyWindow(game), u32.DestroyWindow(bare)


def test_goes_above_a_large_window_that_hides_its_title_bar():
    """A tester left one open with a box in front of it to pick a file. Past that Windows let the game no more, and there was no place to click it."""
    u32 = windows.u32
    game = u32.CreateWindowExW(0x08000000, "#32770", "with a title", 0x90CF0000, LEFT, TOP, 400, 100, None, None, None, None)
    bare = u32.CreateWindowExW(0x08000000, "Static", "bare", 0x90000100, LEFT, TOP + 200, 100, 100, None, None, None, None)
    over = subprocess.Popen([sys.executable, "-c", OTHER, "8", str(LEFT - 50), str(TOP - 50), str(0x90000100), "600"], stdout=subprocess.PIPE, text=True)
    try:
        assert over.stdout.readline().strip() == "there"
        other = int(over.stdout.readline())
        for above in -1, -2:                         # on a desktop in use, a new window can begin below others
            u32.SetWindowPos(other, above, 0, 0, 0, 0, 0x13)
        assert [windows._on_top(game, LEFT + x, TOP + 12) for x in range(20, 400, 40)] + [windows._on_top(bare, LEFT + 50, TOP + 250)] == 11 * [other]
        assert windows.title(bare) is None and windows._on_top(bare, LEFT + 50, TOP + 250) == other               # nothing to click, so it stays there
        at = windows.title(game)
        assert at is not None and TOP < at[1] < TOP + 40 and windows._on_top(game, *at) is None
        assert not u32.GetWindowLongW(game, -20) & 8                                # and it doesn't stay above all others for good
    finally:
        over.kill(), over.wait()
        u32.DestroyWindow(game), u32.DestroyWindow(bare)


OTHER = """
import ctypes, sys, time
from ctypes import wintypes
u32, style, left, top = ctypes.windll.user32, 0x08000008 ^ int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
u32.CreateWindowExW.restype = wintypes.HWND
look, size = (int(more) for more in (*sys.argv[4:], 0x90000100, 100)[:2])
window = wintypes.HWND(u32.CreateWindowExW(style, "Static", "other", look, left, top, size, size, None, None, None, None))
if style & 0x80000:
    u32.SetLayeredWindowAttributes(window, 0, 120, 2)
print("there", flush=True)
print(window.value, flush=True)
message = wintypes.MSG()
while u32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
    if message.message == 0x8001:
        print("hangs", flush=True)
        time.sleep(message.wParam)
    u32.DispatchMessageW(ctypes.byref(message))
"""


def test_a_click_on_a_window_of_its_own_reaches_it():
    ours = _window()
    try:
        assert not windows.covered(ours, *MIDDLE)
    finally:
        windows.u32.DestroyWindow(ours)


def test_knows_where_its_own_windows_are():
    ours = _window()
    try:
        left, top, right, bottom = windows._of_this_app(ours)
        assert (left, top, right, bottom) == (LEFT, TOP, LEFT + 100, TOP + 100) and windows._on_top(ours, *MIDDLE) is None
        assert windows._of_this_app(windows.u32.GetDesktopWindow()) is None and windows._of_this_app(0) is None
    finally:
        windows.u32.DestroyWindow(ours)


@pytest.mark.parametrize("style, is_covered", [(0, True), (0x80020, False)], ids=["a window", "an overlay that lets clicks through"])
def test_a_window_of_another_program_on_top(style, is_covered):
    """Many people have such an overlay over the game all the time, for calls or for the frame rate."""
    ours = _window()
    other = subprocess.Popen([sys.executable, "-c", OTHER, *map(str, (style, LEFT, TOP))], text=True, stdout=subprocess.PIPE,
                             creationflags=0x08000000)
    try:
        assert other.stdout.readline().strip() == "there"
        assert windows.covered(ours, *MIDDLE) is is_covered
        over = windows._on_top(ours, *MIDDLE)
        assert bool(over) is is_covered and (not over or windows._of_this_app(over) is None)
    finally:
        other.kill(), other.communicate()
        windows.u32.DestroyWindow(ours)


def test_a_window_reaches_further_than_it_shows():
    """Around the frame it shows, Windows gives a window that can be resized a few pixels more, and they take the clicks there. That
    is how the game beside it comes to lie under it, with nothing hidden."""
    ours = _window()
    other = subprocess.Popen([sys.executable, "-c", OTHER, *map(str, (0, LEFT + 40, TOP + 20, 0x90040100, 60))], text=True,
                             stdout=subprocess.PIPE, creationflags=0x08000000)
    try:
        assert other.stdout.readline().strip() == "there"
        theirs, edge, inside, until = int(other.stdout.readline()), (LEFT + 42, TOP + 50), (LEFT + 70, TOP + 50), time.monotonic() + 5
        assert windows._on_top(ours, *edge) == windows._on_top(ours, *inside) == theirs
        while windows._shows(theirs, *edge) and time.monotonic() < until:
            time.sleep(0.1)
        if windows._shows(theirs, *edge):
            pytest.skip("this Windows shows all of a window's frame")
        assert windows._in_front(ours, *edge) is None and windows._in_front(ours, *inside) == theirs
    finally:
        other.kill(), other.communicate()
        windows.u32.DestroyWindow(ours)


def test_knows_when_another_program_is_on_top_of_a_window(monkeypatch):
    """A click there would go to that one."""
    programs = {7: 100, 71: 100, 8: 200, None: 0}             # the windows, and which program each one belongs to
    there = {(10, 10): 7, (20, 10): 71, (30, 10): 8, (40, 10): None}
    monkeypatch.setattr(windows, "u32", SimpleNamespace(
        WindowFromPoint=lambda at: there[at.x, at.y], GetAncestor=lambda hwnd, which: hwnd,
        GetWindowThreadProcessId=lambda hwnd, out: setattr(out._obj, "value", programs[hwnd])))
    assert [windows.covered(7, *at) for at in there] == [False, False, True, False]


# ---- pictures of a window. Being asked for one makes Roblox turn white for a moment on some computers
APP, ANOTHER = 5, 6                                    # a window of this app, and one of another program


class Desk:
    """A window with a game in it: what the game shows, and what each way of taking a picture gives."""

    def __init__(self, monkeypatch, draws_into_window=False, white=()):
        self.now, self.asked, self.into, self.rng = 100.0, 0, draws_into_window, np.random.default_rng(3)
        self.window, self.old, self.white = windows.Window(77, 1, "Roblox"), None, white     # white: which times it gives nothing else
        self.above = {}                                # what is on top of its left (False) and its right part (True)
        self.front, self.flash = 1, 0.0                # which window is in front, and until when this one shows white because it was asked
        self.next_frame()
        monkeypatch.setattr(windows, "_own", {})
        monkeypatch.setattr(windows, "_asked", {})
        monkeypatch.setattr(windows, "_flashed", [])
        monkeypatch.setattr(windows, "_rest", {})
        monkeypatch.setattr(windows, "_copy", self.copy)
        monkeypatch.setattr(windows, "_on_top", lambda hwnd, x, y: self.above.get(x >= 700))
        monkeypatch.setattr(windows, "_shows", lambda hwnd, x, y: True)
        monkeypatch.setattr(windows, "_of_this_app", lambda hwnd: (700, 0, 960, 1040) if hwnd == APP else None)
        monkeypatch.setattr(windows, "_where", lambda hwnd: (700, 0, 960, 1040))
        monkeypatch.setattr(windows, "front", lambda: self.front)
        monkeypatch.setattr(windows.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(windows.Window, "alive", lambda w: True)
        monkeypatch.setattr(windows.Window, "minimized", lambda w: False)
        monkeypatch.setattr(windows.Window, "client_rect", lambda w: (300, 200, 640, 360))

    def next_frame(self):
        self.game = cv2.resize(self.rng.integers(0, 255, (9, 16, 3), np.uint8), (640, 360), interpolation=cv2.INTER_CUBIC)

    def copy(self, w, h, hwnd=None, at=(0, 0), ask=False):
        if ask:
            self.asked, self.flash = self.asked + 1, self.now + 0.1
            return np.full((h, w, 3), 255, np.uint8) if self.asked in self.white else self.game.copy()
        if hwnd is None:
            assert at == (300, 200)
            img = self.game.copy()
            if self.front == 77:
                img[:] = 255 if self.now < self.flash else img
                img[:, 400:] = 90 if self.above.get(True) == ANOTHER else img[:, 400:]
            return img
        return self.game.copy() if self.into else np.full((h, w, 3), 255, np.uint8) if self.old is None else self.old.copy()

    def look(self, times=1, every=0.5):
        """Whether each picture is what the game shows."""
        right = []
        for _ in range(times):
            self.now += every
            self.next_frame()
            img = windows.grab(self.window)
            right.append(img is not None and np.array_equal(img, self.game))
        return all(right)


def test_doesnt_ask_a_window_for_its_picture_when_it_can_copy_it(monkeypatch):
    desk = Desk(monkeypatch, draws_into_window=True)
    assert desk.look(100) and desk.asked == 1


def test_asks_a_window_that_has_nothing_drawn_into_it(monkeypatch):
    """That is how it is on most computers: the game hands its pictures over, and the window itself stays white."""
    desk = Desk(monkeypatch, draws_into_window=False)
    assert desk.look(100) and desk.asked == 100


def test_isnt_fooled_by_what_was_drawn_there_before(monkeypatch):
    """The picture from while it was starting can still be in the window, under the game."""
    desk = Desk(monkeypatch, draws_into_window=False)
    desk.old = desk.game.copy()
    assert desk.look(60)


def test_notices_when_the_game_no_longer_draws_into_the_window(monkeypatch):
    desk = Desk(monkeypatch, draws_into_window=True)
    assert desk.look(20)
    desk.into, desk.old = False, desk.game.copy()
    desk.look(12)
    assert desk.look(40)


def test_a_game_that_stands_still_is_rarely_asked(monkeypatch):
    """While it loads, or when the connection is gone."""
    desk = Desk(monkeypatch, draws_into_window=True)
    for _ in range(120):
        desk.now += 0.5
        assert np.array_equal(windows.grab(desk.window), desk.game)
    assert desk.asked <= 13


def test_a_white_picture_is_none(monkeypatch):
    desk = Desk(monkeypatch, white=range(1, 4))
    assert [desk.look() for _ in range(5)] == [False] * 3 + [True] * 2
    desk.white, desk.asked = (1,), 0
    assert windows.grab(desk.window) is None


@pytest.mark.parametrize("white, flashes", [(range(4, 100, 10), True), (range(1, 30), False), ((20, 60), False), ((), False)],
                         ids=["now and then", "while it starts", "twice in a long time", "never"])
def test_notices_that_the_game_flashes(monkeypatch, white, flashes):
    """Then one of its pictures is plain white every few seconds. The game never is."""
    desk = Desk(monkeypatch, white=white)
    desk.look(60)
    assert windows.flashes() is flashes


@pytest.fixture
def screen():
    windows.from_screen(True)
    yield
    windows.from_screen(False)


def test_copies_the_picture_from_the_screen(monkeypatch, screen):
    desk = Desk(monkeypatch)
    assert desk.look(50) and desk.asked == 0


def test_what_this_app_covers_is_black(monkeypatch, screen):
    """Before Start it is in front of the game. That is no reason to let the game flash."""
    desk = Desk(monkeypatch)
    desk.above = {True: APP}
    for _ in range(20):
        desk.now += 0.5
        img = windows.grab(desk.window)
        assert np.array_equal(img[:, :400], desk.game[:, :400]) and not img[:, 400:].any()
    assert desk.asked == 0


def test_a_window_nobody_sees_can_be_asked(monkeypatch, screen):
    """Another account's window is on top of all of it."""
    desk = Desk(monkeypatch)
    desk.above = {False: ANOTHER, True: ANOTHER}
    assert desk.look(20) and desk.asked == 20


def test_the_window_beside_it_is_not_on_top_of_it(monkeypatch, screen):
    """Around its frame a window has some pixels that take its clicks and show nothing. So of two games side by side, the one that
    was clicked last lies a little over the other one. That one was asked for its picture then, which is what flashes, and with a
    game that answers white it wasn't seen for minutes: a tester's second account missed Play Again like that."""
    desk = Desk(monkeypatch)
    desk.above = {True: ANOTHER}
    monkeypatch.setattr(windows, "_shows", lambda hwnd, x, y: False)
    assert desk.look(50) and desk.asked == 0


def test_knows_where_a_window_shows_nothing(monkeypatch):
    def frame(hwnd, what, rect, size):
        if hwnd == 9 or what != 9:
            return -2147024890                          # Windows doesn't say
        rect._obj.left, rect._obj.top, rect._obj.right, rect._obj.bottom = (150, 75, 450, 375) if hwnd == 8 else (100, 50, 300, 250)
        return 0

    def all_of_it(hwnd, rect):
        rect._obj.left, rect._obj.top, rect._obj.right, rect._obj.bottom = 93, 50, 307, 257
        return hwnd != 6
    monkeypatch.setattr(windows, "dwm", SimpleNamespace(DwmGetWindowAttribute=frame))
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetWindowRect=all_of_it))
    assert windows._shows(7, 100, 50) and windows._shows(7, 299, 249)
    assert not windows._shows(7, 96, 100) and not windows._shows(7, 300, 100) and not windows._shows(7, 200, 252)
    assert windows._shows(9, 0, 0)                      # then it counts as one that can be seen
    assert windows._shows(6, 96, 100)                   # and so it does when nobody says how far it reaches
    # where this app can't count in real pixels, that frame is somewhere else than the window. Then it is believed at the edge only
    assert windows._shows(8, 140, 150) and not windows._shows(8, 96, 150)


def test_a_window_that_can_be_seen_in_parts_is_rarely_asked(monkeypatch, screen):
    desk = Desk(monkeypatch)
    desk.above = {True: ANOTHER}
    assert 6 <= sum(desk.look() for _ in range(41)) == desk.asked <= 8                   # in 20 seconds


@pytest.mark.parametrize("white", [(), range(1, 100)], ids=["it answers", "it answers white"])
def test_what_is_always_on_top_hides_only_what_lies_under_it(monkeypatch, screen, white):
    """The game is in front, and a small window of another program, like one with a video, stays on top of that. The game was only seen every three
    seconds then. Now that goes for what lies under the video, and nothing of the video itself gets into a picture."""
    desk = Desk(monkeypatch, white=white)
    desk.above, desk.front, under = {True: ANOTHER}, 77, np.zeros((360, 240, 3), np.uint8)
    for _ in range(41):
        desk.now += 0.5
        desk.next_frame()
        asked, img = desk.asked, windows.grab(desk.window)
        under = desk.game[:, 400:].copy() if desk.asked > asked and not white else under
        assert np.array_equal(img[:, :400], desk.game[:, :400]) and np.array_equal(img[:, 400:], under)
    assert 6 <= desk.asked <= 8 and not windows.under(77)


def test_what_lies_under_a_small_window_is_not_believed_for_long(monkeypatch, screen):
    """Once a game only answers white, that part stays as it was. A button that was there would be there for hours."""
    desk = Desk(monkeypatch, white=range(3, 1000))
    desk.above, desk.front, old = {True: ANOTHER}, 77, []
    for _ in range(80):
        desk.now += 0.5
        desk.next_frame()
        img = windows.grab(desk.window)
        assert np.array_equal(img[:, :400], desk.game[:, :400])
        old.append(bool(img[:, 400:].any()))
    assert 2 * 10 <= sum(old) <= 2 * 15 and not any(old[30:]), "in 40 seconds"


def test_the_pictures_of_closed_windows_are_not_kept(monkeypatch, screen):
    desk = Desk(monkeypatch)
    desk.above, desk.front = {True: ANOTHER}, 77
    assert desk.look() and len(windows._rest) == 1
    desk.window, desk.front = windows.Window(78, 1, "Roblox"), 78
    desk.now += 60
    windows.grab(desk.window)
    assert list(windows._rest) == [78]


def test_a_flash_is_no_picture(monkeypatch, screen):
    """When the game was asked for its picture it shows white on the screen for a moment."""
    desk = Desk(monkeypatch)
    desk.above, desk.front, seen = {True: ANOTHER}, 77, []
    for _ in range(100):
        desk.now += 0.05
        img = windows.grab(desk.window)
        seen.append(img is not None)
        assert img is None or np.array_equal(img, desk.game)
    assert desk.asked == 2 and seen.count(False) == 2, seen


def test_near_the_end_of_a_night_it_is_asked_more_often(monkeypatch, screen):
    """Play Again is there for ten seconds only, and some of the answers are white."""
    desk = Desk(monkeypatch)
    desk.above, desk.window.soon = {True: ANOTHER}, True
    assert 18 <= sum(desk.look() for _ in range(41)) == desk.asked <= 22                 # in 20 seconds


def test_knows_which_windows_lie_under_others(monkeypatch, screen):
    """These have to come to the front to be seen. One under a window of this app hasn't: it plays on with what is left."""
    desk = Desk(monkeypatch)
    assert desk.look() and not windows.under(77)
    for above, under in (({True: ANOTHER}, True), ({True: APP}, False), ({True: ANOTHER, False: ANOTHER}, True), ({}, False)):
        desk.above = above
        desk.look()
        assert windows.under(77) is under, above
    desk.above = {True: ANOTHER}
    desk.look()
    windows.from_screen(False)
    assert not windows.under(77)


def test_switched_off_again_it_has_to_notice_it_anew(monkeypatch, screen):
    desk = Desk(monkeypatch)
    windows._flashed.extend([99.0] * 5)
    assert windows.flashes()
    windows.from_screen(False)
    assert not windows.flashes() and desk.look(5) and desk.asked == 5


def test_copies_the_right_part_of_the_screen_and_of_a_window():
    """With a window of our own that something is drawn into."""
    ours = _window()
    try:
        dc = windows.u32.GetDC(ours)
        rect, brush = wintypes.RECT(20, 10, 70, 50), windows.g32.CreateSolidBrush(0x2050C0)
        windows.u32.FillRect(ctypes.c_void_p(dc), ctypes.byref(rect), ctypes.c_void_p(brush))
        windows.g32.GdiFlush()
        img = windows._copy(100, 90, ours)
        assert img.shape == (90, 100, 3) and (img[11:49, 21:69] == (0x20, 0x50, 0xC0)).all(), img[30, 45]
        assert not (img[55:] == (0x20, 0x50, 0xC0)).all(axis=2).any() and not (img[:, 75:] == (0x20, 0x50, 0xC0)).all(axis=2).any()
        windows.u32.ReleaseDC(ours, dc)
    finally:
        windows.u32.DestroyWindow(ours)


# ---- a window that hangs ("not responding"). Windows waits for it with some of what it is asked, and so would all the accounts
@pytest.fixture
def hanging(monkeypatch):
    """A window of another program, and how to let it hang for some seconds."""
    monkeypatch.setattr(windows, "_own", {})
    monkeypatch.setattr(windows, "_alike", lambda *pictures: False)              # it has to be asked, as most games have to
    other = subprocess.Popen([sys.executable, "-c", OTHER, *map(str, (0, LEFT, TOP))], text=True, stdout=subprocess.PIPE,
                             creationflags=0x08000000)
    assert other.stdout.readline().strip() == "there"
    window = windows.Window(int(other.stdout.readline()), other.pid, "other")

    def hang(seconds):
        monkeypatch.setattr(windows, "ANSWER_S", 0.5)
        windows.u32.PostMessageW(wintypes.HWND(window.hwnd), 0x8001, seconds, 0)
        assert other.stdout.readline().strip() == "hangs"
    yield window, hang
    other.kill(), other.communicate()


def _gives_a_picture(window):
    """It does as soon as it has painted itself."""
    until = time.monotonic() + 15
    while windows.grab(window) is None:
        assert time.monotonic() < until
        time.sleep(0.1)


def test_does_not_wait_for_the_picture_of_a_window_that_hangs(hanging):
    window, hang = hanging
    _gives_a_picture(window)
    hang(4)
    began, picture = time.monotonic(), windows.grab(window)
    assert time.monotonic() - began < 2 and picture is None
    began, pictures = time.monotonic(), [windows.grab(window) for _ in range(5)]
    assert time.monotonic() - began < 0.4 and pictures == [None] * 5             # it isn't asked again as long as it hangs
    _gives_a_picture(window)


def test_a_game_that_hangs_is_not_closed(monkeypatch, hanging):
    """After five seconds Windows hides a window that hangs and shows a pale copy in its place. The match in it goes on afterwards."""
    window, hang = hanging
    monkeypatch.setattr(windows, "_exe", lambda pid: windows.ROBLOX if pid == window.pid else "")
    windows.u32.SetWindowTextW(wintypes.HWND(window.hwnd), "Roblox")
    there = lambda: window.hwnd in [one.hwnd for one in windows.roblox_windows()]

    def until(what, seconds):
        end = time.monotonic() + seconds
        while there() is not what:
            assert time.monotonic() < end
            time.sleep(0.1)
    assert there()
    windows.u32.ShowWindow(wintypes.HWND(window.hwnd), 0)
    assert not there()                                   # a hidden one that answers is only its icon near the clock
    hang(7)
    until(True, 6.5)
    until(False, 6)


def test_a_mistake_while_it_takes_the_picture_is_not_lost(monkeypatch, hanging):
    def out_of_memory(*size, ask=False, **more):
        raise MemoryError
    monkeypatch.setattr(windows, "_copy", out_of_memory)
    with pytest.raises(MemoryError):                     # the runner writes it into the log and the reports
        windows.grab(hanging[0])


def test_does_not_wait_for_a_minimized_window_that_hangs(monkeypatch, hanging):
    window, hang = hanging
    monkeypatch.setattr(windows, "_send", lambda *items: None)                   # no key goes down in a test
    windows.u32.ShowWindow(window.hwnd, 6)
    assert window.minimized()
    hang(6)
    began = time.monotonic()
    assert not windows.focus(window.hwnd) and time.monotonic() - began < 4


def test_the_work_area_ends_above_the_taskbar():
    left, top, right, bottom = windows.work_area()
    wide, high = windows.u32.GetSystemMetrics(0), windows.u32.GetSystemMetrics(1)
    assert 0 <= left < right <= wide and 0 <= top < bottom <= high
    assert right - left > wide / 2 and bottom - top > high / 2


def test_waits_for_the_version_before_to_close():
    """After an update both are there for a moment."""
    name = f"test-{uuid.uuid4()}"
    held = windows.k32.CreateMutexW(None, False, name)
    assert windows.already_running(name, wait=0.3) is True
    threading.Timer(0.5, windows.k32.CloseHandle, [held]).start()
    assert windows.already_running(name, wait=10) is False


def test_sees_a_copy_that_somebody_opened_as_administrator():
    """Windows says that there is one, but doesn't let this one have a look at it. Here nobody may, administrator or not."""
    class Rules(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("who", ctypes.c_void_p), ("inherit", wintypes.BOOL)]
    name, who = f"test-{uuid.uuid4()}", ctypes.c_void_p()
    assert ctypes.windll.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:", 1, ctypes.byref(who), None)
    held = windows.k32.CreateMutexW(ctypes.byref(Rules(ctypes.sizeof(Rules), who, False)), False, name)
    assert held and windows.already_running(name) is True
    threading.Timer(0.5, windows.k32.CloseHandle, [held]).start()
    assert windows.already_running(name, wait=10) is False


def test_only_one_copy_of_the_app_runs():
    name = f"test-{uuid.uuid4()}"
    ask = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from looter import windows; "
           f"print(windows.already_running({name!r}), flush=True); sys.stdin.read()")
    first = subprocess.Popen([sys.executable, "-c", ask], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert first.stdout.readline().strip() == "False"
    assert subprocess.run([sys.executable, "-c", ask], input="", text=True, capture_output=True).stdout.strip() == "True"
    first.communicate("")
    assert subprocess.run([sys.executable, "-c", ask], input="", text=True, capture_output=True).stdout.strip() == "False"


def test_a_window_of_the_app_that_stays_open_does_not_leave_the_game_black(monkeypatch):
    """The one that shows what it sees can lie on a game for hours. Under it the game is asked for its picture, as under another
    program's window, and no more often than there: with "Stop white flashes" on, that is what flashes."""
    game, ours = 5, 0x77
    monkeypatch.setattr(windows, "_in_front", lambda hwnd, x, y: ours if x < 160 and y < 120 else None)
    monkeypatch.setattr(windows, "_of_this_app", lambda hwnd: (0, 0, 160, 120))
    monkeypatch.setattr(windows, "_copy", lambda w, h, *more, **how: np.full((h, w, 3), 200, np.uint8))
    monkeypatch.setattr(windows, "_ask", lambda hwnd, w, h: np.full((h, w, 3), 100, np.uint8))
    monkeypatch.setattr(windows, "_apart", set())
    monkeypatch.setattr(windows, "_asked", {})
    img = windows._on_the_screen(game, 0, 0, 640, 480)
    assert img[60, 80].tolist() == [0, 0, 0] and img[300, 400].tolist() == [200, 200, 200]          # the app itself, before Start
    windows.apart(hex(ours))
    assert windows._on_the_screen(game, 0, 0, 640, 480)[60, 80].tolist() == [100, 100, 100]
    assert windows._on_the_screen(game, 0, 0, 640, 480) is None


def test_tells_how_much_memory_the_app_has_and_how_much_there_is_for_all():
    before, room = windows.own_memory()
    much = np.ones(300 * 2 ** 20, np.uint8)
    after, less = windows.own_memory()
    assert 0.01 < before < 8 and 0.25 < after - before < 0.4 and 0 < less < room and len(much)


@pytest.mark.parametrize("ends, running, is_crash", [
    ("SingleSurfaceApp] shutDown: (stage:UGCGame).\n" + "destroy controllers\n" * 60, "", False), ("onSessionHeartbeat sc_count 302\n" * 9, "", True),
    ("onSessionHeartbeat sc_count 302\n" * 9, "robloxplayerbeta.exe", False), (None, "", None)])
def test_knows_a_crash_of_roblox_by_its_log(tmp_path, monkeypatch, ends, running, is_crash):
    """A closed window can also mean that Roblox goes on next to the clock."""
    monkeypatch.setattr(windows, "_exe", lambda pid: running)
    path = tmp_path / "x_Player_1_last.log"
    if ends is not None:
        path.write_text("Joining game\n" * 20000 + ends)
    assert windows.crashed(windows.Window(1, 2, "Roblox"), path) is is_crash
    assert windows.crashed(windows.Window(1, 2, "Roblox"), None) is (False if running else None)


def test_tells_how_much_memory_the_computer_has():
    memory, free = windows.memory()
    assert 1 < memory < 4096 and 0 <= free < memory
