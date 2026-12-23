"""Does with the published Windows files what somebody does who just got them, against a stand-in for Roblox.

  python tools/windows_check.py <folder with FNTD-Looter-2.exe and FNTD-Looter-2-Setup.exe>

Opens a Roblox, then the exe, then a second Roblox in full screen. Picks a night there by hand, presses F1 and lets it
play both accounts: a night, Play Again, and an Endless run that ends by selling everything. Then it installs the app,
opens it and removes it again. What happened goes to windows-check/.
It takes the mouse and says it is Roblox, so it only runs on GitHub's computers."""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import psutil
from PIL import ImageGrab

from mac_check import MONEY

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "windows-check"
NAME = "FNTD Looter 2"
SETTINGS = Path(os.environ.get("LOCALAPPDATA", "")) / NAME / "settings.json"
CSC = Path(os.environ.get("windir", "")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
F1, F6, CLOSE = 0x70, 0x75, 0x10
NIGHT = ((0.44, 0.35), (0.50, 0.45), (0.62, 0.50), (0.50, 0.62))      # the game, a night, its difficulty, Play
u32 = ctypes.windll.user32
checks = {}


def pictures(folder):
    """The game's screens, from saved pictures. The amounts of money are cut from other real ones."""
    screens, frames = ROOT / "tests" / "screens", ROOT / "tests" / "frames"
    folder.mkdir(parents=True)
    card = cv2.imread(str(frames / "match_17609d4.png"))[174:216, 850:930]
    cv2.imwrite(str(folder / "card.png"), card)
    for name, path in (("choose", screens / "choose_1.jpg"), ("votes", screens / "votes_1.jpg"), ("end", screens / "end_lost_1.jpg"),
                       ("slow", screens / "match_night_1x.jpg"), ("popup", screens / "match_popup_over_end.jpg"),
                       ("late", frames / "match_e10b9e.png")):
        cv2.imwrite(str(folder / f"{name}.png"), cv2.imread(str(path)))
    page = cv2.imread(str(screens / "choose_1.jpg"))
    page[165:320, 400:880] = 0                       # the pages after the first one, without its title
    cv2.imwrite(str(folder / "page.png"), page)
    for name, path, times in (("match", screens / "match_night_15x.jpg", 9), ("early", frames / "match_21d051a.png", 3)):
        for i, money in enumerate(MONEY[:times]):
            shot, amount = cv2.imread(str(path)), cv2.imread(str(next((ROOT / "tests" / "money").glob(f"{money}_*.png"))))
            shot[140:140 + amount.shape[0], 510:510 + amount.shape[1]] = amount
            cv2.imwrite(str(folder / f"{name}{i}.png"), shot)


class Roblox:
    def __init__(self, account, x, y, w, h):
        self.journal = OUT / f"{account}.txt"
        self.process = subprocess.Popen([str(OUT / "RobloxPlayerBeta.exe"), str(OUT / "pictures"), str(self.journal), account,
                                         str(x), str(y), str(w), str(h)])

    def got(self):
        """What it noted, without the times."""
        return [line.split("\t")[1] for line in self.journal.read_text().splitlines()] if self.journal.exists() else []

    def count(self, line):
        return self.got().count(line)

    def runs(self):
        return self.process.poll() is None


def wait(until, seconds):
    end = time.monotonic() + seconds
    while not until():
        if time.monotonic() > end:
            return False
        time.sleep(0.25)
    return True


def press(key):
    for up in (0, 2):
        u32.keybd_event(key, u32.MapVirtualKeyW(key, 0), up, 0)
        time.sleep(0.05)
    time.sleep(0.7)


def click(x, y):
    """The person clicks, x and y as fractions of the screen."""
    u32.SetCursorPos(int(x * u32.GetSystemMetrics(0)), int(y * u32.GetSystemMetrics(1)))
    time.sleep(0.4)
    for what in (2, 4):                              # left button down, up
        u32.mouse_event(what, 0, 0, 0, 0)
        time.sleep(0.08)
    time.sleep(0.8)


def busy(app):
    """Seconds of processor time the app has used."""
    return sum(sum(p.cpu_times()[:2]) for p in [app, *app.children(recursive=True)])


def shot(name):
    ImageGrab.grab().save(OUT / f"{name}.jpg", quality=88)


def window():
    return u32.FindWindowW(None, NAME)


def close(app):
    u32.PostMessageW(window(), CLOSE, 0, 0)
    try:
        return app.wait(20) == 0
    except subprocess.TimeoutExpired:
        app.kill()
        return False


def play(exe):
    one = Roblox("Kiki_77", 20, 10, 960, 540)
    checks["the stand-in opens"] = wait(lambda: one.count("screen choose"), 30)
    clash = Roblox("Mo_12", 60, 60, 960, 540)
    checks["without the app, a second Roblox closes"] = wait(lambda: not clash.runs(), 20) and one.runs()
    clash.journal.unlink()

    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text('{"all_windows": true, "endless_end": 95}')              # two things you can click in the sidebar
    began = time.monotonic()
    app = subprocess.Popen([str(exe)])
    checks["the exe opens"] = wait(window, 60)
    if not checks["the exe opens"]:
        shot("0 it does not open")
        return
    print(f"the window is there after {time.monotonic() - began:.1f} s")
    time.sleep(8)
    two = Roblox("Mo_12", 0, 0, 0, 0)
    checks["with the app, a second Roblox stays open"] = wait(lambda: two.count("screen choose"), 30) and one.runs()
    time.sleep(8)

    both, program = (one, two), psutil.Process(app.pid)
    shot("1 pick a night")
    for x, y in NIGHT:                                # the full screen one is in front
        click(x, y)
    checks["the night picked by hand starts"] = wait(lambda: two.count("screen slow"), 15)
    began, used = time.monotonic(), busy(program)
    press(F1)
    for name, until, seconds in (("2 night", lambda: any(r.count("upgraded") >= 3 for r in both), 90),
                                 ("3 endless", lambda: any(r.count("sold") for r in both), 150),
                                 ("4 again", lambda: all(r.count("screen slow") >= 2 for r in both), 90)):
        there = wait(until, seconds)
        shot(name)
        if not there:                                 # it is stuck, so nothing after that will happen either
            break
    played = time.monotonic() - began
    print(f"played for {played:.0f} s and used {100 * (busy(program) - used) / played:.0f}% of one processor core")
    inputs = lambda: [[line for line in r.got() if line.startswith(("key", "click"))] for r in both]
    press(F1)
    before = inputs()
    time.sleep(6)
    checks["F1 stops it at once"] = inputs() == before
    wait(lambda: two.got()[-1] in ("screen slow", "screen match"), 10)
    u32.SetCursorPos(u32.GetSystemMetrics(0) * 3 // 4, u32.GetSystemMetrics(1) // 2)
    time.sleep(3)
    press(F6)

    for r, who in zip(both, ("window", "full screen")):
        got = r.got()
        keys = {line for line in got if line.startswith("key")}
        until = lambda screen: got[:got.index(screen)] if screen in got else got
        night, endless = until("screen early"), got[len(until("screen early")):]
        checks[f"{who}: picks the same night and difficulty by itself"] = got.count("screen votes") >= 2
        checks[f"{who}: sets 1.5x speed"] = "screen match" in got
        checks[f"{who}: places two units"] = night.count("placed") == 2
        checks[f"{who}: upgrades both to level 4"] = night.count("upgraded") == 6
        checks[f"{who}: closes the pop-up and plays again"] = got.count("screen end") >= 1 and got.count("screen choose") >= 2
        checks[f"{who}: Endless, sells both units at the wave"] = endless.count("placed") == 2 and endless.count("sold") == 2
        checks[f"{who}: starts the next night"] = got.count("screen slow") >= 2
        checks[f"{who}: never clicks on red"] = "placed" in got and "clicked on red" not in got
        checks[f"{who}: presses only 1 to 5, E and Q, nothing held"] = bool(keys) and keys <= {
            f"key {k} 0" for k in (2, 3, 4, 5, 6, 0x10, 0x12, 0x3B, 0x40)}              # and what was pressed here: F1, F6
    saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
    checks["remembers the four clicks"] = len(saved["vote_steps"]) == 4 and all(
        abs(a - b) < 0.002 for got, right in zip(saved["vote_steps"], NIGHT) for a, b in zip(got, right))
    checks["F6 marks a spot"] = [len(m["spots"]) for m in saved["maps"]] == [1]
    checks["lets the game go first"] = [p.nice() for p in program.children()] == [psutil.BELOW_NORMAL_PRIORITY_CLASS]
    checks["knows both accounts by name"] = {"Kiki_77", "Mo_12"} <= set(saved["accounts"])
    checks["still runs, and closes by itself"] = app.poll() is None and close(app)
    checks["leaves Roblox open"] = one.runs() and two.runs()
    for r in both:
        r.process.kill()


def install(setup):
    programs, menu = Path(os.environ["LOCALAPPDATA"]) / "Programs" / NAME, Path(os.environ["APPDATA"])
    menu = menu / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"
    subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER"], timeout=180)
    exe = programs / f"{NAME}.exe"
    checks["installs, with a Start menu entry"] = exe.exists() and menu.exists()
    if not exe.exists():
        return
    app = subprocess.Popen([str(exe)])
    checks["the installed app opens"] = wait(window, 60)
    time.sleep(4)
    shot("5 installed")
    checks["the installed app closes"] = close(app)
    subprocess.run([str(programs / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=120)
    checks["uninstalls"] = wait(lambda: not exe.exists() and not menu.exists(), 30)


def main(folder):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This takes the mouse and says it is Roblox: it only runs on GitHub's computers.")
    pictures(OUT / "pictures")
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
                    f"/out:{OUT / 'RobloxPlayerBeta.exe'}", str(ROOT / "tools" / "windows_standin.cs")], check=True)
    print("screen", u32.GetSystemMetrics(0), "x", u32.GetSystemMetrics(1), "| Windows", sys.getwindowsversion().build)
    try:
        play(folder / "FNTD-Looter-2.exe")
        install(folder / "FNTD-Looter-2-Setup.exe")
    finally:
        text = "\n".join(f"{'ok  ' if ok else 'FAIL'} {name}" for name, ok in checks.items())
        (OUT / "result.txt").write_text(text, encoding="utf-8")
        print(text)
        for journal in OUT.glob("*_*.txt"):
            print(f"--- {journal.stem}", journal.read_text(), sep="\n")
    return len(checks) == 34 and all(checks.values())


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1]).resolve()) else 1)
