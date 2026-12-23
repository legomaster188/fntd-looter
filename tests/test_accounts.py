"""Several accounts at once: which windows play, and a whole evening of three of them through the real runner.
Every window is a small game drawn with pieces of real screenshots, stacked on top of each other like on a full desk.
Nothing here touches a real window, mouse or keyboard."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import bot as B  # noqa: E402
from looter import config, inputs  # noqa: E402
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
    def __init__(self, hwnd):
        self.hwnd, self.hidden = hwnd, False

    def client_rect(self):
        return 0, 0, 1280, 720

    def minimized(self):
        return self.hidden


class Desk:
    """The operating system: which windows are open, which one is in front, and the mouse."""

    def __init__(self, clock):
        self.clock, self.games, self.in_front, self.at = clock, {}, None, (5, 5)
        self.switches, self.lock, self.logs = [], [], {}

    def open(self, hwnd, game):
        game.win, game.clock = Win(hwnd), self.clock
        self.games[hwnd] = game
        return game

    # ---- what looter.system offers
    def roblox_windows(self):
        return [g.win for g in self.games.values()]

    def several_windows(self, on):
        self.lock.append(on)
        return on

    def log_of(self, win):
        return self.logs.get(win.hwnd)

    def sign_in(self, hwnd, name):
        """What Roblox writes into its log when an account joins a game."""
        self.logs[hwnd] = self.folder / f"{hwnd}.log"
        self.logs[hwnd].write_text(f'joinScriptUrl x?ticket={{"UserId"%3a1%2c"UserName"%3a"{name}"%2c"DisplayName"%3a"D"}}')

    def grab(self, win):
        return None if win.hidden else self.games[win.hwnd].picture()

    def focus(self, hwnd):
        if self.in_front != hwnd:
            self.switches.append((self.clock.now, hwnd))
        self.in_front = hwnd
        self.clock.sleep(0.15)
        return True

    def front(self):
        return self.in_front

    def cursor(self):
        return self.at

    def move(self, x, y):
        self.at = (x, y)
        self.games[self.in_front].cursor = (x, y)

    def button(self, down):
        if down:
            self.games[self.in_front].on_click(*self.at)

    def key(self, name, down):
        assert name in "123456EQ"
        if down:
            self.games[self.in_front].on_key(name)


def _shot(name):
    return cv2.imread(str(next(ROOT.glob(f"tests/*/{name}.*"))))


class Idle:
    """A window that shows one screen all the time and writes down what is done to it."""

    def __init__(self, name):
        self.image, self.events, self.cursor = _shot(name), [], None

    def picture(self):
        return self.image

    def on_click(self, x, y):
        self.events.append(("click", x, y))

    def on_key(self, k):
        self.events.append(("key", k))


class Game(Idle):
    """A night or an Endless run: units to place, upgrade and sell, waves that go by, the end screen, the vote."""
    PRICES = {"1": 600, "2": 1000}
    CAP = 3
    CARD, SELL = _shot("match_17609d4")[174:216, 850:930], (61, 31)      # a real unit card, and where Sell is on it
    COUNTER = (slice(72, 100), slice(500, 780))                          # where the wave stands on the screen
    # the vote needs two clicks: a night, then Play
    VOTES = [(595, 197), (640, 500)]

    def __init__(self, mode, waves, seconds):
        super().__init__({"endless": "match_e10b9e", "night": "match_night_15x"}[mode])
        self.mode, self.seconds, self.cache = mode, seconds, {}
        self.waves = [(w, _shot(w)[self.COUNTER]) for w in waves]
        self.runs, self.units, self.sold, self.best = 0, [], 0, 0
        self.screen, self.since = "match", None
        self.new_match()

    def new_match(self):
        self.runs += 1
        self.wave, self.units, self.card, self.holding, self.money, self.voted = 0, [], None, None, 900, 0
        self.fallen = None

    # ---- time
    def go(self, screen):
        self.screen, self.since = screen, self.clock.now
        if screen == "match":
            self.new_match()

    def tick(self):
        now = self.clock.now
        if self.since is None:
            self.since = now
        gone = now - self.since
        if self.screen == "match":
            self.money += 150 * (now - getattr(self, "paid", now))
            self.paid = now
            self.wave = min(int(gone / self.seconds), len(self.waves) - 1)
            if self.mode == "endless":                      # goes on for as long as there are units
                over = self.wave == len(self.waves) - 1 and not self.units
                self.fallen = (self.fallen or now) if over else None
                if self.fallen and now - self.fallen > 20:
                    self.go("end")
            elif gone > self.seconds * len(self.waves):
                self.go("end")
        else:
            after = {"teleport": (4, "loading"), "loading": (6, "choose"), "votes": (8, "match")}.get(self.screen)
            if after and gone > after[0]:
                self.go(after[1])

    # ---- what it looks like
    def picture(self):
        self.tick()
        if self.screen != "match":
            return self.shot({"end": "end_lost_1", "teleport": "match_teleport_hud", "loading": "loading_waiting",
                              "choose": "choose_1", "votes": "votes_endless"}[self.screen])
        key = (self.wave, tuple(self.units and [tuple(u[:2]) for u in self.units]), self.card and tuple(self.card[:2]),
               self.holding and (self.holding, self.cursor, self.fits(*self.cursor)))
        if key not in self.cache:
            img = self.image.copy()
            img[self.COUNTER] = self.waves[self.wave][1]
            for x, y, *_ in self.units:
                cv2.rectangle(img, (x - 14, y - 22), (x + 14, y + 22), (60, 90, 130), -1)
            if self.card:
                x, y = self.corner()
                img[y:y + 42, x:x + 80] = self.CARD
            if self.holding:
                x, y = self.cursor
                spot = img[max(0, y - 60):y + 60, max(0, x - 60):x + 60, 1 if self.fits(x, y) else 2]
                spot[:] = np.minimum(spot.astype(int) + 60, 255)
            self.cache[key] = img
        img = self.cache[key]
        img[0, :3] = np.frombuffer(int(self.money).to_bytes(9, "little"), np.uint8).reshape(3, 3)
        return img

    def shot(self, name):
        if name not in self.cache:
            self.cache[name] = _shot(name)
        return self.cache[name]

    def corner(self):
        return min(1200, max(0, self.card[0] - 40)), max(0, self.card[1] - 72)

    def fits(self, x, y):
        return y > 215 and all(abs(x - u[0]) > 34 or abs(y - u[1]) > 50 for u in self.units)

    # ---- what the player does
    def on_click(self, x, y):
        super().on_click(x, y)
        if self.screen == "end":
            if abs(x - 544) < 70 and abs(y - 605) < 18:
                self.go("teleport")
        elif self.screen == "choose":
            if (x, y) == self.VOTES[self.voted]:
                self.voted += 1
                if self.voted == len(self.VOTES):
                    self.go("votes")
        elif self.screen == "match":
            self.on_map(x, y)

    def on_map(self, x, y):
        if self.holding:
            price = self.PRICES[self.holding]
            if self.fits(x, y) and self.money >= price and sum(u[2] == self.holding for u in self.units) < self.CAP:
                self.money -= price
                self.units.append([x, y, self.holding, 1, price])
                self.holding = None
            return
        if self.card:
            cx, cy = self.corner()
            if abs(x - cx - self.SELL[0]) <= 10 and abs(y - cy - self.SELL[1]) <= 3:
                self.units.remove(self.card)
                self.card, self.sold = None, self.sold + 1
                return
        self.card = next((u for u in self.units if abs(x - u[0]) <= 16 and abs(y - u[1]) <= 24), None)

    def on_key(self, k):
        super().on_key(k)
        if self.screen != "match":
            return
        if k in self.PRICES:
            self.holding, self.card = k, None
        elif k == "Q":
            self.holding = self.card = None
        elif k == "E" and self.card and self.card[3] < 4 and self.money >= self.card[4] * 1.3:
            self.card[4] = int(self.card[4] * 1.3)
            self.card[3] += 1
            self.money -= self.card[4]


@pytest.fixture
def desk(monkeypatch, once, tmp_path):
    clock = Clock()
    desk = Desk(clock)
    desk.folder = tmp_path
    for module in (B, R, inputs):
        monkeypatch.setattr(module, "system", desk)
        monkeypatch.setattr(module, "time", clock)
    once(B, "classify"), once(B, "sell_button"), once(B.WaveReader, "read")
    monkeypatch.setattr(B.MoneyReader, "read", lambda self, img: int.from_bytes(img[0, :3].tobytes(), "little"))
    monkeypatch.setattr(config, "save", lambda cfg: None)
    return desk


def _runner(**settings):
    said = []
    runner = R.Runner({**config.DEFAULTS, "vote_steps": [], "maps": [], "accounts": {}, "slots": ["1", "2"], **settings},
                      lambda who, text: said.append((who, text)))
    runner.said = said
    return runner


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


def test_recorded_clicks_belong_to_the_account_if_it_has_its_own_settings(desk):
    for hwnd, name in ((11, "Kiki_77"), (12, "Momo88")):
        desk.open(hwnd, Idle("choose_1")), desk.sign_in(hwnd, name)
    runner = _runner()
    runner.refresh(), runner.own(11, True)
    for b in runner.bots.values():
        b.observe()
    desk.at = (640, 360)
    desk.in_front = 11
    runner.mark()
    assert runner.bots[11].cfg["vote_steps"] == [[0.5, 0.5]] and runner.bots[12].cfg["vote_steps"] == []
    desk.in_front = 12
    runner.mark(), runner.mark()
    assert len(runner.cfg["vote_steps"]) == 2 and len(runner.bots[11].cfg["vote_steps"]) == 1
    desk.in_front = 11
    runner.clear()
    assert runner.bots[11].cfg["vote_steps"] == [] and len(runner.cfg["vote_steps"]) == 2


def test_each_account_plays_with_its_own_settings(desk):
    games = [desk.open(hwnd, Game("night", ["match_night_15x"] * 4, 20)) for hwnd in (11, 12)]
    desk.sign_in(11, "Kiki_77"), desk.sign_in(12, "Momo88")
    runner = _runner(all_windows=True)
    runner.refresh(), runner.own(11, True)
    runner.bots[11].own["slots"] = ["2"]
    runner.bots[11].own["upgrade"] = False
    runner.cfg["slots"], runner.running = ["1"], True
    until = desk.clock.now + 60
    while desk.clock.now < until:
        runner.turn()
        desk.clock.sleep(0.15)
    pressed = [{k for what, k, *_ in g.events if what == "key"} for g in games]
    assert "2" in pressed[0] and not pressed[0] & {"1", "E"}
    assert "1" in pressed[1] and "E" in pressed[1] and "2" not in pressed[1]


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


# ---------------------------------------------------------------- an evening with three accounts

ENDLESS = [f"match_{n}" for n in ("2f70978", "df0bd0", "23f0704", "2770a74", "35208b0")]     # 115, 119, 120, 149, 150
NIGHT = ["match_night_1x", "match_5f0708", "match_night_15x"]                                # 0/15, 3/15, 4/15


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


def test_a_window_with_nothing_to_do_stays_in_the_background(desk):
    """Everything placed and maxed: from then on the mouse is yours, but for a key press every ten minutes."""
    game = desk.open(1, Game("endless", ENDLESS[:3], seconds=60))
    other = desk.open(2, Idle("lobby_1"))
    runner = _runner()
    runner.refresh()
    runner.play(1, True), runner.play(2, True), runner.toggle()
    start = desk.clock.now
    while desk.clock.now - start < 200:
        runner.turn()
        desk.clock.sleep(0.5)
    assert [u[3] for u in game.units] == [4] * 6
    before, desk.switches = len(game.events), []
    start = desk.clock.now
    while desk.clock.now - start < 1900:
        runner.turn()
        desk.clock.sleep(5)
    assert len(desk.switches) <= 8                                                # two windows, half an hour
    assert set(game.events[before:]) == {("key", "Q")} and set(other.events) == {("key", "Q")}


def test_start_says_when_nobody_plays(monkeypatch, tmp_path):
    said = []
    r = R.Runner(dict(config.DEFAULTS), lambda who, text: said.append(text))
    r.toggle()
    assert r.running and "no account is switched on" in said[-1]
    r.toggle()
    r.chosen.add(1)
    r.toggle()
    assert said[-1] == "started"
