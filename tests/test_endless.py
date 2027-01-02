"""The map of Endless: finding where the camera stands on it, and what it does with that."""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import bot as B, endless  # noqa: E402
from looter.camera import Eye  # noqa: E402
from practice import Endless, Practice, at  # noqa: E402
from test_sides import go_on, play, turned, you_turn  # noqa: E402

SMALL, HIS = (801, 599), (958, 599)
SIZES = pytest.mark.parametrize("size", [SMALL, HIS, (1280, 720), (1920, 1009)], ids=["small", "half a screen", "medium", "large"])
SLOTS = {"endless_slots": ["1", "2"]}
UPRIGHT = (858, 1000)                                   # two of them side by side on one screen


def beside(view, world):
    """How many studs beside its real place the floor is with that view: the middle one of nine places in the picture."""
    eye, turn = Eye(math.degrees(world.down), world.back), math.radians(world.yaw)
    real = endless.View(world.YOU[0] - eye.behind * math.sin(turn), world.YOU[1] + eye.behind * math.cos(turn), turn, world.down, eye.high)
    places = *np.meshgrid((0.2, 0.5, 0.8), (0.4, 0.55, 0.7)), (world.h, world.w)
    return float(np.median(np.hypot(*np.subtract(view.on_map(*places), real.on_map(*places)))))


def off(view, world):
    """How far off the places on the map that are to be seen would be in the picture, as fractions of it, with that view."""
    out = []
    for x, z in ((0, 0), (6, 20), (0, 45.4), (30, 45.4), (0, 64.7), (0, 86.6), (30, 86.6), (0, 106.1), (-30, 106.1)):
        real = world.to_screen(x - world.YOU[0], 0, world.YOU[1] - z)
        if real and 0 < real[0] < world.w and 0 < real[1] < world.h:
            a, b, _ = view.on_screen(x, z, (world.h, world.w))
            out.append(max(abs(a - real[0] / world.w), abs(b - real[1] / world.h)))
    assert len(out) >= 4
    return float(max(out))


# ---- finding it
@SIZES
@pytest.mark.parametrize("yaw, down, back", [(-63, 22, 17), (-42, 27, 19), (-38, 24, 14), (-56, 18, 14), (10, 22, 16)])
def test_finds_where_the_camera_stands(size, yaw, down, back):
    world = Endless(yaw, size=size, down=down, back=back)
    view = endless.find(world.frame())
    assert view and view.fits > 0.85 and off(view, world) < 0.012, (view, view and off(view, world))


@pytest.mark.parametrize("size", [UPRIGHT, HIS, (1280, 720)], ids=["upright", "half a screen", "medium"])
@pytest.mark.parametrize("yaw", range(-168, 96, 24))
def test_finds_it_whichever_way_the_camera_looks_at_the_beginning(size, yaw):
    """The game always puts you in the same place. A tester's cameras looked back at the first door, in windows higher than wide: it
    didn't know the map there, and so all units stood where the enemies come in."""
    for down, back in ((26, 13), (19, 18)):
        world = Endless(yaw, size=size, down=down, back=back)
        view = endless.find(world.frame())
        assert view and beside(view, world) < 4, (down, back, view, view and beside(view, world))


@pytest.mark.parametrize("you", [(30, 96), (14, 104), (30, 108)])
def test_finds_it_after_you_walked_away_from_there(you):
    world = type("Walked", (Endless,), {"YOU": you})(-42)
    view = endless.find(world.frame())
    assert view and beside(view, world) < 1.5, (view, view and beside(view, world))


def test_finds_it_with_enemies_and_units_in_front():
    world = Endless(-50)
    world.units = [{"x": x, "z": z, "slot": "1", "level": 1} for x, z in ((-27, 60), (-15, 62), (-26, 40), (-10, 20), (-32, 12), (8, 14))]
    world.advance(30)
    view = endless.find(world.frame())
    assert view and off(view, world) < 0.02, (view, view and off(view, world))


@pytest.mark.parametrize("name", ["a", "b", "c"])
def test_finds_it_in_the_real_game(name):
    """Pictures of the real floor, without anybody on it."""
    img = cv2.imread(str(ROOT / "tests" / "path" / f"endless_{name}.png"))
    view = endless.find(img)
    assert view and view.fits > 0.85, view
    x, y, _ = view.on_screen(0, 0, img.shape)
    door = {"a": (0.91, 0.312), "b": (0.71, 0.233), "c": (0.82, 0.337)}[name]             # the exit
    assert np.hypot(x - door[0], y - door[1]) < 0.022, (x, y)


def test_does_not_find_it_on_another_map():
    assert endless.find(Practice([[at(-45, 45), at(-15, 20), at(40, 24)]]).frame()) is None
    assert endless.find(Practice([[at(-45, 45), at(-15, 20), at(40, 24)]], drawn=(200, 40, 60)).frame()) is None


def test_keeps_it_while_nothing_changes_and_notices_when_it_does():
    world = Endless(-42)
    view = endless.find(world.frame())
    world.advance(20)
    assert endless.find(world.frame(), view) is view
    world.yaw = -58
    other = endless.find(world.frame(), view)
    assert other is not view and off(other, world) < 0.02


def test_the_best_places_are_on_the_last_stretch():
    """Five ways lead there, and it is the same one from there on."""
    x, z, worth = endless.places()
    best = worth >= 0.9
    assert best.sum() >= 12 and z[best].max() < 48 and abs(x[best]).max() < 12
    assert worth[z > 110].max() < 0.5


# ---- playing on it
def ends(world):
    """How far each unit is from the stretch where all enemies come by, in the order they were placed."""
    return [round(world.to_the_exit(u)[0], 1) for u in world.units]


@SIZES
@pytest.mark.parametrize("yaw", [-63, -42])
def test_units_stand_where_all_enemies_come_by(monkeypatch, size, yaw):
    world = play(monkeypatch, Endless(yaw, money=600, income=60, size=size, caps=(8, 4)), 60, **SLOTS)
    assert len(world.units) >= 6 and max(ends(world)[:6]) < 10, (ends(world), world.said)
    assert world.lives > 95, (world.lives, world.said)


def test_later_units_do_not_stand_where_the_enemies_of_one_door_come_by(monkeypatch):
    """In a narrow window the first units soon hide half of the good places. Even those are much better than one at the way of a single door."""
    world = play(monkeypatch, Endless(13, money=4000, income=150, size=(858, 1000), caps=(6, 6, 6)), 60, endless_slots=["1", "2", "3"])
    x, z, worth = endless.places()
    stand = [float(worth[np.hypot(x - a, z - b).argmin()]) for a, b in (world.on_map(u["x"], u["z"]) for u in world.units)]
    assert len(stand) >= 8 and min(stand) > 0.25, stand


@pytest.mark.parametrize("down, back", [(18.5, 18), (29, 14)], ids=["flat", "steep"])
def test_the_map_tells_how_the_camera_stands(monkeypatch, down, back):
    """There is hardly anything on it that stands upright. And how large a unit is in the picture, and so where it is clicked, goes by
    how far the camera looks down, and how high it is."""
    world = Endless(-42, money=600, down=down, back=back)
    world.doors = 2
    play(monkeypatch, world, 5, **SLOTS)
    eye = world.bot.match.eye
    assert world.units and abs(eye.down - down) < 0.5 and abs(eye.back - back) < 1, (eye, world.said)
    assert f"looks down {eye.down:.3g} degrees\n" in world.bot.story()[0], world.bot.story()[0]


def test_the_first_unit_is_down_before_the_first_enemies(monkeypatch):
    world = play(monkeypatch, Endless(-42, money=600), 8, **SLOTS)
    assert world.units, world.said


@pytest.mark.parametrize("yaw, income", [(-42, 60), (-63, 60), (-56, 900)], ids=["in the middle", "at the edge", "no room left"])
def test_the_camera_stands_still(monkeypatch, yaw, income):
    """However much health the base loses, and also when no unit finds room any more."""
    world = play(monkeypatch, Endless(yaw, money=600, income=income, strong=False, size=HIS, caps=(30, 30)), 150, **SLOTS)
    assert world.lives < 50 and not turned(world), (turned(world), world.said)
    assert len(world.units) >= (7 if income < 100 else 20), (len(world.units), world.said)


def test_turns_when_it_has_most_of_it_beside_the_picture(monkeypatch):
    """In a narrow window. Once is enough, and then the first unit goes down."""
    world = play(monkeypatch, Endless(-72, money=600, size=SMALL), 12, **SLOTS)
    assert turned(world) == ["RIGHT"] and world.units and max(ends(world)) < 10, (turned(world), ends(world), world.said)


def test_waits_until_the_view_stands_still(monkeypatch):
    """At the beginning the game moves the camera."""
    world = play(monkeypatch, Endless(36, money=600), 0, **SLOTS)
    for yaw in range(30, -48, -4):
        world.yaw = yaw
        go_on(world, 0.1)
        assert not world.units and not turned(world), (yaw, world.said)
    go_on(world, 5)
    assert world.units and max(ends(world)) < 10, (ends(world), world.said)


def test_does_nothing_while_the_map_is_not_to_be_seen(monkeypatch):
    """A flash, or a page in front of it. It knows the map, so it doesn't look for another way at once."""
    world = play(monkeypatch, Endless(-42, money=5000, caps=(8, 4)), 6, **SLOTS)
    real, before = world.frame, len(world.hands.events)
    world.frame = lambda: np.full((720, 1280, 3), 235, np.uint8)
    go_on(world, 6)
    assert before and len(world.hands.events) == before
    world.frame = real
    go_on(world, 6)
    assert len(world.hands.events) > before


def test_takes_nearer_places_when_nothing_can_be_placed_that_far_away(monkeypatch):
    """It has to find a place in time, and without turning the camera."""
    world = play(monkeypatch, Endless(-42, money=900, income=40, blocked=[(-22, 79, 55)]), 25, **SLOTS)
    assert len(world.units) >= 3 and not turned(world), (len(world.units), turned(world), world.said)


@pytest.mark.parametrize("unread, blocked, seconds", [
    ("1", (), 3), ("13", (), 3), ("12", (), 6), ("123", (), 6), ("13", [(-22, 79, 55)], 8), ("2", [(-22, 79, 55)], 8),
    ("12", [(-22, 79, 55)], 15), ("123", [(-22, 79, 55)], 18)],
    ids=["the first", "two of them", "that of the cheap one, too", "none can be read", "far away nothing can stand", "only that of the cheap one, and far away "
         "nothing can stand", "two of them, and far away nothing can stand", "none can be read, and far away nothing can stand"])
def test_a_price_that_can_not_be_read_does_not_hold_up_the_first_unit(monkeypatch, unread, blocked, seconds):
    """Three accounts of a tester lost 26 runs in a row at wave 3, with nothing down. One of their units cost $13,000, which couldn't be read in windows as
    small as theirs. So they tried that one first, each time with $1,050, and as nothing stood there then they took nearer places and not another unit."""
    world = Endless(-42, money=1050, income=15, caps=(4, 4, 4), blocked=blocked)
    world.PRICES = {"1": 13000, "2": 600, "3": 5000}
    play(monkeypatch, world, 0, endless_slots=["1", "2", "3"])
    world.bot.prices.read = lambda img: {slot: None if slot in unread else price for slot, price in world.PRICES.items()}
    go_on(world, 60, until=lambda: world.units)
    assert world.units and world.units[0]["slot"] == "2" and world.now < seconds and world.bot.match.view, (world.now, world.units, world.said)


def test_keeps_the_map_when_the_game_takes_no_more_units(monkeypatch):
    """You press STOP in the middle, and START again. As many as can be stand there already then, which says nothing about how far away they can be placed."""
    world = Endless(-42, money=4000, income=100, caps=(4, 2))
    world.advance(60)
    world.units = [{"x": x - 22, "z": 99 - z, "slot": slot, "level": 1} for slot, x, z in
                   (("1", -8, 14), ("1", -8, 20), ("1", -8, 52), ("1", 8, 54), ("2", 8, 60), ("2", -8, 58))]
    play(monkeypatch, world, 100, **SLOTS)
    assert world.told and len(world.units) == 6 and world.bot.match.view and not turned(world), (turned(world), world.said)


def test_sells_all_units_at_the_end(monkeypatch):
    world = Endless(-63, money=900, income=120, caps=(8, 4), size=HIS)
    world.waves = None
    play(monkeypatch, world, 60, endless_end=0, **SLOTS)
    assert len(world.units) >= 6
    world.bot.cfg["endless_end"] = 1
    go_on(world, 60, until=lambda: not world.units)
    assert world.units == [], (len(world.units), world.said[-5:])


def test_finds_its_units_again_when_the_view_changes(monkeypatch):
    """The game turns the camera when the first wave comes, and you can do so any time."""
    world = Endless(-20, later=-48, money=700, income=150, caps=(4, 2))
    play(monkeypatch, world, 30, **SLOTS)
    before = sum(u["level"] for u in world.units)
    world.yaw += 22
    go_on(world, 60)
    after = sum(u["level"] for u in world.units)
    assert len(world.units) == 6 and after > before + 6 and after >= 20, (before, after, world.said)


def test_goes_on_with_its_units_after_the_map_was_not_to_be_seen(monkeypatch):
    """You walk around for a while. When the base loses health meanwhile it looks round, and so the camera stands differently when
    the map can be seen again."""
    world, find = Endless(money=900, income=30, caps=(5, 6), tough=3), endless.find
    play(monkeypatch, world, 0, **SLOTS)
    go_on(world, 40, look=0.4)
    old = world.units[:]
    monkeypatch.setattr(endless, "find", lambda *a: None)
    world.strong = False
    go_on(world, 25, look=0.4)
    monkeypatch.setattr(endless, "find", find)
    world.strong, world.income = True, 300
    go_on(world, 60, look=0.4)
    assert turned(world) and world.bot.match.view and world.bot.match.at, world.said
    assert sum(u["level"] > 1 for u in old) >= len(old) / 2, (old, world.said)


@pytest.mark.parametrize("yaw", [-159, 150, 102])
def test_turns_round_until_it_knows_where_it_is(monkeypatch, yaw):
    """The camera looks back at the first door, or at a wall. The first unit is down in time all the same, where all of them come by."""
    world = play(monkeypatch, Endless(yaw, money=600, income=40, size=UPRIGHT, down=26, back=13), 45, **SLOTS)
    assert len(world.units) >= 3 and max(ends(world)[:3]) < 10, (turned(world), ends(world), world.said)
    assert len(turned(world)) <= 5 and world.lives > 90, (turned(world), world.lives, world.said)


def test_a_report_says_where_it_thinks_it_is(monkeypatch):
    world = play(monkeypatch, Endless(-42, money=600, income=40), 8, **SLOTS)
    line = next(line for line in world.bot.story()[0].split("\n") if line.startswith("knows the map: "))
    assert line.startswith("knows the map: Endless, fits 0.9") and line.endswith(", you stand at 22 99, it looks -42 degrees round"), line


def test_plays_on_when_it_does_not_know_the_map(monkeypatch):
    """However often it turns the camera: you stand somewhere else."""
    monkeypatch.setattr(endless, "find", lambda *a: None)
    world = play(monkeypatch, Endless(-42, money=600, income=40), 60, **SLOTS)
    assert len(world.units) >= 3 and turned(world)[:5] == ["RIGHT"] * 5 and len(turned(world)) <= 9, (turned(world), world.said)
    assert next(when for when, said in world.said if "placed a unit" in said) < 18, world.said
    assert "knows the map: Endless, but can't see it, turned 5 times to find it" in world.bot.story()[0].split("\n")


# ---- a unit that only makes others stronger
class Shared(Endless):
    """Another account of yours plays the same run: its window is on the same server. It has six units on the best places."""
    wasted = 0                                          # clicks that opened one of those, which can't be upgraded from here

    def __init__(self, *turn, **more):
        super().__init__(*turn, **more)
        best, (x, z, worth) = [], endless.places()
        for i in np.argsort(-worth, kind="stable"):
            if len(best) < 6 and all(math.dist((x[i], z[i]), p) > 4 for p in best):
                best.append((float(x[i]), float(z[i])))
        self.match = B.Match(0.0, map=endless, slots={"1": B.Slot("1", 200, booster=False)}, units=[B.Unit(0, 0, "1", stands=p) for p in best])
        self.others, self.server, self.screen = (self,), "one", "match"       # for the bot this is the other account's as well
        self.units += [{"x": a - self.YOU[0], "z": self.YOU[1] - b, "slot": "their", "level": 1} for a, b in best]

    def on_key(self, k):
        if k != "E" or not self.selected or self.selected["slot"] != "their":
            super().on_key(k)

    def on_click(self):
        super().on_click()
        self.wasted += bool(self.selected and self.selected["slot"] == "their")


@pytest.mark.parametrize("yaw", [-63, -42, 13])
def test_keeps_clear_of_the_units_of_your_other_accounts(monkeypatch, yaw):
    """Two accounts in one run wanted the same places, and what they clicked were each other's units."""
    world = Shared(yaw, money=2000, income=120, caps=(6, 3))
    monkeypatch.setattr(B, "owner", lambda img, card: "their" if world.selected and world.selected["slot"] == "their" else None)
    monkeypatch.setattr(B.Bot, "_whose", lambda self, letters, sure=True: False if letters == "their" else None)
    play(monkeypatch, world, 100, **SLOTS)
    own = [u for u in world.units if u["slot"] != "their"]
    assert len(own) == 9 and sum(u["level"] for u in own) >= 27 and world.wasted <= 2, (own, world.wasted, world.said)


class Boosted(Endless):
    """The one for $1,000 hits nobody. It makes those around it stronger."""
    PRICES, BOOSTERS = {"1": 200, "2": 800, "3": 1000}, ("3",)


THREE = {"endless_slots": ["1", "2", "3"]}


def slots(world):
    return [u["slot"] for u in world.units]


@pytest.mark.parametrize("yaw", [-42, -63], ids=["in the middle", "at the edge"])
def test_a_booster_goes_to_the_units_near_the_exit(monkeypatch, yaw):
    """The last ones stand further back, where only some of the enemies come by. When its first place was hidden it went to those. And it waits
    with a place where it would hide a unit that still needs levels."""
    world = Boosted(yaw, money=600, income=150, caps=(8, 4, 2))
    play(monkeypatch, world, 140, until=lambda: slots(world).count("3") == 2, **THREE)
    mine = [u for u in world.units if u["slot"] == "3"]
    near = [u for u in world.units if u["slot"] != "3" and world.to_the_exit(u)[1] < 50]
    assert len(mine) == 2 and all(world.to_the_exit(u)[1] < 50 for u in mine), ([world.to_the_exit(u) for u in mine], world.said)
    assert np.mean([world.boosted(u) for u in near]) > 0.65 and world.between() >= 0.5, (world.between(), world.said)


def test_the_first_booster_goes_to_those_near_the_exit(monkeypatch):
    """There are three dear ones together further back. Not all of the enemies come by there."""
    world = Boosted(-63, money=600, income=400, caps=(8, 8, 1))
    play(monkeypatch, world, 80, until=lambda: "3" in slots(world), **THREE)
    far = [round(world.to_the_exit(u)[1]) for u in world.units if u["slot"] == "3"]
    assert far and far[0] < 50, (far, world.said)


def test_a_booster_comes_after_the_units_there_is_money_for(monkeypatch):
    """Endless brings so much money that it is worth it from the start. But then there is nobody to stand next to."""
    world = Boosted(-42, money=40000, caps=(5, 3, 2))
    play(monkeypatch, world, 60, until=lambda: slots(world).count("3") == 2, **THREE)
    assert slots(world) == ["2"] * 3 + ["1"] * 5 + ["3"] * 2 and world.between() > 0.5, (slots(world), world.said)


def test_a_booster_never_comes_first(monkeypatch):
    """There is enough for it, but not yet for one that hits somebody, and a lot was spent before."""
    world = Boosted(-42, money=1100, income=60, caps=(0, 4, 2))
    world.PRICES = {"1": 200, "2": 1500, "3": 1000}
    play(monkeypatch, world, 0, **THREE)
    go_on(world, 2, until=lambda: world.bot.match)
    world.bot.match.spent = 50000
    go_on(world, 20, until=lambda: world.units)
    assert slots(world) == ["2"], (slots(world), world.said)


def test_a_booster_is_sold_with_the_others_and_does_not_come_back(monkeypatch):
    world = Boosted(-63, money=5000, income=300, caps=(4, 2, 1), size=HIS)
    world.waves = None
    play(monkeypatch, world, 45, until=lambda: "3" in slots(world), endless_end=0, **THREE)
    assert "3" in slots(world), world.said
    world.bot.cfg["endless_end"] = 1
    go_on(world, 60, until=lambda: not world.units)
    assert not world.units and world.money > 1000, (slots(world), world.said[-5:])
    go_on(world, 15)
    assert not world.units, (slots(world), world.said[-5:])


def test_a_booster_alone_goes_near_the_exit_as_well(monkeypatch):
    """You can choose only that one. Then it doesn't wait for others."""
    world = play(monkeypatch, Boosted(-42, money=3000, caps=(0, 0, 2)), 12, endless_slots=["3"])
    assert slots(world) == ["3", "3"] and max(ends(world)) < 10, (slots(world), ends(world), world.said)


@pytest.mark.parametrize("by, tilt", [(25, 0), (110, 0), (180, 4), (-110, -3)])
def test_turns_back_when_you_have_turned_the_camera_with_the_mouse(monkeypatch, by, tilt):
    """Else it buys no more levels in that run: its units aren't in the picture any more."""
    world = play(monkeypatch, Endless(-20, money=1050, income=60, caps=(4, 2)), 40, **SLOTS)
    before, yaw = sum(u["level"] for u in world.units), world.yaw
    you_turn(world, by, tilt)
    world.income = 200
    go_on(world, 60)
    assert sum(u["level"] for u in world.units) >= 20, (before, world.said)
    assert abs((world.yaw - yaw + 180) % 360 - 180) <= 5


@pytest.mark.parametrize("x, z, by", [(6, 4, 0), (-15, 12, 120)])
def test_goes_on_with_its_units_when_you_have_walked_on(monkeypatch, x, z, by):
    world = play(monkeypatch, Endless(-20, money=1050, income=60, caps=(4, 2)), 40, **SLOTS)
    world.income = 200
    world.walk(x, z)
    you_turn(world, by)
    go_on(world, 60)
    assert max(world.off(world.bot.match.units)) < 20 and sum(u["level"] for u in world.units) >= 20, (world.off(world.bot.match.units), world.said)


def test_the_camera_stays_when_you_have_only_used_the_mouse(monkeypatch):
    world = play(monkeypatch, Endless(-20, money=1050, income=60, caps=(4, 2)), 40, **SLOTS)
    yaw = world.yaw
    for _ in range(6):
        you_turn(world)
        go_on(world, 4)
    assert world.yaw == yaw
