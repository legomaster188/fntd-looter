"""One Roblox window's player: looks at its frames (in the background), works out which screen
it is on and what a player would do next. Only when there is something to do does it ask for the mouse.

Match policy (this is how 3,700+ logged nights were won):
  - the first 6 units go down as soon as they can, the dearest affordable one first;
    after that a placement and an upgrade take turns
  - what a unit costs is read off its card. Where that can't be read, trying it shows whether the money is enough
  - a unit that finds no place is tried less and less, and after a few times it is taken to be at its limit. When none of
    them has found one yet, it is the view: then it turns the camera
  - spots: the ones you marked for this map first, then the free spots nearest the enemy path,
    which is learned by watching what moves while the camera stands still
  - a spot is only clicked when the unit's range preview there turns green; a placement or an
    upgrade only counts when the money on the HUD drops
  - the top left corner comes last: Roblox's chat window is there, and a click on it opens the chat
  - every unit is upgraded until it is maxed
  - 1.5x speed on, "Play Again? YES" at the end, Roblox's pop-ups closed, Reconnect when the connection was lost
  - then the night chosen in the app (picker.py), or the clicks you picked your last one with
  - Endless pays nothing special after wave 150 and only ends by losing: at that wave (you can change it)
    every unit is sold, so the run ends and the next one starts
Never: a sale at any other time, the X key, Back To Lobby, Notify Me, anything in a shop."""
import math
import time
from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import system
from .config import night_of
from .picker import Picker, chosen, is_christmas, name_of
from .vision import (REF_H, MoneyReader, PathHeat, PriceReader, Templates, WaveReader, preview_verdict, roblox_box,
                     sell_button, ui_scale, yes_button, yes_place, yes_state)

PLAY_AREA = (0.07, 0.19, 0.93, 0.805)  # where spots may go (clear of the HUD and the hotbar)
GRID = (14, 9)                          # candidate spots across x, y
LOW, YOU = 0.60, (0.40, 0.60)           # further down than that, the middle isn't free: you stand there, over the hotbar
MIN_GAP = 0.055                         # fraction of the width kept between units
FIRST_UNITS = 6
HEAT_WAIT_S = 10.0                      # look at the path this long before the first unit (unless a spot is marked)
CLEAR = 400                             # so much has moved around the best spot: that is where they walk
# On the Christmas maps the path is often out of sight. The arrow keys turn the camera, 120 degrees a second.
NOTHING_S, TURNS, TURN = 4.0, 5, 72.0   # how long without anybody before a turn, how often, and how far (a full circle)
DEGREES_S, VIEW = 120.0, 51.0           # and how far the edge of the picture is from its middle
CHAT = (500, 350)                       # pixels from the top left that Roblox's chat window may cover, at any window size
SLOT_COOL_S = 6.0                       # a slot that placed nothing is left alone this long, then twice as long each time
SLOT_COOL_MAX_S = 300.0
MORE_MONEY = 1.15                       # a slot whose price isn't known is also tried again with this much more money
BLIND_TRIES = 3                         # clicks on spots whose preview tint could not be read
HURRY_S = 2.0                           # how often it looks at the other windows while it searches a spot
FULL_GREEN, FULL = 2, 5                 # times in a row a unit finds no place before it counts as being at its limit
NO_PLACE = 3                            # so often in a row nothing found a place at all, before it looks somewhere else
BLIND_S = 20.0                          # money that can't be read for this long is a problem
MAX_LEVEL = 4                           # every unit in the game has three upgrades
NEXT_PRICE = 2.5                        # no upgrade costs more than this many times the unit's last price
AIMS = (0, -28, -48)                    # where to click a unit: its spot, then higher up its body (pixels in a window 720 high)
MISSED_COOL_S = 20.0                    # a unit that wouldn't open is left alone this long, then longer each time
MISSED_COOL_MAX_S = 300.0
YES_AGAIN_S = {"waiting": 1.5, "dim": 6.0, "pressed": 30.0}     # between clicks on YES. After a night it counts for 10 s only
SPEED_COOL_S = 5.0
SPEED_TRIES = 3                         # clicks on the speed button that do nothing, before it leaves it alone for this match
NO_SPEED = "1.5x speed isn't unlocked on this account: that takes a won night and joining the game's group on Roblox"
NO_NIGHT = "the clicks you picked your last night with don't pick one here"
OPEN_COOL_S = 30.0                      # between tries to open a minimized window
SURE = 3                                # looks in a row that must show the same wave
NO_WAVE_S = 15.0                        # a match whose wave can't be read starts after this long
BARE_S = 2.0                            # a match without waves, money and cards for this long is over
KEEP_AWAKE_S = 600.0                    # Roblox closes a window that got no input for 20 minutes
CARD_S = 0.5                            # how long a clicked unit's card may take to open
SELL_TRIES = 3                          # on one unit that won't sell: it isn't yours
STUCK_S = 180.0
LATER_S = 300.0                         # before it tries again what didn't work: picking the chosen night, reconnecting, closing a pop-up
RECONNECTS = 3                          # times it presses Reconnect in a row, before it only does so every LATER_S
RECONNECT_S = 20.0                      # between them
CLOSES = 4                              # clicks on the X of a pop-up in a row
ASKED_S = 60.0                          # a question of Roblox's that nobody answers for so long is a problem
LEFT = "votes", "match", "lobby", "end", "error"        # on these, the page for picking a night is gone
ELSEWHERE, OUT = (264, 273), (267, 268)  # error numbers: you opened the account on another device, the game threw it out
MAP_MATCH = 22.0                        # mean grey difference under which two maps count as the same


def _grid(di, dj):
    """Evenly spread places in the play area, as fractions; di and dj shift them within their cells."""
    x0, y0, x1, y1 = PLAY_AREA
    all_of_it = [(x0 + (x1 - x0) * (i + di) / GRID[0], y0 + (y1 - y0) * (j + dj) / GRID[1])
                 for i in range(GRID[0]) for j in range(GRID[1])]
    return [(x, y) for x, y in all_of_it if y < LOW or not YOU[0] < x < YOU[1]]


def map_signature(img):
    """A small grey picture of the middle of the screen: tells maps apart for marked spots."""
    h, w = img.shape[:2]
    mid = img[int(h * 0.2):int(h * 0.75), int(w * 0.1):int(w * 0.9)]
    return cv2.resize(cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY), (48, 24), interpolation=cv2.INTER_AREA)


def same_map(a, b) -> float:
    return float(np.abs(np.asarray(a, np.float32) - np.asarray(b, np.float32)).mean())


@dataclass
class Unit:
    fx: float
    fy: float
    slot: str
    level: int = 1
    last_cost: int = 0
    short_at: int = 0          # money it was too little at
    aim: int = 0               # which of AIMS to click
    misses: int = 0
    again_at: float = 0.0

    @property
    def maxed(self):
        return self.level >= MAX_LEVEL


@dataclass
class Slot:
    key: str
    price: int = 0             # read off its card, or learned from the money drop when it was placed
    floor: int = 0             # money it was too little at
    cool_until: float = 0.0
    tried_at: float = -100.0
    refused: int = 0           # times in a row it found no place
    capped: bool = False       # at its limit, for this match
    tried: Counter = field(default_factory=Counter)        # how often it was held over a spot in vain


@dataclass
class Match:
    started: float
    sig: object = None
    heat: PathHeat = field(default_factory=PathHeat)
    came: float = None         # since when enemies are out, or since the camera was turned after that
    turns: int = 0
    units: list = field(default_factory=list)
    slots: dict = field(default_factory=dict)
    bad: set = field(default_factory=set)                  # spots where nothing can stand
    cards: int = 0             # units in the hotbar; 0 while that isn't known
    turn: str = "place"
    wave: int = None           # None until it could be read
    total: int = None          # waves this night has; None on Endless
    to_sell: list = None       # where to click to end an Endless run, once it is time
    tries: int = 0
    blind: float = None        # since when its money can't be read

    @property
    def endless(self):
        return self.wave is not None and self.total is None


class Bot:
    def __init__(self, win, cfg, log, number=1):
        self.win, self.cfg, self.log, self.number = win, cfg, log, number
        self.name, self.own = f"Account {number}", {}      # its real name once that is known, and what you chose for it
        self.T = Templates()
        self.money, self.waves, self.prices = MoneyReader(), WaveReader(), PriceReader()
        self.tints = self.cards = False            # a green preview, or a unit's card, was seen here before: so they can be
        self.cut_short = False                     # the last step didn't get to its end
        self.screen, self.since, self.frame, self.hits = "none", time.monotonic(), None, {}
        self.match = self.last = None              # the match being played, and the one before
        self.counter, self.same = None, 0          # what the wave counter said, and for how many looks
        self.uncounted = True                      # this match isn't in the stats yet
        self.christmas = False                     # the night that was voted for is one of the event
        self.stats = {"wins": 0, "losses": 0, "runs": 0, "best_wave": 0, "placed": 0, "upgrades": 0, "sold": 0}
        self.todo = None
        self.clicks, self.clicked_at = [], 0.0     # all clicks on the page for picking a night but VOTE, and when the last was
        self.who = None                            # whose that was: "you", "it", or nobody's yet since the page is there
        self.learned = None                        # how you have just picked a night
        self.in_vain = 0                           # how often all the clicks it knows by now didn't pick one on this page
        self.others_did, self.turned = 0, None     # matches in a row that took the other clicks, and the ones it turned round
        self.row = 0                               # clicks since it began with those
        self.fresh = False                         # nothing was done here since the last look
        self.next_at = 0.0
        self.hurry = lambda: False                 # whether there is an end screen in another window that can't wait
        self.said = set()
        self.touched = time.monotonic()            # the last time this window got any input
        self.speed_at = self.vote_at = self.open_at = 0.0
        self.yes_at, self.asks = -100.0, 0         # the last click on YES, and how many there were on this end screen
        self.reconnects, self.reconnect_at = RECONNECTS, -LATER_S
        self.closes, self.close_at = 0, 0.0        # clicks on the X of the pop-up that is there, and when the next one may come
        self.picker = self.asked = None            # the one that is picking a night, and which it has voted for
        self.before = None                         # the picker that was on this page before it
        self.gave_up, self.again_at = None, 0.0    # the night it couldn't pick, and when it tries that one again
        self.again = False                         # you pressed Start, so it tries that at once
        self.other_nights = 0                      # how often in a row another night got played than the one it voted for
        self.speed_left = SPEED_TRIES
        self.bare_at = None                        # since when the match has had neither waves, nor money, nor cards
        self.trouble = None                        # what was wrong at the last look
        self.played = None                         # the last picture that it took for a match

    def say_once(self, key, text):
        if key not in self.said:
            self.said.add(key)
            self.log(self.name, text)

    def state(self):
        """What this window is doing, in a few words."""
        m = self.match
        if self.screen == "question" or self.closes >= CLOSES:
            return "Roblox asks something"
        if self.screen == "match" and m is not None:
            if m.to_sell is not None:
                return "Selling units"
            if m.wave is None:
                return "In a match"
            return f"Endless, wave {m.wave}" if m.endless else f"Wave {m.wave} of {m.total}"
        if self.screen == "choose" and (self.picker is not None and self.picker.failed if self.picks_itself() else
                                        self.in_vain >= 2 * len(self._ways())):
            return "Pick a night"
        if self.screen == "loading" and time.monotonic() - self.since > STUCK_S:
            return "Stuck? Have a look"
        if self.screen == "error":
            return "Reconnecting" if self._stays_out() is None else "Disconnected"
        return {"hidden": "Minimized", "lobby": "In the lobby", "choose": "Picking a night", "votes": "About to start",
                "end": "Match over", "none": "Looking"}.get(self.screen, "Loading")

    def problem(self):
        """What is wrong with a window that is played, or None."""
        now = time.monotonic()
        if self.screen == "question" and now - self.since > ASKED_S:
            return "Roblox asks something in front of the game"
        if self.closes >= CLOSES and now >= self.next_at:
            return "one of Roblox's pop-ups doesn't close"
        if self.screen == "lobby" and self.last is not None:
            return "back in the lobby after a match"
        if self.screen == "error" and self.hits.get("number") not in ELSEWHERE:
            return f"lost the connection, error {self.hits.get('number')}"
        if self.screen == "choose" and self.picker is not None and self.picker.failed:
            return f"couldn't pick the night: {self.picker.failed}"
        if self.screen == "votes" and self.other_nights:
            return "another night gets played than the chosen one"
        if self.screen == "end":
            if self.hits.get("strange"):
                return "an end screen it doesn't know"
            if self.asks >= 3 and yes_state(self.frame) == "waiting":
                return "the game doesn't react to clicks"
            if self.hits.get("you_lost") and self.last is not None and not self.last.endless:
                return "lost the night" + ("" if self.last.units else " without placing a unit")
        if self.match is not None and self.match.blind is not None and now - self.match.blind > BLIND_S:
            return "can't read the money"
        if now - self.since > STUCK_S:
            return {"loading": "stuck on a screen it doesn't know",
                    "choose": "picking the night doesn't work" if self.cfg.get("vote_steps") else None}.get(self.screen)

    # ------------------------------------------------------------ looking (no input)
    def observe(self):
        img = self.frame = system.grab(self.win)
        if img is None:
            if self.win.minimized():
                self._now_on("hidden", {})
            return
        screen, hits = classify(img, self.T)
        wave = self.waves.read(img) if screen == "match" else None
        if self._is_bare(img, screen, hits, wave) and time.monotonic() - self.bare_at >= BARE_S:
            screen, hits = "end", {"yes": yes_place(img), "strange": True}
        self._now_on(screen, hits)
        self.fresh = True
        if screen not in ("error", "loading", "question") and time.monotonic() - self.reconnect_at >= RECONNECT_S:
            self.reconnects = RECONNECTS               # sooner it could be the old picture, before the message comes back
            self.said.discard("later")
        if "popup" not in hits:
            self.closes, self.close_at = 0, 0.0
            self.said.discard("popup")
        if screen == "question" and time.monotonic() - self.since > 2:         # sooner it could be an error that is just opening
            self.say_once("question", "Roblox asks something in this window, so it waits until you have answered")
        if screen in ("end", "choose", "votes", "lobby"):
            self.last, self.match = self.match or self.last, None
        elif screen == "match":
            if wave or self.played is None or self.match is not None and self.match.wave is None:
                self.played = img                      # not the black ones after it, on which only the speed button is left
            if hits["speed"][0] == "1.5x" and self.speed_left < SPEED_TRIES:
                self.speed_left = SPEED_TRIES
                self.log(self.name, "speed set to 1.5x")
            self._see_wave(img, wave)
            if self.match is not None:
                if self.match.came is None and self.match.wave != 0:       # what has moved before was something else
                    self.match.came, self.match.heat = time.monotonic(), PathHeat()
                self.match.heat.add(img)
        if screen == "votes":
            self.christmas = self.christmas or is_christmas(img)
        elif screen in ("choose", "lobby"):
            self.christmas = False
        if self.screen == "lobby":
            self.say_once("lobby", "in the lobby: walk into an elevator, it takes over from there")
        if self.screen == "choose" and not self.cfg.get("vote_steps") and not night_of(self.cfg):
            self.say_once("novote", "pick a night yourself: it remembers it, difficulty too, and picks the same next time")
        if screen in LEFT:
            self._see_night(img)
        if night_of(self.cfg) != self.gave_up:
            self.gave_up = None                        # you chose another one meanwhile
        failed = self.picker is not None and self.picker.failed
        if self.again or failed and self.picker.want != night_of(self.cfg):
            self.again, self.gave_up = False, None
            self.said.discard("pick")
            if failed:
                self.before, self.picker, self.vote_at = self.picker, None, 0.0

    def picks_itself(self):
        """Whether it goes for the night chosen in the app, and not for the one you picked last."""
        night = night_of(self.cfg)
        return night is not None and (night != self.gave_up or time.monotonic() >= self.again_at)

    def _see_night(self, img):
        """What came of picking a night. Says which one gets played if it has voted."""
        if self.who == "you" and self.screen in ("votes", "match"):
            self.learned, self.in_vain = self.clicks[:], 0
            if self.picker is not None and self.picker.failed:              # it goes by your clicks from now on
                self.gave_up, self.again_at = self.picker.want, math.inf
        elif self.who == "it" and self.screen == "votes" and self.picker is None:
            self.others_did = self.others_did + 1 if self.in_vain // 2 % 2 else 0
            if self.others_did == 2:
                self.others_did, self.turned = 0, self._both() if self.turned != self._both() else None
        if self.picker is not None:
            self.asked = self.picker.want if self.picker.voted else None
            self.before, self.picker = self.picker, None
        self.who, vote = None, (self.learned or self._steps())[-1:]
        if self.screen != "votes":
            self.before, self.clicks, self.in_vain, self.vote_at = None, [], 0, 0.0
        self.row = 0
        while self.clicks and self.clicks[-1] in vote:         # a vote that is turned down leads back to the same page, and
            self.clicks.pop()                                  # all but the vote is still picked there
        night = self.asked and self.screen == "votes" and chosen(img)
        if night:
            night["level"] = night["level"] or "Nightmare"
            self.other_nights = 0 if night == self.asked else self.other_nights + 1
            self.log(self.name, f"playing {name_of(night)}" if night == self.asked else
                     f"{name_of(night)} gets played, not {name_of(self.asked)}")
            if self.other_nights > 1 and self.cfg.get("vote_steps"):       # better the clicks that you made
                self.gave_up, self.again_at = self.asked, math.inf
        if night or self.screen != "votes":
            self.asked = None

    def picking(self):
        """Whether the click that was just noticed belongs to the night picker. The page can have changed since, because of
        that very click, so the last look counts. Unless it has done something here itself after that."""
        pages = ("choose", "loading", None) if self.who else ("choose",)       # the later ones look like nothing it knows
        if self.fresh and ("popup" in self.hits or self.screen in ("question", "error")):
            self.fresh = False                         # that one was for the box, and it may be gone for your next one
            return False
        return self.fresh and self.screen in pages or self.sees() in pages

    def sees(self):
        """The screen at this very moment, or "popup" if there is one in front: the last look can be a while ago."""
        img = system.grab(self.win)
        screen, hits = classify(img, self.T) if img is not None else (None, {})
        return "popup" if "popup" in hits else screen

    def _is_bare(self, img, screen, hits, wave):
        """Whether the match that was being played has lost its waves, its money and its cards, and is back at 1x speed.
        That is what an end screen looks like, also one it doesn't know."""
        known = self.bare_at is not None or self.match is not None and self.match.wave is not None
        if (not known or screen != "match" or hits["speed"][0] != "1x" or "popup" in hits or wave
                or self.money.read(img) or self.prices.read(img)):
            self.bare_at = None
        elif self.bare_at is None:
            self.bare_at = time.monotonic()
        return self.bare_at is not None

    def _now_on(self, screen, hits):
        self.hits = hits
        if screen != self.screen:
            self.screen, self.since = screen, time.monotonic()
            self.said -= {"lobby", "error", "question", "pick"}
            self.asks = 0

    def _see_wave(self, img, got):
        """Follows the wave counter. A match starts when the counter shows up, or when it goes back down."""
        self.same = self.same + 1 if got == self.counter else 1
        self.counter = got
        m = self.match
        if got is None:
            if m is None and time.monotonic() - self.since > NO_WAVE_S:
                self._start(img)
        elif self.same >= SURE:
            if m is None or (m.wave is not None and got[0] < m.wave):
                self._start(img)
            self.match.wave, self.match.total = got

    def _start(self, img):
        self.match, self.uncounted = Match(time.monotonic(), sig=map_signature(img)), True
        self.speed_left = self.speed_left or 1
        self.log(self.name, "match started, window %d x %d" % img.shape[1::-1])

    # ------------------------------------------------------------ deciding (still no input)
    def wants_hands(self, now) -> bool:
        """True when the next step needs the mouse. A window with nothing to do is never pulled to the front."""
        self.todo = self._next(now) if now >= self.next_at else None
        return self.todo is not None

    def _next(self, now):
        """The next step, as a function that takes the hands and the time, or None."""
        s, todo = self.screen, None
        if s == "hidden":
            return self._open if now >= self.open_at else None
        if self.frame is None:
            return None
        if s == "question":
            return None                                # it could be whether you want to buy something
        if self.hits.get("popup"):
            if self.closes >= CLOSES:
                self.say_once("popup", "one of Roblox's pop-ups doesn't close, have a look at this window")
            return self._close_popup if now >= self.close_at else None
        if s == "error":
            why, waited = self._stays_out(), now - self.reconnect_at
            if why:
                self.say_once("error", why)
            elif not self.reconnects and waited >= RECONNECT_S:
                self.say_once("later", "couldn't reconnect, so from now on it tries again every 5 minutes")
            return self._reconnect if not why and waited >= (RECONNECT_S if self.reconnects else LATER_S) else None
        if s == "end" and self._needs_yes(self.frame, now):
            todo = self._end
        elif s == "choose" and self.picks_itself():
            todo = self._pick(now) if now >= self.vote_at else None
        elif ((s == "choose" or s == "loading" and self.who and not self.picks_itself()) and self.cfg.get("vote_steps")
                and now >= self.vote_at):
            todo = self._vote                          # a later page of the picker looks like nothing it knows
        elif s == "match" and self.match is not None:
            todo = self._next_in_match(now)
        if todo is None and now - self.touched >= KEEP_AWAKE_S:
            todo = self._stay_connected
        return todo

    def _next_in_match(self, now):
        m, speed = self.match, self.bare_at is None and self.hits.get("speed")
        if self.cfg.get("speed", True) and speed and speed[0] == "1x" and now >= self.speed_at and lit(self.frame, speed[1]):
            if self.speed_left:
                return self._speed_up
            self.say_once("speed", NO_SPEED)
        if self._time_to_sell():
            return self._sell if m.to_sell else None
        money = self.money.read(self.frame)
        m.blind = m.blind or now if money is None and self.counter else None       # without waves there is no money to see either
        if money is None:
            return None
        marked = [] if m.turns else self._marked_spots()           # they are for the view it began with
        if not marked and not m.units:
            angle = self._watch(now)
            if angle != 0:                             # watching where the enemies walk
                return angle and (lambda hands, now: self._turn(hands, angle, now))
        self._read_prices()
        if not m.units and m.turns < TURNS and sum(s.refused for s in m.slots.values() if 0 < s.price <= money) >= NO_PLACE:
            return lambda hands, now: self._turn(hands, TURN, now, "found no place for a unit, so it turned the camera")
        slot = self._pick_slot(money, now)
        spots = self._spots(marked, slot)[:10] if slot else []
        if slot and not spots:
            self.say_once("nospot", "no free spot left on screen")
            slot.cool_until, slot = now + 20, None
        up = self._pick_upgrade(money, now) if self.cfg.get("upgrade", True) else None
        first = slot and len(m.units) < FIRST_UNITS and not slot.refused
        if slot and (not up or first or m.turn == "place"):
            return lambda hands, now: self._place(hands, slot, spots, money, now)
        if up:
            return lambda hands, now: self._upgrade(hands, up, money, now)
        return None

    def _watch(self, now):
        """How many degrees to turn the camera (less than 0: to the left) so that it shows where the enemies walk. 0 when the
        first unit can go down, None to go on watching."""
        m = self.match
        if not self.christmas or m.came is None:
            return None if now - m.started < HEAT_WAIT_S or m.turns and now - m.came < NOTHING_S else 0
        x, y = max(_grid(0.5, 0.5), key=lambda p: m.heat.score(*p))
        if m.heat.score(x, y) >= CLEAR:                # turns to them if they are close and about to leave the picture
            beside = y > 0.5 and not 0.2 < x < 0.8 and m.turns < TURNS
            return math.degrees(math.atan((2 * x - 1) * math.tan(math.radians(VIEW)))) if beside else 0
        if now - m.came < NOTHING_S:
            return None
        return TURN if m.turns < TURNS else 0

    def _turn(self, hands, angle, now, why="turned the camera to see where the enemies walk"):
        m, before = self.match, map_signature(self.frame)
        hands.key("RIGHT" if angle > 0 else "LEFT", abs(angle) / DEGREES_S)
        time.sleep(0.2)
        after = system.grab(self.win)
        m.turns += 1
        if after is None or same_map(before, map_signature(after)) < 5:        # it can't be turned here
            m.turns = TURNS
        elif m.turns == 1:
            self.log(self.name, why)
        for s in m.slots.values():                     # nothing was tried here yet
            s.refused, s.cool_until, s.tried = 0, 0.0, Counter()
        m.bad.clear()
        m.heat, m.came = PathHeat(), now + abs(angle) / DEGREES_S
        self.next_at = m.came + 0.3

    def _time_to_sell(self):
        """True once an Endless run has reached the wave you end it at. From then on nothing is placed any more."""
        m, at = self.match, self.cfg.get("endless_end", 0)
        if not at or not m.endless or m.wave < at:
            return False
        if m.to_sell is None:
            m.to_sell = self._sell_points()
            self.log(self.name, f"Endless wave {m.wave}: selling every unit, so the run ends and a new one can start")
        return True

    # ------------------------------------------------------------ doing (window in front)
    def act(self, hands, now):
        """Does the step wants_hands() came up with."""
        self.fresh = False
        if not hands.focus(self.win.hwnd):
            self.log(self.name, "couldn't bring the window to the front, trying again soon")
            self.next_at = now + 3
            self.open_at = now + OPEN_COOL_S
            return
        self.touched = now
        if self.cut_short:
            hands.key("Q")                             # a unit may still be in hand, or a card open
        self.cut_short = True
        self.todo(hands, now)
        self.cut_short = False

    def _click(self, hands, x, y):
        cx, cy, _, _ = self.win.client_rect()
        hands.click(cx + x, cy + y)

    def _move(self, hands, x, y):
        cx, cy, _, _ = self.win.client_rect()
        hands.move(cx + x, cy + y)

    def _open(self, hands, now):
        """The window was minimized, and act() just brought it back."""
        self.log(self.name, "opened the minimized window again")
        self.open_at = now + OPEN_COOL_S

    def _stay_connected(self, hands, now):
        hands.key("Q")                                 # lets go of nothing: just a sign of life

    def _close_popup(self, hands, now):
        self._click(hands, *self.hits["popup"].center)
        if not self.closes:
            self.log(self.name, "closed one of Roblox's pop-ups")
        self.closes += 1
        self.next_at = now + 1.0
        self.close_at = now + LATER_S if self.closes >= CLOSES else 0.0

    def _stays_out(self):
        """Why it doesn't press Reconnect on Roblox's error message, or None."""
        number = self.hits.get("number")
        if number in ELSEWHERE:
            return "this account was opened somewhere else, so it stays out. To let it play again, press Reconnect yourself"
        if number in OUT or self.hits.get("button") is None:
            return f"the game has thrown this account out (error {number}), have a look at its window"

    def _reconnect(self, hands, now):
        self._click(hands, *self.hits["button"].center)
        if self.reconnects:
            self.log(self.name, f"lost the connection (error {self.hits['number']}), pressed Reconnect")
        self.reconnects, self.reconnect_at = max(0, self.reconnects - 1), now

    def _needs_yes(self, img, now):
        return now - self.yes_at >= YES_AGAIN_S[yes_state(img)]

    def cannot_wait(self):
        """Whether an end screen has come up since the last look, or its YES is still to be pressed."""
        img = system.grab(self.win)
        return img is not None and classify(img, self.T)[0] == "end" and self._needs_yes(img, time.monotonic())

    def _end(self, hands, now):
        if self.uncounted:                             # once per match, also when Play Again needs a second click
            self.uncounted = False
            if self.hits.get("strange"):
                self.log(self.name, "the match is over, but its end screen looks different: pressing where Play Again always is")
            else:
                self._count("losses" if self.hits.get("you_lost") else "wins")
        self._click(hands, *self.hits["yes"].center)
        self.yes_at, self.asks = now, self.asks + 1

    def _count(self, how):
        s, m = self.stats, self.last
        if m is not None and m.endless:                # a run always ends in a loss, so its wave is what counts
            s["runs"] += 1
            s["best_wave"] = max(s["best_wave"], m.wave)
            self.log(self.name, f"Endless ended at wave {m.wave}, playing again (run {s['runs']})")
        else:
            s[how] += 1
            self.log(self.name, f"{'lost' if how == 'losses' else 'won'}, playing again ({s['wins']} won, {s['losses']} lost)")

    def _pick(self, now):
        """The next click towards the night chosen in the app, or None while there is nothing to click."""
        night = night_of(self.cfg)
        if self.picker is None or self.picker.want != night or self.picker.failed:
            self.picker = Picker(dict(night), self.picker or self.before)
        at = self.picker.next(self.frame, self.hits["choose_game"], now)
        if self.picker.failed:
            if not self.picker.voted:                  # without the ones that did nothing: you go on from there
                del self.clicks[len(self.clicks) - self.picker.tries:]
            if self.cfg.get("vote_steps") and not self.clicks:         # they are for a page on which nothing is picked yet
                self.gave_up, self.again_at = dict(night), now + LATER_S
                self.log(self.name, self.picker.failed.rstrip(".") + ", so it plays the one you picked last")
            else:
                self.vote_at = now + LATER_S
                self.say_once("pick", self.picker.failed + " Pick a night yourself: it remembers that one, difficulty too")
        return self._click_on_page if at else None

    def _click_on_page(self, hands, now):
        at, (h, w) = self.picker.next(self.frame, self.hits["choose_game"], now), self.frame.shape[:2]
        if at:
            self._click(hands, *at)
            self.picker.clicked(now)
            self.clicked_at, self.who = now, "it"
            if not self.picker.voted:
                self.clicks.append([round(at[0] / w, 4), round(at[1] / h, 4), 1.5])

    def _both(self):
        return [steps for steps in (self.cfg.get("vote_steps"), self.cfg.get("steps_before")) if steps]

    def _ways(self):
        """How you picked your last night, and the one before that. The other way round if that was needed twice in a row."""
        ways = self._both()
        return ways[::-1] if ways == self.turned else ways

    def _steps(self):
        """The clicks to go by. The last ones may not pick a night at all: somebody else could have voted while you were at it,
        or you had begun before the app was there. So after two tries it is the turn of those from before that."""
        ways = self._ways()
        return ways[self.in_vain // 2 % len(ways)] if ways else []

    def _vote(self, hands, now):
        """The next of the clicks you picked your last night with, and as slowly: that is how long the pages take to come up.
        One at a time, because Play Again in another window can't wait for all of them. What is done on this page already is
        left out, when something came in between or the vote was turned down. If they weren't enough, it does the last one
        once more, and after that it starts over."""
        if now < self.vote_at:                         # you have clicked while it brought the window to the front
            return
        steps, (h, w) = self._steps(), self.frame.shape[:2]
        if self.clicks != steps[:len(self.clicks)]:
            if self.clicks[:len(steps)] == steps:
                self.in_vain += 1
                if self.in_vain == 2 * len(self._ways()):
                    self.again_at = min(self.again_at, now + LATER_S)          # the chosen one may be unlocked by then
                    self.say_once("pick", NO_NIGHT + ". Pick one yourself once more, from the game to VOTE")
                elif self.in_vain == 2:
                    self.log(self.name, NO_NIGHT + ", so it goes by those from before that")
            self.clicks, steps = [], self._steps()
        step, *left = steps[len(self.clicks):] or steps[-1:]
        self._click(hands, int(step[0] * w), int(step[1] * h))
        self.clicks.append(step)                       # what you click next is added to them
        self.clicked_at, self.who, self.row = time.monotonic(), "it", self.row + 1
        pause = min(3, max([0.9, *left[0][2:]])) if left else 20
        self.vote_at = max(self.vote_at, self.clicked_at + pause)      # later if you have just clicked there
        if not left:
            self.log(self.name, "pressed VOTE, that night was still picked" if self.row == 1 < len(steps) else
                     "picked the same night as you did last")
            self.row = 0

    # ---- the end of an Endless run
    def _sell_points(self):
        """Where to click to find every unit, as fractions: the ones placed here first, then all over the floor for
        those put down by hand."""
        points = [(u.fx, u.fy + AIMS[(u.aim + i) % len(AIMS)] / REF_H) for i in range(len(AIMS)) for u in self.match.units]
        floor = [p for di, dj in ((0.5, 0.5), (0.0, 0.0), (0.5, 0.0), (0.0, 0.5)) for p in _grid(di, dj)]
        return points + sorted(floor, key=lambda p: (self._by_the_chat(p), p[1] > LOW))

    def _sell(self, hands, now):
        """Clicks the next place and, if a unit's card opens, the Sell button on it."""
        m = self.match
        h, w = self.frame.shape[:2]
        x, y = m.to_sell[0]
        self._click(hands, int(x * w), int(y * h))
        (button, _), sold = self._card(True), False
        if button:
            self._click(hands, *button)
            sold = self._card(False)[0] is None
            if sold:
                self.stats["sold"] += 1
            else:
                hands.key("Q")
        m.tries = m.tries + 1 if button and not sold else 0
        if not button or m.tries >= SELL_TRIES:        # after a sale the same place again: units stand behind each other
            m.to_sell.pop(0)
            m.tries = 0
        if not m.to_sell:
            self.log(self.name, f"sold {self.stats['sold']} units so far. If the run goes on, units of other players hold it")
        self.next_at = now + 0.2

    def _card(self, wanted):
        """Waits a moment for a unit's card to open (or to close). Where its Sell button is, or None, and the last picture."""
        for _ in range(5):
            time.sleep(CARD_S / 5)
            img = system.grab(self.win)
            button = sell_button(img) if img is not None else None
            if (button is not None) == wanted:
                break
        self.cards = self.cards or button is not None
        return button, img

    # ---- the match
    def _speed_up(self, hands, now):
        self._click(hands, *self.hits["speed"][1].center)
        self.speed_left -= 1
        self.speed_at = now + SPEED_COOL_S
        self.next_at = now + 0.5

    def _slot(self, key):
        m = self.match
        if key not in m.slots:
            m.slots[key] = Slot(key)
        return m.slots[key]

    def _slots(self):
        """The ones it may place: Endless has its own choice."""
        return [self._slot(key) for key in self.cfg.get("endless_slots" if self.match.endless else "slots", [])]

    def _read_prices(self):
        """What the units cost stands on their cards. Looks until it knows all of them."""
        m, slots = self.match, self._slots()
        if m.cards and all(s.price or int(s.key) > m.cards for s in slots):
            return
        cards = self.prices.read(self.frame)
        for s in slots:
            s.price = s.price or cards.get(s.key) or 0
        if cards and not m.cards:
            m.cards = len(cards)
            self.log(self.name, "the units cost " + ", ".join(f"${p:,}" if p else "?" for p in cards.values()))

    def _pick_slot(self, money, now):
        """A slot whose price isn't known yet and might be covered (to learn it), else the dearest
        slot the money covers."""
        known, unknown = [], []
        for s in self._slots():
            if s.capped or self.match.cards and int(s.key) > self.match.cards:
                continue
            rested = now >= s.cool_until
            if s.price:
                if rested and s.price <= money:
                    known.append(s)
            elif rested or money > s.floor * MORE_MONEY and now >= s.tried_at + SLOT_COOL_S:
                unknown.append(s)
        if unknown:
            return unknown[0]
        return max(known, key=lambda s: s.price) if known else None

    def _pick_upgrade(self, money, now):
        best = None
        for u in self.match.units:
            if u.maxed or now < u.again_at or (u.short_at and money < u.short_at * 1.15):
                continue
            guess = int(u.last_cost * 1.4) if u.last_cost else 0
            if guess > money:
                continue
            if best is None or guess < best[0]:
                best = (guess, u)
        return best[1] if best else None

    def _by_the_chat(self, p):
        """Whether a spot may be under the chat window, or so close below it that a click higher up on a unit there is."""
        h, w = self.frame.shape[:2]
        return p[0] * w < CHAT[0] and p[1] * h < CHAT[1] - AIMS[-1] * h / REF_H

    def _spots(self, marked, slot):
        """Candidate spots as fractions, best first. Those this slot already tried in vain come after the others."""
        m = self.match
        taken = [(u.fx, u.fy) for u in m.units]
        free = lambda p: all(abs(p[0] - a) > MIN_GAP or abs(p[1] - b) > MIN_GAP * 1.6 for a, b in taken)
        out = [p for p in marked if free(p) and p not in m.bad]
        grid = [p for p in _grid(0.5, 0.5) if free(p) and p not in m.bad]
        grid.sort(key=lambda p: (-m.heat.score(*p), abs(p[0] - 0.5) + abs(p[1] - 0.4)))   # no heat yet: centre out
        return sorted(out + grid, key=lambda p: (p not in marked and self._by_the_chat(p), slot.tried[p]))

    def _place(self, hands, slot, spots, money, now):
        """Takes a unit from the hotbar and holds it over one spot after the other until it finds a place."""
        m, img, began = self.match, self.frame, time.monotonic()
        m.turn = "upgrade"
        h, w = img.shape[:2]
        s = ui_scale(img)
        px = lambda p: (int(p[0] * w), int(p[1] * h))
        self._move(hands, *px(spots[0]))
        time.sleep(0.12)
        before = system.grab(self.win)
        hands.key(slot.key)
        time.sleep(0.3)
        red, blind, green, asked = [], 0, False, began
        for p in spots:
            if time.monotonic() - asked >= HURRY_S:
                if self.hurry():
                    return hands.key("Q")
                asked = time.monotonic()
            x, y = px(p)
            self._move(hands, x, y)
            time.sleep(0.18)
            after = system.grab(self.win)
            v = preview_verdict(before, after, x, y, int(45 * s)) if before is not None and after is not None else None
            fresh = self.money.read(after) if after is not None else None
            if after is not None and (fresh is None or v != "red") and self._is_over(after):
                return hands.key("Q")
            if v is None and blind == BLIND_TRIES:
                break
            slot.tried[p] += 1
            if v == "red":
                red.append(p)
                continue
            if v is None:
                # no preview, or one too faint to see: a click costs nothing, and only a money drop counts as a
                # placement. Once previews are known to show, there simply is none
                blind += 1
                if self.tints:
                    continue
            green = v == "green"
            money = money if fresh is None else fresh
            hands.click()
            cost = self._paid(money, 0.8)
            if cost:
                slot.price = max(slot.price, cost)
                slot.refused = 0
                self.tints = self.tints or green
                m.bad.update(red)                        # it could be placed, only not there
                m.units.append(Unit(p[0], p[1], slot.key, last_cost=slot.price))
                self.stats["placed"] += 1
                self.log(self.name, f"placed a unit from slot {slot.key} for ${slot.price:,}, {len(m.units)} down now")
                self.next_at = now + 0.4
                return
            if green:
                break
        hands.key("Q")                                   # let go of the preview
        if green:
            m.bad.update(red)
        now += time.monotonic() - began
        slot.refused, slot.floor, slot.tried_at = slot.refused + 1, max(slot.floor, money), now
        slot.cool_until = now + min(SLOT_COOL_MAX_S, SLOT_COOL_S * 2 ** (slot.refused - 1))
        if (slot.price and money >= slot.price and slot.refused >= (FULL_GREEN if green else FULL)
                and any(u.slot == slot.key for u in m.units)):
            slot.capped = True
            self.log(self.name, f"slot {slot.key} is at its limit for this match")
        self.next_at = now + 0.4

    def _is_over(self, img):
        """Whether the match has ended meanwhile, or something is in front of it. There are other buttons to hit then. A match
        it can't make out for a moment is "loading", and it goes on there."""
        screen, hits = classify(img, self.T)
        return screen not in ("match", "loading") or "popup" in hits

    def _upgrade(self, hands, u, money, now):
        self.match.turn = "place"
        h, w = self.frame.shape[:2]
        self._click(hands, int(u.fx * w), int(u.fy * h + AIMS[u.aim] * h / REF_H))
        card, img = self._card(True)
        fresh = self.money.read(img) if img is not None else None
        money = money if fresh is None else fresh
        hands.key("E")                                   # also without a card: it may have come up late, or not be readable
        cost = self._paid(money, 0.6)
        hands.key("Q")
        if cost:
            u.last_cost, u.level, u.short_at, u.misses = cost, u.level + 1, 0, 0
            self.stats["upgrades"] += 1
            self.log(self.name, f"upgraded a slot {u.slot} unit to level {u.level} for ${u.last_cost:,}")
        elif money < u.last_cost * NEXT_PRICE and (card or not self.cards):
            u.short_at = money                           # may just be too dear yet
        else:                                            # money enough or no card, so the click missed: aim higher
            u.aim = (u.aim + 1) % len(AIMS)
            u.misses += 1
            if u.misses % len(AIMS) == 0:
                u.again_at = now + min(MISSED_COOL_MAX_S, MISSED_COOL_S * 2 ** (u.misses // len(AIMS) - 1))
                self.say_once(f"missed {u.fx} {u.fy}", f"can't open one of the slot {u.slot} units, trying it again later")
        self.next_at = now + 0.4

    def _paid(self, before, seconds):
        """The money that went away within `seconds`, or 0. New money keeps coming in and would soon hide what a unit
        cost, so this looks often. Should the game count the money down bit by bit, it waits for the end of that."""
        most = 0
        for _ in range(round(seconds / 0.1)):
            time.sleep(0.1)
            img = system.grab(self.win)
            money = self.money.read(img) if img is not None else None
            if money is None:
                continue
            if before - money > max(5, most):
                most = before - money
            elif most:
                break
        return most

    def _marked_spots(self):
        """Spots you marked (F6) for the map that looks like this one."""
        m = self.match
        best, pts = MAP_MATCH, []
        for entry in self.cfg.get("maps", []):
            d = same_map(entry["sig"], m.sig)
            if d < best:
                best, pts = d, [tuple(p) for p in entry["spots"]]
        return pts


def _red(img, hit):
    """Whether what was found there is red: "You Lost!" is, and whatever stands there after a win won't be."""
    b, g, r = cv2.split(img[hit.y:hit.y + hit.h, hit.x:hit.x + hit.w])
    return r.max() > 2 * int(np.percentile(g[r > r.max() // 2], 50))


def lit(img, hit):
    """Whether what was found there is white. The speed button is grey until the night has started."""
    return img[hit.y:hit.y + hit.h, hit.x:hit.x + hit.w].min(axis=2).max() > 200


def classify(img, T):
    """(screen, hits): error / end / choose / votes / lobby / match / loading, plus the buttons found. The screens it sees
    the most of come first, so that a look at a match is a quick one."""
    hits, (kind, button, number) = {}, roblox_box(img) or (None, None, None)
    if kind == "question":
        return kind, {}
    if kind == "error":
        return kind, {"button": button, "number": number}
    if kind:
        hits[kind] = button
    yes = yes_button(img) or T.find(img, "yes") or T.find(img, "play_again") and yes_place(img)
    if yes:                                              # the speed button is there, too
        hits["yes"] = yes
        lost = T.find(img, "you_lost")
        if lost and _red(img, lost):
            hits["you_lost"] = lost
        return "end", hits
    a, b = T.find(img, "speed_1x"), T.find(img, "speed_15x")
    if a or b:
        hits["speed"] = ("1x", a) if a and (not b or a.score > b.score) else ("1.5x", b)
        return "match", hits
    for name, screen in (("choose_game", "choose"), ("votes", "votes"), ("lobby_swords", "lobby")):
        found = T.find(img, name)
        if found:
            return screen, {**hits, name: found}
    return "loading", hits
