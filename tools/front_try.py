"""What keeps a window from coming to the front, and what helps. Only a try, and only for GitHub's computers.

  python tools/front_try.py            as whoever started it
  python tools/front_try.py low        the same as a program without the rights of an administrator, with one that has them in front"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes as wt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
u32 = ctypes.WinDLL("user32")
u32.WindowFromPoint.argtypes, u32.WindowFromPoint.restype = (wt.POINT,), wt.HWND
u32.GetAncestor.argtypes, u32.GetAncestor.restype = (wt.HWND, wt.UINT), wt.HWND
u32.GetForegroundWindow.restype = u32.FindWindowW.restype = wt.HWND
u32.SendMessageW.argtypes = wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM
OUT = Path(os.environ.get("FRONT_OUT") or ROOT / "build" / "front")

WINDOW = r'''
import sys, threading, time, tkinter as tk
from tkinter import filedialog
root = tk.Tk(); root.title(sys.argv[1]); root.geometry(sys.argv[2])
menu = tk.Menu(root, tearoff=0); [menu.add_command(label=f"line {i}") for i in range(8)]
def does(what):
    if what == "menu": menu.tk_popup(root.winfo_rootx() + 60, root.winfo_rooty() + 60)
    if what == "hang": time.sleep(9)
    if what == "dialog": filedialog.askopenfilename(parent=root)
    if what == "gone": root.withdraw()
    if what == "back": root.deiconify()
    if what == "top": root.attributes("-topmost", True)
    if what == "nottop": root.attributes("-topmost", False)
    if what == "small": root.iconify()
    if what == "full": root.attributes("-fullscreen", True)
def reads():
    for line in sys.stdin: root.after(0, does, line.strip())
threading.Thread(target=reads, daemon=True).start()
root.mainloop()
'''


def window(title, place):
    p = subprocess.Popen([sys.executable, "-c", WINDOW, title, place], stdin=subprocess.PIPE, text=True)
    for _ in range(100):
        time.sleep(0.1)
        if hwnd := u32.FindWindowW(None, title):
            time.sleep(0.5)
            return p, hwnd
    raise SystemExit(f"no window {title}")


def tap(*keys):
    for k in keys:
        u32.keybd_event(k, 0, 0, 0)
    time.sleep(0.05)
    for k in keys[::-1]:
        u32.keybd_event(k, 0, 2, 0)


def who(windows):
    hwnd = u32.GetForegroundWindow()
    name, title = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80)
    u32.GetClassNameW(wt.HWND(hwnd), name, 80), u32.GetWindowTextW(wt.HWND(hwnd), title, 80)
    return f"{windows.front_program() or '(no name)'} {name.value or '-'} '{title.value[:30]}'" if hwnd else "no window at all"


def grip(hwnd):
    """A place on its title bar that nothing covers."""
    r = wt.RECT()
    u32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    for part in 0.5, 0.35, 0.65, 0.2, 0.8:
        x, y = int(r.left + part * (r.right - r.left)), r.top + 14
        if u32.GetAncestor(u32.WindowFromPoint(wt.POINT(x, y)), 2) == hwnd and u32.SendMessageW(hwnd, 0x84, 0, y << 16 | x & 0xFFFF) == 2:
            return x, y
    return None


def click(x, y):
    u32.SetCursorPos(x, y)
    time.sleep(0.05)
    u32.mouse_event(2, 0, 0, 0, 0), time.sleep(0.03), u32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.4)


def main(low):
    if os.environ.get("GITHUB_ACTIONS") != "true" and "FRONT_TRY" not in os.environ:
        sys.exit("only on GitHub's computers")
    from looter import windows
    OUT.mkdir(parents=True, exist_ok=True)
    print("administrator:", ctypes.windll.shell32.IsUserAnAdmin(), flush=True)
    lock = wt.DWORD()
    u32.SystemParametersInfoW(0x2000, 0, ctypes.byref(lock), 0)
    print("the front stays locked for", lock.value, "ms", flush=True)
    game, target = window("target", "800x560+420+60")
    if low:
        other, there = None, u32.FindWindowW(None, "other")
    else:
        other, there = window("other", "700x420+40+300")

    def says(what):
        other.stdin.write(what + "\n"), other.stdin.flush()

    def front():
        tap(0x12)
        u32.SetForegroundWindow(wt.HWND(there))
        time.sleep(0.4)

    def own():
        """The game itself is in front, as while it is played."""
        tap(0x12)
        u32.SetForegroundWindow(wt.HWND(target))
        time.sleep(0.4)

    def free():
        """A place in the window that nothing covers, at its upper edge."""
        r = wt.RECT()
        u32.GetWindowRect(wt.HWND(target), ctypes.byref(r))
        for part in 0.5, 0.35, 0.65, 0.2, 0.8:
            x, y = int(r.left + part * (r.right - r.left)), r.top + 6
            if u32.GetAncestor(u32.WindowFromPoint(wt.POINT(x, y)), 2) == target:
                return x, y

    WIN, ESC = 0x5B, 0x1B
    game.stdin.write("full\n"), game.stdin.flush(), time.sleep(1.5)
    cases = {"another program": (front, None)}
    if False:
        cases |= {
            "its menu is open": (lambda: (front(), says("menu")), None),
            "its file dialog is open": (lambda: (front(), says("dialog")), None),
            "it hangs": (lambda: (front(), says("hang")), lambda: time.sleep(9)),
            "it always stays on top": (lambda: (front(), says("top")), lambda: says("nottop")),
            "it was hidden": (lambda: (front(), says("gone")), lambda: says("back")),
            "it was minimized": (lambda: (front(), says("small")), lambda: says("back")),
        }
    cases |= {
        "start menu": (lambda: tap(WIN), None),
        "search": (lambda: tap(WIN, 0x53), None),
        "quick settings": (lambda: tap(WIN, 0x41), None),
        "notifications": (lambda: tap(WIN, 0x4E), None),
        "task bar": (lambda: tap(WIN, 0x54), None),
        "task view": (lambda: tap(WIN, 0x09), None),
        "run": (lambda: tap(WIN, 0x52), None),
        "windows x menu": (lambda: tap(WIN, 0x58), None),
        "desktop": (lambda: tap(WIN, 0x44), None),
    }
    def escape(times=1):
        for _ in range(times):
            tap(ESC)
            for n in range(25):
                time.sleep(0.02)
                if windows.front() in (target, there):
                    print(f"    away after {0.02 * n:.2f} s: {who(windows)}")
                    break
            else:
                print("    still there:", who(windows))
                continue
            break
        return windows.focus(target)

    ways = {
        "as now": lambda: windows.focus(target),
        "esc": escape,
        "esc x2": lambda: escape(2),
        "in it": lambda: (at := free()) and (click(*at), windows.front() == target)[1],
    }
    for name, (opens, after), way, does, first in [(n, c, w, d, f) for n, c in cases.items() for w, d in ways.items() for f in (front, own)]:
        if True:
            tap(ESC), time.sleep(0.2), tap(ESC), time.sleep(0.2)
            first()
            opens()
            time.sleep(1.6)
            before, at = who(windows), grip(target)
            if way == "as now":
                try:
                    from PIL import ImageGrab
                    ImageGrab.grab().save(OUT / f"{'low ' if low else ''}{name}.png")
                except Exception as e:
                    print("  no picture:", e)
            began = time.monotonic()
            good = does()
            took = time.monotonic() - began
            right = who(windows)
            time.sleep(1.2)
            later = who(windows)
            print(f"{name:18} {'game' if first is own else 'other':5} {way:7} {'yes' if good else 'NO ':3} {took:4.1f} s | before: {before} | free title {'yes' if at else 'no'} | then: {right}"
                  + (f" | later: {later}" if later != right else ""), flush=True)
            if after:
                after()
    game.kill(), other and other.kill()


if __name__ == "__main__":
    main("low" in sys.argv[1:])
