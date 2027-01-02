"""The end of a night on a phone: whether it was won, and what it looks like while it goes away."""
import math

import cv2
import numpy as np
import pytest

import phone
import shapes
import test_phone_practice
from test_phone_touch import step_in

LINE = (786, 21), (1169, 66)                            # the game's red line UPDATING IN 21:26:20 there, since 25 December 2026


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def ended(won, line=True, other_language=False):
    """An end screen, made from the one of a lost night: golden if it was won, and with that line at the top."""
    img = phone.shot("end_lost")
    title = img[185:240, 570:990]
    if won:
        b, g, r = cv2.split(title)
        title[(r > 150) & (g < 80) & (b < 80)] = (60, 190, 255)
    if other_language:                                  # letters that it doesn't know
        title[:] = title[::-1, ::-1].copy()
    if line:
        cv2.rectangle(img, *LINE, (40, 60, 255), 3)
        cv2.putText(img, "UPDATING IN 21:26:20", (800, 53), cv2.FONT_HERSHEY_DUPLEX, 0.9, (70, 100, 213), 2)
    return img


def fading():
    """The same when it goes dark: "Play Again?" can still be read, YES can't."""
    img = np.clip(phone.shot("end_lost") * 0.075 - 8, 0, 255).astype(np.uint8)          # on a real phone 15 is left of white, and 4 of YES
    cv2.putText(img, "Teleporting.", (500, 440), cv2.FONT_HERSHEY_DUPLEX, 2.6, (255, 255, 255), 6)
    return img


@pytest.mark.parametrize("line", [False, True], ids=["as it was", "with the line about an update"])
@pytest.mark.parametrize("other_language", [False, True], ids=["English", "another language"])
@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
def test_knows_a_won_night_from_a_lost_one(app, monkeypatch, won, other_language, line):
    """On four phones every won night counted as lost: that line is red, too, and its lower edge was where the title is looked for."""
    world = phone.play(app, monkeypatch, phone.Shown(ended(won, line, other_language)), 3)
    assert (world.bot.stats["wins"], world.bot.stats["losses"]) == ((1, 0) if won else (0, 1)), world.said


@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
@pytest.mark.parametrize("at", [(1123, 16, 1545, 210), (900, 60, 1322, 254)], ids=["in the corner", "over a part of the title"])
def test_goes_by_what_the_game_itself_shows_there(app, monkeypatch, at, won):
    """A film in a small window has red in it as well. In the corner of a phone it lies over the edge of where the title is looked for, and every
    won night counted as lost."""
    img, (x0, y0, x1, y1) = ended(won), at
    img[y0:y1, x0:x1] = cv2.resize(phone.shot("full"), (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    world = phone.play(app, monkeypatch, phone.Shown(img), 0)
    world.bridge.above = [at]
    phone.play(app, monkeypatch, world, 3)
    assert (world.bot.stats["wins"], world.bot.stats["losses"]) == ((1, 0) if won else (0, 1)), world.said


def test_an_end_screen_that_goes_dark_is_no_trouble(app, monkeypatch):
    """It said "press it yourself" and sent a report, while the game already took the player to the next night."""
    world = phone.Shown("end_lost")
    phone.play(app, monkeypatch, world, 9)
    world.all = [fading()]
    phone.play(app, monkeypatch, world, 3)
    assert world.bot.screen == "end" and world.bot.hits.get("strange"), "that picture shows something else"
    assert not [text for _, text in world.said if "can't see Play Again" in text], world.said
    assert world.bot.problem() != "an end screen it doesn't know"


def test_a_yes_that_stays_away_is_told_all_the_same(app, monkeypatch):
    """Something came up in front of it, and the end screen of Endless doesn't go away by itself."""
    world = phone.Shown("end_lost")
    phone.play(app, monkeypatch, world, 5)
    world.all = [phone.shot("end_lost")]
    world.all[0][570:670, 500:780] = 20
    phone.play(app, monkeypatch, world, 30)
    assert [text for _, text in world.said if "can't see Play Again" in text], world.said
    assert world.bot.problem() == "an end screen it doesn't know"


# ---- the end screen since January 2, 2027
def buttons(won, **when):
    """The same phone with that one: a button for each answer and no question. Play Again is the first of three, or on Christmas Endless of two. In the
    first hours it was the second one after a won night, where Play Next was the first. Returns it, and where Play Again is."""
    img, which, morning, real = ended(won), shapes.layout_of(won, **when), when.get("morning"), shapes.ended(1280, 720, won, **when)
    green, red = img[590:638, 583:761].copy(), img[590:638, 799:977].copy()
    img[510:560, 660:900], img[545:645, 560:1000] = img[650, 560], img[650, 560]
    wide, high = (168, 40) if morning else (198, 47)
    places = {"next": {"next": 591, "again": 780, "lobby": 970}, "again": {"again": 672, "lobby": 888},
              "different": {"again": 558, "different": 780, "lobby": 1002}, "two": {"again": 672, "lobby": 888}}[which]
    for name, x in places.items():
        box, middle, half = cv2.resize(red if name == "lobby" else green, (wide, high)), round(shapes.ENDS[which][name] * 1280), 56 if morning else 78
        box[8:-8, 12:-12] = cv2.resize(real[594:618, middle - half:middle + half], (wide - 24, high - 16), interpolation=cv2.INTER_AREA)
        img[614 - high // 2:614 - high // 2 + high, x - wide // 2:x + wide // 2] = box
    return img, places["again"]


WHEN = pytest.mark.parametrize("when", [{"won": True}, {"won": False}, {"won": False, "two": True}, {"won": True, "morning": True}, {"won": False, "morning": True}],
                               ids=["won", "lost", "Christmas Endless", "won in the first hours", "lost in the first hours"])


def test_knows_the_real_buttons_of_the_first_hours(app, monkeypatch):
    """Those of a tester's phone, after a night that two had won together: above Play Next and Play Again stands how many have chosen it, 0/2."""
    img = np.full((720, 1594, 3), 20, np.uint8)
    img[556:644, 505:1089] = phone.shot("end_buttons")
    world = phone.play(app, monkeypatch, Tapped(img), 8)
    assert world.taps and all(abs(x - 797) < 83 and abs(y - 613) < 20 for x, y in world.taps), world.taps


class Tapped(phone.Shown):
    """It remembers where it was tapped, and nothing changes."""
    def __init__(self, img):
        super().__init__(img)
        self.taps = []

    def on_tap(self, x, y):
        self.taps.append((x, y))


@WHEN
def test_taps_play_again_and_nothing_beside_it(app, monkeypatch, when):
    (img, again), won = buttons(**when), when["won"]
    world = phone.play(app, monkeypatch, Tapped(img), 8)
    assert world.taps and all(abs(x - again) < 83 and abs(y - 614) < 18 for x, y in world.taps), world.taps
    assert (world.bot.stats["wins"], world.bot.stats["losses"]) == ((1, 0) if won else (0, 1)), world.said


@pytest.mark.parametrize("left, right", [(-80, 100), (-60, 300), (20, 300), (-300, 60)],
                         ids=["over that one only", "over all to its right", "from its middle on", "over all to its left"])
@WHEN
def test_waits_while_another_app_lies_over_play_again(app, monkeypatch, when, left, right):
    """A tap there would go to the other app. It isn't a question of Roblox's either."""
    img, again = buttons(**when)
    at = again + left, 560, again + right, 660
    img[at[1]:at[3], at[0]:at[2]] = (120, 90, 40)
    world = phone.play(app, monkeypatch, phone.Shown(img), 0)
    world.bridge.above = [at]
    phone.play(app, monkeypatch, world, 8)
    assert world.bot.screen == "end" and world.bot.hits.get("covered"), (world.bot.screen, world.bot.hits)


# ---- ten seconds for YES
class Over(phone.Shown):
    """A match, and its end screen: that comes up over it, and after ten seconds it goes down into the dark. A tap on YES that counts lights that up instead
    of Back To Lobby, and two seconds later the game leaves. lost: so many taps on YES do nothing. opens: what a tap in the match brings, and that still
    shows behind the end screen."""
    YES, NO = (672, 614), (888, 614)

    def __init__(self, lost=0, opens=None):
        super().__init__("calm")
        self.lost, self.opens, self.there = lost, opens, False
        self.fell, self.left, self.gone = 1e9, None, 1e9                             # when it came up, after how many pictures it will, when it is dark
        self.taps, self.others = [], []

    def ends(self, after):
        """The night ends right now, or right after so many more pictures."""
        self.left = after - 1
        if not after:
            self.fell, self.gone = self.now, self.now + 11

    def frame(self):
        match, since = self.all[0].copy(), self.now - self.fell
        if self.there:
            x0, y0, x1, y1 = phone.PIECES[self.opens][1]
            match[y0:y1, x0:x1] = phone._piece(self.opens, 1)
        if since < 0:
            if self.left is not None:
                self.ends(self.left)
            return match
        img = cv2.resize(phone.shot("end_lost"), match.shape[1::-1])                 # it is a pixel narrower
        for (x, y), much in ((self.YES, 1.9), (self.NO, 0.5)) if len(self.taps) > self.lost else ():
            box = img[y - 24:y + 24, x - 89:x + 89]
            box[:] = np.clip(box * much, 0, 255)
        if self.there:
            img[y0:y1, x0:x1] = match[y0:y1, x0:x1] // 2
        came = min(1.0, since / 0.4)
        return ((img * came + match * 0.5 * (1 - came)) * min(1.0, max(0.0, self.gone - self.now))).astype(np.uint8)

    def on_tap(self, x, y):
        since = round(self.now - self.fell, 1)
        if since < 0:
            self.there = bool(self.opens)
        elif abs(x - self.YES[0]) < 83 and abs(y - self.YES[1]) < 18:
            self.taps.append(since)
            self.gone = self.now + 3 if len(self.taps) == self.lost + 1 else self.gone
        else:
            self.others.append((since, x, y))


@pytest.mark.parametrize("does, opens", [("a turn", None), ("a unit", "confirm"), ("an upgrade", "card_800")])
def test_yes_gets_its_tap_in_time_and_a_second_one_if_that_got_lost(app, monkeypatch, does, opens):
    """Whatever it was doing when the night ended, on a phone that gives one picture a second and needs nearly as long to read it. Who hasn't pressed YES
    after ten seconds is back in the lobby, and nothing is played until the morning. With 0.3 that happened after 11 of 51 nights."""
    all_taps = []
    for after in range(3):
        world = phone.play(app, monkeypatch, Over(1, opens), 3, speed=False, slots=[])
        bot, world.bridge.APART, world.bridge.slow = world.bot, 1.0, 0.8
        assert bot.match is not None

        def step(hands, now):
            world.ends(after)
            if does == "a turn":                                                      # it doesn't know yet how far a swipe goes, and that takes longest
                bot._face(hands, 1)
            elif does == "an upgrade":
                bot._upgrade(hands, app.bot.Unit(0.6, 0.55, "2", last_cost=50), 9000, now)
            elif does == "a unit":                                                    # what _place does once its preview is green
                hands.key("2")
                hands.click()
                bot._placed(9000, world.all[0], world.all[0], (), 200)
        step_in(world, monkeypatch, step)
        phone.play(app, monkeypatch, world, 25, lambda: world.now > world.gone)
        all_taps.append(world.taps)
        assert not [at for at in world.others if math.dist(at[1:], world.NO) < 110], world.others
    assert all(len(taps) == 2 and taps[0] < 5.5 and taps[1] < 7.5 for taps in all_taps), (all_taps, world.said)


@pytest.mark.parametrize("apart, latest", [(99, 2.5), (0.4, 5.0)], ids=["once", "all the time"])
def test_yes_gets_its_tap_although_you_touch_the_game(app, monkeypatch, apart, latest):
    """After ten seconds it is gone. So it waits until you have left the game alone for a second, but not for longer than three."""
    world = phone.play(app, monkeypatch, Over(), 3, speed=False, slots=[])
    world.ends(0)
    world.bridge.yours = world.now

    def touching():
        if world.now - world.bridge.yours >= apart:
            world.bridge.yours = world.now
        return world.now > world.gone
    phone.play(app, monkeypatch, world, 12, touching)
    assert len(world.taps) == 1 and 0.9 < world.taps[0] < latest and not world.others, (world.taps, world.others, world.said)


def test_a_slot_that_the_end_screen_hides_is_no_trouble(app, monkeypatch):
    """The night ended right before the tap on it. The log said that it can't see that unit, and that it goes on without it until it can."""
    world = phone.play(app, monkeypatch, Over(), 3, speed=False, slots=[])
    bot = world.bot

    def step(hands, now):
        world.ends(0)
        world.advance(0.5)
        bot._place(hands, bot._slot("2"), [(0.5, 0.6)], 9000, now)
    step_in(world, monkeypatch, step)
    phone.play(app, monkeypatch, world, 6)
    assert world.taps and world.taps[0] < 3 and not bot.last.unplaced, (world.taps, bot.last.unplaced, world.said)
    assert not [text for _, text in world.said if "can't see the unit" in text], world.said


class YouTap(test_phone_practice.Night):
    """You are quicker than the macro and tap YES yourself. Then it all goes dark, YES first, and after a moment there is the next page."""
    LONG, won = 20, False

    def _step(self, dt):
        super()._step(dt)
        if self.stage == "end":
            self.bridge.yours, self.leaves = self.since + 1, self.leaves or (self.since + 5, "choose")

    def frame(self):
        if self.stage != "end":
            return super().frame()
        dark = self.now - self.since - 1.5
        return ended(self.won) if dark < 0 else (ended(self.won) * 0.25).astype(np.uint8) if dark < 1.5 else fading()


@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
def test_a_night_counts_when_you_have_tapped_yes_yourself(app, monkeypatch, won):
    """The last looks at that screen are the dark ones. First it can't read the title any more, then there is no YES either."""
    world = YouTap([test_phone_practice.NIGHT_1], money=600, income=50)
    world.won = won
    phone.play(app, monkeypatch, world, 60, lambda: world.stages.count("choose") > 1 and world.now - world.since > 2, night={"game": 1, "night": 1, "level": "Nightmare"})
    assert "end" in world.stages and not world.wrong, (world.stages, world.wrong)
    assert (world.bot.stats["wins"], world.bot.stats["losses"]) == ((1, 0) if won else (0, 1)), world.said
