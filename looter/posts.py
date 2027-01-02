"""Tells the Discord bot of this app, see bot/, how each match went and when an account may need you. It writes that to you once you have
linked it: you type a code there that this gets. All that comes back is whether it got through, so nobody can do anything with this app
by way of Discord. The bot gets no names of your accounts, only "Account 1" and so on, and in the pictures the chat and the list of
players can't be read."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque

import cv2

from . import __version__, config, system
from .picker import name_of
from .reports import FAR, WIDE, _pack, picture, trusted

ADDRESS = "https://fntd-looter-bot.legomaster188.workers.dev/"             # where the bot is
AGENT = f"FNTD-Looter-2/{__version__}"
KEY, CODE = re.compile(r"[0-9a-f]{64}", re.ASCII), re.compile(r"[2-9A-Z]{4}-[2-9A-Z]{4}", re.ASCII)
POSTS = "", "problems", "all"           # what the bot writes: nothing, only lost nights and what may need you, or every match
MOST = 20                               # of those that wait while it can't be reached. More would push out the oldest
PAUSES = 5, 30, 120                     # seconds until it tries the same one again
WAITS, LONGEST = 5, 120.0               # so often it waits when it gets told to, and so many seconds at most
OFTEN_S = 600.0                         # how often it says what each account is doing, for /status
ASKS_S = 5.0                            # how often it asks whether you have typed the code
HOW = "Press Link, then type the code on Discord: in a server that has the bot, or in a message to it."
STARTS = "Getting a code..."
TYPE = "Type /link on Discord, and then this code: {}. It works once, for {} minutes."
LINKED = "Linked. On Discord /status shows how it goes, and /unlink ends it."
LATE = "Nobody has typed that code in time. Press Link to get a new one."
FAILS = "That didn't work. Check your internet and try again."
GONE = "The bot can't write to you any more, or you have typed /unlink. Press Link to start again."
WALK = "Walk into an elevator, it takes over from there."
# How what is wrong begins, and what you can do then
HELPS = {"back in the lobby": WALK, "couldn't tell where": WALK, "couldn't get into": WALK,
         "couldn't pick": "Pick the night in the game yourself, then it goes on.", "picking the night": "Pick the night in the game yourself, then it goes on.",
         "the game is frozen": "Close Roblox and join again.", "Roblox asks": "Answer it in the game window, then it goes on.",
         "one of Roblox's": "Close it in the game window, then it goes on.", "its Roblox window": "Open the game again.",
         "can't read the money": "Is something on top of the money in the game?"}


def lasted(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if minutes >= 60 else f"{minutes}:{seconds:02}"


class Posts:
    """Sends from a thread of its own, because playing never waits for that."""

    def __init__(self, cfg, log, accounts):
        self.cfg, self.log, self.accounts = cfg, log, accounts             # accounts: gives all of them
        self.waiting, self.busy, self.lock = deque(maxlen=MOST), False, threading.Lock()
        self.fails = False                     # whether the last one didn't get there. That is said once, until one does again
        self.trying = None                     # the link that waits for its code to be typed
        self.code, self.went = "", ""          # that code, and how it went with the last one
        self.told_at, self.told = -OFTEN_S, None

    # ---- the link
    def says(self):
        return self.went or (LINKED if self.cfg["bot_key"] else HOW)

    def link(self):
        """Gets a code, and waits until you have typed it on Discord."""
        self.trying, self.code, self.went = object(), "", STARTS
        threading.Thread(target=self._link, args=(self.trying,), daemon=True).start()

    def _link(self, this):
        try:
            got = json.loads(self._ask("begin")[1])
            key, code, minutes = got["key"], got["code"], int(got["minutes"])
            if not KEY.fullmatch(key) or not CODE.fullmatch(code):
                raise ValueError("something else")
        except (OSError, ValueError, KeyError, TypeError):
            self._ends(this, FAILS)
            return
        if self.trying is this:
            self.code, self.went = code, TYPE.format(code, minutes)
        until = time.monotonic() + 60 * minutes
        while self.trying is this:
            time.sleep(ASKS_S)
            try:
                status = self._ask("sent", key, {"about": self._about(None)})[0]
            except OSError:                              # the next one may get there
                status = 0
            if status == 204 and self.trying is this:
                self.cfg["bot_key"] = key
                self._save()
                self._ends(this, "")
            elif status == 410 or time.monotonic() > until:
                self._ends(this, LATE)

    def _ends(self, this, went):
        if self.trying is this:                          # else you have pressed the button again, or Unlink
            self.trying, self.code, self.went = None, "", went

    def unlink(self):
        key, self.cfg["bot_key"], self.trying, self.code, self.went = self.cfg["bot_key"], "", None, "", ""
        self._save()

        def go():
            try:
                self._ask("end", key)
            except OSError:                              # then it forgets that link by itself after some weeks
                pass
        if key:
            threading.Thread(target=go, daemon=True).start()

    def _save(self):
        try:
            config.save(self.cfg)
        except OSError:                                  # a full disk. Then it has to be linked again the next time
            pass

    # ---- what there is to tell
    def _wanted(self, how):
        """Whether you want to know that, and the bot knows who you are."""
        return self.cfg["discord"] in (POSTS[1:] if how in ("lost", "alert") else POSTS[2:]) and bool(self.cfg["bot_key"])

    def over(self, bot, how, went):
        """A match is over. how: "won", "lost", or "run" for one of Endless. went: how it went, in words."""
        if not self._wanted(how):
            return
        m, s = bot.last, bot.stats
        if how == "run":
            title, count = f"Endless ended at wave {m.wave}", f"{s['runs']} run{'s' * (s['runs'] != 1)}, best wave {s['best_wave']}"
            if m.sold:
                went = f"Sold {m.sold} unit{'s' * (m.sold != 1)}" + (f", {len(m.units)} are left" if m.units else "")
        else:
            night = bot.plays and name_of({"game": bot.plays[0], "night": bot.plays[1], "level": bot.level})
            title = " ".join(filter(None, (how.capitalize(), bot.christmas and night and "Christmas", night and night.removesuffix(", None"))))
            count = f"{s['wins']} won, {s['losses']} lost"
        took = f". This one took {lasted(time.monotonic() - m.started)}" if m and not m.joined else ""
        self._post(bot, how, title, went, count + took)

    def alert(self, bot, what):
        """An account may need you. A lost night has its own post."""
        if what.startswith("lost the night") or not self._wanted("alert"):
            return
        if what.startswith("lost the connection"):
            why = bot._stays_out()
            helps = f"{why[0].upper()}{why[1:]}." if why else "It presses Reconnect by itself."
        elif what.startswith("back in the lobby") and bot.on_its_way():
            helps = "It walks back to the elevator by itself."
        else:
            helps = next((text for begins, text in HELPS.items() if what.startswith(begins)), "")
        self._post(bot, "alert", what[0].upper() + what[1:], helps)

    def look(self):
        """Now and then, while something happens: what each account is doing, for /status."""
        if self._wanted("alert") and time.monotonic() - self.told_at >= OFTEN_S:
            self.told_at, now = time.monotonic(), self._accounts()
            if now != self.told:
                self._queue(None, None)

    # ---- how that gets there
    def _accounts(self):
        return [{"name": f"Account {b.number}", "doing": self._clean(b.state()), "won": b.stats["wins"], "lost": b.stats["losses"],
                 "runs": b.stats["runs"], "wave": b.stats["best_wave"]} for b in sorted(self.accounts(), key=lambda b: b.number)]

    def _clean(self, text):
        """Without the names of your accounts."""
        for b in self.accounts():
            text = re.sub(rf"(?<!\w){re.escape(b.name)}(?!\w)", f"Account {b.number}", text)
        return text

    def _about(self, post):
        self.told, self.told_at = self._accounts(), time.monotonic()
        return json.dumps({"accounts": self.told, "post": post}).encode()

    def _post(self, bot, how, title, text="", foot=""):
        """What it needs is taken now: when its turn comes, the next match may be on."""
        self._queue({"name": f"Account {bot.number}", "how": how, "title": self._clean(title), "text": self._clean(text), "foot": foot}, self._shot(bot))

    @staticmethod
    def _shot(bot):
        """The game as it looks now, without what others say in it. A page it doesn't know can be Roblox's own, with your friends: that
        one is only small, as in a report."""
        if bot.frame is None:
            return None
        zoom = system.zoom(bot.win)
        try:
            return picture(bot.frame, wide=round(bot.frame.shape[1] / FAR / zoom) if bot.screen == "loading" else WIDE, zoom=zoom)
        except (cv2.error, MemoryError):                 # better without one than not at all
            return None

    def _queue(self, post, shot):
        with self.lock:
            self.waiting.append((self._about(post), shot))
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:
            with self.lock:
                if not self.waiting:
                    self.busy = False
                    return
                about, shot = self.waiting.popleft()
            try:
                why = self._try(about, shot, [*PAUSES])
            except Exception as ex:                      # only what kind of mistake
                why = type(ex).__name__
            if why and not self.fails:
                self.log("", f"couldn't tell the Discord bot: {why}")
            self.fails = bool(why)

    def _try(self, about, shot, pauses):
        """Sends one, and tries again after each of those pauses if that could help. Why it didn't get there, or None."""
        waits = 0
        while True:
            key = self.cfg["bot_key"]
            if not key:
                return None                              # you have ended that meanwhile
            try:
                status, _, later = self._ask("sent", key, {"about": about, **({"picture": shot} if shot else {})})
            except OSError:
                status, later, why = 0, 0, "it can't be reached"
            else:
                why = f"error {status}"
            if status == 204:
                return None
            if status == 410:
                self._forget(key)
                return None
            if status in (429, 503) and waits < WAITS:
                waits += 1
                time.sleep(min(LONGEST, max(1.0, later)))
                continue
            if 400 <= status < 500 or not pauses:        # the same would be wrong with it the next time
                return why
            time.sleep(pauses.pop(0))

    def _forget(self, key):
        """There is no such link any more. Unless you have made another one meanwhile, there is none now."""
        if self.cfg["bot_key"] == key:
            self.cfg["bot_key"], self.went = "", GONE
            self._save()
            self.log("", "the Discord bot can't write to you any more, or you have typed /unlink. Under Settings you can link it again")

    @staticmethod
    def _ask(what, key="", parts=None):
        """(what the bot answers as a number, and in words, how many seconds to wait if it says so)"""
        body, kind = _pack(parts) if parts else (b"", "text/plain")
        ask = urllib.request.Request(ADDRESS + what, body, {"Content-Type": kind, "User-Agent": AGENT, **({"Authorization": f"Bearer {key}"} if key else {})})
        try:
            with urllib.request.urlopen(ask, timeout=30, context=trusted()) as got:
                return got.status, got.read(10_000).decode("utf-8", "replace"), 0.0
        except urllib.error.HTTPError as ex:
            later = ex.headers.get("Retry-After") or ""
            return ex.code, "", float(later) if later.isdigit() else 0.0
