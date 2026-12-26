"""Runs the whole app on a real Mac against a stand-in for Roblox.

  python tools/mac_check.py             from source
  python tools/mac_check.py full        the same with the game in full screen
  python tools/mac_check.py <an .app>   the app that tools/build.py made

Builds a small app that says it is Roblox (mac_standin.swift), opens the real FNTD Looter 2 window, puts another app in
front (from source it also minimizes the game), presses F1 and waits for two units to be placed and upgraded to level 4.
Writes what happened to mac-check/.
Needs Xcode's command line tools, and the same permissions as the app."""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "mac-check"
MONEY = (889856, 771177, 755847, 607258, 536605, 416248, 364505, 290057, 250190)      # one drop per thing bought
SECONDS = 90
ACCOUNT = "Kiki_77"


def pictures(folder):
    """A real match frame, once per amount of money, with that amount cut from other real frames."""
    folder.mkdir(parents=True)
    frame = cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg"))
    for i, money in enumerate(MONEY):
        crop = cv2.imread(str(next((ROOT / "tests" / "money").glob(f"{money}_*.png"))))
        shot = frame.copy()
        shot[140:140 + crop.shape[0], 510:510 + crop.shape[1]] = crop
        cv2.imwrite(str(folder / f"{i}.png"), shot)


def build(folder):
    """Roblox.app, with Roblox's own id."""
    program = folder / "Roblox.app" / "Contents" / "MacOS" / "RobloxPlayer"
    program.parent.mkdir(parents=True)
    (program.parent.parent / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": "com.roblox.RobloxPlayer", "CFBundleExecutable": "RobloxPlayer", "CFBundleName": "Roblox",
        "CFBundlePackageType": "APPL", "NSHighResolutionCapable": True}))
    subprocess.run(["swiftc", str(ROOT / "tools" / "mac_standin.swift"), "-o", str(program)], check=True)
    return folder / "Roblox.app"


def start_game(out, logs, full=False):
    """Opens the stand-in, with a log file like the one Roblox writes. Returns the file where it notes what it gets."""
    shutil.rmtree(out, ignore_errors=True)
    pictures(out / "pictures")
    logs.mkdir(parents=True)
    journal = out / "game.txt"
    subprocess.run(["open", "-n", str(build(out)), "--args", str(out / "pictures"), str(journal)] + (["full"] if full else []),
                   check=True)
    (logs / time.strftime("0.7.1_%Y%m%dT%H%M%SZ_Player_1A2B3_last.log", time.gmtime())).write_text(
        f'"UserName"%3a"{ACCOUNT}"%2c"DisplayName"')
    for _ in range(60):
        if journal.exists() and "open" in journal.read_text():
            break
        time.sleep(0.5)
    return journal


def press(code):
    import Quartz as Q
    for down in (True, False):
        Q.CGEventPost(Q.kCGHIDEventTap, Q.CGEventCreateKeyboardEvent(None, code, down))


def minimize(mac, pid):
    """Puts the game in the Dock, like its yellow button does."""
    for one in mac.AXUIElementCopyAttributeValue(mac.AXUIElementCreateApplication(pid), mac.kAXWindowsAttribute, None)[1]:
        mac.AXUIElementSetAttributeValue(one, mac.kAXMinimizedAttribute, True)


def played(journal, checks):
    """What the game got."""
    got = journal.read_text().splitlines()
    keys = {tuple(line.split()[1:]) for line in got if line.startswith("key")}
    checks["presses only 1, E, Q and the arrows for the camera, with nothing held"] = bool(keys) and keys <= {
        (key, "0") for key in ("18", "14", "12", "123", "124")}     # it turns when nothing fits where it looks
    checks["never clicks on red"] = "placed" in got and "clicked on red" not in got
    return got


def report(out, checks, *parts):
    text = "\n".join([f"{'ok  ' if ok else 'FAIL'} {name}" for name, ok in checks.items()] + ["", *parts])
    (out / "result.txt").write_text(text, encoding="utf-8")
    print(text)
    subprocess.run(["pkill", "-f", str(out / "Roblox.app")])


def built(bundle):
    """The app as people get it. What it does shows in what the game gets and in its settings file."""
    from looter import mac
    out, checks = OUT / "app", {}
    journal = start_game(out, out / "home" / "Library" / "Logs" / "Roblox")
    program, home = bundle / "Contents" / "MacOS" / bundle.stem, out / "home" / "Library" / "Application Support" / bundle.stem
    around = {**os.environ, "HOME": str(out / "home")}           # leaves the settings of the real app alone
    subprocess.run([str(program), "--selftest"], env=around)
    told = (home / "selftest.txt").read_text(encoding="utf-8") if (home / "selftest.txt").exists() else "(nothing)"
    checks["self test reads the money"] = f"match money {MONEY[0]}" in told
    home.mkdir(parents=True, exist_ok=True)
    (home / "settings.json").write_text('{"slots": ["1"]}')
    app = subprocess.Popen([str(program)], env=around)
    time.sleep(12)
    subprocess.run(["open", "-a", "Calculator"])
    time.sleep(4)
    press(mac.F_KEYS["f1"])
    until = time.monotonic() + SECONDS
    while journal.read_text().count("upgraded") < 6 and time.monotonic() < until:
        time.sleep(0.5)
    time.sleep(1.5)
    subprocess.run(["screencapture", "-x", str(out / "screen.png")])
    press(mac.F_KEYS["f6"])
    time.sleep(1.5)
    got = played(journal, checks)
    saved = json.loads((home / "settings.json").read_text(encoding="utf-8"))
    checks["F1 starts it and it places two units"] = got.count("placed") == 2
    checks["upgrades both to level 4"] = got.count("upgraded") == 6
    checks["F6 marks a spot"] = [len(m["spots"]) for m in saved.get("maps", [])] == [1]
    checks["knows whose window it is"] = ACCOUNT in saved.get("accounts", {})
    checks["still runs"] = app.poll() is None
    app.terminate()
    app.wait(30)
    for _ in range(3):                                           # and what somebody sees who opens it the first time
        if subprocess.run(["open", str(bundle)]).returncode == 0:
            break
        time.sleep(3)                                            # macOS can think for a moment that the one before still runs
    time.sleep(8)
    subprocess.run(["screencapture", "-x", str(out / "first_start.png")])
    checks["opens with a double click"] = subprocess.run(["pgrep", "-f", str(program)], capture_output=True).returncode == 0
    subprocess.run(["pkill", "-f", str(program)])
    report(out, checks, "--- the self test", told, "", "--- the game", *got)
    return len(checks) == 9 and all(checks.values())


def main(full):
    from AppKit import NSApplication, NSWorkspace
    from looter import config, inputs, mac
    from looter.vision import MoneyReader
    out, money, checks, notes = OUT / ("full" if full else "window"), MoneyReader(), {}, []
    mac.LOGS = out / "logs"
    game_log = start_game(out, mac.LOGS, full)
    checks["finds the window"] = len(mac.roblox_windows()) == 1

    subprocess.run([sys.executable, str(ROOT / "app.py"), "--selftest"])
    for made in ROOT.glob("selftest*"):
        made.replace(out / made.name)
    told = (out / "selftest.txt").read_text(encoding="utf-8") if (out / "selftest.txt").exists() else "(nothing)"
    checks["self test reads the money"] = f"match money {MONEY[0]}" in told
    notes += ["--- the self test", told, ""]

    config.FILE = out / "settings.json"
    config.save({"slots": ["1"]})
    import app
    window = app.App()

    def bot():
        return next(iter(window.runner.bots.values()), None)

    def look():
        """Both ways of taking the picture, from a second thread like the app does it."""
        win = bot() and bot().win
        if not win:
            return
        notes.append(f"game at {win.client_rect()}, whole window {win.frame()}")
        newer = mac.SCScreenshotManager
        for name, way in (("macOS 14 and newer", newer), ("older macOS", None)):
            mac.SCScreenshotManager = way
            began = time.monotonic()
            shots = [mac.grab(win) for _ in range(10)]
            notes.append(f"{name}: {(time.monotonic() - began) * 100:.0f} ms a picture")
            checks[f"reads the money ({name})"] = all(s is not None and money.read(s) == MONEY[0] for s in shots)
            if shots[-1] is not None:
                cv2.imwrite(str(out / f"seen_{'new' if way else 'old'}.png"), shots[-1])
        mac.SCScreenshotManager = newer

    def cover():
        subprocess.run(["open", "-a", "Calculator"])        # something else in front, like in real life
        if not full and bot():
            minimize(mac, bot().win.pid)
        window.after(3000, newer)

    def in_front():
        return NSWorkspace.sharedWorkspace().frontmostApplication().localizedName()

    def newer():
        window.updates.by_hand = "9.9.9"
        window.after(2500, look_at_it, in_front())

    def look_at_it(before):
        notes.append(f"in front: {before} before there was a newer version, {in_front()} after")
        checks["leaves the app in front there when there is a newer version"] = window.news is None and before == in_front()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        window.after(2500, leave)

    def leave():
        notes.append(f"in front: {in_front()} when somebody looks at the app again")
        checks["says that there is one when you look at it"] = window.news is not None and bool(window.news.winfo_viewable())
        subprocess.run(["screencapture", "-x", str(out / "newer.png")])
        subprocess.run(["open", "-a", "Calculator"])
        window.after(2500, begin)

    def begin():
        checks["another app is in front"] = mac.front() == 0
        press(mac.F_KEYS["f1"])
        window.after(500, wait, time.monotonic() + SECONDS)

    def wait(until):
        b = bot()
        placed, upgraded = (b.stats["placed"], b.stats["upgrades"]) if b else (0, 0)
        if (placed, upgraded) != (2, 6) and time.monotonic() < until:
            window.after(500, wait, until)
            return
        checks["knows whose window it is"] = b is not None and b.name == ACCOUNT
        checks["F1 starts it"] = window.runner.running
        checks["says nothing about newer versions while it plays"] = window.news is None
        checks["places two units"] = placed == 2
        checks["upgrades both to level 4"] = upgraded == 6
        subprocess.run(["screencapture", "-x", str(out / "screen.png")])
        press(mac.F_KEYS["f6"])
        window.after(1500, finish)

    def finish():
        said, got = window.log_box.get("1.0", "end").strip(), played(game_log, checks)
        checks["F6 marks a spot"] = "marked spot 1" in said
        window.runner.stop_flag = True                      # or the app is the one that notices it
        window.runner.join(5)                               # on a busy computer its last look can take a while
        time.sleep(0.2)
        mac.clicked()
        mac.button(True), mac.button(False)
        until = time.monotonic() + 3                        # a busy computer can be late to tell about it
        while not (noticed := mac.clicked()) and time.monotonic() < until:
            time.sleep(0.02)
        time.sleep(0.3)
        checks["notices a click, once"] = noticed and not mac.clicked()
        hands, taken = inputs.Hands(), []
        hands.click()
        for _ in range(60):
            taken.append(mac.clicked() and not hands.has_clicked())
            time.sleep(0.02)
        checks["takes no click of its own for yours"] = not any(taken)
        if not full:
            checks["takes the game out of the Dock"] = "opened the minimized window again" in said
        report(out, checks, *notes, "", "--- the app", said, "", "--- the game", *got)
        window._close()

    window.after(4000, lambda: threading.Thread(target=look).start())
    window.after(12000, cover)
    window.mainloop()
    return len(checks) == (17 if full else 18) and all(checks.values())


if __name__ == "__main__":
    what = "".join(sys.argv[1:2])
    sys.exit(0 if (built(Path(what).resolve()) if what.endswith(".app") else main(what == "full")) else 1)
