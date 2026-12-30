"""Posts to a Discord channel of yours: how each match went, and when an account may need you. For that you paste the link of a webhook of
that channel. Whoever has this link can post there, so it stays in the settings on this computer: it is never in the log, in a report or
in the window. Nothing here can read anything on Discord."""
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

LINKS = "https://discord.com/api/webhooks/"              # how such a link begins once it is in the settings,
HOOKS = "https://discord.com/api/v10/webhooks/"          # and where that gets posted: without a version Discord takes its oldest
LINK = re.compile(r"https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d{10,25})/([\w-]{20,200})"
                  r"(?:\?(?:[^\s?#]*&)?(thread_id=\d+))?", re.ASCII)
AGENT = f"DiscordBot (https://github.com/legomaster188/fntd-looter, {__version__})"          # the form that Discord wants
POSTS = "", "problems", "all"           # what it posts: nothing, only lost nights and what may need you, or every match
MOST = 20                               # posts that wait while Discord can't be reached. More would push out the oldest
PAUSES = 5, 30                          # seconds until it tries the same one again
WAITS = 5                               # so often it waits when Discord wants to be left alone for a moment
COLOURS = {"won": 0x2E9E5B, "lost": 0xDC3D43, "run": 0x1677E6, "alert": 0xFFB224}
SENDING = "Sending..."
WORKS = "Sent. Have a look at your channel."
FAILS = "That didn't work. Check your internet and try again."
UNKNOWN = "Discord doesn't know that webhook any more. Make a new one and paste its link."
FORUM = "That webhook belongs to a forum. Make one in a normal text channel."
SAYS = {10015: UNKNOWN, 50027: UNKNOWN, 220001: FORUM}   # the numbers of what Discord says
HELLO = "The webhook works"
PROMISE = {"all": "After every match there is a post here, and one when an account may need you.",
           "problems": "There is a post here when a night was lost, and when an account may need you."}
WALK = "Walk into an elevator, it takes over from there."
# How what is wrong begins, and what you can do then
HELPS = {"back in the lobby": WALK, "couldn't tell where": WALK, "couldn't get into": WALK,
         "couldn't pick": "Pick the night in the game yourself, then it goes on.", "picking the night": "Pick the night in the game yourself, then it goes on.",
         "the game is frozen": "Close Roblox and join again.", "Roblox asks": "Answer it in the game window, then it goes on.",
         "one of Roblox's": "Close it in the game window, then it goes on.", "its Roblox window": "Open the game again.",
         "can't read the money": "Is something on top of the money in the game?"}


def link_in(text):
    """The link of a webhook that is in that text, or "". It is put together anew, so what gets posted can't go anywhere else."""
    found = LINK.search(text)
    return f"{LINKS}{found[1]}/{found[2]}" + (f"?{found[3]}" if found[3] else "") if found else ""


def lasted(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if minutes >= 60 else f"{minutes}:{seconds:02}"


class Webhook:
    """Posts from a thread of its own, because playing never waits for Discord."""

    def __init__(self, cfg, log):
        self.cfg, self.log = cfg, log
        self.waiting, self.busy, self.lock = deque(maxlen=MOST), False, threading.Lock()
        self.fails = False                     # whether the last one didn't get there. That is said once, until one does again
        self.says = ""                         # how it went with the one to try it out

    # ---- what there is to tell
    def _wanted(self, how):
        """Whether that gets posted: it is one of what you want to know, and there is a webhook."""
        return self.cfg["discord"] in (POSTS[1:] if how in ("lost", "alert") else POSTS[2:]) and bool(link_in(self.cfg["webhook"]))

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

    def greet(self):
        """Posts something so that you see whether it works. says: how that went."""
        self.says = SENDING

        def go():
            why = self._try({"title": HELLO, "description": PROMISE.get(self.cfg["discord"], ""), "color": COLOURS["won"]}, None, ())
            self.says = WORKS if why is None else why if why in SAYS.values() else FAILS
        threading.Thread(target=go, daemon=True).start()

    # ---- how that gets there
    def _post(self, bot, how, title, text="", foot=""):
        """Puts one in the queue. What it needs is taken now: when its turn comes, the next match may be on."""
        embed = {"author": {"name": bot.name[:200]}, "title": title[:200], "color": COLOURS[how]}
        embed.update({"description": text[:2000]} if text else {}, **({"footer": {"text": foot}} if foot else {}))
        shot = self._shot(bot)
        if shot:
            embed["image"] = {"url": "attachment://game.jpg"}
        with self.lock:
            self.waiting.append((embed, shot))
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self._work, daemon=True).start()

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

    def _work(self):
        while True:
            with self.lock:
                if not self.waiting:
                    self.busy = False
                    return
                embed, shot = self.waiting.popleft()
            why = self._try(embed, shot, PAUSES)
            if why and why != UNKNOWN and not self.fails:
                self.log("", f"couldn't post to Discord: {why}")
            self.fails = bool(why)

    def _try(self, embed, shot, pauses):
        """Posts one, and tries again after each of those pauses if that could help. Why it didn't get there, or None."""
        try:
            return self._send(embed, shot, [*pauses])
        except Exception as ex:                          # only what kind of mistake: the link can be in what it says
            return type(ex).__name__

    def _send(self, embed, shot, pauses):
        link = link_in(self.cfg["webhook"])
        if not link:
            return UNKNOWN
        parts = {"payload_json": json.dumps({"embeds": [embed], "allowed_mentions": {"parse": []}}).encode(), **({"files[0]": shot} if shot else {})}
        body, kind = _pack(parts, {"files[0]": "game.jpg"})
        address, _, thread = link.partition("?")
        ask = urllib.request.Request(f"{address.replace(LINKS, HOOKS)}?wait=true{'&' * bool(thread)}{thread}", body,
                                     {"Content-Type": kind, "User-Agent": AGENT})
        waits = 0
        while True:
            try:
                with urllib.request.urlopen(ask, timeout=30, context=trusted()):
                    return None
            except urllib.error.HTTPError as ex:
                said = self._said(ex)
                if ex.code == 429 and waits < WAITS:     # too many at once. It says how long it wants to be left alone
                    waits += 1
                    time.sleep(max(1.0, said.get("retry_after") or 30))
                    continue
                why = SAYS.get(said.get("code"), f"error {ex.code}")
                if why == UNKNOWN:
                    self._forget(link)
                if ex.code < 500:                        # the same would be wrong with it the next time
                    return why
            except OSError:
                why = "it can't be reached"
            if not pauses:
                return why
            time.sleep(pauses.pop(0))

    @staticmethod
    def _said(ex):
        """What Discord has answered. Something else may have, like the filter of a school. Then it is nothing."""
        try:
            said = json.loads(ex.read(10_000))
            return said if isinstance(said, dict) else {}
        except (OSError, ValueError):
            return {}

    def _forget(self, link):
        """That webhook is gone. Unless you have pasted another link meanwhile, there is none now."""
        if self.cfg["webhook"] == link:
            self.cfg["webhook"], self.says = "", UNKNOWN
            try:
                config.save(self.cfg)
            except OSError:
                pass                                     # then it finds that out again the next time
            self.log("", "Discord doesn't know the webhook any more, so nothing is posted there until you paste a new link under Settings")
