"""Freeing Roblox's one-window lock on Windows. A small program stands in for Roblox and the lock gets a
made-up name, so no real Roblox window is ever touched."""
import subprocess
import threading
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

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


def test_the_game_gets_the_processor_first():
    ask = ("import ctypes, sys; sys.path.insert(0, '.')\nfrom looter import windows\nwindows.let_the_game_go_first()\n"
           "print(hex(ctypes.WinDLL('kernel32').GetPriorityClass(ctypes.c_void_p(-1))))")
    done = subprocess.run([sys.executable, "-c", ask], cwd=ROOT, text=True, capture_output=True)
    assert done.stdout.strip() == "0x4000", done.stderr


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


@pytest.mark.parametrize("swapped, right", [(0, [0x2, 0x4]), (1, [0x8, 0x10])], ids=["as usual", "for the left hand"])
def test_clicks_with_the_main_button(monkeypatch, swapped, right):
    """What is sent is a button of the mouse itself. Where left and right are swapped, the main one is on the right."""
    sent = []
    monkeypatch.setattr(windows, "u32", SimpleNamespace(GetSystemMetrics=lambda n: swapped if n == 23 else 0))
    monkeypatch.setattr(windows, "_send", lambda *items: sent.extend(i.u.mi.dwFlags for i in items))
    windows.button(True), windows.button(False)
    assert sent == right


def _window():
    """One of our own, above all others. With SS_NOTIFY, because without it a Static lets clicks through to what is under it."""
    return windows.u32.CreateWindowExW(0x08000008, "Static", "test", 0x90000100, 200, 200, 300, 200, None, None, None, None)


OTHER = """
import ctypes, sys
from ctypes import wintypes
u32, style = ctypes.windll.user32, 0x08000008 | int(sys.argv[1])
u32.CreateWindowExW.restype = wintypes.HWND
window = wintypes.HWND(u32.CreateWindowExW(style, "Static", "other", 0x90000100, 200, 200, 300, 200, None, None, None, None))
if style & 0x80000:
    u32.SetLayeredWindowAttributes(window, 0, 120, 2)
print("there", flush=True)
message = wintypes.MSG()
while u32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
    u32.DispatchMessageW(ctypes.byref(message))
"""


def test_a_click_on_a_window_of_its_own_reaches_it():
    ours = _window()
    try:
        assert not windows.covered(ours, 300, 300)
    finally:
        windows.u32.DestroyWindow(ours)


@pytest.mark.parametrize("style, is_covered", [(0, True), (0x80020, False)], ids=["a window", "an overlay that lets clicks through"])
def test_a_window_of_another_program_on_top(style, is_covered):
    """Many people have such an overlay over the game all the time, for calls or for the frame rate."""
    ours = _window()
    other = subprocess.Popen([sys.executable, "-c", OTHER, str(style)], text=True, stdout=subprocess.PIPE, creationflags=0x08000000)
    try:
        assert other.stdout.readline().strip() == "there"
        assert windows.covered(ours, 300, 300) is is_covered
    finally:
        other.kill(), other.communicate()
        windows.u32.DestroyWindow(ours)


def test_knows_when_another_program_is_on_top_of_a_window(monkeypatch):
    """A click there would go to that one."""
    programs = {7: 100, 71: 100, 8: 200, None: 0}             # the windows, and which program each one belongs to
    there = {(10, 10): 7, (20, 10): 71, (30, 10): 8, (40, 10): None}
    monkeypatch.setattr(windows, "u32", SimpleNamespace(
        WindowFromPoint=lambda at: there[at.x, at.y],
        GetWindowThreadProcessId=lambda hwnd, out: setattr(out._obj, "value", programs[hwnd])))
    assert [windows.covered(7, *at) for at in there] == [False, False, True, False]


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


def test_only_one_copy_of_the_app_runs():
    name = f"test-{uuid.uuid4()}"
    ask = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from looter import windows; "
           f"print(windows.already_running({name!r}), flush=True); sys.stdin.read()")
    first = subprocess.Popen([sys.executable, "-c", ask], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert first.stdout.readline().strip() == "False"
    assert subprocess.run([sys.executable, "-c", ask], input="", text=True, capture_output=True).stdout.strip() == "True"
    first.communicate("")
    assert subprocess.run([sys.executable, "-c", ask], input="", text=True, capture_output=True).stdout.strip() == "False"
