"""What costs a night on a real phone: a game that hangs, touches that get lost, a view that isn't the right one."""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from test_phone_maps import BACK, FRONT, PhoneNight, known  # noqa: E402
from test_phone_practice import NIGHT_1, TWO, stand  # noqa: E402
from test_maps import START  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


# ---- OpenCV on the processor of a phone
def test_a_unit_that_looks_like_a_tiny_card_doesnt_end_the_app(app):
    """A unit in hand is green all over. Beside something blue and something red that looked like a card, and inside the frame of its button only
    one column of pixels was left (a Galaxy S24 Ultra, after half an hour of Christmas Endless)."""
    img = np.full((720, 1560, 3), 40, np.uint8)
    for x, colour in (700, (0, 200, 0)), (713, (230, 150, 0)), (726, (0, 0, 230)):
        img[300:312, x:x + 11] = colour
    assert app.vision.unit_card(img).upgrade == (700, 300, 11, 12)


@pytest.mark.parametrize("many", [1, 3])
def test_what_is_one_pixel_wide_doesnt_end_the_app(app, many):
    """And it comes out the same as in the middle of a wider one that is the same in every column."""
    dots = np.random.default_rng(many).integers(0, 2, (40, 1, many)[:2 + (many > 1)], np.uint8)
    wide, box, round_one = np.repeat(dots, 9, axis=1), np.ones((3, 3), np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    for kernel in box, round_one:
        for do in (lambda it: cv2.dilate(it, kernel), lambda it: cv2.erode(it, kernel), lambda it: cv2.dilate(it, kernel, iterations=2),
                   lambda it: cv2.morphologyEx(it, cv2.MORPH_CLOSE, kernel), lambda it: cv2.morphologyEx(it, cv2.MORPH_OPEN, kernel)):
            assert do(dots).shape[:2] == (40, 1) and (do(dots).reshape(40, -1) == do(wide)[:, 4].reshape(40, -1)).all()


# ---- Confirm
class LosesConfirm(PhoneNight):
    """So many taps on Confirm get lost one after the other, once a unit is down."""
    lose, lost = 4, 0

    def on_tap(self, x, y):
        if self.holding and self.units and self.lost < self.lose and self.hits("confirm", x, y):
            self.lost += 1
        else:
            super().on_tap(x, y)


def test_a_slot_is_not_full_because_taps_on_confirm_got_lost(app, monkeypatch):
    """Two tries in vain, and that slot was left alone for the whole match, and in the next one it kept no money for it."""
    world = LosesConfirm(known(app, "Game 1, Night 1"), money=2000, income=30)
    play(app, monkeypatch, world, 50, lambda: len(world.units) >= 3, slots=["2"], upgrade=False)
    assert world.lost == 4 and len(world.units) >= 3 and not world.bot.limits and not world.wrong, (world.units, world.bot.limits, world.said)


def test_a_unit_is_noted_where_it_stands_when_a_tap_on_confirm_got_lost(app, monkeypatch):
    """With the unit still in hand it went on to the next place, without a tap there. Then it tapped Confirm once more, so the unit stood at the
    first place, and was noted at the second one."""
    world = LosesConfirm(known(app, "Game 1, Night 1"), money=2000, income=30)
    world.lose = 1
    play(app, monkeypatch, world, 20, lambda: len(world.units) >= 3, slots=["2"], upgrade=False)
    off = [math.dist((k.fx * world.w, k.fy * world.h), world.to_screen(u["x"], 0, u["z"])[:2]) for k, u in zip(world.bot.match.units, world.units)]
    assert world.lost == 1 and len(off) >= 3 and max(off) < 10, (off, world.said)


class LosesStick(PhoneNight):
    """Roblox's thumbstick rests on Confirm, and one of the two touches gets lost that move it away and the unit in hand back to its spot."""
    at, lose, lost = (), 0, 0

    def on_tap(self, x, y):
        if self.lost or self.resting and not self.near(x, y):
            return super().on_tap(x, y)
        if self.lose:
            self.lose -= 1
            return super().on_tap(x, y)
        self.lost += 1

    def near(self, x, y):
        return math.dist((x, y), self.at) < 3


def with_stick(app, monkeypatch, lose, seconds):
    world = LosesStick(known(app, "Game 1, Night 1"), money=1500, income=0, resting=True)
    world.at, world.lose = [part * size for part, size in zip(app.touch.STICK, (world.w, world.h))], lose
    return play(app, monkeypatch, world, seconds, lambda: world.units)


def test_moves_the_thumbstick_away_from_confirm_although_a_touch_got_lost(app, monkeypatch):
    """It tried that only once in a match, and saw no Confirm after that. So the first unit stood after 25 seconds instead of 4, when it had come to
    a spot on the left."""
    world = with_stick(app, monkeypatch, 0, 30)
    assert world.lost and world.units and world.now < 13 and not world.wrong, (world.now, world.lost, world.wrong, world.said)


def test_the_unit_is_back_at_its_spot_after_that_although_a_touch_got_lost(app, monkeypatch):
    """Else it stood where the thumbstick had been, 23 studs beside the path, and its levels were bought in vain where it had to be."""
    world = with_stick(app, monkeypatch, 1, 15)
    unit, noted = world.units[0], world.bot.match.units[0]
    off = math.dist((noted.fx * world.w, noted.fy * world.h), world.to_screen(unit["x"], 0, unit["z"])[:2])
    assert world.lost and off < 10 and world.away(unit) < 10, (off, world.away(unit))


class Behind(PhoneNight):
    """A small window of another app, like a bubble with a message in it, lies on Confirm for half a minute."""
    WINDOW = 215, 606, 392, 690

    def _step(self, dt):
        super()._step(dt)
        if hasattr(self, "bridge"):
            self.bridge.above = [self.WINDOW] if self.now < 30 else []

    def frame(self):
        img, (x0, y0, x1, y1) = super().frame(), self.WINDOW
        if self.now < 30:
            img[y0:y1, x0:x1], img[y0:y0 + 18, x0:x1] = (250, 246, 244), (120, 60, 20)
            for y in range(y0 + 32, y1 - 8, 20):
                for x in range(x0 + 10, x1 - 40, 44):
                    img[y:y + 7, x:x + 33] = 90          # a word
        return img


@pytest.mark.parametrize("name", ["Game 2, Night 1", "Christmas 1-1", "Game 1, Night 2"])
def test_a_unit_in_hand_does_not_stand_there_because_confirm_can_not_be_seen(app, monkeypatch, name):
    """No Confirm meant that the tap on it was right. So it believed in a unit that was never there, and that place of the slot was gone for the
    match. The log said that it was placed, and the bar never said that none can be."""
    world = Behind(known(app, name), 0, money=1500, income=30)
    play(app, monkeypatch, world, 60, lambda: world.units, christmas=name.startswith("Christmas"))
    assert 0 < len(world.units) == len(world.bot.match.units), [text for _, text in world.said if "placed" in text]
    assert any("no unit could be placed" in text for _, text in world.said), world.said


# ---- a slot
class LosesSlot(PhoneMap):
    """The first tap on a slot gets lost, so nothing is in its hand. after: the taps on the floor and on a card after that"""
    lost, after = 0, ()

    def _take(self, slot, x, y):
        self.lost += 1
        if self.lost > 1:
            super()._take(slot, x, y)

    def on_tap(self, x, y):
        if self.lost == 1 and not self.hits("bar", x, y):
            self.after = *self.after, (round(x), round(y))
        super().on_tap(x, y)


def test_taps_nothing_on_the_card_that_opens_when_nothing_is_in_its_hand(app, monkeypatch):
    """Instead of the unit in hand the card of another one came, and that looked like red. So it tapped all ten spots behind that card: there is Sell."""
    world = play(app, monkeypatch, LosesSlot([NIGHT_1], money=0), 3, slots=[])
    spots = [(x, y) for x in (0.07, 0.12, 0.17, 0.22) for y in (0.61, 0.5, 0.74)]
    x, z = world.to_floor(spots[0][0] * world.w, (spots[0][1] + 0.03) * world.h)
    stand(app, world, (x, z))
    world.money, bot = 2000, world.bot
    bot._place(world.runner.hands, bot._slot("2"), spots, 2000, world.now, len(spots))
    assert world.lost == 1 and world.after and not world.wrong, (world.after, world.wrong)


# ---- a game that hangs
class Hangs(PhoneNight):
    """From one moment to another the game hangs: its picture stands still, and no touch does anything."""
    hangs, kept = (0, 14), None

    def hung(self):
        return self.hangs[0] <= self.now < self.hangs[1]

    def on_swipe(self, *way):
        if not self.hung():
            super().on_swipe(*way)

    def on_tap(self, x, y):
        if not self.hung():
            super().on_tap(x, y)

    def frame(self):
        if self.kept is None or not self.hung():
            self.kept = super().frame()
        return self.kept.copy()


def hangs(app, monkeypatch, name, looks, when, seconds, until):
    """A night on that map which the votes have told, with the camera looking there when it begins."""
    one = known(app, name)
    christmas, *plays = one.nights[0]
    world = Hangs(one, looks - START[name], money=600, income=30, reach=12)
    world.hangs = when
    play(app, monkeypatch, world, 0.05, christmas=christmas)
    world.bot.plays = tuple(plays)
    return play(app, monkeypatch, world, seconds, lambda: until(world), christmas=christmas)


@pytest.mark.parametrize("name, looks", [("Game 1, Night 1", 150), ("Game 1, Night 2", 185)])
def test_a_long_hang_at_the_beginning_does_not_cost_the_map(app, monkeypatch, name, looks):
    """All its turns to look for the map came to nothing while the game hung for 14 seconds. So it had none left after that, and the first unit
    stood 20 seconds after the hang, somewhere where it saw enemies."""
    world = hangs(app, monkeypatch, name, looks, (0, 14), 60, lambda world: world.units)
    assert world.bot.match.view and world.units and world.now < 14 + 15 and world.away(world.units[0]) < 10, (world.now, world.swiped, world.said)


def test_a_hang_does_not_cost_the_turn_to_the_best_places(app, monkeypatch):
    """It knew the map already, and three turns to where most of the good places are came to nothing. So it stayed where three of them were in sight."""
    world = hangs(app, monkeypatch, "Game 2, Night 1", START["Game 2, Night 1"] - 60, (1.2, 12), 30, lambda world: world.units)
    enough, many = world.bot._shows(world.bot.match.view)
    assert world.units and enough and many > 30, (many, world.swiped, world.said)


# ---- a swipe that gets lost
class LosesSwipe(PhoneMap):
    """These swipes get lost, counted from 0."""
    lost, count = (), 0

    def on_swipe(self, *way):
        self.count += 1
        if self.count - 1 not in self.lost:
            super().on_swipe(*way)


@pytest.mark.parametrize("lost", [(0,), (0, 1)], ids=["one", "two in a row"])
def test_turns_to_the_enemies_although_a_swipe_got_lost(app, monkeypatch, lost):
    """After the first one that did nothing it believed for the whole match that the camera can't be turned. Its units stood 40 studs beside the path."""
    world = LosesSwipe([BACK], money=1500, income=60, caps=TWO)
    world.lost = lost
    play(app, monkeypatch, world, 45, lambda: len(world.units) > 1, turn=1.0)
    assert len(world.units) > 1 and not world.bot.match.stuck and max(map(world.away, world.units)) < 15, (list(map(world.away, world.units)), world.said)


def test_reads_its_money_again_although_a_swipe_got_lost(app, monkeypatch):
    """Where the money can't be read it turns the camera a little. That one got lost, and it did nothing more until the night was over."""
    world = LosesSwipe([NIGHT_1], money=1500, income=60, caps=TWO)
    play(app, monkeypatch, world, 30, lambda: len(world.units) > 1, turn=1.0)
    world.lost, world.hidden, had = (world.count,), (world.yaw - 10, world.yaw + 10), len(world.units)
    play(app, monkeypatch, world, 40, lambda: len(world.units) > had + 1)
    assert len(world.units) > had + 1, (world.swiped, world.said)


def test_finds_its_units_again_although_the_swipe_back_to_them_got_lost(app, monkeypatch):
    """Only the very first one to another side was looked at. After any other it believed that it was there, and tapped its units where none of them was."""
    world = LosesSwipe([FRONT], money=1500, income=60, caps=TWO)
    play(app, monkeypatch, world, 20, lambda: len(world.units) > 1, turn=1.0)
    bot, looked = world.bot, world.yaw
    bot._face(world.runner.hands, 2)
    world.lost = (world.count,)
    for _ in range(3):
        bot.observe()
        if bot.match.at != 0:
            bot._face(world.runner.hands, 0)
    assert bot.match.at == 0 and abs(world.yaw - looked) < 3, (world.yaw - looked, world.swiped)
    off = [math.dist((k.fx * world.w, k.fy * world.h), world.to_screen(u["x"], 0, u["z"])[:2]) for k, u in zip(bot.match.units, world.units)]
    assert len(off) > 1 and max(off) < 10, off


class Crowded(PhoneNight):
    """From some moment on the chat and the list of players are both open, and look like none that the macro knows. They stay where they are."""
    crowded = False

    def frame(self):
        img = super().frame()
        if self.crowded:
            h, w = img.shape[:2]
            chatting(img)[round(0.15 * h):round(0.5 * h), round(0.76 * w):round(0.99 * w)] //= 3
            for i in range(8):
                cv2.putText(img, f"Player {i * 991}   {i * 13}", (round(0.77 * w), round((0.2 + 0.04 * i) * h)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (240, 240, 240), 2)
        return img


def test_a_turn_to_another_side_counts_although_much_of_the_screen_stays(app, monkeypatch):
    """Else it would turn once more, and once more, and then tap its units where none of them is."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = Crowded(known(app, "Game 1, Night 1"), money=1500, income=60, caps=TWO)
    play(app, monkeypatch, world, 30, lambda: len(world.units) > 1, turn=1.0)
    bot, looked = world.bot, world.yaw
    bot._face(world.runner.hands, 2)
    world.crowded, before = True, len(world.swiped)
    bot.frame = app.system.grab(bot.win)
    bot._face(world.runner.hands, 0)
    assert len(world.swiped) > before and bot.match.at == 0 and abs(world.yaw - looked) < 5, (world.yaw - looked, world.swiped, bot.match.unmoved)


class ShowsLate(PhoneMap):
    """A swipe turns the camera only so many seconds after it: the phone is slow, and its picture was half a second old already."""
    shows, due = 0.9, ()

    def on_swipe(self, *way):
        self.due = *self.due, (self.now + self.shows, way)

    def _step(self, dt):
        super()._step(dt)
        while self.due and self.now >= self.due[0][0]:
            (_, way), self.due = self.due[0], self.due[1:]
            super().on_swipe(*way)


def test_a_swipe_that_shows_late_is_not_a_lost_one(app, monkeypatch):
    """After the first one it believed that the camera can't be turned, and that stood somewhere else by then than it thought."""
    world = ShowsLate([BACK], money=1500, income=60, caps=TWO)
    play(app, monkeypatch, world, 45, lambda: len(world.units) > 1, turn=1.0)
    off = [math.dist((k.fx * world.w, k.fy * world.h), world.to_screen(u["x"], 0, u["z"])[:2]) for k, u in zip(world.bot.match.units, world.units)]
    assert len(off) > 1 and max(off) < 10 and max(map(world.away, world.units)) < 15, (off, list(map(world.away, world.units)), world.said)
    assert not world.bot.match.stuck and abs(world.bot.match.facing - sum(angle for angle, _, _ in world.swiped)) < 1, (world.swiped, world.said)


# ---- where the camera stands
@pytest.mark.parametrize("many", [0, 25], ids=["", "with units and enemies in front"])
@pytest.mark.parametrize("name", ["start_game1", "no_money", "calm", "start_christmas"])
def test_knows_on_a_real_picture_that_the_camera_has_not_moved(app, monkeypatch, name, many):
    """Up to there Roblox's chat can reach, and that was left out also while it was closed. So of 180 things on the first picture 8 were left to compare,
    and any other direction that fitted better was believed."""
    world = play(app, monkeypatch, PhoneMap([FRONT]), 0.4)
    img, chance = phone.shot(name), np.random.default_rng(1)
    img = cv2.resize(img, (round(img.shape[1] * 720 / img.shape[0]), 720), interpolation=cv2.INTER_AREA)
    later = img.copy()
    for x, y in chance.uniform((0.05, 0.35), (0.95, 0.8), (many, 2)) * img.shape[1::-1]:
        high = int(0.05 * 720 + 0.12 * (y - 0.25 * 720))
        cv2.rectangle(later, (int(x) - high // 3, int(y) - high), (int(x) + high // 3, int(y)), chance.integers(0, 255, 3).tolist(), -1)
    later = np.clip(later + chance.normal(0, 3, later.shape), 0, 255).astype(np.uint8)
    app.layout.fit(img)
    sights = []
    for world.bot.frame in img, later:
        sights.append(world.bot._sight())
    assert sights[0].stays(sights[1]), [len(sight.things[0]) for sight in sights]


def chatting(img):
    """The same picture with the chat open, full of what others have written. Its button looks like none that the macro knows."""
    h, w = img.shape[:2]
    img[round(0.15 * h):round(0.64 * h), round(0.03 * w):round(0.41 * w)] //= 3
    for i in range(14):
        cv2.putText(img, f"[Player {i * 37}]: gg wp anyone {i}? {i * 7919}", (round(0.04 * w), round((0.2 + 0.032 * i) * h)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.65, (240, 240, 240), 2)
    return img


@pytest.mark.parametrize("name", ["Game 1, Night 1", "Christmas 1-1", "Game 2, Night 1"])
def test_an_open_chat_that_it_does_not_see_hides_no_turn_of_the_camera(app, monkeypatch, name):
    """The chat stays where it is, so what is there alone says nothing."""
    world = play(app, monkeypatch, PhoneNight(known(app, name)), 2)
    bot, sights = world.bot, {}
    for turn in 0, 4, 12, -25, 72, 144, 0.0001:
        world.yaw += turn
        bot.frame = chatting(world.frame())
        sights[turn] = bot._sight()
        world.yaw -= turn
    assert [turn for turn, sight in sights.items() if sights[0].stays(sight)] == [0, 0.0001], [len(sight.things[0]) for sight in sights.values()]


# ---- cards above a unit
def card_above(size, most=False):
    """A card as a PC shows it right above a unit, so many times as large, with that green button."""
    body, row = (cv2.imread(str(ROOT / "tests" / part)) for part in ("open_cards/hits.png", f"unit_cards/{'max' if most else '1200'}.png"))
    body[80:102, 9:73] = row[11:33, 10:74] if most else row[12:34, 10:74]           # its frame begins there
    return cv2.resize(body, None, fx=size, fy=size, interpolation=cv2.INTER_CUBIC if size > 1 else cv2.INTER_AREA)


class CardAbove(PhoneMap):
    """The game shows the card of a unit right above it, as large as on a PC: its middle button is 2.85 studs wide there."""
    UPGRADES = {"2": (1200, 1200, 1200)}                # its picture of a card only has that price

    def _place(self):
        """(x, y) where the picture of the open card begins, and how large it is."""
        u = self.selected
        (x, y, _), stud = self.to_screen(u["x"], 0, u["z"]), self._box(u["x"], u["z"], 5, 2)[1]
        size = 2.85 * stud / 64
        return x + 0.7 * stud - 107 * size, y - 5.4 * stud - 91 * size, size

    def frame(self):
        u, self.selected = self.selected, None
        img, self.selected = super().frame(), u
        if u:
            left, top, size = self._place()
            card, x, y = card_above(size, u["level"] == 4), round(left), round(top)
            part = img[max(0, y):max(0, y + card.shape[0]), max(0, x):max(0, x + card.shape[1])]
            part[:] = card[max(0, -y):, max(0, -x):][:part.shape[0], :part.shape[1]]
        return img

    def hits(self, name, x, y, part=None):
        if not name.startswith("card_"):
            return super().hits(name, x, y, part)
        left, top, size = self._place()
        x0, y0, x1, y1 = {None: (0, 0, 217, 109), 378: (193, 6, 212, 26), 88: (9, 81, 73, 101)}[part and part[0]]           # all, its X, Upgrade
        return left + x0 * size <= x <= left + x1 * size and top + y0 * size <= y <= top + y1 * size


@pytest.mark.parametrize("most", [False, True], ids=["1200", "MAX"])
@pytest.mark.parametrize("size", [0.8, 1.0, 1.2, 1.5, 1.8, 2.2, 2.6])
def test_reads_a_card_above_a_unit_and_finds_its_x(app, size, most):
    """It looked for the X where it is on a card at the side of the screen, so its taps went beside it. And it read the price with the letters of those."""
    img, card, (x, y) = phone.shot("calm"), card_above(size, most), (700, 200)
    img = cv2.resize(img, (round(img.shape[1] * 720 / img.shape[0]), 720), interpolation=cv2.INTER_AREA)
    app.layout.fit(img)
    img[y:y + card.shape[0], x:x + card.shape[1]] = card
    found = app.vision.unit_card(img)
    cross = app.vision.card_close(img, found)
    assert not found.aside and found.most == most and found.digits == (0 if most else 4), found
    assert math.dist(cross.center, (x + 202 * size, y + 16 * size)) < 8 * size, cross.center


def test_cards_above_the_units_close(app, monkeypatch):
    """None of them did. Taps went onto the card instead of what is behind it, and it lay on the money, so the camera turned again and again."""
    world = play(app, monkeypatch, CardAbove([NIGHT_1], money=1500, income=180, caps=TWO), 40)
    assert not world.wrong and len(world.units) > 3 and world.bot.match.turns <= 1, (world.wrong, world.units, world.said)


# ---- the button for the speed
class Bubble(PhoneNight):
    """A round bubble of a chat lies at the edge, on that button, for the whole match."""
    AT, R = (55, 592), 52

    def _step(self, dt):
        super()._step(dt)
        if hasattr(self, "bridge"):
            (x, y), r = self.AT, self.R
            self.bridge.above = [(x - r, y - r, x + r, y + r)]

    def frame(self):
        img = super().frame()
        cv2.circle(img, self.AT, self.R, (235, 120, 20), -1, cv2.LINE_AA)
        cv2.circle(img, self.AT, self.R // 2, (250, 250, 250), -1, cv2.LINE_AA)
        return img


def test_a_bubble_on_the_button_for_the_speed_does_not_stop_everything(app, monkeypatch):
    """It knows a match by that button. Without it this was a screen that it doesn't know, and it did nothing at all for as long as the bubble was
    there, which can be the whole night."""
    world = Bubble(known(app, "Game 1, Night 1"), money=1500, income=30)
    play(app, monkeypatch, world, 20, lambda: len(world.units) >= 2)
    assert len(world.units) >= 2 and world.bot.screen == "match" and not world.wrong, (world.bot.state(), world.said)
