"""Several accounts at once: which windows play, and a whole evening of three of them through the real runner.
Every window is a small game drawn with pieces of real screenshots, stacked on top of each other like on a full desk.
Nothing here touches a real window, mouse or keyboard."""
import json
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
import night_page  # noqa: E402
from looter import bot as B  # noqa: E402
from looter import config, inputs, lobby  # noqa: E402
from looter import runner as R  # noqa: E402


class Clock:
    """Time that only passes when somebody waits."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Win:
    def __init__(self, hwnd, size=(1280, 720)):
        self.hwnd, self.hidden, self.size = hwnd, False, size

    def client_rect(self):
        return 0, 0, *self.size

    def minimized(self):
        return self.hidden


class Desk:
    """The operating system: which windows are open, which one is in front, and the mouse."""

    def __init__(self, clock):
        self.clock, self.games, self.in_front, self.at = clock, {}, None, (5, 5)
        self.switches, self.lock, self.logs, self.pressed, self.awake, self.flashing = [], [], {}, False, [], False
        self.late = False           # whether your clicks are noticed late
        self.fonts = set()          # the windows of a Roblox that has another font
        self.room, self.crashes = 9.0, {}                  # how many GB all programs together can still get, and which Robloxes that are gone have crashed
        self.light, self.bright = 1, {}                    # how many times as strong all light is in its pictures, as on a screen in HDR mode

    def open(self, hwnd, game):
        game.win, game.clock = Win(hwnd, game.SIZE), self.clock
        self.games[hwnd] = game
        return game

    # ---- what looter.system offers
    def roblox_windows(self):
        return [g.win for g in self.games.values()]

    def several_windows(self, on):
        self.lock.append(on)
        return on

    def stay_awake(self, on):
        self.awake.append(on)

    def from_screen(self, on):
        self.only_screen = on

    def flashes(self):
        return self.flashing

    def memory(self):
        return 16.0, 8.0

    def own_memory(self):
        return 0.1, self.room

    def crashed(self, win, path):
        return self.crashes.get((win.hwnd, path))

    def log_of(self, win):
        return self.logs.get(win.hwnd)

    def sign_in(self, hwnd, name, server=""):
        """What Roblox writes into its log when an account joins a game: who it is, and on which server."""
        self.logs[hwnd] = self.folder / f"{hwnd}.log"
        where = f'%2c"GameId"%3a"{server}"' if server else ""
        self.logs[hwnd].write_text(f'joinScriptUrl x?ticket={{"UserId"%3a1%2c"UserName"%3a"{name}"%2c"DisplayName"%3a"D"{where}}}')

    def other_font(self, win):
        return win.hwnd in self.fonts

    def grab(self, win):
        img = None if win.hidden else self.games[win.hwnd].fitted()
        if img is None or self.light == 1:
            return img
        if (id(img), self.light) not in self.bright:
            self.bright[id(img), self.light] = img, shapes.brighter(img, self.light)
        return self.bright[id(img), self.light][1]

    def focus(self, hwnd):
        if self.in_front != hwnd:
            self.switches.append((self.clock.now, hwnd))
        self.in_front = hwnd
        self.clock.sleep(0.15)
        return True

    def front(self):
        return self.in_front

    def zoom(self, win):
        return 1.0

    def front_program(self):
        return "other.exe"

    def title(self, hwnd):
        return None

    def closes_menu(self):
        return False

    def used(self):
        return 3600.0

    def covered(self, hwnd, x, y):
        return False

    def cursor(self):
        return self.at

    def move(self, x, y):
        self.at, game = (x, y), self.games[self.in_front]
        game.cursor = game.inside(x, y)

    def button(self, down):
        if down:
            self.pressed, game = True, self.games[self.in_front]
            game.on_click(*game.inside(*self.at))

    def press(self, x, y, hold):
        self.pressed, game = True, self.games[self.in_front]
        game.on_click(*game.inside(x, y))
        self.clock.sleep(hold)

    def comes_back(self):
        before = self.in_front, self.cursor()

        def back():
            self.in_front, self.at = before
            self.switches.append((self.clock.now, before[0]))
            self.clock.sleep(0.15)
        return back

    def under(self, hwnd):
        return False

    def clicked(self):
        pressed, self.pressed = self.pressed, False
        return pressed

    def you_click(self, runner, hwnd, x, y):
        """The person clicks somewhere themself."""
        w, h = self.games[hwnd].SIZE if hwnd in self.games else (1280, 720)
        self.in_front, self.at, self.pressed = hwnd, (round(x * w / 1280), round(y * h / 720)), True
        if not self.late:
            runner.watch()
        if hwnd in self.games:                              # Roblox answers when the button goes up again
            self.games[hwnd].on_click(x, y)
        if self.late:                                       # and that can be on the screen before the click is noticed
            runner.watch()

    def key(self, name, down):
        if hasattr(self.games.get(self.in_front), "hold"):
            return self.games[self.in_front].hold(name, down)
        assert name in "123456EQ" or name in ("LEFT", "RIGHT")
        if down:
            self.games[self.in_front].on_key(name)

    def sell(self, down):
        if down:
            self.games[self.in_front].on_key("X")


def _shot(name):
    return cv2.imread(str(next(ROOT.glob(f"tests/*/{name}.*"))))


class Idle:
    """A window that shows one screen all the time and writes down what is done to it."""
    SIZE = (1280, 720)          # its window. Inside, everything is reckoned as in one of 1280x720

    def __init__(self, name):
        self.image, self.events, self.cursor = _shot(name), [], None

    def picture(self):
        return self.image

    def fitted(self):
        """Its picture, as big as its window."""
        return self.picture()

    def inside(self, x, y):
        return round(x * 1280 / self.SIZE[0]), round(y * 720 / self.SIZE[1])

    def on_click(self, x, y):
        self.events.append(("click", x, y))

    def on_key(self, k):
        self.events.append(("key", k))


class Game(Idle):
    """A night or an Endless run: units to place, upgrade and sell, waves that go by, the end screen, the vote."""
    PRICES = {"1": 600, "2": 1000}
    CAP = 3
    AT_LIMIT = "said"           # a unit too many is green in your hand, and gone with a click: then the game says that there can't be
    #                             any more. Or there is only its colour to go by: "green", "red", or "none" in your hand
    TOO_DEAR = "green"          # and the colour of one you can't pay for
    PAYS = 150                  # money every second
    CARD = cv2.imread(str(ROOT / "tests" / "unit_cards" / "2000.png"))       # a real unit card, and where Sell is on it
    CARD[14:21, 31:38] = CARD[14, 22]                                    # these cost three digits
    FULL, SELL = _shot("match_17609d4")[174:216, 850:930], {3: (91, 17), 4: (61, 31)}
    COUNTER = (slice(72, 100), slice(500, 780))                          # where the wave stands on the screen
    # the vote needs two clicks on two pages: a night, then Play
    VOTES = [(669, 277), (640, 500)]
    PAGE_S = 0                  # how long the second page takes to come up
    WON = False                 # how its nights end
    END = {}                    # what else is special about its end screen
    END_S = 10                  # a night's end screen goes away after this long: to the lobby, unless YES was pressed
    DEAF = 0                    # so many clicks on YES get lost

    def __init__(self, mode, waves, seconds):
        super().__init__({"endless": "match_e10b9e", "night": "match_night_15x"}[mode])
        self.mode, self.seconds, self.cache = mode, seconds, {}
        self.waves = [(w, _shot(w)[self.COUNTER]) for w in waves]
        self.runs, self.units, self.sold, self.best, self.missed = 0, [], 0, 0, 0
        self.screen, self.since, self.yes = "match", None, False
        self.new_match()

    def new_match(self):
        self.runs += 1
        self.wave, self.units, self.card, self.holding, self.money, self.voted = 0, [], None, None, 900, 0
        self.fallen, self.page_at, self.told = None, 0, -100.0

    # ---- time
    def go(self, screen):
        self.screen, self.since, self.yes, self.deaf = screen, self.clock.now, False, self.DEAF
        if screen == "match":
            self.new_match()

    def tick(self):
        now = self.clock.now
        if self.since is None:
            self.since = now
        gone = now - self.since
        if self.screen == "match":
            self.money += self.PAYS * (now - getattr(self, "paid", now))
            self.paid = now
            self.wave = min(int(gone / self.seconds), len(self.waves) - 1)
            if self.mode == "endless":                      # goes on for as long as there are units
                over = self.wave == len(self.waves) - 1 and not self.units
                self.fallen = (self.fallen or now) if over else None
                if self.fallen and now - self.fallen > 20:
                    self.go("end")
            elif gone > self.seconds * len(self.waves):
                self.go("end")
        elif self.screen == "end":
            if gone > (self.END_S if self.mode == "night" else 2 if self.yes else 1e9):
                self.go("teleport" if self.yes else "lobby")
        else:
            after = {"teleport": (4, "loading"), "loading": (6, "choose"), "votes": (8, "match")}.get(self.screen)
            if after and gone > after[0]:
                self.go(after[1])

    # ---- what it looks like
    def picture(self):
        self.tick()
        if self.screen != "match":
            if self.screen == "choose" and self.voted:
                if "page 2" not in self.cache:
                    self.cache["page 2"] = _shot("choose_1").copy()
                    self.cache["page 2"][165:320, 400:880] = 0
                return self.cache["page 2"]
            if self.screen == "end":
                pressed = None if self.mode == "endless" else self.yes
                if ("end", pressed) not in self.cache:
                    self.cache["end", pressed] = shapes.buttons(self.shot("end_lost_1"), pressed)
                return self.cache["end", pressed]
            return self.shot({"teleport": "match_teleport_hud", "loading": "loading_waiting", "lobby": "lobby_1",
                              "choose": "choose_1", "votes": "votes_endless"}[self.screen])
        ok = self.holding and self.fits(*self.cursor) and "red" not in (
            self.full(self.holding) and self.AT_LIMIT, self.dear(self.holding) and self.TOO_DEAR)
        said = self.clock.now - self.told < 1
        key = (self.wave, tuple(self.units and [tuple(u[:2]) for u in self.units]),
               self.card and self.which(), self.holding and (self.holding, self.cursor, ok), said)
        if key not in self.cache:
            img = self.image.copy()
            img[self.COUNTER] = self.waves[self.wave][1]
            self.stand(img)
            if self.card:
                self.show(img)
            if self.holding:
                x, y = self.cursor
                cv2.rectangle(img, (x - 14, y - 22), (x + 14, y + 22), (40, 225, 30) if ok else (25, 20, 235), -1)
            if said:
                shapes.in_red(img, "You can t place any more of this unit", 640, 191, 9.8)
            self.cache[key] = img
        img = self.cache[key]
        img[0, :3] = np.frombuffer(int(self.money).to_bytes(9, "little"), np.uint8).reshape(3, 3)
        return img

    def shot(self, name):
        if name not in self.cache:
            self.cache[name] = _shot(name)
            self.cache[name][0, :3] = 0                     # no money there
        return self.cache[name]

    def fitted(self):
        img, own = self.picture(), {"end": shapes.end, "choose": shapes.choose, "votes": shapes.votes}.get(self.screen)
        if self.SIZE == (1280, 720) and not (self.screen == "end" and (self.WON or self.END)):
            return img
        if self.screen == "end":
            pressed = None if self.mode == "endless" else self.yes
            own = lambda w, h: shapes.end(w, h, won=self.WON, pressed=pressed, **self.END)  # noqa: E731
        elif self.screen == "choose" and self.voted or not own:
            own = lambda w, h: shapes.match(img, w, h, self.COUNTER)  # noqa: E731
        if ("fitted", id(img)) not in self.cache:
            self.cache["fitted", id(img)] = own(*self.SIZE)
        out = self.cache["fitted", id(img)]
        out[0, :3] = img[0, :3]
        return out

    def stand(self, img):
        for x, y, *_ in self.units:
            cv2.rectangle(img, (x - 14, y - 22), (x + 14, y + 22), (60, 90, 130), -1)

    def which(self):
        """What can be seen of the card that is open."""
        return *self.card[:2], self.card[3] == 4

    def show(self, img):
        x, y = self.corner()
        card = self.FULL if self.card[3] == 4 else self.CARD
        img[y:y + card.shape[0], x:x + card.shape[1]] = card

    def corner(self):
        return min(1160, max(0, self.card[0] - 40)), max(0, self.card[1] - 72)

    def fits(self, x, y):
        return y > 215 and all(abs(x - u[0]) > 34 or abs(y - u[1]) > 50 for u in self.units)

    def full(self, slot):
        return sum(u[2] == slot for u in self.units) >= self.CAP

    def dear(self, slot):
        return self.money < self.PRICES[slot]

    # ---- what the player does
    def on_click(self, x, y):
        self.tick()                                         # a click on a screen that has just gone does nothing any more
        super().on_click(x, y)
        if self.screen == "end":
            if not (abs(x - 544) < 70 and abs(y - 605) < 18):
                self.missed += self.clock.now > self.since  # not one for the match, which was over in that moment
            elif self.deaf:
                self.deaf -= 1
            else:
                self.yes = True
        elif self.screen == "choose":
            at = self.VOTES[self.voted]
            if abs(x - at[0]) < 20 and abs(y - at[1]) < 12 and self.clock.now >= self.page_at:
                self.voted, self.page_at = self.voted + 1, self.clock.now + self.PAGE_S
                if self.voted == len(self.VOTES):
                    self.go("votes")
        elif self.screen == "match":
            self.on_map(x, y)

    def on_map(self, x, y):
        if self.holding:
            price = self.PRICES[self.holding]
            if self.fits(x, y) and self.money >= price and not self.full(self.holding):
                self.money -= price
                self.units.append([x, y, self.holding, 1, price])
                self.holding = None
            elif self.fits(x, y) and self.full(self.holding) and self.AT_LIMIT == "said":
                self.holding, self.told = None, self.clock.now
            return
        if self.card:
            cx, cy = self.corner()
            sx, sy = self.SELL[max(3, self.card[3])]
            if abs(x - cx - sx) <= 10 and abs(y - cy - sy) <= 3:
                self.units.remove(self.card)
                self.card, self.sold = None, self.sold + 1
                return
        self.card = next((u for u in self.units if abs(x - u[0]) <= 16 and abs(y - u[1]) <= 24), None)

    def on_key(self, k):
        super().on_key(k)
        if self.screen != "match":
            return
        if k in self.PRICES:
            hidden = "none" in (self.full(k) and self.AT_LIMIT, self.dear(k) and self.TOO_DEAR)
            self.holding, self.card = None if hidden else k, None
        elif k == "Q":
            self.holding = self.card = None
        elif k == "E" and self.card and self.card[3] < 4 and self.money >= self.card[4] * 1.3:
            self.card[4] = int(self.card[4] * 1.3)
            self.card[3] += 1
            self.money -= self.card[4]
        elif k == "X" and self.card:
            self.units.remove(self.card)
            self.card, self.sold = None, self.sold + 1


@pytest.fixture
def desk(monkeypatch, once, tmp_path):
    clock = Clock()
    desk = Desk(clock)
    desk.folder = tmp_path
    for module in (B, R, inputs):
        monkeypatch.setattr(module, "system", desk)
        monkeypatch.setattr(module, "time", clock)
    once(B, "classify"), once(B, "unit_card"), once(B.WaveReader, "read")
    monkeypatch.setattr(B.MoneyReader, "read", lambda self, img: int.from_bytes(img[0, :3].tobytes(), "little") or None)
    monkeypatch.setattr(config, "save", lambda cfg: None)
    return desk


def _runner(**settings):
    said = []
    runner = R.Runner({**config.DEFAULTS, "vote_steps": [], "maps": [], "ids": {}, "accounts": {}, "slots": ["1", "2"],
                       "endless_slots": ["1", "2"], **settings},
                      lambda who, text: said.append((who, text)))
    runner.said = said
    return runner


def _play(desk, runner, seconds):
    until = desk.clock.now + seconds
    while desk.clock.now < until:
        runner.turn(), runner.watch()
        desk.clock.sleep(0.15)


ENDLESS = [f"match_{n}" for n in ("2f70978", "df0bd0", "23f0704", "2770a74", "35208b0")]     # 115, 119, 120, 149, 150
NIGHT = ["match_night_1x", "match_5f0708", "match_night_15x"]                                # 0/15, 3/15, 4/15


# ---------------------------------------------------------------- which windows play

def test_the_only_window_plays_by_itself(desk):
    desk.open(11, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    assert runner.chosen == {11}


def test_of_several_windows_none_plays_until_you_pick(desk):
    for hwnd in (11, 12, 13):
        desk.open(hwnd, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    assert runner.chosen == set()
    runner.play(12, True)
    assert runner.chosen == {12}


def test_every_account_knows_the_others(desk):
    """Also one that comes later, and not one whose window is gone."""
    for hwnd in (11, 12):
        desk.open(hwnd, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    a, b = runner.bots[11], runner.bots[12]
    assert list(a.others()) == [b] and list(b.others()) == [a]
    desk.open(13, Idle("lobby_1"))
    runner.refresh()
    c = runner.bots[13]
    assert list(a.others()) == [b, c] and list(c.others()) == [a, b]
    del runner.bots[12]
    assert list(a.others()) == [c]


def test_every_account_knows_which_server_it_is_on(desk):
    """Two of them play the same match if they are on the same one. That both began at the same second doesn't say so."""
    one, two = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa", "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
    for hwnd, name, server in ((11, "Kiki_77", one), (12, "Momo88", one), (13, "Lulu_5", two), (14, "Mo_12", "")):
        desk.open(hwnd, Idle("lobby_1"))
        desk.sign_in(hwnd, name, server)
    desk.open(15, Idle("lobby_1"))                      # and one without a log
    runner = _runner()
    runner.refresh()
    assert [runner.bots[hwnd].server for hwnd in (11, 12, 13, 14, 15)] == [one, one, two, "", ""]


def test_a_window_you_switched_off_stays_off(desk):
    desk.open(11, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    runner.play(11, False)
    runner.refresh()
    assert runner.chosen == set()


def test_every_window_can_play_also_ones_opened_later(desk):
    desk.open(11, Idle("lobby_1")), desk.open(12, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    runner.play_all(True)
    assert runner.chosen == {11, 12} and runner.cfg["all_windows"]
    desk.open(13, Idle("lobby_1"))                       # an account that joins later, or was opened again
    runner.refresh()
    assert runner.chosen == {11, 12, 13}
    runner.play(12, False)
    runner.refresh()
    assert runner.chosen == {11, 13}
    runner.play_all(False)
    desk.open(14, Idle("lobby_1"))
    runner.refresh()
    assert runner.chosen == {11, 13}


def test_windows_are_numbered_and_a_closed_one_gives_its_number_back(desk):
    for hwnd in (21, 22, 23):
        desk.open(hwnd, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    assert [runner.bots[h].name for h in (21, 22, 23)] == ["Account 1", "Account 2", "Account 3"]
    del desk.games[22]
    runner.refresh()
    assert ("Account 2", "window closed") in runner.said
    desk.open(24, Idle("lobby_1"))
    runner.refresh()
    assert {h: b.name for h, b in runner.bots.items()} == {21: "Account 1", 23: "Account 3", 24: "Account 2"}


@pytest.mark.parametrize("crashes, text", [
    (True, "Roblox has crashed there: its own log just breaks off. This computer had 0.3 GB of memory left right before"),
    (False, "Roblox was closed there, that was no crash"), (None, None)])
def test_says_how_a_roblox_that_is_gone_has_ended(desk, crashes, text):
    """A tester with four accounts: the window of the first one was gone after a few runs of Endless, always during the change to the next
    server, and nobody could tell whether something had closed it."""
    for hwnd, name in ((21, "Kiki_77"), (22, "Momo88")):
        desk.open(hwnd, Idle("lobby_1")), desk.sign_in(hwnd, name)
    runner = _runner(all_windows=True)
    runner.refresh(), runner.toggle()
    desk.crashes = {(21, desk.logs[21]): crashes, (22, desk.logs[22]): True}
    for desk.room in 0.3, 0.8:                           # while all of them load the next match
        desk.clock.sleep(5), runner.refresh()
    desk.room = 3.1                                      # what it had is free again
    del desk.games[21]
    desk.clock.sleep(5), runner.refresh()
    assert runner.said[-1] == ("Kiki_77", "window closed")                      # Roblox may still be writing there
    for _ in range(4):
        desk.clock.sleep(5), runner.refresh()
    assert runner.said[-1] == ("Kiki_77", text or "window closed") and len([1 for who, _ in runner.said if who == "Kiki_77"]) == 1 + bool(text)


@pytest.mark.parametrize("plays, runs", [(False, True), (True, False)])
def test_a_window_you_close_yourself_gets_no_such_line(desk, plays, runs):
    """One that doesn't play, or while it is stopped."""
    for hwnd, name in ((21, "Kiki_77"), (22, "Momo88")):
        desk.open(hwnd, Idle("lobby_1")), desk.sign_in(hwnd, name)
    runner = _runner(all_windows=True)
    runner.refresh(), runner.play(21, plays)
    runner.toggle() if runs else None
    desk.crashes = {(21, desk.logs[21]): True}
    del desk.games[21]
    for _ in range(4):
        desk.clock.sleep(5), runner.refresh()
    assert runner.said[-1] == ("Kiki_77", "window closed")


# ---------------------------------------------------------------- names, and settings for each account

def test_windows_get_the_name_of_their_account(desk):
    desk.open(11, Idle("lobby_1")), desk.open(12, Idle("lobby_1"))
    desk.sign_in(11, "Kiki_77")
    runner = _runner()
    runner.refresh()
    assert [b.name for b in runner.bots.values()] == ["Kiki_77", "Account 2"]
    desk.sign_in(12, "Momo88")                                     # its log came later
    runner.refresh()
    assert [b.name for b in runner.bots.values()] == ["Kiki_77", "Momo88"]
    del desk.games[12]
    runner.refresh()
    assert ("Momo88", "window closed") in runner.said


def test_remembers_which_accounts_play(desk):
    for hwnd, name in ((11, "Kiki_77"), (12, "Momo88"), (13, "Tato")):
        desk.open(hwnd, Idle("lobby_1")), desk.sign_in(hwnd, name)
    first = _runner()
    first.refresh()
    first.play(12, True), first.play(13, True), first.play(13, False)
    again = _runner(accounts=first.cfg["accounts"])
    again.refresh()
    assert again.chosen == {12}
    everyone = _runner(accounts=first.cfg["accounts"], all_windows=True)
    everyone.refresh()
    assert everyone.chosen == {11, 12}                             # Tato was switched off by hand


def test_an_account_that_plays_by_itself_is_remembered_too(desk, monkeypatch):
    """Nobody has switched it on, because it was the only one. Opened again beside another one it has to go on playing."""
    kept = []
    monkeypatch.setattr(config, "save", lambda cfg: cfg["accounts"] and kept.append(json.dumps(cfg["accounts"])))   # it also keeps its name
    desk.open(11, Idle("lobby_1"))
    runner = _runner()
    runner.refresh(), runner.toggle(), runner.refresh()
    assert runner.bots[11].own == {} and not kept                  # nobody knows yet whose window that is
    runner.toggle(), desk.sign_in(11, "Kiki_77"), runner.refresh()
    assert runner.bots[11].own == {} and not kept                  # it is only open, and hasn't played yet
    runner.toggle(), runner.refresh(), runner.refresh()
    assert [json.loads(text) for text in kept] == [{"Kiki_77": {"plays": True}}]
    desk.open(12, Idle("lobby_1")), desk.sign_in(12, "Momo88"), runner.refresh()
    del desk.games[11]                                             # Roblox closes
    runner.refresh()
    desk.open(13, Idle("lobby_1")), desk.sign_in(13, "Kiki_77"), runner.refresh()
    assert runner.chosen == {13} and "plays" not in runner.bots[12].own


def test_an_account_can_have_its_own_settings(desk):
    for hwnd, name in ((11, "Kiki_77"), (12, "Momo88")):
        desk.open(hwnd, Idle("lobby_1")), desk.sign_in(hwnd, name)
    runner = _runner()
    runner.refresh()
    kiki, momo = runner.bots.values()
    runner.own(11, True)
    kiki.own["slots"] = ["6"]
    runner.cfg["slots"], runner.cfg["endless_end"] = ["3"], 80
    assert (kiki.cfg["slots"], kiki.cfg["endless_end"]) == (["6"], 150)
    assert (momo.cfg["slots"], momo.cfg["endless_end"]) == (["3"], 80)
    runner.own(11, False)
    assert kiki.cfg["slots"] == ["3"]
    runner.own(11, True)
    assert kiki.cfg["slots"] == ["6"]                              # switched off, they are not lost
    again = _runner(accounts=runner.cfg["accounts"])
    again.refresh()
    assert again.bots[11].cfg["slots"] == ["6"] and again.bots[12].cfg["slots"] == ["1", "2"]


def test_settings_from_before_the_name_was_known_are_kept(desk):
    desk.open(11, Idle("lobby_1")), desk.open(12, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    runner.own(11, True)
    runner.bots[11].own["slots"] = ["6"]
    assert runner.cfg["accounts"] == {}
    desk.sign_in(11, "Kiki_77")
    runner.refresh()
    assert runner.cfg["accounts"]["Kiki_77"]["slots"] == ["6"] and runner.bots[11].cfg["slots"] == ["6"]


def test_what_you_did_before_the_name_was_known_wins(desk, monkeypatch):
    """These accounts have played before, so there are settings for them already. A name can come long after its window."""
    old, kept = {"own": False, "slots": ["3"], "upgrade": False, "endless_end": 80}, []
    monkeypatch.setattr(config, "save", lambda cfg: kept.append(json.dumps(cfg["accounts"])))
    plays = {"Kiki_77": False, "Momo88": True, "Lulu_5": True}
    for hwnd in (11, 12, 13):
        desk.open(hwnd, Idle("lobby_1"))
    runner = _runner(accounts={name: {**old, "plays": on} for name, on in plays.items()})
    runner.refresh()
    runner.play(11, True), runner.play(12, False), runner.own(11, True)
    runner.bots[11].own["slots"] = ["6"]
    runner.cfg["endless_end"] = 120                                # what it only began with isn't what you have chosen for it
    for hwnd, name in zip((11, 12, 13), plays):
        desk.sign_in(hwnd, name)
    runner.refresh()
    kiki, momo, lulu = runner.bots.values()
    assert runner.chosen == {11, 13} and momo.own == {**old, "plays": False} and lulu.own == {**old, "plays": True}
    assert kiki.own is runner.cfg["accounts"]["Kiki_77"] and set(config.PER_ACCOUNT) < set(kiki.own)
    assert (kiki.cfg["slots"], kiki.cfg["upgrade"], kiki.cfg["endless_end"], kiki.cfg["speed"]) == (["6"], False, 80, True)
    assert json.loads(kept[-1]) == runner.cfg["accounts"]


@pytest.mark.parametrize("own", [True, False], ids=["it has some", "switched on now"])
def test_the_night_you_picked_before_that_goes_into_its_own_settings(desk, own):
    _, runner = _picking(desk, 11, accounts={"Kiki_77": {"own": own, "vote_steps": _steps(OTHER), "slots": ["3"]}})
    for x, y in Game.VOTES:
        desk.you_click(runner, 11, x, y)
    _play(desk, runner, 1)
    if not own:
        runner.own(11, True)
    desk.sign_in(11, "Kiki_77")
    runner.refresh()
    assert _where(runner.bots[11].cfg) == _steps() and runner.bots[11].cfg["slots"] == ["3"]


def _steps(clicks=Game.VOTES):
    return [[round(x / 1280, 4), round(y / 720, 4)] for x, y in clicks]


def _where(cfg):
    """Where it clicks to pick a night, without how long it waits before each."""
    return [step[:2] for step in cfg["vote_steps"]]


def _picking(desk, *hwnds, **settings):
    """Windows where a night is to be picked, and the macro has seen that."""
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=15)) for hwnd in hwnds]
    for game in games:
        game.go("choose")
    runner = _runner(all_windows=True, **settings)
    runner.turn()
    return games, runner


@pytest.mark.parametrize("late", [False, True], ids=["in time", "late"])
def test_remembers_the_night_you_pick(desk, late):
    """Game, night, difficulty: whatever you click until the votes show up. The last one brings them up, so by the time it is
    noticed that page can be gone."""
    (game,), runner = _picking(desk, 1)
    desk.late = late
    runner.toggle()
    clicks = [Game.VOTES[0], (200, 400), Game.VOTES[1]]
    for x, y in clicks:
        desk.you_click(runner, 1, x, y)
        _play(desk, runner, 2)
    _play(desk, runner, 3)
    assert _where(runner.cfg) == _steps(clicks) and game.runs == 1
    _play(desk, runner, 150)                            # that night, its end, Play Again, and the same night once more
    assert game.runs >= 3 and _where(runner.cfg) == _steps(clicks)
    assert len([text for _, text in runner.said if "remembered" in text]) == 1


def test_picks_nothing_while_you_are_picking(desk):
    (game,), runner = _picking(desk, 1, vote_steps=[[0.5, 0.9]])
    desk.you_click(runner, 1, *Game.VOTES[0])
    runner.toggle()
    before = len(game.events)
    _play(desk, runner, 30)
    assert len(game.events) == before
    desk.you_click(runner, 1, *Game.VOTES[1])
    _play(desk, runner, 4)
    assert _where(runner.cfg) == _steps()


def test_clicks_that_come_before_its_next_look_count_too(desk):
    game = desk.open(1, Game("night", NIGHT, seconds=15))
    runner = _runner(all_windows=True)
    game.go("end"), runner.turn()
    desk.you_click(runner, 1, 544, 605)                 # Play Again, that isn't part of it
    game.go("choose")
    for x, y in Game.VOTES:
        desk.you_click(runner, 1, x, y)
    _play(desk, runner, 1)
    assert _where(runner.cfg) == _steps()


def test_takes_as_long_as_you_did(desk):
    """On a slow computer the next page comes up late, and a click before that is lost."""
    (game,), runner = _picking(desk, 1)
    game.PAGE_S = 2
    for x, y in Game.VOTES:
        desk.you_click(runner, 1, x, y)
        desk.clock.sleep(2.2)
    runner.toggle()
    _play(desk, runner, 85)
    assert game.runs == 3                               # the night you picked, and the same once more
    runner.cfg["vote_steps"][1][2] = 600                # you had a coffee in between
    _until(desk, runner, lambda: game.runs == 4, 90)


def test_picking_in_two_windows_in_turn(desk):
    _, runner = _picking(desk, 1, 2)
    runner.own(2, True)
    for x, y in Game.VOTES:
        for hwnd in (1, 2):
            desk.you_click(runner, hwnd, x, y)
            desk.clock.sleep(1)
    _play(desk, runner, 1)
    for b in runner.bots.values():
        assert _where(b.cfg) == _steps() and b.cfg["vote_steps"][1][2] == 2


def test_picks_the_night_again_when_a_click_got_lost(desk):
    (game,), runner = _picking(desk, 1, vote_steps=_steps())
    game.PAGE_S = 5
    runner.toggle()
    _play(desk, runner, 15)
    assert game.runs == 1 and game.screen == "choose"
    _play(desk, runner, 25)
    assert game.runs == 2 and _where(runner.cfg) == _steps()


def test_adds_what_you_click_when_its_own_clicks_were_not_enough(desk):
    (game,), runner = _picking(desk, 1, vote_steps=_steps(Game.VOTES[:1]))
    runner.toggle()
    _play(desk, runner, 5)
    desk.you_click(runner, 1, *Game.VOTES[1])
    _play(desk, runner, 4)
    assert _where(runner.cfg) == _steps()


def test_clicks_elsewhere_are_not_remembered(desk):
    _, runner = _picking(desk, 1)
    desk.open(2, Idle("lobby_1"))
    runner.refresh(), runner.turn()
    desk.you_click(runner, 2, 300, 300)                 # another account
    desk.you_click(runner, 77, 300, 300)                # another program
    desk.you_click(runner, 1, 1500, 300)                # beside the window
    for x, y in Game.VOTES:
        desk.you_click(runner, 1, x, y)
    _play(desk, runner, 3)
    assert _where(runner.cfg) == _steps()


def test_the_night_you_pick_belongs_to_the_account_if_it_has_its_own_settings(desk):
    desk.sign_in(11, "Kiki_77"), desk.sign_in(12, "Momo88")
    _, runner = _picking(desk, 11, 12)
    runner.own(11, True)
    for x, y in [(595, 277), *Game.VOTES]:
        desk.you_click(runner, 11, x, y)
    for x, y in Game.VOTES:
        desk.you_click(runner, 12, x, y)
    _play(desk, runner, 3)
    assert _where(runner.bots[11].cfg) == _steps([(595, 277), *Game.VOTES])
    assert _where(runner.cfg) == _where(runner.bots[12].cfg) == _steps()
    desk.games[11].go("choose"), _play(desk, runner, 1)
    desk.in_front = 11
    runner.clear()
    assert runner.bots[11].cfg["vote_steps"] == [] and _where(runner.cfg) == _steps()


OTHER = [(595, 277), *Game.VOTES]                       # another night


def _two_nights(desk, *more):
    """You pick one night in the window of Kiki_77, and then another one in that of Momo88."""
    for hwnd, name in ((11, "Kiki_77"), (12, "Momo88"), (13, "Lulu_5")):
        desk.sign_in(hwnd, name)
    _, runner = _picking(desk, 11, 12, *more)
    for hwnd, clicks in ((11, OTHER), (12, Game.VOTES)):
        for x, y in clicks:
            desk.you_click(runner, hwnd, x, y)
    _play(desk, runner, 3)
    return runner


def test_every_account_goes_on_with_the_night_you_picked_in_its_window(desk):
    """The last one picked used to count for all of them, and when that didn't work in a window, the one from before that: so an
    account was sent to the night of another one."""
    runner = _two_nights(desk, 13)
    for hwnd, clicks in ((11, OTHER), (12, Game.VOTES)):
        assert runner.bots[hwnd]._ways() == [runner.bots[hwnd].cfg["vote_steps"]] and _where(runner.bots[hwnd].cfg) == _steps(clicks)
    assert _where(runner.bots[13].cfg) == _steps()       # you haven't picked one there, so it goes by the last one
    kept = json.loads(json.dumps(runner.cfg))
    runner = _runner(**kept)                             # also when the app is opened again
    runner.refresh()
    assert [_where(runner.bots[hwnd].cfg) for hwnd in (11, 12, 13)] == [_steps(OTHER), _steps(), _steps()]


def test_its_own_settings_begin_with_the_night_you_picked_there(desk):
    runner = _two_nights(desk)
    runner.own(11, True)
    assert _where(runner.bots[11].cfg) == _steps(OTHER)
    runner.own(11, False)
    assert _where(runner.bots[11].cfg) == _steps(OTHER)


def test_f7_forgets_the_nights_of_all_accounts(desk):
    runner = _two_nights(desk)
    desk.games[12].go("choose"), _play(desk, runner, 1)
    desk.in_front = 12
    runner.clear()
    assert not any(b.cfg["vote_steps"] or b.cfg["steps_before"] for b in runner.bots.values())


@pytest.mark.parametrize("where", ["another program", "lobby", "end"])
def test_f7_forgets_nothing_anywhere_else(desk, where):
    """Many other programs have that key, too, so it wasn't meant for the nights then."""
    runner = _two_nights(desk)
    desk.in_front = 77
    if where != "another program":
        desk.in_front = 12
        desk.games[12].go(where), _play(desk, runner, 1)
        assert runner.bots[12].screen == where
    kept = json.dumps(runner.cfg)
    runner.clear()
    assert json.dumps(runner.cfg) == kept and _where(runner.bots[11].cfg) == _steps(OTHER)
    assert runner.said[-1][1].startswith("F7 forgot nothing")


def test_f7_on_a_later_page_of_the_picker(desk):
    """That one looks like nothing it knows, but you are still picking."""
    _, runner = _picking(desk, 1, vote_steps=_steps(OTHER))
    desk.you_click(runner, 1, *Game.VOTES[0])
    _play(desk, runner, 1)
    assert runner.bots[1].screen == "loading"
    runner.clear()
    assert runner.cfg["vote_steps"] == []


def test_a_night_you_picked_before_its_name_was_known(desk):
    """The account had another one until then."""
    _, runner = _picking(desk, 11, accounts={"Kiki_77": {"picked": {"vote_steps": _steps(OTHER), "steps_before": []}}})
    for x, y in Game.VOTES:
        desk.you_click(runner, 11, x, y)
    _play(desk, runner, 1)
    desk.sign_in(11, "Kiki_77")
    runner.refresh()
    assert runner.bots[11].name == "Kiki_77" and _where(runner.bots[11].cfg) == _steps()


def test_another_account_in_the_same_window_has_its_own_night(desk):
    runner = _two_nights(desk)
    desk.sign_in(11, "Lulu_5"), runner.names.forget(11)
    runner.refresh()
    assert runner.bots[11].name == "Lulu_5" and _where(runner.bots[11].cfg) == _steps()
    assert _where(runner.cfg["accounts"]["Kiki_77"]["picked"]) == _steps(OTHER)


def test_f6_while_picking_says_where_the_night_is_chosen(desk):
    _, runner = _picking(desk, 1)
    desk.in_front, desk.at = 1, (640, 360)
    runner.mark()
    assert runner.cfg["vote_steps"] == [] and "Night to play" in runner.said[-1][1]


def test_a_slow_computer_gets_longer_breaks(desk, monkeypatch):
    """Looking takes a quarter of the time at most. Time spent on a step counts as a break: that is mostly waiting."""
    desk.open(1, Idle("lobby_1")), desk.open(2, Idle("lobby_1"))
    runner = _runner(all_windows=True)
    runner.refresh(), runner.toggle()
    desk.clock.sleep(R.BEGIN_S)                              # not in the first moments after Start
    runner.turn()
    assert runner.pause() == 0.15
    monkeypatch.setattr(B.Bot, "observe", lambda self: desk.clock.sleep(0.2))
    runner.turn()
    assert runner.pause() == pytest.approx(1.2)
    monkeypatch.setattr(B.Bot, "wants_hands", lambda self, now: True)
    monkeypatch.setattr(B.Bot, "act", lambda self, hands, now: desk.clock.sleep(2))
    runner.turn()
    assert runner.pause() == 0.15
    for b in runner.bots.values():
        b.screen, b.match = "match", B.Match(0.0, units=[B.Unit(0.5, 0.5, "1")])
    for step, steps in ((0.8, 3), (0.1, 1)):                 # the looks between two steps count as well. With a long break to
        monkeypatch.setattr(B.Bot, "act", lambda self, hands, now: desk.clock.sleep(step) or vars(self).update(fresh=True))
        began = desk.clock.now                               # come it leaves it at one: nobody looks at the others meanwhile
        runner.turn()
        assert runner.working == pytest.approx(steps * step)
        assert desk.clock.now - began + runner.pause() == pytest.approx(4 * runner.looking)
    monkeypatch.setattr(B.Bot, "observe", lambda self: desk.clock.sleep(1.9))
    runner.turn()                                            # on one this slow there is hardly a break, but still one step
    assert runner.working == pytest.approx(0.1) and runner.pause() == pytest.approx(R.ROUND_S - 3.8)


@pytest.mark.parametrize("free, why", [(0.2, "Its memory is full"), (6.0, "asleep")])
@pytest.mark.parametrize("where", ["look", "step", "break"])
def test_says_so_when_the_computer_stands_still(desk, monkeypatch, where, free, why):
    """One tester lost night after night, and nobody could tell why: up to two minutes went by between two looks, and one between two keys."""
    desk.open(1, Idle("match_night_15x"))
    runner, stands = _runner(all_windows=True), [0.0]
    desk.memory = lambda: (8.0, free)
    runner.refresh(), runner.toggle()

    def takes(what, usual):
        desk.clock.sleep(usual + (stands[0] if what == where else 0))

    monkeypatch.setattr(B.Bot, "observe", lambda self: takes("look", 0.4) or vars(self).update(screen="match", fresh=True))
    monkeypatch.setattr(B.Bot, "wants_hands", lambda self, now: True)
    monkeypatch.setattr(B.Bot, "act", lambda self, hands, now: takes("step", 6.0))
    sleep = desk.clock.sleep
    monkeypatch.setattr(desk.clock, "sleep", lambda s: sleep(s + (stands[0] if where == "break" and s <= 0.1 else 0)))

    def still():
        return [text for who, text in runner.said if "stood still" in text]

    def rounds(n):
        for _ in range(n):
            runner.turn(), runner._rest()

    rounds(60)
    assert still() == []                                     # a slow one isn't one that stands still
    stands[0] = 40.0
    rounds(1)
    stands[0] = 0.0
    assert len(still()) == 1 and re.search("for 4\\d s", still()[0]) and why in still()[0]
    stands[0] = 25.0
    rounds(2)
    stands[0] = 0.0
    assert len(still()) == 1                                 # not a line each time
    rounds(100)                                              # more than ten minutes of them
    assert len(still()) == 1
    stands[0] = 30.0
    rounds(1)
    assert len(still()) == 2 and re.search(r"[3-9]\d* times, for up to 3\d s", still()[1]), still()
    runner.toggle()
    sleep(8 * 3600)                                          # one that is asleep while nothing plays loses nothing
    rounds(1)
    assert len(still()) == 2


@pytest.mark.parametrize("waits", [None, 2], ids=["all want the mouse", "one has nothing to do"])
def test_finds_out_only_what_the_next_account_has_to_do(desk, monkeypatch, waits):
    """On Christmas Endless that can take a slow computer seconds. With four accounts there it did so for all of them in every round, and again in the
    next one for the three that hadn't had the mouse. So 12 seconds went by from one look to the next, and every run was over at wave 3."""
    for hwnd in 1, 2, 3, 4:
        desk.open(hwnd, Idle("match_night_15x"))
    runner, asked, had = _runner(all_windows=True), [], []
    runner.refresh(), runner.toggle()

    def looks(self):
        self.screen, self.match, self.fresh = "match", self.match or B.Match(desk.clock.now), True

    def wants(self, now):
        asked.append(self.win.hwnd), desk.clock.sleep(3)
        return self.win.hwnd != waits
    monkeypatch.setattr(B.Bot, "observe", looks), monkeypatch.setattr(B.Bot, "wants_hands", wants)
    monkeypatch.setattr(B.Bot, "act", lambda self, hands, now: had.append(self.win.hwnd) or desk.clock.sleep(1))
    while len(had) < 12:
        runner.turn()
    order = [hwnd for hwnd in (1, 2, 3, 4) if hwnd != waits]
    assert had == order * (12 // len(order))
    assert len(asked) - asked.count(waits) <= len(had) + 1, asked


def test_each_account_plays_with_its_own_settings(desk):
    games = [desk.open(hwnd, Game("night", ["match_night_15x"] * 4, 20)) for hwnd in (11, 12)]
    desk.sign_in(11, "Kiki_77"), desk.sign_in(12, "Momo88")
    runner = _runner(all_windows=True)
    runner.refresh(), runner.own(11, True)
    runner.bots[11].own["slots"] = ["2"]
    runner.bots[11].own["upgrade"] = False
    runner.cfg["slots"], runner.running = ["1"], True
    _play(desk, runner, 60)
    pressed = [{k for what, k, *_ in g.events if what == "key"} for g in games]
    assert "2" in pressed[0] and not pressed[0] & {"1", "E"}
    assert "1" in pressed[1] and "E" in pressed[1] and "2" not in pressed[1]


def test_endless_has_slots_of_its_own(desk):
    """A tester uses every unit on Endless, but not on a night."""
    endless, night = desk.open(1, Game("endless", ENDLESS[:2], 200)), desk.open(2, Game("night", NIGHT, 200))
    runner = _runner(all_windows=True, slots=["1"], endless_slots=["1", "2"])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 60)
    assert {u[2] for u in endless.units} == {"1", "2"} and {u[2] for u in night.units} == {"1"}


@pytest.mark.parametrize("on", [True, False])
def test_keeps_the_one_window_lock_open(desk, on):
    runner = _runner(several=on)
    runner.refresh(), runner.refresh()
    assert desk.lock == [on, on] and runner.several == (True if on else None)


def test_says_when_the_lock_could_not_be_freed(desk, monkeypatch):
    monkeypatch.setattr(desk, "several_windows", lambda on: False)
    runner = _runner(several=True)
    runner.refresh(), runner.refresh()
    assert runner.several is False
    assert len([text for _, text in runner.said if "close every Roblox window" in text]) == 1


def test_a_window_that_does_not_play_still_has_a_picture(desk):
    """So you can see which account is which before you pick."""
    desk.open(11, Idle("lobby_1")), desk.open(12, Idle("match_night_15x"))
    runner = _runner()
    for _ in range(4):
        runner.turn()
    assert all(b.frame is not None for b in runner.bots.values())


# ---------------------------------------------------------------- the night after the night

@pytest.mark.parametrize("won", [True, False], ids=["won", "lost"])
@pytest.mark.parametrize("size", [(816, 638), (960, 1017), (1280, 720), (1366, 705), (3440, 1377)], ids=lambda s: "%dx%d" % s)
def test_plays_the_night_again_in_a_window_of_any_shape(desk, monkeypatch, size, won):
    """The first tester had a small window: the end screen was taken for a match there, and they ended up in the lobby."""
    monkeypatch.setattr(Game, "SIZE", size)
    monkeypatch.setattr(Game, "WON", won)
    x, y, s = shapes.page(*size)                             # the box of the second game isn't at the same place in all of them
    monkeypatch.setattr(Game, "VOTES", [((x + 29.5 * s) * 1280 / size[0], (y - 83.5 * s) * 720 / size[1]), Game.VOTES[1]])
    (game,), runner = _picking(desk, 1)
    runner.toggle()
    for x, y in Game.VOTES:
        desk.you_click(runner, 1, x, y)
        _play(desk, runner, 2)
    _play(desk, runner, 170)
    stats = runner.bots[1].stats
    assert game.runs >= 3 and game.missed == 0
    over = game.runs - 2                                # the first one was there before anything was picked
    assert (stats["wins"], stats["losses"]) == ((over, 0) if won else (0, over))
    assert any("match started" in text and "%d x %d" % size in text for _, text in runner.said)


@pytest.mark.parametrize("mode, waves, lost", [("night", NIGHT, 0), ("night", NIGHT, 3), ("endless", ENDLESS[:2], 0)],
                         ids=["night", "clicks get lost", "endless"])
def test_presses_yes_until_it_took_and_no_longer(desk, monkeypatch, mode, waves, lost):
    """After a night there are ten seconds for it, and the game shows which of the two was pressed."""
    monkeypatch.setattr(Game, "DEAF", lost)
    game = desk.open(1, Game(mode, waves, seconds=5))
    game.go("end")
    runner = _runner(vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _play(desk, runner, 12)
    assert game.screen in ("teleport", "loading") and game.missed == 0
    assert sum(e[0] == "click" for e in game.events) == lost + 1


def test_the_end_of_a_night_comes_before_what_the_others_need(desk):
    """Whoever isn't there within ten seconds is sent back to the lobby. Placing a unit can take a few of them."""
    busy = [desk.open(hwnd, Game("night", NIGHT, seconds=4000)) for hwnd in (1, 2, 3, 4, 5)]
    for game in busy:
        game.CAP, game.PAYS, game.fits = 99, 3000, lambda x, y: False          # rich, and no spot is ever good enough
    ends = desk.open(6, Game("night", NIGHT, seconds=8))
    runner = _runner(all_windows=True, vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _play(desk, runner, 240)
    assert ends.runs >= 4 and ends.screen != "lobby"


def test_an_end_screen_it_cannot_read(desk, monkeypatch):
    """Should it ever look different: a match that lost its waves, its money and its cards is over, and YES is always
    at the same place."""
    monkeypatch.setattr(Game, "END", {"shown": ()})
    game = desk.open(1, Game("night", NIGHT, seconds=15))
    runner = _runner(vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _play(desk, runner, 160)
    assert game.runs >= 3 and game.missed == 0
    assert len([text for _, text in runner.said if "looks different" in text]) == game.runs - 1


def test_a_match_with_something_in_front_of_it_is_not_over(desk):
    """A menu over the waves, the money and the cards. The speed button still says 1.5x, on an end screen it says 1x."""
    game = desk.open(1, Idle("match_night_15x"))
    runner = _runner(slots=[])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 5)
    game.image = game.image.copy()
    game.image[:, 100:] = 40
    game.image[0, :3] = 0
    before = len(game.events)
    _play(desk, runner, 30)
    assert game.events[before:] == [] and runner.bots[1].screen == "match"


# ---------------------------------------------------------------- an evening with three accounts

def test_three_accounts_on_endless_and_a_night(desk):
    endless = desk.open(1, Game("endless", ENDLESS, seconds=25))
    night = desk.open(2, Game("night", NIGHT, seconds=45))
    lobby = desk.open(3, Idle("lobby_1"))
    yours = desk.open(4, Idle("match_night_15x"))        # a window you play yourself
    runner = _runner(vote_steps=[[x / 1280, y / 720] for x, y in Game.VOTES])
    runner.refresh()
    for hwnd in (1, 2, 3):
        runner.play(hwnd, True)
    runner.toggle()
    start = desk.clock.now
    while desk.clock.now - start < 420:
        runner.turn()
        desk.clock.sleep(0.5)

    first, second = runner.bots[1].stats, runner.bots[2].stats
    assert endless.runs >= 2 and first["runs"] >= 1 and first["best_wave"] == 150
    assert first["sold"] == endless.sold >= 6                                     # all of the first run's units
    assert night.runs >= 2 and second["losses"] >= 1 and second["sold"] == 0
    assert first["placed"] > 6 and second["placed"] > 6                           # and both started over
    assert first["upgrades"] >= 18 and second["upgrades"] >= 18                   # six units, three upgrades each
    assert lobby.events == [] and yours.events == []
    assert not [text for _, text in runner.said if "failed" in text]


NAMES = "TestFox_11", "TestFox_12", "SomebodyElse", "Nobody_7"            # accounts of the same person are often called nearly the same


class Shared(Game):
    """One run of Endless that several accounts play together. The units of all of them stand close to each other, and a click opens the
    card of the one in front, whoever's it is: at the side of the screen, with its owner above it. Only the owner can upgrade or sell it.
    The card closes at once whoever sells one, but only the owner's unit is gone a moment later."""
    PAYS = 400
    LATE = 0.2                  # so much later it is gone
    KEY = CLICK = True          # whether X does something, and a click on Sell
    STAYS = False               # whether a card stays open when it is somebody else's

    def __init__(self, name, field, waves=ENDLESS, seconds=40):
        self.name, self.field = name, field
        super().__init__("endless", waves, seconds)

    def new_match(self):
        super().new_match()
        self.units = self.field                     # x, y, slot, level, what it cost, whose it is, and when it is gone

    def tick(self):
        super().tick()
        self.field[:] = [u for u in self.field if self.clock.now < u[6]]
        if self.card not in self.field:
            self.card = None

    def own(self):
        return [u for u in self.field if u[5] == self.name]

    def full(self, slot):
        return sum(u[2] == slot for u in self.own()) >= self.CAP

    def fits(self, x, y):
        return y > 215 and all(abs(x - u[0]) > 26 or abs(y - u[1]) > 14 for u in self.field)

    def stand(self, img):
        for x, y, *_ in sorted(self.field, key=lambda u: u[1]):                    # no two of them look the same
            img[y - 22:y + 22, x - 14:x + 14] = np.random.default_rng(x * y).integers(0, 255, (11, 7, 3)).repeat(4, 0).repeat(4, 1)

    def which(self):
        return *self.card[:2], self.card[3]

    def show(self, img):
        _, (x, y), _ = shapes.owned(img, self.card[5], "MAX" if self.card[3] == 4 else f"$ {int(self.card[4] * 1.3)}")
        damage = f"DAMAGE: {50 + 9.7 * NAMES.index(self.card[5]):.1f}"                     # the units of each account are of another level
        cv2.putText(img, damage, (x + 40, y + 90), cv2.FONT_HERSHEY_PLAIN, 1.4, (0, 0, 230), 2)

    def on_card(self, x, y):
        """What a click on the card that is open hits: "Sell", nothing (""), or None if it is beside it."""
        card, (left, top), sell = shapes.side_card(1280, 720)
        if left <= x < left + card.shape[1] and top <= y < top + card.shape[0]:
            return "Sell" if math.dist((x, y), sell) < 30 else ""

    def on_map(self, x, y):
        if self.holding:
            before = len(self.field)
            super().on_map(x, y)
            for u in self.field[before:]:
                u += [self.name, math.inf]
            return
        hit = self.on_card(x, y) if self.card else None
        if hit is None:
            self.card = max((u for u in self.field if abs(x - u[0]) <= 16 and abs(y - u[1]) <= 24), key=lambda u: u[1], default=None)
        elif hit and self.CLICK:
            self.sell()

    def sell(self):
        if self.card[5] == self.name and self.card[6] == math.inf:
            self.card[6], self.sold = self.clock.now + self.LATE, self.sold + 1
            self.money += self.card[4] / 2
        elif self.STAYS:
            return
        self.card = None

    def on_key(self, k):
        if k == "X" and self.card:
            self.events.append(("key", k))
            if self.KEY:
                self.sell()
        elif k != "E" or self.card and self.card[5] == self.name:
            super().on_key(k)
        else:
            self.events.append(("key", k))


class Above(Shared):
    """The same with the cards above the units, as most people have it. BIG: how near the camera is. At 1 nobody can read whose unit it
    is, and at 3 the wave and the money are in front of some of those lines."""
    BIG = 1

    def show(self, img):
        shapes.owned_above(img, self.card[5], self.FULL, *self.corner(), self.BIG)

    def corner(self):
        x, y = self.card[:2]
        return min(1279 - 80 * self.BIG, max(0, x - 40 * self.BIG)), max(0, y - 30 - 42 * self.BIG)

    def on_card(self, x, y):
        (left, top), (sx, sy) = self.corner(), self.SELL[4]
        return "Sell" if abs(x - left - sx * self.BIG) <= 10 * self.BIG and abs(y - top - sy * self.BIG) <= 3 * self.BIG else None


def _together(desk, names=NAMES, **settings):
    """Such a run from its beginning until just before the wave at which they sell everything."""
    field = []
    games = [desk.open(hwnd, Shared(name, field)) for hwnd, name in enumerate(names, 1)]
    for hwnd, name in enumerate(names, 1):
        desk.sign_in(hwnd, name)
    runner = _runner(all_windows=True, vote_steps=_steps(), **settings)
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 158)
    return games, runner, [runner.bots[hwnd] for hwnd in range(1, len(names) + 1)]


def _crowd(desk, kind=Shared, known=None, groups=5, names=NAMES, **more):
    """At that wave, with units that hide each other in part: in groups of four, one of each account. names: the accounts that the app
    plays. known: which ones Roblox's log says are in those windows, if that isn't the same."""
    field = [[150 + 200 * i + right, 290 + 90 * (i % 3) + down, "1", 4, 1300, NAMES[(i + n) % 4], math.inf]
             for i in range(groups) for n, (right, down) in enumerate([(0, 0), (9, 14), (-10, 27), (2, 41)])]
    games = [desk.open(hwnd, kind(name, field, ENDLESS[-1:])) for hwnd, name in enumerate(names, 1)]
    for game in games:
        vars(game).update(more)
    for hwnd, name in enumerate(names if known is None else known, 1):
        desk.sign_in(hwnd, name)
    runner = _runner(all_windows=True, vote_steps=_steps())
    runner.refresh()
    while not all(b.match and b.match.wave == 150 for b in runner.bots.values()):          # it has a look before you press Start
        runner.turn()
        desk.clock.sleep(0.5)
    bots = [runner.bots[hwnd] for hwnd in range(1, len(names) + 1)]
    for game, bot in zip(games, bots):
        bot.match.units = [B.Unit(u[0] / 1280, u[1] / 720, "1", level=4, last_cost=1300, aims=((0, 0), (0, -17 / 720), (0, 17 / 720)))
                           for u in game.own()]
    runner.toggle()
    return games, runner, bots


def _told(runner):
    """Which windows have said by now what became of the units they had placed."""
    return {who: text for who, text in reversed(runner.said) if "units in this run" in text}


def test_four_accounts_in_one_run_sell_their_own_units_and_only_those(desk):
    """They stand among each other, so a click often opens a unit of somebody else, and that card closes, too, when you sell it."""
    games, runner, bots = _together(desk)
    had = [len(game.own()) for game in games]
    assert min(had) >= 4 and all(bot.stats["sold"] == 0 for bot in bots)
    _go_on(desk, runner, 60, until=lambda: not games[0].field)
    _go_on(desk, runner, 10)
    assert [bot.stats["sold"] for bot in bots] == [game.sold for game in games] == had
    assert games[0].field == [] and [bot.match.units for bot in bots] == [[]] * 4


@pytest.mark.parametrize("kind, more", [
    (Shared, {}), (Shared, {"known": ()}), (Shared, {"KEY": False}), (Shared, {"CLICK": False}), (Shared, {"STAYS": True}),
    (Above, {}), (Above, {"STAYS": True}), (Above, {"KEY": False}), (Above, {"BIG": 3}), (Above, {"BIG": 3, "known": ()})],
    ids=["at the side", "names unknown", "X does nothing", "only X", "others' cards stay", "above", "above, others' cards stay",
         "above, X does nothing", "above and near", "above and near, names unknown"])
def test_units_that_hide_each_other_are_sold_by_their_owners(desk, kind, more):
    """And what it says it has sold is really gone: here a click in the middle of a unit mostly opens the one in front of it. The run
    ends 20 seconds after the last unit is gone, which can be before the last account has been at every place once."""
    games, runner, bots = _crowd(desk, kind, **more)
    _go_on(desk, runner, 150, until=lambda: len(_told(runner)) == 4)
    assert [game.sold for game in games] == [5] * 4 and games[0].field == []
    assert [bot.stats["sold"] for bot in bots] == [5] * 4 and [(bot.match or bot.last).units for bot in bots] == [[]] * 4


@pytest.mark.parametrize("kind", [Shared, Above], ids=["at the side", "above and near"])
def test_two_accounts_whose_names_are_mixed_up_sell_their_own_units_as_well(desk, kind):
    """Then its own cards seem to be somebody else's. When it has been at all it has placed and some are left, it tries one of each
    name, and what works tells it what it is called."""
    games, runner, bots = _crowd(desk, kind, (NAMES[1], NAMES[0], *NAMES[2:]), BIG=3)
    _go_on(desk, runner, 240, until=lambda: not games[0].field)
    assert [game.sold for game in games] == [bot.stats["sold"] for bot in bots] == [5] * 4
    assert (bots[0].mine, bots[1].mine) == NAMES[:2]


@pytest.mark.parametrize("kind, more", [(Shared, {}), (Shared, {"known": ()}), (Above, {}), (Above, {"BIG": 3})],
                         ids=["at the side", "names unknown", "above", "above and near"])
def test_units_of_somebody_who_plays_without_the_app_are_left_alone(desk, kind, more):
    """They stay where they are, also in front of others. Then those can only be clicked at their head, their feet or their sides."""
    games, runner, bots = _crowd(desk, kind, names=NAMES[:3], **more)
    _go_on(desk, runner, 150, until=lambda: len(_told(runner)) == 3)
    assert [game.sold for game in games] == [bot.stats["sold"] for bot in bots] == [5] * 3 and len(games[0].field) == 5
    assert [bot.match.units for bot in bots] == [[]] * 3 and all(bot.match.theirs for bot in bots)
    assert all("sold 5 units in this run, 0 of those" in text for text in _told(runner).values())


@pytest.mark.parametrize("kind", [Shared, Above], ids=["at the side", "above"])
def test_says_so_when_nothing_can_be_sold(desk, kind):
    """That was so in a report, and the log didn't tell why."""
    games, runner, bots = _crowd(desk, kind, KEY=False, CLICK=False)
    _go_on(desk, runner, 300, until=lambda: len(_told(runner)) == 4)
    assert len(_told(runner)) == 4 and len(games[0].field) == 20 and [bot.stats["sold"] for bot in bots] == [0] * 4
    for text in _told(runner).values():
        assert "sold 0 units in this run, 5 of those it has placed are left" in text and " 0 didn't react" not in text


def test_says_now_and_then_how_far_it_is_with_selling(desk):
    """In the reports of runs that didn't end there was nothing between the first line about it and the end of the log."""
    games, runner, bots = _crowd(desk, KEY=False, CLICK=False)
    _go_on(desk, runner, 130)                            # after 30 seconds, and then after twice as long every time
    said = [text for who, text in runner.said if who == NAMES[0] and "still selling" in text]
    assert 2 <= len(said) <= 3 and all("0 sold, 5 of those it has placed are left, " in text for text in said)
    assert any("name" in text or "no card" in text for text in said)


def test_a_folder_that_opens_in_the_middle_of_a_step_gets_nothing(desk):
    """Or you switch to another program with the keyboard. The rest of the step would go there, as if you had done it."""
    game, opened = desk.open(1, Game("night", NIGHT, seconds=45)), []
    runner, pressed = _runner(), game.on_key

    def on_key(name):
        pressed(name)
        if name in Game.PRICES and not opened:
            opened.append(desk.clock.now)
            desk.in_front = 99
    game.on_key = on_key
    runner.refresh(), runner.play(1, True), runner.toggle()
    while not opened:
        _play(desk, runner, 1)
    done = len(game.events)
    _play(desk, runner, 3)
    assert desk.in_front == 99 and len(game.events) == done and game.units == []
    _play(desk, runner, 20)
    assert game.units and not [text for _, text in runner.said if "failed" in text]


def _speed_clicks(game):
    return sum(what == "click" and abs(at[0] - 46) < 25 and abs(at[1] - 577) < 20 for what, *at in game.events)


def test_gives_up_on_a_speed_that_is_not_unlocked(desk):
    """That takes a won night and being in the game's group. Until then every click only brings up a message."""
    game = desk.open(1, Idle("match_night_1x"))
    runner = _runner(slots=[])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 60)
    assert 3 <= _speed_clicks(game) < B.SPEED_TRIES     # not all of them at the beginning
    _play(desk, runner, 400)
    assert _speed_clicks(game) == B.SPEED_TRIES
    assert [text for _, text in runner.said if "1.5x" in text] == [B.NO_SPEED]
    game.image = _shot("end_lost_1")
    _play(desk, runner, 5)
    before, game.image = _speed_clicks(game), _shot("match_night_1x")
    _play(desk, runner, 400)                            # the next match: maybe it is unlocked by now
    assert _speed_clicks(game) == before + B.SPEED_AGAIN


def test_presses_the_speed_again_when_a_click_did_nothing(desk):
    """The first ones get lost here, and later it falls back to 1x."""
    game = desk.open(1, Idle("match_night_1x"))
    runner = _runner(slots=[])
    runner.refresh(), runner.toggle()
    for clicks in (4, 5):
        while _speed_clicks(game) < clicks:
            _play(desk, runner, 1)
            assert desk.clock.now < 1200
        game.image = _shot("match_night_15x")
        _play(desk, runner, 30)
        assert _speed_clicks(game) == clicks            # it is on, so that is left alone
        game.image = _shot("match_night_1x")


def test_does_not_press_the_speed_before_the_night_has_started(desk):
    """It is grey until then."""
    game = desk.open(1, Idle("match_night_1x"))
    lit, game.image = game.image, game.image.copy()
    game.image[545:610, 12:80] = (game.image[545:610, 12:80] * (140 / 255)).astype(np.uint8)
    runner = _runner(slots=[])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 20)
    assert _speed_clicks(game) == 0
    game.image = lit
    _play(desk, runner, 2)
    assert _speed_clicks(game) == 1
    game.image = _shot("match_night_15x")
    _play(desk, runner, 2)
    assert ("Account 1", "speed set to 1.5x") in runner.said


def test_a_window_with_nothing_to_do_stays_in_the_background(desk):
    """Everything placed and maxed: from then on the mouse is yours, but for a key press every ten minutes."""
    game = desk.open(1, Game("endless", ENDLESS[:3], seconds=60))
    other = desk.open(2, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    runner.play(1, True), runner.play(2, True), runner.toggle()
    start = desk.clock.now
    while desk.clock.now - start < 240:                                            # the last thing it tries is one more of those that
        runner.turn()                                                             # only make others stronger: they all have one
        desk.clock.sleep(0.5)
    assert [u[3] for u in game.units] == [4] * 6
    before, desk.switches = len(game.events), []
    start = desk.clock.now
    while desk.clock.now - start < 1900:
        runner.turn()
        desk.clock.sleep(5)
    assert len(desk.switches) <= 8                                                # two windows, half an hour
    assert set(game.events[before:]) == {("key", "Q")} and set(other.events) == {("key", "Q")}


@pytest.mark.parametrize("preview", ["said", "green", "red", "none"])
def test_upgrades_although_only_two_units_fit(desk, monkeypatch, preview):
    """The game says so when a unit is at its limit. But whatever it shows: no trying it over and over again."""
    monkeypatch.setattr(Game, "CAP", 1)
    monkeypatch.setattr(Game, "AT_LIMIT", preview)
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=400)) for hwnd in (1, 2)]
    runner = _runner(all_windows=True)
    runner.refresh(), runner.toggle()
    _play(desk, runner, 100)
    assert [[u[3] for u in g.units] for g in games] == [[4, 4], [4, 4]]
    before = [len(g.events) for g in games]
    _play(desk, runner, 900)
    tried = [sum(e in (("key", "1"), ("key", "2")) for e in g.events[n:]) for g, n in zip(games, before)]
    assert max(tried) <= 20


def test_the_one_that_only_makes_others_stronger_goes_down_after_the_others(desk):
    """The second card here is an Endo. With money for everything it went down first, as the dearest."""
    game = desk.open(1, Game("night", NIGHT, seconds=400))
    game.money = 3000
    runner = _runner()
    runner.refresh(), runner.toggle()
    _play(desk, runner, 60)
    order = [u[2] for u in game.units]
    assert order[:4] == ["1", "1", "1", "2"], (order, runner.said)
    assert ("Account 1", "slot 2 only makes others stronger, so it goes between them") in runner.said


def test_a_unit_at_its_limit_leaves_the_spots_to_the_others(desk, monkeypatch):
    monkeypatch.setattr(Game, "CAP", 1)
    monkeypatch.setattr(Game, "AT_LIMIT", "red")
    monkeypatch.setattr(Game, "PRICES", {"1": 600, "5": 20000})
    game = desk.open(1, Game("night", NIGHT, seconds=400))
    runner = _runner(slots=["1", "5"])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 260)
    assert [u[2] for u in game.units] == ["1", "5"]


@pytest.mark.parametrize("card", ["readable", "not readable"])
@pytest.mark.parametrize("preview", ["green", "red", "none"])
def test_units_that_are_too_dear_do_not_hold_up_the_others(desk, monkeypatch, preview, card):
    """What the game shows for a unit you can't pay for isn't known either."""
    monkeypatch.setattr(Game, "PRICES", {"1": 600, "2": 1000, "3": 7500, "4": 15000, "5": 20000})
    monkeypatch.setattr(Game, "TOO_DEAR", preview)
    monkeypatch.setattr(Game, "PAYS", 60)
    monkeypatch.setattr(B.PriceReader, "boosters", lambda self, img: dict.fromkeys("12345", False))       # all of them hit somebody
    if card == "not readable":
        monkeypatch.setattr(B.PriceReader, "read", lambda self, img: {})
    game = desk.open(1, Game("night", NIGHT, seconds=400))
    runner = _runner(slots=["1", "2", "3", "4", "5"])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 180)                             # when it can't read any price it upgrades the three of slot 1 first, because it
    #                                                      knows this map and has them down at once. But after one of slot 2 went down the
    #                                                      next one has to follow, however often that slot was tried in vain before
    tried = sum(e[0] == "key" and e[1] in "12345" for e in game.events)
    # With the price on the card it only tries what it can pay for, and each of the two cheap ones twice at its limit. And once in vain,
    # because it goes by studs and how far down the camera looks there, and here units have to be 34 pixels apart.
    assert len(game.units) >= 5 and tried <= (len(game.units) + 5 if card == "readable" else 60)


# ---------------------------------------------------------------- several steps in a row

def _rich(desk, windows=1, look=0.0, **more):
    """Games with money for everything. Every look takes a while."""
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=4000)) for hwnd in range(1, windows + 1)]
    for game in games:
        game.money = 1000000
        vars(game).update(more)
    grab = desk.grab
    desk.grab = lambda win: desk.clock.sleep(look) or grab(win)
    runner = _runner(all_windows=True, vote_steps=_steps())
    runner.refresh(), runner.toggle()
    return games, runner


def _go_on(desk, runner, seconds, until=lambda: False):
    """Like _play, with the breaks that it really makes."""
    end = desk.clock.now + seconds
    while desk.clock.now < end and not until():
        runner.turn()
        desk.clock.sleep(runner.pause())


def test_four_windows_get_on_quickly(desk):
    """They share one mouse. With a single step for each in turn, and one level a step, it was 60 units and levels."""
    games, runner = _rich(desk, windows=4, look=0.1, CAP=9)
    _go_on(desk, runner, 180)
    assert sum(u[3] for game in games for u in game.units) > 85               # a unit that was just placed is at level 1
    assert not [text for _, text in runner.said if "failed" in text]


def test_no_window_keeps_the_mouse_for_long(desk):
    games, runner = _rich(desk, windows=2, CAP=9)
    _go_on(desk, runner, 60)
    at = [when for when, _ in desk.switches]
    assert max(b - a for a, b in zip(at, at[1:])) < R.VISIT_S + 4             # looking for a place takes up to 3.5 seconds
    steps = sum(len(game.units) + sum(u[3] - 1 for u in game.units) for game in games)
    assert steps > 2 * len(at)


def test_something_on_top_of_one_window_does_not_slow_the_others(desk):
    """It hides all of its map. That window waits until it can go on there, and the mouse is free meanwhile."""
    games, runner = _rich(desk, windows=2, CAP=9)
    desk.covered = lambda hwnd, x, y: hwnd == 1 and y > 60
    _go_on(desk, runner, 80)
    assert sum(u[3] for u in games[1].units) > 45 and not games[0].units
    assert len([1 for _, text in runner.said if text == inputs.COVERED]) == 1
    tried = [when for when, hwnd in desk.switches if hwnd == 1]
    assert min(b - a for a, b in zip(tried, tried[1:])) > 4


def _in_the_middle(desk, monkeypatch, act):
    """A window that would never let go of the mouse by itself, and a second one, in which no unit can be paid for yet. act() happens
    while the first one is raising a unit."""
    monkeypatch.setattr(R, "VISIT_S", 1000)
    (busy, other), runner = _rich(desk, windows=2, CAP=30)
    other.money, other.PAYS, happened = 100, 0, []
    pressed = busy.on_key

    def on_key(name):
        pressed(name)
        if name == "E" and not happened and len(busy.units) > 6:
            happened.append(desk.clock.now)
            act(runner, other)
    busy.on_key = on_key
    _go_on(desk, runner, 200, until=lambda: happened)
    assert happened
    return busy, other, runner, happened[0]


def test_a_visit_ends_when_a_match_is_over_elsewhere(desk, monkeypatch):
    busy, other, runner, when = _in_the_middle(desk, monkeypatch, lambda runner, other: other.go("end"))
    _go_on(desk, runner, 9, until=lambda: other.yes)
    assert other.yes and other.missed == 0 and desk.clock.now - when < 5


def test_a_visit_ends_when_another_window_can_place_its_first_unit(desk, monkeypatch):
    busy, other, runner, when = _in_the_middle(desk, monkeypatch, lambda runner, other: vars(other).update(money=700))
    _go_on(desk, runner, 30, until=lambda: other.units)
    assert other.units and desk.clock.now - when < 6


def test_a_visit_ends_when_you_take_the_mouse(desk, monkeypatch):
    """It has just paid for a level. Later it goes on from there."""
    def take(runner, other):
        desk.at = 900, 650
    busy, other, runner, when = _in_the_middle(desk, monkeypatch, take)
    done, known = len(busy.events), runner.bots[1].match.units
    _go_on(desk, runner, 4)
    assert len(busy.events) == done and sum(u.level for u in known) == sum(u[3] for u in busy.units)
    _go_on(desk, runner, 15)
    assert busy.events[done] == ("key", "Q") and len(busy.events) > done + 10
    assert [u.level for u in known] == [u[3] for u in busy.units]


def test_a_visit_ends_when_you_stop_it(desk, monkeypatch):
    busy, other, runner, when = _in_the_middle(desk, monkeypatch, lambda runner, other: runner.toggle())
    done = len(busy.events)
    _go_on(desk, runner, 10)
    assert not runner.running and len(busy.events) == done


# ---------------------------------------------------------------- a game that doesn't do what it should

class Counts(Game):
    """Notes in every match how often it has to say that there can't be any more of a unit."""
    PAYS, matches = 1000, ()

    def new_match(self):
        super().new_match()
        self.vain = []
        self.matches = (*self.matches, self.vain)

    def on_map(self, x, y):
        if self.holding and self.fits(x, y) and self.full(self.holding):
            self.vain.append(self.holding)
        super().on_map(x, y)


def test_does_not_try_a_limit_anew_in_every_match(desk):
    """It did, and that takes some seconds for every slot. Now and then it does: the limit may be another one by then."""
    game = desk.open(1, Counts("night", NIGHT, seconds=10))
    runner = _runner(vote_steps=_steps(), upgrade=False)
    runner.refresh(), runner.toggle()
    _until(desk, runner, lambda: game.runs > B.KNOWN + B.TRUSTED + 1, seconds=900)
    tried = [len(vain) for vain in game.matches[:-1]]
    assert len(tried) == B.KNOWN + B.TRUSTED + 1 and all(tried[:B.KNOWN]) and all(tried[-1:]) and not any(tried[B.KNOWN:-1])
    game.CAP = 5                                         # it notices that, too, but not before it tries again
    _until(desk, runner, lambda: len(game.units) == 10, seconds=900)


@pytest.mark.parametrize("change", ["nothing", "the price", "the night", "the players", "only once so far", "one more fits"])
def test_forgets_a_limit_when_the_game_is_another(change):
    b = B.Bot(Win(1), {**config.DEFAULTS}, lambda *a: None)

    def match(units, price=600, night=1):
        b.plays = 1, night
        m = b.match = B.Match(0.0)
        m.wave, m.total = 3, 15
        slot = m.slots["1"] = B.Slot("1", price=price)
        m.units = [B.Unit(.1 * i, .5, "1") for i in range(units)]
        return slot
    match(3)
    b._know_limit(b.match.slots["1"])
    if change != "only once so far":
        match(3)
        b._know_limit(b.match.slots["1"])
    few = match(2)
    b._at_known_limit(few)
    assert not few.capped
    if change == "one more fits":
        match(4)                                         # one more could be placed after all
        b._know_limit(b.match.slots["1"])
    if change == "the players":
        b.server = "a1b2"
        other = B.Bot(Win(2), b.cfg, b.log)
        other.server = "a1b2"
        b.others = lambda: [other]
    slot = match(3, 650 if change == "the price" else 600, 2 if change == "the night" else 1)
    b._at_known_limit(slot)
    assert slot.capped is (change == "nothing")


def test_learns_no_limit_in_a_match_of_which_it_has_forgotten_units():
    """After it has begun anew with a match, it counts too few of its units there."""
    b = B.Bot(Win(1), {**config.DEFAULTS}, lambda *a: None)
    for partly in (True, True, False):
        b.plays = 1, 1
        m = b.match = B.Match(0.0, partly=partly)
        m.wave, m.total = 3, 15
        slot = m.slots["1"] = B.Slot("1", price=600)
        m.units = [B.Unit(.1, .5, "1")]
        b._know_limit(slot)
    assert [known[:2] for known in b.known.values()] == [[1, 1]]


class Stubborn(Game):
    """For a while it shows that a unit could stand there, but doesn't put it down."""
    vain = 0

    def on_map(self, x, y):
        if not self.holding or self.clock.now - self.since > 35:
            super().on_map(x, y)
        else:
            self.vain += 1


def test_a_unit_that_never_stood_anywhere_is_not_at_its_limit(desk):
    game = desk.open(1, Stubborn("night", NIGHT, seconds=400))
    runner = _runner()
    runner.refresh(), runner.toggle()
    _play(desk, runner, 30)                              # one try can take some seconds, and it has to be over before the 35
    assert game.vain >= 3 and game.units == [] and [text for _, text in runner.said if "limit" in text] == []
    _play(desk, runner, 90)
    assert len(game.units) >= 5


class Walled(Game):
    """At first all you see is a wall."""
    turned = 0

    def on_key(self, k):
        super().on_key(k)
        self.turned += k == "RIGHT"

    def fits(self, x, y):
        return self.turned > 0 and super().fits(x, y)

    def fitted(self):
        img = super().fitted()
        if self.turned or self.screen != "match":
            return img
        if ("wall", id(img)) not in self.cache:
            self.cache["wall", id(img)] = img, img.copy()
            view = self.cache["wall", id(img)][1][60:560]
            view[:] = view[:, ::-1] // 3
            view[:135, 345:935] = img[60:195, 345:935]
        wall = self.cache["wall", id(img)][1]
        wall[0, :3] = img[0, :3]
        return wall


def test_looks_somewhere_else_when_nothing_fits_there(desk):
    game = desk.open(1, Walled("night", NIGHT, seconds=400))
    runner = _runner()
    runner.refresh(), runner.toggle()
    _play(desk, runner, 45)
    assert game.turned == 1 and len(game.units) >= 2
    assert [text for _, text in runner.said if "camera" in text] == ["found no place for a unit, so it turned the camera"]
    assert "nothing fits where this map has room, so it must be another one" in [text for _, text in runner.said]


# ---------------------------------------------------------------- the person takes over in the middle of a step

def _taken_over(desk, how):
    """Plays until it holds a unit, then `how` happens while it looks for a spot. Returns what the game got after that,
    in the next four seconds."""
    game = desk.open(1, Game("night", NIGHT, seconds=400))
    runner = _runner()
    runner.refresh(), runner.toggle()
    wait, at = desk.clock.sleep, []

    def sleep(seconds):
        wait(seconds)
        if game.holding and not at:
            at.append(len(game.events))
            how(runner)
    desk.clock.sleep = sleep
    _play(desk, runner, 40)
    _until_it_happened = at[0]
    return game, runner, _until_it_happened


def test_f1_stops_it_at_once(desk):
    game, runner, n = _taken_over(desk, lambda runner: runner.toggle())
    assert not runner.running and game.events[n:] == []
    runner.toggle()
    _play(desk, runner, 30)
    assert game.events[n] == ("key", "Q") and len(game.units) == 6          # puts the unit away first, then goes on


def test_lets_go_at_once_when_you_take_the_mouse(desk):
    took = []

    def take(runner):
        desk.at = (900, 650)
        took.append(desk.clock.now)
    game, runner, n = _taken_over(desk, take)
    assert runner.running and game.events[n] == ("key", "Q")
    assert not [text for _, text in runner.said if "failed" in text]


def test_start_says_when_nobody_plays(monkeypatch, tmp_path):
    said = []
    r = R.Runner({**config.DEFAULTS, "ids": {}}, lambda who, text: said.append(text))
    r.toggle()
    assert r.running and "no account is switched on" in said[-1]
    r.toggle()
    r.chosen.add(1)
    r.toggle()
    assert said[-1] == "started"


def test_start_switches_the_only_window_on(desk):
    """That one was found while the one from before was still open, so nobody knew which of them should play."""
    desk.open(11, Idle("lobby_1")), desk.open(12, Idle("lobby_1"))
    runner = _runner()
    runner.refresh(), desk.games.pop(11), runner.refresh()
    assert runner.chosen == set()
    runner.toggle()
    assert runner.chosen == {12} and runner.said[-1] == ("", "started")


@pytest.mark.parametrize("on", [True, False])
def test_takes_its_pictures_from_the_screen_when_that_is_switched_on(desk, on):
    desk.open(11, Idle("lobby_1"))
    _play(desk, _runner(from_screen=on), 2)
    assert desk.only_screen is on


def test_does_that_by_itself_when_the_game_flashes(desk, monkeypatch):
    """And it remembers it, so there is no flashing at all the next time."""
    saved = []
    monkeypatch.setattr(R.config, "save", lambda cfg: saved.append(cfg["from_screen"]))
    desk.open(11, Idle("lobby_1"))
    runner = _runner()
    _play(desk, runner, 2)
    assert desk.only_screen is False and not any(saved)
    desk.flashing = True
    _play(desk, runner, 3)
    assert desk.only_screen is True and runner.cfg["from_screen"] and saved[-1]
    assert [text for _, text in runner.said].count(R.FLASHES) == 1


def test_the_computer_stays_awake_while_it_plays(desk):
    """Overnight nobody touches the mouse, and asleep it plays nothing."""
    desk.open(11, Idle("lobby_1")), desk.open(12, Idle("lobby_1"))
    runner = _runner()
    _play(desk, runner, 2)
    runner.toggle()
    _play(desk, runner, 2)
    assert True not in desk.awake                         # no account is switched on yet
    runner.play(11, True)
    _play(desk, runner, 2)
    assert desk.awake == [True]
    del desk.games[11]                                    # that Roblox is gone
    _play(desk, runner, 8)
    assert desk.awake == [True, False]
    runner.play(12, True)
    _play(desk, runner, 2), runner.toggle(), _play(desk, runner, 2)
    assert desk.awake == [True, False, True, False]


def test_start_leaves_off_what_you_switched_off(desk):
    desk.open(11, Idle("lobby_1"))
    runner = _runner()
    runner.refresh(), runner.play(11, False), runner.toggle()
    assert runner.chosen == set() and "no account is switched on" in runner.said[-1][1]


# ---------------------------------------------------------------- a night chosen in the app

class Picked(Game):
    """Its nights are picked on the whole page. plays: which ones it played."""
    COUNT_S = 0                 # from the vote until the page goes away

    def __init__(self, mode="night", waves=NIGHT, seconds=10, **page):
        super().__init__(mode, waves, seconds)
        self.how, self.plays, self.others, self.voted_at = page, [], None, None

    def go(self, screen):
        super().go(screen)
        if screen == "choose":
            self.page = (night_page.Endless if self.mode == "endless" else night_page.Night)(**self.how)

    def tick(self):
        super().tick()
        if self.screen == "choose":
            self.page.now = self.clock.now
            self.voted_at = self.page.voted and (self.voted_at or self.clock.now)
            if self.voted_at and self.clock.now - self.voted_at >= self.COUNT_S:
                self.plays.append(self.others or self.page.voted)       # others: what somebody else voted for
                self.voted_at = None
                self.go("votes")

    def picture(self):
        self.tick()
        if self.screen == "votes":
            return night_page.votes(**self.plays[-1]) if self.mode == "night" else night_page.endless_votes(self.plays[-1]["game"])
        return self.page.image() if self.screen == "choose" else super().picture()

    def on_click(self, x, y):
        self.tick()
        if self.screen == "choose":
            Idle.on_click(self, x, y)
            self.page.click(x, y)
        else:
            super().on_click(x, y)


HARD = {"game": 2, "night": 4, "level": "Nightmare"}
OLD, OLDER = _steps([(595, 277), (927, 289), (926, 511)]), {"game": 1, "night": 2, "level": "Easy"}      # how you picked that one


def test_somebody_new_only_presses_start(desk):
    """Nothing is chosen, and nothing was picked before."""
    game, runner, wrong = _watched(desk, Picked())
    _play(desk, runner, 130)
    assert game.runs >= 3 and wrong == [] and all(play == {"game": 1, "night": 1, "level": "Easy"} for play in game.plays)


def test_four_accounts_pick_at_the_same_time_on_a_slow_computer(desk):
    """Most of the time each of them only waits for the mouse. That counted as well, so the last ones gave up."""
    games, want = [desk.open(hwnd, Picked()) for hwnd in (1, 2, 3, 4)], {"game": 1, "night": 3, "level": "Hard"}
    runner, grab = _runner(all_windows=True, night=want), desk.grab
    runner.refresh(), runner.toggle()
    for game in games:
        game.go("choose")
    desk.clock.sleep(R.BEGIN_S)
    desk.grab = lambda win: desk.clock.sleep(1.5) or grab(win)
    _go_on(desk, runner, 200, until=lambda: all(game.plays for game in games))
    assert [game.plays[:1] for game in games] == [[want]] * 4
    assert not [text for _, text in runner.said if "yourself" in text]


def test_what_you_picked_in_the_game_before_start_counts(desk):
    game, runner, wrong = _watched(desk, Picked())
    runner.toggle()
    game.go("choose"), _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1), ("night", 2), "vote")
    runner.toggle()
    _play(desk, runner, 130)
    assert len(game.plays) >= 2 and all(play == OLDER for play in game.plays)


YOURS = dict(night=False, vote_steps=OLD)           # it goes by how you picked one before


def _waiting(desk, **settings):
    """The page for picking is there, and it hasn't begun."""
    game, runner, wrong = _watched(desk, Picked(), **(settings or dict(night=HARD)))
    runner.toggle()
    game.go("choose"), _play(desk, runner, 1)
    return game, runner


def _until_it_clicks(desk, runner, game, seconds=70):
    """How long it takes from now on."""
    began, n = desk.clock.now, len(_clicks(game))
    _until(desk, runner, lambda: len(_clicks(game)) > n, seconds)
    return desk.clock.now - began


@pytest.mark.parametrize("at, settings, plays", [((640, 650), {}, HARD), ((595, 277), {}, HARD), ((640, 650), YOURS, OLDER)],
                         ids=["beside everything", "on a game", "beside everything, and it goes by your clicks"])
def test_start_goes_first_after_you_clicked_there(desk, at, settings, plays):
    """You click on the game so that it has the keyboard, and then you press F1."""
    game, runner = _waiting(desk, **settings)
    desk.you_click(runner, 1, *at), _play(desk, runner, 1)
    runner.toggle()
    assert _until_it_clicks(desk, runner, game) < 2
    _play(desk, runner, 40)
    assert game.plays[:1] == [plays]


def test_start_does_not_mind_that_you_moved_the_mouse_before(desk):
    """It has played already, and while it was stopped the mouse was yours."""
    game, runner = _waiting(desk)
    runner.toggle()
    _until_it_clicks(desk, runner, game)
    runner.toggle()
    desk.at = 900, 650
    _play(desk, runner, 10)
    runner.toggle()
    assert _until_it_clicks(desk, runner, game) < 2


def test_a_click_beside_everything_is_not_for_picking(desk):
    """You press Start, and then you click on the game to see what it does."""
    game, runner = _waiting(desk)
    runner.toggle()
    desk.you_click(runner, 1, 640, 650)
    assert _until_it_clicks(desk, runner, game) < 2
    desk.you_click(runner, 1, 300, 600)                              # now that a game is picked, too
    assert _until_it_clicks(desk, runner, game) < 8                  # the mouse was yours, so that takes 5 seconds
    _play(desk, runner, 40)
    assert game.plays[:1] == [HARD]


def test_nothing_is_missing_when_you_pick_quickly(desk, monkeypatch):
    """Your second click can come before it has looked at the page that the first one led to."""
    game, runner = _waiting(desk)
    look = runner.bots[1].frame
    for name in (("game", 2), ("night", 3), "vote"):
        x0, y0, x1, y1 = game.page.places[name]
        desk.you_click(runner, 1, (x0 + x1) // 2, (y0 + y1) // 2)
        desk.clock.sleep(1), game.picture()
        assert runner.bots[1].frame is look
    _play(desk, runner, 3)
    assert [round(y * 720) for _, y, _ in runner.cfg["vote_steps"]][0] == 276 and len(runner.cfg["vote_steps"]) == 3


def test_goes_on_from_its_own_click_with_yours(desk):
    """It has just picked the game, and before it looks at that you pick a night there."""
    game, runner = _waiting(desk, **YOURS)
    runner.toggle()
    while not _clicks(game):
        desk.clock.sleep(0.15), runner.turn()
    desk.clock.sleep(0.5), game.picture()
    for name in (("night", 3), "vote"):
        x0, y0, x1, y1 = game.page.places[name]
        desk.you_click(runner, 1, (x0 + x1) // 2, (y0 + y1) // 2)
        desk.clock.sleep(1), game.picture()
    _play(desk, runner, 3)
    assert game.plays == [{**OLDER, "night": 3}]
    assert [round(y * 720) for _, y, *_ in runner.cfg["vote_steps"]] == [277, 317, 510]


def test_says_that_it_waits_while_you_pick(desk):
    game, runner = _waiting(desk)
    runner.toggle()
    desk.you_click(runner, 1, 595, 277)
    n = len(_clicks(game))
    _play(desk, runner, 50)
    assert len(_clicks(game)) == n and runner.bots[1].state() == "Waits while you pick"
    _play(desk, runner, 12)
    assert len(_clicks(game)) > n and runner.bots[1].state() == "Picking a night"


def test_start_is_quick_on_a_slow_computer_too(desk, monkeypatch):
    """A look takes a second there, and after each it rests for three."""
    game, runner = _waiting(desk)
    look, wait, began, pressed = desk.grab, desk.clock.sleep, desk.clock.now, []

    def grab(win):
        wait(1)
        return look(win)

    def sleep(seconds):
        wait(seconds)
        if not pressed and desk.clock.now > began + 2:               # it is resting
            pressed.append(desk.clock.now), runner.toggle()
        runner.stop_flag = bool(_clicks(game)) or desk.clock.now > began + 30
    monkeypatch.setattr(desk, "grab", grab), monkeypatch.setattr(desk.clock, "sleep", sleep)
    monkeypatch.setattr(runner, "_watch", lambda: None)
    runner.run()
    assert _clicks(game) and desk.clock.now - pressed[0] < 4


def test_plays_the_night_you_chose(desk):
    game, runner, wrong = _watched(desk, Picked(), night=HARD)
    _play(desk, runner, 130)
    assert game.runs >= 3 and game.plays[:2] == [HARD, HARD] and wrong == []
    assert ("Account 1", "playing Game 2, Night 4, Nightmare") in runner.said and runner.bots[1].state() != "Pick a night"


class UnderTheApp(Picked):
    """The app itself lies over the right part of its window, until that one comes to the front. In a picture from the screen it is black."""
    UNDER = slice(None), slice(880, None)

    def fitted(self):
        img = super().fitted()
        if self.desk.in_front != self.win.hwnd:
            img = img.copy()
            img[self.UNDER] = 0
        return img


class HalfUnderTheApp(UnderTheApp):
    """Or over the lower part: the first nights can be read, the others and the difficulties can't."""
    UNDER = slice(310, None), slice(None)


def _under_the_app(desk, game, night):
    """You have picked the game yourself with the app over the page, and then you press Start."""
    game.desk = desk
    game, runner, wrong = _watched(desk, game, night=night, from_screen=True)
    runner.toggle()
    game.go("choose")
    game.page.game = 1
    desk.in_front = None
    runner.toggle()
    return game, runner, wrong


@pytest.mark.parametrize("from_screen", [True, False])
def test_the_app_itself_is_in_front_of_the_nights(desk, from_screen):
    """You have picked the game yourself, and then you press Start in the app. It could never read the nights then: it only brings a window
    to the front for a click, and it saw nothing to click on. With pictures that don't come from the screen nothing is black, so there it
    doesn't come to the front for that."""
    game = UnderTheApp()
    game.desk = desk
    game, runner, wrong = _watched(desk, game, night={**HARD, "game": 1}, from_screen=from_screen)
    runner.toggle()
    game.go("choose")
    game.page.game = 1
    desk.in_front = None
    runner.toggle()
    _play(desk, runner, 40)
    if from_screen:
        assert game.plays[:1] == [{**HARD, "game": 1}] and wrong == [], [text for _, text in runner.said]
        assert len(desk.switches) == 1                 # once for the look, and it is in front for the clicks after that
    else:
        assert game.plays == [] and desk.in_front is None


def test_the_app_itself_is_in_front_of_some_of_the_nights(desk):
    """Then it can read the page, only the night it wants isn't on it. It said that the game has no such night and left it at that."""
    night = {"game": 1, "night": 4, "level": "Nightmare"}
    game, runner, wrong = _under_the_app(desk, HalfUnderTheApp(), night)
    _play(desk, runner, 40)
    assert game.plays[:1] == [night] and wrong == [] and len(desk.switches) == 1, [text for _, text in runner.said]


class ComesLate(Picked):
    """A slow computer: for so many seconds that page has nothing but its title and the numbers of the games."""
    LATE = 40

    def fitted(self):
        img = super().fitted()
        if self.screen == "choose" and self.clock.now - self.since < self.LATE:
            img = img.copy()
            img[img.shape[0] // 2:] = 0
            for x0, y0, x1, y1 in (self.page.places[name] for name in self.page.places if "game" in str(name)):
                img[y0 - 3:y1 + 3, x0 - 3:x1 + 3] = 0
        return img


def test_picks_the_night_as_soon_as_the_page_shows_its_games(desk):
    """It said after eight seconds that it can't read that page, and looked at it again five minutes later."""
    game, runner, wrong = _watched(desk, ComesLate(), night=HARD)
    game.go("choose")
    _play(desk, runner, 75)
    assert any("can't read this page" in text for _, text in runner.said) and game.plays[:1] == [HARD], [text for _, text in runner.said]


def test_a_window_that_cannot_come_to_the_front_is_asked_once_to_show_its_page(desk):
    """Something of the system is in front and stays there. Each try is a tap on Alt in the program you are working in, and a page that
    can't be read would ask for it every few seconds for as long as it is there. Once is enough: after that it says what it can't read."""
    game, runner, wrong = _under_the_app(desk, UnderTheApp(), {**HARD, "game": 1})
    asked = []
    desk.focus = lambda hwnd: bool(asked.append(desk.clock.now))
    _play(desk, runner, 60)
    assert len(asked) == 1 and game.plays == [], asked
    assert any("can't read this page" in text for _, text in runner.said), [text for _, text in runner.said]


def test_each_account_has_its_own_night(desk):
    games = desk.open(1, Picked()), desk.open(2, Picked())
    runner = _runner(all_windows=True, night=HARD)
    runner.refresh(), runner.own(2, True), runner.toggle()
    easy = runner.bots[2].cfg["night"] = {"game": 1, "night": 1, "level": "Easy"}
    _play(desk, runner, 90)
    assert [set(map(str, g.plays)) for g in games] == [{str(HARD)}, {str(easy)}]


def test_an_account_on_endless_only_needs_the_game(desk):
    game, runner, wrong = _watched(desk, Picked("endless", ENDLESS[:1], 5), night=HARD, slots=[], endless_slots=[])
    _play(desk, runner, 100)
    assert game.runs >= 2 and wrong == [] and {play["game"] for play in game.plays} == {2}


@pytest.mark.parametrize("look", night_page.Endless.LOOKS)
def test_endless_goes_on_by_itself(desk, look):
    """Four windows of a tester stayed on this page after Play Again: it isn't the one for nights, and no night was chosen."""
    game, runner, wrong = _watched(desk, Picked("endless", ENDLESS[:1], 5, look=look), night=False, slots=[], endless_slots=[])
    _play(desk, runner, 100)
    assert game.runs >= 2 and wrong == [] and {play["game"] for play in game.plays} == {1}
    assert ("Account 1", "playing Endless, Game 1") in runner.said


def test_the_same_game_of_endless_again(desk):
    """The clicks for it are no use on the page for nights, so they are kept apart."""
    game, runner, wrong = _watched(desk, Picked("endless", ENDLESS[:1], 5), night=False, slots=[], endless_slots=[])
    runner.toggle()
    game.go("choose"), _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 2), "vote")
    runner.toggle()
    _play(desk, runner, 100)
    assert len(game.plays) >= 3 and {play["game"] for play in game.plays} == {2} and wrong == []
    assert runner.cfg["vote_steps"] == [] and len(runner.cfg["endless_steps"]) == 2


def test_goes_by_your_clicks_when_it_cannot_find_vote(desk, monkeypatch):
    """The game is picked by then, and a second click on it would undo that."""
    monkeypatch.setitem(night_page.Endless.LOOKS, "another word", {**night_page.Endless.LOOKS["big boxes"],
                                                                   "vote": (-60, 20, 120, 44, 14, "START", night_page.WHITE)})
    game, runner, wrong = _watched(desk, Picked("endless", ENDLESS[:1], 5, look="another word"), night=False, slots=[],
                                   endless_slots=[], endless_steps=_steps([(560, 300), (640, 402)]))
    _play(desk, runner, 100)
    assert game.runs >= 2 and {play["game"] for play in game.plays} == {1}


def test_a_page_for_nights_is_left_to_the_player(desk):
    game, runner, wrong = _watched(desk, Picked(), night=False)
    _play(desk, runner, 100)
    assert game.runs == 1 and game.page.clicks == 0 and any("pick a night yourself" in text for _, text in runner.said)


LOCKED = "Night 4 can't be picked. Is it unlocked on this account?"


def _pick_by_hand(desk, runner, game, *names):
    """You click on these yourself."""
    for name in names:
        x0, y0, x1, y1 = game.page.places[name]
        desk.you_click(runner, 1, (x0 + x1) // 2, (y0 + y1) // 2)
        _play(desk, runner, 2)


@pytest.mark.parametrize("steps", [[], _steps()], ids=["for the first time", "you picked one before"])
def test_a_night_it_cannot_pick_is_left_to_you(desk, steps):
    game, runner, wrong = _watched(desk, Picked(locked=(4, 5, 6)), night=HARD, vote_steps=steps)
    _play(desk, runner, 90)
    assert game.screen == "choose" and runner.bots[1].state() == "Pick a night" and game.plays == []
    assert [text for _, text in runner.said if LOCKED in text] == [
        LOCKED + " Pick a night yourself: it remembers that one, difficulty too"]
    assert wrong == [("couldn't pick the night: " + LOCKED, "Account 1", "")]
    clicks = len(_clicks(game))
    _play(desk, runner, 60)
    assert len(_clicks(game)) == clicks                      # it leaves the page alone
    _pick_by_hand(desk, runner, game, ("night", 2), "vote")  # you pick another one, with its game and difficulty as they are
    assert max(pause for *_, pause in runner.cfg["vote_steps"][:-2]) < 5
    _play(desk, runner, 100)
    assert len(game.plays) >= 2 and all(play == {**HARD, "night": 2} for play in game.plays)


def test_nobody_is_there_so_it_tries_again(desk):
    """The server didn't answer for a while."""
    game, runner, wrong = _watched(desk, Picked(deaf=5), night=HARD)
    _play(desk, runner, 100)
    assert game.plays == [] and runner.bots[1].state() == "Pick a night"
    _play(desk, runner, 330)
    assert game.plays[:1] == [HARD] and len(wrong) == 1


@pytest.mark.parametrize("how", ["start", "settings"])
def test_tries_again_when_you_say_so(desk, how):
    game, runner, wrong = _watched(desk, Picked(locked=(4,)), night=HARD)
    game.go("choose")
    _play(desk, runner, 30)
    assert runner.bots[1].state() == "Pick a night"
    _pick_by_hand(desk, runner, game, ("night", 3), "vote")          # that one unlocks the next
    game.how["locked"] = ()
    _play(desk, runner, 75)
    assert len(game.plays) >= 2 and all(play["night"] == 3 for play in game.plays)
    if how == "start":
        runner.toggle(), runner.toggle()
    else:
        runner.cfg["night"] = None
        _play(desk, runner, 2)
        runner.cfg["night"] = HARD
    _play(desk, runner, 75)
    assert game.plays[-1] == HARD


def test_you_pick_another_one_just_once(desk):
    game, runner, wrong = _watched(desk, Picked(), night=HARD)
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1))
    while game.page.night != 2:                                      # its own clicks may have come first
        _pick_by_hand(desk, runner, game, ("night", 2))
    _pick_by_hand(desk, runner, game, "vote")
    assert game.plays == [{**game.plays[0], "night": 2}]
    assert ("Account 1", "after Play Again it picks Game 2, Night 4, Nightmare") in runner.said
    _play(desk, runner, 90)
    assert game.plays[1] == HARD


def test_then_the_one_you_picked_last_is_played(desk):
    """It can't read the page, but it knows the clicks from before."""
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=10), night={**HARD, "game": 1}, vote_steps=_steps())
    _play(desk, runner, 150)
    assert game.runs >= 3 and len(wrong) == 1 and wrong[0][0].startswith("couldn't pick the night: ")
    assert sum("so it plays the one you picked last" in text for _, text in runner.said) == 1


def test_plays_the_night_you_picked_last_when_it_can_not_tell_the_difficulty(desk):
    """A filter on the colours of the screen gives the difficulty a colour that none of them has. By then it has clicked the game, and
    so it stopped there and waited for you, though it had the clicks from before to go by."""
    tinted = Picked(tint=lambda colour: (colour[2] // 2, colour[1] // 2, colour[0]))
    game, runner, wrong = _watched(desk, tinted, night=HARD, vote_steps=OLD)
    game.go("choose")
    _play(desk, runner, 120)
    assert game.plays and game.plays[0] == OLDER, (game.plays, [text for _, text in runner.said])
    assert sum("can't read which difficulty is chosen, so it plays the one you picked last" in text for _, text in runner.said) == 1


def test_says_when_another_night_gets_played(desk):
    game, runner, wrong = _watched(desk, Picked(), night=HARD)
    game.others = {"game": 1, "night": 2, "level": "Easy"}
    _play(desk, runner, 60)
    assert ("Account 1", "Game 1, Night 2, Easy gets played, not Game 2, Night 4, Nightmare") in runner.said
    assert wrong[0][0] == "another night gets played than the chosen one"


def test_says_which_of_your_accounts_wanted_the_night_that_gets_played(desk):
    """Two accounts with a night of their own went into the same elevator, and only one of the two nights can be played there. That is no
    problem of the app. And after two such matches it took your old clicks instead of the night that you had chosen."""
    game, runner, wrong = _watched(desk, Picked(seconds=3), night=HARD, vote_steps=_steps())
    b, game.others = runner.bots[1], OLDER
    other = B.Bot(Win(2), {**b.cfg, "night": OLDER}, b.log)
    other.name, b.others, other.server = "Momo88", lambda: [other], "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
    desk.sign_in(1, "Kiki_77", other.server)
    _play(desk, runner, 150)
    said = [text for _, text in runner.said if "gets played, not" in text]
    assert len(said) >= 3 and set(said) == {"Game 1, Night 2, Easy gets played, not Game 2, Night 4, Nightmare: Momo88 is in the same match and wants "
                                            "that one. Choose the same night for both, or go into different elevators"}, runner.said
    assert not wrong and b.gave_up is None and not any("the one you picked last" in text for _, text in runner.said)


def test_goes_by_the_last_night_that_the_votes_name(desk):
    """A tester's three accounts were in one elevator. One of them had voted, and then another one picked another night after all. The app only took
    in what the page had said at first, looked for the map of that night until the match was lost, and placed its first unit after 44 seconds."""
    game, runner, _ = _watched(desk, Picked(seconds=3), night=HARD, vote_steps=_steps())
    b = runner.bots[1]
    _go_on(desk, runner, 60, until=lambda: game.screen == "votes" and b.plays)
    assert b.plays == (2, 4) and b.level == "Nightmare"
    game.plays[-1] = OLDER
    _go_on(desk, runner, 60, until=lambda: game.screen == "match")
    assert b.plays == (1, 2) and b.level == "Easy", runner.said
    assert any("Game 1, Night 2, Easy gets played" in text for _, text in runner.said), runner.said
    game.go("lobby")
    _go_on(desk, runner, 20, until=lambda: b.screen == "lobby" and not b.plays)
    assert (b.plays, b.level) == (None, None)            # the next one can be Endless, where units don't go close to the entrance as on an Easy night


def test_an_event_whose_games_have_numbers_it_does_not_know(desk, monkeypatch):
    """The games of Christmas are 800 and 801 on the page with the votes, and those of the next event will be something else. That
    is no other night, and no reason to go by old clicks."""
    read = B.chosen
    monkeypatch.setattr(B, "chosen", lambda img: (night := read(img)) and {**night, "game": 802})
    game, runner, wrong = _watched(desk, Picked(seconds=3), night=HARD, vote_steps=_steps())
    _play(desk, runner, 150)
    assert len(game.plays) >= 3 and all(play == HARD for play in game.plays) and not wrong, (game.plays, runner.said)
    assert not any("gets played, not" in text for _, text in runner.said)
    game.others = {**HARD, "night": 1}                   # the night still counts
    _play(desk, runner, 60)
    assert any("gets played, not" in text for _, text in runner.said)


def _stuck(desk, monkeypatch, **more):
    """It has got as far as Nightmare, but can't pick the night: that is locked."""
    monkeypatch.setattr(B, "LATER_S", 60)
    game, runner, wrong = _watched(desk, Picked(locked=(4,)), night=HARD, **more)
    game.go("choose")
    _play(desk, runner, 35)
    assert game.plays == [] and runner.bots[1].state() == "Pick a night"
    return game, runner, wrong


def test_the_clicks_you_made_work_on_this_page_too(desk):
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    _play(desk, runner, 90)
    assert game.runs >= 2 and all(play == OLDER for play in game.plays) and wrong == []


def test_goes_on_from_where_it_got_stuck(desk, monkeypatch):
    """Nightmare is black, so on that page the next try can't see how far the last one has got."""
    game, runner, wrong = _stuck(desk, monkeypatch)
    game.page.locked = ()
    _play(desk, runner, 80)
    assert game.plays[:1] == [HARD] and len(wrong) == 1


@pytest.mark.parametrize("how", ["start", "settings"])
def test_tries_again_at_once_when_you_say_so(desk, monkeypatch, how):
    game, runner, wrong = _stuck(desk, monkeypatch)
    want = HARD
    if how == "start":
        game.page.locked = ()
        runner.toggle(), runner.toggle()
    else:
        want = runner.cfg["night"] = {**HARD, "night": 2, "level": "Hard"}
    _play(desk, runner, 20)
    assert game.plays == [want]


def test_start_is_pressed_at_any_moment(desk, monkeypatch):
    """The button belongs to another thread, so that can also be right after it has given up."""
    game, runner, wrong = _watched(desk, Picked(locked=(4,)), night=HARD)
    game.go("choose")
    look, pressed = B.Picker.next, []

    def next_and_press(self, *more):
        at = look(self, *more)
        if self.failed and not pressed:
            game.page.locked = ()
            pressed.extend([runner.toggle(), runner.toggle()])
        return at
    monkeypatch.setattr(B.Picker, "next", next_and_press)
    _play(desk, runner, 60)
    assert pressed and game.plays[:1] == [HARD]


@pytest.mark.parametrize("page", [dict(locked=(4,)), dict(mute=True)], ids=["a night", "the vote"])
def test_the_clicks_from_before_are_for_a_new_page(desk, monkeypatch, page):
    """On one where something is picked already they would lead somewhere else. That is still so at the next try."""
    monkeypatch.setattr(B, "LATER_S", 40)
    game, runner, wrong = _watched(desk, Picked(**page), night=HARD, vote_steps=OLD)
    game.go("choose")
    _play(desk, runner, 200)
    assert not [text for _, text in runner.said if "the one you picked last" in text]
    assert game.plays == [] and game.page.game == 2


def test_a_moment_without_a_picture_while_it_picks(desk):
    """The page is gone for a moment after the first click. That is no reason to click on where things were the last time."""
    game, runner, wrong = _watched(desk, Picked(), night=HARD, vote_steps=OLD)
    game.go("choose")
    whole, begun = game.picture, []

    def picture():
        img = whole()
        if game.screen == "choose" and game.page.game:
            begun.append(desk.clock.now)
        return np.zeros_like(img) if begun and desk.clock.now - begun[0] < 1 else img
    game.picture = picture
    _play(desk, runner, 25)
    assert game.plays == [HARD]


class Refused(Picked):
    """The others turn the first vote down. Then the same page comes back, with all that was picked still on it."""
    refused = 1

    def go(self, screen):
        back = self.screen == "votes" and screen == "match" and self.refused and self.page
        super().go("choose" if back else screen)
        if back:
            self.refused -= 1
            self.page, back.voted = back, None


def _until(desk, runner, true, seconds=60):
    end = desk.clock.now + seconds
    while not true():
        assert desk.clock.now < end
        _play(desk, runner, 0.2)


def test_the_vote_for_your_night_is_turned_down(desk):
    """Then only VOTE is missing. All the clicks once more would lead to another difficulty."""
    game, runner, wrong = _watched(desk, Refused(), night=False)
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1), "next", ("night", 2), "vote")
    game.refused = 2
    _play(desk, runner, 200)
    assert game.runs >= 3 and len(game.plays) >= 4 and all(play == {**OLDER, "level": "Medium"} for play in game.plays)


def test_you_vote_again_after_it_was_turned_down(desk):
    game, runner, wrong = _watched(desk, Refused(), night=False)
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1), ("night", 2), "vote")
    _until(desk, runner, lambda: game.screen == "choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, "vote")
    _play(desk, runner, 150)
    assert len(game.plays) >= 4 and all(play == OLDER for play in game.plays)


def test_you_pick_another_one_after_the_vote_was_turned_down(desk):
    game, runner, wrong = _watched(desk, Refused(), night=False)
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1), ("night", 2), "vote")
    _until(desk, runner, lambda: game.screen == "choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("night", 3), "vote")
    _play(desk, runner, 150)
    assert len(game.plays) >= 4 and all(play == {**OLDER, "night": 3} for play in game.plays[1:])


def test_you_help_and_that_vote_is_turned_down(desk):
    """You are gone by then, so it votes for that night once more."""
    game, runner, wrong = _watched(desk, Refused(locked=(4,)), night=HARD)
    game.go("choose")
    _play(desk, runner, 40)
    _pick_by_hand(desk, runner, game, ("night", 2), "vote")
    _play(desk, runner, 200)
    assert len(game.plays) >= 4 and all(play == {**HARD, "night": 2} for play in game.plays)


def test_the_others_want_another_night_and_then_none(desk):
    game, runner, wrong = _watched(desk, Refused(), night=HARD, vote_steps=OLD)
    game.refused, game.others = 0, {"game": 2, "night": 1, "level": "Hard"}
    game.go("choose")
    _until(desk, runner, lambda: len(game.plays) == 2, 120)
    game.refused, game.others = 1, None
    _play(desk, runner, 250)
    assert len(game.plays) >= 5 and game.plays[-1] == OLDER


def test_you_help_after_its_second_try(desk, monkeypatch):
    game, runner, wrong = _stuck(desk, monkeypatch)
    _play(desk, runner, 90)
    _pick_by_hand(desk, runner, game, ("night", 2), "vote")
    _play(desk, runner, 100)
    assert len(game.plays) >= 2 and all(play == {**HARD, "night": 2} for play in game.plays)


def test_the_others_vote_while_it_clicks(desk):
    """You had clicked on that page before, but it hasn't picked your night yet."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    runner.toggle()
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 2))
    runner.toggle()
    click, theirs = game.on_click, {"game": 2, "night": 1, "level": "Hard"}

    def on_click(x, y):
        click(x, y)
        if len(_clicks(game)) == 2:                          # its first one
            game.page.voted = theirs
    game.on_click = on_click
    _play(desk, runner, 170)
    assert runner.cfg["vote_steps"] == OLD and game.plays[:2] == [theirs, OLDER]


NO_NIGHT = "the clicks you picked your last night with don't pick one here"


def test_somebody_else_votes_while_you_pick(desk):
    """Then the few clicks you had made look like how you pick a night. They don't work, but those from before still do."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    runner.toggle()
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 2))
    game.page.voted = theirs = {"game": 2, "night": 1, "level": "Hard"}
    runner.toggle()
    _play(desk, runner, 400)
    assert len(runner.cfg["vote_steps"]) == 1 and game.plays[:3] == [theirs, OLDER, OLDER]
    assert ("Account 1", NO_NIGHT + ", so it goes by those from before that") in runner.said


TWICE = [(595, 277, 0), (595, 277, 0.1)], [(927, 289, 1.1), (926, 511, 0.7)]           # the game with a double click, then the rest


@pytest.mark.parametrize("clicks", [
    TWICE[0] + TWICE[1],
    TWICE[0] + [(926, 511, 0.6), (927, 289, 2.2), (926, 511, 0.7), (926, 511, 0.7)] + TWICE[0] + TWICE[1],
    TWICE[0] + [(926, 511, 0.6)] + TWICE[0] + [(927, 289, 0.6), (926, 511, 4.1), (926, 511, 0.2)],
    [(595, 277, 0), (927, 289, 1), (927, 289, 0.1), (926, 511, 1)]], ids=["the game", "all of it", "the game and VOTE", "the night"])
def test_a_double_click_of_yours_does_not_undo_what_it_picks(desk, clicks):
    """For the game two quick clicks were one. It does them one by one, and the second would undo the first."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=[[x / 1280, y / 720, pause] for x, y, pause in clicks])
    game.go("choose")
    _play(desk, runner, 25)
    assert game.plays[:1] == [OLDER]


@pytest.mark.parametrize("slow", [1.2, 2.0])
def test_a_double_click_of_yours_on_a_page_that_answers_late(desk, slow):
    """When the game isn't green yet, the second click of the two would pick it again, and that takes it back."""
    clicks = TWICE[0] + [(926, 511, 0.6), (927, 289, 2.2), (926, 511, 0.7), (926, 511, 0.7)] + TWICE[0] + TWICE[1]
    game, runner, wrong = _watched(desk, Picked(slow=slow), vote_steps=[[x / 1280, y / 720, pause] for x, y, pause in clicks])
    game.go("choose")
    _play(desk, runner, 25)
    assert game.plays[:1] == [OLDER] and len([at for at in _clicks(game) if at[1] == 277]) == 1


SPANISH = dict(words=night_page.SPANISH, locked=(2, 3, 4, 5, 6))


def test_the_clicks_for_nights_count_on_a_page_in_spanish(desk):
    """That night is locked. Then it goes by the clicks for the nights, not by those for Endless."""
    game, runner, wrong = _watched(desk, Picked(size=(1280, 720), **SPANISH), night={"game": 1, "night": 3, "level": "Easy"},
                                   endless_steps=_steps([(640, 650)]))
    game.go("choose")
    _until(desk, runner, lambda: runner.bots[1].nights_here)
    assert runner.bots[1]._kept_as() == ("vote_steps", "steps_before")
    _play(desk, runner, 60)
    assert game.plays == [] and "Night 3 can't be picked" in runner.bots[1].story()[0]


def test_tells_you_to_switch_to_english(desk):
    """A page in another language that it can't read."""
    game, runner, wrong = _watched(desk, Picked(size=(1280, 720), words=night_page.SPANISH, dim=True), night={"game": 1, "night": 1, "level": "Easy"})
    game.go("choose")
    _play(desk, runner, 60)
    assert len([text for _, text in runner.said if "set its language to English" in text]) == 1


def test_says_when_it_goes_back_to_your_clicks(desk):
    """Somebody else's night was played twice in a row. It did that without a word, so nobody knew why the chosen difficulty was gone."""
    game, runner, wrong = _watched(desk, Picked(), night=HARD, vote_steps=OLD)
    game.others = {"game": 1, "night": 1, "level": "Easy"}
    _play(desk, runner, 10)
    _until(desk, runner, lambda: len(game.plays) == 3, 300)
    assert [text for _, text in runner.said if "from now on it plays the one you picked last" in text]


def test_does_not_say_a_night_is_picked_when_none_is(desk):
    """That night isn't unlocked on this account, so the click on it does nothing."""
    game, runner, wrong = _watched(desk, Picked(locked=(2,)), vote_steps=OLD)
    game.go("choose")
    _play(desk, runner, 35)
    said = [text for _, text in runner.said]
    assert game.plays == [] and game.page.game == 1
    assert not [text for text in said if "still picked" in text or "picked the same" in text]
    assert [text for text in said if text.startswith("pressed VOTE, but no night is picked")]


class Unseen(Game):
    """Nothing can be placed anywhere, and there is no preview that would tell."""
    box = None                  # what is in front of the game

    def picture(self):
        holding, self.holding = self.holding, None
        try:
            img = super().picture()
        finally:
            self.holding = holding
        if self.box and ("box", id(img)) not in self.cache:
            self.cache["box", id(img)] = img, self.box(img)
        return self.cache["box", id(img)][1] if self.box else img

    def fits(self, x, y):
        return False


def _while_it_places(desk, act, windows=1):
    """A slow computer, on which every look takes a while. act() happens right after it has taken a unit in the first window."""
    for hwnd in range(1, windows + 1):
        desk.open(hwnd, (Unseen if hwnd == 1 else Game)("night", NIGHT, seconds=60))
    runner, look, key = _runner(vote_steps=_steps(), all_windows=True, upgrade=False), desk.grab, desk.key
    runner.refresh()

    def grab(win):
        desk.clock.sleep(0.3)
        return look(win)

    def press(name, down):
        key(name, down)
        if down and name in "12" and desk.in_front == 1:
            desk.key = key
            act()
    desk.grab, desk.key = grab, press
    runner.toggle()
    _until(desk, runner, lambda: desk.key == key)
    return runner


@pytest.mark.parametrize("which", [1, 2], ids=["its own", "another one"])
def test_a_match_ends_while_it_places_a_unit(desk, which):
    """The end screen is only there for ten seconds, and it has more buttons than one."""
    runner = _while_it_places(desk, lambda: desk.games[which].go("end"), windows=3)
    game, ended = desk.games[which], desk.clock.now
    _until(desk, runner, lambda: game.yes)
    assert game.missed == 0 and desk.clock.now - ended < 6


@pytest.mark.parametrize("vain", [False, True], ids=["level after level", "in vain"])
def test_a_long_upgrade_gives_way_to_play_again_in_another_window(desk, vain):
    """The other night ends just when a unit's card opens. On a slow computer all that came after it took nearly the ten seconds."""
    (first, second), runner = _rich(desk, windows=2, look=0.4, CAP=9)
    opens, on_key, ended = first.on_map, first.on_key, []

    def on_map(x, y):
        before = first.card
        opens(x, y)
        if first.card and first.card is not before and not ended and second.screen == "match":
            ended.append(desk.clock.now), second.go("end")
    first.on_map, first.on_key = on_map, lambda k: None if vain and k == "E" else on_key(k)
    _go_on(desk, runner, 150, until=lambda: ended and (second.yes or second.screen != "end"))
    assert second.yes and desk.clock.now - ended[0] < 7


def test_only_an_unanswered_end_screen_cannot_wait(desk):
    """Once YES is pressed, that screen stays for the rest of its ten seconds, and the others go on meanwhile."""
    first, second = desk.open(1, Game("night", NIGHT, seconds=60)), desk.open(2, Game("night", NIGHT, seconds=60))
    runner = _runner(vote_steps=_steps(), all_windows=True, slots=[])
    runner.refresh(), runner.toggle()
    hurry = runner.bots[1].hurry
    assert not hurry()
    second.go("end")
    assert hurry() and not runner.bots[2].hurry()
    _until(desk, runner, lambda: second.yes)
    assert second.screen == "end" and not hurry()


def test_all_matches_end_at_the_same_time(desk):
    """Accounts that play the same night do that. On a slow computer it takes five seconds until it has looked at all of them
    again."""
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=60)) for hwnd in (1, 2, 3, 4)]
    runner, look = _runner(vote_steps=_steps(), all_windows=True, slots=[]), desk.grab
    runner.refresh(), runner.toggle()

    def grab(win):
        desk.clock.sleep(0.3)
        return look(win)
    desk.grab = grab
    for game in games:
        game.go("end")
    ended = desk.clock.now
    while desk.clock.now < ended + 9:
        runner.turn()
        desk.clock.sleep(runner.pause())
    assert all(game.yes and not game.missed for game in games)


@pytest.mark.parametrize("windows, look", [(2, 1.5), (4, 1.0)])
def test_play_again_on_a_slow_computer(desk, monkeypatch, windows, look):
    """Its breaks were so long that an end screen came and went between two looks. Here every match ends right after a look."""
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=4000)) for hwnd in range(1, windows + 1)]
    runner, observe, over = _runner(all_windows=True, slots=[], vote_steps=_steps()), B.Bot.observe, []
    runner.refresh(), runner.toggle()

    def slow(self):
        desk.clock.sleep(look)
        observe(self)
        if over == [self.win.hwnd]:
            over.clear(), desk.games[self.win.hwnd].go("end")
    monkeypatch.setattr(B.Bot, "observe", slow)
    for game in games:
        _go_on(desk, runner, 20)
        over.append(game.win.hwnd)
        _go_on(desk, runner, 60, until=lambda: not over and (game.yes or game.screen != "end"))
        assert game.yes, f"it looked at window {game.win.hwnd} too late"


def test_a_lost_click_on_play_again_is_tried_again_in_time_on_a_slow_computer(desk, monkeypatch):
    """Three windows took it 3.6 seconds from one look to the next, so two lost clicks were enough to end up in the lobby."""
    game = [desk.open(hwnd, Game("night", NIGHT, seconds=4000)) for hwnd in (1, 2, 3)][2]
    game.DEAF, over = 2, []
    runner, observe = _runner(all_windows=True, slots=[], vote_steps=_steps()), B.Bot.observe

    def slow(self):
        desk.clock.sleep(0.3)
        observe(self)
        if over == [self.win.hwnd]:                          # the match ends right after a look
            over.clear(), game.go("end")
    monkeypatch.setattr(B.Bot, "observe", slow)
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 20)
    over.append(3)
    _go_on(desk, runner, 20, until=lambda: not over and (game.yes or game.screen != "end"))
    assert game.yes
    runner.turn()                                            # and once YES is lit the breaks are as long as ever
    assert game.screen == "end" and runner.pause() == pytest.approx(2.7, abs=0.1)


def test_something_on_top_of_yes_does_not_stop_the_others(desk):
    """The end screen of Endless has no countdown, so it stays until YES can be pressed. It goes first for a moment, and then it
    takes its turn like the others."""
    (stays, busy), runner = _rich(desk, windows=2, CAP=9)
    stays.mode = "endless"
    stays.go("end")
    desk.covered = lambda hwnd, x, y: hwnd == 1 and abs(y - 605) < 30
    _go_on(desk, runner, 120)
    assert busy.units and _clicks(stays) == []
    desk.covered = lambda hwnd, x, y: False
    _go_on(desk, runner, 12, until=lambda: stays.yes)
    assert stays.yes


@pytest.mark.parametrize("box", [shapes.popup, shapes.purchase], ids=["a pop-up", "a question"])
def test_something_opens_while_it_places_a_unit(desk, box):
    def opens():
        desk.games[1].box, before[:] = box, _clicks(desk.games[1])
    before = []
    _while_it_places(desk, opens)
    assert _clicks(desk.games[1]) == before                  # it doesn't click around in there


@pytest.mark.parametrize("accounts", [1, 3])
@pytest.mark.parametrize("how", ["Esc", "a click on the title bar"])
def test_takes_the_front_from_the_start_menu(desk, accounts, how):
    """While that is open, Windows lets no program through, and takes its time to say so. With several accounts it is another window each time.
    Esc closes it, also when the game is in full screen, and a click on a title bar whatever else it may be, but only once you have had a few
    seconds to do that yourself."""
    focus, press, taken = desk.focus, desk.press, []

    def closes():
        if desk.in_front != 99:
            return False
        taken.append(desk.clock.now)
        desk.in_front = 77                                   # what was in front before
        return True

    def refuses(hwnd):
        if desk.in_front != 99:
            return focus(hwnd)
        desk.clock.sleep(0.6)
        return False

    def presses(x, y, hold):
        if y != -8:
            return press(x, y, hold)
        taken.append(desk.clock.now)
        desk.in_front, desk.at, desk.pressed = x - 600, (x, y), True
    desk.focus, desk.press = refuses, presses
    if how == "Esc":
        desk.closes_menu = closes
    else:
        desk.title = lambda hwnd: (600 + hwnd, -8)
    games = [desk.open(n + 1, Game("night", NIGHT, seconds=30)) for n in range(accounts)]
    runner = _runner(vote_steps=_steps())
    runner.refresh(), runner.chosen.update(range(1, accounts + 1)), runner.toggle()
    _play(desk, runner, 25)
    opened, desk.in_front = desk.clock.now, 99
    _play(desk, runner, 110)
    assert len(taken) == 1 and 3 <= taken[0] - opened < 15, (opened, taken)
    assert all(game.runs >= 1 and game.missed == 0 for game in games), [text for _, text in runner.said][-6:]


def test_play_again_does_not_wait_for_the_clicks_in_another_window(desk):
    """You took your time with six clicks, so doing them again takes a quarter of a minute. An end screen stays for ten seconds."""
    slowly = [[*OLD[0][:2], 0], *[[0.9, 0.9, 3]] * 3, *([*step[:2], 3] for step in OLD[1:])]
    picks, ends = desk.open(1, Picked()), desk.open(2, Game("night", NIGHT, seconds=15))
    runner = _runner(vote_steps=slowly, all_windows=True)
    runner.refresh()
    picks.go("choose")
    runner.toggle()
    wait = desk.clock.sleep

    def sleep(seconds):
        wait(seconds)
        if _clicks(picks):
            desk.clock.sleep = wait
            ends.go("end")
    desk.clock.sleep = sleep
    _until(desk, runner, lambda: picks.plays and ends.screen != "end")
    assert ends.screen != "lobby"
    assert picks.plays == [OLDER] and len(_clicks(picks)) == 6


def test_begins_with_the_clicks_that_work(desk):
    """Trying the others first takes two minutes. After two matches it knows better, until you pick a night yourself."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD[:1], steps_before=OLD)
    game.go("choose")
    waits = []
    for n in range(1, 5):
        _until(desk, runner, lambda: game.screen == "choose", 100)
        began = desk.clock.now
        _until(desk, runner, lambda: len(game.plays) == n, 200)
        waits.append(desk.clock.now - began)
    assert min(waits[:2]) > 60 and max(waits[2:]) < 15
    _until(desk, runner, lambda: game.screen == "loading", 100)
    runner.toggle()
    _until(desk, runner, lambda: game.screen == "choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 2), ("night", 3), "vote")
    runner.toggle()
    _until(desk, runner, lambda: len(game.plays) == 7, 300)
    assert game.plays == [OLDER] * 4 + [{"game": 2, "night": 3, "level": "Easy"}] * 3


def _take_over(desk, runner, game, when):
    """You click on the second game in the middle of its clicks, once `when()` is true. Right after one of its own clicks
    yours would be taken for that one."""
    wait = desk.clock.sleep

    def sleep(seconds):
        wait(seconds)
        if desk.clock.now - runner.hands.last_click[0] >= 0.4 and when():
            desk.clock.sleep = wait
            x0, y0, x1, y1 = game.page.places["game", 2]
            desk.you_click(runner, 1, (x0 + x1) // 2, (y0 + y1) // 2)
    desk.clock.sleep = sleep
    _until(desk, runner, lambda: desk.clock.sleep == wait)


@pytest.mark.parametrize("busy", [False, True], ids=["between two clicks", "it is about to click"])
def test_you_take_over_while_it_picks(desk, busy):
    """The first of your clicks counts as well: that is the one on the game."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    game.go("choose")
    _take_over(desk, runner, game, lambda: len(runner.bots[1].clicks) == 1 and busy == (runner.acting is not None))
    _pick_by_hand(desk, runner, game, ("night", 3), "vote")
    _play(desk, runner, 100)
    assert len(game.plays) >= 2 and all(play == {"game": 2, "night": 3, "level": "Easy"} for play in game.plays)


@pytest.mark.parametrize("late", [0, 0.1, 0.5])
@pytest.mark.parametrize("night", [None, HARD], ids=["as you did", "the chosen one"])
def test_a_slow_computer_tells_late_about_its_own_clicks(desk, night, late):
    """They are still its own, and not yours. Somebody asks all the time, as in the app."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD, night=night)
    downs, press, wait, held, yours = [], desk.button, desk.clock.sleep, [], []

    def button(down):
        press(down)
        held[:] = [1] * down
        downs.extend([desk.clock.now + late] * down)

    def clicked():
        due = [t for t in downs if t <= desk.clock.now]
        del downs[:len(due)]
        return bool(due)

    def sleep(seconds):
        end = desk.clock.now + seconds
        while desk.clock.now < end:
            wait(min(0.02, end - desk.clock.now))
            if not held:                                    # else the one who asks has to wait
                runner.watch()
            yours.extend([1] * (runner.bots[1].who == "you"))
    desk.button, desk.clicked, desk.clock.sleep = button, clicked, sleep
    game.go("choose")
    _play(desk, runner, 100)
    assert not yours and len(game.plays) >= 2 and all(play == (night or OLDER) for play in game.plays)


def test_you_take_over_right_after_its_last_click(desk):
    game, runner, wrong = _watched(desk, Picked(mute=True), vote_steps=OLD)
    game.go("choose")
    _take_over(desk, runner, game, lambda: len(runner.bots[1].clicks) == 3)
    clicks = len(_clicks(game))
    _play(desk, runner, 50)
    assert len(_clicks(game)) == clicks                      # it gives you a minute for your next one


def test_you_click_on_the_votes_right_after_its_last_click(desk):
    """That page has come up since its last look, and what you do there has nothing to do with the night."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    game.go("choose")
    while len(runner.bots[1].clicks) < 3:
        runner.turn(), desk.clock.sleep(0.5)                 # a slow computer: the next look takes a while
    game.tick()
    assert game.screen == "votes" and runner.bots[1].screen == "choose"
    x0, y0, x1, y1 = game.page.places["game", 2]
    desk.you_click(runner, 1, (x0 + x1) // 2, (y0 + y1) // 2)
    _play(desk, runner, 100)
    assert runner.cfg["vote_steps"] == OLD and len(game.plays) >= 2 and all(play == OLDER for play in game.plays)


def test_your_clicks_do_not_pick_a_night(desk):
    """You had picked the game before the app was there, so it doesn't know about that."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD[1:])
    game.go("choose")
    _play(desk, runner, 60)
    assert runner.bots[1].state() == "Picking a night"
    _play(desk, runner, 60)
    assert game.plays == [] and runner.bots[1].state() == "Pick a night"
    assert [text for _, text in runner.said if NO_NIGHT in text] == [NO_NIGHT + ". Pick one yourself once more, from the game to VOTE"]
    while game.page.game != 1:
        _pick_by_hand(desk, runner, game, ("game", 1))
    _pick_by_hand(desk, runner, game, ("night", 2), "vote")
    _play(desk, runner, 100)
    assert len(game.plays) >= 2 and all(play == OLDER for play in game.plays)


def test_the_chosen_night_is_unlocked_meanwhile(desk):
    """It goes by your clicks instead, but those don't pick a night here. Then it is worth another try."""
    game, runner, wrong = _watched(desk, Picked(locked=(4, 5, 6)), night=HARD)
    game.go("choose")
    _until(desk, runner, lambda: runner.bots[1].state() == "Pick a night")
    _pick_by_hand(desk, runner, game, ("game", 1))
    game.page.voted = theirs = {"game": 1, "night": 1, "level": "Easy"}
    _play(desk, runner, 1)
    _until(desk, runner, lambda: game.screen == "choose" and runner.bots[1].state() == "Pick a night", 300)
    game.how["locked"] = game.page.locked = ()
    _until(desk, runner, lambda: len(game.plays) == 3, 500)
    assert game.plays == [theirs, HARD, HARD]


@pytest.mark.parametrize("from_screen", [False, True])
def test_plays_the_last_night_when_the_game_of_the_chosen_one_is_locked(desk, from_screen):
    """With pictures from the screen it has a second look with the window in front. The clicks from before that one did nothing either."""
    game, runner, wrong = _watched(desk, Picked(closed=(2,)), night=HARD, vote_steps=OLD, from_screen=from_screen)
    game.go("choose")
    _until(desk, runner, lambda: len(game.plays) == 3, 500)
    assert all(play == OLDER for play in game.plays) and not [text for _, text in runner.said if "yourself" in text]


def test_f7_forgets_the_clicks_from_before_too(desk):
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    runner.toggle()
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1), ("night", 3), "vote")
    _play(desk, runner, 1)
    assert len(runner.cfg["vote_steps"]) == 3 and runner.cfg["steps_before"] == OLD
    game.go("choose"), _play(desk, runner, 0.2)
    desk.in_front = 1
    runner.clear()
    assert runner.cfg["vote_steps"] == runner.cfg["steps_before"] == []


def test_its_click_on_vote_gets_lost(desk):
    """On a slow computer VOTE isn't there yet, but the rest is picked."""
    game, runner, wrong = _watched(desk, Picked(), vote_steps=OLD)
    runner.toggle()
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1), "next", ("night", 2), "vote")
    game.how["mute"] = True
    runner.toggle()
    _until(desk, runner, lambda: game.runs == 2 and game.screen == "choose" and game.page.night, 90)
    _play(desk, runner, 8)
    game.how["mute"] = game.page.mute = False
    _play(desk, runner, 25)
    assert game.plays == [{**OLDER, "level": "Medium"}] * 2


@pytest.mark.parametrize("steps", [[], OLD], ids=["no other night", "one from before"])
@pytest.mark.parametrize("how", ["stopped", "asked", "the mouse"])
def test_minutes_in_which_it_could_not_do_anything(desk, how, steps):
    """They say nothing about whether that night can be picked."""
    game, runner, wrong = _watched(desk, Asked(), night=HARD, vote_steps=steps)
    game.box = None
    game.go("choose")
    _until(desk, runner, lambda: _clicks(game))
    active = runner.hands.user_active
    if how == "stopped":
        runner.toggle()
    elif how == "asked":
        game.box = shapes.purchase
    else:
        runner.hands.user_active = lambda: True
    _play(desk, runner, 120)
    assert len(_clicks(game)) < 3
    if how == "stopped":
        runner.toggle()
    game.box, runner.hands.user_active = None, active
    _play(desk, runner, 30)
    assert game.plays[:1] == [HARD] and not [text for _, text in runner.said if "can't" in text]


@pytest.mark.parametrize("late", [False, True], ids=["in time", "late"])
@pytest.mark.parametrize("box", [shapes.popup, shapes.purchase, shapes.error], ids=["a pop-up", "a question", "an error"])
def test_a_click_on_something_in_front_picks_nothing(desk, box, late):
    """It can be gone by the time your click is noticed."""
    game, runner, wrong = _watched(desk, Asked())
    runner.toggle()
    game.box = None
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1))
    game.box = box
    _play(desk, runner, 1)
    if late:
        game.box, desk.late = None, True
    desk.you_click(runner, 1, 482, 202)
    game.box, desk.late = None, False
    _pick_by_hand(desk, runner, game, ("night", 2), "vote")
    _play(desk, runner, 3)
    assert game.plays == [OLDER]
    assert len(runner.cfg["vote_steps"]) == (2 if box is shapes.error else 3)      # after an error that page is a new one


def test_a_click_of_yours_after_its_vote_is_no_night(desk):
    game, runner, wrong = _watched(desk, Picked(), night=HARD)
    game.COUNT_S = 4
    game.go("choose")
    while not game.page.voted:
        _play(desk, runner, 0.3)
    desk.you_click(runner, 1, 900, 600)
    _play(desk, runner, 10)
    assert game.plays == [HARD] and runner.cfg["vote_steps"] == []


# ---------------------------------------------------------------- Roblox asks something

ASKS = "Roblox asks something in this window, so it waits until you have answered"


class Asked(Picked):
    """Roblox has a question of its own: box puts it in front of the game."""
    box, after = staticmethod(shapes.purchase), 0        # after so many clicks

    def picture(self):
        img = super().picture()
        if not self.box or len(_clicks(self)) < self.after:
            return img
        if ("asks", id(img)) not in self.cache:
            self.cache["asks", id(img)] = img, self.box(img)
        return self.cache["asks", id(img)][1]


@pytest.mark.parametrize("settings", [dict(vote_steps=_steps([(733, 447), (733, 447)])), dict(night=HARD)], ids=["remembered", "chosen"])
@pytest.mark.parametrize("screen", ["choose", "match", "end"])
def test_never_answers_when_roblox_asks_something(desk, monkeypatch, settings, screen):
    """It could be whether you want to buy something, and then the white button is a yes."""
    monkeypatch.setattr(B, "KEEP_AWAKE_S", 15)
    game, runner, wrong = _watched(desk, Asked(seconds=60), **settings)
    if screen != "match":
        game.go(screen)
    _play(desk, runner, 70)
    assert game.events == [] and runner.bots[1].state() == "Roblox asks something"
    assert [text for _, text in runner.said if text == ASKS] == [ASKS]
    assert wrong == [("Roblox asks something in front of the game", "Account 1", "")]
    game.box = None                                          # you have answered
    _play(desk, runner, 30)
    assert _clicks(game) or screen == "end"                  # that one is over by now


@pytest.mark.parametrize("box", [shapes.purchase, shapes.popup], ids=["a question", "a pop-up"])
def test_stops_when_something_opens_while_it_clicks(desk, box):
    game, runner, wrong = _watched(desk, Asked(), vote_steps=_steps([(560, 197), (640, 500), (640, 500)]))
    game.go("choose")
    game.box, game.after = box, 1
    _play(desk, runner, 2.5)
    assert _clicks(game)[0][0] == 560 and 640 not in [x for x, _ in _clicks(game)]


class Lost(Asked):
    """The connection is lost after so many clicks. Reconnect leads to another server, and its page is a new one."""
    box = staticmethod(lambda img: shapes.error(img, 277))

    def on_click(self, x, y):
        if self.box and len(_clicks(self)) >= self.after:
            Idle.on_click(self, x, y)
            self.box = None
            self.go("choose")
        else:
            super().on_click(x, y)


@pytest.mark.parametrize("after", [1, 2])
def test_the_connection_is_lost_between_its_clicks(desk, after):
    game, runner, wrong = _watched(desk, Lost(), vote_steps=OLD)
    game.after = after
    game.go("choose")
    _play(desk, runner, 14)
    assert game.plays[:1] == [OLDER] and len(_clicks(game)) == after + 1 + len(OLD)


def test_the_connection_is_lost_between_your_clicks(desk):
    """Then only those on the new page are how a night gets picked."""
    game, runner, wrong = _watched(desk, Lost(), night=False)
    game.after = 1
    game.go("choose")
    _play(desk, runner, 1)
    _pick_by_hand(desk, runner, game, ("game", 1))
    _play(desk, runner, 3)
    assert not game.box and not game.page.voted
    _pick_by_hand(desk, runner, game, ("game", 1), ("night", 2), "vote")
    _play(desk, runner, 3)
    assert game.plays[:1] == [OLDER] and len(runner.cfg["vote_steps"]) == 3


@pytest.mark.parametrize("screen", ["lobby", "end"])
def test_a_click_of_yours_on_a_page_you_left(desk, monkeypatch, screen):
    """No night came of it, so there is nothing to go by the next time but the one you chose in the app."""
    game, runner, wrong = _stuck(desk, monkeypatch)
    _pick_by_hand(desk, runner, game, ("game", 1))
    game.go(screen)
    _play(desk, runner, 1)
    game.how["locked"] = ()
    game.go("choose")
    _play(desk, runner, 30)
    assert game.plays[:1] == [HARD]


def test_a_pop_up_that_does_not_close(desk, monkeypatch):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    match, game.image = game.image, shapes.prompt(_shot("match_night_15x"))
    _play(desk, runner, 60)
    assert len(_clicks(game)) == B.CLOSES and runner.bots[1].state() == "Roblox asks something"
    said = [text for _, text in runner.said if "pop-up" in text]
    assert said == ["closed one of Roblox's pop-ups", "one of Roblox's pop-ups doesn't close, have a look at this window"]
    assert wrong == [("one of Roblox's pop-ups doesn't close", "Account 1", "")]
    game.image = match
    _play(desk, runner, 2)
    game.image = shapes.popup(match)                         # another one, later on
    _play(desk, runner, 1)
    assert len(_clicks(game)) > B.CLOSES and runner.said[-1] == ("Account 1", said[0])


# ---------------------------------------------------------------- what goes wrong

def _watched(desk, game, **settings):
    """A runner that plays it, and the problems it reports. Most nights here are lost: runner.lost has those."""
    game, runner, wrong = desk.open(1, game), _runner(**settings), []
    runner.lost = []
    runner.wrong = lambda what, bot=None, more="": (runner.lost if "lost the night" in what else wrong).append((what, bot.name, more))
    runner.refresh(), runner.toggle()
    return game, runner, wrong


def test_a_night_that_goes_well_is_no_problem(desk):
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 170)
    assert game.runs >= 3 and wrong == []


@pytest.mark.parametrize("won", [False, True])
def test_a_lost_night_is_reported(desk, monkeypatch, won):
    monkeypatch.setattr(Game, "WON", won)
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 85)
    assert game.runs == 2 and [what for what, *_ in runner.lost] == ([] if won else ["lost the night"])


def test_a_night_lost_without_a_unit_says_so(desk, monkeypatch):
    monkeypatch.setattr(Game, "fits", lambda self, x, y: False)
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 60)
    assert runner.lost == [("lost the night without placing a unit", "Account 1", "")] and wrong == []


def test_an_endless_run_that_ends_is_no_lost_night(desk):
    game, runner, wrong = _watched(desk, Game("endless", ENDLESS[:2], 10), vote_steps=_steps(), endless_end=119)
    _play(desk, runner, 150)
    assert game.runs >= 2 and runner.lost == [] and wrong == []


def test_money_it_cannot_read_is_a_problem(desk, monkeypatch):
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=400))
    _play(desk, runner, 20)
    monkeypatch.setattr(B.MoneyReader, "read", lambda self, img: None)
    _play(desk, runner, 10)
    assert wrong == []                                   # something can be in front of it for a moment
    _play(desk, runner, 20)
    assert wrong == [("can't read the money", "Account 1", "")]
    desk.cursor = lambda: (100 + round(desk.clock.now * 997) % 900, 300)
    _play(desk, runner, 10)
    assert runner.bots[1].trouble and len(wrong) == 1    # it is still there when you come to have a look


def test_money_it_does_not_look_for_is_no_problem(desk, monkeypatch):
    """It couldn't be read for a moment, and right then you begin to use the mouse for a while."""
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=400))
    _play(desk, runner, 20)
    with monkeypatch.context() as moment:
        moment.setattr(B.MoneyReader, "read", lambda self, img: None)
        _until(desk, runner, lambda: runner.bots[1].match.blind)
    desk.cursor = lambda: (100 + round(desk.clock.now * 997) % 900, 300)
    _play(desk, runner, 40)
    assert wrong == []


def test_a_game_that_does_not_react_to_clicks_is_a_problem(desk, monkeypatch):
    monkeypatch.setattr(Game, "DEAF", 99)
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=10), vote_steps=_steps())
    _play(desk, runner, 38)
    assert game.screen == "end" and [what for what, *_ in wrong] == ["the game doesn't react to clicks"]


def test_the_lobby_after_a_match_is_a_problem(desk):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), elevator=True)
    _play(desk, runner, 10)
    game.image = _shot("lobby_1")
    _play(desk, runner, 25)
    assert wrong == [("back in the lobby after a match", "Account 1", "")]
    _play(desk, runner, 60)                              # and that it doesn't find the way to an elevator is another one
    assert wrong[1:] == [("couldn't tell where it stands in the lobby", "Account 1", "")]


@pytest.mark.parametrize("lift, own, goes", [("", {}, "night"), ("", {"played": "endless"}, "endless"), ("christmas endless", {"played": "endless"}, "christmas endless"),
                                             ("night", {"played": "christmas"}, "night"), ("one of next year", {"played": "endless"}, "endless")])
def test_goes_to_the_elevator_that_you_have_chosen(desk, lift, own, goes):
    game, runner, _ = _watched(desk, Idle("lobby_1"), lift=lift)
    bot = runner.bots[1]
    bot.own.update(own)
    assert bot.elevator() is None, "only when you have switched that on"
    runner.cfg["elevator"] = True
    assert bot.elevator() == goes


@pytest.mark.parametrize("own", [{}, {"played": "christmas"}], ids=["switched off", "an elevator it doesn't know"])
def test_the_lobby_after_a_match_is_one_problem_when_it_stays_there(desk, monkeypatch, own):
    monkeypatch.delitem(lobby.WAYS, "christmas")         # as it is with the next event
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), elevator=bool(own), **own)
    _play(desk, runner, 10)
    runner.bots[1].christmas = bool(own)
    runner.bots[1].own.update(own)
    game.image = _shot("lobby_1")
    _play(desk, runner, 90)
    assert wrong == [("back in the lobby after a match", "Account 1", "")] and runner.bots[1].state() == "In the lobby"


def test_keeps_how_the_match_looked_last(desk):
    game, runner, _ = _watched(desk, Idle("match_night_15x"))
    _play(desk, runner, 5)
    game.image = _shot("lobby_1")
    _play(desk, runner, 5)
    b = runner.bots[1]
    assert np.array_equal(b.played, _shot("match_night_15x")) and np.array_equal(b.frame, _shot("lobby_1"))


def _clicks(game):
    return [at for what, *at in game.events if what == "click"]


def test_stays_out_when_reconnecting_is_switched_off(desk):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[], reconnect=False)
    _play(desk, runner, 5)
    game.image = shapes.error(_shot("match_night_15x"), 277)
    _play(desk, runner, 60)
    assert _clicks(game) == [] and runner.bots[1].state() == "Disconnected"
    assert ["Reconnect is switched off in Settings" in text for _, text in runner.said].count(True) == 1, runner.said


@pytest.mark.parametrize("number", [277, 276])
def test_goes_on_after_the_connection_was_lost(desk, number):
    match = _shot("match_night_15x")
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 5)
    assert _clicks(game) == []
    game.image = shapes.error(match, number)
    _play(desk, runner, 5)
    (x, y), = _clicks(game)
    assert abs(x - 640 - 93) < 6 and abs(y - 360 - 87) < 6                  # Reconnect
    assert ("Account 1", f"lost the connection (error {number}), pressed Reconnect") in runner.said
    assert wrong == [(f"lost the connection, error {number}", "Account 1", "")]
    game.image = match
    _play(desk, runner, B.RECONNECT_S)
    game.image = shapes.error(match, number)                                # and once more, later on
    _play(desk, runner, 120)
    assert len(_clicks(game)) == 1 + B.RECONNECTS and runner.bots[1].state() == "Reconnecting"
    assert [text for _, text in runner.said if text == LATER] == [LATER]


LATER = "couldn't reconnect, so from now on it tries again every 5 minutes"


# ---------------------------------------------------------------- a screen in HDR mode

_reads = B.MoneyReader.read                       # the real one, which has to find the number in the picture


def _on_a_bright_screen(desk, monkeypatch, light):
    """In these games the money is in the first pixels of the picture, and there it wouldn't be the same number."""
    desk.light, real, seen = light, B.evened, {}

    def evened(img, much):                                   # the same one gives the same again, so that it is only looked at once
        if (id(img), much) not in seen:
            seen[id(img), much] = img, real(img, much)
        return seen[id(img), much][1]
    monkeypatch.setattr(B, "evened", evened)
    monkeypatch.setattr(B.MoneyReader, "read", lambda self, img: next(
        (int(g.money) for g in desk.games.values() if getattr(g, "money", None) and g.screen == "match"), None))


@pytest.mark.parametrize("light", [1.2, 1.6, 1.9, 2.2, 3.0, 3.4, 3.8, 5.0, 6.0])
def test_plays_night_after_night_on_a_screen_in_hdr_mode(desk, monkeypatch, light):
    """Everything is several times as bright there. The panel of the end screen then has the colour of one of Roblox's own boxes, and
    "Roblox asks something" was all that came of it: nobody pressed Play Again."""
    _on_a_bright_screen(desk, monkeypatch, light)
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 170)
    assert game.runs >= 3 and game.missed == 0 and wrong == [], runner.said[-6:]
    assert abs(runner.bots[1].light - light) < 0.1 * light if light > 1.4 else runner.bots[1].light == 1


@pytest.mark.parametrize("light", [1.9, 3.0, 3.8, 5.0])
@pytest.mark.parametrize("mode, waves", [("night", NIGHT), ("endless", ENDLESS[:2])], ids=["night", "endless"])
def test_starts_at_the_end_screen_of_a_screen_in_hdr_mode(desk, monkeypatch, mode, waves, light):
    """That of Endless stays until somebody presses something. There is no other picture to go by then."""
    _on_a_bright_screen(desk, monkeypatch, light)
    game = desk.open(1, Game(mode, waves, seconds=5))
    game.go("end")
    runner = _runner(vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _play(desk, runner, 12)
    assert game.screen in ("teleport", "loading") and game.missed == 0 and sum(e[0] == "click" for e in game.events) == 1


@pytest.mark.parametrize("light", [1.9, 3.8, 6.0])
def test_knows_robloxs_boxes_on_a_screen_in_hdr_mode(desk, monkeypatch, light):
    """It closes a pop-up, presses Reconnect, and leaves a question to you. None of the three was seen there."""
    _on_a_bright_screen(desk, monkeypatch, light)
    match = _shot("match_night_15x")
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 5)
    assert _clicks(game) == []
    game.image = shapes.popup(match)
    _play(desk, runner, 1)
    assert runner.said[-1] == ("Account 1", "closed one of Roblox's pop-ups") and len(_clicks(game)) == 1
    game.image = match
    _play(desk, runner, 5)
    game.image = shapes.purchase(match)
    _play(desk, runner, 20)
    assert len(_clicks(game)) == 1 and runner.bots[1].state() == "Roblox asks something"
    game.image = shapes.error(match, 277)
    _play(desk, runner, 5)
    x, y = _clicks(game)[1]
    assert len(_clicks(game)) == 2 and abs(x - 640 - 93) < 6 and abs(y - 360 - 87) < 6


def test_hdr_is_switched_off_and_on_while_it_plays(desk, monkeypatch):
    _on_a_bright_screen(desk, monkeypatch, 3.8)
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    for light in (3.8, 1, 2.4, 1):
        desk.light, runs = light, game.runs
        _play(desk, runner, 130)
        assert game.runs > runs and abs(runner.bots[1].light - light) < 0.1 * light, light
    assert game.missed == 0 and wrong == []


@pytest.mark.parametrize("before, after", [(3.8, 1), (4.1, 1), (5.2, 1), (5.0, 2.4), (3.0, 2.2), (6.0, 2.0), (2.0, 5.2), (1, 4.1)])
def test_sees_the_money_again_after_the_light_has_changed(desk, monkeypatch, before, after):
    """HDR is switched off, somebody moves its brightness, or the window goes to another screen, in the middle of a match. In the picture that
    is still evened out by what it was before nearly nothing may be left."""
    monkeypatch.setattr(B.MoneyReader, "read", _reads)
    desk.light = before
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    bot = runner.bots[1]
    _play(desk, runner, 20)
    assert bot.match.money and abs(bot.light - before) < 0.1 * before
    desk.light = after
    _play(desk, runner, 40)
    assert abs(bot.light - after) < 0.1 * after, runner.said[-3:]
    clicks, bot.match.money = len(_clicks(game)), None
    _play(desk, runner, 60)
    assert bot.match.money and len(_clicks(game)) > clicks and R.trouble(bot) is None and wrong == []


@pytest.mark.parametrize("before, after", [(4.1, 1), (5.2, 2.4), (1, 3.8)])
def test_the_light_changes_at_the_end_screen(desk, monkeypatch, before, after):
    """That of Endless stays until somebody presses something."""
    _on_a_bright_screen(desk, monkeypatch, before)
    game, runner, wrong = _watched(desk, Game("endless", ENDLESS[:2], seconds=15), vote_steps=_steps())
    _play(desk, runner, 25)
    assert game.screen == "match" and abs(runner.bots[1].light - before) < 0.1 * before
    desk.light = after
    game.go("end")
    _play(desk, runner, 25)
    assert game.runs >= 1 or game.screen in ("teleport", "loading"), runner.said[-4:]


@pytest.mark.parametrize("light, unlit", [(1, 117), (3.0, 145), (3.8, 145), (5.2, 125), (6.0, 117)])
def test_presses_yes_again_on_a_screen_in_hdr_mode_when_a_click_got_lost(desk, monkeypatch, light, unlit):
    """There a button can be as white as the one that is lit up. So it can't tell by them whether the first click has done something."""
    monkeypatch.setattr(Game, "DEAF", 1)
    real = shapes.buttons

    def buttons(img, pressed):
        out = real(img, pressed)
        if pressed is not True:
            yes = B.yes_place(out)
            part = out[yes.y - 5:yes.y + yes.h + 5, yes.x - 5:yes.x + yes.w + 5]
            part[:] = np.clip(part * (unlit / 117), 0, 255)
        return out
    monkeypatch.setattr(shapes, "buttons", buttons)
    _on_a_bright_screen(desk, monkeypatch, light)
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=8), vote_steps=_steps())
    _play(desk, runner, 100)
    assert game.runs >= 2 and game.missed == 0 and wrong == [], runner.said[-4:]


@pytest.mark.parametrize("end, middle", [(shapes.end(1280, 720, pressed=None), 0.425), (shapes.ended(1280, 720), 0.344), (shapes.ended(1280, 720, won=False), 0.344),
                                         (shapes.ended(1280, 720, morning=True), 0.5)], ids=["a question", "won", "lost", "won in the first hours"])
@pytest.mark.parametrize("gamma", [0.6, 0.7, 0.75])
def test_a_filter_of_the_graphics_card_is_no_hdr(desk, monkeypatch, gamma, end, middle):
    """It makes the dark parts of the game brighter and leaves the bright ones. The speed button, all dark, can't tell the one from the other,
    but nothing could be read any more once that was evened out. The end screen looks like a question with it, and there it helps."""
    table = np.round(255 * (np.arange(256) / 255) ** gamma).astype(np.uint8)
    monkeypatch.setattr(shapes, "brighter", lambda img, much: cv2.LUT(img, table))
    monkeypatch.setattr(B.MoneyReader, "read", _reads)
    desk.light = gamma
    match = _shot("match_night_15x")
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    bot = runner.bots[1]
    for night in range(2):
        game.image, clicks = match, len(_clicks(game))
        _play(desk, runner, 60)
        assert bot.match.money and bot.light == 1 and len(_clicks(game)) > clicks and wrong == [], runner.said[-4:]
        game.image, clicks = end, len(_clicks(game))
        _play(desk, runner, 20)
        pressed = [abs(x / 1280 - middle) < 0.055 and abs(y / 720 - 0.84) < 0.027 for x, y in _clicks(game)[clicks:]]
        assert pressed and all(pressed), (runner.said[-4:], _clicks(game)[clicks:])


def test_a_game_that_gets_dark_or_hazy_is_no_other_screen(desk):
    """Many pop-ups darken it, and then they are gone. Some testers' windows flash white. All of the light isn't stronger by that."""
    match = _shot("match_night_15x")
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    for shade, much in ((0, 0.5), (0, 1), (0, 0.25), (0, 1), (0, 0.75), (255, 0.95), (255, 0.9), (255, 0.8), (255, 0.6)):
        game.image = np.round(shade + (match.astype(float) - shade) * much).astype(np.uint8)
        _play(desk, runner, 8)
        assert runner.bots[1].light == 1, (shade, much)


@pytest.mark.parametrize("box", [shapes.purchase, lambda img: shapes.error(img, 999, words="Gems: #")], ids=["a purchase", "in the grey of the errors"])
def test_a_question_in_front_of_the_end_screen_is_no_other_screen(desk, box):
    """Its box is where the panel of that screen is, and a bit lighter."""
    game, runner, wrong = _watched(desk, Idle("end_lost_1"), slots=[])
    game.image = box(shapes.end(1280, 720))
    assert B.classify(game.image, runner.T if hasattr(runner, "T") else B.Templates())[0] == "question"
    _play(desk, runner, 20)
    assert _clicks(game) == [] and runner.bots[1].light == 1 and runner.bots[1].state() == "Roblox asks something"


@pytest.mark.parametrize("size, light, old", [((1920, 1017), 1.5, False), ((1920, 1017), 3.8, False), ((2560, 1377), 5.0, False), ((2560, 1377), 3.8, True)])
def test_leaves_a_question_in_front_of_the_end_screen_to_you_on_a_screen_in_hdr_mode(desk, monkeypatch, size, light, old):
    """In a big window the panel can be seen around it, in half of its shade. That is no other light, and YES would be a click behind the box."""
    monkeypatch.setattr(Idle, "SIZE", size)
    desk.light, end = light, shapes.end(*size, pressed=False)
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    game.image = cv2.resize(game.image, size, interpolation=cv2.INTER_LINEAR)
    _play(desk, runner, 10)
    assert abs(runner.bots[1].light - light) < 0.1 * light
    game.image = shapes.purchase(end, old=old)
    _play(desk, runner, 60)
    assert _clicks(game) == [] and abs(runner.bots[1].light - light) < 0.1 * light and runner.bots[1].state() == "Roblox asks something"


@pytest.mark.parametrize("light", [1.45, 1.5, 1.6])
def test_the_page_with_the_votes_is_no_box_of_robloxs_on_a_screen_in_hdr_mode(desk, light):
    """As bright as that it has the colour of one."""
    size = Idle.SIZE = 1366, 697
    try:
        desk.light = light
        game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
        game.image = cv2.resize(game.image, size, interpolation=cv2.INTER_LINEAR)
        _play(desk, runner, 10)
        assert abs(runner.bots[1].light - light) < 0.1 * light
        game.image = shapes.votes(*size)
        assert B.classify(shapes.brighter(game.image, light), B.Templates())[0] == "question"
        _play(desk, runner, 30)
        assert abs(runner.bots[1].light - light) < 0.1 * light and runner.bots[1].screen == "votes"
    finally:
        Idle.SIZE = 1280, 720


@pytest.mark.parametrize("light", [3.0, 5.2, 6.0])
def test_no_screen_is_as_bright_as_a_question_makes_it_look(desk, light):
    """A box in the grey of the errors, in front of an end screen that isn't darkened by it, would be a panel with twelve and more times the light."""
    desk.light = light
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 10)
    assert abs(runner.bots[1].light - light) < 0.1 * light
    end = shapes.end(1280, 720, pressed=False)
    alone = shapes.purchase(np.zeros_like(end), old=True)
    rows, columns = np.nonzero(alone.max(axis=2))
    box = np.s_[rows.min():rows.max() + 1, columns.min():columns.max() + 1]
    end[box] = alone[box]
    game.image = end
    _play(desk, runner, 60)
    assert _clicks(game) == [] and abs(runner.bots[1].light - light) < 0.1 * light and runner.bots[1].state() == "Roblox asks something"


def test_the_internet_is_gone_for_hours(desk):
    """After a click the game is there for a moment, and then the message again."""
    match, game = _shot("match_night_15x"), Idle("match_night_15x")
    lost = shapes.error(match, 277)
    game.picture = lambda: match if desk.clock.now - clicked[0] < 1 else lost
    clicked, note = [-100.0], game.on_click
    game.on_click = lambda x, y: (clicked.insert(0, desk.clock.now), note(x, y))
    game, runner, wrong = _watched(desk, game, slots=[])
    _play(desk, runner, 60)
    assert len(_clicks(game)) == B.RECONNECTS
    _play(desk, runner, 340)
    assert len(_clicks(game)) == B.RECONNECTS + 1 and [text for _, text in runner.said if text == LATER] == [LATER]


def test_the_window_can_ask_at_any_moment(desk):
    """What it shows is read by another thread, also between the two steps of noting a new screen."""
    _, runner, _ = _watched(desk, Idle("match_night_15x"))
    b = runner.bots[1]
    b.screen, b.hits = "error", {}
    assert b.state() in ("Reconnecting", "Disconnected") and b.problem()


@pytest.mark.parametrize("number, says, reported", [
    (264, "this account was opened somewhere else", False), (273, "this account was opened somewhere else", False),
    (267, "the game has thrown this account out", True), (268, "the game has thrown this account out", True),
    (524, "Roblox doesn't let this account back onto that server (error 524). That's no ban", True),
    (769, "couldn't move this account to its next server (error 769). That's no ban", True),
    (770, "couldn't move this account to its next server (error 770). That's no ban", True)])
def test_does_not_fight_its_way_back_in(desk, number, says, reported):
    """You play this account on your phone, or the game doesn't want it any more."""
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 2)
    game.image = _only_ok(number) if number in (524, 769, 770) else shapes.error(_shot("match_night_15x"), number)
    _play(desk, runner, 60)
    assert _clicks(game) == [] and runner.bots[1].state() == "Disconnected"
    assert [text for _, text in runner.said if says in text] == [runner.said[-1][1]]
    assert [what for what, *_ in wrong] == ([f"lost the connection, error {number}"] if reported else [])


def test_a_message_on_its_way_out_says_nothing(desk):
    """In the same second the log said "pressed Reconnect" and "just join again", and three seconds later it was in the lobby: after
    the click its button goes first."""
    game, runner, _ = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 5)
    game.image = shapes.error(_shot("match_teleport_hud"), 769)
    note = game.on_click

    def click(x, y):
        note(x, y)
        _, button, _ = B.roblox_box(game.image)
        game.image = game.image.copy()
        game.image[button.y - 2:button.y + button.h + 2, button.x - 2:button.x + button.w + 2] = (61, 59, 58)
        assert B.roblox_box(game.image) == ("error", None, 769)
    game.on_click = click
    _until(desk, runner, lambda: _clicks(game))
    _play(desk, runner, 1)
    assert "pressed Reconnect" in runner.said[-1][1], runner.said
    game.image = _shot("lobby_1")
    _play(desk, runner, 3)
    assert not [text for _, text in runner.said if "no ban" in text], runner.said


def test_a_message_on_its_way_in_is_not_a_kick(desk):
    """Its button is the last thing to come up. Two testers were told that the game had thrown them out, and then it pressed Reconnect."""
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 5)
    full = shapes.error(_shot("match_night_15x"), 1025)
    _, button, number = B.roblox_box(full)
    assert number == 1025
    game.image = full.copy()
    game.image[button.y - 2:button.y + button.h + 2, button.x - 2:button.x + button.w + 2] = (61, 59, 58)
    assert B.roblox_box(game.image) == ("error", None, 1025)
    _play(desk, runner, 1)
    game.image = full
    _until(desk, runner, lambda: _clicks(game))
    assert "lost the connection (error 1025), pressed Reconnect" in runner.said[-1][1], runner.said
    assert not [text for _, text in runner.said if "thrown this account out" in text], runner.said
    assert [what for what, *_ in wrong] == ["lost the connection, error 1025"]


def test_reconnecting_takes_a_while_on_a_slow_computer(desk):
    """The message stays there for so long, with a grey button. The log said that the game had thrown the account out, and 14 seconds
    later it was in the lobby."""
    game, runner, _ = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 5)
    full, note = shapes.error(_shot("match_night_15x"), 1025), game.on_click
    grey, (_, button, _) = full.copy(), B.roblox_box(full)
    grey[button.y - 2:button.y + button.h + 2, button.x - 2:button.x + button.w + 2] = (61, 59, 58)
    assert B.roblox_box(grey) == ("error", None, 1025)
    game.image = full
    game.on_click = lambda x, y: (note(x, y), setattr(game, "image", grey))
    _until(desk, runner, lambda: _clicks(game))
    _play(desk, runner, 20)
    b = runner.bots[1]
    assert len(_clicks(game)) == 1 and b.state() == "Reconnecting" and b._stays_out() is None
    assert not [text for _, text in runner.said if "thrown this account out" in text], runner.said
    _play(desk, runner, 60)                              # by then nothing comes of it any more
    assert b.state() == "Disconnected" and "thrown this account out" in runner.said[-1][1], runner.said


def test_says_that_roblox_has_an_update(desk):
    """The game's new servers take only the new version then. Within an hour six testers were thrown out, and all of them read that
    they could just join again."""
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 2)
    game.image = _only_ok(280)
    _play(desk, runner, 60)
    assert _clicks(game) == [] and runner.bots[1].state() == "Roblox has an update"
    assert [text for _, text in runner.said if "error 280" in text] == [
        "Roblox has an update, and the game only lets the new version in (error 280). Close this window and join the game again, "
        "Roblox updates itself then"]
    assert [what for what, *_ in wrong] == ["lost the connection, error 280"]


def _only_ok(number, behind="match_teleport_hud"):
    return shapes.error(_shot(behind), number, words="(Error Code: #)", base=267)


def test_goes_on_after_a_failed_move_when_there_is_a_button_for_it(desk):
    """The same error can come with a white button to reconnect."""
    game, runner, _ = _watched(desk, Idle("match_night_15x"), slots=[])
    _play(desk, runner, 2)
    game.image = shapes.error(_shot("match_night_15x"), 769)
    _play(desk, runner, 10)
    assert len(_clicks(game)) == 1 and runner.bots[1].state() == "Reconnecting"


def test_a_mistake_between_two_windows_does_not_end_it(desk, monkeypatch):
    """The loop is a thread of its own: it would be gone without a word, and the window would still say that it plays."""
    _, runner, wrong = _watched(desk, Idle("match_night_15x"))
    turns = []

    def turn():
        turns.append(1)
        if len(turns) == 3:
            runner.stop_flag = True
        raise OSError("this computer is out of handles")
    monkeypatch.setattr(runner, "turn", turn)
    monkeypatch.setattr(runner, "_watch", lambda: None)
    runner.wrong = lambda what, bot=None, more="": wrong.append((what, bot, "in turn" in more))
    runner.run()
    assert len(turns) == 3 and wrong[0] == ("round failed: OSError", None, True)


@pytest.mark.parametrize("deaf, away, story_says, says", [
    (99, None, "YES: 7 clicks, the first after 0 s, the last look at it: waiting", "back in the lobby: Play Again didn't react to 7 clicks"),
    (0, "teleport", "YES: 1 clicks, the first after 0 s, the last look at it: pressed",
     "back in the lobby: Play Again was pressed, but the game went back anyway"),
    (99, "end", "no end screen seen", "in the lobby: once it is started, it goes to an elevator by itself")], ids=["deaf", "taken", "not seen"])
def test_a_report_from_the_lobby_says_what_became_of_play_again(desk, deaf, away, story_says, says):
    """Maybe the game took none of the clicks, or it took one and went to the lobby. Or there was no end screen to be seen at all."""
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=5), elevator=True)
    go, game.DEAF = game.go, deaf
    game.go = lambda screen: go("lobby" if screen == away else screen)
    while "back in the lobby after a match" not in [what for what, *_ in wrong] and desk.clock.now < 1100:
        _play(desk, runner, 1)
    story = runner.bots[1].story()[0].split("\n")
    assert story[-1] == story_says and runner.said[-1][1] == says


@pytest.mark.parametrize("busy, why, told", [
    ("your mouse", inputs.YOURS, "you used the mouse while Play Again was there"),
    ("a window in front", "Another window is in front of this one", "another window was in front of Play Again")])
@pytest.mark.parametrize("rests", [(1, 2.5), (6, 8), (7.5, 9.5), (99, 99)], ids=["early", "in the middle", "late", "never"])
def test_presses_play_again_as_soon_as_it_can(desk, rests, busy, why, told):
    """You are doing something else. The end screen is there for ten seconds, and it needs only a moment of them. For the mouse it
    waits until you rest, but not for long: a tester who went on with it got sent to the lobby, night after night."""
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _until(desk, runner, lambda: game.since and desk.clock.now > game.since + 44)
    over = game.since + 45
    rest = lambda: rests[0] < desk.clock.now - over < rests[1]

    def cursor():
        if not rest():
            desk.at = 100 + round(desk.clock.now * 997) % 900, 300
        return desk.at
    if busy == "your mouse":
        desk.cursor = cursor
    else:
        desk.covered = lambda hwnd, x, y: not rest()
    before, moves = desk.in_front, len(desk.switches)
    _until(desk, runner, lambda: game.screen == "end")
    if busy == "your mouse":
        desk.in_front = before = 77                          # your own window
        while desk.clock.now < over + 9 and not game.yes:
            _play(desk, runner, 0.1)
        assert game.yes and desk.clock.now - over < min(rests[0] + 2, 4.5) and len(desk.switches) <= moves + 2
        assert desk.in_front == before                       # that one is in front again
    _play(desk, runner, 14)
    if rests[1] < 10 or busy == "your mouse":
        assert game.screen != "lobby" and wrong == []
    else:
        story = runner.bots[1].story()[0]
        assert wrong == [("back in the lobby after a match", "Account 1", "")] and "YES: 0 clicks, the last look at it: waiting. " + why in story
        assert runner.said[-1][1] == f"back in the lobby: {told}. Walk into an elevator"


def test_says_what_was_in_front_when_windows_never_let_it_go_back(desk):
    """Somebody left a window open in which they had to pick a file, and went to bed. The night was won, and nobody could press Play Again."""
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=30), vote_steps=_steps())
    _until(desk, runner, lambda: game.since and desk.clock.now > game.since + 20)
    desk.focus, desk.in_front = lambda hwnd: False, 77
    _until(desk, runner, lambda: game.screen == "lobby", 200)
    _play(desk, runner, 10)
    assert ("Account 1", "couldn't bring the window to the front: other.exe stays there, so it keeps trying") in runner.said
    assert runner.said[-1][1] == "back in the lobby: another window was in front of Play Again. Walk into an elevator", runner.said[-3:]
    assert "YES: 0 clicks, the last look at it: waiting. other.exe is in front of this one, and Windows doesn't let it come back" in runner.bots[1].story()[0]


def _busy(desk):
    """You use the mouse without a break, in a window of your own."""
    def cursor():
        desk.at = 100 + round(desk.clock.now * 997) % 900, 300
        return desk.at
    desk.cursor, desk.in_front = cursor, 77


def test_takes_your_mouse_for_nothing_but_play_again(desk):
    """Three accounts are done with their night at the same time. You go on in your own window, and that is where you always are again."""
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=15)) for hwnd in (1, 2, 3)]
    runner = _runner(all_windows=True, vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 25)
    _busy(desk)
    did, moves = [len(game.events) for game in games], len(desk.switches)
    _go_on(desk, runner, 40, until=lambda: any(game.screen == "end" for game in games))
    assert [len(game.events) for game in games] == did and len(desk.switches) == moves
    ended = desk.clock.now
    _go_on(desk, runner, 12)
    assert all(game.screen not in ("end", "lobby") for game in games) and desk.in_front == 77
    assert [len(_clicks(game)) for game in games] == [1 + sum(e[0] == "click" for e in game.events[:n]) for game, n in zip(games, did)]
    away = [when for when, hwnd in desk.switches[moves:]]
    assert away[-1] - away[0] < 2 and away[-1] - ended < 7


class Late(Game):
    """Its night ends right when a unit gets opened. The card stays there in front of the end screen, and no key does anything any more."""
    ends = False
    over = pressed = None                                    # when that was, and when YES took a click

    def on_map(self, x, y):
        super().on_map(x, y)
        if self.ends and self.card:
            self.over, self.ends = self.clock.now, False
            self.go("end")

    def on_click(self, x, y):
        super().on_click(x, y)
        self.pressed = self.pressed or self.yes and self.clock.now

    def picture(self):
        img = super().picture()
        if self.screen != "end" or not self.card:
            return img
        if ("late", id(img)) not in self.cache:
            self.cache["late", id(img)] = img.copy()
            self.show(self.cache["late", id(img)])
        return self.cache["late", id(img)]


@pytest.mark.parametrize("look", [0.03, 0.26])
def test_a_card_that_is_open_does_not_hold_up_play_again(desk, look):
    """It went on with the upgrade first, and waited for the card to close. On a slow computer that took nine of the ten seconds, and a
    tester was sent to the lobby three times."""
    game, grab = desk.open(1, Late("night", NIGHT, seconds=4000)), desk.grab
    game.money = 1000000
    desk.grab = lambda win: desk.clock.sleep(look) or grab(win)
    runner = _runner(vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 60, until=lambda: any(u[3] > 1 for u in game.units))
    game.ends = True
    _go_on(desk, runner, 60, until=lambda: game.over)
    _go_on(desk, runner, 9, until=lambda: game.pressed)
    assert game.pressed and game.pressed - game.over < 2


def test_what_was_in_the_way_in_a_match_does_not_hold_up_play_again(desk):
    """Something lay over the game for a moment, so the next click there waits for five seconds. But then the night was over."""
    game = desk.open(1, Game("night", NIGHT, seconds=4000))
    game.money, over = 1000000, []
    runner = _runner(vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 60, until=lambda: any(u[3] > 1 for u in game.units))

    def covered(hwnd, x, y):
        if not over and game.screen == "match":
            over.append(desk.clock.now), game.go("end")
        return bool(over) and desk.clock.now - over[0] < 0.3
    desk.covered = covered
    _go_on(desk, runner, 60, until=lambda: over)
    _go_on(desk, runner, 2.5, until=lambda: game.yes)
    assert game.yes


def test_says_that_the_game_aims_with_a_controller(desk):
    """It aims at a white dot then, whatever the mouse does, and so do all units. Nothing said so, and two testers lost night after night."""
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), slots=[])
    match = game.image
    _play(desk, runner, 5)
    assert R.trouble(runner.bots[1]) == "No unit slot is on"                   # so that there is nothing to do
    game.image = shapes.dot(match)
    _play(desk, runner, 5)
    assert R.trouble(runner.bots[1]) == "Controller connected"
    for img in match, shapes.dot(match):                                     # it goes away once that is unplugged
        game.image = img
        _play(desk, runner, 5)
        assert (R.trouble(runner.bots[1]) == "Controller connected") is (img is not match)
    assert len([text for _, text in runner.said if "controller" in text]) == 1 and wrong == []


def test_says_at_once_that_roblox_has_another_font(desk):
    """It reads the game's words and numbers. A tester had put another font into Roblox with Bloxstrap, and the app said only after three
    minutes that something was wrong. If it sees a match all the same, it can read that font."""
    black = np.zeros((720, 1280, 3), np.uint8)
    desk.fonts = {1, 3}
    game, _, _ = desk.open(1, Idle("lobby_1")), desk.open(2, Idle("lobby_1")), desk.open(3, Idle("match_night_15x"))
    runner = _runner()
    runner.refresh()
    _play(desk, runner, 3)
    told = [who for who, text in runner.said if "Bloxstrap" in text]
    assert told == ["Account 1"]
    assert [runner.bots[n].state() for n in (1, 2, 3)] == ["Can't read its font", "In the lobby", "Wave 4 of 15"]
    runner.chosen = {1, 2}
    runner.toggle()
    game.image = black
    _play(desk, runner, B.STUCK_S + 20)
    assert [who for who, text in runner.said if "Bloxstrap" in text] == told and not runner.bots[1].trouble      # once is enough
    game.image = _shot("match_night_15x")
    _play(desk, runner, 5)
    assert runner.bots[1].state() == "Wave 4 of 15"


def test_leaves_your_window_in_front_also_before_its_first_click(desk):
    """The game lies under your window, and only in front it can be seen. In the lobby there is nothing to click. So it didn't know where
    the mouse was, never noticed that you use it, and took your window away again and again."""
    grab = desk.grab
    desk.grab = lambda win: grab(win) if desk.in_front == win.hwnd else None
    desk.under = lambda hwnd: desk.in_front != hwnd
    desk.open(1, Idle("lobby_1"))
    runner = _runner(vote_steps=_steps(), from_screen=True)
    runner.refresh(), runner.toggle()
    _busy(desk)
    for _ in range(40):
        _go_on(desk, runner, 3)
        desk.in_front = 77                                   # you go on in your own window
    assert len(desk.switches) == 1


def test_opens_a_minimized_game_for_play_again_while_you_use_the_mouse(desk, monkeypatch):
    """There is no picture of one, so it goes by the time. Not before the night may be over, and then your own window is in front again."""
    read, focus = B.WaveReader.read, desk.focus
    monkeypatch.setattr(B.WaveReader, "read", lambda self, img: (got := read(self, img)) and (got[0], 4))
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=30), vote_steps=_steps())

    def opens(hwnd):
        game.win.hidden = False
        return focus(hwnd)
    desk.focus = opens
    _until(desk, runner, lambda: game.since and desk.clock.now > game.since + 40)           # at wave 3 of 4
    game.win.hidden = True
    _busy(desk)
    moves, over = len(desk.switches), game.since + 90
    _go_on(desk, runner, 6)
    assert len(desk.switches) == moves and game.win.hidden
    _go_on(desk, runner, 60, until=lambda: game.yes or game.screen == "lobby")
    assert game.yes and desk.clock.now - over < 9 and desk.in_front == 77 and len(desk.switches) - moves < 8


def test_opens_it_again_soon_when_you_minimize_it_at_the_end_of_a_night(desk, monkeypatch):
    """Play Again is only there for ten seconds, and it waited for thirty until it opened a window once more."""
    read, focus, opened = B.WaveReader.read, desk.focus, []
    monkeypatch.setattr(B.WaveReader, "read", lambda self, img: (got := read(self, img)) and (got[0], 4))
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=30), vote_steps=_steps())

    def opens(hwnd):
        if game.win.hidden:
            game.win.hidden = len(opened) < 1                # right away it is minimized again, the first time
            opened.append(desk.clock.now)
        return focus(hwnd) and not game.win.hidden
    desk.focus = opens
    _go_on(desk, runner, 100, until=lambda: game.since and desk.clock.now > game.since + 88)            # the last wave is nearly over
    game.win.hidden = True
    _go_on(desk, runner, 60, until=lambda: game.yes or game.screen == "lobby")
    assert game.yes and len(opened) == 2 and opened[1] - opened[0] < 7, (opened, game.screen, runner.said)


def test_does_not_open_a_window_all_the_time_that_you_want_minimized(desk, monkeypatch):
    """You minimize it again each time, right after it came up."""
    read, focus, opened = B.WaveReader.read, desk.focus, []
    monkeypatch.setattr(B.WaveReader, "read", lambda self, img: (got := read(self, img)) and (got[0], 4))
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=30), vote_steps=_steps())
    desk.focus = lambda hwnd: opened.append(desk.clock.now) or focus(hwnd) if game.win.hidden else focus(hwnd)
    _go_on(desk, runner, 100, until=lambda: game.since and desk.clock.now > game.since + 88)
    game.win.hidden = True
    _go_on(desk, runner, 300)
    assert 3 <= len(opened) <= 13, [round(when - opened[0]) for when in opened]


@pytest.mark.parametrize("draws", [0, 1], ids=["at once", "a second later"])
def test_a_game_that_was_minimized_once_gets_play_again_under_your_window_too(desk, monkeypatch, draws):
    """Open again it lies under yours, where it has no picture. It counted as minimized from then on, so nobody looked at it in front."""
    read, focus, grab, opened = B.WaveReader.read, desk.focus, desk.grab, []
    monkeypatch.setattr(B.WaveReader, "read", lambda self, img: (got := read(self, img)) and (got[0], 4))
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=30), vote_steps=_steps(), from_screen=True)

    def opens(hwnd):
        if game.win.hidden:
            game.win.hidden = opened.append(desk.clock.now)
        return focus(hwnd)
    desk.focus, desk.under = opens, lambda hwnd: desk.in_front != hwnd
    desk.grab = lambda win: grab(win) if desk.in_front == win.hwnd and not (opened and desk.clock.now - opened[0] < draws) else None
    _until(desk, runner, lambda: game.since and desk.clock.now > game.since + 40)           # at wave 3 of 4
    game.win.hidden = True
    _busy(desk)
    _go_on(desk, runner, 80, until=lambda: game.yes or game.screen == "lobby")
    assert game.yes and desk.in_front == 77 and len(opened) == 1
    assert len([text for _, text in runner.said if "minimized" in text]) == 1, runner.said


def _overlapping(desk, monkeypatch, last=4, seconds=30):
    """Three windows of which each lies over a part of the others, and the pictures come from the screen: only the one in front can be
    seen. The nights have so many waves."""
    grab, read = desk.grab, B.WaveReader.read
    desk.grab = lambda win: grab(win) if desk.in_front == win.hwnd else None
    desk.under = lambda hwnd: desk.in_front != hwnd
    monkeypatch.setattr(B.WaveReader, "read", lambda self, img: (got := read(self, img)) and (got[0], last))
    games = [desk.open(hwnd, Game("night", NIGHT, seconds=seconds)) for hwnd in (1, 2, 3)]
    runner = _runner(all_windows=True, vote_steps=_steps(), from_screen=True)
    runner.refresh(), runner.toggle()
    return games, runner


def test_plays_in_windows_that_lie_over_each_other(desk, monkeypatch):
    """A tester's three accounts lay like that with "Stop white flashes" on. The app looked at none but the one in front, and the others
    placed nothing, missed Play Again and stood in the lobby. Now each comes to the front in its turn."""
    games, runner = _overlapping(desk, monkeypatch, seconds=20)
    _go_on(desk, runner, 55)
    assert all(len(game.units) >= 3 for game in games), [game.units for game in games]
    _go_on(desk, runner, 180)
    assert all(game.runs >= 3 for game in games), ([game.runs for game in games], runner.said)
    assert not [text for _, text in runner.said if "lobby" in text or "can't see" in text], runner.said


@pytest.mark.parametrize("over, last", [(False, 11), (True, 13)], ids=["side by side", "over each other"])
def test_three_accounts_have_their_first_units_soon_on_a_slow_computer(desk, monkeypatch, over, last):
    """A look at one window takes 0.2 seconds there. Each account got one look at a time, and with the windows over each other each had to
    come to the front four times until its first unit was down. A tester's three nights were lost before that."""
    grab, first = desk.grab, {}

    class Timed(Game):
        def on_map(self, x, y):
            super().on_map(x, y)
            if self.units:
                first.setdefault(self.win.hwnd, desk.clock.now - began)
    desk.grab = lambda win: desk.clock.sleep(0.2) or (grab(win) if not over or desk.in_front == win.hwnd else None)
    if over:
        desk.under = lambda hwnd: desk.in_front != hwnd
    for hwnd in 1, 2, 3:
        desk.open(hwnd, Timed("night", NIGHT, seconds=100))
    runner = _runner(all_windows=True, vote_steps=_steps(), from_screen=over)
    runner.refresh(), runner.toggle()
    began = desk.clock.now
    _go_on(desk, runner, 40, until=lambda: len(first) == 3)
    assert len(first) == 3 and max(first.values()) < last, (first, desk.switches, runner.said)


def test_the_first_unit_of_a_new_night_does_not_wait_for_the_others(desk, monkeypatch):
    """The others lie over its window, and they are busy all the time."""
    grab, units = desk.grab, []
    desk.grab = lambda win: desk.clock.sleep(0.1) or (grab(win) if desk.in_front == win.hwnd else None)
    desk.under = lambda hwnd: desk.in_front != hwnd
    for hwnd in 2, 3:
        desk.open(hwnd, Busy("endless", ENDLESS, seconds=4000)).money = 5000
    runner = _runner(all_windows=True, vote_steps=_steps(), from_screen=True)
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 40)
    night = desk.open(1, Game("night", NIGHT, seconds=100))
    runner.refresh()
    began = desk.clock.now
    _go_on(desk, runner, 40, until=lambda: night.units)
    assert night.units and desk.clock.now - began < 10, (desk.clock.now - began, runner.said)


def test_looks_at_them_for_the_end_while_you_use_the_mouse(desk, monkeypatch):
    """Not before the night may be over, and then only now and then."""
    games, runner = _overlapping(desk, monkeypatch, last=5)
    _go_on(desk, runner, 58)
    _busy(desk)
    moves = len(desk.switches)
    _go_on(desk, runner, 6)
    assert len(desk.switches) == moves                       # they were at wave 3 of 5 when they were last seen
    _go_on(desk, runner, 60, until=lambda: all(game.yes or game.screen not in ("match", "end") for game in games))
    assert all(game.yes or game.screen not in ("match", "end", "lobby") for game in games), [game.screen for game in games]
    assert desk.in_front == 77 and len(desk.switches) - moves < 40, desk.switches[moves:]


class Busy(Game):
    """There is always a unit to place or a level to buy."""
    CAP, PAYS = 40, 600


@pytest.mark.skipif(sys.platform != "win32", reason="only there the pictures can come from the screen")
def test_a_night_that_can_be_seen_in_part_behind_two_busy_accounts(desk, monkeypatch):
    """Such a window is asked for its picture only now and then, because it flashes. One part of the app saw that Play Again was there,
    and when the one that presses it looked, there was no picture. So a tester's account stood in the lobby, and before that it had
    placed nothing at all in some of its nights."""
    from looter import windows
    grab, shown = desk.grab, []
    monkeypatch.setattr(windows, "time", desk.clock)
    monkeypatch.setattr(windows, "_asked", {})
    monkeypatch.setattr(windows, "_in_front", lambda hwnd, x, y: None if desk.in_front == hwnd or x < 200 else desk.in_front)
    monkeypatch.setattr(windows, "_of_this_app", lambda hwnd: False)
    monkeypatch.setattr(windows, "_copy", lambda w, h, at: grab(desk.games[desk.in_front].win))
    monkeypatch.setattr(windows, "_ask", lambda hwnd, w, h: shown.append((desk.clock.now, hwnd)) or grab(desk.games[hwnd].win))
    desk.grab = lambda win: windows._on_the_screen(win.hwnd, 0, 0, *win.size, windows.SOON_S if win.soon else windows.ASK_S)
    desk.under = windows.under
    night = desk.open(1, Game("night", NIGHT, seconds=20))
    for hwnd in 2, 3:
        desk.open(hwnd, Busy("endless", ENDLESS, seconds=4000)).money = 5000
    desk.in_front = 3
    runner = _runner(all_windows=True, vote_steps=_steps(), from_screen=True)
    runner.refresh(), runner.toggle()
    placed, pressed = [], []
    while desk.clock.now < 1330:
        runner.turn()
        if night.screen == "match" and night.runs > len(placed) and night.units:
            placed.append(desk.clock.now - night.since)
        if night.screen == "end" and night.runs > len(pressed) and night.yes:
            pressed.append(desk.clock.now - night.since)
        desk.clock.sleep(runner.pause())
    assert len(pressed) >= night.runs - 1 and max(pressed) < 3, pressed
    assert night.runs >= 4 and night.screen != "lobby", (night.runs, placed, runner.said)
    assert len(placed) >= night.runs - 1 and max(placed) < 11, placed
    asked = [when for when, hwnd in shown if hwnd == 1]
    assert min(b - a for a, b in zip(asked, asked[1:])) >= windows.SOON_S


class Slow(Game):
    """It runs at 1x until somebody clicks on that."""

    def __init__(self, *what, **how):
        super().__init__(*what, **how)
        self.image = _shot("match_night_1x")

    def on_click(self, x, y):
        super().on_click(x, y)
        if _speed_clicks(self) == 1:
            self.image = _shot("match_night_15x")
            self.cache.clear()


@pytest.mark.skipif(sys.platform != "win32", reason="only there the pictures can come from the screen")
def test_plays_with_a_small_window_that_is_always_on_top_of_the_game(desk, monkeypatch):
    """Somebody had won 23 nights in a row when one came to lie over the game, with "Stop white flashes" on. From then on it was only seen every three
    seconds. The click on 1.5x, which wants to see the game once more, never came, and all the rest waited for that: ten nights in a row were
    lost without a unit."""
    from looter import windows
    grab = desk.grab
    monkeypatch.setattr(windows, "time", desk.clock)
    monkeypatch.setattr(windows, "front", lambda: desk.in_front)
    monkeypatch.setattr(windows, "_asked", {})
    monkeypatch.setattr(windows, "_rest", {})
    monkeypatch.setattr(windows, "_in_front", lambda hwnd, x, y: 99 if x > 1000 and y < 200 else None)
    monkeypatch.setattr(windows, "_of_this_app", lambda hwnd: None)
    monkeypatch.setattr(windows, "_where", lambda hwnd: (1000, 0, 1280, 200))
    monkeypatch.setattr(windows, "_copy", lambda w, h, at: grab(desk.games[1].win))
    monkeypatch.setattr(windows, "_ask", lambda hwnd, w, h: grab(desk.games[hwnd].win))
    desk.grab = lambda win: windows._on_the_screen(win.hwnd, 0, 0, *win.size, windows.SOON_S if win.soon else windows.ASK_S)
    desk.under = windows.under
    desk.in_front = 1
    game, runner, wrong = _watched(desk, Slow("night", NIGHT[:1], seconds=60), vote_steps=_steps(), from_screen=True)
    _go_on(desk, runner, 3)
    assert _speed_clicks(game) == 1, runner.said
    _go_on(desk, runner, 9)
    assert len(game.units) == 3 and not wrong, (game.units, runner.said)


def test_a_window_that_is_always_on_top_of_it(desk, monkeypatch):
    """Then coming to the front is no help, and the others must not wait for it all the time."""
    (covered, busy, _), runner = _overlapping(desk, monkeypatch)
    grab = desk.grab
    desk.grab = lambda win: None if win.hwnd == 1 else grab(win)
    desk.under = lambda hwnd: hwnd == 1 or desk.in_front != hwnd
    _go_on(desk, runner, 80)
    assert len(busy.units) >= 4
    assert [text for _, text in runner.said if "can't see this window" in text]


def test_the_lobby_is_no_problem_when_you_went_there(desk):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    _play(desk, runner, 10)
    runner.toggle()
    game.image = _shot("lobby_1")
    _play(desk, runner, 5)
    runner.toggle()
    _play(desk, runner, 30)
    assert wrong == []


@pytest.mark.parametrize("before, after", [(["lobby_1"], ["loading_waiting", "lobby_1"]), (["loading_waiting"], ["lobby_1"])],
                         ids=["the lobby looks like nothing for a moment", "on the way there"])
def test_no_report_when_you_stopped_it_and_left(desk, before, after):
    """It was sent as soon as you pressed Start again in the lobby."""
    game, runner, wrong = _watched(desk, Idle("match_night_15x"), elevator=True)
    _play(desk, runner, 10)
    runner.toggle()
    for shot in before:
        game.image = _shot(shot)
        _play(desk, runner, 5)
    runner.toggle()
    for shot in after:
        game.image = _shot(shot)
        _play(desk, runner, 5)
    assert wrong == [] and runner.bots[1].state() == "Looking around"
    for shot in "match_night_15x", "lobby_1":            # after the next match it is a problem again
        game.image = _shot(shot)
        _play(desk, runner, 5)
    assert wrong == [("back in the lobby after a match", "Account 1", "")]


def test_a_break_in_the_middle_of_a_match_hides_nothing(desk):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    _play(desk, runner, 10)
    runner.toggle(), _play(desk, runner, 5), runner.toggle()
    _play(desk, runner, 5)
    game.image = _shot("lobby_1")
    _play(desk, runner, 5)
    assert wrong == [("back in the lobby after a match", "Account 1", "")]


def test_a_trouble_that_comes_back_is_told_once_for_each_match(desk):
    """One visit to the lobby was reported again every hour, because the lobby looked like something else now and then."""
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    for matches in 1, 2:
        for shot in "match_night_15x", "lobby_1", "loading_waiting", "lobby_1", "loading_waiting", "lobby_1":
            game.image = _shot(shot)
            _play(desk, runner, 5)
        assert wrong == [("back in the lobby after a match", "Account 1", "")] * matches


def test_a_trouble_before_the_first_match_is_told_once(desk):
    game, runner, wrong = _watched(desk, Idle("loading_waiting"))
    for shot, wait in ("loading_waiting", B.STUCK_S + 5), ("lobby_1", 5), ("loading_waiting", B.STUCK_S + 5):
        game.image = _shot(shot)
        _play(desk, runner, wait)
    assert runner.bots[1].trouble and wrong == [("stuck on a screen it doesn't know", "Account 1", "")]


@pytest.mark.parametrize("shot, what", [("loading_waiting", "stuck on a screen it doesn't know"),
                                        ("choose_1", "picking the night doesn't work")])
def test_a_screen_that_stays_is_a_problem(desk, shot, what):
    _, runner, wrong = _watched(desk, Idle(shot), vote_steps=_steps())
    _play(desk, runner, B.STUCK_S - 20)
    assert wrong == []
    _play(desk, runner, 60)
    assert wrong == [(what, "Account 1", "")]
    assert sum("nothing it knows in this window" in text for _, text in runner.said) == (shot == "loading_waiting")


def test_an_end_screen_it_cannot_read_is_a_problem(desk, monkeypatch):
    monkeypatch.setattr(Game, "END", {"shown": ()})
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 80)
    assert game.runs == 2 and wrong == [("an end screen it doesn't know", "Account 1", "")]


@pytest.mark.parametrize("part", ["observe", "problem", "wants_hands", "cannot_wait"])
def test_a_mistake_in_one_account_does_not_stop_the_others(desk, monkeypatch, part):
    """It used to end the round for all of them, for as long as it came back."""
    real = getattr(B.Bot, part)

    def broken(self, *args):
        if self.win.hwnd == 1:
            raise ZeroDivisionError("nobody thought of this")
        return real(self, *args)
    monkeypatch.setattr(B.Bot, part, broken)
    monkeypatch.setattr(B, "HURRY_S", 0.3)               # so it asks for the others at every unit, and not only if that takes long
    games, runner = _rich(desk, windows=2, CAP=9)
    wrong = []
    runner.wrong = lambda what, bot=None, more="": wrong.append((bot.name, "in broken" in more))
    _go_on(desk, runner, 50)
    assert sum(u[3] for u in games[1].units) > 12
    assert set(wrong) == {("Account 1", True)}
    assert [who for who, text in runner.said if "ZeroDivisionError" in text] == ["Account 1"]          # said once, not every time


def test_goes_on_when_it_stumbles_over_its_notes(desk, monkeypatch):
    """It did nothing any more for the rest of the match, and the window still said that it plays."""
    real = B.Bot._next_in_match

    def stumbles(self, now):
        return real(self, now) if self.match is not first else 1 // 0
    (game,), runner = _rich(desk, windows=1, CAP=9)
    _go_on(desk, runner, 5)
    first = runner.bots[1].match
    monkeypatch.setattr(B.Bot, "_next_in_match", stumbles)
    _go_on(desk, runner, 60)
    assert len(game.units) > 5 and sum("begins anew" in text for _, text in runner.said) == 1


def test_only_begins_anew_for_a_mistake_that_comes_again_and_again(desk):
    """That has its price: it doesn't know its units any more. So not for a mistake now and then, for one while it is stopped, or for
    one that has nothing to do with the match."""
    _, runner = _rich(desk, windows=1, CAP=9)
    _go_on(desk, runner, 5)
    b, oops = runner.bots[1], ValueError("oops")
    match = b.match
    for _ in range(3 * R.MISTAKES):
        runner.failed("name", oops, b)
    for _ in range(3 * R.MISTAKES):
        desk.clock.sleep(R.SAME_S + 1)
        runner.failed("look", oops, b)
    runner.toggle()
    for _ in range(3 * R.MISTAKES):
        runner.failed("look", oops, b)
    assert match is not None and b.match is match and not [text for _, text in runner.said if "begins anew" in text]
    runner.toggle()
    for _ in range(R.MISTAKES):
        runner.failed("look", oops, b)
    assert b.match is None and b.forgot and sum("begins anew" in text for _, text in runner.said) == 1


def test_does_not_begin_anew_all_the_time(desk, monkeypatch):
    monkeypatch.setattr(B.Bot, "_next_in_match", lambda self, now: 1 // 0)
    _, runner = _rich(desk, windows=1)
    _go_on(desk, runner, 200)
    assert sum("begins anew" in text for _, text in runner.said) == 1


def test_what_fails_in_a_window_that_does_not_play_is_reported_without_it(desk):
    """After Stop, or with the account switched off, another game can be in that window. That is nobody's business."""
    _, runner, told = _watched(desk, Idle("match_night_15x"))
    b, fails = runner.bots[1], lambda: runner.failed("look", ValueError("oops"), b)
    runner.wrong = lambda what, bot=None, more="": told.append((what, bot, "oops" in more))
    fails()
    runner.chosen.discard(1), fails()
    runner.chosen.add(1), runner.toggle(), fails()
    assert told == [("look failed: ValueError", bot, True) for bot in (b, None, None)]
    assert ("Account 1", "look failed: ValueError: oops") in runner.said


@pytest.mark.parametrize("ex", [
    MemoryError("Unable to allocate 5.93 MiB for an array with shape (1080, 1920, 3) and data type uint8"), RuntimeError("can't start new thread"),
    cv2.error("OpenCV(5.1.0) alloc.cpp:73: error: (-4:Insufficient memory) Failed to allocate 8294400 bytes in function 'OutOfMemoryError'"),
    cv2.error("bad allocation"), cv2.error("std::bad_alloc")], ids=["numpy", "a thread", "OpenCV", "C++ on Windows", "C++ elsewhere"])
def test_says_so_when_the_computer_is_out_of_memory(desk, ex):
    """Four testers had such lines in their logs, and nobody could tell from them what to do."""
    _, runner, told = _watched(desk, Idle("match_night_15x"))
    runner.wrong, desk.memory = (lambda what, bot=None, more="": told.append(what)), lambda: (16.0, 0.4)
    runner.failed("look", ex, runner.bots[1])
    assert runner.said[-1] == ("Account 1", "this computer is out of memory, so a look failed. Close what you don't need")
    assert told == [f"look failed: {type(ex).__name__}"]


def test_says_so_when_it_is_the_page_file_that_is_too_small(desk):
    """A tester had 3 of 16 GB free, and there was no memory for one more picture: Windows gives out no more than fits into both."""
    _, runner, _ = _watched(desk, Idle("match_night_15x"))
    runner.wrong = lambda *a, **k: None
    for free, says in ((3.0, "Windows' page file is too small"), (None, "Close what you don't need"), (0.4, "Close what you don't need")):
        desk.memory = lambda: (16.0, free)
        runner.failures.clear(), runner.failed("look", MemoryError(), runner.bots[1])
        assert says in runner.said[-1][1] and "out of memory, so a look failed" in runner.said[-1][1]


def test_a_report_that_cannot_be_written_does_not_stop_the_others(desk, monkeypatch):
    """It asks the window what it knows about its match, and that can be the very thing that is wrong."""
    monkeypatch.setattr(B.Bot, "wants_hands", lambda self, now, real=B.Bot.wants_hands: 1 // (self.win.hwnd - 1) and real(self, now))
    games, runner = _rich(desk, windows=2, CAP=9)

    def wrong(what, bot=None, more=""):
        raise KeyError("side 3")
    runner.wrong = wrong
    _go_on(desk, runner, 50)
    assert sum(u[3] for u in games[1].units) > 12
    assert sum("KeyError" in text for _, text in runner.said) == 1


def test_an_account_keeps_its_settings_when_they_cannot_be_saved(desk, monkeypatch):
    """With a full disk it had its name, but went by the settings of the others and wasn't switched on."""
    def full(cfg):
        raise OSError(28, "No space left on device")
    own = {"plays": True, "own": True, "slots": ["6"]}
    desk.open(1, Idle("match_night_15x")), desk.open(2, Idle("match_night_15x"))
    runner = _runner(accounts={"Kiki_77": own})
    runner.refresh()
    runner.own(1, True)                                  # something to save as soon as the name is known
    monkeypatch.setattr(config, "save", full)
    desk.sign_in(1, "Kiki_77")
    runner.names.forget(1)
    runner.bots[1].own["speed"] = False
    runner.refresh()
    assert runner.bots[1].name == "Kiki_77" and 1 in runner.chosen and runner.bots[1].cfg["slots"] == ["6"]
    assert ("", "couldn't save the settings: No space left on device") in runner.said


def test_an_account_whose_name_cannot_be_read_does_not_stop_the_others(desk, monkeypatch):
    log_of = desk.log_of
    monkeypatch.setattr(desk, "log_of", lambda win: 1 // (win.hwnd - 1) and log_of(win))
    desk.sign_in(2, "Kiki_77", "a1b2")
    desk.open(1, Idle("match_night_15x")), desk.open(2, Idle("match_night_15x"))
    runner = _runner()
    runner.refresh()
    assert runner.bots[2].name == "Kiki_77"


def test_an_end_screen_that_does_not_react_and_then_has_no_picture(desk):
    games, runner = _rich(desk, windows=2, CAP=9)
    grab, games[0].DEAF, games[0].END_S = desk.grab, 99, 1000
    games[0].go("end")
    desk.grab = lambda win: None if win.hwnd == 1 and len(_clicks(games[0])) >= 3 else grab(win)
    _go_on(desk, runner, 40)
    assert sum(u[3] for u in games[1].units) > 15 and not [text for _, text in runner.said if "failed" in text]


@pytest.mark.parametrize("part, what", [("observe", "look failed: ZeroDivisionError"), ("_speed_up", "step failed: ZeroDivisionError")])
def test_a_mistake_in_the_app_is_a_problem(desk, monkeypatch, part, what):
    def broken(self, *args):
        raise ZeroDivisionError("nobody thought of this")
    _, runner, wrong = _watched(desk, Idle("match_night_1x"))
    _play(desk, runner, 2)
    monkeypatch.setattr(B.Bot, part, broken)
    if part == "_speed_up":
        runner.bots[1].speed_at = 0
    _play(desk, runner, 8)
    assert wrong and wrong[0][:2] == (what, "Account 1") and "in broken" in wrong[0][2]


def test_a_report_says_that_it_was_too_late(desk):
    """Three nights of a tester ended in the lobby after one click on YES, and nothing told how late that was, or why."""
    game, runner, _ = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _until(desk, runner, lambda: game.since and desk.clock.now > game.since + 20)
    desk.clock.sleep(20)                                     # the computer stands still
    _until(desk, runner, lambda: game.screen == "end")
    runner.bots[1].observe()
    desk.clock.sleep(6)
    _until(desk, runner, lambda: game.yes)
    story = runner.bots[1].story()[0]
    assert "the longest time between two was 20 s" in story and "YES: 1 clicks, the first after 6 s, the last look at it: " in story


def test_a_report_says_how_long_looking_takes(desk, monkeypatch):
    """On a slow computer everything comes late, and the reports didn't tell who has one."""
    _, runner, _ = _watched(desk, Idle("match_night_15x"))
    observe = B.Bot.observe
    monkeypatch.setattr(B.Bot, "observe", lambda self: desk.clock.sleep(0.7) or observe(self))
    _play(desk, runner, 10)
    assert "a look takes 0.70 s" in runner.bots[1].story()[0]


def test_a_report_says_how_much_of_that_the_picture_takes(desk, monkeypatch):
    """On a weak computer a look can take a second, and what makes it slow there can't be seen from here."""
    _, runner, _ = _watched(desk, Idle("match_night_15x"))
    grab = desk.grab
    monkeypatch.setattr(desk, "grab", lambda win: desk.clock.sleep(0.3) or grab(win))
    _play(desk, runner, 10)
    assert "a look takes 0.30 s, 0.30 of that for the picture, the longest" in runner.bots[1].story()[0]


@pytest.mark.parametrize("shot, most", [("lobby_1", 9), ("loading_waiting", 13), ("end_lost_1", 16)])
def test_takes_your_window_away_less_and_less_often_for_nothing(desk, shot, most):
    """You type in your own window. The game under it gives no picture there, and has nothing for the app to do. For an account that stood
    in the lobby it came to the front every five seconds, for hours."""
    desk.open(1, Idle(shot))
    grab, desk.in_front = desk.grab, 77
    desk.grab = lambda win: grab(win) if desk.in_front == win.hwnd else None
    desk.under = lambda hwnd: desk.in_front != hwnd
    runner, taken = _runner(all_windows=True, vote_steps=_steps(), from_screen=True), []
    runner.refresh(), runner.toggle()
    while desk.clock.now < 1300:
        runner.turn()
        if desk.in_front == 1:
            desk.in_front = 77
            taken.append(desk.clock.now)
        desk.clock.sleep(runner.pause())
    assert 2 <= len(taken) <= most and taken[-1] - taken[-2] > 45, taken
    assert len([text for _, text in runner.said if "can't see this window" in text]) == 1, runner.said


def test_opens_a_minimized_window_only_once(desk):
    """After that it can take some seconds until it gives a picture. It was opened again at every look, with a line in the log each time."""
    game = desk.open(1, Idle("lobby_1"))
    grab, focus, back = desk.grab, desk.focus, []

    def comes(hwnd):
        if game.win.hidden:
            game.win.hidden = back.append(desk.clock.now)
        return focus(hwnd)
    desk.focus, desk.grab = comes, lambda win: grab(win) if back and desk.clock.now - back[0] > 5 else None
    game.win.hidden = True
    runner = _runner(all_windows=True, vote_steps=_steps())
    runner.refresh(), runner.toggle()
    _go_on(desk, runner, 20)
    assert [text for _, text in runner.said if "minimized" in text] == ["opened the minimized window again"]
    assert runner.bots[1].screen == "lobby"


def test_a_report_says_what_it_did_last(desk):
    """An account that is back in the lobby although it pressed Play Again: the picture and the log don't tell what came in between."""
    game, runner, _ = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _until(desk, runner, lambda: runner.bots[1].screen == "votes", 200)
    line = next(line for line in runner.bots[1].story()[0].split("\n") if line.startswith("the last things: "))
    did = [one.split(" s ", 1) for one in line[17:].split(" | ")]
    ago = [float(when) for when, _ in did]
    assert ago == sorted(ago, reverse=True) and 0 <= ago[-1] < 2 and len(did) <= B.THINGS
    end = [what for _, what in did].index("end")
    x, y = Game.VOTES[1]
    assert [what for _, what in did][end:] == ["end", "click 0.42 0.84", "loading", "choose", "click 0.52 0.38", "loading",
                                              f"click {x / 1280:.2f} {y / 720:.2f}", "votes"], did       # its second page has no title
    assert {"1", "E"} & {what for _, what in did[:end]} or end == 0
    game.go("match")
    _play(desk, runner, 25)
    line = next(line for line in runner.bots[1].story()[0].split("\n") if line.startswith("the last things: "))
    assert " s 1 | " in line and " s click " in line


@pytest.mark.parametrize("names, says", [
    ([""], []), (["", ""], ["2 Roblox windows are open"]), (["Blockfan", "Towerfan"], ["2 Roblox windows are open"]),
    (["Blockfan", "Towerfan", "Blockfan"], ["3 Roblox windows are open, 2 of them with this account"])])
def test_a_report_says_whether_an_account_is_open_twice(desk, names, says):
    """The game throws out the one that was there first. From the report of somebody whom that happened to again and again nobody could
    tell whether it was another window of the same computer. It never says a name."""
    for hwnd, name in enumerate(names, 1):
        desk.open(hwnd, Idle("lobby_1"))
        if name:
            desk.sign_in(hwnd, name)
    runner = _runner(all_windows=True, vote_steps=_steps())
    runner.refresh()
    assert [line for line in runner.bots[1].story()[0].split("\n") if "Roblox window" in line] == says


@pytest.mark.parametrize("why, does", [
    ("while you used the mouse", lambda desk: vars(desk).update(at=(round(desk.clock.now * 997) % 900, 300))),
    ("while another window was in front", lambda desk: vars(desk).update(covered=lambda hwnd, x, y: True))])
def test_the_log_says_how_much_of_a_match_was_lost(desk, why, does):
    """Many a slow match is one in which it could hardly do anything."""
    (game,), runner = _rich(desk, windows=1, CAP=9)
    _go_on(desk, runner, 20)
    end = desk.clock.now + 60
    _go_on(desk, runner, 60, until=lambda: does(desk) or desk.clock.now >= end)
    desk.covered = lambda hwnd, x, y: False
    _go_on(desk, runner, 20)
    lost = runner.bots[1].match.waited
    assert set(lost) == {why} and 45 < lost[why] < 75     # nobody is out here, so the first unit has to wait for 30 s
    assert f"{lost[why]:.0f} s lost {why}" in runner.bots[1].story()[0]
    game.go("end")
    _go_on(desk, runner, 10, until=lambda: game.yes)
    assert [text for _, text in runner.said if "playing again" in text and f" s lost {why}" in text]
