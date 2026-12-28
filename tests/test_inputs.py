"""The rules for the mouse and keyboard, the same on Windows and a Mac. A stand-in for the operating
system writes down what it is asked to do, so nothing here touches the real mouse."""
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import inputs  # noqa: E402


class FakeSystem:
    def __init__(self):
        self.at, self.done, self.pressed = (0, 0), [], False
        self.in_front, self.over = None, []         # which window is in front, and the spots with something else on top of it
        self.keeps, self.titles = False, {7: (600, 11)}       # whether the start menu is open: only a click takes the front from that
        self.used_at = -1000.0                      # when somebody last used the mouse or the keyboard
        self.menu = False                           # whether what keeps the front is one of Windows' own menus, which Esc closes

    def front(self):
        return self.in_front

    def focus(self, hwnd):
        if not self.keeps:
            self.in_front = hwnd
        return self.in_front == hwnd

    def title(self, hwnd):
        return self.titles.get(hwnd)

    def closes_menu(self):
        if self.menu and self.keeps:
            self.done.append("esc")
            self.keeps, self.in_front = False, 98             # what was in front before
            return True
        return False

    def used(self):
        return self.clock[0] - self.used_at

    def covered(self, hwnd, x, y):
        return (x, y) in self.over

    def cursor(self):
        return self.at

    def on_screen(self, x, y):
        return 0 <= x < 1920 and 0 <= y < 1080

    def move(self, x, y):
        self.at = (x, y)
        self.done.append(("move", x, y))

    def button(self, down):
        self.done.append(("press" if down else "let go", *self.at))
        self.pressed = self.pressed or down

    def press(self, x, y, hold):
        self.done.append(("a sure click", x, y))
        self.at, self.pressed = (x, y), True
        if (x, y) in self.titles.values():
            self.in_front, self.keeps = next(hwnd for hwnd, at in self.titles.items() if at == (x, y)), False

    def comes_back(self):
        before = self.at, self.in_front
        return lambda: setattr(self, "at", before[0]) or setattr(self, "in_front", before[1])

    def clicked(self):
        pressed, self.pressed = self.pressed, False
        return pressed

    def key(self, name, down):
        self.done.append((name, "down" if down else "up"))

    def sell(self, down):
        self.done.append(("X", "down" if down else "up"))


@pytest.fixture
def pc(monkeypatch):
    fake, clock = FakeSystem(), [100.0]
    monkeypatch.setattr(inputs, "system", fake)
    monkeypatch.setattr(inputs.time, "sleep", lambda s: None)
    monkeypatch.setattr(inputs.time, "monotonic", lambda: clock[0])
    fake.clock = clock
    return fake


def test_takes_a_window_by_its_title_when_windows_refuses_it(pc):
    """While the start menu is open, or the search, Windows lets no program bring a window to the front. A click on one closes them. You have a
    few seconds to do that yourself."""
    hands, told = inputs.Hands(), []
    hands.tells = lambda what, *at: told.append((what, *at))
    hands.begin(), hands.notices()
    pc.in_front, pc.keeps = 99, True
    assert not hands.focus(7) and hands.window is None and pc.done == []
    pc.clock[0] += 3
    assert hands.focus(7) and hands.window == 7 and pc.front() == 7
    assert pc.done == [("a sure click", 600, 11)] and told == [("title", 600, 11)]
    assert hands.has_clicked() and not pc.clicked()                       # nobody takes that for a click of yours
    assert not hands.user_active()
    hands.click(300, 400)
    assert pc.done[1:] == [("move", 300, 400), ("press", 300, 400), ("let go", 300, 400)]


@pytest.mark.parametrize("titles", [{}, {7: (600, 11)}])
def test_closes_the_start_menu_with_esc(pc, titles):
    """Then the mouse stays where it is, and it works in full screen, where a window has no title bar."""
    hands, pc.titles = inputs.Hands(), titles
    hands.begin(), hands.notices()
    pc.in_front, pc.keeps, pc.menu = 99, True, True
    assert not hands.focus(7) and hands.window is None and pc.done == []
    pc.clock[0] += 3
    assert hands.focus(7) and hands.window == 7 and pc.front() == 7
    assert pc.done == ["esc"] and not hands.user_active()


def test_takes_one_by_its_title_when_several_take_turns(pc):
    """With three accounts it is another window that Windows refuses each time."""
    hands = inputs.Hands()
    pc.titles = {7: (600, 11), 8: (900, 11), 9: (1200, 11)}
    hands.begin(), hands.notices()
    pc.in_front, pc.keeps = 99, True
    assert not hands.focus(7) and pc.done == []
    pc.clock[0] += 3
    assert hands.focus(8) and pc.front() == 8 and pc.done == [("a sure click", 900, 11)]


@pytest.mark.parametrize("menu", [False, True])
@pytest.mark.parametrize("what", ["the mouse", "the keyboard", "the keyboard, a moment ago"])
def test_does_not_close_the_start_menu_while_you_use_it(pc, what, menu):
    """It takes Windows over half a second to refuse, and in that time you can take the mouse. Or you search for something and never touch it."""
    hands, focus = inputs.Hands(), pc.focus
    hands.begin(), hands.notices()
    pc.in_front, pc.keeps, pc.menu = 99, True, menu
    assert not hands.focus(7)
    pc.clock[0] += 3
    if what == "the mouse":
        def refuses(hwnd):
            pc.clock[0] += 0.6
            pc.at = 300, 700
            return focus(hwnd)
        pc.focus = refuses
        with pytest.raises(inputs.HandsOff):
            hands.focus(7)
        assert hands.user_active()
    else:
        pc.used_at = pc.clock[0] - (1 if "ago" in what else 0)
        assert not hands.focus(7)
        pc.clock[0] += 1
        assert not hands.focus(7) and pc.done == []
        pc.clock[0] += 3
        assert hands.focus(7)                                           # once you have stopped
        return
    assert pc.done == [] and pc.front() == 99


@pytest.mark.parametrize("what", ["its title is covered", "you use the mouse", "that was long ago"])
def test_leaves_the_title_alone(pc, what):
    hands = inputs.Hands()
    hands.begin(), hands.notices()
    pc.in_front, pc.keeps = 99, True
    assert not hands.focus(7)
    pc.clock[0] += 60 if what == "that was long ago" else 3
    if what == "its title is covered":
        pc.titles.clear()
    if what == "you use the mouse":
        pc.at = 500, 500
        with pytest.raises(inputs.HandsOff):
            hands.focus(7)
    else:
        assert not hands.focus(7)
    assert pc.done == [] and hands.window is None


def test_gives_you_the_start_menu_back_after_play_again(pc):
    """That one can't wait, so it is pressed also while you use the mouse. The cursor is back where you had it then."""
    hands = inputs.Hands()
    pc.at, pc.in_front, pc.keeps = (30, 40), 99, True
    with hands.anyway():
        assert not hands.focus(7)
    pc.clock[0] += 1
    with hands.anyway():
        assert hands.focus(7)
        hands.click(300, 400)
    assert pc.done == [("a sure click", 600, 11), ("move", 300, 400), ("a sure click", 300, 400)]
    assert pc.at == (30, 40) and pc.front() == 99


def test_click_goes_there_first_then_presses_and_lets_go(pc):
    inputs.Hands().click(300, 400)
    assert pc.done == [("move", 300, 400), ("press", 300, 400), ("let go", 300, 400)]


def test_its_own_click_is_not_taken_for_yours(pc, monkeypatch):
    """Whoever asks if there was a click finds only yours, and has to wait while it is making one."""
    hands, free = inputs.Hands(), []

    def ask(seconds):
        somebody = threading.Thread(target=lambda: free.append(hands.clicking.acquire(blocking=False)))
        somebody.start(), somebody.join()
    monkeypatch.setattr(inputs.time, "sleep", ask)
    hands.click()
    assert free == [False] and not pc.clicked()


def test_a_click_of_its_own_that_shows_up_late(pc):
    """On a busy computer it takes a moment until the system knows about it."""
    hands = inputs.Hands()
    assert not hands.has_clicked()
    hands.click(300, 400)
    pc.clock[0] += 0.9
    assert hands.has_clicked()
    pc.at = (350, 400)                              # you have moved the mouse, so that click is yours
    assert not hands.has_clicked()
    pc.at = (300, 400)
    pc.clock[0] += 0.2
    assert not hands.has_clicked()                  # not after so long


def test_a_key_is_pressed_and_let_go(pc):
    inputs.Hands().key("E")
    assert pc.done == [("E", "down"), ("E", "up")]


def test_does_nothing_more_once_it_is_stopped(pc):
    running = [True]
    hands = inputs.Hands(lambda: running[0])
    hands.move(300, 400)
    running[0] = False
    del pc.done[:]
    for step in (lambda: hands.move(1, 1), hands.click, lambda: hands.key("E"), lambda: hands.focus(7)):
        with pytest.raises(inputs.HandsOff):
            step()
    assert pc.done == []


def test_does_nothing_more_once_you_took_the_mouse(pc):
    hands = inputs.Hands()
    hands.move(300, 400)
    hands.click()
    pc.at = (350, 400)
    del pc.done[:]
    with pytest.raises(inputs.HandsOff):
        hands.click(500, 500)
    assert pc.done == [] and hands.user_active()


def test_a_cursor_that_arrives_late_is_not_you(pc, monkeypatch):
    hands, slept = inputs.Hands(), []
    monkeypatch.setattr(pc, "move", lambda x, y: None)
    monkeypatch.setattr(inputs.time, "sleep", lambda s: slept.append(s) or sum(slept) > 0.25 and setattr(pc, "at", (300, 400)))
    hands.move(300, 400)
    assert 0.25 < sum(slept) < 0.3
    hands.click()
    assert pc.done == [("press", 300, 400), ("let go", 300, 400)] and not hands.user_active()


@pytest.mark.parametrize("x, y", [(2000, 400), (700, 1200), (2000, 1200)], ids=["on the right", "at the bottom", "in the corner"])
def test_a_cursor_that_stops_at_the_edge_of_the_screen_is_not_you(pc, monkeypatch, x, y):
    """A part of the window can be outside of it. That is no reason to wait: it stays there, and the rest can be reached."""
    hands, there = inputs.Hands(), (min(x, 1919), min(y, 1079))
    monkeypatch.setattr(pc, "move", lambda x, y: setattr(pc, "at", (min(x, 1919), min(y, 1079))))
    hands.move(x, y)
    hands.click()
    hands.click(x, y)
    assert pc.done == [("press", *there), ("let go", *there)] * 2 and not hands.user_active() and hands.waits() is None


@pytest.mark.parametrize("step", [lambda hands, *at: hands.click(*at), lambda hands, *at: hands.move(*at) or hands.click()],
                         ids=["a click there", "a unit in its hand"])
@pytest.mark.parametrize("x, y", [(700, 400), (1824, 400), (700, 40)], ids=["elsewhere", "right above it", "right beside it"])
def test_a_mouse_that_stays_where_it_is_clicks_nothing(pc, monkeypatch, x, y, step):
    """Something held it on a tester's PC, on the button that minimizes the window of the game. That got every click for the night."""
    hands, told = inputs.Hands(), []
    hands.tells = lambda *what: told.append(what)
    monkeypatch.setattr(pc, "move", lambda x, y: None)
    pc.at = (1824, 40)
    with pytest.raises(inputs.HandsOff) as why:
        step(hands, x, y)
    assert pc.done == [] and told == [("the mouse stays", 1824, 40)]
    assert str(why.value) == inputs.HELD and hands.waits().lower() == inputs.HELD.lower() and not hands.user_active()


def test_a_mouse_that_you_take_is_not_a_held_one(pc, monkeypatch):
    """You move it at the same moment. Then it waits for you, and right away."""
    hands, slept = inputs.Hands(), []
    monkeypatch.setattr(inputs.time, "sleep", lambda s: slept.append(s) or setattr(pc, "at", (pc.at[0] + 40, pc.at[1] + 40)))
    with pytest.raises(inputs.HandsOff) as why:
        hands.click(700, 400)
    assert len(pc.done) == 1 and not why.value.args and hands.waits() == inputs.YOURS and len(slept) == 1


STEPS = {"move": lambda hands: hands.move(300, 400), "click": lambda hands: hands.click(300, 400),
         "click where it is": lambda hands: hands.click(), "key": lambda hands: hands.key("E")}


@pytest.mark.parametrize("step", STEPS.values(), ids=STEPS)
def test_a_window_that_comes_to_the_front_gets_nothing(pc, step):
    """You switch to another program with the keyboard, or a folder opens, in the middle of a step."""
    hands = inputs.Hands()
    hands.focus(7)
    pc.in_front = 8
    with pytest.raises(inputs.HandsOff):
        step(hands)
    assert pc.done == [] and hands.user_active()    # it waits like after a move of your mouse
    pc.clock[0] += 5.1
    hands.focus(7)
    step(hands)
    assert pc.done


def test_never_clicks_on_what_is_on_top_of_the_game(pc):
    """A window that always stays on top, or a message from Windows in the corner."""
    hands = inputs.Hands()
    hands.focus(7)
    pc.over = [(300, 400)]
    with pytest.raises(inputs.HandsOff):
        hands.click(300, 400)
    assert pc.done == []
    pc.clock[0] += 5.1
    hands.click(500, 400)
    assert ("press", 500, 400) in pc.done
    pc.over = [(500, 400)]                          # it comes up under the cursor
    del pc.done[:]
    with pytest.raises(inputs.HandsOff):
        hands.click()
    assert pc.done == []


def test_sells_only_with_a_card_open(pc):
    """That can't be taken back. So it looks first, and then once more whether the window is still in front."""
    hands = inputs.Hands()
    hands.focus(7)
    assert not hands.sell(lambda: False) and pc.done == []
    assert hands.sell(lambda: True) and pc.done == [("X", "down"), ("X", "up")]
    del pc.done[:]
    with pytest.raises(inputs.HandsOff):                 # you switch to another window meanwhile
        hands.sell(lambda: pc.focus(8))
    assert pc.done == []
    pc.focus(7)
    with pytest.raises(inputs.HandsOff):
        inputs.Hands(lambda: False).sell(lambda: True)
    assert pc.done == []


def test_what_is_on_top_of_one_window_does_not_stop_the_others(pc):
    """The mouse isn't yours, and that window is still in front: only something small is in the way there."""
    hands = inputs.Hands()
    hands.focus(7)
    pc.over = [(300, 400)]
    with pytest.raises(inputs.HandsOff) as stopped:
        hands.click(300, 400)
    assert stopped.value.args == (inputs.COVERED,) and not hands.user_active()
    assert "in front of this one" in hands.waits()   # you are still told
    hands.focus(8)
    hands.click(500, 400)
    assert ("press", 500, 400) in pc.done
    pc.clock[0] += 5.1
    assert hands.waits() is None


def test_waits_five_seconds_after_you_move_the_mouse(pc):
    hands = inputs.Hands()
    hands.move(300, 400)
    assert not hands.user_active()                  # the macro's own move doesn't count
    pc.at = (350, 400)
    assert hands.user_active()
    pc.clock[0] += 4.9
    assert hands.user_active()
    pc.clock[0] += 0.2
    assert not hands.user_active()


def test_waits_for_as_long_as_you_use_the_mouse(pc):
    """You do something else at the computer. The five seconds begin anew with every move, not only with the first one."""
    hands = inputs.Hands()
    hands.move(300, 400)
    for n in range(100):
        pc.clock[0] += 0.5
        pc.at = (350 + 10 * n, 400)
        assert hands.user_active(), f"it took the mouse after {n / 2} s"
    pc.clock[0] += 4.9
    assert hands.user_active() and hands.waits() == inputs.YOURS
    pc.clock[0] += 0.2
    assert not hands.user_active()


def _using_it(pc):
    """You are in window 8 with the mouse at 350, 400."""
    hands = inputs.Hands()
    hands.focus(7), hands.move(300, 400)
    pc.in_front, pc.at = 8, (350, 400)
    assert hands.user_active()
    with pytest.raises(inputs.HandsOff):
        hands.focus(7)
    del pc.done[:]
    return hands


def test_what_cannot_wait_takes_the_mouse_for_a_moment(pc):
    """Play Again is only there for ten seconds. After that click all is back as you had it, and the mouse is yours again."""
    hands = _using_it(pc)
    with hands.anyway():
        hands.focus(7)
        hands.click(500, 600)
    assert pc.done == [("move", 500, 600), ("a sure click", 500, 600)] and hands.has_clicked()
    assert (pc.in_front, pc.at) == (8, (350, 400))
    for n in range(10):
        assert hands.user_active()
        pc.clock[0] += 1
        pc.at = (450 + 10 * n, 400)
    pc.clock[0] += 5.1
    hands.user_active(), pc.clock.__setitem__(0, pc.clock[0] + 5.1)
    assert not hands.user_active()


@pytest.mark.parametrize("why", ["it was stopped", "something is on top", "you go to another window"])
def test_what_cannot_wait_has_its_limits(pc, why, monkeypatch):
    hands = _using_it(pc)
    if why == "it was stopped":
        hands.go = lambda: False
    elif why == "something is on top":
        pc.over = [(500, 600)]
    else:
        move = pc.move
        monkeypatch.setattr(pc, "move", lambda x, y: move(x, y) or pc.focus(8))
    with pytest.raises(inputs.HandsOff), hands.anyway():
        hands.focus(7)
        hands.click(500, 600)
    assert not [step for step in pc.done if step[0] == "a sure click"] and (pc.in_front, pc.at) == (8, (350, 400))
    with pytest.raises(inputs.HandsOff):                 # and after that it waits for you as ever
        hands.focus(7)


def test_tells_what_it_did(pc):
    """For the reports. Not what it was kept from doing."""
    hands, told = inputs.Hands(), []
    hands.tells = lambda *what: told.append(what)
    hands.focus(7)
    hands.click(300, 400), hands.key("E"), hands.sell(lambda: True), hands.sell(lambda: False), hands.click()
    pc.in_front = 8
    with pytest.raises(inputs.HandsOff):
        hands.key("Q")
    with hands.anyway():
        hands.focus(7), hands.click(500, 600)
    assert told == [("click", 300, 400), ("E",), ("X",), ("click", 300, 400), ("click", 500, 600)]


def test_knows_how_long_you_have_rested(pc):
    hands = _using_it(pc)
    assert hands.rests() == 0
    pc.clock[0] += 3
    assert hands.user_active() and hands.rests() == 3
    pc.at = (360, 410)
    assert hands.user_active() and hands.rests() == 0


# ---------------------------------------------------------------- walking, which is only for the lobby

@pytest.fixture
def slowly(pc, monkeypatch):
    """The same computer, but there time goes by while it waits. `then` is what happens at some time meanwhile."""
    pc.then = {}

    def sleep(seconds):
        pc.clock[0] += seconds
        for at in [at for at in pc.then if at <= pc.clock[0]]:
            pc.then.pop(at)()
    monkeypatch.setattr(inputs.time, "sleep", sleep)
    return pc


@pytest.mark.parametrize("angle, keys", [(0, "W"), (90, "D"), (-90, "A"), (180, "S"), (-180, "S"), (45, "WD"), (-45, "WA"), (135, "SD"), (-130, "SA"),
                                         (350, "W"), (3, "W"), (268, "A")])
def test_walks_with_the_keys_that_lead_there(slowly, angle, keys):
    """The angle is how far to the right of where the camera looks that is."""
    hands = inputs.Hands()
    hands.focus(7)
    went = hands.walk(angle, 1.33)
    assert sorted(slowly.done[:len(keys)]) == sorted((key, "down") for key in keys)
    assert sorted(slowly.done[len(keys):]) == sorted((key, "up") for key in keys)
    assert went == pytest.approx(1.33, abs=0.001) and slowly.clock[0] == pytest.approx(101.33, abs=0.001)


@pytest.mark.parametrize("happens", ["your mouse", "stopped", "another window"])
def test_stands_still_at_once_when_it_may_not_go_on(slowly, happens):
    going = [True]
    hands = inputs.Hands(lambda: going[0])
    hands.focus(7)
    slowly.then[100.5] = {"your mouse": lambda: setattr(slowly, "at", (70, 70)), "stopped": lambda: going.clear() or going.append(False),
                          "another window": lambda: setattr(slowly, "in_front", 8)}[happens]
    hands.move(300, 300)
    with pytest.raises(inputs.HandsOff):
        hands.walk(-45, 5)
    assert slowly.done[1:] == [("W", "down"), ("A", "down"), ("A", "up"), ("W", "up")] and slowly.clock[0] < 100.7
    assert hands.walked == pytest.approx(slowly.clock[0] - 100)      # so it still knows where it is


def test_a_walk_that_did_not_begin_went_nowhere(slowly):
    """Else the way through the lobby counts the steps before once more, maybe those of another account."""
    hands = inputs.Hands()
    hands.begin(), hands.focus(7), hands.walk(0, 1.5)
    slowly.at = 70, 70
    with pytest.raises(inputs.HandsOff):
        hands.walk(0, 1.5)
    assert hands.walked == 0


@pytest.mark.parametrize("happens", ["your mouse", "stopped", "another window"])
def test_a_turn_ends_at_once_as_well(slowly, happens):
    """Half a turn takes one and a half seconds. And it knows how far it has got, so that it finds its way after that."""
    going = [True]
    hands = inputs.Hands(lambda: going[0])
    hands.begin(), hands.focus(7)
    slowly.then[100.5] = {"your mouse": lambda: setattr(slowly, "at", (70, 70)), "stopped": lambda: going.clear() or going.append(False),
                          "another window": lambda: setattr(slowly, "in_front", 8)}[happens]
    with pytest.raises(inputs.HandsOff):
        hands.turn(-170)
    assert slowly.done == [("LEFT", "down"), ("LEFT", "up")] and slowly.clock[0] < 100.7
    assert hands.turned == pytest.approx(-120 * (slowly.clock[0] - 100 - 0.026), abs=1)
    with pytest.raises(inputs.HandsOff):
        hands.turn(90)
    assert hands.turned == 0


def test_notices_your_mouse_also_while_it_only_uses_keys(slowly):
    """On its way through the lobby it moves no mouse, so there was nothing to tell yours by."""
    hands = inputs.Hands()
    hands.begin(), hands.focus(7)
    slowly.then[100.5] = lambda: setattr(slowly, "at", (70, 70))
    with pytest.raises(inputs.HandsOff):
        hands.walk(0, 5)
    assert slowly.clock[0] < 100.7 and hands.waits() == inputs.YOURS
    slowly.clock[0] += 6
    hands.begin(), hands.turn(30)
    slowly.at = 300, 300
    assert hands.user_active()


@pytest.mark.parametrize("angle, key", [(90, "RIGHT"), (-45, "LEFT"), (3.5, "RIGHT")])
def test_turns_the_camera_with_an_arrow_key(slowly, angle, key):
    """Always as fast on a computer, so there is nothing to find out about that."""
    hands = inputs.Hands()
    hands.focus(7)
    assert hands.knows_turns and hands.eight
    hands.turn(angle)
    hands.went(1.1 * angle)
    assert slowly.done == [(key, "down"), (key, "up")]
    assert slowly.clock[0] == pytest.approx(100 + abs(angle) / 120 + 0.026)


def test_lets_go_of_the_keys_when_windows_refuses_one(slowly, monkeypatch):
    real = slowly.key

    def key(name, down):
        real(name, down)
        if (name, down) == ("D", True):
            raise OSError
    monkeypatch.setattr(slowly, "key", key)
    with pytest.raises(OSError):
        inputs.Hands().walk(45, 5)
    assert slowly.done[-2:] == [("D", "up"), ("W", "up")]
