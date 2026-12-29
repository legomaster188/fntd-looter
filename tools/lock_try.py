"""What a locked computer looks like from a program that goes on: who is in front, what its input does, and whether the pictures of a window
still change. Only a try, and only for GitHub's computers: nobody could unlock this one again."""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as wt
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
u32, wts = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("wtsapi32", use_last_error=True)
u32.GetForegroundWindow.restype = u32.FindWindowW.restype = u32.OpenInputDesktop.restype = u32.WindowFromPoint.restype = wt.HWND
u32.WindowFromPoint.argtypes = (wt.POINT,)

TARGET = r'''
import tkinter as tk
root = tk.Tk(); root.title("target"); root.state("zoomed")
text = tk.Label(root, font=("Arial", 60)); text.pack(expand=True)
def on(n=0): text.configure(text=str(n)); root.after(50, on, n + 1)
on(); root.mainloop()
'''
PAGE = """<title>moves</title><body style="margin:0;background:#123"><canvas id=c width=900 height=500></canvas><script>
let n=0;const g=c.getContext('2d');function f(){g.fillStyle='#123';g.fillRect(0,0,900,500);g.fillStyle='#fff';g.font='80px Arial';g.fillText(n++,40+n%600,200);requestAnimationFrame(f)}f()
</script>"""


def flags():
    """What Windows says about this session: 0 locked, 1 not."""
    data, size = ctypes.c_void_p(), wt.DWORD()
    if not wts.WTSQuerySessionInformationW(None, wt.DWORD(-1), 25, ctypes.byref(data), ctypes.byref(size)):
        return f"no answer, {ctypes.get_last_error()}"
    raw = ctypes.string_at(data, size.value)
    wts.WTSFreeMemory(data)
    return "level {}, state {}, flags {}".format(int.from_bytes(raw[0:4], "little"), *(int.from_bytes(raw[i:i + 4], "little", signed=True) for i in (12, 16)))


def desktop():
    h = u32.OpenInputDesktop(0, False, 0x0100 | 0x0001)
    if not h:
        return f"none, {ctypes.get_last_error()}"
    name, need = ctypes.create_unicode_buffer(80), wt.DWORD()
    u32.GetUserObjectInformationW(wt.HANDLE(h), 2, name, 160, ctypes.byref(need))
    u32.CloseDesktop(wt.HANDLE(h))
    return name.value


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("only on GitHub's computers")
    from looter import windows
    subprocess.Popen([sys.executable, "-c", TARGET])
    page = Path(tempfile.mkdtemp()) / "moves.html"
    page.write_text(PAGE, encoding="utf-8")
    edge = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                 if os.path.exists(p)), None)
    if edge:
        subprocess.Popen([edge, f"--app={page.as_uri()}", "--window-size=960,600", "--window-position=200,100", f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run",
                          "--disable-features=CalculateNativeWinOcclusion", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"])
    time.sleep(12)
    target, moves = u32.FindWindowW(None, "target"), u32.FindWindowW(None, "moves")
    print("the windows:", target, moves, sys.getwindowsversion(), flush=True)

    def pictures(hwnd):
        """How many of ten looks at it, a fifth of a second apart, differ from the one before."""
        if not hwnd:
            return "no window"
        win, seen = windows.Window(hwnd, 0, ""), []
        for _ in range(11):
            seen.append(windows.grab(win))
            time.sleep(0.2)
        none = sum(img is None for img in seen)
        return f"{sum(a is not None and b is not None and a.shape == b.shape and not np.array_equal(a, b) for a, b in zip(seen, seen[1:]))} of 10 new" + (f", {none} missing" if none else "")

    def state(when):
        kind = ctypes.create_unicode_buffer(60)
        hwnd = u32.GetForegroundWindow()
        u32.GetClassNameW(wt.HWND(hwnd), kind, 60)
        there = u32.WindowFromPoint(wt.POINT(500, 12))
        ctypes.set_last_error(0)
        sent = windows.u32.SendInput(1, ctypes.byref(windows.INPUT(1, windows._U(ki=windows.KEYBDINPUT(0x87, 0, 2, 0, 0)))), ctypes.sizeof(windows.INPUT))
        began = time.monotonic()
        got = windows.focus(target)
        took = time.monotonic() - began
        print(f"{when:>12}: session {flags()} | desktop {desktop()} | in front: {windows.front_program() or '-'} {kind.value or '-'} {hwnd} | at the title: {there} | "
              f"a key: {sent} | cursor {windows.cursor()} | focus {got} {took:.1f} s | title {windows.title(target)} | used {windows.used():.0f} s ago | "
              f"target {pictures(target)} | page {pictures(moves)}", flush=True)

    state("before")
    first = sys.argv[1] if len(sys.argv) > 1 else "game"
    if first == "folder":                               # something of Explorer's is in front when it gets locked
        subprocess.Popen(["explorer.exe", "C:\\Windows"])
        time.sleep(5)
        kind = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(wt.HWND(u32.GetForegroundWindow()), kind, 60)
        print("in front now:", windows.front_program(), kind.value, flush=True)
    print("locks:", ctypes.WinDLL("user32").LockWorkStation(), flush=True)
    began = time.monotonic()
    while time.monotonic() - began < 75:
        try:
            state(f"{time.monotonic() - began:.0f} s locked")
        except Exception as e:
            print("went wrong:", type(e).__name__, e, flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
