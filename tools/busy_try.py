"""How long the app's window and its looks wait when the processor is busy. Only a try, and only for GitHub's computers.

  python tools/busy_try.py <below | normal | window> <how many programs that use all they get>"""
import ctypes
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
SECONDS, NAMES = 100, ("Kiki_77", "Mo_12", "Lu_345", "Bo_6789")
u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
k32.GetCurrentProcess.restype = k32.GetCurrentThread.restype = ctypes.c_void_p
k32.GetPriorityClass.argtypes = [ctypes.c_void_p]
k32.SetPriorityClass.argtypes, k32.SetThreadPriority.argtypes = (ctypes.c_void_p, ctypes.c_uint), (ctypes.c_void_p, ctypes.c_int)


def app(kind):
    import cv2

    import app as program
    from looter import bot
    looks, real = {}, bot.Bot.observe

    def look(self, *args, **more):
        began, used = time.monotonic(), time.thread_time()
        try:
            return real(self, *args, **more)
        finally:
            looks.setdefault(self.name, []).append((began, time.monotonic() - began, time.thread_time() - used))
    bot.Bot.observe = look
    k32.SetPriorityClass(k32.GetCurrentProcess(), 0x20)                    # what it is when somebody opens it
    program.start() if kind != "normal" else cv2.setNumThreads(1)
    print("  the app has priority", hex(k32.GetPriorityClass(k32.GetCurrentProcess())), flush=True)
    if kind == "window":
        k32.SetThreadPriority(k32.GetCurrentThread(), 2)
    window, ticks = program.App(), []
    real_refresh = window.refresh
    window.refresh = lambda: (ticks.append(time.monotonic()), real_refresh())

    def done():
        since = time.monotonic() - SECONDS
        for name, all_of in looks.items():
            some = [x for x in all_of if x[0] > since]
            if len(some) > 1:
                gaps = [b[0] - a[0] for a, b in zip(some, some[1:])]
                print(f"  {name}: {len(some)} looks, one takes {statistics.median(x[1] for x in some):.2f} s and uses "
                      f"{statistics.median(x[2] for x in some):.2f} s, longest gap {max(gaps):.1f} s", flush=True)
        t = [x for x in ticks if x > since]
        print(f"  the window was brought up to date {len(t)} times, longest gap {max(b - a for a, b in zip(t, t[1:])):.1f} s", flush=True)
        print("  " + "\n  ".join(window.log_box.get("1.0", "end").splitlines()[-14:]), flush=True)
        os._exit(0)

    def commands():
        for line in sys.stdin:
            if line.strip() == "start":
                window.after(0, window.runner.toggle)
            if line.strip() == "done":
                window.after(0, done)
    threading.Thread(target=commands, daemon=True).start()
    window.mainloop()


def main(kind, hogs):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("only on GitHub's computers")
    import windows_check as check
    check.OUT.mkdir()
    subprocess.run([str(check.CSC), "/nologo", "/target:winexe", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
                    f"/out:{check.OUT / 'RobloxPlayerBeta.exe'}", str(ROOT / "tools" / "windows_standin.cs")], check=True)
    check.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    check.SETTINGS.write_text(json.dumps({"all_windows": True, "updates": False, "reports": False, "accounts": {
        name: {"plays": True, "own": True, "night": check.CHOSEN} for name in NAMES}}))
    program = subprocess.Popen([sys.executable, __file__, "app", kind], stdin=subprocess.PIPE, text=True)
    assert check.wait(check.window, 60)
    time.sleep(6)
    games = []
    for i, name in enumerate(NAMES):
        games.append(check.Roblox(name, 20 + 60 * i, 10 + 30 * i, check.SMALL, chosen=check.CHOSEN))
        check.wait(lambda: games[-1].count("screen choose0") or games[-1].count("screen choose"), 20)
        time.sleep(3)
    print(kind, "with", hogs, "busy programs,", os.cpu_count(), "processors,", sum(g.runs() for g in games), "games open, this has priority",
          hex(k32.GetPriorityClass(k32.GetCurrentProcess())), flush=True)
    busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"], creationflags=0x20) for _ in range(hogs)]
    k32.SetPriorityClass(k32.GetCurrentProcess(), 0x80)                    # so this one isn't late itself
    time.sleep(5)
    program.stdin.write("start\n"), program.stdin.flush()
    hwnd, answers, hung, end = check.window(), [], 0, time.monotonic() + SECONDS
    while time.monotonic() < end:
        began = time.monotonic()
        u32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0, 30000, ctypes.byref(ctypes.c_size_t()))
        answers.append(time.monotonic() - began)
        hung += bool(u32.IsHungAppWindow(hwnd))
        time.sleep(0.05)
    answers.sort()
    print(f"  the window answers after {answers[len(answers) // 2]:.2f} s, at worst {answers[-1]:.1f} s; more than 1 s: "
          f"{sum(a for a in answers if a > 1) / SECONDS:.0%} of the time; not responding at {hung} of {len(answers)}", flush=True)
    program.stdin.write("done\n"), program.stdin.flush()
    try:
        program.wait(60)
    finally:
        for p in busy + [g.process for g in games]:
            p.kill()


if __name__ == "__main__":
    app(sys.argv[2]) if sys.argv[1] == "app" else main(sys.argv[1], int(sys.argv[2]))
