"""Christmas Endless on a phone, by touch: whole runs, its question as it looks there, and your finger on it. That it finds out where it
stands from each place where a match begins is in test_phone_endless.py."""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
from looter.vision import ASSETS, load  # noqa: E402
from phone import PhoneChristmas, play  # noqa: E402
from test_phone_endless import SCREENS, TWO, fine, levels  # noqa: E402
from test_phone_finger import finger  # noqa: E402

BESIDE_THE_TREE, AT_THE_WAY_OUT, BETWEEN_TWO_HOUSES = ((15.5, 10.3), 356), ((-46, 25), 60), ((45, -27), 238)
WHERE_A_MATCH_BEGINS, WHERE_A_PHONE_STOOD = ((-52.2, 18.5), 60), ((-28.8, -26.5), 280)


class Asks(PhoneChristmas):
    """The question is in front of everything else there, and nothing gets darker."""
    spoiled = 0                                         # how many swipes began while the game asked: on a card they are a vote for that one
    opens = 0.0                                         # when it asks: a phone that takes long to load shows it late

    def asking(self):
        return self.opens <= self.now < self.asks

    TITLE = 0.342                                       # of the height. That and the cards are where the votes of two phones were: at 0.41 and 0.59

    @property
    def CARDS(self):
        """On a phone they are as far from the middle as the letters are large, and not as the picture is wide."""
        at = lambda x, y: (0.5 + (x - 640) * self.tall / self.w, self.TITLE + (y - 200) * self.tall / self.h)
        return tuple((*at(x0, 254), *at(x1, 497)) for x0, x1 in ((349, 616), (662, 932)))

    def _step(self, dt):
        """Until the first wave there is only the money you begin with."""
        income, self.income = self.income, self.income * (self.now >= self.begins)
        super()._step(dt)
        self.income = income

    def frame(self):
        asks, self.asks = self.asks, 0.0
        img, self.asks = super().frame(), asks
        if self.asking():
            for x0, y0, x1, y1 in self.CARDS:
                cv2.rectangle(img, (round(x0 * self.w), round(y0 * self.h)), (round(x1 * self.w), round(y1 * self.h)), (8, 8, 8), -1)
            title = cv2.resize(load(ASSETS / "templates" / "naughty_or_nice.png"), None, fx=self.tall, fy=self.tall)
            x, y = round(self.w / 2 - 177 * self.tall), round(self.TITLE * self.h)      # that is only the first word
            img[y:y + title.shape[0], x:x + title.shape[1]] = title
        return img

    def on_swipe(self, x0, y0, x1, y1):
        if self.asking():
            self.spoiled += 1
            self.cursor = x0, y0
            return self.on_click()
        super().on_swipe(x0, y0, x1, y1)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def start(you, looks, **more):
    return Asks(you, looks=looks, **{"money": 2000, "income": 120, "caps": TWO, "begins": 27, "asks": 20, **more})


def beside(world):
    """How far each unit is from the last side of the ring, where all enemies come by. From far away there isn't room for all of them there."""
    x, z = world.one.tree[:2]
    last = [np.multiply(29.3, (math.cos(a), math.sin(a))) * (1 - k) + np.array((-29.3, 0)) * k for a in [math.radians(120)] for k in np.linspace(0, 1, 20)]
    return [round(min(math.dist((u["x"] - x, -u["z"] - z), at) for at in last), 1) for u in world.units]


@pytest.mark.parametrize("you, looks", [BESIDE_THE_TREE, AT_THE_WAY_OUT], ids=["beside the tree", "at the way out"])
def test_a_run_by_touch(app, monkeypatch, you, looks):
    world = play(app, monkeypatch, start(you, looks), 110)
    assert fine(world) and world.votes == [1] and not world.spoiled, (world.wrong, world.votes, world.said)
    assert any("knows this map: Christmas Endless" in text for _, text in world.said), world.said
    assert len(world.units) >= 6 and sorted(beside(world))[2] < 12 and all(map(world.covered, range(5))), (beside(world), world.said)
    assert world.lives > 95 and sum(level > 1 for level in levels(world)) >= 3, (world.lives, world.units, world.said)


@pytest.mark.parametrize("x, z, turn, tilt", [(-6, 3, 40, 4), (14, -10, 60, 4), (-6, 25, 150, 0)], ids=[
    "a few steps", "along the path", "past the houses"])
def test_units_get_their_levels_after_you_have_walked_on(app, monkeypatch, x, z, turn, tilt):
    """A finger on the left half of a phone walks. It took all of that for a turn, and when none fitted it was lost for the rest of the run: of 29 such
    matches there were 18 without one more level, for 8 minutes and more. At the end it couldn't sell them either."""
    world = play(app, monkeypatch, start(*WHERE_A_MATCH_BEGINS, income=40), 55)
    there, world.income = list(world.units), 300
    world.bridge.yours, world.yaw, world.down = world.now, world.yaw + turn, world.down + math.radians(tilt)
    world.walk(x, z)
    play(app, monkeypatch, world, 60)
    assert len(there) >= 5 and max(world.off(world.bot.match.units)) < 20, (world.off(world.bot.match.units), world.said)
    assert fine(world) and min(u["level"] for u in there) >= 2, (there, world.wrong, world.said)


@pytest.mark.parametrize("you, looks, turns", [(*WHERE_A_MATCH_BEGINS, 2), (*WHERE_A_PHONE_STOOD, 5)], ids=["where a match begins", "where a phone stood"])
def test_a_run_by_touch_when_the_dots_glow(app, monkeypatch, you, looks, turns):
    """They do on all but the lowest graphics. There it went on turning round, and could take the wrong door for the way out."""
    world = play(app, monkeypatch, start(you, looks, light="glow"), 60)
    assert fine(world) and world.votes == [1], (world.wrong, world.votes, world.said)
    assert world.bot.match.sought <= turns, (world.bot.match.sought, world.said)
    assert len(world.units) >= 3 and sorted(beside(world))[2] < 12, (beside(world), world.said)


@pytest.mark.parametrize("you, looks", [BESIDE_THE_TREE, AT_THE_WAY_OUT], ids=["beside the tree", "at the way out"])
def test_stands_at_the_path_when_nothing_tells_which_side_it_is(app, monkeypatch, you, looks):
    """No dots over the doors are to be seen. It can only guess then, and looks the same from all six sides."""
    world = start(you, looks, income=40)
    world._flat = lambda *_: []
    play(app, monkeypatch, world, 60)
    assert fine(world) and len(world.units) >= 3 and max(map(world.away, world.units)) < 10, ([world.away(u) for u in world.units], world.said)


@pytest.mark.parametrize("screen", SCREENS)
def test_a_run_on_other_phones(app, monkeypatch, screen):
    world = play(app, monkeypatch, start(*BETWEEN_TWO_HOUSES, **SCREENS[screen]), 80)
    assert fine(world) and world.votes == [1] and not world.spoiled, (world.wrong, world.votes, world.said)
    assert world.bot.match.view and len(world.units) >= 4 and sorted(beside(world))[2] < 12, (beside(world), world.said)


def test_votes_naughty_by_touch_when_you_want_that(app, monkeypatch):
    world = play(app, monkeypatch, start(*BETWEEN_TWO_HOUSES), 25, naughty=True)
    assert fine(world) and world.votes == [0], (world.wrong, world.votes, world.said)


@pytest.mark.parametrize("opens", [0.0, 0.6, 1.5])
def test_a_sign_of_life_is_no_vote(app, monkeypatch, opens):
    """You walked into the elevator yourself, so it hadn't touched the game for minutes when the match began. That swipe to and fro began on the
    card for nice, and most of the time that was the vote."""
    world = start(*BETWEEN_TWO_HOUSES)
    world.opens = opens
    play(app, monkeypatch, world, 0, naughty=True)
    world.bot.touched -= 200
    play(app, monkeypatch, world, 25)
    assert fine(world) and world.votes == [0] and not world.spoiled, (world.wrong, world.votes, world.said)


@pytest.mark.parametrize("opens", [5.0, 6.4, 6.8, 7.2])
def test_a_question_that_comes_late_gets_no_vote_by_a_swipe(app, monkeypatch, opens):
    """By then it looks round for where it stands. A picture is always a bit old, so the cards can be there although it doesn't know that yet."""
    world = start(*BETWEEN_TWO_HOUSES, asks=opens + 20, begins=opens + 27)
    world.opens = opens
    play(app, monkeypatch, world, opens + 12, naughty=True)
    assert fine(world) and world.votes == [0], (world.wrong, world.votes, world.said)


@pytest.mark.parametrize("turn, tilt", [(-30, 6), (170, 0)])
def test_goes_on_with_its_units_after_a_drag(app, monkeypatch, turn, tilt):
    world = play(app, monkeypatch, start(*BETWEEN_TWO_HOUSES, income=0, asks=0, begins=10), 45)
    there, world.income, before = list(world.units), 120, sum(levels(world))
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 60)
    assert fine(world) and there and all(u in world.units for u in there), (world.wrong, world.said)
    assert sum(levels(world)) > before + 2, (levels(world), world.said)
