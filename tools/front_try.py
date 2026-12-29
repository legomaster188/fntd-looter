"""What keeps a game that others cover from coming to the front, and what helps. Only a try, and only for GitHub's computers.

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
u32.SetWindowPos.argtypes = wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
OUT = Path(os.environ.get("FRONT_OUT") or ROOT / "build" / "front")
WIN, ESC, ALT, SHIFT = 0x5B, 0x1B, 0x12, 0x10

WINDOW = r'''
import sys, threading, time, tkinter as tk
from tkinter import filedialog
root = tk.Tk(); root.title(sys.argv[1]); root.geometry(sys.argv[2]); root.configure(bg=sys.argv[3])
menu = tk.Menu(root, tearoff=0); [menu.add_command(label=f"line {i}") for i in range(8)]
def does(what):
    if what == "menu": menu.tk_popup(root.winfo_rootx() + 60, root.winfo_rooty() + 60)
    if what == "dialog": filedialog.askopenfilename(parent=root)
    if what == "max": root.state("zoomed")
    if what == "normal": root.state("normal")
def reads():
    for line in sys.stdin: root.after(0, does, line.strip())
threading.Thread(target=reads, daemon=True).start()
root.mainloop()
'''

PICKER = r'''
Add-Type -AssemblyName System.Runtime.WindowsRuntime, System.Windows.Forms
$null = [Windows.Storage.Pickers.FileOpenPicker, Windows.Storage.Pickers, ContentType=WindowsRuntime]
Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
[ComImport, Guid("3E68D4BD-7135-4D10-8018-9FB6D9F33FA1"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IInitializeWithWindow { void Initialize(IntPtr hwnd); }
public static class W { public static void Init(object o, IntPtr h) { ((IInitializeWithWindow)o).Initialize(h); } }
"@
$form = New-Object System.Windows.Forms.Form
$form.Text = 'picks'; $form.WindowState = 'Maximized'; $form.Show(); $form.Activate()
$p = New-Object Windows.Storage.Pickers.FileOpenPicker
$p.FileTypeFilter.Add('*')
[W]::Init($p, $form.Handle)
$op = $p.PickSingleFileAsync()
foreach ($i in 1..900) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 100 }
'''


def window(title, place, colour):
    p = subprocess.Popen([sys.executable, "-c", WINDOW, title, place, colour], stdin=subprocess.PIPE, text=True)
    for _ in range(150):
        time.sleep(0.1)
        if hwnd := u32.FindWindowW(None, title):
            time.sleep(0.5)
            return p, hwnd
    raise SystemExit(f"no window {title}")


def tap(*keys):
    for k in keys:
        u32.keybd_event(k, 0, 0, 0)
        time.sleep(0.02)
    time.sleep(0.05)
    for k in keys[::-1]:
        u32.keybd_event(k, 0, 2, 0)


def kind(hwnd):
    name = ctypes.create_unicode_buffer(80)
    u32.GetClassNameW(wt.HWND(hwnd), name, 80)
    return name.value or "-"


def main(low, refused=False):
    if os.environ.get("GITHUB_ACTIONS") != "true" and "FRONT_TRY" not in os.environ:
        sys.exit("only on GitHub's computers")
    from looter import inputs, windows
    OUT.mkdir(parents=True, exist_ok=True)
    print("administrator:", ctypes.windll.shell32.IsUserAnAdmin(), sys.getwindowsversion(), flush=True)
    levels = subprocess.run("whoami /groups", capture_output=True, text=True).stdout
    asks = subprocess.run(r"reg query HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System /v EnableLUA", capture_output=True, text=True).stdout
    print("level:", [" ".join(line.split())[:60] for line in levels.splitlines() if "Mandatory Level" in line], asks.split()[-1:], "refused:", refused, flush=True)
    sends, quiet = windows._send, [False]
    if "always" in sys.argv[1:]:                        # as if Windows let no program take the front, whatever is there
        inputs.system.focus = lambda hwnd: windows.front() == hwnd or bool(time.sleep(0.6))
    if refused:                                         # without the Alt key that the app taps first, Windows really refuses it the front
        windows._send = lambda *keys: None if quiet[0] and any(k.type == 1 and k.u.ki.wVk == ALT for k in keys) else sends(*keys)
    game, target = window("target", "800x560+420+60", "#206020")
    if low:
        other, there = None, u32.FindWindowW(None, "other")
    else:
        other, there = window("other", "700x420+40+300", "#602020")

    def who():
        hwnd = u32.GetForegroundWindow()
        title = ctypes.create_unicode_buffer(80)
        u32.GetWindowTextW(wt.HWND(hwnd), title, 80)
        return f"{windows.front_program() or '(no name)'} {kind(hwnd)} '{title.value[:24]}'" if hwnd else "no window at all"

    def says(p, what):
        p.stdin.write(what + "\n"), p.stdin.flush()
        time.sleep(0.6)

    says(game, "max")
    other and says(other, "max")

    def to(hwnd):
        quiet[0] = False
        for _ in range(3):
            if windows.focus(hwnd):
                break
            lift(hwnd)
            at = windows.title(hwnd)
            at and windows.press(*at, 0.03)
            time.sleep(0.3)
        time.sleep(0.3)

    def lift(hwnd):
        """Above all the others, without a change of who is in front."""
        for after in -1, -2:
            u32.SetWindowPos(hwnd, wt.HWND(after), 0, 0, 0, 0, 0x4013)          # NOSIZE | NOMOVE | NOACTIVATE | ASYNCWINDOWPOS

    started = []

    def run(*command):
        started.append(subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    def folder():
        run("explorer.exe", "C:\\Windows")
        for _ in range(80):
            time.sleep(0.1)
            if kind(u32.GetForegroundWindow()) == "CabinetWClass":
                break
        time.sleep(1)
        tap(WIN, 0x26)                                  # as large as the screen

    def picker():
        script = OUT / "picker.ps1"
        script.write_text(PICKER, encoding="utf-8")
        run("powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(script))
        for _ in range(200):
            time.sleep(0.1)
            if windows.front_program() == "pickerhost.exe":
                break
        time.sleep(1)

    def away():
        """All that a case has opened."""
        for _ in range(2):
            tap(ESC), time.sleep(0.2)
        while started:
            started.pop().kill()
        for name in "CabinetWClass", "#32770":
            for _ in range(6):
                if hwnd := u32.FindWindowW(name, None):
                    u32.PostMessageW(wt.HWND(hwnd), 0x10, 0, 0)
                    time.sleep(0.3)
        subprocess.run(["taskkill", "/f", "/im", "PickerHost.exe"], capture_output=True)
        time.sleep(0.3)

    cases = {
        "another program": lambda: None,
        "its menu": lambda: other and says(other, "menu"),
        "its file dialog": lambda: other and says(other, "dialog"),
        "a file picker": picker,
        "the desktop": lambda: tap(WIN, 0x44),
        "the desktop's menu": lambda: (tap(WIN, 0x44), time.sleep(1), tap(SHIFT, 0x79)),
        "a folder": folder,
        "a folder, alt": lambda: (folder(), time.sleep(1), tap(ALT)),
        "a folder's menu": lambda: (folder(), time.sleep(1), tap(SHIFT, 0x79)),
        "the taskbar": lambda: tap(WIN, 0x54),
        "the taskbar's menu": lambda: (tap(WIN, 0x54), time.sleep(0.6), tap(SHIFT, 0x79)),
        "near the clock": lambda: tap(WIN, 0x42),
        "hidden symbols": lambda: (tap(WIN, 0x42), time.sleep(0.6), tap(0x0D)),
        "the menu of win+x": lambda: tap(WIN, 0x58),
        "run": lambda: tap(WIN, 0x52),
        "emoji": lambda: tap(WIN, 0xBE),
        "clipboard": lambda: tap(WIN, 0x56),
        "snap": lambda: tap(WIN, 0x5A),
        "task view": lambda: tap(WIN, 0x09),
        "start menu": lambda: tap(WIN),
        "widgets": lambda: tap(WIN, 0x57),
    }
    if "flyouts" in sys.argv[1:]:                       # those at the edge of the screen
        cases = {
            "quick settings": lambda: tap(WIN, 0x41),
            "sound output": lambda: tap(WIN, 0x11, 0x56),
            "cast": lambda: tap(WIN, 0x4B),
            "project": lambda: tap(WIN, 0x50),
            "notifications": lambda: tap(WIN, 0x4E),
        }
    if "desktop" in sys.argv[1:]:                       # what gets a game back that lies below the desktop, without asking for the front
        def rise():
            u32.SetWindowPos(target, wt.HWND(-1), 0, 0, 0, 0, 0x4013)

        ways = {"topmost": rise, "win+d": lambda: tap(WIN, 0x44), "topmost and not": lambda: lift(target), "nothing": lambda: None}
        for name in "the desktop", "the desktop's menu", "a folder, alt", "another program":
            for first in "other", "game":
                for way, does in ways.items():
                    try:
                        away()
                        to(target)
                        if first == "other":
                            to(there)
                        cases[name]()
                        time.sleep(1.6)
                        look = lambda: [kind(over) if over else over for over in (windows._on_top(target, x, 12) for x in (200, 500, 800))]
                        before, over = who(), look()
                        does()
                        time.sleep(0.5)
                        after, now = who(), look()
                        free = [x for x, on in zip((200, 500, 800), now) if on is None]
                        if free:
                            windows.press(free[0], 12, 0.03)
                            time.sleep(0.5)
                        there_now = windows.front() == target
                        u32.SetWindowPos(target, wt.HWND(-2), 0, 0, 0, 0, 0x4013)
                        time.sleep(0.4)
                        print(f"{name:20} over the {first:5} {way:16} {'yes' if there_now else 'NO '} | {before} {over} -> {after} {now} -> {who()} {look()}", flush=True)
                    except Exception as e:
                        print(name, first, way, "went wrong:", type(e).__name__, e, flush=True)
        cases = {}
    for name, opens in cases.items():
        for first in ("other", "game"):
            try:
                away()
                to(target)
                if first == "other":
                    to(there)
                opens()
                time.sleep(1.6)
                before, at = who(), windows.title(target)
                over = [kind(over) if over else over for over in (windows._on_top(target, x, 12) for x in (200, 500, 800))]
                try:
                    from PIL import ImageGrab
                    ImageGrab.grab().save(OUT / f"{'low ' if low else ''}{name} {first}.png")
                except Exception as e:
                    print("  no picture:", e)
                hands, began, tries, quiet[0] = inputs.Hands(), time.monotonic(), [], refused
                iconic = bool(u32.IsIconic(wt.HWND(target)))
                hands.tells = lambda what, *at: tries.append(what)
                for n in range(5):                      # as the app does it: every 3 seconds, and from the second time on with more than that
                    try:
                        good = hands.focus(target)
                    except inputs.HandsOff:
                        good = None
                    if good:
                        break
                    time.sleep(3)
                right = who()
                line = (f"{name:20} over the {first:5} {'yes' if good else 'NO '} after {n + 1} tries {tries} {time.monotonic() - began:4.1f} s | iconic: {iconic} | before: {before} | "
                        f"free title: {'yes' if at else 'no'}, over it: {over} | then: {right}")
                if not good:
                    lift(target)
                    time.sleep(0.4)
                    up, at = who(), windows.title(target)
                    if at:
                        windows.press(*at, 0.03)
                        time.sleep(0.5)
                    line += f" | LIFTED: {up}, free title: {'yes' if at else 'no'}, clicked: {'yes' if windows.front() == target else 'NO'} {who()}"
                if refused:                             # the same once more, only made small and large again
                    away()
                    to(target)
                    if first == "other":
                        to(there)
                    opens()
                    time.sleep(1.6)
                    quiet[0], was = True, windows.front() == target
                    if not was:
                        u32.ShowWindow(wt.HWND(target), 6)
                        time.sleep(0.4)
                        u32.ShowWindow(wt.HWND(target), 9)
                        time.sleep(0.8)
                    over = [kind(over) if over else over for over in (windows._on_top(target, x, 12) for x in (200, 500, 800))]
                    line += f" | SMALL AND BACK: {'was there' if was else 'yes' if windows.front() == target else 'NO'} {who()} over it: {over}"
                print(line, flush=True)
            except Exception as e:
                print(name, first, "went wrong:", type(e).__name__, e, flush=True)
    away()
    game.kill(), other and other.kill()


if __name__ == "__main__":
    main("low" in sys.argv[1:], "refused" in sys.argv[1:])
