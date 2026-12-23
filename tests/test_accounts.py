"""Several accounts at once: which windows play, and a whole evening of three of them through the real runner.
Every window is a small game drawn with pieces of real screenshots, stacked on top of each other like on a full desk.
Nothing here touches a real window, mouse or keyboard."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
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
        self.switches, self.lock, self.logs, self.pressed = [], [], {}, False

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

    def log_of(self, win):
        return self.logs.get(win.hwnd)

    def sign_in(self, hwnd, name):
        """What Roblox writes into its log when an account joins a game."""
        self.logs[hwnd] = self.folder / f"{hwnd}.log"
        self.logs[hwnd].write_text(f'joinScriptUrl x?ticket={{"UserId"%3a1%2c"UserName"%3a"{name}"%2c"DisplayName"%3a"D"}}')

    def grab(self, win):
        return None if win.hidden else self.games[win.hwnd].fitted()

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
        self.at, game = (x, y), self.games[self.in_front]
        game.cursor = game.inside(x, y)

    def button(self, down):
        if down:
            self.pressed, game = True, self.games[self.in_front]
            game.on_click(*game.inside(*self.at))

    def clicked(self):
        pressed, self.pressed = self.pressed, False
        return pressed

    def you_click(self, runner, hwnd, x, y):
        """The person clicks somewhere themself."""
        w, h = self.games[hwnd].SIZE if hwnd in self.games else (1280, 720)
        self.in_front, self.at, self.pressed = hwnd, (round(x * w / 1280), round(y * h / 720)), True
        runner.watch()
        if hwnd in self.games:                              # Roblox answers when the button goes up again
            self.games[hwnd].on_click(x, y)

    def key(self, name, down):
        assert name in "123456EQ"
        if down:
            self.games[self.in_front].on_key(name)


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
    AT_LIMIT = "green"          # the preview of a unit too many: "green", "red" or "none"
    TOO_DEAR = "green"          # and of one you can't pay for
    PAYS = 150                  # money every second
    CARD, SELL = _shot("match_17609d4")[174:216, 850:930], (61, 31)      # a real unit card, and where Sell is on it
    COUNTER = (slice(72, 100), slice(500, 780))                          # where the wave stands on the screen
    # the vote needs two clicks on two pages: a night, then Play
    VOTES = [(595, 197), (640, 500)]
    PAGE_S = 0                  # how long the second page takes to come up
    WON = False                 # how its nights end
    END = {}                    # what else is special about its end screen

    def __init__(self, mode, waves, seconds):
        super().__init__({"endless": "match_e10b9e", "night": "match_night_15x"}[mode])
        self.mode, self.seconds, self.cache = mode, seconds, {}
        self.waves = [(w, _shot(w)[self.COUNTER]) for w in waves]
        self.runs, self.units, self.sold, self.best, self.missed = 0, [], 0, 0, 0
        self.screen, self.since = "match", None
        self.new_match()

    def new_match(self):
        self.runs += 1
        self.wave, self.units, self.card, self.holding, self.money, self.voted = 0, [], None, None, 900, 0
        self.fallen, self.page_at = None, 0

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
            return self.shot({"end": "end_lost_1", "teleport": "match_teleport_hud", "loading": "loading_waiting",
                              "choose": "choose_1", "votes": "votes_endless"}[self.screen])
        ok = self.holding and self.fits(*self.cursor) and "red" not in (
            self.full(self.holding) and self.AT_LIMIT, self.dear(self.holding) and self.TOO_DEAR)
        key = (self.wave, tuple(self.units and [tuple(u[:2]) for u in self.units]), self.card and tuple(self.card[:2]),
               self.holding and (self.holding, self.cursor, ok))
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
                spot = img[max(0, y - 60):y + 60, max(0, x - 60):x + 60, 1 if ok else 2]
                spot[:] = np.minimum(spot.astype(int) + 60, 255)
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
            own = lambda w, h: shapes.end(w, h, won=self.WON, **self.END)  # noqa: E731
        elif self.screen == "choose" and self.voted or not own:
            own = lambda w, h: shapes.match(img, w, h, self.COUNTER)  # noqa: E731
        if ("fitted", id(img)) not in self.cache:
            self.cache["fitted", id(img)] = own(*self.SIZE)
        out = self.cache["fitted", id(img)]
        out[0, :3] = img[0, :3]
        return out

    def corner(self):
        return min(1200, max(0, self.card[0] - 40)), max(0, self.card[1] - 72)

    def fits(self, x, y):
        return y > 215 and all(abs(x - u[0]) > 34 or abs(y - u[1]) > 50 for u in self.units)

    def full(self, slot):
        return sum(u[2] == slot for u in self.units) >= self.CAP

    def dear(self, slot):
        return self.money < self.PRICES[slot]

    # ---- what the player does
    def on_click(self, x, y):
        super().on_click(x, y)
        if self.screen == "end":
            if abs(x - 544) < 70 and abs(y - 605) < 18:
                self.go("teleport")
            else:
                self.missed += 1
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
            hidden = "none" in (self.full(k) and self.AT_LIMIT, self.dear(k) and self.TOO_DEAR)
            self.holding, self.card = None if hidden else k, None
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
    monkeypatch.setattr(B.MoneyReader, "read", lambda self, img: int.from_bytes(img[0, :3].tobytes(), "little") or None)
    monkeypatch.setattr(config, "save", lambda cfg: None)
    return desk


def _runner(**settings):
    said = []
    runner = R.Runner({**config.DEFAULTS, "vote_steps": [], "maps": [], "accounts": {}, "slots": ["1", "2"], **settings},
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


def test_remembers_the_night_you_pick(desk):
    """Game, night, difficulty: whatever you click until the votes show up."""
    (game,), runner = _picking(desk, 1)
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
    _play(desk, runner, 75)
    assert game.runs == 3                               # the night you picked, and the same once more
    runner.cfg["vote_steps"][1][2] = 600                # you had a coffee in between
    began = desk.clock.now
    runner.bots[1].observe(), runner.bots[1]._vote(runner.hands, began)
    assert desk.clock.now - began < 6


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
    for x, y in [(200, 400), *Game.VOTES]:
        desk.you_click(runner, 11, x, y)
    for x, y in Game.VOTES:
        desk.you_click(runner, 12, x, y)
    _play(desk, runner, 3)
    assert _where(runner.bots[11].cfg) == _steps([(200, 400), *Game.VOTES])
    assert _where(runner.cfg) == _where(runner.bots[12].cfg) == _steps()
    desk.games[11].go("choose"), _play(desk, runner, 1)
    desk.in_front = 11
    runner.clear()
    assert runner.bots[11].cfg["vote_steps"] == [] and _where(runner.cfg) == _steps()


def test_f6_while_picking_says_that_it_is_not_needed(desk):
    _, runner = _picking(desk, 1)
    desk.in_front, desk.at = 1, (640, 360)
    runner.mark()
    assert runner.cfg["vote_steps"] == [] and "remembers" in runner.said[-1][1]


def test_a_slow_computer_gets_longer_breaks(desk, monkeypatch):
    """Looking takes a quarter of the time at most. Time spent on a step counts as a break: that is mostly waiting."""
    desk.open(1, Idle("lobby_1")), desk.open(2, Idle("lobby_1"))
    runner = _runner(all_windows=True)
    runner.refresh(), runner.toggle()
    runner.turn()
    assert runner.pause() == 0.15
    monkeypatch.setattr(B.Bot, "observe", lambda self: desk.clock.sleep(0.2))
    runner.turn()
    assert runner.pause() == pytest.approx(1.2)
    monkeypatch.setattr(B.Bot, "wants_hands", lambda self, now: True)
    monkeypatch.setattr(B.Bot, "act", lambda self, hands, now: desk.clock.sleep(2))
    runner.turn()
    assert runner.pause() == 0.15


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


@pytest.mark.parametrize("preview", ["green", "red", "none"])
def test_upgrades_although_only_two_units_fit(desk, monkeypatch, preview):
    """What the game shows for a unit too many isn't known. Whichever it is: no trying it over and over again."""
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
    if card == "not readable":
        monkeypatch.setattr(B.PriceReader, "read", lambda self, img: {})
    game = desk.open(1, Game("night", NIGHT, seconds=400))
    runner = _runner(slots=["1", "2", "3", "4", "5"])
    runner.refresh(), runner.toggle()
    _play(desk, runner, 150)
    tried = sum(e[0] == "key" and e[1] in "12345" for e in game.events)
    # with the price on the card it only tries what it can pay for, and each of the two cheap ones twice at its limit
    assert len(game.units) >= 5 and tried <= (len(game.units) + 4 if card == "readable" else 60)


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
    r = R.Runner(dict(config.DEFAULTS), lambda who, text: said.append(text))
    r.toggle()
    assert r.running and "no account is switched on" in said[-1]
    r.toggle()
    r.chosen.add(1)
    r.toggle()
    assert said[-1] == "started"


# ---------------------------------------------------------------- what goes wrong

def _watched(desk, game, **settings):
    """A runner that plays it, and the problems it reports."""
    game, runner, wrong = desk.open(1, game), _runner(**settings), []
    runner.wrong = lambda what, bot=None, more="": wrong.append((what, bot.name, more))
    runner.refresh(), runner.toggle()
    return game, runner, wrong


def test_a_night_that_goes_well_is_no_problem(desk):
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 170)
    assert game.runs >= 3 and wrong == []


def test_the_lobby_after_a_match_is_a_problem(desk):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    _play(desk, runner, 10)
    game.image = _shot("lobby_1")
    _play(desk, runner, 60)
    assert wrong == [("back in the lobby after a match", "Account 1", "")]


def test_keeps_how_the_match_looked_last(desk):
    game, runner, _ = _watched(desk, Idle("match_night_15x"))
    _play(desk, runner, 5)
    game.image = _shot("lobby_1")
    _play(desk, runner, 5)
    b = runner.bots[1]
    assert np.array_equal(b.played, _shot("match_night_15x")) and np.array_equal(b.frame, _shot("lobby_1"))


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


def test_the_lobby_is_no_problem_when_you_went_there(desk):
    game, runner, wrong = _watched(desk, Idle("match_night_15x"))
    _play(desk, runner, 10)
    runner.toggle()
    game.image = _shot("lobby_1")
    _play(desk, runner, 5)
    runner.toggle()
    _play(desk, runner, 30)
    assert wrong == []


@pytest.mark.parametrize("shot, what", [("loading_waiting", "stuck on a screen it doesn't know"),
                                        ("choose_1", "picking the night doesn't work")])
def test_a_screen_that_stays_is_a_problem(desk, shot, what):
    _, runner, wrong = _watched(desk, Idle(shot), vote_steps=_steps())
    _play(desk, runner, B.STUCK_S - 20)
    assert wrong == []
    _play(desk, runner, 60)
    assert wrong == [(what, "Account 1", "")]


def test_an_end_screen_it_cannot_read_is_a_problem(desk, monkeypatch):
    monkeypatch.setattr(Game, "END", {"shown": ()})
    game, runner, wrong = _watched(desk, Game("night", NIGHT, seconds=15), vote_steps=_steps())
    _play(desk, runner, 80)
    assert game.runs == 2 and wrong == [("an end screen it doesn't know", "Account 1", "")]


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
