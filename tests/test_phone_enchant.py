"""Rolling for an enchant by touch: with the libraries of a phone, on its page as wide as a phone, and pictures that come three times a second."""
import json
import time

import pytest

import phone
from enchant_page import RARE, Enchants
from test_phone_app import app, begin, goes_on, notes, shown  # noqa: F401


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


def rolls(app, monkeypatch, page, want=RARE, slow=0.0, most=0, again=False):
    """START was pressed on its bar while that page is open. again: or it goes on by itself, because Android had closed it."""
    monkeypatch.setattr(time, "sleep", lambda s: page.advance(max(0.001, s)))
    monkeypatch.setattr(time, "monotonic", lambda: page.now)
    bridge = begin(app, False, page)
    bridge.slow, bridge.wrong, app.phone.runner.wrong = slow, [], lambda what, *_: bridge.wrong.append(what)
    app.phone.change("enchants", json.dumps(list(want))), app.phone.change("enchant_souls", str(most))
    if again:
        app.phone.again()
    app.phone.play(True)
    return bridge


def only_there(page, bridge):
    return not page.elsewhere and not page.too_soon and not page.swiped and all(what for _, what in page.did) and not [
        line for line in notes(bridge) if "failed" in line]


@pytest.mark.parametrize("slow", [0.1, 0.8], ids=["a quick phone", "a slow phone"])
def test_rolls_until_the_unit_has_one_of_them(app, monkeypatch, slow):
    page = OnPhone(has="Withered", comes=["Damage I", "Range II", "Damage I", "Damage III", "Shadow", "Range I"])
    bridge = rolls(app, monkeypatch, page, ["Shadow"], slow)
    assert goes_on(app, bridge, 60) == "Got Shadow" and (page.has, page.rolls) == ("Shadow", 5) and only_there(page, bridge)
    assert [what for _, what in page.did] == ["ENCHANT", "YES", "ENCHANT", "ENCHANT", "ENCHANT", "ENCHANT"] and not bridge.wrong
    assert any("about 1,000 Souls on average" in line for line in notes(bridge)) and any("got Shadow after 5 Souls" in line for line in notes(bridge))


def test_spends_no_more_than_you_allow(app, monkeypatch):
    page = OnPhone(souls=2970)
    bridge = rolls(app, monkeypatch, page, most=25)
    assert goes_on(app, bridge, 90) == "Spent 25 Souls" and page.rolls == 25 and only_there(page, bridge)


def test_does_not_begin_anew_when_android_has_closed_the_app(app, monkeypatch):
    """It goes on by itself then, and nobody has pressed START: else it would spend as many Souls once more."""
    page = OnPhone(souls=2970)
    bridge = rolls(app, monkeypatch, page, most=25, again=True)
    assert goes_on(app, bridge, 60) == "On the Enchant page" and not page.did
    app.phone.play(False), app.phone.play(True)                               # and that is you
    assert goes_on(app, bridge, 90) == "Spent 25 Souls" and page.rolls == 25 and only_there(page, bridge)


def test_leaves_it_alone_when_you_only_look_at_it(app, monkeypatch):
    page = OnPhone()
    page.open = False
    bridge = rolls(app, monkeypatch, page)
    goes_on(app, bridge, 5)
    page.open = True
    assert goes_on(app, bridge, 60) == "On the Enchant page" and not page.did and not page.swiped


@pytest.mark.parametrize("has", ["Shadow", "Puppet's Nightmare"])
def test_what_you_tap_yourself_stays_up_to_you(app, monkeypatch, has):
    """The game asks whether you are sure, and you think about it. Its YES is green like the one of Play Again."""
    page = OnPhone(has=has)
    page.open = False
    bridge = rolls(app, monkeypatch, page)
    goes_on(app, bridge, 5)
    page.open = True
    page.click(*page.to(*page.ENCHANT[:2]))
    goes_on(app, bridge, 60)
    assert [what for _, what in page.did] == ["ENCHANT"] and page.has == has and page.asks_at is not None and not page.swiped


def test_the_bar_says_what_is_missing(app, monkeypatch):
    page = OnPhone(unit=None)
    bridge = rolls(app, monkeypatch, page)
    assert goes_on(app, bridge, 5) == "Choose a unit" and json.loads(app.phone.state())["todo"].startswith("Choose a unit. ")
    app.phone.play(False)
    page.unit = "Puppet"
    app.phone.change("enchants", "[]"), app.phone.play(True)
    assert goes_on(app, bridge, 5) == "Choose an enchant" and not page.did


def test_waits_while_you_touch_it_yourself(app, monkeypatch):
    page = OnPhone()
    bridge = rolls(app, monkeypatch, page)
    goes_on(app, bridge, 10)
    did, bridge.yours = len(page.did), page.now
    goes_on(app, bridge, 4)
    assert did and len(page.did) == did
    goes_on(app, bridge, 10)
    assert len(page.did) > did and only_there(page, bridge)


def test_nights_that_were_lost_are_not_the_matter_here(app, monkeypatch):
    page = OnPhone()
    bridge = rolls(app, monkeypatch, page)
    app.phone.bot.stats["lost_in_a_row"] = 9
    assert goes_on(app, bridge, 10).startswith("Enchanting, ") and shown(bridge)[-1][1]


def test_a_report_comes_when_it_cannot_go_on(app, monkeypatch):
    """Nobody has seen this page on every phone, so this is how its maker gets to know where it can't read it."""
    page = OnPhone(deaf=range(1000))
    bridge = rolls(app, monkeypatch, page)
    assert goes_on(app, bridge, 60) == "ENCHANT does nothing" and bridge.wrong == ["enchanting: ENCHANT does nothing"]
