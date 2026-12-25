"""Whole matches on a phone, played on the small 3D map in practice.py by touch, with three pictures a second."""
import sys
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from practice import at  # noqa: E402

FRONT, BACK, RIGHT = [at(-45, 45), at(-15, 20), at(40, 24)], [at(140, 42), at(185, 18), at(225, 40)], [at(80, 42), at(105, 18), at(140, 40)]
NIGHT_1 = [(-3, 53), (19, 34), (-11, 16), (-30, 37)]     # Game 1, Night 1 from above, as far as one can see it
RED, ORANGE, BLUE = (28, 24, 145), (12, 84, 170), (170, 120, 20)
TWO = {**dict.fromkeys(PhoneMap.PRICES, 2), "1": 0, "4": 0}                # so many of each unit can stand there


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def fine(world):
    """Nothing was tapped that shouldn't have been, and nothing failed."""
    return not world.wrong and not [text for _, text in world.said if "failed" in text]


def levels(world):
    return sorted(u["level"] for u in world.units)


def test_a_night_by_touch(app, monkeypatch):
    world = play(app, monkeypatch, PhoneMap([NIGHT_1], money=1500, income=180, caps=TWO), 200)
    assert fine(world), (world.wrong, world.said)
    assert levels(world) == [4] * 6 and world.covered(0) and world.lives >= 97, (world.units, world.lives, world.said)
    known = world.bot.match.units
    assert [(u.slot, u.level) for u in known] == [(u["slot"], u["level"]) for u in world.units], world.said
    assert world.speed == "1.5x" and not world.swiped


def test_finds_the_other_side_by_swiping(app, monkeypatch):
    """And comes back so well that it can click the units there."""
    world = play(app, monkeypatch, PhoneMap([FRONT, RIGHT], money=1500, income=170, caps=TWO), 200)
    assert fine(world), (world.wrong, world.said)
    assert world.covered(0) and world.covered(1) and world.lives > 85 and world.lost_at[-1] < 60, (world.lives, world.lost_at, world.said)
    off = (world.yaw - 72 * world.bot.match.at + 36) % 72 - 36
    assert abs(off) <= 2 and world.bot.stats["upgrades"] > 6, (off, world.said)


@pytest.mark.parametrize("far", [1.3, 0.75, -1.0], ids=["further", "less far", "the other way"])
def test_a_phone_on_which_a_swipe_turns_it_otherwise(app, monkeypatch, far):
    """Nobody has measured that on another one than the Galaxy A55."""
    world = play(app, monkeypatch, PhoneMap([FRONT, BACK], money=1500, income=70, far=far), 90)
    assert fine(world) and world.covered(0) and world.covered(1) and world.lives > 75, (world.lives, world.wrong, world.said)


@pytest.mark.parametrize("angle", [75, 150, -100])
def test_christmas_turns_to_the_path_before_anybody_walks_on_it(app, monkeypatch, angle):
    path = [at(angle - 45, 45), at(angle - 12, 22), at(angle + 30, 26), at(angle + 40, 50)]
    world = PhoneMap([path], money=600, drawn=ORANGE)
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=True)
    assert fine(world) and world.now - 8 < 7 and world.covered(0), (world.now, world.yaw, world.said)


@pytest.mark.parametrize("colour", [RED, BLUE], ids=["red", "blue"])
def test_christmas_stays_where_the_path_is(app, monkeypatch, colour):
    world = PhoneMap([NIGHT_1], money=600, income=60, drawn=colour)
    play(app, monkeypatch, world, 70, christmas=True)
    assert fine(world) and len(world.units) >= 5 and not world.swiped and world.lives >= 97, (world.units, world.swiped, world.said)


@pytest.mark.parametrize("size, point, side", [((1280, 720), 2.0, 0), ((1600, 720), 2.33, 50), ((1680, 720), 1.6, 60), ((1561, 720), 1.33, 30)],
                         ids=["16 to 9", "20 to 9", "21 to 9", "many small points"])
def test_other_phones(app, monkeypatch, size, point, side):
    world = play(app, monkeypatch, PhoneMap([FRONT, RIGHT], money=1500, income=70, size=size, point=point, side=side), 80)
    assert fine(world) and world.covered(0) and world.covered(1) and len(world.units) >= 8, (world.wrong, world.units, world.said)


@pytest.mark.parametrize("slow, least", [(0.3, 6), (1.0, 4)], ids=["slow", "very slow"])
def test_a_slow_phone(app, monkeypatch, slow, least):
    """So long it takes to read a picture. Still the first units are down before wave 4."""
    world = PhoneMap([NIGHT_1], money=1500, income=60)
    play(app, monkeypatch, world, 60, lambda: world.wave >= 4, slow=slow)
    assert fine(world) and len(world.units) >= least and world.lives >= 90, (world.wrong, world.lives, world.units, world.said)


def test_a_bubble_of_a_chat_over_the_map(app, monkeypatch):
    """Not one tap goes there (the bridge minds that), and the night goes on beside it."""
    world = PhoneMap([FRONT, RIGHT], money=1500, income=180, caps=TWO)
    def until():
        world.bridge.above = [(900, 300, 1500, 900)] if world.now > 101 else []
    play(app, monkeypatch, world, 90, until)
    assert fine(world) and len(world.units) >= 5 and world.covered(0) and world.covered(1), (world.units, world.wrong, world.said)


class Sticker(PhoneMap):
    """Something black lies on the price of one unit all the time."""
    ON = "5"

    def frame(self):
        img = super().frame()
        x, y, w, h = self.box("bar")
        left = x + round((19 + 84.5 * (int(self.ON) - 1)) * w / 461)
        img[y + h * 2 // 3:, left:left + round(84.5 * w / 461)] = 0
        return img


@pytest.mark.parametrize("seen", [False, True], ids=["price hidden", "nothing to be seen"])
def test_a_unit_that_something_lies_on_does_not_hold_up_the_others(app, monkeypatch, seen):
    """The bubble of a chat, for example. That unit is the dearest one there is money for."""
    world = (PhoneMap if seen else Sticker)([NIGHT_1], money=1500, income=90)
    def until():
        world.bridge.above = [(920, 620, 1000, 700)] if seen else []
    play(app, monkeypatch, world, 40, until)
    assert fine(world) and len(world.units) >= 6 and {u["slot"] for u in world.units} == {"2", "3"}, (world.units, world.wrong, world.said)
    assert max(sum("slot 5" in text for _, text in world.said), 1) == 1, world.said
    assert not [at for _, at in world.said if "waits" in at], world.said


def test_puts_a_unit_back_that_can_not_be_seen_any_more(app, monkeypatch):
    """Then it takes another one instead, and puts that back."""
    world = Sticker([NIGHT_1], money=1500, income=90)
    play(app, monkeypatch, world, 0.5)
    world.holding, hands = "5", world.runner.hands
    hands.slot, hands.holds = "5", True
    app.android.grab()
    hands.focus(app.android.GAME.hwnd), hands.key("Q")
    assert world.holding is None and not hands.holds


def test_you_play_a_little_yourself(app, monkeypatch):
    """You touch the screen while it holds a unit. It waits until you are done, and no unit stays in hand."""
    world = PhoneMap([NIGHT_1], money=1500, income=60)
    play(app, monkeypatch, world, 60, lambda: world.holding)
    taps, world.bridge.yours, touched = len(world.bridge.done), world.now, world.now
    play(app, monkeypatch, world, 4.8)
    assert len(world.bridge.done) <= taps + 1, world.bridge.done[taps:]               # one may have been on its way already
    play(app, monkeypatch, world, 40)
    assert fine(world) and world.units and world.now - touched > 40, world.said


# ---- from one night to the next
class Night(PhoneMap):
    """With all there is between two nights, from real pictures: the page for picking one, the votes, and the end screen. A match is
    over after so many seconds."""
    LONG = 40

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.stages = []
        self.go("choose")

    def go(self, stage):
        self.stages.append(stage)
        self.stage, self.since, self.level, self.night, self.leaves = stage, self.now, "Easy", None, None
        if stage == "match":
            self.units, self.enemies, self.money, self.speed, self.holding, self.selected = [], [], 1500, "1x", None, None

    def _step(self, dt):
        there = self.now - self.since
        self.born = max(self.born, self.since + 6)                                # so nobody comes before the first wave
        super()._step(dt)
        self.wave = 0 if there < 8 else 1 + int(there - 8) // 15
        if self.leaves and self.now > self.leaves[0]:
            self.go(self.leaves[1])
        elif self.stage == "votes" and there > 4:
            self.go("match")
        elif self.stage == "match" and there > self.LONG:
            self.go("end")

    def frame(self):
        if self.stage == "match":
            return super().frame()
        if self.stage != "choose":
            return cv2.resize(phone.shot({"votes": "votes_game1", "end": "end_lost"}[self.stage]), (self.w, self.h))
        img, other = (phone.shot(name) for name in (("choose_vote", "choose") if self.night else ("choose", "choose_vote")))
        if self.level != ("Nightmare" if self.night else "Easy"):
            img[484:516, 990:1172] = other[484:516, 990:1172]
        return img

    def on_tap(self, x, y):
        hit = lambda at, wide, high: abs(x - at[0]) <= wide / 2 and abs(y - at[1]) <= high / 2
        if self.stage == "match":
            super().on_tap(x, y)
        elif self.stage == "choose" and hit((1003, 500), 30, 34) and self.level == "Easy":
            self.level = "Nightmare"
        elif self.stage == "choose" and hit((1082, 281), 178, 24):
            self.night = 1
        elif self.stage == "choose" and hit((1082, 547), 122, 46) and self.night:
            self.leaves = self.leaves or (self.now + 1, "votes")
        elif self.stage == "end" and hit((672, 614), 166, 36):
            self.leaves = self.leaves or (self.now + 2, "choose")
        else:
            self.wrong.append((self.stage, x, y))


def test_from_the_night_page_to_play_again(app, monkeypatch):
    world, night = Night([NIGHT_1], income=60), {"game": 1, "night": 1, "level": "Nightmare"}
    play(app, monkeypatch, world, 150, lambda: world.stages.count("match") == 2 and world.units, night=night)
    said = [text for _, text in world.said]
    assert fine(world) and world.stages == ["choose", "votes", "match", "end", "choose", "votes", "match"], (world.stages, world.wrong, world.said)
    assert said.count("playing Game 1, Night 1, Nightmare") == 2 and [text for text in said if text.startswith("lost, playing again (0 won, 1 lost)")], said
    assert world.units and world.bot.stats["placed"] > 3
