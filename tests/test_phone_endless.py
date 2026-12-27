"""Endless on a phone, by touch: the page where its game is picked, whole runs on its map, and the end, when it sells every unit."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import night_page  # noqa: E402
import phone  # noqa: E402
import shapes  # noqa: E402
from phone import PhoneChristmas, PhoneEndless, play  # noqa: E402
from test_phone_finger import finger  # noqa: E402
from test_phone_practice import Night  # noqa: E402
from test_ring import LOOKS, ways_by  # noqa: E402

from looter import ring  # noqa: E402

TWO = {**dict.fromkeys(PhoneEndless.PRICES, 3), "1": 0, "4": 0}            # so many of each unit can stand there
SCREENS = {"16 to 9": dict(size=(1280, 720), point=2.0, side=0), "21 to 9": dict(size=(1680, 720), point=1.6, side=60),
           "a folding phone": dict(size=(867, 720), point=1.03, side=0)}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def fine(world):
    """Nothing was tapped that shouldn't have been, and nothing failed."""
    return not world.wrong and not [text for _, text in world.said if "failed" in text]


def ends(world):
    """How far each unit is from the stretch where all enemies come by, in the order they were placed."""
    return [round(world.to_the_exit(u)[0], 1) for u in world.units]


def levels(world):
    return [u["level"] for u in world.units]


# ---- a run
@pytest.mark.parametrize("yaw", [-63, -42])
def test_a_run_by_touch(app, monkeypatch, yaw):
    world = play(app, monkeypatch, PhoneEndless(yaw, money=1500, income=120, caps=TWO), 100)
    assert fine(world), (world.wrong, world.said)
    assert world.bot.match.endless and len(world.units) >= 6 and max(ends(world)[:6]) < 10, (ends(world), world.said)
    assert world.lives > 95 and sum(level > 1 for level in levels(world)) >= 3, (world.lives, world.units, world.said)


@pytest.mark.parametrize("screen", SCREENS)
def test_a_run_on_other_phones(app, monkeypatch, screen):
    world = play(app, monkeypatch, PhoneEndless(-42, money=1500, income=120, caps=TWO, **SCREENS[screen]), 70)
    assert fine(world), (world.wrong, world.said)
    assert world.bot.match.view and len(world.units) >= 4 and max(ends(world)[:4]) < 12, (ends(world), world.said)


def test_takes_nearer_places_when_nothing_can_be_placed_that_far_away(app, monkeypatch):
    world = play(app, monkeypatch, PhoneEndless(-42, money=900, income=40, caps=TWO, blocked=[(-22, 79, 55)]), 40)
    assert len(world.units) >= 2 and fine(world), (world.units, world.wrong, world.said)


class SomebodyThere(PhoneEndless):
    """The first tap on a slot gets lost. And where it taps the floor then, a unit of another player stands: that one's card opens."""
    lost, theirs = 1, None

    def _take(self, slot, x, y):
        if self.lost:
            self.lost, self.theirs = 0, ()
        else:
            super()._take(slot, x, y)

    def on_tap(self, x, y):
        if self.theirs == () and not any(self.hits(name, x, y) for name in ("bar", self.speed, "corner", "roblox")):
            (a, b), self.theirs = self.to_floor(x, y + 12), {"x": 0, "z": 0, "slot": "2", "level": 1}
            self.theirs.update(x=a, z=b)
            self.units.append(self.theirs)
            self.selected = self.theirs
        else:
            super().on_tap(x, y)


def test_a_lost_tap_that_opens_the_card_of_another_player(app, monkeypatch):
    """Nothing had been tried there then, and it looked for the nearest place of those that had been."""
    world = play(app, monkeypatch, SomebodyThere(-42, money=900, income=40, caps=TWO), 40)
    assert world.theirs and len(world.units) >= 3 and fine(world), (world.units, world.wrong, world.said)


@pytest.mark.parametrize("n", range(len(ring.STARTS)))
def test_christmas_endless_by_touch(app, monkeypatch, n):
    """It waits until the game has put it down for the second time, votes, and finds out where that is."""
    world = PhoneChristmas(ring.STARTS[n], looks=LOOKS[n], light="fog", first=(ring.STARTS[n - 4], LOOKS[n - 2]), asks=12, begins=19, money=1500, income=120, caps=TWO)
    play(app, monkeypatch, world, 80)
    assert fine(world) and world.votes == [1] and any("knows this map: Christmas Endless" in text for _, text in world.said), (world.wrong, world.said)
    come_by = [ways_by(world, u) for u in world.units]
    assert min(come_by[:2]) >= 5 and sum(n >= 4 for n in come_by) >= 5, (come_by, world.said)


@pytest.mark.parametrize("turn, tilt", [(25, 2), (-30, 6), (0, 8), (90, 4), (170, 0)])
def test_goes_on_with_its_units_after_a_drag(app, monkeypatch, turn, tilt):
    """Your finger turns the camera and tilts it. After most drags none of its units are in sight, and nothing of the path."""
    world = play(app, monkeypatch, PhoneEndless(-42, money=1700, income=0, caps=TWO), 45)
    there, world.income, before = list(world.units), 120, sum(levels(world))
    finger(world, turn, tilt)
    play(app, monkeypatch, world, 60)
    assert len(there) >= 2 and any(u["level"] > 1 for u in there) and fine(world), (before, there, world.wrong, world.said)
    assert sum(levels(world)) >= before + 6, (levels(world), world.said)     # a tap can open the one behind it, too, and here all cost the same
    assert max(ends(world)) < 15, (ends(world), world.said)


# ---- the end of a run
def test_taps_sell_only_on_an_open_card(app, monkeypatch):
    world = PhoneEndless(-42)
    play(app, monkeypatch, world, 0.1)
    hands, done = world.runner.hands, list(world.bridge.done)

    def is_open():
        return app.vision.unit_card(app.bot.system.grab(world.bot.win)) is not None
    world.units = [{"x": -20.0, "z": 60.0, "slot": "2", "level": 1}]
    assert not hands.sell(is_open) and world.bridge.done == done and len(world.units) == 1
    world.selected = world.units[0]
    assert hands.sell(is_open) and not world.units and not world.wrong


def test_sells_every_unit_at_the_wave_you_chose(app, monkeypatch):
    """With taps on Sell. After that it places nothing any more, so that the run ends."""
    world = play(app, monkeypatch, PhoneEndless(-63, money=2600, income=150, caps=TWO), 60, endless_end=0)
    many = len(world.units)
    assert many >= 6 and not world.asked and fine(world), (world.units, world.said)
    world.bot.cfg["endless_end"], began = 1, world.now
    play(app, monkeypatch, world, 150, lambda: not world.units)
    assert not world.units and len(world.sold) == many and fine(world), (world.units, world.wrong, world.said)
    assert world.now - began < 8 * many, (world.now - began, many, world.said)
    play(app, monkeypatch, world, 15)
    assert not world.units and world.bot.stats["sold"] >= many / 2 and fine(world), (world.units, world.wrong, world.said)      # one isn't counted if a tap
    # at the same place then opens the unit behind it: that one could also be the same as before


class Named(PhoneEndless):
    """Above every card stands whose unit it is."""
    def __init__(self, vision, *args, **more):
        super().__init__(*args, **more)
        self.vision = vision

    def frame(self):
        img = super().frame()
        card = self.selected and self.vision.unit_card(img)
        if card:
            _, middle, _, y, w, h = card.buttons
            name = "Lily_Max" if self.selected.get("theirs") else "Blue_Fox99"
            shapes.owner(img, name, middle + 0.485 * w, y - 4.9 * h, min(0.41 * h, 3.61 * w / len(f"Owner: @{name}")))
        return img

    def more(self, many, **what):
        """So many units more, that it hasn't placed itself, where it can see them: the nearest places that are free."""
        new, (_, _, away, which), (right, far, _) = [], self.bot._in_sight(), self.bot.match.map.places()
        for i in which[away.argsort()]:
            x, z = float(right[i]) - self.YOU[0], self.YOU[1] - float(far[i])
            if len(new) < many and self.free((x, z)):
                new.append({"x": x, "z": z, "slot": "2", "level": 1, **what})
                self.units.append(new[-1])
        assert len(new) == many
        return new


def test_leaves_the_units_of_others_alone(app, monkeypatch):
    """Once its own ones are gone it looks all over the floor for some that you have placed yourself. A card there with another name is closed.
    Only while some of its own seem to be left it tries one of them, once, as on a PC: it could be wrong about its own name."""
    world = play(app, monkeypatch, Named(app.vision, -63, money=2600, income=200, caps=TWO), 60, endless_end=0)
    hers = world.more(3, theirs=True)
    world.bot.cfg["endless_end"] = 1
    play(app, monkeypatch, world, 600, lambda: world.bot.match.searches)
    assert world.units == hers and world.bot.match.theirs, (world.units, world.said)
    assert sum(bool(u.get("theirs")) for u in world.asked) <= 1 and fine(world), (world.asked, world.wrong, world.said)


def test_sells_those_you_have_placed_yourself(app, monkeypatch):
    """It doesn't know where they are."""
    world = play(app, monkeypatch, Named(app.vision, -63, money=2600, income=200, caps=TWO), 60, endless_end=0)
    world.more(2)
    world.bot.cfg["endless_end"] = 1
    play(app, monkeypatch, world, 600, lambda: not world.units)
    assert not world.units and fine(world), (world.units, world.wrong, world.said)


# ---- from one run to the next
class EndlessPage:
    """The page of Endless."""
    def __init__(self):
        self.now, self.page, self.size = 0.0, night_page.Endless((1561, 720), "the real one"), (1561, 720)

    def advance(self, seconds):
        self.now += seconds
        self.page.now = self.now

    def frame(self):
        return self.page.image()

    def on_tap(self, x, y):
        self.page.click(x, y)


@pytest.mark.parametrize("game", [1, 2])
def test_votes_for_its_game_of_endless(app, monkeypatch, game):
    """The night and the difficulty that were chosen don't matter there."""
    world = EndlessPage()
    play(app, monkeypatch, world, 20, lambda: world.page.voted, night={"game": game, "night": 3, "level": "Nightmare"})
    assert world.page.voted and world.page.voted["game"] == game, world.said


def votes():
    """What gets played, as Endless shows that: the box from a PC on a phone's page."""
    box = cv2.imread(str(ROOT / "tests" / "screens" / "votes_endless.jpg"))[318:401, 598:682]
    img = phone.shot("votes_game1").copy()
    img[348:425, 742:819] = cv2.resize(box, (77, 77), interpolation=cv2.INTER_AREA)
    return img


class Runs(Night, PhoneEndless):
    """With all there is between two runs. One is over once every unit is sold."""
    LONG = 1e9
    page = None

    def go(self, stage):
        super().go(stage)
        self.sold, self.played = [], [*getattr(self, "played", ()), *([self.page.voted] if stage == "votes" else ())]
        self.page = night_page.Endless(phone.SIZE, "the real one") if stage == "choose" else None

    def _step(self, dt):
        super()._step(dt)
        if self.page:
            self.page.now = self.now - self.since
            if self.page.voted:
                self.leaves = self.leaves or (self.now + 1, "votes")
        elif self.stage == "match" and self.sold and not self.units:
            self.leaves = self.leaves or (self.now + 5, "end")

    def frame(self):
        return self.page.image() if self.page else votes() if self.stage == "votes" else super().frame()

    def on_tap(self, x, y):
        if not self.page:
            super().on_tap(x, y)
        elif self.page.click(x, y) == "nothing":
            self.wrong.append(("choose", x, y))


def test_from_one_run_to_the_next(app, monkeypatch):
    """Votes, plays until the wave you chose, sells everything, presses Play Again, and begins anew."""
    world, night = Runs(-63, income=60, caps=TWO), {"game": 2, "night": 1, "level": "Easy"}
    play(app, monkeypatch, world, 400, lambda: world.stages.count("match") == 2 and world.units, night=night, endless_end=5)
    assert world.stages == ["choose", "votes", "match", "end", "choose", "votes", "match"] and fine(world), (world.stages, world.wrong, world.said)
    assert [one["game"] for one in world.played] == [2, 2] and world.units, (world.played, world.said)
    stats = world.bot.stats
    assert (stats["runs"], stats["wins"], stats["losses"]) == (1, 0, 0) and stats["best_wave"] >= 5, stats
