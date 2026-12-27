"""The game's Enchant page on a phone: with the libraries of a phone, on that page as wide as a phone. The app leaves it alone."""
import time

import pytest

import phone
from enchant_page import Enchants
from test_phone_app import app, begin, goes_on  # noqa: F401


class OnPhone(Enchants):
    """That page on a Galaxy A55, with a clock and a screen to touch."""

    def __init__(self, **more):
        super().__init__(phone.SIZE, point=phone.POINT, **more)
        self.now, self.swiped = 100.0, []

    def advance(self, seconds):
        self.now += seconds

    def frame(self):
        return self.image()

    def on_tap(self, x, y):
        self.click(x, y)

    def on_swipe(self, *at):
        self.swiped.append(at)


@pytest.mark.parametrize("has", ["None", "Shadow", "Puppet's Nightmare"])
def test_what_you_tap_there_stays_up_to_you(app, monkeypatch, has):
    """The game asks whether you are sure, and you think about it. Its YES is green like the one of Play Again."""
    page = OnPhone(has=has)
    page.open = False
    monkeypatch.setattr(time, "sleep", lambda s: page.advance(max(0.001, s)))
    monkeypatch.setattr(time, "monotonic", lambda: page.now)
    bridge = begin(app, False, page)
    app.phone.play(True)
    goes_on(app, bridge, 5)
    page.open = True
    if has != "None":
        page.click(*page.to(*page.ENCHANT[:2]))
    assert goes_on(app, bridge, 60) == "On the Enchant page" and not page.swiped
    assert [what for _, what in page.did] == ["ENCHANT"] * (has != "None") and page.has == has and (page.asks_at is not None) == (has != "None")
