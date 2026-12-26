"""Back from the lobby into an elevator, by all of the macro on a computer: with its runner and its hands, and the lobby of tests/hall.py in a
window. How it finds its way there is in test_lobby.py."""
import math

import pytest

import hall
from looter import config
from test_accounts import ENDLESS, NIGHT, Game, Idle, _runner, desk  # noqa: F401

WAYS = {"W": (0, 1), "D": (1, 0), "S": (0, -1), "A": (-1, 0)}
OLD = "walk into an elevator, it takes over from there"


class Back(Game):
    """Nights or runs of Endless, and where the game sends you when none follows: into the lobby. From there only an elevator takes you back."""
    DEAF = 99                                           # YES never does anything, so that is after every night

    def __init__(self, mode="night", waves=NIGHT, seconds=5, begins="match", **more):
        super().__init__(mode, waves, seconds)
        self.begins, self.more, self.took, self.held, self.did, self.halls, self.spots = begins, more, [], set(), [], [], iter(hall.SPOTS * 9)
        self.hall = hall.Hall()

    def go(self, screen):
        super().go(screen)
        if screen == "lobby":
            self.hall = hall.Hall(*next(self.spots), **self.more)
            self.hall.now = self.moved_at = self.clock.now
            self.halls.append(self.hall)

    def tick(self):
        if self.since is None and self.begins:
            self.go(self.begins)
        if self.screen != "lobby":
            return super().tick()
        self._moves()
        self.hall.advance(self.clock.now - self.hall.now)
        if self.hall.gone:
            self.took.append(self.hall.gone)
            self.go("teleport")

    def picture(self):
        self.tick()
        return self.hall.frame() if self.screen == "lobby" else super().picture()

    def fitted(self):
        img = self.picture()
        return img if self.screen == "lobby" else super().fitted()

    def hold(self, name, down):
        """A key is pressed, or let go of again."""
        if self.screen != "lobby" or name not in (*WAYS, "LEFT", "RIGHT"):
            assert name not in WAYS, "in a match you stay where it has begun"
            return self.on_key(name) if down else None
        self._moves()
        (self.held.add if down else self.held.discard)(name)
        if down:
            self.did.append((round(self.clock.now), name))

    def _moves(self):
        """What the keys did that were held until now."""
        seconds, self.moved_at = self.clock.now - self.moved_at, self.clock.now
        turn, (x, z) = ("RIGHT" in self.held) - ("LEFT" in self.held), (sum(WAYS[name][i] for name in self.held if name in WAYS) for i in (0, 1))
        if turn:
            self.hall.rotate(turn * 120 * max(0, seconds - 0.026))
        if x or z:
            self.hall.go(math.degrees(math.atan2(x, z)), seconds)


@pytest.fixture
def evening(desk):  # noqa: F811
    """evening(game, seconds, until): it is started and plays so long there, or until something is reached."""
    def make(game, seconds, until=lambda game: False, runner=None, **settings):
        if runner is None:
            desk.open(11, game)
            runner = _runner(**{"elevator": True, **settings})
            runner.wrongs, runner.states = [], []
            runner.wrong = lambda what, bot=None, more="": runner.wrongs.append(what)
            runner.refresh()
            runner.toggle()
        end = desk.clock.now + seconds
        while desk.clock.now < end and not until(game):
            runner.turn(), runner.watch()
            runner.states += [state for state in [runner.bots[11].state()] if state not in runner.states[-1:]]
            desk.clock.sleep(0.15)
        assert not [text for _, text in runner.said if "failed: " in text], runner.said
        return runner
    return make


def told(runner, *words):
    return [text for _, text in runner.said if all(word in text for word in words)]


# ---- it goes there
def test_plays_on_after_a_night_that_ended_in_the_lobby(evening):
    game = Back()
    runner = evening(game, 500, lambda game: len(game.took) > 1 and game.screen == "match", night=False, vote_steps=[[x / 1280, y / 720] for x, y in Game.VOTES])
    assert game.took == ["night"] * 2 and game.screen == "match", (game.took, runner.said)
    assert len(told(runner, "back in the lobby: Play Again didn't react")) == 2 and not told(runner, "Walk into"), runner.said
    assert len(told(runner, "goes to the elevator for nights by itself")) == 2
    assert not [event for event in game.events if event[0] == "click" and event[2] < 100]
    there = runner.states[runner.states.index("In the lobby") if "In the lobby" in runner.states else 0:]
    assert [state for state in there if state in ("Looking around", "Going to an elevator", "In the elevator")][:3] == [
        "Looking around", "Going to an elevator", "In the elevator"], runner.states


def test_goes_to_the_one_for_endless_after_that(evening):
    game = Back("endless", ENDLESS[:3], 6)
    runner = evening(game, 12)
    game.go("lobby")                                    # Roblox was away for a moment, say
    evening(game, 200, lambda game: game.took, runner)
    assert game.took == ["endless"] and told(runner, "goes to the elevator for Endless by itself"), (runner.said, game.hall.way)


def test_start_in_the_lobby_is_enough(evening):
    """Also the very first time: then it is a night."""
    game = Back(begins="lobby")
    runner = evening(game, 200, lambda game: game.took)
    assert game.took == ["night"] and told(runner, "in the lobby: "), runner.said


def test_remembers_which_of_them_it_was(evening):
    game = Back("endless", ENDLESS[:3], 6)
    runner = evening(game, 12)
    kept = runner.cfg["played"]
    game = Back(begins="lobby")
    evening(game, 200, lambda game: game.took, played=kept)
    assert kept == "endless" and game.took == ["endless"]


def test_goes_to_the_one_you_chose_and_not_where_it_was_last(evening):
    game = Back(begins="lobby")
    runner = evening(game, 200, lambda game: game.took, played="endless", lift="night")
    assert game.took == ["night"] and told(runner, "goes to the elevator for nights by itself"), (runner.said, game.hall.way)


def test_you_can_choose_another_one_while_it_walks(evening):
    """You press Start, see it walk to the wrong one, and choose."""
    game = Back(begins="lobby")
    runner = evening(game, 200, lambda game: game.hall.x > 30, lift="night")
    assert not game.took
    runner.cfg["lift"] = "endless"
    evening(game, 200, lambda game: game.took, runner)
    assert game.took == ["endless"] and told(runner, "goes to the elevator for Endless instead"), (runner.said, game.hall.way)


@pytest.mark.parametrize("side", ["north", "south"])
def test_goes_through_the_door_to_those_for_christmas(evening, side):
    game = Back(begins="lobby", side=side, slow=1.2)
    runner = evening(game, 200, lambda game: game.took, played="christmas")
    assert game.took == ["christmas"] and told(runner, "goes to the elevator for Christmas nights by itself"), (runner.said, game.hall.way)
    assert runner.states[1:4] == ["Looking around", "Going to an elevator", "In the elevator"] and not runner.wrongs, (runner.states, runner.wrongs)


def test_goes_there_after_a_night_of_the_event(evening):
    game = Back()
    runner = evening(game, 60, lambda game: game.screen == "match")
    runner.bots[11].christmas = True
    evening(game, 500, lambda game: game.took, runner)
    assert game.took == ["christmas"] and runner.cfg["played"] == "christmas", (runner.said, game.hall.way)


def test_start_in_the_middle_of_a_night_of_the_event(evening):
    """Nothing in there tells it from another night. So it goes back to the elevator that it was in the last time."""
    game = Back()
    runner = evening(game, 500, lambda game: game.took, played="christmas")
    assert game.took == ["christmas"] and runner.cfg["played"] == "christmas", (runner.said, game.hall.way)


# ---- it doesn't
def test_leaves_it_to_you_when_the_door_to_christmas_is_shut(evening):
    """It is over then."""
    game = Back(begins="lobby", closed=99)
    runner = evening(game, 150, played="christmas")
    assert not game.took and told(runner, "the door to the elevators for Christmas", "Walk into one yourself"), runner.said
    assert runner.states[-1] == "In the lobby" and len(runner.wrongs) == 1, (runner.states, runner.wrongs)


@pytest.mark.parametrize("settings", [{"elevator": False}, {"elevator": config.DEFAULTS["elevator"]}], ids=["switched off", "as it comes"])
def test_leaves_that_to_you(evening, settings):
    game = Back(begins="lobby")
    runner = evening(game, 60, **settings)
    assert not game.did and told(runner, OLD) and runner.states == ["In the lobby"], (game.did, runner.said, runner.states)


def test_does_nothing_there_while_it_is_stopped(evening, desk):  # noqa: F811
    desk.open(11, game := Back(begins="lobby"))
    runner = _runner(elevator=True)
    runner.refresh()
    for _ in range(100):
        runner.turn()
        desk.clock.sleep(0.5)
    assert not game.did and told(runner, "in the lobby: ", "once it is started"), runner.said


def test_stops_in_the_middle_and_leaves_the_rest_to_you(evening):
    """You have pressed Stop on the way. Once it is started again it doesn't know where that is."""
    game = Back(begins="lobby")
    runner = evening(game, 100, lambda game: game.hall.x > 40)
    runner.toggle()
    many = len(game.did)
    evening(game, 30, runner=runner)
    assert len(game.did) == many and runner.states[-1] == "In the lobby"
    runner.toggle()
    evening(game, 90, runner=runner)
    assert len(game.did) == many and told(runner, "can't tell where you stand") and runner.states[-1] == "In the lobby", runner.said


def test_does_not_go_there_again_and_again(evening):
    """The game sends you back from there each time: something is wrong that an elevator doesn't help with."""
    game = Back(begins="lobby")
    real = game.go
    game.go = lambda screen: real("lobby" if screen == "choose" else screen)
    runner = evening(game, 600)
    assert game.took == ["night"] * 3 and len(game.halls) == 4 and told(runner, "sent back to the lobby 3 times"), (game.took, runner.said)
    assert runner.states[-1] == "In the lobby"


def test_tries_it_again_on_another_server(evening):
    """The game takes whoever stands in the lobby for 18 minutes to another one. Then it may know where it comes in. Each time it doesn't costs
    nothing, so these don't count."""
    game = Back(begins="lobby", light=0.01)
    runner = evening(game, 40)
    for more in [dict(light=0.01)] * 4 + [{}]:
        assert not game.did and runner.states[-1] == "In the lobby"
        game.more = more
        game.go("loading"), evening(game, 5, runner=runner)
        game.go("lobby"), evening(game, 40 if more else 100, runner=runner)
    assert game.took == ["night"], (runner.said, game.hall.way)


# ---- when something comes between
def test_goes_on_when_you_leave_the_mouse_alone_again(evening, desk):  # noqa: F811
    game = Back(begins="lobby")
    runner = evening(game, 100, lambda game: game.hall.x > 20)
    many, desk.at = len(game.did), (700, 300)
    evening(game, 4, runner=runner)
    assert len(game.did) == many
    evening(game, 120, lambda game: game.took, runner)
    assert game.took == ["night"], (runner.said, game.hall.way)


def test_you_walk_on_yourself_on_its_way(evening, desk):  # noqa: F811
    """Then it can't tell any more where you stand: the floor looks the same every few steps. So it needs you, unless you are where you came in."""
    game = Back(begins="lobby")
    runner = evening(game, 100, lambda game: game.hall.x > 20)
    many, desk.at = len(game.did), (700, 300)
    evening(game, 1, runner=runner)
    game.hall.rotate(130), game.hall.go(20, 1.1)
    evening(game, 60, runner=runner)
    assert len(game.did) == many and told(runner, "you have walked") and told(runner, "walk into an elevator yourself"), runner.said
    (game.hall.x, game.hall.z), game.hall.turn = hall.SPOTS[1], 0.0
    evening(game, 200, lambda game: game.took, runner)
    assert game.took == ["night"], (runner.said, game.hall.way)


@pytest.mark.parametrize("step", [1, 2, 3, 5, 8])
@pytest.mark.parametrize("held", [0, 0.05, 0.6], ids=["between two steps", "as one begins", "in the middle of one"])
def test_a_nudge_of_the_mouse_does_not_lead_it_astray(evening, desk, monkeypatch, step, held):  # noqa: F811
    """It lets go at once then, and after that it still has to know how far it has turned or walked."""
    game, sleep, moved, down = Back(begins="lobby"), desk.clock.sleep, [], [0.0]

    def sleeps(seconds):
        sleep(seconds)
        down[0] = down[0] + seconds if game.held else 0.0
        if not moved and len(game.did) >= step and (down[0] >= held if held else not game.held):
            moved.append(desk.clock.now)
            desk.at = desk.at[0] + 200, desk.at[1]
    monkeypatch.setattr(desk.clock, "sleep", sleeps)
    runner = evening(game, 200, lambda game: game.took)
    assert moved and game.took == ["night"], (runner.said, runner.bots[11].way and runner.bots[11].way.diary)


def test_a_report_tells_why_it_did_not_get_there(evening):
    game = Back(stones=[(50, -40, 50, 14, 14, hall.GREY)])
    runner = evening(game, 200, lambda game: game.halls and game.clock.now - game.since > 90)
    bot = runner.bots[11]
    assert runner.wrongs[-2:] == ["back in the lobby after a match", f"couldn't get into an elevator: {bot.way.failed}"], runner.wrongs
    assert any("the way to the elevator for nights" in line for line in bot.story()[0].split("\n")), bot.story()
    assert told(runner, "Walk into one yourself") and runner.states[-1] == "In the lobby"


def test_a_report_shows_a_lobby_that_it_does_not_know(evening):
    """After a night, not when you have pressed Start somewhere in there."""
    game = Back(light=0.02)
    runner = evening(game, 200, lambda game: game.halls and game.clock.now - game.since > 90)
    assert runner.wrongs[-2:] == ["back in the lobby after a match", "couldn't tell where it stands in the lobby"], runner.wrongs
    game = Back(begins="lobby", light=0.02)
    assert not evening(game, 90).wrongs


def test_your_other_accounts_play_on_meanwhile(evening, desk):  # noqa: F811
    other = desk.open(12, Game("night", NIGHT, 60))
    game = Back(begins="lobby")
    evening(game, 200, lambda game: game.took, all_windows=True)
    assert game.took == ["night"] and len(other.units) >= 2, (game.took, other.units)


def test_the_lobby_of_another_window_is_left_alone(evening, desk):  # noqa: F811
    """You play there yourself."""
    game, yours = Back(begins="lobby"), desk.open(12, Idle("lobby_3"))
    runner = _runner(elevator=True)
    desk.open(11, game)
    runner.refresh()
    runner.play(11, True), runner.toggle()
    runner.wrongs, runner.states = [], []
    evening(game, 200, lambda game: game.took, runner)
    assert game.took == ["night"] and not yours.events
