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
