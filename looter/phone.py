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

from . import android, config, enchant, layout, lobby, system
from .inputs import YOURS
from .picker import LEVELS, NIGHTS, name_of
from .reports import FAR, WIDE, Reports, smear
from .runner import NEEDS_YOU, Runner, trouble
from .vision import ASSETS

CHOICES = {"game": [1, 2], "night": list(range(1, NIGHTS + 1)), "level": list(LEVELS), "slots": list("123456"), "endless_slots": list("123456"),
           "endless_end": [50, 75, 100, 125, 150, 0],           # 0: never. The last present comes at wave 150
           "enchants": sorted(list(enchant.CHANCES)[:9]) + list(enchant.CHANCES)[9:], "enchant_souls": [25, 50, 100, 250, 500, 0],           # 0: all of them
           "lift": ["", *lobby.WAYS]}                           # empty: the one it played in last
LISTS = "slots", "endless_slots", "enchants"
COUNTS = "wins", "losses", "runs", "best_wave"
SWITCHES = "upgrade", "speed", "faster", "elevator", "reconnect", "naughty", "reports"
SAYS = {"Minimized": "Open the game", "Can't see it": "Can't see the game", "In the lobby": "Walk into an elevator",
        "Pick a night": "Can't pick that night"}
WAITS, COVERED = "Waits for you", "Waits: something is in front"
NO_UNIT, DEAR = "Can't place units: see the app", "Waits for money"         # it would say "Wave 5 of 15" for a whole night
ASKS = "A question: see the app"        # nobody has said yes or no to reports, and a night is over
MISTAKE, BAD_S = "A mistake: see the app", 30           # every turn has ended in one for so long. What it says otherwise is from before that
# What to do, by how the text on the bar begins. That has no room for it, so the page says it
TO_DO = {"A mistake": "This app does something wrong again and again. Press STOP and then START on its bar. If that doesn't help, press Send a report.",
         "Can't see the money": "Is something on top of the money in the game? Move it away.",
         "Can't see the game": "Leave the game open. If that goes on, restart the phone.",
         "Walk into an elevator": "The game is in the lobby, and no night begins until you do.",
         "Can't pick": "Pick it in the game yourself, then it goes on. If that doesn't work there either, choose another night here.",
         "Can't place": "Is something on top of the units' cards in the game, or did you walk away from where the night begins? If not, press Send a report.",
         "Waits for money": "A cheaper unit in one of the slots would help.",
         "Can't reconnect": "Check your internet, then join the game again.",
         "Disconnected": "The game says why. Most often you can just join again.",
         "Roblox": "Answer it in the game, then it goes on.",
         "Stuck": "Have a look at the game: is something in the way? If not, press Send a report.",
         "Lost the last": "Choose an easier night here, or bring stronger units.",
         "Choose an enchant": "Press Auto enchant here and choose the ones you want. Then open the Enchant page again, and press STOP and START on the bar.",
         "Choose a unit": "Choose the unit on the Enchant page first, and press STOP and START on the bar while it is there.",
         "ENCHANT does": "Is something on top of that button? If not, press Send a report.",
         "The game rolls": "Its own auto enchant is on. To roll with this app, press STOP ENCHANTING there, and then STOP and START on the bar.",
         "Can't read": "Is something on top of the Enchant page, like the chat? If not, it may be new to this app: press Send a report.",
         "Press YES": "Then press STOP and START on the bar. And please press Send a report, so that it can do that itself."}

LIST = ((0, 0.65, 0.42, 1),)            # so much further down than those of the game there are names in Roblox's own menu
NAMELESS = "match", "end", "choose", "lobby"             # the screens that nobody's vote is on
DAY_S = 24 * 3600
UNSAID = "can't read the money", "the wave hasn't changed for 5 minutes", "the game doesn't react to clicks"          # the log has no line of its own for these
SURE_S = 0.5                            # so long after a picture it is known whether something else was about to come up on it
TIMED = 40                              # after so many looks at a match, and at the lobby, the log says how long they take here
LOBBY_S = 2.5                           # so far apart are its looks at the lobby. Then it knows within three seconds that you are in an elevator. On its
#                                         way there it looks as often as in a match
ODD, OTHER = ("loading", "question"), 8  # what it takes a page for that it doesn't know, and how much the colours of two of them differ at least
TABLET, OWN = 600, "maybe Roblox's own page"     # from so many points on (its shorter side) Roblox shows its own pages sideways as well, with your friends on them
LONG_S = 60                             # none of the game's own pages that it doesn't know is there for so long
STACK = 8 << 20                         # bytes for each thread. A phone gives them a lot less than Python is used to

runner = bot = cfg = mail = None
about = ""                              # the versions, and which phone this is
told = None                             # what the bar got to know last
todo = ""                               # what was wrong when it saw the game last, and what you can do about it
wake = threading.Event()                # you have pressed START
by_itself = False                       # or nobody has: Android had closed the app, and it goes on


class Player(Runner):
    """It takes no pictures while it doesn't play, and tells the bar what it does."""

    def __init__(self, *args):
        super().__init__(*args)
        self.times = {"match": [], "lobby": []}          # how long the first looks at these took
        self.on = None                  # the screen that the log says it is on
        self.seen, self.last_at = deque(maxlen=3), 0.0          # its last pictures for a report that is sent from the app's page: (when, it, which screen)
        self.odd, self.few = deque(maxlen=4), None              # the last pages it didn't know: (the picture, that very small, when). few: that of its last look
        self.game = False               # whether it has seen a page of the game since that came to the front
        self.saw = False                # whether it has seen a match, or the end of one, since START
        self.bad, self.bad_at = 0, None         # how many mistakes there were, and since when no turn went by without one

    def shows(self, b):
        """The screen for a report. A tablet can show a page there that isn't the game's, and nobody else needs to read that."""
        return OWN if b.screen in ODD and not self.game and min(android.GAME.size) / android.point() >= TABLET else b.screen

    def _look(self, b):
        super()._look(b)
        self.game = b.screen not in ("none", "hidden", "error") and (self.game and time.monotonic() - b.since < LONG_S or b.screen not in ODD)
        if b.frame is not None:
            self.last_at = android.last_at
            if not self.seen or self.last_at - self.seen[-1][0] >= android.SLIDES_S:
                self.seen.append((self.last_at, b.frame, self.shows(b)))
        few = cv2.resize(b.frame, (32, 18), interpolation=cv2.INTER_AREA).astype(np.int16) if b.frame is not None and b.screen in ODD else None
        still = few is not None and self.few is not None and np.abs(few - self.few).mean() < OTHER / 2       # not one that is just coming or going
        if still and self.shows(b) != OWN and few.std() > OTHER and (not self.odd or np.abs(few - self.odd[-1][1]).mean() > OTHER):
            self.odd.append((b.frame, few, time.monotonic()))
        self.few = few
        on = "one of Roblox's own pages, so it waits until you open the game" if android.upright else b.screen
        if on != self.on and b.dark is None and time.monotonic() - b.since > 1:     # not one that is only there for a moment
            self.on = on
            log("", f"the screen is: {on}")
        times = self.times.get(b.screen)
        if times is not None and len(times) < TIMED:
            times.append(b.took[-1])
            if len(times) == TIMED:
                log("", f"a look at {'a match' if b.screen == 'match' else 'the lobby'} takes {sorted(times)[TIMED // 2]:.2f} s on this phone")

    def pause(self):
        """In the lobby nothing goes on until you walk into an elevator, and that can take until the morning."""
        pause, goes = super().pause(), bot.way and bot.way.spot and bot.on_its_way()
        return max(pause, LOBBY_S - self.looking) if self.running and bot.screen == "lobby" and not goes else pause

    def _step(self, b):
        tell()                          # it goes on now, and that can take some seconds. Until then the bar would say that it waits
        return super()._step(b)

    def failed(self, what, ex, b=None):
        """A report that is sent by hand has nothing but the log, so that says where it was as well, once."""
        many = len(self.failures)
        self.bad += 1
        super().failed(what, ex, b)
        if len(self.failures) > many:
            log("", "".join(traceback.format_exception(ex)).rstrip())

    def _check(self, b):
        """When it has seen nothing more of a match since START, you have left that yourself, and then the lobby is no problem."""
        self.saw = self.saw or b.screen in ("match", "end")
        if b.screen == "lobby" and not self.saw:
            b.last = None
        super()._check(b)
        if self.running and b.trouble in UNSAID:        # else only a report would tell it, and those can be switched off
            b.say_once(b.trouble, b.trouble.replace("clicks", "taps"))

    def turn(self):
        if self.running:
            bad = self.bad
            try:
                super().turn()
                _first_night()
                _keep_count()
            except Exception as ex:     # the bar has to say that, too
                self.failed("round", ex)
                time.sleep(1)
            self.bad_at = None if self.bad == bad else self.bad_at or time.monotonic()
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
        self.missed = None              # here the pages that it didn't know go along without names and other apps, see _shown()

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
            parts["before"] = match.tried, (), None
        return {**parts, "screen": runner.shows(bot) if bot else None, "since": match.started if match else 0.0}

    def _deliver(self, parts):
        for pause in self.TRIES:
            time.sleep(pause)
            if pause and not self.cfg["reports"]:        # you have said No meanwhile
                break
            if self._send(dict(parts)):
                return True
            if getattr(self.why, "code", 0) == 429:      # the receiver has enough of them
                break
        return False

    def _send(self, parts):
        time.sleep(SURE_S)
        plain = {name: parts[name] for name in ("what", "about", "log")}
        try:
            sent = super()._send(self._shown(dict(parts)))
        except Exception as ex:
            self.why, sent = ex, False
        if not sent and (not isinstance(self.why, OSError) or getattr(self.why, "code", 0) == 413):       # a mistake of its own with the pictures, or
            # they are too large for the receiver: so it goes without them
            sent = super()._send({**plain, "log": "\n".join((plain["log"], *traceback.format_exception(self.why)))})
        if not sent:
            log("", f"couldn't send the report: {self.why}")
            return False
        for kept, what, _ in _firsts():
            if parts["what"].startswith(what):
                cfg[kept] = about.split(",")[0]
                _save()
        return True

    def _shown(self, parts):
        """With its pictures as others may see them."""
        screen, since = parts.pop("screen"), parts.pop("since")
        (img, _, _, wide, _), (played, sides, row, *_) = parts.pop("picture", [None] * 5), parts.pop("before", [None, (), None])
        if android.others_on(img) is None:      # the app's page is in front by now, and the last picture can show the game going away: so an older one
            at, img, screen = next((one for one in list(runner.seen)[::-1] if runner.last_at - one[0] >= 2 * android.SLIDES_S
                                    and android.others_on(one[1]) is not None), (0, None, screen))
            wide = WIDE
            parts["about"] += f", the picture is {time.monotonic() - at:.0f} s old and shows: {screen}" if img is not None else ""
        areas = ((0, 0, 1, 1),) if screen == OWN else layout.now.names + (() if screen in NAMELESS else layout.now.votes) + (LIST if screen in ODD else ())
        img = _for_others(img, areas, android.others_on(img))
        if img is not None:
            parts["picture"] = img, (), None, img.shape[1] // FAR if screen == "loading" else wide
        others = android.others_on(played)
        before = _for_others(played, layout.now.names, others)
        if before is None or android.changed_at + android.SLIDES_S >= since:         # when those were taken isn't known, so they only count if
            sides, row = [], None                                                    # nothing has come up in all of that match
        sides = [_for_others(one, layout.now.names, others, one.shape[1] / played.shape[1]) for one in sides]
        pages = list(runner.odd)
        odd = [_for_others(one, layout.now.names + layout.now.votes + LIST, android.others_on(one)) for one, *_ in pages]
        if odd := [one for one in odd if one is not None]:                           # below it, a third as large
            parts["about"] += f", {len(odd)} pages it didn't know, the last one {(time.monotonic() - pages[-1][2]) / 60:.0f} minutes ago"
            before = np.zeros_like(odd[0]) if before is None else before
            sides += [cv2.resize(one, (sides or odd)[0].shape[1::-1], interpolation=cv2.INTER_AREA) for one in odd]
        if before is not None:
            parts["before"] = before, sides, None if others else row                 # where the row was isn't known
        return parts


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
    now, nears = {name: bot.stats[name] for name in (*COUNTS, "lost_in_a_row")}, [[*night, *how] for night, how in bot.nears.items()]
    if (cfg.get("counted"), cfg.get("nears")) != (now, nears):
        cfg["counted"], cfg["nears"] = now, nears
        _save()


def _firsts():
    """What is reported once for each version: (where the settings keep that, how the report begins, how it went or None)."""
    app, s, way = about.split(",")[0], bot.stats, bot.way
    return (("first_night", f"the first night of {app}: ", "won" if s["wins"] else "lost" if s["losses"] else None),
            ("first_run", f"the first run on Endless of {app}: ", f"wave {s['best_wave']}" if s["runs"] else None),
            *((f"first_way_{kind}", f"the first way to an elevator for {name} of {app}: ", "in it" if way and way.kind == kind and way.inside is not None else None)
              for kind, name in lobby.NAMES.items()))


def _first_night():
    """Also a good night is reported once for each version, a run on Endless, and that it got into an elevator of each kind: that shows how it goes
    on other phones."""
    for kept, what, how in _firsts():
        if how and cfg["reports"] and cfg.get(kept) != about.split(",")[0]:
            mail.wrong(what + how, bot)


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
    global by_itself
    if runner.running != on:
        if on:                          # it hasn't looked since STOP
            runner.refresh()
            runner.saw, runner.game, runner.bad_at = False, False, None
            runner.failures.clear()     # the log has to say again where a mistake is: what it said days ago is in no report any more
            bot.screen, bot.since, bot.page, bot.dark, bot.trouble = "none", time.monotonic(), None, None, None
        runner.toggle()
        bot.begins = 0 if by_itself else bot.begins
        wake.set()
        tell()
    by_itself = False
    return runner.running


def again():
    """Android had closed the app in the middle of a night, and now it goes on. So it counts on, too. Only an Enchant page is left alone: that is
    for when you press START, and it would spend as many Souls once more."""
    global by_itself
    bot.stats.update(cfg.get("counted") or {})
    bot.nears.update({(name, level): how for name, level, *how in cfg.get("nears") or ()})          # else each time it would try anew what went wrong
    by_itself = True


def doing():
    """What it is doing, in few words: the bar is small."""
    if not runner.running:
        return ASKS if cfg["reports"] is None and any(bot.stats[name] for name in COUNTS) else ""
    if runner.bad_at and time.monotonic() - runner.bad_at > BAD_S:
        return MISTAKE
    if runner.hands.waits():
        return WAITS if runner.hands.why == YOURS else COVERED
    state = bot.state()
    if bot.screen not in ("hidden", "lobby") and not state.startswith(NEEDS_YOU):
        wrong, why = trouble(bot), _without_units()
        state = why if why and (wrong or "Lost").startswith("Lost") else wrong or state         # why they get lost says more than how many
    return state if bot.on_its_way() else SAYS.get(state, state)


def _without_units():
    """Why no unit is down yet, or None."""
    m = bot.match if bot.screen == "match" else None
    if m is None or m.units:
        return None
    return NO_UNIT if m.no_unit() and (m.wave or 0) > 1 else DEAR if m.dear > (m.money or 0) else None


def tell():
    """Tells the bar, if there is something new."""
    global told, todo
    now = doing(), runner.running
    if runner.running and bot.screen != "hidden" and not runner.hands.waits():           # else you may have opened the page to read this
        todo = next((f"{now[0].partition(':')[0]}. {what}" for begins, what in TO_DO.items() if now[0].startswith(begins)), "")
    if now != told:
        told = now
        android.bridge.show(*now)


# ---- the page
def state():
    return json.dumps({"running": runner.running, "text": doing(), "todo": todo, **{name: bot.stats[name] for name in COUNTS},
                       "night": name_of(config.night_of(cfg))})


def guide(want):
    """What is known about the night that was chosen, and with which units it was won, or "" twice. On a PC all of them are in the Night guide."""
    try:
        nights = {(n["game"], n["night"]): n for n in json.loads((ASSETS.parent / "data" / "nights.json").read_text(encoding="utf-8"))["nights"]}
    except (OSError, ValueError):
        return "", ""
    says, won, n = [], "", nights.get((want["game"], want["night"]))
    if n:
        win, hour, setups = n.get("secs_fast"), (n.get("tokens_per_hour") or {}).get("fast"), n.get("setups") or []
        says.append(f"Boss: {n['boss']}. A win pays {n['tokens'][want['level']]} tokens" + (f" and takes about {win / 60:.0f} minutes at 1.5x speed." if win else "."))
        if hour:
            says[-1] += f" On Easy that is about {hour:,} tokens an hour."
        if setups:
            units = ", ".join(f"{u['count']} {u['name']}" for u in max(setups, key=lambda one: one["wins"])["units"])
            won = f"Game {want['game']}, Night {want['night']} was won most often with {units}. You don't need those units."
    n = nights.get((799 + want["game"], want["night"]))       # those of Christmas have the same numbers
    if n:
        says.append(f"At Christmas: the boss is {n['boss']}, and a win pays {n['tokens'][want['level']]} tokens.")
    return "\n".join(says), won


def settings():
    night = config.night_of(cfg)
    about, won = guide(night)
    return json.dumps({**night, **{name: cfg[name] for name in (*LISTS, "endless_end", "enchant_souls", "lift", *SWITCHES)}, "choices": CHOICES,
                       "guide": about, "won": won, "takes": enchant.advice(cfg["enchants"])})


def change(name, value):
    """Something was chosen on the page. value: JSON. What it can't be changes nothing. Gives all of the settings back."""
    try:
        new = json.loads(value)
    except ValueError:
        return settings()
    one_of = any(new == one and type(new) is type(one) for one in CHOICES.get(name, ()))
    if name in ("game", "night", "level") and one_of:
        cfg["night"] = {**config.night_of(cfg), name: new}
    elif name in ("endless_end", "enchant_souls", "lift") and one_of:
        cfg[name] = new
    elif name in LISTS and isinstance(new, list) and all(one in CHOICES[name] for one in new):
        cfg[name] = [one for one in (enchant.CHANCES if name == "enchants" else CHOICES[name]) if one in new]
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
