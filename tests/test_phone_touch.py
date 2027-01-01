"""Touch instead of mouse and keys: what the macro taps on a phone, and when it doesn't."""
import contextlib
import json
import math
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
import shapes  # noqa: E402
from practice import at  # noqa: E402

SLOTS = {"1": (611, 655), "2": (695, 655), "3": (780, 655), "4": (865, 655), "5": (949, 655)}
CONFIRM, CROSS, PRICE, FLOOR = (299, 645), (389, 270), (139, 535), (515, 518)
WAY = [at(-45, 45), at(-15, 20), at(40, 24)]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


@pytest.fixture
def holds(app, monkeypatch):
    """holds(world) -> (the macro's hands, the bridge): a phone with that on its screen."""
    def make(world, ready=True, turn=1.0, **more):
        bridge = phone.Bridge(world, **more)
        monkeypatch.setattr(time, "sleep", world.advance)
        monkeypatch.setattr(time, "monotonic", lambda: world.now)
        app.android.begin(bridge)
        hands = app.touch.TouchHands(lambda: True, {**app.config.DEFAULTS, "turn": turn})
        hands.begin()
        app.android.grab()
        if ready:
            assert hands.focus(app.android.GAME.hwnd)
        return hands, bridge
    return make


def taps(bridge):
    assert all(what == "tap" for what, *_ in bridge.done), bridge.done
    return [place for _, *place in bridge.done]


def taps_of(bridge):
    return [place for what, *place in bridge.done if what == "tap"]


def near(got, *want):
    return len(got) == len(want) and all(math.dist(a, b) <= 6 for a, b in zip(got, want))


# ---- a unit
def test_a_unit_goes_down_by_slot_floor_confirm(holds):
    hands, bridge = holds(phone.Shown("calm", "green", "green", "calm"))
    hands.move(700, 400)                                 # there is none in hand yet
    assert not bridge.done
    hands.key("2")
    hands.move(700, 400)
    hands.click()
    assert near(taps(bridge), SLOTS["2"], (700, 400), CONFIRM), bridge.done


def test_presses_confirm_only_where_it_sees_it(holds):
    hands, bridge = holds(phone.Shown("calm"))
    hands.key("2")                                       # the tap got lost
    hands.move(700, 400)
    hands.click()
    assert near(taps(bridge), SLOTS["2"], (700, 400)), bridge.done


def test_puts_a_unit_back_only_while_confirm_is_there(holds):
    hands, bridge = holds(phone.Shown("calm", "red", "calm"))
    hands.key("5")
    hands.key("Q")
    assert near(taps(bridge), SLOTS["5"], SLOTS["5"]), bridge.done
    hands.key("Q")                                       # that would take one
    assert len(bridge.done) == 2


def test_a_unit_that_you_have_left_in_hand(holds):
    """Which one that is can't be seen. A tap on another one takes that instead, and the next one puts it back."""
    hands, bridge = holds(phone.Shown("green", "green", "calm", "green"), ready=False)
    hands.focus(1)
    assert len(bridge.done) == 2 and near(bridge.done[:1] and taps(bridge)[:1], taps(bridge)[1]), bridge.done
    hands.key("3")
    assert near(taps(bridge)[2:], SLOTS["3"]), bridge.done


def test_takes_no_unit_whose_place_it_cannot_see(app, holds):
    hands, bridge = holds(phone.Shown("choose"))
    with pytest.raises(app.inputs.HandsOff, match="slot 2"):
        hands.key("2")
    assert not bridge.done


# ---- the card of a unit
def test_closes_only_an_open_card(holds):
    hands, bridge = holds(phone.Shown("calm", "card_1200", "calm"))
    hands.click(530, 330)
    hands.key("Q")
    assert near(taps(bridge), (530, 330), CROSS), bridge.done
    hands.key("Q")
    assert len(bridge.done) == 2


def test_upgrade_taps_the_price(holds):
    hands, bridge = holds(phone.Shown("calm", "card_1200", "card_1200", "calm"))
    hands.key("E")
    assert not bridge.done                               # there is no card
    hands.click(530, 330)
    hands.key("E")
    assert near(taps(bridge), (530, 330), PRICE), bridge.done


def test_no_tap_on_what_has_popped_up(app, holds):
    """A message or a call at the top of the screen: a tap there would open or answer it."""
    hands, bridge = holds(phone.Shown("calm"))
    bridge.above = [(600, 0, 1700, 200)]
    with pytest.raises(app.inputs.HandsOff, match="something else is in front"):
        hands.click(700, 190)
    assert not bridge.done and hands.covered(700, 190) and not hands.covered(700, 210)
    hands.click(700, 210)                                # the rest goes on
    assert near(taps(bridge), (700, 210))


def test_a_swipe_begins_beside_what_is_in_the_way(app, holds):
    """The bubble of a chat can stay there for hours."""
    hands, bridge = holds(phone.Shown("calm"))
    hands.key("RIGHT", app.camera.hold(36))
    _, x, y, _, _ = bridge.done[-1]
    bridge.above = [(x - 60, y - 60, x + 60, y + 60)]
    hands.key("RIGHT", app.camera.hold(36))
    assert len(bridge.done) == 2 and bridge.done[-1][1:3] != (x, y)


def test_never_taps_a_card_that_does_not_close(app, holds):
    """The unit it wants may be right behind the Sell button. All that is beside the card goes on."""
    hands, bridge = holds(phone.Shown("calm"))
    bridge.world.all = [phone.shot("card_1200")]
    app.android.grab()
    with pytest.raises(app.inputs.HandsOff, match="doesn't close"):
        hands.click(361, 535)
    assert "card" in hands.waits()                       # so the bar says that it waits
    assert near(taps(bridge), CROSS, FLOOR), bridge.done
    assert hands.covered(361, 535) and hands.covered(80, 240) and not hands.covered(460, 400) and not hands.covered(250, 640)
    hands.click(700, 400)
    hands.key("2")
    hands.move(361, 535)                                 # there it would sell a unit instead of putting this one down
    hands.move(700, 400)
    assert near(taps(bridge)[2:], (700, 400), SLOTS["2"], (700, 400)), bridge.done
    bridge.world.all = [phone.shot("calm")]              # it is gone, so nothing is in the way there any more
    app.android.grab()
    hands.focus(app.android.GAME.hwnd)
    assert not hands.covered(361, 535)


@pytest.mark.parametrize("part", [0.13, 0.16, 0.19])
def test_leaves_alone_what_only_looks_like_a_tiny_card(app, holds, part):
    """Among the gifts of Christmas Endless. The taps to close that went on the card for naughty, when a match began."""
    img, card = phone.shot("calm").copy(), phone.shot("card_1200")[230:600, 60:430]
    small = cv2.resize(card, None, fx=part, fy=part, interpolation=cv2.INTER_AREA)
    img[480:480 + small.shape[0], 420:420 + small.shape[1]] = small
    assert app.vision.unit_card(img)                     # that is what it is taken for
    hands, bridge = holds(phone.Shown(img))
    hands.click(700, 400)
    hands.click(440, 500)
    assert near(taps(bridge), (700, 400), (440, 500)), bridge.done


def test_tries_again_to_close_a_card_that_does_not_close(app, holds):
    """Whatever was in the way there can be gone by now. But not before every single tap: that would take a second each time."""
    hands, bridge = holds(phone.Shown("calm"))
    bridge.world.all = [phone.shot("card_1200")]
    app.android.grab()
    for _ in range(3):
        hands.click(700, 400)
    assert near(taps(bridge), CROSS, FLOOR, (700, 400), (700, 400), (700, 400)), bridge.done
    bridge.world.advance(6)
    hands.click(700, 400)
    assert near(taps(bridge)[5:], CROSS, FLOOR, (700, 400)), bridge.done


def test_closes_a_card_beside_it_when_its_x_does_nothing(holds):
    """Something can lie on it that swallows the tap, like Roblox's chat."""
    hands, bridge = holds(phone.Shown("calm", "card_1200", "card_1200", "calm"))
    hands.click(530, 330)
    hands.click(700, 400)
    assert near(taps(bridge), (530, 330), CROSS, FLOOR, (700, 400)) and not hands.covered(361, 535), bridge.done


def test_never_takes_a_card_for_the_floor(holds):
    """On the nearly square screen of an unfolded phone it can reach so far to the right that its Sell button is where there is floor on others."""
    hands, bridge = holds(phone.Shown(phone.shot("calm")[:, :861], phone.shot("card_1200")[:, :861]))
    hands.click(530, 330)
    hands.click(700, 400)
    _, cross, floor, last = taps(bridge)
    assert near([cross, last], CROSS, (700, 400)) and floor[0] > 440 and not hands.covered(*floor), bridge.done


def test_closes_a_card_when_something_of_another_app_lies_on_its_x(holds):
    """The bubble of a chat can stay there for hours, and every step ended there."""
    hands, bridge = holds(phone.Shown("calm", "card_1200", "calm"))
    hands.click(530, 330)
    bridge.above = [(340, 220, 440, 320)]
    hands.click(700, 400)
    assert near(taps(bridge), (530, 330), FLOOR, (700, 400)), bridge.done


def test_closes_the_card_you_have_left_open(holds):
    """There is a Sell button on it, and it lies on top of the floor."""
    hands, bridge = holds(phone.Shown("card_800", "calm"), ready=False)
    hands.focus(1)
    assert near(taps(bridge), CROSS), bridge.done


def test_closes_a_card_that_a_swipe_has_opened(app, holds):
    """A unit of another player, or one that you have put there."""
    world = phone.PhoneMap([WAY])
    bot, hands, bridge, said = bot_with(app, holds, world)
    hands.key("RIGHT", app.camera.hold(72))
    _, x, y, _, _ = bridge.done[-1]
    hands.key("LEFT", app.camera.hold(72))
    spot = world.to_floor(x, y + 20)
    world.units.append({"x": spot[0], "z": spot[1], "slot": "1", "level": 1})
    bot.observe()
    bot._turn_by(hands, 72)
    assert near(taps_of(bridge)[-1:], CROSS) and not world.selected and not world.wrong, bridge.done


# ---- turning the camera
@pytest.mark.parametrize("point", [1.33, 1.875, 2.33])
def test_swipe_length_goes_by_density(app, holds, point):
    hands, bridge = holds(phone.Shown("calm"), point=point)
    for key, way in ("RIGHT", 1), ("LEFT", -1):
        hands.key(key, app.camera.hold(72))
        what, x0, y0, x1, y1 = bridge.done.pop()
        assert what == "swipe" and x1 - x0 == pytest.approx(way * 72 * point, abs=1.5) and y0 == y1
        assert min(x0, x1) > 0.4 * 1561 and max(x0, x1) < 0.98 * 1561


def test_a_long_way_takes_several_swipes(app, holds):
    hands, bridge = holds(phone.Shown("calm"), point=5.0)
    hands.key("LEFT", app.camera.hold(180))
    assert len(bridge.done) > 1 and sum(x1 - x0 for _, x0, _, x1, _ in bridge.done) == pytest.approx(-180 * 5, abs=3)
    assert all(0.4 * 1561 < x < 0.98 * 1561 for _, x0, _, x1, _ in bridge.done for x in (x0, x1))


@pytest.mark.parametrize("turn", [None, 1.0])
@pytest.mark.parametrize("wide", [2.4, 2.17, 1.78, 1.6, 1.33, 1.2, 1.14, 1.13, 1.1, 1.04])
def test_a_swipe_begins_beside_naughty_and_nice_where_it_can(app, holds, wide, turn):
    """On a tablet and an open folding phone the cards take up most of the screen. On an almost square one nothing is left beside them."""
    hands, bridge = holds(phone.Shown(cv2.resize(phone.shot("calm"), (round(720 * wide), 720))), turn=turn)
    hands.asked = True
    for key in "RIGHT", "LEFT":
        hands.key(key, app.camera.hold(72))
    assert {x1 > x0 for _, x0, _, x1, _ in bridge.done} == {True, False}, bridge.done
    assert all(0.4 * 720 * wide < x < 0.98 * 720 * wide for _, x0, _, x1, _ in bridge.done for x in (x0, x1)), bridge.done
    assert wide < 1.14 or all(x0 - 360 * wide > app.touch.CARDS * 720 - 1 for _, x0, _, _, _ in bridge.done), bridge.done


@pytest.mark.parametrize("far", [0.98, 1.3, 0.7, 2.2, 0.45, -1.0])
def test_measures_the_first_turn(app, holds, far):
    """On this phone it goes further than it should, or not as far, or the other way."""
    world = phone.PhoneMap([WAY], far=far)
    world.advance(9)
    hands, bridge = holds(world, turn=None)
    hands.key("RIGHT", app.camera.hold(72))
    assert world.yaw == pytest.approx(72, abs=3) and hands.cfg["turn"] == pytest.approx(far, rel=0.04)
    assert json.loads(app.config.FILE.read_text())["turn"] == hands.cfg["turn"]
    hands.key("LEFT", app.camera.hold(144))
    assert world.yaw == pytest.approx(-72, abs=6)


def test_keeps_only_what_it_is_sure_of(app, holds, monkeypatch):
    """All later turns go by what it finds out, so it doesn't take what a few points could also say by chance."""
    hands, bridge = holds(phone.PhoneMap([WAY]), turn=None)
    monkeypatch.setattr(app.camera, "Change", lambda before, after, eye: SimpleNamespace(angle=17.0, at=np.zeros((15, 2))))
    hands.key("RIGHT", app.camera.hold(72))
    assert not hands.cfg["turn"] and sum(x1 - x0 for _, x0, _, x1, _ in bridge.done) == pytest.approx(72 * phone.POINT, abs=2)


def test_a_turn_that_cannot_be_measured(app, holds):
    """It is dark, or something is in front of the map. Then it goes as far as on any other phone, and measures a later one."""
    hands, bridge = holds(phone.Shown(np.zeros((720, 1561, 3), np.uint8)), turn=None)
    hands.key("RIGHT", app.camera.hold(72))
    assert not hands.cfg["turn"] and sum(x1 - x0 for _, x0, _, x1, _ in bridge.done) == pytest.approx(72 * phone.POINT, abs=2)


def test_does_not_try_to_measure_each_of_many_turns_in_a_row(app, holds):
    """That takes more than a second each time. After your finger it turns up to nine times in a row to see where it looks now, and where nothing
    could be measured that took 22 seconds instead of 11."""
    world = phone.Shown(np.zeros((720, 1561, 3), np.uint8))
    (hands, bridge), begins = holds(world, turn=None), world.now
    for angle in range(40, 281, 40):
        hands.key("RIGHT", app.camera.hold(angle))
    assert world.now - begins < 7 and len(bridge.done) > 7, (world.now - begins, bridge.done)
    world.advance(6)
    many = len(bridge.done)
    hands.key("RIGHT", app.camera.hold(72))
    assert len(bridge.done) == many + 2, bridge.done


@pytest.mark.parametrize("asked, went, kept", [(60, 60.5, 1.008), (60, 40, 0.667), (-90, -140, 1.556), (150, -150, 1.4), (-150, -120, 0.8), (180, 90, 0.5),
                                               (12, 12, None), (60, 3, None), (60, -170, None), (180, 80, None)])
def test_takes_it_from_the_map(app, holds, asked, went, kept):
    """That only knows where the camera looks after a turn, so 210 degrees to the right look like 150 to the left. After too short a turn that
    is not exact enough, and one that goes nowhere or further than it can says nothing. After 180 it can be 80 or 440."""
    hands, bridge = holds(phone.Shown(np.zeros((720, 1561, 3), np.uint8)), turn=None)
    hands.key("RIGHT" if asked > 0 else "LEFT", app.camera.hold(asked))
    hands.went(went)
    assert hands.cfg["turn"] == (kept and pytest.approx(kept, abs=0.03)), hands.points


@pytest.mark.parametrize("had, went, kept", [(1.0, 62, 1.0), (1.0, 40, 0.667), (0.6, 100, 1.0), (0.6, 62, 0.6)])
def test_the_map_puts_a_wrong_length_right(app, holds, had, went, kept):
    """It was measured wrong, or you have set another speed for the camera since. Then every turn would go wrong for good."""
    hands, bridge = holds(phone.Shown(np.zeros((720, 1561, 3), np.uint8)), turn=had)
    hands.key("RIGHT", app.camera.hold(60))
    hands.went(went)
    assert hands.cfg["turn"] == pytest.approx(kept, abs=0.01), hands.points


@pytest.mark.parametrize("turn", [None, 1.0])
def test_does_not_measure_what_your_finger_did(app, holds, turn):
    """You turn the camera yourself while it does. That is no swipe to go by for all the others."""
    world = phone.PhoneMap([WAY])
    world.advance(9)
    hands, bridge = holds(world, turn=turn)
    swipe = world.on_swipe

    def both(*args):
        bridge.yours, world.yaw = world.now, world.yaw + 9
        return swipe(*args)
    world.on_swipe = both
    with contextlib.suppress(app.inputs.HandsOff):
        hands.key("RIGHT", app.camera.hold(60))
    hands.went(world.yaw)
    assert hands.cfg["turn"] == turn, world.yaw


def test_swipe_begins_beside_units(app, holds):
    """Else it opens the card of the one it begins on."""
    hands, bridge = holds(phone.Shown("calm"))
    hands.key("RIGHT", app.camera.hold(72))
    _, x, y, _, _ = bridge.done.pop()
    hands.units = [(x, y), (x + 120, y), (x, y + 60)]
    hands.key("RIGHT", app.camera.hold(72))
    _, x, y, _, _ = bridge.done.pop()
    assert min(math.dist((x, y), one) for one in hands.units) > 80


def test_a_sign_of_life_leaves_the_camera_where_it_is(holds):
    world = phone.PhoneMap([WAY])
    hands, bridge = holds(world)
    hands.key("SIGN")
    assert bridge.done and world.yaw == pytest.approx(0, abs=0.3) and not world.wrong


# ---- when it does nothing
def every(hands, camera):
    return [lambda: hands.move(700, 400), lambda: hands.click(700, 400), lambda: hands.key("2"), lambda: hands.key("LEFT", camera.hold(30))]


def test_no_tap_when_something_else_is_in_front(app, holds):
    hands, bridge = holds(phone.Shown("calm"))
    bridge.there = False
    for what in every(hands, app.camera):
        with pytest.raises(app.inputs.HandsOff, match="in front of the game"):
            what()
        bridge.world.advance(6)
    assert not bridge.done and app.android.grab() is None and app.android.GAME.minimized()


def test_no_tap_on_an_old_picture(app, holds):
    """In the test the whole app stood still for up to 36 seconds."""
    hands, bridge = holds(phone.Shown("calm"))
    bridge.world.advance(36)
    with pytest.raises(app.inputs.HandsOff):
        hands.click(700, 400)
    assert not bridge.done
    app.android.grab()
    hands.click(700, 400)
    assert len(bridge.done) == 1


def test_cancelled_tap_is_yours(app, holds):
    hands, bridge = holds(phone.Shown("calm"))
    bridge.cancels = 1
    with pytest.raises(app.inputs.HandsOff):
        hands.click(700, 400)
    assert hands.user_active() and hands.waits() == app.inputs.YOURS and "touched" in app.inputs.YOURS


def test_waits_5_s(holds):
    hands, bridge = holds(phone.Shown("calm"))
    world = bridge.world
    assert not hands.user_active()
    bridge.yours = world.now
    world.advance(4.9)
    assert hands.user_active() and hands.rests() == pytest.approx(4.9, abs=0.05)
    world.advance(0.2)
    assert not hands.user_active()
    bridge.yours = world.now
    hands.begin()                                        # you have pressed START right after that
    assert not hands.user_active()


def test_puts_things_away_after_you_have_touched_it(holds):
    hands, bridge = holds(phone.Shown("calm"))
    bridge.world.all = [phone.shot("card_800"), phone.shot("calm")]
    bridge.yours = bridge.world.now
    assert hands.user_active()
    bridge.world.advance(5.1)
    assert hands.focus(1) and near(taps(bridge), CROSS)


@pytest.mark.parametrize("angle, down", [(-30, 24), (-9, 24), (4, 24), (24, 24), (24, 12), (-9, 18), (-30, 30), (9, 38)])
def test_measures_a_turn_without_what_can_crash_on_a_phone(app, monkeypatch, angle, down):
    """The app has an older OpenCV. MAGSAC can end the whole app there when two pictures don't show the same place."""
    asked, real = set(), cv2.findEssentialMat
    monkeypatch.setattr(cv2, "findEssentialMat", lambda *args: asked.add(args[3]) or real(*args))
    world = phone.PhoneMap([WAY], down=down)
    world.advance(12)
    before = app.camera.small(world.frame())
    world.yaw += angle
    world.advance(2)
    after = app.camera.small(world.frame())
    assert app.camera.Change(before, after, app.camera.Eye(down + 0.4)).angle == pytest.approx(angle, abs=0.5)
    assert app.camera.Change(before, after).angle == pytest.approx(angle, abs=1.2)                    # as long as it hasn't read the tilt
    assert app.camera.Change(before, app.camera.small(phone.shot("card_800"))).angle is None
    assert asked <= {cv2.RANSAC}


def test_no_error_when_the_points_can_not_tell_how_the_camera_has_moved(app, monkeypatch):
    """OpenCV 5.1 stops with one then, instead of saying that it has found nothing."""
    def stops(*args):
        asked.append(args[3])
        raise cv2.error("Assertion failed")
    asked, world = [], phone.PhoneMap([WAY], down=24)
    monkeypatch.setattr(cv2, "findEssentialMat", stops)
    world.advance(12)
    before = app.camera.small(world.frame())
    for other in "card_800", "full":
        assert app.camera.Change(before, app.camera.small(phone.shot(other))).angle is None
    at = np.random.default_rng(1).uniform(0, 400, (40, 2))
    assert app.camera._on_a_phone(at, at[::-1].copy(), np.array([[300.0, 0, 200], [0, 300, 200], [0, 0, 1]]), None, False) is None
    assert app.camera.Change._found(at, at[::-1].copy(), np.array([[300.0, 0, 200], [0, 300, 200], [0, 0, 1]])) is None
    assert set(asked) == {cv2.RANSAC, cv2.USAC_MAGSAC}


# ---- pictures
def test_picture_is_the_games_window(app, holds):
    """In full size, with something beside the game and more bytes at the end of each line."""
    hands, bridge = holds(phone.Shown("full"), left=40, top=8, more=64)
    img = app.android.grab()
    assert img.shape == (720, 1560, 3) and np.abs(img.astype(int) - cv2.resize(phone.shot("full"), (1560, 720), interpolation=cv2.INTER_AREA)).max() <= 4
    assert app.android.GAME.client_rect() == (0, 0, 1560, 720)
    hands.click(600, 300)
    assert near(taps(bridge), (40 + 900, 8 + 450)), bridge.done
    hands.click(1559, 719)
    assert taps(bridge)[-1][0] <= 40 + 2339 and taps(bridge)[-1][1] <= 8 + 1079


def test_a_picture_that_is_half_as_large_again_is_made_smaller_the_quick_way(app, holds, monkeypatch):
    """INTER_AREA takes twice as long for that, and longer than anything else that is done with a picture. What is read on it stays the same."""
    big, V, B = phone.shot("full"), app.vision, app.bot
    read = lambda img: (B.classify(img, V.Templates())[0], V.MoneyReader().read(img), V.WaveReader().read(img), V.health(img) > 0.99, V.PriceReader().read(img), V.PriceReader().places(img))
    right, real = read(cv2.resize(big, (1560, 720), interpolation=cv2.INTER_AREA)), cv2.resize
    slow = []
    monkeypatch.setattr(cv2, "resize", lambda img, *a, **more: slow.append(img.shape) or real(img, *a, **more))
    holds(phone.Shown("full"))
    img = app.android.grab()
    assert not slow, slow
    assert read(img) == right


def test_where_other_apps_are_on_the_picture(app, holds):
    hands, bridge = holds(phone.Shown("full"), left=40, top=8)
    bridge.above = [(40 + 300, 8 + 150, 40 + 600, 8 + 450), (0, 0, 100, 200)]
    app.android.grab()
    assert app.android.others_on(app.android.last) is None             # they have just come up
    bridge.world.advance(1)
    img = app.android.grab()
    edge = app.android.EDGE
    assert app.android.others_on(img) == [pytest.approx((200 - edge, 100 - edge, 400 + edge, 300 + edge)), pytest.approx((-27 - edge, -5 - edge, 40 + edge, 128 + edge), abs=1)]
    assert app.android.others_on(img.copy()) is None                    # nobody knows anything about that one


def test_what_another_app_has_in_front_of_a_card_is_not_learned(app, holds, tmp_path):
    """It would be kept as the picture of that unit, also after a restart. When nobody can tell where something is, that is no reason not to."""
    hands, bridge = holds(phone.Shown("full"))
    prices, (x, y) = app.vision.PriceReader(tmp_path), SLOTS["1"]
    around = [(x - 200, y - 200, x + 200, y - 60), (x - 200, y + 45, x + 200, y + 65), (x - 200, y - 60, x - 60, y), (x + 60, y - 60, x + 200, y)]
    for above, unsure, learns in ([(x, y - 60, x + 200, y)], False, False), (around, False, True), ([], True, True):
        bridge.above, bridge.unsure = [tuple(round(1.5 * at) for at in one) for one in above], unsure
        app.android.grab()                               # it has just come up
        bridge.world.advance(1)
        img = app.android.grab()
        assert prices.learn(img, "1") == learns == bool(list(tmp_path.iterdir())), above
        assert prices.forget(img, "1") == learns


def test_a_phone_held_upright_shows_no_game(app, holds):
    holds(phone.Shown(np.zeros((1561, 720, 3), np.uint8)), ready=False)
    assert app.android.grab() is None


def test_a_picture_is_used_until_the_next_touch(app, holds):
    hands, bridge = holds(phone.Shown("calm"))
    first = app.android.grab()
    assert app.android.fresh() is first
    hands.click(700, 400)
    assert app.android.fresh() is not first
    again = app.android.fresh()
    bridge.world.advance(5)
    assert app.android.fresh() is not again


# ---- nothing blind
def bot_with(app, holds, *names, ready=True, **cfg):
    hands, bridge = holds(names[0] if isinstance(names[0], phone.PhoneMap) else phone.Shown(*names), ready)
    said = []
    bot = app.bot.Bot(app.android.GAME, {**app.config.DEFAULTS, **cfg}, lambda who, text: said.append(text))
    return bot, hands, bridge, said


def looks(bot, hands, bridge, seconds, apart=0.1):
    end = bridge.world.now + seconds
    while bridge.world.now < end:
        bridge.world.advance(apart)
        bot.observe()
        if bot.wants_hands(bridge.world.now):
            bot.act(hands, bridge.world.now)


def boxed():
    """A match with one of Roblox's boxes in front of it."""
    img = phone.shot("calm")
    img[180:540, 480:1080] = (48, 41, 39)
    return img


def hidden_yes():
    """The end of a night with a message in front of YES. The question above it is there."""
    img = phone.shot("end_lost")
    img[570:670, 500:780] = 20
    return img


@pytest.mark.parametrize("img", [boxed, hidden_yes], ids=["a box of Roblox's", "no YES to be seen"])
def test_nothing_blind(app, holds, img):
    bot, hands, bridge, said = bot_with(app, holds, img())
    looks(bot, hands, bridge, 700, apart=5)              # also not as a sign of life
    assert not [what for what in bridge.done if what[0] == "tap"], (bridge.done, said, bot.screen)
    assert said


@pytest.mark.parametrize("img, gives", [(np.zeros((720, 1561, 3), np.uint8), False), (phone.shot("calm"), True)], ids=["somewhere", "a match"])
def test_signs_of_life_only_in_a_match(app, holds, img, gives):
    """Anywhere else a shop can be open, and nobody knows what is under the finger there."""
    bot, hands, bridge, said = bot_with(app, holds, img, slots=[], speed=False)
    looks(bot, hands, bridge, 1300, apart=5)
    assert bool(bridge.done) == gives and all(what == "swipe" and abs(x1 - x0) < 20 for what, x0, _, x1, _ in bridge.done), bridge.done


@pytest.mark.parametrize("waits", [False, True], ids=["nothing to do", "a hidden unit waits"])
def test_a_samsung_never_waits_long_enough_to_lock_the_game(app, holds, waits):
    """Its Touch protection does that after 3 minutes without a touch, unless you change that."""
    bot, hands, bridge, said = bot_with(app, holds, "calm", slots=[], speed=False)
    looks(bot, hands, bridge, 5)
    front, hidden = (app.bot.Unit(0.5, y, "2", last_cost=5, needs=needs) for y, needs in ((0.42, 1e9), (0.4, 0)))
    bot.match.units, before = [front, hidden] if waits else [], len(bridge.done)
    looks(bot, hands, bridge, 170, apart=5)
    assert len(bridge.done) > before and (not waits or hidden.again_at > 0 == hidden.misses), (bridge.done, hidden, said)


def test_nothing_while_the_game_is_away(app, holds):
    bot, hands, bridge, said = bot_with(app, holds, "calm")
    bridge.there = False
    for _ in range(20):
        bot.observe()
        bridge.world.advance(60)
        assert not bot.wants_hands(bridge.world.now)
    assert bot.screen == "hidden" and not bridge.done


def test_presses_the_yes_it_sees(app, holds):
    bot, hands, bridge, said = bot_with(app, holds, "end_lost")
    looks(bot, hands, bridge, 1)
    assert near(taps(bridge)[:1], (672, 614)), (bridge.done, said)


@pytest.mark.parametrize("cut_short", [False, True])
@pytest.mark.parametrize("piece, light", [("card_800", 0.3), ("card_800", 1), ("confirm", 1)])
def test_what_shows_behind_the_end_screen_does_not_matter(app, holds, piece, light, cut_short):
    """The card of a unit that was open when the base fell, or the button for one in hand. Nothing there reacts any more, and Play Again is gone after
    ten seconds."""
    img, (x0, y0, x1, y1) = phone.shot("end_lost"), phone.PIECES[piece][1]
    img[y0:y1, x0:x1] = phone._piece(piece, 1) * light
    bot, hands, bridge, said = bot_with(app, holds, img, ready=False)
    bot.cut_short = cut_short
    looks(bot, hands, bridge, 2)
    assert near(taps(bridge)[:1], (672, 614)), (bridge.done, said)


@pytest.mark.parametrize("cut_short", [False, True])
@pytest.mark.parametrize("piece", ["card_800", "confirm"])
@pytest.mark.parametrize("front", [277, 292, "a pop-up"], ids=["a lost connection", "low memory", "a pop-up"])
def test_what_shows_behind_a_box_of_robloxs_does_not_matter(app, holds, front, piece, cut_short):
    """Roblox takes every tap beside its box, so the card can't be closed first. It waited for that all night, and never pressed Reconnect."""
    img, (x0, y0, x1, y1) = phone.shot("calm"), phone.PIECES[piece][1]
    img[y0:y1, x0:x1] = phone._piece(piece, 1)
    if front == "a pop-up":
        img, where, _ = phone.event(img, phone.POINT)
    else:
        own = shapes.error(np.zeros_like(img), front, phone.POINT)                   # on a phone the game beside it isn't darker
        img, where = np.where(own.any(axis=2, keepdims=True), own, img), (780 + (93 if front == 277 else -93) * phone.POINT, 360 + 87 * phone.POINT)
    bot, hands, bridge, said = bot_with(app, holds, img, ready=False)
    bot.cut_short = cut_short
    looks(bot, hands, bridge, 2)
    assert math.dist(taps(bridge)[0], where) <= 7 * phone.POINT and bot.cut_short == cut_short, (bridge.done, said)


# ---- what it says: the page of the app shows the log, and there is no window and no mouse
def test_it_waits_until_you_have_answered_roblox(app, holds):
    bot, hands, bridge, said = bot_with(app, holds, boxed())
    looks(bot, hands, bridge, 60)
    assert said == ["Roblox asks something, so it waits until you have answered"] and bot.state() == "Roblox asks something"


@pytest.mark.parametrize("comes, state, says", [
    ("thrown out", "Disconnected", "the game has thrown this account out (error 267). It says why, and most often you can just join again"),
    ("an update", "Roblox has an update", "Roblox has an update, and the game only lets the new version in (error 280). Update it in the Play Store, then "
                                          "join the game again"),
    ("a pop-up", "Roblox asks something", "one of Roblox's pop-ups doesn't close, have a look at it")])
def test_what_it_leaves_to_you(app, holds, comes, state, says):
    calm = phone.shot("calm")
    shown = {"thrown out": lambda: shapes.error(calm, 267, phone.POINT), "a pop-up": lambda: phone.event(calm, phone.POINT)[0],
             "an update": lambda: shapes.error(calm, 280, phone.POINT)}
    bot, hands, bridge, said = bot_with(app, holds, shown[comes]())
    looks(bot, hands, bridge, 20)
    assert says in said and bot.state() == state, (said, bot.state())


@pytest.mark.parametrize("comes, why", [("your finger", "you touched the game while Play Again was there"),
                                        ("a message", "something else was in front of Play Again")])
def test_why_you_are_in_the_lobby_again(app, monkeypatch, comes, why):
    """The end screen goes away by itself. A tap can't get through as long as your finger is on the screen."""
    world = phone.play(app, monkeypatch, phone.Shown("calm"), 2)
    world.all, done = [phone.shot("end_lost")], len(world.bridge.done)
    if comes == "a message":
        world.bridge.above = [(500, 570, 780, 670)]
    else:
        world.bridge.cancels = 99
    for _ in range(8):
        world.bridge.yours = world.now if comes == "your finger" else world.bridge.yours
        phone.play(app, monkeypatch, world, 0.5)
    monkeypatch.setattr(app.bot, "classify", lambda *_: ("lobby", {}))                   # there is no picture of it from a phone yet
    phone.play(app, monkeypatch, world, 2)
    assert len(world.bridge.done) == done and world.said[-1][1] == f"back in the lobby: {why}. Walk into an elevator", world.said


# ---- what the app has
def test_the_rest_of_the_macro_finds_all_it_asks_for(app):
    """What the shared files take from the system is there on a phone as well."""
    for name in "bot", "runner", "accounts", "endless", "picker":
        for what in set(re.findall(r"\bsystem\.(\w+)", (ROOT / "looter" / f"{name}.py").read_text(encoding="utf-8"))):
            assert hasattr(app.system, what), (name, what)
    assert app.system.grab is app.android.grab and app.layout.now is app.layout.PHONE


# ---- Roblox's own chat
def test_closes_the_chat_that_you_have_left_open(holds):
    """It lies on top of the X of a unit's card, so not one more unit was placed or upgraded once a card was open."""
    world = phone.PhoneMap([WAY], chatting=True)
    hands, bridge = holds(world)
    hands.click(700, 400)
    assert not world.chatting and not world.swallowed and world.last == pytest.approx((700, 400), abs=2)
    hands.click(720, 400)
    assert not world.chatting                       # and it doesn't open it again


@pytest.mark.parametrize("size, point", [((1152, 720), 0.9), ((1152, 720), 0.86), ((861, 720), 1.027)], ids=["most tablets", "a large one", "an unfolded phone"])
def test_closes_the_chat_that_roblox_opens_on_a_tablet(holds, size, point):
    """There it is open in every game, until you close it once. And the lines of the button beside its own are hardly higher than a pixel."""
    world = phone.PhoneMap([WAY], size=size, point=point, side=0, chatting=True)
    hands, bridge = holds(world, point=point)
    hands.click(size[0] // 2, 400)
    assert not world.chatting and not world.swallowed


def test_does_not_open_and_close_the_chat_for_ever(holds):
    """When that button stays filled whatever it does, it is something else."""
    world = phone.PhoneMap([WAY], chatting=True)
    hands, bridge = holds(world)
    tap = type(world).on_tap
    asked = []
    world.on_tap = lambda x, y: asked.append((x, y)) if y < 92 else tap(world, x, y)
    for x in range(700, 760, 10):
        hands.click(x, 400)
    assert len(asked) == 3


def test_says_that_it_reconnects(app, holds):
    """Roblox's box stays while it does that, with black over a third of the light of its white button. It said that the game had thrown the account out."""
    lost = shapes.error(phone.shot("calm"), 277, phone.POINT)
    busy = lost.copy()
    part = busy[round(360 + 68 * phone.POINT):round(360 + 108 * phone.POINT)]
    part[(part > 234).all(axis=2)] = 178
    bot, hands, bridge, said = bot_with(app, holds, lost, busy, slots=[])
    looks(bot, hands, bridge, 15)
    assert said == ["lost the connection (error 277), pressed Reconnect"] and bot.state() == "Reconnecting" and len(taps(bridge)) == 1, (said, bot.state())
    bridge.world.all = [lost]                            # that didn't work, and the button is white again
    looks(bot, hands, bridge, 15)
    assert len(taps(bridge)) == 2 and len(said) == 2 and bot.state() == "Reconnecting", (said, bridge.done)


@pytest.mark.parametrize("number, taps_it", [(277, 0), (276, 0), (292, 1)])
def test_reconnecting_can_be_switched_off(app, holds, number, taps_it):
    """292 is no lost connection. Roblox says that the phone is low on memory, and that box goes away by itself in no other way."""
    bot, hands, bridge, said = bot_with(app, holds, shapes.error(phone.shot("calm"), number, phone.POINT), slots=[], reconnect=False)
    looks(bot, hands, bridge, 15)
    assert len(taps(bridge)) == taps_it and ("Reconnect is switched off in Settings" in said[-1]) == (not taps_it), (said, bridge.done)


def test_leaves_an_account_alone_that_you_have_opened_on_another_device(app, holds):
    """You play with it there. Reconnect would throw you out of that game."""
    bot, hands, bridge, said = bot_with(app, holds, shapes.error(phone.shot("calm"), 273, phone.POINT), slots=[])
    looks(bot, hands, bridge, 60)
    assert not taps(bridge) and len(said) == 1 and "this account was opened somewhere else" in said[0], (said, bridge.done)


def test_says_so_when_reconnect_leads_to_no_server(app, holds):
    """That box has nothing but an OK, so it isn't the one of the reconnect that is still going on."""
    calm = phone.shot("calm")
    bot, hands, bridge, said = bot_with(app, holds, shapes.error(calm, 276, phone.POINT), slots=[])
    looks(bot, hands, bridge, 6)
    assert said == ["lost the connection (error 276), pressed Reconnect"], said
    bridge.world.all = [shapes.error(calm, 769, phone.POINT, words="(Error Code: #)", base=267)]
    looks(bot, hands, bridge, 6)
    assert len(taps(bridge)) == 1 and "(error 769). That's no ban, just join again" in said[-1], (said, bridge.done)


def test_a_message_that_is_still_coming_up_does_not_say_that_you_were_thrown_out(app, holds):
    """Its button is the last thing to come up."""
    full = shapes.error(phone.shot("calm"), 277, phone.POINT)
    part = full.copy()
    part[round(360 + 60 * phone.POINT):round(360 + 115 * phone.POINT), round(780 + 5 * phone.POINT):round(780 + 185 * phone.POINT)] = (61, 59, 58)
    assert app.bot.classify(part, app.bot.Templates())[0] == "error"
    bot, hands, bridge, said = bot_with(app, holds, part, slots=[])
    looks(bot, hands, bridge, 1)
    bridge.world.all = [full]
    looks(bot, hands, bridge, 6)
    assert said == ["lost the connection (error 277), pressed Reconnect"], said


# ---- a slow phone
def step_in(world, monkeypatch, do):
    """Its next step in the match is that, once."""
    begun = []

    def step(hands, now):
        begun.append(now)
        return do(hands, now)
    monkeypatch.setattr(world.bot, "_next_in_match", lambda now: None if begun else step)
    monkeypatch.setattr(world.bot, "next_at", 0.0)


@pytest.mark.parametrize("comes", ["Upgrade", "Confirm"])
def test_the_night_ends_in_the_middle_of_a_step(app, monkeypatch, comes):
    """Right after a tap on that. Play Again is only there for ten seconds, and on a slow phone every picture takes one of them."""
    piece, calm = {"Upgrade": "card_800", "Confirm": "confirm"}[comes], phone.shot("calm")
    x0, y0, x1, y1 = phone.PIECES[piece][1]
    calm[y0:y1, x0:x1] = phone._piece(piece, 1)
    world = phone.play(app, monkeypatch, phone.Shown("calm"), 4, speed=False, slots=[])
    world.all, world.bridge.slow = [phone.shot("calm"), calm, phone.shot("end_lost")], 1.0

    def places(hands, now):                              # what _place does once the preview is green
        hands.key("2")
        assert hands.click()
        world.bot._placed(240, phone.shot("calm"), calm, (), 200)
        hands.key("Q")
    unit = app.bot.Unit(0.6, 0.55, "2", last_cost=50)
    if comes == "Upgrade":                               # as much money as that level costs
        monkeypatch.setattr(world.bot.money, "read", lambda img: 1000)
    step_in(world, monkeypatch, places if comes == "Confirm" else lambda hands, now: world.bot._upgrade(hands, unit, 1000, now))
    phone.play(app, monkeypatch, world, 25, lambda: len(taps_of(world.bridge)) > 2)
    (fell, what), (yes, _) = list(world.runner.hands.diary)[-2:]
    assert what.startswith(comes) and near(taps_of(world.bridge)[-1:], (672, 614)) and yes - fell < 5, (round(yes - fell, 1), world.runner.hands.diary)


def test_no_wait_goes_on_into_the_end_screen(app, monkeypatch):
    """The night ends while a unit is in hand, and Confirm still shows behind Play Again."""
    world = phone.play(app, monkeypatch, phone.Shown("calm"), 2, speed=False, slots=[])
    img, (x0, y0, x1, y1) = phone.shot("end_lost"), phone.PIECES["confirm"][1]
    img[y0:y1, x0:x1] = phone._piece("confirm", 1)

    def places(hands, now):                              # what _place does then
        world.all = [img]
        assert world.bot._is_over(app.android.grab())
        hands.key("Q")
    step_in(world, monkeypatch, places)
    phone.play(app, monkeypatch, world, 2.5)
    assert near(taps_of(world.bridge)[:1], (672, 614)), (world.bridge.done, world.said)


class Behind(phone.PhoneMap):
    """A slow phone shows the last part of a swipe a third of a second later."""
    rest = 1e9, 0.0

    def on_swipe(self, *where):
        before = self.yaw
        super().on_swipe(*where)
        self.rest, self.yaw = (self.now + 0.3, self.yaw), before + 0.6 * (self.yaw - before)

    def _step(self, dt):
        super()._step(dt)
        if self.now >= self.rest[0]:
            self.yaw, self.rest = self.rest[1], (1e9, 0.0)


def test_measures_the_first_turn_on_a_slow_phone(app, holds):
    world = Behind([WAY])
    world.advance(9)
    hands, bridge = holds(world, turn=None)
    hands.key("RIGHT", app.camera.hold(72))
    world.advance(1)
    assert hands.cfg["turn"] == pytest.approx(1, rel=0.04) and world.yaw == pytest.approx(72, abs=3), (hands.cfg["turn"], world.yaw)


class Shows(phone.PhoneMap):
    """It shows a third of a second late what is in hand. The game itself has got the tap right away."""
    showed = ()

    def frame(self):
        now, self.holding = self.holding, next((what for at, what in reversed(self.showed) if at <= self.now - 0.3), self.holding)
        img, self.holding = super().frame(), now
        return img

    def _step(self, dt):
        super()._step(dt)
        self.showed = [*self.showed[-60:], (self.now, self.holding)]


@pytest.mark.parametrize("yours", ["2", "3"])
def test_puts_back_what_you_had_in_hand(app, holds, yours):
    """You press START with a unit in hand, and the game shows late what a tap did. It took one again, and went on with that in hand."""
    world = Shows([WAY], money=3000, income=0)
    hands, bridge = holds(world, ready=False)
    hands.slot, world.holding = "2", yours
    world.advance(3)
    app.android.grab()
    hands.focus(app.android.GAME.hwnd)
    world.advance(1)
    assert world.holding is None, hands.diary


def test_puts_a_unit_back_only_once(app, holds):
    """After your finger it does so before the step, and then looks whether one is left in hand from the step before. The game shows a moment
    later what a tap did."""
    class Late(phone.PhoneMap):
        due = 1e9, ()

        def on_tap(self, x, y):
            self.due = self.now + 0.25, (x, y)

        def _step(self, dt):
            super()._step(dt)
            if self.now >= self.due[0]:
                self.due, where = (1e9, ()), self.due[1]
                super().on_tap(*where)
    world = Late([WAY], money=3000, income=0)
    hands, bridge = holds(world, ready=False)
    bot = app.bot.Bot(app.android.GAME, {**app.config.DEFAULTS}, lambda *_: None)
    world.holding, hands.slot, hands.holds, bot.cut_short, bot.todo = "2", "2", True, True, lambda hands, now: None
    world.advance(5)
    app.android.grab()
    bot.act(hands, world.now)
    world.advance(1)
    assert world.holding is None and near(taps(bridge), SLOTS["2"]), (world.holding, hands.diary)


# ---- walking, which is only for the lobby
@pytest.mark.parametrize("point", [1.35, 1.875, 2.6], ids=["a tablet", "a Galaxy", "large letters"])
@pytest.mark.parametrize("angle", [0, -90, 40, 180])
def test_walks_with_the_thumbstick(app, holds, angle, point):
    """The left part of the screen, below its upper third, is Roblox's thumbstick. You walk at full speed once it is 20 points from where the
    touch began, or 40 on a tablet."""
    hands, bridge = holds(phone.Shown("calm"), point=point)
    before = bridge.world.now
    assert hands.walk(angle, 2.5) == pytest.approx(2.5) and bridge.world.now - before == pytest.approx(2.5, abs=0.1)
    (what, x0, y0, x1, y1), = bridge.done
    (w, h), far = app.android.GAME.size, math.hypot(x1 - x0, y1 - y0) / point
    assert what == "walk" and 0.12 * w < x0 < 0.29 * w and 0.4 * h < y0 < 0.82 * h and far >= 60
    assert abs((math.degrees(math.atan2(x1 - x0, y0 - y1)) - angle + 180) % 360 - 180) < 2
    assert 0 <= x1 < w and 0 <= y1 < h


def test_the_thumbstick_begins_beside_what_is_in_the_way(app, holds):
    hands, bridge = holds(phone.Shown("calm"))
    hands.walk(0, 1)
    (_, x, y, *_), = bridge.done
    bridge.above, bridge.done[:] = [(x - 40, y - 40, x + 40, y + 40)], []
    hands.walk(0, 1)
    (_, a, b, *_), = bridge.done
    assert max(abs(a - x), abs(b - y)) > 40
    bridge.above, bridge.done[:] = [(0, 0, 800, 720)], []
    with pytest.raises(app.inputs.HandsOff):
        hands.walk(0, 1)
    assert not bridge.done


def test_your_finger_ends_the_walk(app, holds):
    """Then it has walked for as long as that touch has lasted."""
    class Stops(phone.Bridge):
        def walk(self, x0, y0, x1, y1, ms):
            self.cancels = 1
            return super().walk(x0, y0, x1, y1, ms // 4)
    hands, bridge = holds(phone.Shown("calm"))
    bridge.__class__ = Stops
    with pytest.raises(app.inputs.HandsOff):
        hands.walk(0, 4)
    assert hands.user_active() and hands.walked == pytest.approx(1, abs=0.1)


# ---- turning there. It looks at the floor afterwards, so it doesn't try out first how far a swipe goes
@pytest.mark.parametrize("angle", [90, -30, 170])
def test_turns_by_so_many_points_as_this_phone_needs(app, holds, angle):
    hands, bridge = holds(phone.Shown("calm"), turn=2.0)
    assert hands.knows_turns and not hands.eight
    hands.turn(angle)
    assert all(what == "swipe" for what, *_ in bridge.done)
    assert sum(x1 - x0 for _, x0, _, x1, _ in bridge.done) / bridge.point == pytest.approx(angle / 2, abs=1)


def test_a_long_turn_in_the_lobby_keeps_away_from_the_buttons_there(app, holds):
    """They are on the right, down to the middle. One that begins on a button turns nothing."""
    hands, bridge = holds(phone.Shown("calm"), turn=0.5)
    hands.turn(-170)
    assert sum(x1 - x0 for _, x0, _, x1, _ in bridge.done) / bridge.point == pytest.approx(-340, abs=3)
    assert max(x0 for _, x0, *_ in bridge.done) < 0.75 * phone.SIZE[0], bridge.done


def test_finds_out_in_the_lobby_how_far_a_swipe_turns(app, holds):
    hands, bridge = holds(phone.Shown("calm"), turn=None)
    before = bridge.world.now
    assert not hands.knows_turns
    hands.turn(30)
    (_, x0, _, x1, _), = bridge.done
    assert (x1 - x0) / bridge.point == pytest.approx(30, abs=1) and bridge.world.now - before < 0.5
    hands.went(42)
    assert hands.knows_turns and hands.cfg["turn"] == pytest.approx(1.4, abs=0.03)
