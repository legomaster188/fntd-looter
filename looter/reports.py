"""Tells whoever makes this app when something goes wrong, if you agreed to that. A report has the end of the log, the settings,
the versions, and what the game looks like and what the match looked like last. The names of your accounts are taken out of
the log, and in the pictures the corners with the chat and the list of players can't be read."""
import json
import platform
import re
import threading
import time
import urllib.request
import uuid
from collections import deque

import cv2
import numpy as np

from . import __version__, config, layout, system
from .vision import LIST, list_open

if layout.now.touch:
    from .android import trusted        # updates.py isn't there
else:
    from .updates import trusted

ADDRESS = "https://fntd-looter-reports.legomaster188.workers.dev/"      # the receiver, see reports/. Empty: no reports at all
AGAIN_S = 3600                          # before the same problem is reported again
MOST = 20                               # reports from the time the app opens until it closes
LINES, CHARS = 400, 100_000             # of the log, from its end
EARLIER = 300                           # so many of the lines before those, without what every match is full of
EVERY_MATCH = re.compile(r": (upgraded a slot|placed a unit|slot \d+ is at its limit|can't open one of the slot|speed set to|the units cost)")
KEPT = "log.json"                       # next to the settings: those lines, from the last time the app was open
WIDE, QUALITY = 1280, (70,)             # pixels of a picture. A smaller window is sent as it is
if layout.now.touch:                    # there it is 720 high already. Made smaller once more, nobody could find out why the money can't be read on it
    WIDE, QUALITY = 2000, (90, 70, 50)
PART = 400_000                          # so many bytes one of them may have, if it can: the receiver takes a million in all
FAR = 3                                 # so many times smaller is one of a page it doesn't know: that can be Roblox's own, with your friends
CHAT, PLAYERS = (500, 350), (200, 350)  # pixels from the top left and the top right corner, in a window of any size. More where
#                                         Windows shows everything larger
MIDDLE, LONGEST = 0.75, 0.8             # so far to the right there is something of the game to see at the top. And so far down a list of players can go
SETTINGS = ("slots", "endless_slots", "upgrade", "speed", "place", "elevator", "lift", "played", "reconnect", "endless_end", "naughty", "several", "all_windows",
            "discord", "from_screen", "night", "vote_steps", "steps_before", "endless_steps")
PERSON = re.compile(r"""(?i)[a-z]:\\+users\\+[^\\/"'\n]+|/(?:users|home)/[^/"'\n]+|\S*/webhooks/\S+""")        # and the link of a webhook is a secret


def smear(part, small=1.0):
    """Leaves nothing of a part of a picture but the colours of squares of 24 pixels. small: what one of them is by now."""
    h, w = part.shape[:2]
    few = cv2.resize(part, (max(1, round(w / small) // 24), max(1, round(h / small) // 24)), interpolation=cv2.INTER_AREA)
    part[:] = cv2.resize(few, (w, h))


def _private(frame, wide, small=1.0, listed=False):
    """The game that wide, without what other people say in it. small: how large things are in this picture, 1 for one of the window
    itself on a screen at 100%. listed: whether the list of players is known to be open."""
    img = frame.copy()
    h, w = img.shape[:2]
    (x0, y0), (x1, y1) = ((round(x * small), round(y * small)) for x, y in (CHAT, PLAYERS))
    if not layout.now.touch:
        wider, listed = round(LIST[0] * small), listed or list_open(img, small)
        x1 = wider if listed or w - wider > MIDDLE * w else x1         # it is that wide when it is open, and longer in the lobby
        y1 = max(y1, round(LONGEST * h)) if listed else y1
    smear(img[:y0, :x0], small), smear(img[:y1, -x1:], small)
    return cv2.resize(img, (wide, h * wide // w), interpolation=cv2.INTER_AREA) if w > wide else img


def picture(frame, sides=(), row=None, wide=WIDE, zoom=1.0):
    """The game as a JPEG, and below it what it looked like in other directions, three in a row. row: the buttons of a unit's card as
    they were in the window, which go below all that, twice as large: made smaller with the rest, nobody could read them. zoom: how
    much larger than usual Windows shows everything there."""
    listed = not layout.now.touch and list_open(frame, zoom)
    img = _private(frame, wide, zoom, listed)
    wide = img.shape[1] // 3
    for i in range(0, len(sides), 3):
        some = [_private(side, wide, zoom * side.shape[1] / frame.shape[1], listed) for side in sides[i:i + 3]]
        strip = np.zeros((max(one.shape[0] for one in some), img.shape[1], 3), np.uint8)
        for j, one in enumerate(some):
            strip[:one.shape[0], j * wide:j * wide + one.shape[1]] = one
        img = np.vstack([img, strip])
    if row is not None:
        large = cv2.resize(row, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)[:, :img.shape[1]]
        img = np.vstack([img, np.pad(large, ((0, 0), (0, img.shape[1] - large.shape[1]), (0, 0)))])
    for quality in QUALITY:
        done = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
        if len(done) < PART:
            break
    return done


FILES = {"log": "log", "picture": "picture", "before": "before"}


def _pack(parts, files=FILES):
    """What a browser makes of a form: its body, and the line that names its type. files: the names of those parts that are files."""
    edge, body = uuid.uuid4().hex, b""
    for name, content in parts.items():
        file = f'; filename="{files[name]}"' if name in files else ""
        body += f'--{edge}\r\nContent-Disposition: form-data; name="{name}"{file}\r\n\r\n'.encode() + content + b"\r\n"
    return body + f"--{edge}--\r\n".encode(), f"multipart/form-data; boundary={edge}"


class Reports:
    def __init__(self, cfg, log):
        self.cfg, self.log, self.lines, self.names, self.earlier = cfg, log, deque(maxlen=LINES), [], deque(maxlen=EARLIER)
        self.sent, self.count, self.lock = {}, 0, threading.Lock()
        self.missed = None                               # the last page that it didn't know, small

    def heard(self, who, text):
        """Every line of the log comes by here."""
        if who and who not in self.names:
            self.names.append(who)
        if len(self.lines) == LINES and not EVERY_MATCH.search(self.lines[0]):
            self.earlier.append(self.lines[0])
        self.lines.append(time.strftime("%H:%M:%S  ") + (f"{who}: " if who else "") + text)

    def keep(self):
        """Keeps the log for the next time: an update closes the app, and right after it many want to send what has happened before."""
        kept = {"names": self.names, "lines": [*self.lines, time.strftime("%H:%M:%S  closed on %Y-%m-%d")][-LINES:], "earlier": [*self.earlier]}
        try:
            config.FILE.with_name(KEPT).write_text(json.dumps(kept), encoding="utf-8")
        except OSError:                                  # a full disk. Then there is no old log
            pass

    def remember(self):
        """The lines from the last time."""
        try:
            kept = json.loads(config.FILE.with_name(KEPT).read_text(encoding="utf-8"))
            names, lines, earlier = kept["names"], kept["lines"], kept.get("earlier", [])
            if not all(isinstance(text, str) for text in names + lines + earlier):
                return []
        except (OSError, ValueError, TypeError, KeyError):                 # there is none, or it is damaged
            return []
        self.names += names
        self.lines.extend(lines)
        self.earlier.extend(earlier)
        return lines

    def _clean(self, text):
        """Without the names of the accounts, and without yours: that is in the way to every file."""
        own = [n for n in dict.fromkeys([*self.names, *self.cfg["accounts"]]) if not re.fullmatch(r"Account \d+", n)]
        for i, name in enumerate(own):
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", f"Account {chr(65 + i % 26)}", text)
        return PERSON.sub("~", text)

    def wrong(self, what, bot=None, more=""):
        """Something went wrong. That is reported if you agreed to it, but not again and again."""
        now = time.monotonic()
        if bot is not None and bot.screen == "loading" and bot.frame is not None and not layout.now.touch:         # phone.py has its own way for that
            zoom = system.zoom(bot.win)
            self.missed = _private(bot.frame, round(bot.frame.shape[1] / FAR / zoom), zoom)
        with self.lock:
            if (not (ADDRESS and self.cfg["reports"]) or self.count >= MOST
                    or now - self.sent.get(what, -AGAIN_S) < AGAIN_S):
                return
            self.sent[what], self.count = now, self.count + 1
        parts = self._parts(what, bot, more)
        threading.Thread(target=lambda: self._deliver(parts) and self.log("", f"reported a problem: {what}"), daemon=True).start()

    def _deliver(self, parts):
        """Sends one that goes out by itself."""
        return self._send(parts)

    def send(self, what, bot=None, more=""):
        """Sends a report now. True once it has arrived. The last page that it didn't know goes with it: that is gone by now."""
        parts = self._parts(what, bot, more)
        if self.missed is not None:
            last, sides, *rest = parts.get("before", (None, ()))
            parts["before"] = (self.missed,) if last is None else (last, [*sides, self.missed], *rest)
        return self._send(parts)

    def _parts(self, what, bot, more):
        frame, played, cfg = (bot.frame, bot.played, bot.cfg) if bot else (None, None, self.cfg)
        story, sides = bot.story() if bot else ("", [])
        row = bot.close_up() if bot else None
        self.cfg["copy"] = self.cfg["copy"] or uuid.uuid4().hex[:4]
        about = f"{__version__}, copy {self.cfg['copy']}, {self._computer()}"
        if frame is not None:
            about += f", window {frame.shape[1]} x {frame.shape[0]}, {bot.state()}"
        own = bool(getattr(bot, "own", {}).get("own"))                # then it doesn't go by the night on the first page
        kept = {**{name: cfg[name] for name in SETTINGS}, "own": own, **({"night of all": self.cfg["night"]} if own else {})}
        log = json.dumps(kept) + "\n" + "\n".join([*self._heard(), story, more])[-CHARS:]
        parts, zoom = {"what": what, "about": about, "log": log}, system.zoom(bot.win) if bot else 1.0
        if frame is not None:                            # after a mistake it may not have got as far as telling what that page is
            unknown = bot.screen == "loading" or more and frame is not played
            parts["picture"] = frame, (), None, round(frame.shape[1] / FAR / zoom) if unknown else WIDE, zoom
        if played is not None and (sides or row is not None or played is not frame):
            parts["before"] = played, sides, row, WIDE, zoom
        return parts

    def _computer(self):
        (memory, free), (mine, room) = system.memory(), system.own_memory()
        return (platform.platform() + (f", {memory:.0f} GB of memory" if memory else "") + (f", {free:.1f} free" if free is not None else "")
                + (f", the app has {mine:.1f} and {room:.1f} are left with the page file" if mine is not None else "")
                + (", mouse buttons swapped" if system.swapped() else ""))

    def _heard(self):
        return [*self.earlier, *(["(from here on all of it)"] if self.earlier else []), *self.lines]

    def _send(self, parts):
        try:
            parts = {name: self._clean(part).encode() if isinstance(part, str) else picture(*part) for name, part in parts.items()}
            body, kind = _pack(parts)
            ask = urllib.request.Request(ADDRESS, body, {"Content-Type": kind, "User-Agent": "fntd-looter"})
            with urllib.request.urlopen(ask, timeout=30, context=trusted()):
                return True
        except Exception as ex:                          # no internet, or the receiver has enough of them
            self.why = ex
            return False
