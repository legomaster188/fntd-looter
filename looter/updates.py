"""Keeps the app up to date. It asks GitHub for the newest release when it opens and every hour. On Windows a newer one
is downloaded, compared with the checksum GitHub lists for it and tried out. It takes the place of this one the next time the
app opens, or at the press of a button, and this one closes only when the new one says that it is there. A Mac only says that
there is a newer one: an app without a signature from Apple loses its permissions there with every new version."""
import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

import certifi

from . import __version__, config

REPO = "legomaster188/fntd-looter"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download/"
PAGE = f"https://github.com/{REPO}/releases/latest"
SINGLE, SETUP = "FNTD-Looter-2.exe", "FNTD-Looter-2-Setup.exe"
FOLDER = config.HOME / "update"         # in here: the newer version until it goes in, and before that while it is downloaded
PART, HERE = "FNTD-Looter-2.part.exe", "here"           # and with HERE the new one says that it is there
OLD, NEW = ".before-update.exe", ".new-version"         # what is next to the exe while that is replaced
MOST = 300_000_000                      # bytes. No file of ours is near that
EVERY_S = 3600
SCANS, SCAN_S = 10, 3.0                 # so often it tries to open what it has downloaded, and so far apart: a virus scanner may hold that first
RUNS_S = 300                            # how long a new version may take to show that it runs here. A slow computer whose
                                        # virus scanner looks at it for the first time can need more than a minute


def number(version):
    """2.0.10 as (2, 0, 10), so that it is more than 2.0.9."""
    return tuple(int(n) for n in version.split(".")) if re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){0,5}", version) else ()


def trusted():
    """Who may say that they are GitHub: whoever this computer trusts, and the usual ones. A new computer may not know
    those yet."""
    context = ssl.create_default_context()
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT     # browsers aren't that strict, nor are the makers of virus scanners
    context.load_verify_locations(certifi.where())
    return context


def _open(address):
    ask = urllib.request.Request(address, headers={"User-Agent": "fntd-looter"})
    return urllib.request.urlopen(ask, timeout=30, context=trusted())


def _read(address, most):
    """What is at one of our addresses on GitHub, in pieces."""
    if not address.startswith((LATEST, FILES)):
        raise ValueError("it isn't one of ours")
    with _open(address) as answer:
        while piece := answer.read(1 << 16):
            most -= len(piece)
            if most < 0:
                raise ValueError("it is too big")
            yield piece


def newest():
    """The newest release: its version, and for each file its address and checksum."""
    told = json.loads(b"".join(_read(LATEST, 1_000_000)))
    return told["tag_name"].lstrip("v"), {a["name"]: (a["browser_download_url"], a.get("digest") or "") for a in told["assets"]}


def mine():
    """The file this copy of the app is updated with, or None when that has to be done by hand."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return None
    folder = Path(sys.executable).parent
    if Path(sys._MEIPASS).parent != folder:             # the single exe unpacks its parts somewhere else
        return SINGLE
    return SETUP if (folder / "unins000.exe").exists() else None


def blocked():
    """Whether a virus scanner keeps everybody from opening the file of this app. To Python that is an invalid argument."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return False
    try:
        with open(sys.executable, "rb") as file:
            file.read(1)
    except OSError as ex:
        return ex.errno == errno.EINVAL
    return False


def same(path, checksum):
    """Whether that is exactly the file GitHub lists."""
    with open(path, "rb") as file:
        return checksum == "sha256:" + hashlib.file_digest(file, "sha256").hexdigest()


def fetch(address, path):
    """Downloads a file of a release. What stops halfway isn't left there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "wb") as out:
            for piece in _read(address, MOST):
                out.write(piece)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _start(*command, **how):
    """Starts a program that has nothing to do with this one: it goes on when this one has closed, and doesn't take over
    the folder this one is unpacked in."""
    around = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}
    ours = getattr(sys, "frozen", False) and sys.platform == "win32" and ctypes.windll.kernel32.SetDllDirectoryW
    ours and ours(None)
    try:
        return subprocess.Popen([str(c) for c in command], env={**around, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                                close_fds=True, **how)
    finally:
        ours and ours(sys._MEIPASS)


def _stop(program):
    """Ends a program, with the ones it has started. By the name alone, Windows would take a taskkill.exe next to this app."""
    kill = Path(os.environ["SystemRoot"], "System32", "taskkill.exe")
    subprocess.run([str(kill), "/T", "/F", "/PID", str(program.pid)], creationflags=subprocess.CREATE_NO_WINDOW,
                   capture_output=True)


def runs(exe):
    """Whether that version works on this computer. It is asked to open without a window and close again."""
    try:
        asked = _start(exe, "--check", creationflags=subprocess.CREATE_NO_WINDOW)
        return asked.wait(RUNS_S) == 0
    except OSError:                                     # a virus scanner doesn't let it
        return False
    except subprocess.TimeoutExpired:
        _stop(asked)
        return False


def swap(new, here):
    """Puts a new exe in the place of this one, and says where this one went: it can't be overwritten while it runs, but
    renamed. Somebody may open it at any moment, so the new one is complete before it gets the name."""
    old, there = here.with_suffix(OLD), here.with_suffix(NEW)
    old.unlink(missing_ok=True)
    try:
        with open(new, "rb") as source, open(there, "wb") as copy:
            shutil.copyfileobj(source, copy)
            copy.flush()
            try:                                        # really on the disk, and not only on its way: a PC that goes off right after
                os.fsync(copy.fileno())                 # this would have nothing in the exe any more
            except OSError:
                pass                                    # where a disk can't do that, it is as it was before
        here.rename(old)
        there.rename(here)
    except OSError:
        if not here.exists():
            old.rename(here)
        there.unlink(missing_ok=True)
        raise
    return old


def swap_back(old, here):
    for _ in range(50):                                 # what was in its place may still be closing
        try:
            return old.replace(here)
        except OSError:
            time.sleep(0.2)


def put_in(file):
    """Starts the new version and waits until that says that it is there. Then this one has to close. If it doesn't come,
    everything is as it was."""
    here, there, old = Path(sys.executable), FOLDER / HERE, None
    there.unlink(missing_ok=True)
    if file.name.endswith(SETUP):                       # it says so too, waits until this one has closed, and opens the new one
        command = [file, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/CURRENTUSER", f"/DIR={here.parent}",
                   "/update=1", f"/here={there}"]
    else:
        old, command = swap(file, here), [here, "--updated"]
    try:
        new, until = _start(*command), time.monotonic() + RUNS_S
        while not there.exists():
            if new.poll() is not None or time.monotonic() > until:
                _stop(new)
                raise OSError("it doesn't open")
            time.sleep(0.1)
    except OSError:
        if old:
            swap_back(old, here)
        raise


def say_here():
    """Tells the version before that this one is there."""
    if FOLDER.is_dir():
        (FOLDER / HERE).touch()


def clean_up(tries=20):
    """What earlier updates left behind: downloads that are in by now, and the version before. That one may still be closing."""
    left = [FOLDER / PART, FOLDER / HERE]
    for path in FOLDER.glob("* *"):
        version, name = path.name.split(" ", 1)
        if name in (SINGLE, SETUP) and () < number(version) <= number(__version__):
            left.append(path)
    if getattr(sys, "frozen", False):
        left += [Path(sys.executable).with_suffix(end) for end in (OLD, NEW)]
    while True:
        for path in left:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if not tries or not any(path.exists() for path in left):
            break
        tries -= 1
        time.sleep(1)
    try:
        FOLDER.rmdir()                                  # only when nothing else is in it
    except OSError:
        pass


class Updates(threading.Thread):
    """Looks for a newer version, gets it ready and puts it in. When that happens is up to the window."""

    def __init__(self, cfg, log, playing):
        super().__init__(daemon=True)
        self.cfg, self.log, self.playing = cfg, log, playing
        self.ready = self.checksum = None               # (version, file) that can go in, and what that file has to be
        self.waited = False                             # it was here before the app opened
        self.coming = None                              # a newer version that isn't here yet
        self.by_hand = None                             # a newer version you have to download yourself
        self.going = self.there = False                 # it is going in, and it is there: now this one has to close
        self.wrong = lambda what, bot=None, more="": None       # gets to know what goes wrong

    def run(self):
        clean_up()
        while True:
            self.look()
            time.sleep(EVERY_S)
            while self.playing():                       # a download slows the game down
                time.sleep(2)

    def look(self):
        if not self.cfg["updates"] or self.ready:
            return
        try:
            version, files = newest()
        except Exception as ex:                         # no internet, GitHub is busy, or a wifi that wants a sign-in
            self.log("", f"couldn't look for a newer version: {ex or type(ex).__name__}")
            return
        if number(version) <= number(__version__):
            return
        name = mine()
        if name in files and version != self.cfg["update_tried"]:
            try:
                self.ready = self.get(version, name, *files[name])
            except Exception:                           # no internet any more. The next time it may work
                pass
        self.by_hand, self.coming = None if self.ready else version, None

    def get(self, version, name, address, checksum):
        """The newer version, ready to go in, or None. Mostly it is there since the last time."""
        file, new, self.checksum, why = FOLDER / f"{version} {name}", FOLDER / PART, checksum, None
        self.waited = file.exists() and same(file, checksum)
        if self.waited:
            return version, file
        if version != self.cfg["update_got"] or file.exists():
            self.log("", f"getting version {version}")
            self.coming = version
            fetch(address, new)
            for _ in range(SCANS):
                try:
                    if not same(new, checksum):         # it broke off. The next time it may work
                        return new.unlink()
                    if name == SETUP or runs(new):
                        new.replace(file)
                        self.cfg["update_got"] = version
                        return version, file
                    new.unlink()
                    break
                except OSError as ex:                   # a virus scanner has a look at it, or took it away
                    why = f"{ex.strerror or type(ex).__name__} ({getattr(ex, 'winerror', None) or ex.errno})"
                    if not new.exists():
                        break
                    time.sleep(SCAN_S)
            if why:
                self.log("", f"version {version} is blocked on this computer: {why}")
        self.cfg["update_tried"] = version              # it doesn't work on this computer, or it was here and is gone. Once is
        self.wrong(f"version {version} doesn't run")    # enough, or there might be a virus warning every time
        return None

    def go(self):
        """Puts it in, while the window goes on."""
        self.going = True
        threading.Thread(target=self._go, daemon=True).start()

    def _go(self):
        version, file = self.ready
        try:
            config.save(self.cfg)                       # which one it tries. If that can't be saved, it would try again and again
            if not same(file, self.checksum):           # it can have been there for hours
                raise OSError("somebody has changed the file")
            put_in(file)
            self.there = True
        except Exception as ex:
            self.log("", f"version {version} could not go in: {getattr(ex, 'strerror', None) or ex}")
            self.wrong(f"version {version} could not go in", more=traceback.format_exc())
            self.ready, self.by_hand, self.going = None, version, False
