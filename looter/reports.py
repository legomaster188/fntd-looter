"""Tells whoever makes this app when something goes wrong, if you agreed to that. A report has the log since the app was
opened, the settings, the versions, and what the game looks like and what the match looked like last. The names of your
accounts are taken out of the log, and in the pictures the corners with the chat and the list of players can't be read."""
import json
import platform
import re
import threading
import time
import urllib.request
import uuid
from collections import deque

import cv2

from . import __version__, system, updates

ADDRESS = "https://fntd-looter-reports.legomaster188.workers.dev/"      # the receiver, see reports/. Empty: no reports at all
AGAIN_S = 3600                          # before the same problem is reported again
MOST = 20                               # reports from the time the app opens until it closes
LINES, CHARS = 400, 100_000             # of the log, from its end
WIDE = 1280                             # pixels of a picture. A smaller window is sent as it is
CHAT, PLAYERS = (500, 350), (200, 350)  # pixels from the top left and the top right corner, in a window of any size
SETTINGS = ("slots", "endless_slots", "upgrade", "speed", "endless_end", "several", "all_windows", "night", "vote_steps",
            "steps_before")
PERSON = re.compile(r"""(?i)[a-z]:\\+users\\+[^\\/"'\n]+|/(?:users|home)/[^/"'\n]+""")


def picture(frame):
    """The game as a JPEG, without what other people say in it."""
    img = frame.copy()
    for corner in (img[:CHAT[1], :CHAT[0]], img[:PLAYERS[1], -PLAYERS[0]:]):
        h, w = corner.shape[:2]
        few = cv2.resize(corner, (max(1, w // 24), max(1, h // 24)), interpolation=cv2.INTER_AREA)
        corner[:] = cv2.resize(few, (w, h))
    h, w = img.shape[:2]
    if w > WIDE:
        img = cv2.resize(img, (WIDE, h * WIDE // w), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


def _pack(parts):
    """What a browser makes of a form: its body, and the line that names its type."""
    edge, body = uuid.uuid4().hex, b""
    for name, content in parts.items():
        file = f'; filename="{name}"' if name in ("log", "picture", "before") else ""
        body += f'--{edge}\r\nContent-Disposition: form-data; name="{name}"{file}\r\n\r\n'.encode() + content + b"\r\n"
    return body + f"--{edge}--\r\n".encode(), f"multipart/form-data; boundary={edge}"


class Reports:
    def __init__(self, cfg, log):
        self.cfg, self.log, self.lines, self.names = cfg, log, deque(maxlen=LINES), []
        self.sent, self.count, self.lock = {}, 0, threading.Lock()

    def heard(self, who, text):
        """Every line of the log comes by here."""
        if who and who not in self.names:
            self.names.append(who)
        self.lines.append(time.strftime("%H:%M:%S  ") + (f"{who}: " if who else "") + text)

    def _clean(self, text):
        """Without the names of the accounts, and without yours: that is in the way to every file."""
        own = [n for n in dict.fromkeys([*self.names, *self.cfg["accounts"]]) if not re.fullmatch(r"Account \d+", n)]
        for i, name in enumerate(own):
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", f"Account {chr(65 + i % 26)}", text)
        return PERSON.sub("~", text)

    def wrong(self, what, bot=None, more=""):
        """Something went wrong. That is reported if you agreed to it, but not again and again."""
        now = time.monotonic()
        with self.lock:
            if (not (ADDRESS and self.cfg["reports"]) or self.count >= MOST
                    or now - self.sent.get(what, -AGAIN_S) < AGAIN_S):
                return
            self.sent[what], self.count = now, self.count + 1
        parts = self._parts(what, bot, more)
        threading.Thread(target=lambda: self._send(parts) and self.log("", f"reported a problem: {what}"), daemon=True).start()

    def send(self, what, bot=None, more=""):
        """Sends a report now. True once it has arrived."""
        return self._send(self._parts(what, bot, more))

    def _parts(self, what, bot, more):
        frame, played, cfg = (bot.frame, bot.played, bot.cfg) if bot else (None, None, self.cfg)
        self.cfg["copy"] = self.cfg["copy"] or uuid.uuid4().hex[:4]
        about = f"{__version__}, copy {self.cfg['copy']}, {platform.platform()}" + (", mouse buttons swapped" if system.swapped() else "")
        if frame is not None:
            about += f", window {frame.shape[1]} x {frame.shape[0]}, {bot.state()}"
        log = json.dumps({name: cfg[name] for name in SETTINGS}) + "\n" + "\n".join([*self.lines, more])[-CHARS:]
        return {"what": what, "about": about, "log": log, "picture": frame, "before": None if played is frame else played}

    def _send(self, parts):
        try:
            parts = {name: self._clean(part).encode() if isinstance(part, str) else picture(part)
                     for name, part in parts.items() if part is not None}
            body, kind = _pack(parts)
            ask = urllib.request.Request(ADDRESS, body, {"Content-Type": kind, "User-Agent": "fntd-looter"})
            with urllib.request.urlopen(ask, timeout=30, context=updates.trusted()):
                return True
        except Exception:                                # no internet, or the receiver has enough of them
            return False
