"""The macro on a phone, as the app around it knows it. The app calls what is here from threads of its own, and only gets texts, numbers
and JSON back. What the macro needs from the app goes the other way, through the `bridge`, see android.py."""
import json
import sys
import threading
import time
import uuid

import cv2

from . import android, config, layout, system
from .inputs import YOURS
from .picker import LEVELS, NIGHTS, name_of
from .reports import Reports, smear
from .runner import Runner

CHOICES = {"game": [1, 2], "night": list(range(1, NIGHTS + 1)), "level": list(LEVELS), "slots": list("123456")}
SWITCHES = "upgrade", "speed", "reports"
SAYS = {"Minimized": "Open Roblox", "In the lobby": "Walk into an elevator", "Pick a night": "Can't pick that night"}
ENDLESS, WAITS, COVERED = "No Endless on phones yet", "Waits for you", "Waits: something is in front"

NAMELESS = "match", "end", "choose", "lobby"             # the screens that nobody's vote is on
SURE_S = 0.5                            # so long after a picture it is known whether something else was about to come up on it
TIMED = 40                              # after so many looks at a match the log says how long they take here
STACK = 8 << 20                         # bytes for each thread. A phone gives them a lot less than Python is used to

runner = bot = cfg = mail = None
about = ""                              # the versions, and which phone this is
told = None                             # what the bar got to know last
wake = threading.Event()                # you have pressed START


class Player(Runner):
    """It takes no pictures while it doesn't play, and tells the bar what it does."""

    def __init__(self, *args):
        super().__init__(*args)
        self.times = []                 # how long the first looks at a match took

    def _look(self, b):
        super()._look(b)
        if b.screen == "match" and len(self.times) < TIMED:
            self.times.append(b.took[-1])
            if len(self.times) == TIMED:
                log("", f"a look at a match takes {sorted(self.times)[TIMED // 2]:.2f} s on this phone")

    def turn(self):
        if self.running:
            super().turn()
            _first_night()
        elif self.awake:
            self.awake = False
            system.stay_awake(False)
        tell()
        if not self.running and not self.stop_flag:
            wake.wait()
            wake.clear()


class Mail(Reports):
    """The log in a report is the one of the app, and its pictures show no names and nothing of other apps."""

    def _computer(self):
        return about

    def _heard(self):
        return [android.bridge.log()]

    def _parts(self, what, bot, more):
        match = bot and (bot.match or bot.last)
        return {**super()._parts(what, bot, more), "screen": bot.screen if bot else None, "since": match.started if match else 0.0}

    def _send(self, parts):
        time.sleep(SURE_S)
        screen, since, img, before = parts.pop("screen"), parts.pop("since"), parts["picture"], parts["before"]
        parts["picture"] = _for_others(img, layout.now.names + (() if screen in NAMELESS else layout.now.votes), android.others_on(img))
        played, sides = before if isinstance(before, tuple) else (before, [])
        others = android.others_on(played)
        parts["before"] = before = _for_others(played, layout.now.names, others)
        if sides and before is not None and android.changed_at + android.SLIDES_S < since:     # when those were taken isn't known, so they only
            small = sides[0].shape[1] / played.shape[1]                                        # count if nothing has come up in all of that match
            parts["before"] = before, [_for_others(one, layout.now.names, others, small) for one in sides]
        return super()._send(parts)


def _for_others(img, areas, others, small=1.0):
    """A copy of a picture in which nothing can be read in these areas, and other apps are black. None if nobody can tell where those are.
    small: how large the picture is by now. The others are in pixels of the full one."""
    if others is None:
        return None
    (h, w), img = img.shape[:2], img.copy()
    for one in others:
        x0, y0, x1, y1 = (max(0, round(at * small)) for at in one)
        img[y0:y1, x0:x1] = 0
    for x0, y0, x1, y1 in areas:
        smear(img[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)], small)
    return img


def _first_night():
    """Also a good night is reported once for each version: that shows how it goes on other phones."""
    version, s = about.split(",")[0], bot.stats
    if s["wins"] + s["losses"] and cfg["reports"] and cfg.get("first_night") != version:
        cfg["first_night"] = version
        _save()
        mail.wrong(f"the first night of {version}: {'won' if s['wins'] else 'lost'}", bot)


def begin(bridge, phone, thread=True):
    """The app is there, and this is what it hands over. Only the first time counts."""
    global runner, bot, cfg, mail, about
    if runner is not None:
        return
    cv2.setNumThreads(1)                # more take half as much again of the processor and aren't faster
    sys.setswitchinterval(0.001)        # so the page and the bar don't have to wait for it
    threading.stack_size(STACK)
    android.begin(bridge)
    cfg, about = config.load(), phone
    if not cfg["copy"]:
        cfg["copy"] = uuid.uuid4().hex[:4]
        _save()
    playing, mail = Player(cfg, log), Mail(cfg, log)
    playing.wrong = mail.wrong
    playing.refresh()
    bot, runner = playing.bots[android.GAME.hwnd], playing
    if thread:
        runner.start()


def end():
    """For the tests: nothing goes on after them."""
    if runner is not None:
        runner.running, runner.stop_flag = False, True
        wake.set()
        if runner.is_alive():
            runner.join(5)


def log(who, text):
    """There is only one account here, so its name says nothing."""
    android.bridge.note(text)


# ---- the bar
def play(on):
    """START or STOP. Whether it plays then."""
    if runner.running != on:
        if on:
            runner.refresh()
        runner.toggle()
        wake.set()
        tell()
    return runner.running


def doing():
    """What it is doing, in few words: the bar is small."""
    if not runner.running:
        return ""
    if runner.hands.waits():
        return WAITS if runner.hands.why == YOURS else COVERED
    if bot.screen == "choose" and bot._on_endless() or bot.screen == "match" and bot.match is not None and bot.match.endless:
        return ENDLESS
    state = bot.state()
    return SAYS.get(state, state)


def tell():
    """Tells the bar, if there is something new."""
    global told
    now = doing(), runner.running
    if now != told:
        told = now
        android.bridge.show(*now)


# ---- the page
def state():
    return json.dumps({"running": runner.running, "text": doing(), "wins": bot.stats["wins"], "losses": bot.stats["losses"],
                       "night": name_of(config.night_of(cfg))})


def settings():
    return json.dumps({**config.night_of(cfg), **{name: cfg[name] for name in ("slots", *SWITCHES)}, "choices": CHOICES})


def change(name, value):
    """Something was chosen on the page. value: JSON. What it can't be changes nothing. Gives all of the settings back."""
    try:
        new = json.loads(value)
    except ValueError:
        return settings()
    if name in ("game", "night", "level") and any(new == one and type(new) is type(one) for one in CHOICES[name]):
        cfg["night"] = {**config.night_of(cfg), name: new}
    elif name == "slots" and isinstance(new, list) and all(one in CHOICES[name] for one in new):
        cfg[name] = sorted(set(new))
    elif name in SWITCHES and isinstance(new, bool):
        cfg[name] = new
    else:
        return settings()
    _save()
    return settings()


def _save():
    try:
        config.save(cfg)
    except OSError as ex:                                # it counts all the same, until the app is closed
        log("", f"couldn't save the settings: {ex}")


# ---- reports
def report(what):
    """Sends one now. Whether it has arrived."""
    return mail.send(what, bot)


def wrong(what):
    """Something went wrong in the app. That goes out if you have agreed to it."""
    mail.wrong(what, bot)
