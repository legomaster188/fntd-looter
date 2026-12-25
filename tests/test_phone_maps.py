"""What the picture of a phone tells about the map: which night's it is, how the camera stands there and how far down it looks. On screens
of all shapes, and with nothing that the app's older OpenCV doesn't have (see phone.OLDER)."""
import dataclasses
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
import shapes  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from practice import at  # noqa: E402
from test_maps import MAPS, Night  # noqa: E402

FRONT, RIGHT = [at(-45, 45), at(-15, 20), at(40, 24)], [at(80, 42), at(105, 18), at(140, 40)]
SCREENS = {"16 to 9": dict(size=(1280, 720), point=2.0, side=0), "19.5 to 9": {}, "20 to 9": dict(size=(1600, 720), point=2.33, side=50),
           "21 to 9": dict(size=(1680, 720), point=1.6, side=60)}
ONE = {**dict.fromkeys(PhoneMap.PRICES, 1), "1": 0, "4": 0}                 # so many of each unit can stand there
EACH = pytest.mark.parametrize("name", [one.name for one in MAPS])
SOME = pytest.mark.parametrize("name", ["Game 1, Night 1", "Game 2, Night 1", "Christmas 1-1"])


class PhoneNight(Night, PhoneMap):
    """The map of a night on a phone."""


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    with phone.on_android(tmp_path_factory.mktemp("app")) as it:
        yield it


def known(app, name):
    return next(one for one in app.plans.MAPS if one.name == name)


def look(app, img, among=None):
    """(the map, how the camera stands there) as the macro finds them on a phone, or None."""
    return app.maps.find(img, among or app.plans.MAPS, app.camera.tilt(app.camera.upright(img)), app.maps.SURER)


# ---- which map it is
@EACH
@pytest.mark.parametrize("screen, beside, down, back", [("16 to 9", -13, 19, 18), ("19.5 to 9", 6, 28, 13), ("20 to 9", -5, 24, 16),
                                                        ("21 to 9", 13, 22, 19)], ids=list(SCREENS))
def test_finds_the_map_and_how_the_camera_stands(app, name, screen, beside, down, back):
    world = PhoneNight(known(app, name), beside, down=down, back=back, **SCREENS[screen])
    found = look(app, world.frame())
    assert found and found[0].name == name and world.off(found[1]) < 0.03, (found, found and world.off(found[1]))


@pytest.mark.parametrize("picture, name, corner, there", [("start_christmas", "Christmas 1-1", (-1.7, -10.4), (922, 388)),
                                                          ("start_game1", "Game 1, Night 1", (0.3, -21.5), (737, 278))], ids=["christmas", "game 1"])
def test_finds_it_on_real_pictures(app, picture, name, corner, there):
    """Taken when a match had just begun. The corner of the path is where it was seen by eye."""
    img = phone.shot(picture)
    one, view = look(app, img)
    x, y, _ = view.on_screen(*corner, img.shape)
    assert one.name == name and math.dist((x * img.shape[1], y * img.shape[0]), there) < 15, (one.name, view)


def test_finds_none_on_all_the_other_pictures(app):
    """There you have walked somewhere else, or there is no map at all."""
    for path in phone.SHOTS.glob("*.jpg"):
        if not path.stem.startswith("start"):
            found = look(app, phone.shot(path.stem))
            assert found is None, (path.stem, found)


@SOME
@pytest.mark.parametrize("x, z", [(14, 0), (-9, -12), (0, 16)])
def test_finds_none_after_you_have_walked_away(app, name, x, z):
    """Else units would go to places that are somewhere else. It knows which night it is, so there is no other map that fits better."""
    one = known(app, name)
    walked = dataclasses.replace(one, ways=tuple(tuple((a - x, b - z) for a, b in way) for way in one.ways))
    for beside in -25, 7, 40:
        found = look(app, PhoneNight(walked, beside).frame(), [one])
        assert found is None, (beside, found)


@SOME
def test_finds_it_again_after_a_swipe(app, name):
    one = known(app, name)
    world = PhoneNight(one)
    view = look(app, world.frame())[1]
    world.on_swipe(1100, 350, 1100 - 40 * world.point, 350)
    again = one.find(world.frame(), view)
    assert again is not view and world.off(again) < 0.03, world.off(again)


# ---- how far down the camera looks
@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("down", [12, 18, 24, 30, 34, 40])
def test_reads_how_far_down_the_camera_looks(app, screen, down):
    """The game picks 18 to 30 degrees. But a finger that turns the camera tilts it as well, so on a phone that can be anything."""
    world, seen = PhoneMap([FRONT, RIGHT], down=down, **SCREENS[screen]), []
    for world.yaw in range(0, 360, 72):
        seen.append(app.camera.upright(world.frame()))
    assert app.camera.tilt(sum(seen)) == pytest.approx(down, abs=1 if down < 32 else 2.5)


@pytest.mark.parametrize("picture, down", [("start_christmas", 28.5), ("start_game1", 28.5)])
def test_reads_it_on_real_pictures(app, picture, down):
    """The map says the same, without knowing that."""
    img = phone.shot(picture)
    assert app.camera.tilt(app.camera.upright(img)) == pytest.approx(down, abs=1)
    _, view = app.maps.find(img, app.plans.MAPS, None, app.maps.SURER)
    assert math.degrees(view.down) == pytest.approx(down, abs=1)


def test_finds_the_edges_of_what_stands_there(app):
    """Bars that lean this way and that, some lighter and some darker than what is behind them: each has two sides."""
    img, sides = np.full((295, 640), 110, np.uint8), []
    for i, lean in enumerate((-30, -12, 0, 8, 25)):
        x, over = 80 + 105 * i, 120 * math.tan(math.radians(lean))
        a, b, c, d = (x, 80), (x + 30, 80), (x + 30 + over, 200), (x + over, 200)
        cv2.fillPoly(img, [np.int32(np.round(np.array((a, b, c, d)) * 16))], 60 if i % 2 else 190, cv2.LINE_AA, 4)
        sides += [(*a, *d), (*b, *c)]
    found = app.camera._edges(img, np.full(img.shape, 255, np.uint8))
    found = [(*one[:2], *one[2:]) if one[1] < one[3] else (*one[2:], *one[:2]) for one in found]
    assert len(found) == len(sides)
    for side in sides:
        assert min(np.abs(np.subtract(one, side)).max() for one in found) < 2.5, (side, found)
    assert app.camera._edges(np.full((295, 640), 110, np.uint8), np.full(img.shape, 255, np.uint8)) is None


# ---- playing on it
@EACH
def test_the_first_unit_is_down_early_and_next_to_the_path(app, monkeypatch, name):
    """Before anybody comes out, and without looking round."""
    one = known(app, name)
    world = PhoneNight(one, money=600)
    play(app, monkeypatch, world, 8, lambda: world.units)
    assert world.units and one.away(world.units[0]["x"], -world.units[0]["z"]) < 10 and not world.wrong, (world.wrong, world.said)
    assert abs(sum(angle for angle, *_ in world.swiped)) < 120 and any("knows this map" in text for _, text in world.said), (world.swiped, world.said)


@SOME
def test_all_units_reach_the_path(app, monkeypatch, name):
    one = known(app, name)
    world = play(app, monkeypatch, PhoneNight(one, money=600, income=60, reach=11), 60)
    away = [round(one.away(u["x"], -u["z"]), 1) for u in world.units]
    assert len(world.units) >= 6 and max(away) < 11 and np.median(away) < 8, (away, world.said)
    assert world.lives > 90 and not world.wrong, (world.lives, world.wrong, world.said)


def test_goes_on_after_your_finger_has_turned_the_camera(app, monkeypatch):
    """It knows where its units are all the same."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=700, income=40, caps=ONE), 30)
    there, world.bridge.yours, world.income = list(world.units), world.now, 70
    world.yaw += 25
    play(app, monkeypatch, world, 50)
    assert len(there) == 2 and min(u["level"] for u in there) >= 2 and not world.wrong, (there, world.wrong, world.said)
    assert world.bot.match.view and world.off(world.bot.match.view) < 0.03, world.said


@pytest.mark.parametrize("plays, chosen", [((1, 1), None), (None, {"game": 1, "night": 1, "level": "Easy"}), (None, None)],
                         ids=["the votes said which night", "it was chosen", "nobody knows"])
def test_a_map_has_to_fit_well(app, monkeypatch, plays, chosen):
    """On a PC less is enough when it knows the night."""
    asked, find = [], app.maps.find
    monkeypatch.setattr(app.maps, "find", lambda img, which, tilt, sure: asked.append(sure) or find(img, which, tilt, sure))
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=600), 0.1, night=chosen)
    world.bot.plays = plays
    play(app, monkeypatch, world, 5)
    assert world.bot.match.view and set(asked) == {app.maps.SURER}, (asked, world.said)


# ---- what isn't there
def test_places_behind_a_button_do_not_count(app, monkeypatch):
    """Neither for a unit nor for whether the best places are in sight."""
    world = PhoneNight(known(app, "Game 1, Night 1"), money=100)
    play(app, monkeypatch, world, 5)
    x, y, away, which = world.bot._in_sight()
    assert len(x) > 20 and not any(app.layout.inside(*place, app.layout.now.hud) for place in zip(x, y))


def test_nothing_is_ever_sold(app, monkeypatch):
    """There is no Endless on a phone. Not even its card counts as open."""
    world = PhoneMap([FRONT])
    play(app, monkeypatch, world, 0.1)
    done = list(world.bridge.done)
    assert world.runner.hands.sell(lambda: True) is False and world.bridge.done == done


@pytest.mark.parametrize("name", ["Blue_Fox99", "abc", "NightGuard_87"])
def test_whose_unit_it_is(app, name):
    """On a phone the line above the card is as wide as that."""
    for picture in "card_800", "card_1200":
        img = phone.shot(picture)
        card = app.vision.unit_card(img)
        _, middle, _, y, w, h = card.buttons
        shapes.owner(img, name, middle + w / 2, y - 4.9 * h, min(0.41 * h, 3.61 * w / len(f"Owner: @{name}")))
        letters = app.vision.owner(img, card)
        assert app.vision.is_name(letters, name) and app.vision.is_name(letters, "Somebody") is False, app.vision.name_in(letters)
