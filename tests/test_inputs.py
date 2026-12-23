"""The rules for the mouse and keyboard, the same on Windows and a Mac. A stand-in for the operating
system writes down what it is asked to do, so nothing here touches the real mouse."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import inputs  # noqa: E402


class FakeSystem:
    def __init__(self):
        self.at, self.done = (0, 0), []

    def cursor(self):
        return self.at

    def move(self, x, y):
        self.at = (x, y)
        self.done.append(("move", x, y))

    def button(self, down):
        self.done.append(("press" if down else "let go", *self.at))

    def key(self, name, down):
        self.done.append((name, "down" if down else "up"))


@pytest.fixture
def pc(monkeypatch):
    fake, clock = FakeSystem(), [100.0]
    monkeypatch.setattr(inputs, "system", fake)
    monkeypatch.setattr(inputs.time, "sleep", lambda s: None)
    monkeypatch.setattr(inputs.time, "monotonic", lambda: clock[0])
    fake.clock = clock
    return fake


def test_click_goes_there_first_then_presses_and_lets_go(pc):
    inputs.Hands().click(300, 400)
    assert pc.done == [("move", 300, 400), ("press", 300, 400), ("let go", 300, 400)]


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
    hands = inputs.Hands()
    monkeypatch.setattr(pc, "move", lambda x, y: None)
    hands.move(300, 400)
    pc.at = (300, 400)
    hands.click()
    assert pc.done == [("press", 300, 400), ("let go", 300, 400)] and not hands.user_active()


def test_a_cursor_that_stops_at_the_edge_of_the_screen_is_not_you(pc, monkeypatch):
    hands = inputs.Hands()
    monkeypatch.setattr(pc, "move", lambda x, y: setattr(pc, "at", (min(x, 1000), y)))
    hands.move(1200, 400)
    hands.click()
    assert pc.done == [("press", 1000, 400), ("let go", 1000, 400)] and not hands.user_active()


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
