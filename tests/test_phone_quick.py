"""How much a phone gets done with the few pictures that Android gives it."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from test_phone_practice import Behind  # noqa: E402

NIGHT_1 = [(-3, 53), (19, 34), (-11, 16), (-30, 37)]
TWO = {**dict.fromkeys(PhoneMap.PRICES, 2), "1": 0, "4": 0}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def test_asks_only_about_places_that_it_may_get_to(app, monkeypatch):
    """Whether something of another app is on top of a place. It asked Android about all 300 for each unit, and only ever tries ten."""
    asked, covered = [], phone.Bridge.covered
    monkeypatch.setattr(phone.Bridge, "covered", lambda self, x, y: asked.append((x, y)) or covered(self, x, y))
    world = PhoneMap([NIGHT_1], money=1100, income=0, caps=TWO)
    play(app, monkeypatch, world, 40, lambda: len(world.units) == 1, slots=["2"])
    assert len(world.units) == 1 and not world.wrong and len(asked) < 80, (len(asked), world.said)


class BitByBit(PhoneMap):
    """The money that it shows is always on its way to what there really is, and needs a moment for that."""
    TAKES = 0.6

    def __init__(self, *what, **more):
        super().__init__(*what, **more)
        self.was = self.goal = self.money
        self.since = self.now

    def purse(self):
        real = super().purse()
        if real is not None and real != self.goal:
            self.was, self.goal, self.since = self._shown(), real, self.now
        return None if real is None else round(self._shown())

    def _shown(self):
        return self.was + (self.goal - self.was) * min(1, (self.now - self.since) / self.TAKES)


def built(world):
    return sorted(u["level"] for u in world.units) == [4] * 6


def test_with_enough_money_all_units_are_at_the_top_soon(app, monkeypatch):
    """Every picture takes a third of a second. So none is taken again that would only show the same."""
    world = PhoneMap([NIGHT_1], money=40000, income=30, caps=TWO)
    start = world.now
    play(app, monkeypatch, world, 75, lambda: built(world))
    assert built(world) and not world.wrong and not [text for _, text in world.said if "failed" in text], (world.units, world.wrong, world.said)
    assert world.now - start < 50, world.said
    assert [(u.slot, u.level) for u in world.bot.match.units] == [(u["slot"], u["level"]) for u in world.units], world.said


@pytest.mark.parametrize("takes", [0.3, 0.6, 0.9])
def test_a_game_that_counts_the_money_down_bit_by_bit(app, monkeypatch, takes):
    """Nobody has seen yet whether it does. Then the first picture with less money doesn't tell the price."""
    world = BitByBit([NIGHT_1], money=40000, income=0, caps=TWO)
    world.TAKES = takes
    play(app, monkeypatch, world, 100, lambda: built(world))
    assert built(world) and not world.wrong, (world.units, world.wrong, world.said)


class Deaf(PhoneMap):
    """Every other tap on Upgrade gets lost."""
    taps = 0

    def on_key(self, k):
        self.taps += k == "E"
        if k != "E" or self.taps % 2 == 0:
            super().on_key(k)


def test_taps_on_upgrade_that_get_lost(app, monkeypatch):
    """The card is open and there is enough money by far, so a second tap costs less than to open that card once more."""
    world = Deaf([NIGHT_1], money=40000, income=30, caps=TWO)
    opened, on_tap = [], world.on_tap
    world.on_tap = lambda x, y: (on_tap(x, y), opened.append(world.selected) if world.selected and not opened[-1:] == [world.selected] else None)
    play(app, monkeypatch, world, 100, lambda: built(world))
    said = [text for _, text in world.said]
    assert built(world) and not world.wrong, (world.units, world.wrong, said)
    assert said.count("the first tap on Upgrade did nothing, but the second one did") == 1 and world.bot.match.pushed == 0, said


class Rich(PhoneMap):
    """Late in a night as much money comes in as a level costs, before the next picture. The card says another price at every level, as in the game."""

    def on_key(self, k):
        had = self.money
        super().on_key(k)
        self.money = had if k == "E" else self.money

    def frame(self):
        img = super().frame()
        if self.selected and self.selected["level"] == 3:
            phone.priced(img, ["$ 2000"], *self.box("card_1200")[:2], self._size("card_1200"))
        return img


def test_sees_on_the_card_that_a_level_was_bought_when_the_money_does_not_tell(app, monkeypatch):
    """There is no less money than before. So it took the tap for one in vain, tapped a second time, and then the same unit at other places."""
    world = Rich([NIGHT_1], money=40000, income=30, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "2": 2, "3": 1})
    play(app, monkeypatch, world, 60, lambda: sorted(u["level"] for u in world.units) == [4] * 3, slots=["2", "3"])
    play(app, monkeypatch, world, 3)
    said = [text for _, text in world.said]
    assert sorted(u["level"] for u in world.units) == [4] * 3 and not world.wrong, (world.units, world.wrong, said)
    assert sorted(u.level for u in world.bot.match.units) == [4] * 3 and world.bot.match.ups == 9 and not world.bot.match.vain, said
    assert sum("for about $" in text for text in said) >= 6 and "the first tap on Upgrade did nothing, but the second one did" not in said, said


class LateCard(PhoneMap):
    """The money is gone first, and a moment later the unit's card shows what the next level costs."""
    LATE = 0.3

    def on_key(self, k):
        u, had = self.selected, self.selected and self.selected["level"]
        super().on_key(k)
        if k == "E" and u and u["level"] != had:
            u["had"], u["until"] = had, self.now + self.LATE

    def frame(self):
        u = self.selected
        if not u or self.now >= u.get("until", 0):
            return super().frame()
        real, u["level"] = u["level"], u["had"]
        try:
            return super().frame()
        finally:
            u["level"] = real


@pytest.mark.parametrize("late", [0.1, 0.3, 0.6, 0.8])
def test_a_card_that_shows_the_new_level_a_little_later(app, monkeypatch, late):
    """Nobody has seen yet whether it does. Then a unit at the top isn't clicked again and again because of what was on its card before."""
    world = LateCard([NIGHT_1], money=40000, income=30, caps=TWO)
    world.LATE = late
    play(app, monkeypatch, world, 100, lambda: built(world))
    assert built(world) and not world.wrong, (world.units, world.wrong, world.said)
    assert [(u.slot, u.level) for u in world.bot.match.units] == [(u["slot"], u["level"]) for u in world.units], world.said


def test_a_game_that_answers_every_tap_a_little_later(app, monkeypatch):
    """A picture takes a third of a second. With 0.3 each level took four then, about as long as in the logs of real phones. Two are enough."""
    world = Behind([NIGHT_1], money=40000, income=30, caps={**dict.fromkeys(PhoneMap.PRICES, 0), "2": 2, "3": 1})
    play(app, monkeypatch, world, 60, lambda: sorted(u["level"] for u in world.units) == [4] * 3, slots=["2", "3"])
    assert sorted(u["level"] for u in world.units) == [4] * 3 and not world.wrong, (world.units, world.wrong, world.said)
    levels = [(now, int(text.split("level ")[1].split()[0])) for now, text in world.said if "upgraded a" in text]
    next_one = [round(now - before, 1) for (before, was), (now, level) in zip(levels, levels[1:]) if level == was + 1]
    assert len(next_one) == 6 and max(next_one) < 1, (next_one, world.said)
