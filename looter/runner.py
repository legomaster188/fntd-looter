"""The loop: watches every chosen Roblox window in the background and hands the mouse to one
window at a time when it has something to do. Remembers which night you pick. Hotkeys: F1 start/stop,
F6 mark a spot, F7 forget the spots or the night."""
import copy
import itertools
import math
import threading
import time
import traceback
from collections import ChainMap, deque

from . import config, layout, system
from .accounts import Names
from .bot import GOES, Bot, same_map, MAP_MATCH
from .inputs import YOURS, Hands, HandsOff
from .picker import name_of
from .touch import TouchHands

BEGIN_S = 12.0                         # so long after Start it doesn't rest on a slow computer
MISTAKES, ANEW_S = 20, 300.0           # after so many mistakes without a step that worked it forgets the match, but not again so soon
STUMBLES, SAME_S = ("look", "plan", "step"), 30.0      # in these it can be over what it has noted about a match. And mistakes that
#                                        are further apart than this are not one that comes again and again
ROUND_S = 4.0                          # later its looks begin so far apart at most, or as long as they take. Play Again is only
                                       # there for ten seconds
OVER_S = 15.0                          # so long an end screen goes before everything else. One that is still there then can wait
REST_S, POLITE_S = 1.0, 3.0            # while you use the mouse, Play Again is pressed once you rest for so long, and after that long at the
#                                        latest. All that is left of the ten seconds may have to do for several accounts
PEEK_S = 5.0                           # and so often then it looks at a window it can't see, once the night in there may be over
FIRST_S = 12.0                         # and so long after a night has begun without a unit
VOTES_S = 30.0                         # so long the page with the votes is one and the same night
VISIT_S = 3.0                          # so long a window in a match may keep the mouse. Four of them share it, and the way to the
                                       # next one hardly counts any more after two or three steps
STOOD_S, STOOD_AGAIN_S = 20.0, 600.0   # a look, a step or a break never takes so long, so the computer has stood still. That gets said again
#                                        after so long
FULL = 0.08                            # with less of its memory free than this, that is why
ENDED_S = 8.0                          # so long after its window is gone Roblox has written the last lines of its log
NO_ROOM = "Insufficient memory", "bad allocation", "bad_alloc", "can't start new thread"         # how OpenCV and the system say that there is none left
FLASHES = "Roblox flashes white here when a picture is taken of it, so from now on that is copied from the screen"
LOCKED = "Roblox is still held to one window: close every Roblox window and its icon near the clock, then open them again"
# How the lines begin that need you. Something is wrong when it lasts for so long, or that many nights in a row are lost
NEEDS_YOU = "Stuck", "Pick a", "Walk", "Disconnected", "Roblox", "Can't", "Controller", "No unit", "Lost the last"
LASTS_S, IN_A_ROW = 120.0, 5
waited = system.waited if layout.now.touch else lambda: 0.0            # a phone only gives three pictures a second. Waiting for the
#                                        next one is no work


def trouble(bot):
    """What is wrong with an account that plays, in a few words, or None. Only what doesn't go away by itself: between two
    matches most of it is over within seconds."""
    if bot.screen in ("enchant", "lobby"):
        return None                                    # there it says itself what is wrong
    if bot.controller:
        return "Controller connected"
    what, lost = bot.trouble or "", bot.stats.get("lost_in_a_row", 0)
    known = bot.match is not None and bot.match.wave is not None             # before that it can't tell whether it's Endless
    if bot.screen == "match" and known and not bot.cfg.get("endless_slots" if bot.endless else "slots"):
        return "No unit slot is on"
    if "money" in what:
        return "Can't see the money"
    if "connection" in what and not bot.reconnects:
        return "Can't reconnect"
    if what and bot.screen not in ("error", "votes") and time.monotonic() - bot.since > LASTS_S:
        return "Stuck? Have a look"
    if lost >= IN_A_ROW and not bot.endless:
        return f"Lost the last {lost} nights"


class Runner(threading.Thread):
    def __init__(self, cfg, log):
        super().__init__(daemon=True)
        self.cfg, self.log = cfg, log
        self.bots = {}                 # hwnd -> Bot, in the order they were found
        self.chosen = set()            # the windows that play
        self.running = False
        self.awake = False             # whether it keeps the computer from going to sleep
        self.stop_flag = False
        self.hands = TouchHands(lambda: self.running, cfg) if layout.now.touch else Hands(lambda: self.running)
        self.lock = threading.Lock()
        self.names = Names(lambda win: system.log_of(win), cfg.setdefault("ids", {}), self._save)
        self.last_act = {}
        self.acting = None             # the window that has the mouse right now
        self.needs = None              # and the one that needs it more, as it has found out while it was at that one
        self.wrong = lambda what, bot=None, more="": None      # gets to know what goes wrong
        self.over = lambda bot, how, went: None                # how each match went,
        self.alert = lambda bot, what: None                    # and when an account may need you, see webhook.py
        self.failures = {}                     # what failed, and when that was last said
        self.several = None            # may several Roblox windows run? None: that is switched off
        self.found_at = self.begun = -100.0    # when it last looked which windows are open, and when you pressed Start
        self.glances = itertools.count()
        self.looking = self.working = 0.0      # seconds the last turn took for its looks, and for a step
        self.turned = 0.0                      # and when that was
        self.stopped = 0.0                     # when you have pressed Stop
        self.beat = math.inf                   # when a look, a step or a break was last over
        self.stood, self.stood_at = [], -math.inf        # how long the computer has stood still each time since that was last said, and when it was
        self.room = deque(maxlen=4)            # how many GB of memory all programs together could still get, each time it looked which windows are open
        self.ended = []                        # the windows that are gone and have played: since when, whose, their log, and the least of that before

    # ---- windows
    def refresh(self):
        """Looks which windows are open. The only window plays by itself; of several you pick, or they all do."""
        self._free_the_lock()
        wins = {w.hwnd: w for w in system.roblox_windows()}
        with self.lock:
            for hwnd in list(self.bots):
                if hwnd not in wins:
                    gone = self.bots.pop(hwnd)
                    self.log(gone.name, "window closed")
                    if self.running and hwnd in self.chosen:
                        self._tell(self.alert, gone, "its Roblox window is closed")
                        self.ended.append((time.monotonic(), gone, self.names.log(hwnd), min(self.room, default=None)))
                    self.chosen.discard(hwnd)
                    self.names.forget(hwnd)
            for hwnd, w in wins.items():
                if hwnd not in self.bots:
                    taken = {b.number for b in self.bots.values()}
                    number = next(n for n in itertools.count(1) if n not in taken)
                    b = self.bots[hwnd] = Bot(w, self.cfg, self.log, number)
                    b.hurry = lambda b=b: self._others_need(b)
                    b.others = lambda b=b: [o for o in list(self.bots.values()) if o is not b]
                    b.over = lambda how, went, b=b: self._tell(self.over, b, how, went)
                    b.odd_font = system.other_font(w)
                    b.copied = {}                      # what its own settings began with
                    b.mistakes, b.mistake_at, b.anew_at = 0, 0.0, -ANEW_S        # in a row, when the last one was, and when it last
                    #                                    forgot a match because of them
                    if len(wins) == 1 or self.cfg.get("all_windows"):
                        self.chosen.add(hwnd)
            for hwnd, b in self.bots.items():
                try:
                    self._sign_in(b)
                except Exception as ex:                # its log can't be read, say. The others go on
                    self.failed("name", ex, b)
                if self.running and hwnd in self.chosen and b.name in self.cfg["accounts"] and "plays" not in b.own:
                    b.own.setdefault("plays", True)    # it was the only one. The next time it may not be
                    self._save()
        self.found_at = time.monotonic()
        if (room := system.own_memory()[1]) is not None:
            self.room.append(room)
        self._how_it_ended()

    def _how_it_ended(self):
        """Writes down whether a Roblox that is gone has crashed. That tends to happen when the computer runs out of memory, and what that Roblox
        had is free again by the time anybody looks."""
        now, waits = time.monotonic(), []
        for one in self.ended:
            since, gone, path, room = one
            if now - since < ENDED_S:
                waits.append(one)
            elif (crashed := system.crashed(gone.win, path)) is not None:
                self.log(gone.name, "Roblox was closed there, that was no crash" if not crashed else "Roblox has crashed there: its own log just breaks off"
                         + (f". This computer had {room:.1f} GB of memory left right before" if room is not None else ""))
        self.ended = waits

    def _sign_in(self, b):
        """Gives a window the name of its account, and what you chose for that account."""
        name, hwnd = self.names.of(b.win), b.win.hwnd
        b.server = self.names.server(b.win)
        if not name or name == b.name:
            return
        new = b.own if b.name not in self.cfg["accounts"] else {}          # else another account was in this window until now
        b.name, b.own, b.mine = name, self.cfg["accounts"].setdefault(name, new), None
        b.paid.clear()
        # What you did here before anybody knew whose window it is wins, but not what its own settings only began with
        done = {k: v for k, v in new.items() if k not in b.own or v != b.copied.get(k)}
        if done.get("own", b.own.get("own")):
            done = {**new.get("picked", {}), **done}
        b.own.update(done)
        if done:
            self._save()
        self._settle(b)
        plays = b.own.get("plays")
        if plays:
            self.chosen.add(hwnd)
        elif plays is False and len(self.bots) > 1:
            self.chosen.discard(hwnd)

    def _settle(self, b):
        """Its own settings if it has them, and the general ones for the rest. But the night you picked in its window stays its
        own either way: only the accounts where you haven't picked one go by the last one of another."""
        b.cfg = ChainMap(b.own if b.own.get("own") else b.own.get("picked", {}), self.cfg)

    def own(self, hwnd, on):
        """Whether an account has settings of its own. They begin as a copy of those it has gone by, and switched off they
        are kept for later."""
        b = self.bots[hwnd]
        if on:
            new = {k: b.cfg[k] for k in config.PER_ACCOUNT if k not in b.own}
            b.own.update(copy.deepcopy(new)), b.copied.update(new)
        b.own["own"] = on
        self._settle(b)
        self._save()

    def _free_the_lock(self):
        """Roblox allows one window. Asked every few seconds, because every newly opened Roblox can take it again."""
        on = self.cfg.get("several", True)
        was, freed = self.several, system.several_windows(on)
        self.several = freed if on else None
        if self.several is False and was is not False:
            self.log("", LOCKED)

    def play(self, hwnd, on):
        """Whether this window plays. Kept for its account."""
        (self.chosen.add if on else self.chosen.discard)(hwnd)
        if hwnd in self.bots:
            self.bots[hwnd].own["plays"] = on
            self._begins(self.bots[hwnd])
            self._save()

    def play_all(self, on):
        """Every window plays, also the ones opened later. Switched off, those that play now go on."""
        self.cfg["all_windows"] = on
        if on:
            with self.lock:
                self.chosen |= set(self.bots)
                for b in self.bots.values():
                    b.own["plays"] = True
        self._save()

    def toggle(self):
        """Start or stop. It starts right away, whatever you have done with the mouse before."""
        bots = list(self.bots.values())
        if not self.running:
            self.hands.begin()
            self.begun = time.monotonic()
            if not self.chosen and len(bots) == 1 and bots[0].own.get("plays") is not False:
                self.chosen.add(bots[0].win.hwnd)      # there is no other one that you could mean
            if layout.now.touch:                       # nobody has looked since then, and you may have turned the camera
                for b in bots:
                    b.touched_by_you(self.stopped)
        self.stopped = time.monotonic()
        self.running = not self.running
        for b in bots:
            b.again = time.monotonic()
            self._begins(b)
        self.log("", "stopped" if not self.running else "started" if self.chosen else
                 "started, but no account is switched on")

    def _begins(self, b):
        """It begins to play that window, or it stops with it. You may have walked meanwhile."""
        b.way, b.goes = None, GOES
        b.said.discard("goes")

    # ---- the loop
    def run(self):
        if not layout.now.touch:
            threading.Thread(target=self._watch, daemon=True).start()
        while not self.stop_flag:
            try:
                self.turn()
            except Exception as ex:                    # without this thread nothing plays any more
                self.failed("round", ex)
                time.sleep(1)
            self._rest()

    def _save(self):
        """Keeps the settings. A full disk, or a virus scanner that holds the file, must not stop what it was doing."""
        try:
            config.save(self.cfg)
        except Exception as ex:
            self.log("", f"couldn't save the settings: {getattr(ex, 'strerror', None) or ex}")

    def _rest(self):
        """The break until the next turn. Start ends it."""
        began, pause = time.monotonic(), self.pause()
        while (left := began + pause - time.monotonic()) > 0 and self.begun <= began:
            time.sleep(min(0.1, left))
        self._beats()

    def _beats(self):
        """Something is over that takes a few seconds at most. If it has taken much longer, the computer did nothing meanwhile, and whoever wonders why
        a night was lost ought to know: one had less memory than Roblox needs, and stood still for up to two minutes, again and again."""
        now, before = time.monotonic(), self.beat
        self.beat = now
        if now - before < STOOD_S or not self.running or layout.now.touch:       # a phone stops an app that isn't in front
            return
        self.stood.append(now - before)
        if now - self.stood_at < STOOD_AGAIN_S:
            return
        (memory, free), times = system.memory(), len(self.stood)
        self.log("", f"this computer stood still {f'{times} times, for up to' if times > 1 else 'for'} {max(self.stood):.0f} s, and nights are lost that way. "
                     + ("Its memory is full, so close what you don't need" if free is not None and free < FULL * memory else
                        "It was asleep, or something else keeps it busy"))
        self.stood, self.stood_at = [], now

    def pause(self):
        """The break until the next turn. Looking may take up a quarter of a processor core at most, so on a slow
        computer the breaks are longer, but not right after Start, and never so long that it misses an end screen. While one is
        there and YES isn't lit yet it hurries: a click can get lost. So it does at the beginning of a night, until the first unit is
        down. A step is mostly waiting and counts as a break."""
        now, mine = time.monotonic(), [b for b in list(self.bots.values()) if b.win.hwnd in self.chosen]
        if self.running and (now - self.begun < BEGIN_S or any(
                b.screen == "end" and not self._stays(b) and (b.last is None or b.last.yes != "pressed")
                or not layout.now.touch and b.is_early(now, FIRST_S) for b in mine)):
            return 0.15
        due = layout.now.rest * self.looking - self.working
        return max(0.15, min(due, ROUND_S - self.looking)) if self.running else max(0.5, due)

    def turn(self):
        """A look at every window, then the mouse for the one that has waited longest for it. End screens that have just come up
        go first, all of them: they are only there for ten seconds."""
        if time.monotonic() - self.found_at > 5:
            self.refresh()
        with self.lock:
            bots = list(self.bots.values())
        playing = [b for b in bots if b.win.hwnd in self.chosen]
        if system.flashes() and not self.cfg.get("from_screen"):
            self.cfg["from_screen"] = True
            self._save()
            self.log("", FLASHES)
        system.from_screen(self.cfg.get("from_screen", False))
        if self.awake != (self.running and bool(playing)):
            self.awake = not self.awake
            system.stay_awake(self.awake)
        others = [b for b in bots if b.win.hwnd not in self.chosen]
        if others:                                     # the rest only get a new picture, one window each round
            playing.append(others[next(self.glances) % len(others)])
        self.looking = self.working = 0.0
        needs, self.needs = self.needs, None
        for b in playing:
            if b is not needs:                         # it knows already what to do there, and that was worked out for the last look
                self._look(b)
        if not self.running:
            return
        now, playing = time.monotonic(), [b for b in playing if b.win.hwnd in self.chosen]
        ends = [b for b in playing if b.screen == "end" and not self._stays(b) and self._ask(b, b.wants_hands, now)]
        gone, self.turned = now - self.turned, now
        if self.hands.user_active():
            for b in playing:
                if b.match is not None and not b.trouble:
                    b.match.blind = None               # it doesn't look for the money until you are done
                if layout.now.touch or system.front() == b.win.hwnd:
                    b.touched_by_you(self.hands.user_at)
                if b.way and b.frame is not None and not b.old:
                    b.way.yours(b.frame)
            for b in ends:
                if b.last is not None:
                    b.last.held = self.hands.why
            self._anyway(playing, ends, now)
            for b in playing:
                self._lost(b, min(gone, self.hands.PAUSE_S))
            return
        for b in self._in_turn(ends, now) or ([needs] if needs in playing else self._first(playing, now)):
            came = time.monotonic()
            while self._step(b) and b.screen == "match" and time.monotonic() - came < VISIT_S and self._goes_on(b):
                pass
            self.acting = None

    def _in_turn(self, bots, now):
        """In the order in which they get the mouse: the one that has waited longest for it comes first, after those that can't wait."""
        return sorted(bots, key=lambda b: (not b.hurries(now), self.last_act.get(b.win.hwnd, 0)))

    def _first(self, playing, now):
        """The first one that wants the mouse. What the ones after it want it doesn't find out: where the camera stands can take a slow computer
        seconds, and by the time they get it there is another picture."""
        return next(([b] for b in self._in_turn(playing, now) if self._ask(b, b.wants_hands, now)), [])

    def _anyway(self, playing, ends, now):
        """What can't wait until you leave the mouse alone. After ten seconds without a click on Play Again an account is back in the lobby
        and plays no more. So it takes the mouse for a moment, and then all is as you had it."""
        due = [b for b in ends if self.hands.rests() >= REST_S or now - b.since >= POLITE_S]
        due += [b for b in playing if b not in ends and b.hurries(now, PEEK_S) and self._ask(b, b.wants_hands, now)]
        if not due:
            return
        with self.hands.anyway():
            for b in sorted(due, key=lambda b: self.last_act.get(b.win.hwnd, 0)):
                self._step(b)
        self.acting = None

    def _look(self, b):
        began = time.monotonic() - waited()
        try:
            b.observe()
            b.seen.look(b)
            if b.win.hwnd in self.chosen:
                self._remember(b)
            self._check(b)
        except Exception as ex:                        # a window closing mid-grab
            self.failed("look", ex, b)
        b.took.append(time.monotonic() - waited() - began)
        self.looking += b.took[-1]
        self._beats()

    def _lost(self, b, seconds):
        """So long nothing could be done in a match. That is often why it went badly."""
        if b.match is not None:
            yours, others = (("while you played yourself", "while something else was in front") if layout.now.touch else
                             ("while you used the mouse", "while another window was in front"))
            b.match.waited[yours if self.hands.why == YOURS else others] += seconds

    def _ask(self, b, question, *args):
        """What a window answers to that. A mistake in there counts as a no: it must only hold up this window, not all of them."""
        try:
            return question(*args)
        except Exception as ex:
            self.failed("plan", ex, b)
            return False

    def _step(self, b):
        """Gives the mouse to a window for one step. Whether that worked."""
        now = time.monotonic()
        self.last_act[b.win.hwnd], self.acting = now, b.win.hwnd
        try:
            b.act(self.hands, now)
            if b.came_at == now:                       # only to be seen, so the step comes now. While you use the mouse that is Play Again
                self._look(b)
                if not self.hands.firm:
                    self._sees_it_begin(b)
                if (b.screen == "end" or not self.hands.firm) and self._ask(b, b.wants_hands, time.monotonic()):
                    b.act(self.hands, time.monotonic())
            b.mistakes = 0
            return True
        except HandsOff as why:                        # it goes on from there later
            if why.args:                               # something is in the way, and maybe only here: then the others go on
                b.say_once(str(why), str(why))
                pause = REST_S if b.screen == "end" and not self._stays(b) else self.hands.PAUSE_S
                b.next_at = time.monotonic() + pause
                if not self.hands.user_active():
                    self._lost(b, pause)
                if b.screen == "end" and b.last is not None:
                    b.last.held = self.hands.why
        except Exception as ex:
            self.failed("step", ex, b)
            b.next_at = time.monotonic() + 2
        finally:
            self.working += time.monotonic() - now
            self._beats()
        return False

    def _sees_it_begin(self, b):
        """The windows of others lie over this one, and a night has begun in it. It takes a few looks until the first unit can go down, and
        one each time it comes to the front took half a minute with three accounts. So it has them all now."""
        until = time.monotonic() + VISIT_S
        while (b.is_early(time.monotonic()) and not self._ask(b, b.wants_hands, time.monotonic()) and time.monotonic() < until
               and self.running and not self.stop_flag and not self.hands.user_active()):
            time.sleep(0.05)
            self._look(b)

    def _goes_on(self, b):
        """Whether a window in a match keeps the mouse for another step. It doesn't when another one needs it more: when a match is
        over there, or may be and can't be seen, or no unit is down yet. Nor on a slow computer, where it looks at the others too
        rarely for that. Nor when a pop-up has come up: that may still be opening."""
        if not self.running or self.stop_flag or b.win.hwnd not in self.chosen or self.hands.user_active() or (
                layout.now.rest * self.looking - self.working > 1):
            return False
        for o in self._in_turn([o for o in list(self.bots.values()) if o is not b and o.win.hwnd in self.chosen], time.monotonic()):
            self._look(o)
            plays = o.screen == "match" and o.match and (o.match.units or o.match.to_sell is not None)
            if (o.hurries(time.monotonic()) or not plays) and self._ask(o, o.wants_hands, time.monotonic()):
                self.needs = o
                return False
        self._look(b)
        return b.fresh and b.screen == "match" and "popup" not in b.hits and self._ask(b, b.wants_hands, time.monotonic())

    def _others_need(self, b):
        """Whether the mouse is needed in another window right now."""
        return any(o is not b and o.win.hwnd in self.chosen and not self._stays(o) and self._ask(o, o.cannot_wait)
                   for o in list(self.bots.values()))

    @staticmethod
    def _stays(b):
        """Whether an end screen is still there after so long that it won't go away by itself. The one of Endless never does, and
        something can be on top of its YES."""
        return b.screen == "end" and time.monotonic() - b.since >= OVER_S

    # ---- what goes wrong
    def _check(self, b):
        """A window can be in trouble for a while, so that counts when it begins, and only once for each match: it can go
        away for a moment and come back. What you do yourself doesn't count."""
        if not self.running or b.win.hwnd not in self.chosen:
            b.left = b.screen not in ("match", "end")
        elif b.screen == "match":
            b.left = False
        before, b.trouble = b.trouble, b.problem()
        if b.trouble and b.trouble != before and self.running and b.win.hwnd in self.chosen:
            match = b.match or b.last
            if b.reported.get(b.trouble, "never") is not match:
                b.reported[b.trouble] = match
                self.wrong(b.trouble, b)
                self._tell(self.alert, b, b.trouble)

    def _tell(self, who, b, *what):
        """Passes on what you may want to know. A mistake in there must not hold up the game."""
        try:
            who(b, *what)
        except Exception as ex:
            self.failed("post", ex, b)

    def failed(self, what, ex, b=None):
        """A mistake in the app itself. It may come back many times a second, so it is only said once a minute."""
        if b is not None and what in STUMBLES:
            self._begin_anew(b)
        full = isinstance(ex, MemoryError) or any(text in str(ex) for text in NO_ROOM)
        memory, free = system.memory() if full else (0, None)          # Windows gives out as much as there is of it and of the page file together
        now, line = time.monotonic(), (b.name if b else "", f"{what} failed: {type(ex).__name__}: {ex}" if not full else
                                       f"this {'phone' if layout.now.touch else 'computer'} is out of memory, so a {what} failed. " +
                                       ("Close what you don't need" if free is None or free < FULL * memory else
                                        "Windows' page file is too small: let Windows manage its size, or close what you don't need"))
        first = now - self.failures.get(line, -60) >= 60
        if first:
            self.failures[line] = now
            self.log(*line)
        plays = self.running and b is not None and b.win.hwnd in self.chosen           # else another game can be in that window
        try:
            self.wrong(f"{what} failed: {type(ex).__name__}", b if plays else None, "".join(traceback.format_exception(ex)))
        except Exception as more:                      # the report asks the window what it knows, and that can be what fails
            if first:
                self.log(b.name if b else "", f"no report about that: {type(more).__name__}: {more}")

    def _begin_anew(self, b):
        """Something it has noted about a match can be what it stumbles over at every look. It would do nothing until that one is over,
        and a run of Endless can take hours. Without its notes it goes on like after a Start in the middle of a match. That has its
        price: it doesn't know its units any more, and at the end of Endless it can't sell them all. So only an account that plays
        does this, and only for mistakes that come one right after the other."""
        now = time.monotonic()
        if not (self.running and b.win.hwnd in self.chosen):
            return
        b.mistakes, b.mistake_at = (b.mistakes if now - b.mistake_at <= SAME_S else 0) + 1, now
        if b.mistakes >= MISTAKES and b.match is not None and now - b.anew_at >= ANEW_S:
            b.last, b.match, b.mistakes, b.anew_at, b.forgot = b.match, None, 0, now, True
            self.log(b.name, "it makes the same mistake again and again in this match, so it begins anew with it")

    # ---- the night you pick
    def _watch(self):
        while not self.stop_flag:
            try:
                self.watch()
            except Exception as ex:                    # a window closing at that moment
                self.failed("look", ex)
            time.sleep(0.02)

    def watch(self):
        """Notices where you click, also in the middle of a step. All of it from the first page of the night picker until the
        votes show up is how a night gets picked, each with the seconds since the one before."""
        with self.hands.clicking:
            if not system.clicked() or self.hands.has_clicked():
                return
        b, now = self._fg_bot(), time.monotonic()
        at = b and b.win.hwnd in self.chosen and self._cursor_in(b)
        if not at:
            return
        if b.picker is not None and b.picker.voted and not b.picker.failed:
            return                                     # there is nothing left to pick
        if b.picking() and not b.is_beside(*at):
            b.clicks.append([*at, round(now - b.clicked_at, 1) if b.clicks else 0])
            b.clicked_at, b.vote_at, b.who = now, now + 60, "you"      # you are at it, so it leaves this window alone

    def _remember(self, b):
        """How you have just picked a night is how it gets picked from now on."""
        steps, b.learned = b.learned, None
        if steps and steps != b.cfg.get(b.learned_as):
            before = b.cfg["vote_steps"] if len(self.bots) == 1 else []           # else that may be the night of another account
            for cfg in (b.own,) if b.own.get("own") else (b.own.setdefault("picked", {}), self.cfg):
                if b.learned_as == "vote_steps":
                    cfg["steps_before"] = cfg.get("vote_steps", before)
                cfg[b.learned_as] = steps
            self._settle(b)
            self.log(b.name, f"after Play Again it picks {name_of(b.wanted())}" if b.picks_itself() else
                     "remembered the night you picked: after Play Again it picks the same")
            self._save()
        if layout.now.touch and b.voted:               # Android may close the app before the night has begun
            before, now = self.cfg.get("voted") or [0.0], time.time()
            if before[:-1] != b.voted or now - before[-1] > VOTES_S:
                self.cfg["voted"] = [*b.voted, now]
                self._save()
            b.voted = None
        kind = b.plays_in()                            # so it knows to which elevator it has to go back
        if kind and kind != (b.own.get("played") or self.cfg.get("played")):
            for cfg in (b.own, self.cfg) if len(self.bots) == 1 else (b.own,):
                cfg["played"] = kind
            self._save()

    # ---- F6 / F7: marking
    def _fg_bot(self):
        fg = system.front()
        with self.lock:
            return self.bots.get(fg)

    def _cursor_in(self, b):
        """Where the cursor is in that window, as fractions. None when it is outside."""
        x, y, w, h = b.win.client_rect()
        cx, cy = system.cursor()
        fx, fy = round((cx - x) / max(1, w), 4), round((cy - y) / max(1, h), 4)
        return [fx, fy] if 0 <= fx <= 1 and 0 <= fy <= 1 else None

    def mark(self):
        b = self._fg_bot()
        if b is None or b.screen != "match" or b.match is None:
            self.log(b.name if b else "", "F6 is only for a match: it marks a spot for a unit there. Which night it plays, you "
                     "choose here under Night to play")
            return
        at = self._cursor_in(b)
        if at is None:
            self.log(b.name, "F6 marks where the cursor is, and it is outside this window")
            return
        entry = self._map_entry(b, create=True)
        entry["spots"].append(at)
        self.log(b.name, f"marked spot {len(entry['spots'])} for this map")
        self._save()

    def clear(self):
        b = self._fg_bot()
        if b is not None and b.screen == "match" and b.match is not None:
            entry = self._map_entry(b, create=False)
            if entry:
                self.cfg["maps"].remove(entry)
            self.log(b.name, "cleared the marked spots for this map")
        elif b is not None and b.screen in ("choose", "votes", "loading"):         # the later pages for picking look like that
            own = b.own.get("own")
            (b.own if own else self.cfg).update(vote_steps=[], steps_before=[], endless_steps=[])
            if not own:
                for one in [*self.cfg["accounts"].values(), *[one.own for one in self.bots.values()]]:
                    one.pop("picked", None)
            for one in [b] if own else [one for one in self.bots.values() if not one.own.get("own")]:
                one.endless_game, one.yours = None, True
                self._settle(one)
            self.log(b.name if own else "", "forgot which night to pick")
        else:                                          # other programs have that key, too
            self.log(b.name if b else "", "F7 forgot nothing here: in a match it forgets the spots you marked, and while you "
                     "pick a night, the last one you picked")
            return
        self._save()

    def _map_entry(self, b, create):
        best, entry = MAP_MATCH, None
        for e in self.cfg["maps"]:
            d = same_map(e["sig"], b.match.sig)
            if d < best:
                best, entry = d, e
        if entry is None and create:
            entry = {"sig": b.match.sig.tolist(), "spots": []}
            self.cfg["maps"].append(entry)
        return entry
