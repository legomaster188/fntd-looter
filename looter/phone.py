"""The macro on a phone, as the app around it knows it. The app calls what is here from threads of its own, and only gets texts, numbers
and JSON back. What the macro needs from the app goes the other way, through the `bridge`, see android.py."""
import json
import sys
import threading
import time
import traceback
import uuid
from collections import deque

import cv2
import numpy as np

from . import android, config, layout, system
from .inputs import YOURS
from .picker import LEVELS, NIGHTS, name_of
from .reports import Reports, smear
from .runner import NEEDS_YOU, Runner, trouble

CHOICES = {"game": [1, 2], "night": list(range(1, NIGHTS + 1)), "level": list(LEVELS), "slots": list("123456")}
SWITCHES = "upgrade", "speed", "reports"
SAYS = {"Minimized": "Open the game", "Can't see it": "Can't see the game", "In the lobby": "Walk into an elevator",
        "Pick a night": "Can't pick that night"}
ENDLESS, WAITS, COVERED = "No Endless on phones yet", "Waits for you", "Waits: something is in front"
ASKS = "A question: see the app"        # nobody has said yes or no to reports, and a night is over

NAMELESS = "match", "end", "choose", "lobby"             # the screens that nobody's vote is on
DAY_S = 24 * 3600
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
        self.on = None                  # the screen that the log says it is on
        self.seen, self.last_at = deque(maxlen=3), 0.0          # its last pictures for a report that is sent from the app's page: (when, it, which screen)
        self.saw = False                # whether it has seen a match, or the end of one, since START

    def _look(self, b):
        super()._look(b)
        if b.frame is not None:
            self.last_at = android.last_at
            if not self.seen or self.last_at - self.seen[-1][0] >= android.SLIDES_S:
                self.seen.append((self.last_at, b.frame, b.screen))
        if b.screen != self.on and time.monotonic() - b.since > 1:                  # not one that is only there for a moment
            self.on = b.screen
            log("", f"the screen is: {b.screen}")
        if b.screen == "match" and len(self.times) < TIMED:
            self.times.append(b.took[-1])
            if len(self.times) == TIMED:
                log("", f"a look at a match takes {sorted(self.times)[TIMED // 2]:.2f} s on this phone")

    def failed(self, what, ex, b=None):
        """A report that is sent by hand has nothing but the log, so that says where it was as well, once."""
        many = len(self.failures)
        super().failed(what, ex, b)
        if len(self.failures) > many:
            log("", "".join(traceback.format_exception(ex)).rstrip())

    def _check(self, b):
        """When it has seen nothing more of a match since START, you have left that yourself, and then the lobby is no problem."""
        self.saw = self.saw or b.screen in ("match", "end")
        if b.screen == "lobby" and not self.saw:
            b.last = None
        super()._check(b)

    def turn(self):
        if self.running:
            super().turn()
            _first_night()
            _keep_count()
        elif self.awake:
            self.awake = False
            system.stay_awake(False)
        tell()
        if not self.running and not self.stop_flag:
            wake.wait()
            wake.clear()


class Mail(Reports):
    """The log in a report is the one of the app, and its pictures show no names and nothing of other apps."""
    TRIES = 0, 60, 900                  # a phone is without internet for a moment more often than a PC, and at night nobody is there to send it
    day = -DAY_S                        # since when it counts them

    def wrong(self, *more):
        """On a PC they are counted until the app is closed. Here that can be weeks."""
        if time.monotonic() - self.day >= DAY_S:
            self.day, self.count = time.monotonic(), 0
        super().wrong(*more)

    def _computer(self):
        return about

    def _heard(self):
        now, waits, ages = time.monotonic(), *(sorted(one) for one in zip(*(android.pace or [(0, 0)])))
        return [android.bridge.log(), "its last touches:", *(f"{at - now:.0f} s  {what}" for at, what in list(runner.hands.diary)),
                f"it waits {waits[len(waits) // 2]:.2f} s for a picture, which is {ages[len(ages) // 2]:.2f} s old then",
                f"a swipe turns the camera {cfg.get('turn') or '?'} times as far as on the first phone"]

    def _parts(self, what, bot, more):
        match = bot and (bot.match or bot.last)
        parts = super()._parts(what, bot, more)
        if match and not match.units and match.tried is not None:      # that says more than the same match without one in hand
            parts["before"] = match.tried
        return {**parts, "screen": bot.screen if bot else None, "since": match.started if match else 0.0}

    def _deliver(self, parts):
        for pause in self.TRIES:
            time.sleep(pause)
            if self._send(dict(parts)):
                return True
            if getattr(self.why, "code", 0) == 429:      # the receiver has enough of them
                break
        return False

    def _send(self, parts):
        time.sleep(SURE_S)
        screen, since, img, before = parts.pop("screen"), parts.pop("since"), parts["picture"], parts["before"]
        if android.others_on(img) is None:      # the app's page is in front by now, and the last picture can show the game going away: so an older one
            at, img, screen = next((one for one in list(runner.seen)[::-1] if runner.last_at - one[0] >= 2 * android.SLIDES_S
                                    and android.others_on(one[1]) is not None), (0, None, screen))
            parts["about"] += f", the picture is {time.monotonic() - at:.0f} s old and shows: {screen}" if img is not None else ""
        parts["picture"] = _for_others(img, layout.now.names + (() if screen in NAMELESS else layout.now.votes), android.others_on(img))
        played, sides, row = before if isinstance(before, tuple) else (before, [], None)
        others = android.others_on(played)
        parts["before"] = before = _for_others(played, layout.now.names, others)
        if before is not None and android.changed_at + android.SLIDES_S < since:     # when those were taken isn't known, so they only count if
            parts["before"] = (before, [_for_others(one, layout.now.names, others, one.shape[1] / played.shape[1]) for one in sides],
                               None if others else row)      # nothing has come up in all of that match. And where the row was isn't known either
        if not super()._send(parts):
            log("", f"couldn't send the report: {self.why}")
            return False
        if parts["what"].startswith(_first()):
            cfg["first_night"] = about.split(",")[0]
            _save()
        return True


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
    dull, said = img.copy(), _bubbles(img)
    smear(dull, small)
    img[said] = dull[said]
    return img


def _bubbles(img):
    """Where the chat is over somebody's head: on light grey plates. Nothing else in a match is so grey over the size of a word."""
    h, dark, light = len(img), img.min(axis=2), img.max(axis=2)
    plate = ((dark > 185) & (light - dark < 16)).astype(np.float32)
    words = cv2.blur(plate, (max(1, round(0.13 * h)), max(1, round(0.055 * h)))) > 0.35
    return cv2.dilate(words.astype(np.uint8), np.ones((round(0.12 * h) | 1, round(0.34 * h) | 1), np.uint8)) > 0


def _keep_count():
    """For the case that Android closes the app in the middle of a night."""
    now = {name: bot.stats[name] for name in ("wins", "losses", "lost_in_a_row")}
    if cfg.get("counted") != now:
        cfg["counted"] = now
        _save()


def _first():
    return f"the first night of {about.split(',')[0]}: "


def _first_night():
    """Also a good night is reported once for each version: that shows how it goes on other phones."""
    s = bot.stats
    if s["wins"] + s["losses"] and cfg["reports"] and cfg.get("first_night") != about.split(",")[0]:
        mail.wrong(_first() + ("won" if s["wins"] else "lost"), bot)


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
            runner.saw, bot.screen, bot.page, bot.dark = False, "none", None, None       # it hasn't looked since STOP
        runner.toggle()
        wake.set()
        tell()
    return runner.running


def again():
    """Android had closed the app in the middle of a night, and now it goes on. So it counts on, too."""
    bot.stats.update(cfg.get("counted") or {})


def doing():
    """What it is doing, in few words: the bar is small."""
    if not runner.running:
        return ASKS if cfg["reports"] is None and bot.stats["wins"] + bot.stats["losses"] else ""
    if runner.hands.waits():
        return WAITS if runner.hands.why == YOURS else COVERED
    if bot.screen == "choose" and bot.no_nights() or bot.screen == "match" and bot.match is not None and bot.match.endless:
        return ENDLESS
    state = bot.state()
    if bot.screen not in ("hidden", "lobby") and not state.startswith(NEEDS_YOU):
        state = trouble(bot) or state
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
    tell()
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
