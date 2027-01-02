"""Does with the published Windows files what somebody does who just got them, against a stand-in for Roblox.

  python tools/windows_check.py <folder with FNTD-Looter-2-Setup.exe, and in last/ the files of the version before> [swapped]

In that folder, last/ has the same two of the last public version. swapped: the mouse is set up for somebody left-handed, so its
right button is the main one.

Opens a Roblox in a window of its usual size, then the exe, then a second Roblox in full screen. Picks a night there by
hand, while for the first one the night is chosen in the app. Then it presses F1 and lets it play both accounts: a night,
Play Again, an Endless run that ends by selling everything, a lost connection, and the next night.
Then this version comes out for somebody who has the last one: that has to get it by itself, and to be this one the next time it
is opened. After it comes a version that doesn't run, which this one has to leave alone and report, and one that does: that goes
in at the next opening, and another one at a press on Update now. Then the same with the installed app, which is removed again in
the end. Somebody opens it once more while an update goes in, and one update stops halfway. What happened goes to windows-check/.
It takes the mouse, says it is Roblox and says it is GitHub, so it only runs on GitHub's computers."""
import ctypes
import hashlib
import http.server
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

import cv2
import psutil
from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import night_page  # noqa: E402
import shapes  # noqa: E402
from looter import __version__  # noqa: E402
from looter.reports import ADDRESS  # noqa: E402
from looter.updates import OLD, REPO, SETUP, SINGLE  # noqa: E402
from looter.vision import roblox_box  # noqa: E402
from mac_check import MONEY  # noqa: E402

OUT = ROOT / "windows-check"
NAME = "FNTD Looter 2"
SETTINGS = Path(os.environ.get("LOCALAPPDATA", "")) / NAME / "settings.json"
PROGRAMS = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / NAME       # where the setup puts it
QUIET = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER"]
CSC = Path(os.environ.get("windir", "")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
F1, F6, W, CLOSE = 0x70, 0x75, 0x57, 0x10
SMALL = (816, 638)                                       # Roblox's window when nobody has changed it
NEWER, BROKEN = "9.9.9", "9.9.8"
TAKES_REPORTS = ADDRESS.split("/")[2]
HOSTS = Path(os.environ.get("windir", "")) / "System32" / "drivers" / "etc" / "hosts"
CHOSEN = {"game": 2, "night": 4, "level": "Nightmare"}   # the night that one account has chosen in the app
NIGHT = ((0.465, 0.42), (0.50, 0.45), (0.62, 0.50), (0.50, 0.62))     # the game, a night, its difficulty, Play
u32 = ctypes.windll.user32
checks = {}


def again(won):
    """Where the middle of Play Again is, as a part of the width. After a won night the end screen here is the one of today, after a lost one that of the
    first hours of January 2, 2027, which older servers still have."""
    return shapes.ENDS[shapes.layout_of(won, morning=not won)]["again"]


def pictures(folder, w, h, won, chosen):
    """The game's screens as they are in a window of that size, from saved pictures. The amounts of money are cut from other
    real ones. chosen: the night that will be picked, None for the one that the person here picks by hand."""
    screens, frames = ROOT / "tests" / "screens", ROOT / "tests" / "frames"
    folder.mkdir(parents=True)

    def save(name, picture):
        cv2.imwrite(str(folder / f"{name}.png"), picture)

    def match(name, path, amount=None):
        shot = cv2.imread(str(path))
        if amount is not None:
            shot[140:140 + amount.shape[0], 510:510 + amount.shape[1]] = amount
        save(name, shapes.match(shot, w, h, (slice(72, 100), slice(500, 780)), (slice(140, 190), slice(510, 770))))
    end, middle = shapes.ended(w, h, won=won, morning=not won), again(won)
    places = {"again": (middle - 0.05, 0.815, middle + 0.05, 0.865)}
    save("end", end), save("popup", shapes.popup(end)), save("card", cv2.imread(str(frames / "match_17609d4.png"))[174:216, 850:930])
    save("price", cv2.imread(str(ROOT / "tests" / "unit_cards" / "1200.png")))
    if chosen:
        page = night_page.Night(size=(w, h))
        for i, name in enumerate((("game", chosen["game"]), "back", ("night", chosen["night"]), "vote")):
            save(f"choose{i}", page.image())         # back from Easy is Nightmare
            left, top, right, bottom = page.places[name]
            places[f"pick{i}"] = left / w, top / h, right / w, bottom / h
            page.click((left + right) / 2, (top + bottom) / 2)
            page.now += 5
        assert page.voted == chosen
        save("votes", shapes.votes(w, h, src=night_page.votes(**chosen)))
    else:
        page = cv2.imread(str(screens / "choose_1.jpg"))
        page[165:320, 400:880] = 0                   # the pages after the first one, without its title
        for i, (x, y) in enumerate(NIGHT):
            save(f"choose{i}", cv2.resize(page, (w, h)) if i else shapes.choose(w, h))
            places[f"pick{i}"] = x - 0.03, y - 0.03, x + 0.03, y + 0.03
        save("votes", shapes.votes(w, h))
    error = shapes.error(cv2.resize(cv2.imread(str(screens / "lobby_1.jpg")), (w, h)), 277)
    save("error", error)
    button = roblox_box(error)[1]
    places["reconnect"] = button.x / w, button.y / h, (button.x + button.w) / w, (button.y + button.h) / h
    (folder / "clicks.txt").write_text("\n".join(f"{name} {' '.join(f'{v:.4f}' for v in at)}" for name, at in places.items()))
    match("slow", screens / "match_night_1x.jpg"), match("late", frames / "match_e10b9e.png")
    for name, path, times in (("match", screens / "match_night_15x.jpg", 9), ("early", frames / "match_21d051a.png", 3)):
        for i, money in enumerate(MONEY[:times]):
            match(f"{name}{i}", path, cv2.imread(str(next((ROOT / "tests" / "money").glob(f"{money}_*.png")))))


class Roblox:
    def __init__(self, account, x=0, y=0, size=None, won=False, chosen=None):
        """Without a size it takes the whole screen."""
        w, h = size or (u32.GetSystemMetrics(0), u32.GetSystemMetrics(1))
        folder, self.journal = OUT / "pictures" / f"{w}x{h}", OUT / f"{account}.txt"
        if not folder.exists():
            pictures(folder, w, h, won, chosen)
        self.process = subprocess.Popen([str(OUT / "RobloxPlayerBeta.exe"), str(folder), str(self.journal), account,
                                         *map(str, (x, y, *(size or (0, 0))))])

    def got(self):
        """What it noted, without the times."""
        return [line.split("\t")[1] for line in self.journal.read_text().splitlines()] if self.journal.exists() else []

    def count(self, line):
        return self.got().count(line)

    def plays(self):
        """Whether it shows a match now."""
        return [line for line in self.got() if line.startswith("screen ")][-1:] in ([f"screen {name}"] for name in ("slow", "match", "early", "late"))

    def runs(self):
        return self.process.poll() is None


def wait(until, seconds):
    end = time.monotonic() + seconds
    while not until():
        if time.monotonic() > end:
            return False
        time.sleep(0.25)
    return True


def press(key, seconds=0.05, held=()):
    """held: a key that the person holds down meanwhile."""
    for one, up in [(k, 0) for k in held] + [(key, 0), (key, 2)] + [(k, 2) for k in held]:
        u32.keybd_event(one, u32.MapVirtualKeyW(one, 0), up, 0)
        time.sleep(seconds)
    time.sleep(0.7)


def click(x, y):
    """The person clicks, x and y as fractions of the screen."""
    u32.SetCursorPos(int(x * u32.GetSystemMetrics(0)), int(y * u32.GetSystemMetrics(1)))
    time.sleep(0.4)
    for what in (8, 16) if u32.GetSystemMetrics(23) else (2, 4):         # the main button, down and up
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


def close():
    u32.PostMessageW(window(), CLOSE, 0, 0)
    return wait(lambda: not window(), 20)


def mark(exe, original):
    """Makes the installed exe another file, so that one can tell whether it was replaced. The app whose window has just closed, or
    a virus scanner, can still hold it for a moment: on one of GitHub's PCs the check ended right here with "Permission denied"."""
    def written():
        try:
            exe.write_bytes(original + bytes(16))
        except PermissionError:
            return False
        return True
    if not wait(written, 30):
        raise PermissionError(f"{exe.name} is still held half a minute after the app closed")


def kind_in_front():
    kind = ctypes.create_unicode_buffer(60)
    u32.GetClassNameW(u32.GetForegroundWindow(), kind, 60)
    return kind.value


def play(exe):
    """Two accounts play for some minutes, against two stand-ins for Roblox."""
    one = Roblox("Kiki_77", 20, 10, SMALL, won=True, chosen=CHOSEN)
    checks["the stand-in opens"] = wait(lambda: one.count("screen choose"), 30)
    clash = Roblox("Mo_12", 60, 60, SMALL)
    checks["without the app, a second Roblox closes"] = wait(lambda: not clash.runs(), 20) and one.runs()
    clash.journal.unlink()

    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps({"all_windows": True, "endless_end": 95,      # things you can click in the sidebar
                                    "accounts": {"Kiki_77": {"plays": True, "own": True, "night": CHOSEN}}}))
    began = time.monotonic()
    app = subprocess.Popen([str(exe)])
    checks["the exe opens"] = wait(window, 60)
    if not checks["the exe opens"]:
        shot("0 it does not open")
        return
    print(f"the window is there after {time.monotonic() - began:.1f} s")
    time.sleep(8)
    two = Roblox("Mo_12")
    checks["with the app, a second Roblox stays open"] = wait(lambda: two.count("screen choose"), 30) and one.runs()
    time.sleep(8)

    both, program = (one, two), psutil.Process(app.pid)
    shot("1 pick a night")
    for x, y in NIGHT:                                # the full screen one is in front
        click(x, y)
    checks["the night picked by hand starts"] = wait(lambda: two.count("screen slow"), 15)
    began, used = time.monotonic(), busy(program)
    press(F1, seconds=0)                              # as quick as can be
    wait(lambda: any(r.count("placed") for r in both), 60)
    for up in 0, 2:                                   # the key with the Windows sign: nothing gets past the start menu until somebody clicks elsewhere
        u32.keybd_event(0x5B, 0x5B, up, 0)
    checks["the start menu is open in the middle of the night"] = wait(lambda: kind_in_front() == "Windows.UI.Core.CoreWindow", 5)
    shot("2 start menu")
    for name, until, seconds in (("2 night", lambda: any(r.count("upgraded") >= 3 for r in both), 90),
                                 ("3 endless", lambda: any(r.count("sold") for r in both), 240),
                                 ("4 connection lost", lambda: any(r.count("screen error") for r in both), 90),
                                 ("5 again", lambda: all(r.count("screen slow") >= 2 and r.plays() for r in both), 150)):   # then F1 and F6
        there = wait(until, seconds)
        shot(name)
        if not there:                                 # it is stuck, so nothing after that will happen either
            break
    played = time.monotonic() - began
    print(f"played for {played:.0f} s and used {100 * (busy(program) - used) / played:.0f}% of one processor core")
    inputs = lambda: [[line for line in r.got() if line.startswith(("key", "click"))] for r in both]
    press(F1, held=[W])                               # and while walking
    before = inputs()
    time.sleep(6)
    checks["F1 stops it at once"] = inputs() == before
    time.sleep(12)                                    # by then both are in a match, and it has seen that
    front = wintypes.RECT()                           # either of them can be the one in front
    u32.GetWindowRect(u32.GetForegroundWindow(), ctypes.byref(front))
    u32.SetCursorPos((front.left + front.right) // 2, (front.top + front.bottom) // 2)
    time.sleep(1)
    press(F6)

    for r, who in zip(both, ("window", "full screen")):
        got = r.got()
        keys = {line for line in got if line.startswith("key")}
        until = lambda screen: got[:got.index(screen)] if screen in got else got
        night, endless = until("screen early"), got[len(until("screen early")):]
        endless = endless[:endless.index("screen end")] if "screen end" in endless else endless
        picked = [line for line in got if line.startswith("click") and line.split()[-1] in ("choose", "page")]
        checks[f"{who}: picks the night by itself, with no click too many"] = (
            got.count("screen votes") >= 3 and len(picked) == 4 * got.count("screen votes"))
        checks[f"{who}: reconnects with one click"] = got.count("screen error") == 1 == sum(
            line.startswith("click") and line.endswith(" error") for line in got)
        checks[f"{who}: sets 1.5x speed"] = "screen match" in got
        checks[f"{who}: places two units"] = night.count("placed") == 2
        checks[f"{who}: upgrades both to level 4"] = night.count("upgraded") == 6
        checks[f"{who}: closes the pop-up and plays again"] = got.count("screen end") >= 1 and got.count("screen choose") >= 2
        pressed = [line.split()[1:3] for line in got if line.startswith("click") and line.endswith(" end")]
        checks[f"{who}: presses nothing but Play Again on the end screen"] = bool(pressed) and all(
            abs(float(x) - again(who == "window")) < 0.02 and abs(float(y) - 0.84) < 0.02 for x, y in pressed)
        checks[f"{who}: Endless, sells both units at the wave"] = endless.count("placed") == 2 and endless.count("sold") == 2
        checks[f"{who}: starts the next night"] = got.count("screen slow") >= 2
        checks[f"{who}: never clicks on red"] = "placed" in got and "clicked on red" not in got
        checks[f"{who}: only clicks with the main button"] = "placed" in got and "clicked with the other button" not in got
        checks[f"{who}: presses only 1 to 5, E, Q, X and the arrows for the camera, nothing held"] = bool(keys) and keys <= {
            f"key {k} 0" for k in (2, 3, 4, 5, 6, 0x10, 0x12, 0x2D, 0x4B, 0x4D, 0x3B, 0x40, 0x11, 0x5B)}      # and F1, F6, W and the one with the Windows sign from here
        checks[f"{who}: presses X only at that wave"] = "sold" in got and "pressed X too early" not in got
    saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
    checks["remembers the four clicks"] = len(saved["vote_steps"]) == 4 and all(
        abs(a - b) < 0.002 for got, right in zip(saved["vote_steps"], NIGHT) for a, b in zip(got, right))
    checks["F6 marks a spot"] = [len(m["spots"]) for m in saved["maps"]] == [1]
    checks["gets the processor as often as the game"] = program.nice() == psutil.NORMAL_PRIORITY_CLASS
    checks["knows both accounts by name"] = {"Kiki_77", "Mo_12"} <= set(saved["accounts"])
    checks["still runs, and closes by itself"] = app.poll() is None and close() and app.wait(20) == 0
    checks["leaves Roblox open"] = one.runs() and two.runs()
    for r in both:
        r.process.kill()


class GitHub(http.server.BaseHTTPRequestHandler):
    """Says that it is GitHub, on this computer only. The next `newer` times it is asked, `version` is out with these files. It
    also takes the problem reports."""
    files, newer, version, got, reports, before = {}, 0, NEWER, [], [], None

    def do_GET(self):
        name = self.path.rsplit("/", 1)[1]
        if self.path == f"/repos/{REPO}/releases/latest":
            version = GitHub.version if GitHub.newer > 0 else __version__
            GitHub.newer -= 1
            body = json.dumps({"tag_name": f"v{version}", "assets": [
                {"name": name, "browser_download_url": f"https://github.com/{REPO}/releases/download/v{version}/{name}",
                 "digest": "sha256:" + hashlib.sha256(file).hexdigest()} for name, file in self.files.items()]}).encode()
        else:
            body = self.files.get(name)
        self.send_response(404 if body is None else 200)
        self.end_headers()
        self.wfile.write(body or b"")
        if name in self.files:
            self.got.append(name)

    def do_POST(self):
        GitHub.reports.append(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass

    @staticmethod
    def certificate(made):
        """Like those of a virus scanner that looks into every connection: a root that this computer trusts, but without
        everything Python likes to see in one, and with it one for GitHub."""
        openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
        (made / "how.txt").write_text("[req]\ndistinguished_name=who\nprompt=no\nx509_extensions=root\n[who]\nCN=A virus scanner\n"
                                      "[root]\nbasicConstraints=CA:TRUE\n[site]\nsubjectAltName="
                                      f"DNS:github.com,DNS:api.github.com,DNS:{TAKES_REPORTS}\n")
        for command in ("req -x509 -newkey rsa:2048 -nodes -days 2 -config how.txt -keyout root.key -out root.pem",
                        "req -newkey rsa:2048 -nodes -config how.txt -subj /CN=github.com -keyout site.key -out site.csr",
                        "x509 -req -in site.csr -CA root.pem -CAkey root.key -CAcreateserial -days 2 -extfile how.txt "
                        "-extensions site -out site.pem"):
            subprocess.run([openssl, *command.split()], cwd=made, check=True, capture_output=True)
        secure = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        secure.load_cert_chain(made / "site.pem", made / "site.key")
        return secure

    @classmethod
    def begin(cls, folder):
        cls.files = {SETUP: (folder / SETUP).read_bytes()}
        made = Path(tempfile.mkdtemp())
        secure = cls.certificate(made)
        subprocess.run(["certutil", "-addstore", "-f", "Root", str(made / "root.pem")], check=True, capture_output=True)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 443), cls)
        server.socket = secure.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.before = HOSTS.read_text()
        HOSTS.write_text(cls.before + f"\n127.0.0.1 github.com api.github.com {TAKES_REPORTS}\n")
        subprocess.run(["ipconfig", "/flushdns"], capture_output=True)

    @classmethod
    def end(cls):
        if cls.before is None:
            return
        HOSTS.write_text(cls.before)
        subprocess.run(["ipconfig", "/flushdns"], capture_output=True)


def owner():
    """The process the app's window belongs to."""
    pid = ctypes.c_ulong()
    u32.GetWindowThreadProcessId(window(), ctypes.byref(pid))
    return psutil.Process(pid.value) if pid.value else None


def update(who, exe, name, is_new, version=NEWER):
    """Opens the app twice while a newer version is out. The first time it gets it, the second time that goes in."""
    SETTINGS.write_text('{"slots": ["2", "4"]}')
    GitHub.got.clear()
    GitHub.version, GitHub.newer, waiting = version, 2, SETTINGS.parent / "update" / f"{version} {name}"
    apart = not (exe.parent / f"_internal-{__version__}").exists()       # the new parts get a folder of their own, as in every real update
    first = subprocess.Popen([str(exe)])
    checks[f"{who}: gets a newer version"] = wait(waiting.exists, 120) and same(waiting, GitHub.files[name])
    time.sleep(3)
    shot(f"6 {who} has a newer version")
    checks[f"{who}: that waits, and it closes as always"] = not is_new() and close() and first.wait(20) == 0
    second = subprocess.Popen([str(exe)])
    checks[f"{who}: the next time it goes in"] = wait(window, 60) and wait(lambda: second.poll() is not None, 120) and (
        second.poll() == 0)
    time.sleep(2)
    # Somebody opens it again while the installer copies. Not where the same version comes once more: there the installer rewrites
    # the very parts which that one is loading. On one of GitHub's PCs one of them was gone for a moment, so it stopped at an error
    # box, and the installer, which couldn't replace what that one held, gave up and put the version before back.
    third = subprocess.Popen([str(exe)]) if apart else None
    there, began = wait(window, 120), time.time()            # the installer opens it, and then it removes the old one's parts
    checks[f"{who}: opens again as the new one"] = there and wait(is_new, 30) and Path(owner().exe()) == exe
    print(f"{who}: only the new one is left {time.time() - began:.1f} s after it opened")
    time.sleep(10)
    shot(f"7 {who} is the new version")
    if third:
        checks[f"{who}: one that was opened meanwhile has closed by itself"] = third.poll() == 0
    checks[f"{who}: the old one is gone, and nothing was downloaded twice"] = (
        not list(exe.parent.glob(f"*{OLD}")) and GitHub.got.count(name) == 1)
    checks[f"{who}: still runs, and closes"] = bool(window()) and close()
    checks[f"{who}: your settings stay"] = json.loads(SETTINGS.read_text(encoding="utf-8"))["slots"] == ["2", "4"]
    for app in (first, second, third):
        if app and app.poll() is None:
            app.kill()


def asks():
    """The small window that says that there is a newer version."""
    return u32.FindWindowW("TkTopLevel", "Update")


def press_yes():
    """Its left button."""
    size, at = wintypes.RECT(), wintypes.POINT()
    u32.GetClientRect(asks(), ctypes.byref(size))
    at.x, at.y = size.right // 4, size.bottom - 33
    u32.ClientToScreen(asks(), ctypes.byref(at))
    click((at.x + 0.5) / u32.GetSystemMetrics(0), (at.y + 0.5) / u32.GetSystemMetrics(1))


def update_now(who, exe, is_new):
    """The same at a press on Update now, in the small window that says so."""
    shutil.rmtree(SETTINGS.parent / "update", ignore_errors=True)        # what is here already goes in without asking
    SETTINGS.write_text('{"slots": ["2", "4"]}')
    GitHub.version, GitHub.newer = NEWER, 1
    app = subprocess.Popen([str(exe)])
    checks[f"{who}: a small window says that there is a newer version"] = wait(asks, 60)
    time.sleep(1)
    checks[f"{who}: that doesn't take the keyboard"] = bool(u32.GetForegroundWindow()) and u32.GetForegroundWindow() != asks()
    shot(f"8 {who} says that there is a newer version")
    press_yes()
    shot(f"8 {who} after a press on Update now")
    checks[f"{who}: a press on Update now puts it in"] = wait(lambda: app.poll() is not None, 180) and app.poll() == 0
    checks[f"{who}: then it is open again as the new one"] = wait(window, 120) and wait(is_new, 30)
    time.sleep(4)
    checks[f"{who}: which has nothing more to say, and closes"] = not asks() and close()
    if app.poll() is None:
        app.kill()


def same(path, content):
    return path.read_bytes() == content


def stopped(exe):
    """Another program has a file open that the installer replaces last, so that gives up and takes everything back."""
    waiting, before = SETTINGS.parent / "update" / f"{NEWER} {SETUP}", exe.read_bytes()
    waiting.parent.mkdir(exist_ok=True), waiting.write_bytes(GitHub.files[SETUP])
    SETTINGS.write_text('{"slots": ["2", "4"]}')
    GitHub.version, GitHub.newer = NEWER, 2
    with open(exe.parent / "unins000.exe", "rb"):
        app = subprocess.Popen([str(exe)])
        checks["an update stops halfway: the version before opens again"] = wait(window, 60) and (
            wait(lambda: app.poll() is not None, 120) and wait(window, 120) and same(exe, before))
    said = wait(asks, 60)
    time.sleep(1)
    shot("9 the version before, after an update that stopped halfway")
    checks["and says where the newer one is, and closes"] = close() and said


def broken(exe):
    """A newer version is out that doesn't run on this computer, and somebody said yes to reports."""
    good, before = GitHub.files[SETUP], exe.read_bytes()
    SETTINGS.write_text('{"reports": true}')
    GitHub.files[SETUP], GitHub.version, GitHub.newer = b"MZ this is no program" * 1000, BROKEN, 1
    app = subprocess.Popen([str(exe)])
    if wait(asks, 60):
        time.sleep(1)
        press_yes()
    there = wait(lambda: GitHub.reports, 60)
    checks["a newer version that doesn't run stays out"] = there and exe.read_bytes() == before and app.poll() is None
    text = b"".join(GitHub.reports)
    checks["that is reported, with the log"] = all(part in text for part in (
        f"version {BROKEN} could not go in".encode(), f"getting version {BROKEN}".encode(), __version__.encode())) and (
        len(GitHub.reports) == 1)
    time.sleep(2)
    shot("6 a broken version")
    checks["and it closes as always"] = close() and app.wait(20) == 0
    GitHub.files[SETUP] = good


def single(file):
    """Up to 2.0.6 there was an exe that ran without installing. It can't replace itself any more, so it says where to go."""
    exe = OUT / "desktop" / "FNTD-Looter-2 (1).exe"          # somebody downloaded it twice
    exe.parent.mkdir()
    shutil.copy(file, exe)
    before = exe.read_bytes()
    SETTINGS.write_text('{"slots": ["2", "4"]}')
    GitHub.version, GitHub.newer = __version__, 1
    app = subprocess.Popen([str(exe)])
    checks["last exe: says that there is a newer version to download"] = wait(asks, 60)
    time.sleep(1)
    shot("6 last exe says where the newer version is")
    checks["last exe: stays as it is, and closes as always"] = (
        same(exe, before) and not GitHub.got and close() and app.wait(20) == 0)


def put(setup, *where):
    """Installs it, without a window. Where its exe is then."""
    subprocess.run([str(setup), *QUIET, *(f"/DIR={folder}" for folder in where)], timeout=180)
    return (where[0] if where else PROGRAMS) / f"{NAME}.exe"


def remove(folder):
    subprocess.run([str(folder / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=120)
    return wait(lambda: not folder.exists(), 30)


def install(setup):
    programs, quiet = PROGRAMS, QUIET
    menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"
    parts = lambda: [p.name for p in programs.iterdir() if p.is_dir()]
    exe, settings = programs / f"{NAME}.exe", '{"slots": ["2", "4"]}'
    subprocess.run([str(setup.parent / "last" / SETUP), *quiet], timeout=180)       # somebody has the last version
    before = exe.read_bytes() if exe.exists() else b""
    SETTINGS.write_text(settings)
    subprocess.run([str(setup), *quiet], timeout=180)
    checks["installs over the last version, with a Start menu entry"] = bool(before) and exe.read_bytes() != before and menu.exists()
    checks["the parts of the last version are gone"] = parts() == [f"_internal-{__version__}"]
    checks["the settings are still there"] = SETTINGS.read_text() == settings
    if not exe.exists():
        return
    checks["installing alone doesn't open it"] = not window()
    subprocess.Popen([str(exe)])
    checks["the installed app opens"] = wait(window, 60)
    time.sleep(4)
    shot("5 installed")
    here, before = OUT / "here", owner().pid
    updating = subprocess.Popen([str(setup), "/SILENT", *quiet[1:], "/update=1", f"/here={here}"])      # as the app does it
    checks["the installer says that it is there"] = wait(here.exists, 60)
    time.sleep(4)
    checks["and waits until the app has closed"] = updating.poll() is None and window() and close()
    checks["then it opens the app again"] = wait(window, 60) and owner().pid != before
    time.sleep(4)
    checks["the installed app closes"] = close()

    subprocess.run([str(setup.parent / "last" / SETUP), *quiet], timeout=180)       # the same without doing it by hand
    before = exe.read_bytes()
    update("last installed", exe, SETUP, lambda: exe.read_bytes() != before and parts() == [f"_internal-{__version__}"],
           __version__)
    original, older = exe.read_bytes(), programs / "_internal-1.9.9"
    mark(exe, original)
    older.mkdir()
    (older / "part.dll").write_bytes(b"of the version before")
    update("installed", exe, SETUP, lambda: same(exe, original))
    checks["installed: has only the parts of its own version"] = parts() == [f"_internal-{__version__}"]
    mark(exe, original)
    update_now("installed", exe, lambda: same(exe, original))
    time.sleep(2)
    mark(exe, original)
    stopped(exe)
    checks["and its Start menu entry is still there"] = menu.exists()
    broken(exe)
    checks["uninstalls, and leaves nothing there"] = remove(programs) and not menu.exists()


def main(folder, swapped=False):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This takes the mouse and says it is Roblox and GitHub: it only runs on GitHub's computers.")
    OUT.mkdir()
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
                    f"/out:{OUT / 'RobloxPlayerBeta.exe'}", str(ROOT / "tools" / "windows_standin.cs")], check=True)
    u32.SwapMouseButton(swapped)
    print("screen", u32.GetSystemMetrics(0), "x", u32.GetSystemMetrics(1), "| Windows", sys.getwindowsversion().build,
          "| buttons swapped:", bool(u32.GetSystemMetrics(23)))
    checks["the mouse is set up as it should be"] = bool(u32.GetSystemMetrics(23)) == swapped
    setup, last = folder / SETUP, folder / "last" / SINGLE
    try:
        exe = put(setup, OUT / "José")                       # a user with such a name has it in a folder like this
        checks["runs for somebody called José"] = subprocess.run([str(exe), "--check"], timeout=120).returncode == 0
        remove(exe.parent)
        play(put(setup))
        remove(PROGRAMS)
        GitHub.begin(folder)
        if last.exists():
            single(last)
        install(setup)
    finally:
        GitHub.end()
        text = "\n".join(f"{'ok  ' if ok else 'FAIL'} {name}" for name, ok in checks.items())
        (OUT / "result.txt").write_text(text, encoding="utf-8")
        print(text)
        for journal in OUT.glob("*_*.txt"):
            print(f"--- {journal.stem}", journal.read_text(), sep="\n")
    return len(checks) == 78 + 2 * last.exists() and all(checks.values())


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1]).resolve(), "swapped" in sys.argv[2:]) else 1)
