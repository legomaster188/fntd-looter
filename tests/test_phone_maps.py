"""What the picture of a phone tells about the map: which night's it is, how the camera stands there and how far down it looks. On screens
of all shapes, and with nothing that the app's older OpenCV doesn't have (see phone.OLDER)."""
import dataclasses
import itertools
import math
import re
import sys
import time
import tracemalloc
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
import shapes  # noqa: E402
import test_phone_practice  # noqa: E402
from phone import PhoneMap, play  # noqa: E402
from practice import at  # noqa: E402
from test_maps import LESS_SEEN, MAPS, START, Jumping, Night, Tall, _meets, colours, reached  # noqa: E402
from test_phone_end import ended  # noqa: E402

FRONT, RIGHT, BACK = [at(-45, 45), at(-15, 20), at(40, 24)], [at(80, 42), at(105, 18), at(140, 40)], [at(140, 42), at(185, 18), at(225, 40)]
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
    return next(one for one in (*app.plans.MAPS, *app.plans.LESS_SEEN) if one.name == name)


def walked(one, x, z):
    """The same map as you have it before you after a walk of so many studs."""
    moved = lambda ways: tuple(tuple((a - x, b - z) for a, b in way) for way in ways)
    return dataclasses.replace(one, ways=moved(one.ways), shown=moved(one.shown), more=moved(one.more))


def look(app, img, among=None):
    """(the map, how the camera stands there) as the macro finds them on a phone, or None."""
    return app.maps.find(img, among or app.plans.MAPS, app.camera.tilt(app.camera.upright(img)), app.maps.SURER)


# ---- a touch that gets lost
class LosesOne(PhoneNight):
    """The first touch on the map at the upper left gets lost, with a unit in hand. Or what Confirm has bought there."""
    what, lost = "touch", None

    def on_tap(self, x, y):
        if self.what == "touch" and self.lost is None and self.holding and x < 0.42 * self.w and 0.2 * self.h < y < 0.65 * self.h:
            self.lost = x / self.w, y / self.h
        else:
            super().on_tap(x, y)

    def on_click(self):
        if self.what == "Confirm" and self.lost is None and self.holding:
            self.lost, self.holding = self.cursor, None
        else:
            super().on_click()


@pytest.mark.parametrize("what", ["touch", "Confirm"])
@pytest.mark.parametrize("name", ["Game 1, Night 1", "Game 1, Night 3"])
def test_what_gets_lost_once_takes_no_places_away(app, monkeypatch, name, what):
    """On a PC that can be the chat, which is open and swallows the click. So it placed nothing more on that part of the map, for the whole match, and
    with that at up to half as much of the path."""
    one, have = known(app, name), []
    for what in None, what:
        world = LosesOne(one, money=7000, income=0, caps=dict.fromkeys(PhoneMap.PRICES, 20))
        world.what = what
        play(app, monkeypatch, world, 60, lambda: len(world.units) >= 11, slots=["2", "3"], upgrade=False)
        have.append(reached(one, [(u["x"], -u["z"]) for u in world.units]))
        assert bool(world.lost) == bool(what) and len(world.units) >= 11 and not world.wrong, (world.lost, world.said)
    assert have[1].min() > 0.9 * have[0].min(), (have, world.said)


def test_an_open_chat_that_it_does_not_see_costs_some_touches_and_not_the_night(app, monkeypatch):
    """Roblox can draw its button another way. Every touch there was swallowed then, and two units stood after a minute and a half."""
    monkeypatch.setattr(app.touch, "open_chat", lambda *_: None)
    world = PhoneNight(known(app, "Game 1, Night 1"), money=7000, income=0, caps=dict.fromkeys(PhoneMap.PRICES, 20), chatting=True)
    play(app, monkeypatch, world, 60, lambda: len(world.units) >= 11, slots=["2", "3"], upgrade=False)
    assert len(world.units) >= 11 and not world.wrong, (len(world.units), world.said)


# ---- Confirm
@pytest.mark.parametrize("name", ["Christmas 1-1", "Game 1, Night 1"])
def test_places_units_while_robloxs_thumbstick_lies_on_confirm(app, monkeypatch, name):
    """It rests in its corner until something touches the floor on the left, and in every match it is there again. So nothing was placed for more
    than twenty seconds."""
    world = PhoneNight(known(app, name), money=1500, income=0, resting=True)
    start = world.now
    play(app, monkeypatch, world, 25, lambda: world.units, christmas=name.startswith("Christmas"))
    assert world.units and world.now - start < 5.5 and not world.wrong, (world.now - start, world.wrong, world.said)


def test_a_slot_is_not_full_because_confirm_was_not_there(app, monkeypatch):
    """Whatever hides it. After two tries in vain that slot was left alone, and in the next matches, too."""
    world = PhoneNight(known(app, "Game 1, Night 1"), money=700, income=0)
    play(app, monkeypatch, world, 25, lambda: world.units, slots=["2"])
    assert len(world.units) == 1
    world.money, sees = 5000, app.touch.confirm_button
    monkeypatch.setattr(app.touch, "confirm_button", lambda img: None)
    play(app, monkeypatch, world, 60, lambda: sum(world.bot.match.unplaced.values()) >= 3)
    assert sum(world.bot.match.unplaced.values()) >= 3 and not world.bot.match.slots["2"].capped and not world.bot.limits, world.said
    monkeypatch.setattr(app.touch, "confirm_button", sees)
    play(app, monkeypatch, world, 60, lambda: len(world.units) > 1)
    assert len(world.units) > 1 and not world.wrong, (world.wrong, world.said)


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
@pytest.mark.parametrize("x, z", [(14, -8), (-9, -12), (0, 16)])       # not along a straight piece of the path: that looks the same from everywhere
def test_finds_none_after_you_have_walked_away(app, name, x, z):
    """Else units would go to places that are somewhere else. It knows which night it is, so there is no other map that fits better."""
    one = known(app, name)
    for beside in -25, 7, 40:
        found = look(app, PhoneNight(walked(one, x, z), beside).frame(), [one])
        assert found is None, (beside, found)


@SOME
def test_finds_it_again_after_a_swipe(app, name):
    one = known(app, name)
    world = PhoneNight(one)
    view = look(app, world.frame())[1]
    world.on_swipe(1100, 350, 1100 - 40 * world.point, 350)
    again = one.find(world.frame(), view)
    assert again is not view and world.off(again) < 0.03, world.off(again)


@EACH
def test_the_quick_way_to_look_at_the_map_sees_the_same(app, name):
    """A phone does that at every picture, so it takes no detours. This is the plain way to do it."""
    one = known(app, name)
    img = PhoneNight(one, 8).frame()
    seen, looks = app.maps.Seen(img), np.array(one.looks)
    small = cv2.GaussianBlur(cv2.resize(img, (seen.w, seen.h), interpolation=cv2.INTER_AREA), (0, 0), 0.7)
    b, g, r = np.moveaxis(np.log2(small.astype(np.float32) + 3), 2, 0)
    dots = np.stack([(b + g + r) / 3, 1.5 * (r - g), 1.5 * (b - (r + g) / 2)], axis=-1).reshape(-1, 3)
    dots = np.vstack([dots, np.zeros((1, 3), np.float32)])
    assert np.allclose(seen.look, dots, rtol=0, atol=1e-5)
    view = look(app, img, [one])[1]
    views = view.turned(np.append(view.turn, np.radians(np.arange(0, 360, 1.5))))
    a, b = (seen.places(side, views) for side in one.edges(app.maps.CLOSE))
    there, apart, size = seen.fine[a] & seen.fine[b], dots[a] - dots[b], np.linalg.norm(looks)
    same = apart @ np.float32(looks / size)
    other = np.sqrt(np.maximum(0, (apart ** 2).sum(axis=-1) - same ** 2))
    plain = (np.clip((2 * same - other) / size, 0, 1) * there).sum(axis=1) / (there.sum(axis=1) + app.maps.LITTLE * there.shape[1])
    assert np.allclose(one.fits(seen, app.maps.CLOSE, views), plain, rtol=0, atol=1e-5) and plain[0] == pytest.approx(view.fits, abs=0.01)


def test_a_look_at_the_map_is_no_hard_work_for_a_phone(app, monkeypatch):
    """At every look it worked out how bright 281,000 dots are to the eye, three colours each, although there are only 256 different ones: that
    was a fifth of the whole look. And it laid 1,800 views over the picture at once. Half of that time went for 25 MB of memory."""
    img, most = phone.shot("start_game1"), []
    one, view = look(app, img)
    monkeypatch.setattr(np, "log2", None)
    assert one.find(img, view) is view
    for find in lambda: one.find(img, view.after(20), True, True), lambda: app.maps.find(img, [one], None, app.maps.SURER):
        tracemalloc.start()
        try:
            assert find()
            most.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    assert max(most) < 12e6, most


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


# ---- how far the camera has turned
@EACH
def test_measures_a_turn_on_every_map(app, name):
    """Two pictures of a dark map have little in common, so it couldn't tell for one of four of these, or it was wrong. But the camera only
    ever goes around you, and there are not many ways to do that."""
    wrong, silent = [], 0
    for k, (down, angle) in enumerate(itertools.product((15, 19, 23, 27), (1.5, -3, 5, -8))):
        world = PhoneNight(known(app, name), 7 * k % 40 - 20, down=down, back=13 + k % 7, **list(SCREENS.values())[k % 4])
        world.advance(20)
        before = app.camera.small(world.frame())
        world.yaw += angle
        world.advance(1)                                # the enemies walk on meanwhile
        seen = app.camera.Change(before, app.camera.small(world.frame()), app.camera.Eye(down + 0.5)).angle
        silent += seen is None
        if seen is not None and abs(seen - angle) > 0.6:
            wrong.append((down, angle, seen))
    assert not wrong and silent <= 4, (wrong, silent)


def test_measures_turns_by_the_tilt_that_it_has_read(app, monkeypatch):
    """Then there is only one thing left to find out. The very first swipe is measured like that as well."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    eyes, change = [], app.camera.Change
    monkeypatch.setattr(app.camera, "Change", lambda a, b, eye=None, *finger: eyes.append(eye) or change(a, b, eye, *finger))
    world = PhoneMap([FRONT, BACK], money=1500, income=70, down=29)
    play(app, monkeypatch, world, 60)
    assert len(eyes) >= 2 and all(eye and abs(eye.down - 29) <= 1 for eye in eyes), (eyes, world.said)


@EACH
def test_finds_its_units_again_after_looking_round(app, monkeypatch, name):
    """It never comes back to exactly the same direction. On a dark map it couldn't tell how far that was off, looked round some more for
    something that it knew, and tapped beside its units after that."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = PhoneNight(known(app, name), money=3000, income=0, begins=8, down=26, strong=False)
    play(app, monkeypatch, world, 60, lambda: len(world.units) >= 2, christmas=name.startswith("Christmas"))
    bot, hands, began = world.bot, world.runner.hands, len(world.swiped)
    hands.cfg["turn"] = 1.0
    for to, slip in (1, 1.03), (0, 0.98):
        bot.observe()
        world.far = slip
        bot._face(hands, to)
    off = [math.dist((unit.fx * world.w, unit.fy * world.h), world.to_screen(real["x"], 0.0, real["z"])[:2]) for unit, real in zip(bot.match.units, world.units)]
    assert len(world.swiped) - began <= 3 and off and max(off) < 14, (world.swiped[began:], off, bot.match.eye)


def test_two_maps_are_not_the_same_place(app):
    """So that it doesn't make up an angle where there is none."""
    shots = {name: app.camera.small(phone.shot(name)) for name in ("start_christmas", "start_game1", "calm", "votes_game1", "card_800", "end_lost")}
    for a, b in itertools.permutations(shots, 2):
        assert app.camera.Change(shots[a], shots[b]).angle is None, (a, b)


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


@EACH
def test_all_units_reach_the_path(app, monkeypatch, name):
    """And every way that the enemies come."""
    one = known(app, name)
    world = play(app, monkeypatch, PhoneNight(one, money=600, income=60, reach=19), 60)
    away = [round(one.away(u["x"], -u["z"]), 1) for u in world.units]
    assert len(world.units) >= 6 and max(away) < 14 and np.median(away) < 8, (away, world.said)
    have = reached(one, [(u["x"], -u["z"]) for u in world.units])
    assert have.min() > 0.5 * have.max() and world.lives > 90 and not world.wrong, (world.lives, have, world.wrong, world.said)


@pytest.mark.parametrize("name, beside, most", [("Christmas 2-3", 60, 3.4), ("Christmas 2-3", 90, 3.4), ("Game 2, Night 2", -30, 4.5)])
def test_turns_to_where_it_sees_every_way(app, monkeypatch, name, beside, most):
    """Many directions show about as many good places, but in some of them most are for one way. Whoever came the other way met few units."""
    one = known(app, name)
    world = play(app, monkeypatch, PhoneNight(one, beside, money=1500, income=60, reach=14), 55)
    have = reached(one, [(u["x"], -u["z"]) for u in world.units])
    assert have.min() > most and not world.wrong, (have, world.swiped, world.said)


@pytest.mark.parametrize("name", ["Game 2, Night 1", "Game 2, Night 4", "Christmas 1-1", "Christmas 1-5"])
def test_one_turn_is_enough(app, monkeypatch, name):
    """Wherever you look, and also if the swipe goes a little too far or not far enough: every one takes a second, and there the buttons
    hide so much that not every direction is good."""
    bot, again = play(app, monkeypatch, PhoneNight(known(app, name)), 0.1).bot, []
    for turn in range(0, 360, 8):
        for off in 0.95, 1.05:
            down, back = math.radians(18 + turn % 13), 13 + turn % 6
            view = app.maps.Stands(*app.maps.stand(math.radians(turn), down, back).tolist(), 0.7, back * math.cos(down))
            bot.match = app.bot.Match(0.0, map=known(app, name), view=view)
            angle = bot._watch(1.0)
            bot.match.view, bot.match.looked = view.after(angle * off), 1
            if bot._watch(2.0):
                again.append((turn, off, angle, bot._watch(2.0)))
    assert not again


@pytest.mark.parametrize("name, beside, far", [("Christmas 1-1", 130, 0.6), ("Christmas 1-1", 130, 1.0), ("Christmas 1-3", 130, 1.25), ("Christmas 1-5", -110, 1.6)])
def test_the_map_tells_how_far_a_swipe_turns(app, monkeypatch, name, beside, far):
    """The first turn also has to find that out for all the others, and most matches need just one. Two pictures of a dark map have too
    little in common to tell."""
    world = PhoneNight(known(app, name), beside, money=1500, begins=14, far=far)
    play(app, monkeypatch, world, 14, lambda: world.units)
    assert world.swiped and world.runner.cfg["turn"] == pytest.approx(far, rel=0.05), (world.swiped, world.said)


@pytest.mark.parametrize("name, beside, far", [("Christmas 1-1", 130, 0.6), ("Christmas 1-5", -110, 1.6)])
def test_the_map_tells_that_a_swipe_turns_another_way_now(app, monkeypatch, name, beside, far):
    """It has kept a length that is wrong, so it turns twice in this match, but not in the next ones."""
    world = PhoneNight(known(app, name), beside, money=1500, begins=14, far=far)
    play(app, monkeypatch, world, 14, lambda: world.units, turn=1.0)
    assert world.swiped and world.runner.cfg["turn"] == pytest.approx(far, rel=0.03), (world.swiped, world.said)


@pytest.mark.parametrize("found, turns", [(5, 0), (3, 1), (0, 3)])
def test_the_turns_to_find_the_map_do_not_count_as_those_to_a_clear_view(app, monkeypatch, found, turns):
    """It may have turned all round until the path was in sight. Then the buttons can still hide the best places."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1")), 10, slots=[])
    bot, m = world.bot, world.bot.match
    assert m.view
    m.around, m.looked, m.turns = found, found, turns
    monkeypatch.setattr(bot, "_shows", lambda view: (abs(m.view.turn_to(view)) > 1, 1))
    assert (bot._watch(world.now) != 0) == (turns < app.bot.OFTEN)


@pytest.mark.parametrize("name, beside, far", [("Christmas 2-3", -60, 0.7), ("Game 1, Night 1", 60, 0.7), ("Christmas 2-3", 25, 0.7), ("Christmas 1-3", 20, 1.0)])
def test_measures_the_first_turn_on_a_dark_map(app, monkeypatch, name, beside, far):
    """Two pictures of it have no more than 20 to 40 things in common, and all of them say the same. With fewer it measures the next turn."""
    world = PhoneNight(known(app, name), beside, far=far)
    world.advance(9)
    monkeypatch.setattr(time, "sleep", world.advance)
    monkeypatch.setattr(time, "monotonic", lambda: world.now)
    app.android.begin(phone.Bridge(world))
    hands, begins = app.touch.TouchHands(lambda: True, {**app.config.DEFAULTS, "turn": None}), world.yaw
    hands.begin()
    app.android.grab()
    assert hands.focus(app.android.GAME.hwnd)
    hands.key("RIGHT", app.camera.hold(72))
    if not hands.cfg["turn"]:
        world.advance(app.touch.AGAIN_S)
        begins = world.yaw
        hands.key("RIGHT", app.camera.hold(72))
    assert hands.cfg["turn"] == pytest.approx(far, rel=0.04) and world.yaw - begins == pytest.approx(72, abs=4)


def test_a_view_that_hardly_fits_does_not_tell_that(app, monkeypatch):
    """All later turns go by it, and the map finds itself again also where it isn't that sure."""
    find = app.maps.Map.find

    def hardly(self, img, last, *more):
        view = find(self, img, last, *more)
        return view if view is None or view is last else dataclasses.replace(view, fits=0.47)
    monkeypatch.setattr(app.maps.Map, "find", hardly)
    world = PhoneNight(known(app, "Christmas 1-1"), 130, money=1500, begins=14, far=0.6)
    play(app, monkeypatch, world, 14, lambda: world.units, turn=1.0)
    assert world.swiped and world.runner.cfg["turn"] == 1.0, (world.swiped, world.said)


class Film(PhoneNight):
    """Another app shows a film in a small window on top of the map."""
    AT = 936, 252, 1358, 446

    def frame(self):
        img, (x0, y0, x1, y1) = super().frame(), self.AT
        img[y0:y1, x0:x1] = cv2.resize(phone.shot("full"), (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
        return img


@pytest.mark.parametrize("name, at", [(name, Film.AT) for name in ("Game 1, Night 3", "Christmas 1-1", "Christmas 1-3", "Christmas 1-5")]
                                     + [("Game 1, Night 3", (0, 252, 422, 446)), ("Christmas 1-5", (0, 252, 422, 446))])
def test_what_another_app_shows_is_not_the_map(app, monkeypatch, name, at):
    """It knows where that is, and goes by the rest. The second place is at the very edge."""
    one = known(app, name)
    monkeypatch.setattr(Film, "AT", at)
    world = play(app, monkeypatch, Film(one, money=600), 0.1)
    world.bridge.above = [Film.AT]
    play(app, monkeypatch, world, 10, lambda: world.units)
    assert any("knows this map" in text for _, text in world.said) and not world.wrong, (world.wrong, world.said)
    assert world.units and one.away(world.units[0]["x"], -world.units[0]["z"]) < 10, world.said


@pytest.mark.parametrize("at", [Film.AT, (0, 252, 422, 446), (1139, 0, 1561, 194)])
def test_what_another_app_shows_does_not_tell_whether_the_camera_has_turned(app, monkeypatch, at):
    """It stays where it is when the camera turns. The other two places are at the very edge."""
    monkeypatch.setattr(Film, "AT", at)
    world = play(app, monkeypatch, Film(known(app, "Game 2, Night 2"), money=600), 0.1)       # that one shows about 50 things
    world.bridge.above = [at]
    play(app, monkeypatch, world, 1)
    seen, (x0, y0, x1, y1) = world.bot._sight().things[0], (n * app.camera.WIDE / 1561 for n in at)
    assert seen and not any(x0 < k.pt[0] < x1 and y0 < k.pt[1] < y1 for k in seen)


def test_goes_on_after_your_finger_has_turned_the_camera(app, monkeypatch):
    """It knows where its units are all the same."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=700, income=40, caps=ONE), 30)
    there, world.bridge.yours, world.income = list(world.units), world.now, 70
    world.yaw += 25
    play(app, monkeypatch, world, 50)
    assert len(there) == 2 and min(u["level"] for u in there) >= 2 and not world.wrong, (there, world.wrong, world.said)
    assert world.bot.match.view and world.off(world.bot.match.view) < 0.03, world.said


@pytest.mark.parametrize("name, turned, down", [("Game 1, Night 1", 25, 33), ("Game 1, Night 1", -40, 33), ("Game 1, Night 3", -30, 17),
                                                ("Game 2, Night 1", 40, 30), ("Christmas 1-1", 10, 38), ("Christmas 2-3", -20, 15)])
def test_goes_on_after_your_finger_has_tilted_it_as_well(app, monkeypatch, name, turned, down):
    """One swipe does both on a phone. It tapped beside its units after that, or stood around for ten seconds and forgot the map."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=40, caps=ONE), 30, christmas=name.startswith("Christmas"))
    world.bridge.yours, world.income = world.now, 70
    world.yaw, world.down = world.yaw + turned, math.radians(down)
    assert len(world.units) == 2 and all(u["level"] == 1 for u in world.units), world.units
    play(app, monkeypatch, world, 8)                     # for five of those it waits until you are done
    bot = world.bot
    assert bot.match.view and world.off(bot.match.view) < 0.04 and abs(bot.match.eye.down - down) < 2.5, (bot.match.view, world.said)
    play(app, monkeypatch, world, 40)
    assert max(u["level"] for u in world.units) > 1 and not world.wrong, (world.units, world.wrong, world.said)


@pytest.mark.parametrize("name, turned, down, when", [("Game 1, Night 1", 25, 33, 30), ("Game 1, Night 1", -60, 28, 30), ("Game 1, Night 2", 50, 33, 9),
                                                      ("Game 1, Night 2", -50, 33, 9)])
def test_keeps_the_map_while_it_does_not_find_it_again(app, monkeypatch, name, turned, down, when):
    """Something is in front of it after your finger was there. Until it has found out how the camera stands now, the enemies seem to walk
    somewhere else, and by that it would give up the right map."""
    find, fails = app.maps.Map.find, []

    def later(self, img, last, still=True, *more):
        if not still and len(fails) < 2:
            return fails.append(world.now)
        return find(self, img, last, still, *more)
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=0, caps=ONE), when)
    monkeypatch.setattr(app.maps.Map, "find", later)
    world.bridge.yours, world.yaw, world.down = world.now, world.yaw + turned, math.radians(down)
    play(app, monkeypatch, world, 16)
    view = world.bot.match.view
    assert len(fails) == 2 and view and world.off(view) < 0.04 and not world.wrong, (fails, view, world.wrong, world.said)
    assert not any("failed" in text for _, text in world.said), world.said


@pytest.mark.parametrize("name, down", [("Game 1, Night 1", 34), ("Game 1, Night 3", 16), ("Christmas 1-1", 36)])
def test_knows_the_map_again_after_you_have_looked_somewhere_else(app, monkeypatch, name, down):
    """You look the other way, and the camera is tilted now. Either it has turned back by itself, or it goes on without the map. Then you turn
    it once more."""
    world = play(app, monkeypatch, PhoneNight(known(app, name), money=700, income=0, caps=ONE), 30, christmas=name.startswith("Christmas"))
    before, world.bridge.yours = world.yaw, world.now
    world.yaw, world.down = world.yaw + 170, math.radians(down)
    play(app, monkeypatch, world, 20)
    view = world.bot.match.view
    assert view is None or world.off(view) < 0.04, (view, world.said)
    world.bridge.yours, world.yaw = world.now, before + 12
    play(app, monkeypatch, world, 24)
    view = world.bot.match.view
    assert view and world.off(view) < 0.04, (view, world.bot.match.eye, world.said)


def test_does_not_find_a_map_that_you_have_walked_away_on(app):
    """Then the path is somewhere else, and every place on the map would be wrong."""
    world = PhoneNight(known(app, "Game 1, Night 1"), down=26)
    world.advance(12)
    one, view = look(app, world.frame())
    for x, z, turned, down in (12, 10, 20, 33), (-15, 5, -60, 18), (0, 18, 140, 38), (9, -14, 80, 15), (20, 20, -120, 29):
        found = one.find(PhoneNight(walked(one, x, z), turned, down=down).frame(), view, False)
        assert found is None, (x, z, turned, down, found)


@pytest.mark.parametrize("plays, chosen, reads", [((1, 1), None, True), ((1, 1), None, False), (None, {"game": 1, "night": 1, "level": "Easy"}, True),
                                                  (None, None, True)],
                         ids=["the votes said which night", "it can't read the tilt", "it was chosen", "nobody knows"])
def test_a_map_has_to_fit_well(app, monkeypatch, plays, chosen, reads):
    """On a PC less is enough when it knows the night. Of 137 pictures of a phone whose player had walked away one fits as well as that, and 14 do
    when the picture doesn't say how far down the camera looks."""
    asked, find = [], app.maps.find
    monkeypatch.setattr(app.maps, "find", lambda img, which, tilt, sure, *others: asked.append((sure, bool(tilt))) or find(img, which, tilt, sure, *others))
    if not reads:
        monkeypatch.setattr(app.camera, "tilt", lambda upright: None)
    monkeypatch.setattr(app.maps, "SAID", 0.99)        # so it has to look more than once
    monkeypatch.setattr(app.maps, "SURER", 0.98)
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=600), 0.1, night=chosen)
    world.bot.plays = plays
    play(app, monkeypatch, world, 5)
    assert asked and all(sure == (0.99 if plays and tilt else 0.98) for sure, tilt in asked), (asked, world.said)
    assert asked[-1][1] == reads, asked


# only nights that somebody has lost on a phone, and those whose map it knows since then: with a path up to 130 studs away
FEWER = "Christmas 1-2", "Christmas 2-1", "Christmas 2-2", "Christmas 2-5"
NEW = ("Game 1, Night 4", "Game 1, Night 5", "Game 1, Night 6", "Game 2, Night 3", "Game 2, Night 4", "Game 2, Night 5", "Game 2, Night 6",
       "Christmas 1-4", "Christmas 2-4")


def begins(app, monkeypatch, name, looks, **more):
    """A night on that map which the votes have told, with the camera looking there at the start."""
    one = known(app, name)
    christmas, *plays = one.nights[0]
    world = play(app, monkeypatch, PhoneNight(one, looks - START[name], **{**dict(money=600, income=30, reach=12), **more}), 0.05, christmas=christmas)
    world.bot.plays = tuple(plays)
    return world


@pytest.mark.parametrize("name, looks", [("Game 1, Night 1", 285), ("Game 1, Night 1", 225), ("Christmas 1-1", 150), ("Game 2, Night 2", 200)])
def test_looks_round_for_a_map_that_must_be_there(app, monkeypatch, name, looks):
    """On a real phone the camera began up to 70 degrees further left than on a PC, and nothing of the path was in sight. It turned the camera
    12 seconds after the first enemies had come out, and never looked for the map again."""
    world = begins(app, monkeypatch, name, looks)
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=name.startswith("Christmas"))
    m = world.bot.match
    assert m.map is known(app, name) and world.off(m.view) < 0.03, (m.map, world.yaw, world.said)
    assert world.units and world.now < 15 and world.away(world.units[0]) < 10 and not world.wrong, (world.now, world.swiped, world.said)


@pytest.mark.parametrize("name, looks", [(name, looks) for name in FEWER for looks in range(0, 360, 45)]
                         + [(name, looks) for i, name in enumerate(NEW) for looks in range(45 * (i % 2), 360, 90)])
def test_knows_the_maps_of_a_few_more_nights(app, monkeypatch, name, looks):
    """Whichever way the camera looks at first. Players lost these nights: it had to wait there until it saw where the enemies walk, and where the
    camera looks when they begin there is often nothing of the path in sight."""
    world = begins(app, monkeypatch, name, looks)
    play(app, monkeypatch, world, 60, lambda: len(world.units) > 2, christmas=name.startswith("Christmas"))
    m, first = world.bot.match, next((t for t, text in world.said if text.startswith("placed a unit")), math.inf)
    assert m.map is known(app, name) and world.off(m.view) < 0.045, (m.map, world.yaw, world.said)
    assert first < 15 and len(world.units) > 2 and not world.wrong, (first, world.units, world.wrong, world.said)
    assert max(map(world.away, world.units)) < 11 + m.map.half, (world.units, world.said)              # between two turns, too
    off = [math.dist(unit.stands, (real["x"], -real["z"])) / max(1, math.hypot(real["x"], real["z"]) / 50) ** 2 for unit, real in zip(m.units, world.units)]
    assert max(off) < 1.7, (off, world.units)           # they stand on the floor, however high the path is. Far away a pixel is some studs
    x, _, z = world._camera()[0]                        # so far behind you the camera is: that tells how far the next swipe turns it
    assert m.eye.behind == pytest.approx(math.hypot(x, z), abs=2), m.eye


class LoadsLate(PhoneNight):
    """On a slow connection the map comes in late: until then only the bare floor and the walls are there."""

    def __init__(self, one, after, **more):
        super().__init__(one, **more)
        self.after, self.bare = self.now + after, PhoneMap([[(200, 200), (210, 210)]], drawn=self.drawn, **{"on": colours(one)["on"], **more})

    def _background(self):
        if self.now >= self.after:
            return super()._background()
        self.bare.yaw = self.yaw
        return self.bare._background()


@pytest.mark.parametrize("name", ["Game 1, Night 1", "Christmas 1-1"])
def test_a_map_that_comes_after_the_first_units_still_helps_the_next_ones(app, monkeypatch, name):
    """It has looked all round for it by then, in vain, and gone by where the enemies walk."""
    one = known(app, name)
    christmas, *plays = one.nights[0]
    world = play(app, monkeypatch, LoadsLate(one, 20, money=600, income=40, begins=8), 0, christmas=christmas)
    world.bot.plays = tuple(plays)
    play(app, monkeypatch, world, 50, christmas=christmas)
    m, found = world.bot.match, next((t for t, text in world.said if "knows this map" in text), math.inf)
    assert m.map is one and m.view and world.off(m.view) < 0.03 and found < world.after + 6, world.said
    before, later = ([u for u in world.units if (u["born"] < found) == early] for early in (True, False))
    assert before and later and max(map(world.away, later)) < 7.5 + one.half and not world.wrong, (world.units, world.said)
    for unit in m.units:                                # and those that were there before are where they are on the map. Far away a pixel is some studs
        off, far = min((math.dist(unit.stands, (u["x"], -u["z"])), math.hypot(u["x"], u["z"])) for u in world.units)
        assert off < 3 * max(1, far / 50) ** 2, (unit, world.units)
    assert world.bot.nowhere is None                    # so in the next match it looks round for it again


def test_keeps_the_map_where_the_enemies_come_in_high_above_the_floor(app, monkeypatch):
    """For somebody on the floor they would walk far beside the path there."""
    world = begins(app, monkeypatch, "Christmas 2-5", 185, money=300, income=10, begins=3, strong=False)
    play(app, monkeypatch, world, 40, lambda: world.bot.match and world.bot.match.proven, christmas=True)
    assert world.bot.match.map is known(app, "Christmas 2-5") and world.bot.match.proven, world.said


@pytest.mark.parametrize("looks, far", [(240, 0.6), (285, 1.0), (300, 0.8), (315, 1.0)])
def test_measures_a_turn_from_high_above_the_floor(app, monkeypatch, looks, far):
    """You begin on a heap of presents there. So the camera is higher up as well, and what it sees moves less when it turns. As long as it hasn't
    found the map only that tells how far the first swipe has turned it."""
    world = begins(app, monkeypatch, "Christmas 2-5", looks, far=far)
    monkeypatch.setattr(app.maps, "find", lambda *a: None)
    play(app, monkeypatch, world, 30, lambda: world.swiped)
    play(app, monkeypatch, world, 1)
    assert world.runner.cfg["turn"] == pytest.approx(far, rel=0.06), (world.swiped, world.bot.match.eye, world.said)


def test_an_enemy_from_any_door_is_on_the_map(app):
    """Three doors lead to the path of that night, and only the end of those ways is in sight. It took that for another map."""
    one = known(app, "Christmas 2-1")
    assert max(one.away(*spot) for spot in ((62, 48), (24, 84), (-16, 45), (14, 38), (21, -20))) < app.bot.OFF_MAP
    assert min(one.away(*spot) for spot in ((22, 13.3), (22, 46.5), (46, 10))) > app.bot.OFF_MAP


def test_there_is_room_for_twenty_units_at_the_ring(app, monkeypatch, looks=335):
    """The game lets so many of yours stand there. With the camera like this only 16 found a good place at Christmas 2-1: those in front hide
    what is behind them, and the list of the floor was too short. With the money of a real match it got no further than 13."""
    one = known(app, "Christmas 2-1")
    world = PhoneNight(one, looks - START[one.name], money=900000, income=0, caps=dict.fromkeys(PhoneMap.PRICES, 20))
    play(app, monkeypatch, world, 0.05, christmas=True, upgrade=False)
    world.bot.plays = one.nights[0][1:]
    play(app, monkeypatch, world, 60, lambda: len(world.units) >= 20)
    assert len(world.units) >= 20 and not world.wrong, (len(world.units), world.wrong, world.said)


def test_does_not_know_them_if_nobody_has_said_which_night_it_is(app, monkeypatch):
    """They have been seen on a few pictures only. So for one of these it never takes another night."""
    one = app.plans.LESS_SEEN[0]
    world = play(app, monkeypatch, PhoneNight(one, 60, money=600), 8, christmas=True, night=dict(zip(("game", "night"), one.nights[0][1:])) | {"level": "Easy"})
    assert world.bot.match.map is None, world.said


def test_does_so_when_it_sees_the_path_but_not_which_map_it_is(app, monkeypatch):
    """One night was lost like that: it saw the carpet, so it waited for the enemies."""
    find, world = app.maps.find, None
    monkeypatch.setattr(app.maps, "find", lambda img, *a: find(img, *a) if world and abs(world.yaw - 330) > 30 else None)
    world = begins(app, monkeypatch, "Game 1, Night 1", 330)
    play(app, monkeypatch, world, 40, lambda: world.units)
    assert world.bot.match.view and world.units and world.now < 15, (world.now, world.swiped, world.said)


def test_does_not_look_round_for_ever(app, monkeypatch):
    """If it never finds the map it goes by the enemies. And it says how well the map fitted: the next report tells why."""
    monkeypatch.setattr(app.maps, "find", lambda *a: None)
    world = begins(app, monkeypatch, "Game 1, Night 1", 45)
    play(app, monkeypatch, world, 60, lambda: len(world.units) > 1)
    told = [text for _, text in world.said if "turn" in text]
    assert len(world.units) > 1 and world.now < 40 and world.bot.match.view is None, (world.now, world.swiped, world.said)
    assert 4 <= len(told) <= 5, told                   # once round, or until it sees them
    assert re.fullmatch(r"can't see the path of Game 1, Night 1, so it turns the camera \(fits 0\.[4-9]\d at 4\d degrees\)", told[0]), told


def test_looks_on_for_the_map_after_a_tap_on_the_game(app, monkeypatch):
    """It took its own turns to find the map for ones to the enemies. So with your finger on the game between two of them it gave up the map, and
    the first unit was down 22 seconds after that."""
    world = begins(app, monkeypatch, "Game 1, Night 1", 150)
    play(app, monkeypatch, world, 10, lambda: world.swiped and world.bot.match.looked)
    world.bridge.yours = world.now
    done = play(app, monkeypatch, world, 40, lambda: world.units).now - world.bridge.yours
    assert world.bot.match.view and world.off(world.bot.match.view) < 0.04 and world.units and done < 16, (done, world.swiped, world.said)


@pytest.mark.parametrize("name, looks", [("Game 1, Night 2", 185), ("Game 2, Night 1", 175), ("Christmas 1-1", 150)])
def test_a_game_that_hangs_at_the_beginning_does_not_cost_the_night(app, monkeypatch, name, looks):
    """While it loads the map a swipe can come to nothing. It believed for the whole match then that the camera can't be turned: with nothing of the
    path in sight its units stood 20 to 60 studs beside it."""
    world = begins(app, monkeypatch, name, looks)
    swipe = world.on_swipe
    world.on_swipe = lambda *at: swipe(*at) if world.now > 6 else None
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=name.startswith("Christmas"))
    assert world.units and world.now < 20 and world.away(world.units[0]) < 10 and not world.wrong, (world.now, world.units, world.swiped, world.said)
    assert world.bot.match.view and world.bot.nowhere is None, world.said


def test_measures_the_map_anew_after_its_own_turn(app, monkeypatch):
    """Where little of the path is in sight that is a little wrong, and all of its units would stand a little beside where they should."""
    find, wrong = app.maps.find, []

    def beside(*a):
        found = find(*a)
        if found and not wrong:
            wrong.append(found[1])
            return found[0], dataclasses.replace(found[1], x=found[1].x + 1.5, z=found[1].z - 1, high=found[1].high + 1, fits=0.45)
        return found
    monkeypatch.setattr(app.maps, "find", beside)
    world = begins(app, monkeypatch, "Game 1, Night 1", 210)
    play(app, monkeypatch, world, 40, lambda: world.units)
    assert wrong and world.swiped and world.off(world.bot.match.view) < 0.015, (world.off(world.bot.match.view), world.swiped, world.said)


class Voted(test_phone_practice.Night, PhoneNight):
    """Before the match there is the page with the votes. It says Game 1, Night 1."""


@pytest.mark.parametrize("night", [1, 2], ids=["the chosen one", "others have voted for it"])
def test_the_votes_say_which_map_it_is(app, monkeypatch, night):
    """So it looks for no other one."""
    asked, find = [], app.maps.find
    monkeypatch.setattr(app.maps, "find", lambda img, which, *a: asked.append([one.name for one in which]) or find(img, which, *a))
    world = Voted(known(app, "Game 1, Night 1"))
    world.go("votes")
    play(app, monkeypatch, world, 20, lambda: world.units, night={"game": 1, "night": night, "level": "Easy"})
    assert world.stages[-2:] == ["votes", "match"] and world.now - world.since < 7 and not world.wrong, (world.now - world.since, world.said)
    assert world.bot.plays == (1, 1) and asked and set(map(tuple, asked)) == {("Game 1, Night 1",)}, (asked, world.said)


class Revoted(Voted):
    """Others vote as well: after two seconds that page names another night, and that one gets played."""

    def frame(self):
        if self.stage != "votes":
            return super().frame()
        return cv2.resize(phone.shot(self.first if self.now - self.since < 2 else self.then), (self.w, self.h))


@pytest.mark.parametrize("first, then, name", [("votes_game1", "votes_christmas", "Christmas 1-1"), ("votes_christmas", "votes_game1", "Game 1, Night 1")])
def test_the_votes_that_are_there_last_count(app, monkeypatch, first, then, name):
    """It read that page once. So it looked all round for the map of the first night, and its first unit was down ten seconds later."""
    world = Revoted(known(app, name), money=600)
    world.first, world.then = first, then
    world.go("votes")
    play(app, monkeypatch, world, 60, lambda: world.units)
    late = world.now - world.since
    assert world.units and late < 8 and len(world.swiped) <= 2 and not world.wrong, (late, world.swiped, world.said)
    assert world.bot.christmas == name.startswith("Christmas") and world.bot.plays == (1, 1)


@pytest.mark.parametrize("name, beside", [("Christmas 1-1", 40), ("Game 1, Night 1", 40)])
def test_knows_the_night_when_android_has_closed_it_during_the_votes(app, monkeypatch, name, beside):
    """Then it was a night with no name: it knew neither its map nor that it was one of Christmas, turned ten times, and seven came through."""
    world = Revoted(known(app, name), beside, money=600)
    world.first = world.then = "votes_christmas" if name.startswith("Christmas") else "votes_game1"
    world.go("votes")
    play(app, monkeypatch, world, 20, lambda: world.now - world.since > 2)
    kept = dict(world.runner.cfg)
    del world.runner                                   # what comes back knows only what is in its settings
    while world.stage == "votes":
        world.advance(0.5)
    play(app, monkeypatch, world, 40, lambda: world.units, **kept)
    assert world.bot.plays == (1, 1) and world.bot.christmas == name.startswith("Christmas") and world.units and not world.wrong, (world.bot.plays, world.said)


@pytest.mark.parametrize("ago, seen, plays", [(5, ("loading", "match"), (1, 1)), (3600, ("loading", "match"), None), (5, ("lobby", "loading", "match"), None),
                                               (5, ("end", "choose", "match"), None)])
def test_does_not_go_by_votes_from_another_time(app, monkeypatch, ago, seen, plays):
    """If it has seen the lobby or an end screen since, this is another night, and nobody has told it which."""
    world = Revoted(known(app, "Christmas 1-1"), money=600)
    world.go("match")
    play(app, monkeypatch, world, 0.01, voted=[True, 1, 1, "Easy", time.time() - ago])
    bot = world.bot
    bot.plays, bot.christmas, bot.last = None, False, None
    bot.trail.clear()
    bot.trail.extend(enumerate(seen))
    bot._recalls()
    assert (bot.plays, bot.christmas) == (plays, plays is not None)


@pytest.mark.parametrize("name", ["Game 1, Night 2", "Christmas 1-1"])
def test_finds_the_map_of_a_night_that_you_have_picked_while_it_was_closed(app, monkeypatch, name):
    """The votes that it remembers were for the one before. It looked for the map of that night only, and played on one that it knows as if it had never
    seen it: its first unit stood after 16 and 20 seconds."""
    world = PhoneNight(known(app, name), 5, money=1500, income=30, begins=8)
    play(app, monkeypatch, world, 40, lambda: world.units, voted=[False, 1, 1, "Easy", time.time() - 200])
    bot = world.bot
    assert world.units and world.now < 8 and bot.match.map and bot.match.map.name == name and not bot.plays, (world.now, bot.plays, world.said)


def test_looks_round_only_once_for_a_map_that_the_game_has_changed(app, monkeypatch):
    """Else every match would begin with five turns for nothing. When it knows the map again, it looks round the next time as well."""
    find, matches = app.maps.find, lambda: world.stages.count("match")
    monkeypatch.setattr(app.maps, "find", lambda *a: find(*a) if matches() > 2 else None)
    world = Voted(known(app, "Game 1, Night 1"))
    world.go("votes")
    turns = lambda: sum(text.startswith("can't see the path of") for _, text in world.said)
    many = []
    for match, there in ((1, 25), (2, 25), (3, 5), (4, 15)):
        play(app, monkeypatch, world, 90, lambda: matches() == match - 1 and world.stage == "votes" or not match)
        world.yaw = START["Game 1, Night 1"] + (180 if match == 4 else 7)
        play(app, monkeypatch, world, 30, lambda: matches() == match and world.now - world.since > there)
        many.append(turns())
    assert 3 <= many[0] <= 5 and many[1] == many[2] == many[0] < many[3] and world.bot.match.view, (many, world.said)


# ---- on a map that it doesn't know: the path by its floor
@pytest.mark.parametrize("name, down, beside, screen", [("Game 1, Night 1", 24, 5, "20 to 9"), ("Game 1, Night 1", 27, 10, "21 to 9"),
                                                        ("Game 1, Night 2", 24, -3, "19.5 to 9"), ("Game 2, Night 1", 27, 10, "21 to 9"),
                                                        ("Game 2, Night 1", 18, 7, "16 to 9"), ("Christmas 2-3", 18, 7, "16 to 9")])
def test_the_first_unit_is_down_early_on_a_map_it_does_not_know(app, monkeypatch, name, down, beside, screen):
    """The base's bar and the waves hide a lot of the path there, and the first enemies on it. It waited for those for up to 25 seconds,
    also when it had seen the path on the floor long before. It may turn the camera if no place there reaches the path, and once more when it
    couldn't measure how far that went."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = PhoneNight(known(app, name), beside, money=600, reach=12, begins=12, down=down, **SCREENS[screen])
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=name.startswith("Christmas"))
    late = world.now - world.begins
    assert world.units and late < 8.5 and world.away(world.units[0]) < 10, (late, world.units, world.said)
    assert world.bot.match.turns <= 2 and not world.wrong, (world.swiped, world.wrong)


@pytest.mark.parametrize("down, screen", [*((24, screen) for screen in SCREENS), (19, "16 to 9"), (19, "21 to 9")])
def test_goes_by_the_enemies_if_they_walk_somewhere_else(app, monkeypatch, down, screen):
    """The floor looks like a map that it knows, but it isn't that one."""
    world = PhoneNight(known(app, "Game 1, Night 1"), money=600, income=40, begins=3, down=down, **SCREENS[screen])
    world.paths = [np.array([(-30.0, 40.0), (-18.0, 12.0), (25.0, 12.0), (60.0, 14.0)])]
    play(app, monkeypatch, world, 60)
    texts = [text for _, text in world.said]
    late = next((k for k, text in enumerate(texts) if "somewhere else" in text), None)
    assert late is not None and world.bot.match.view is None, texts
    after = [world.reaches(unit, 0) for unit in world.units[sum("placed a unit" in text for text in texts[:late]):]]
    assert sum(reach >= 10 for reach in after) >= 2, (after, texts)


@pytest.mark.parametrize("kind, name, screen", [(Tall, "Game 1, Night 2", "21 to 9"), (Jumping, "Christmas 1-1", "19.5 to 9"),
                                                (Jumping, "Christmas 1-5", "21 to 9")])
def test_keeps_the_map_when_the_first_enemies_are_far_away(app, monkeypatch, kind, name, screen):
    """Seen from so low, a little more height is many studs on the floor there."""
    world = type("Phone", (kind, PhoneMap), {})(known(app, name), money=300, income=10, begins=3, down=19, strong=False, **SCREENS[screen])
    play(app, monkeypatch, world, 40, lambda: world.bot.match and world.bot.match.proven, christmas=name.startswith("Christmas"))
    assert world.bot.match.map and world.bot.match.map.name == name and world.bot.match.proven, world.said


def test_does_not_look_away_when_the_base_loses_health_on_a_map_it_knows(app, monkeypatch):
    """It sees where they walk there. More units help against them, and turning the camera takes the time for those."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=600, income=60), 30)
    swiped, there = len(world.swiped), len(world.units)
    for _ in range(3):
        world.lives -= 6
        play(app, monkeypatch, world, 8)
    assert world.bot.match.losses >= app.bot.LOSSES and len(world.swiped) == swiped and len(world.units) > there, (world.swiped, world.said)


def test_a_base_with_nothing_left_is_no_reason_to_look_round(app, monkeypatch):
    """The night is over then, and the end is about to come up. What happens before that, on a map that it doesn't know."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = play(app, monkeypatch, PhoneMap([FRONT], money=3000, income=100), 40)
    for left in (0.6, 0.0):
        monkeypatch.setattr(app.bot, "health", lambda img, left=left: left)
        play(app, monkeypatch, world, 5)
    m = world.bot.match
    assert m.health == 0 and m.losses == 1 and not world.swiped and not world.wrong, (m.health, m.losses, world.swiped, world.said)


def test_an_unknown_map_costs_little(app, monkeypatch):
    """It gives up after a few looks, and goes by what it sees. Looking for all ten takes a phone a while."""
    calls, find = [], app.maps.find
    monkeypatch.setattr(app.maps, "find", lambda img, *a: calls.append(id(img)) or find(img, *a))
    world = play(app, monkeypatch, PhoneMap([FRONT], money=600, income=40), 40)
    assert world.units and 1 <= len(set(calls)) <= 8 and world.bot.match.view is None, (len(set(calls)), world.said)


class Boosted(test_phone_practice.Boosted, PhoneNight):
    """With a unit there that hits nobody and only makes those around it stronger."""


@pytest.mark.parametrize("name, boosters", [("Game 1, Night 1", "5"), ("Game 2, Night 1", "5"), ("Christmas 1-1", "35"), ("Game 1, Night 1", "235")])
def test_boosters_come_last_and_go_between_the_others(app, monkeypatch, name, boosters):
    """Every other unit is worth more for the same money. If there is no other, they go to the path."""
    world = Boosted(known(app, name), money=1500, income=90, caps={**test_phone_practice.TWO, "2": 3})
    world.BOOSTERS = tuple(boosters)
    play(app, monkeypatch, world, 90, lambda: len(world.units) == 7, christmas=name.startswith("Christmas"), slots=["2", "3", "5"])
    order = [u["slot"] in boosters for u in world.units]
    assert len(order) == 7 and order == sorted(order) and not world.wrong, (world.units, world.wrong, world.said)
    assert all(order) or world.near()[0] >= 2 and world.between() > 0.7, (world.near(), world.units, world.said)      # the second is for the rest


class Hangs(Boosted):
    """While hangs() is true the game takes no unit from its card."""
    lost = 0

    def _take(self, slot, x, y):
        if self.hangs():
            self.lost += 1
        else:
            super()._take(slot, x, y)


@pytest.mark.parametrize("down", [0, 1], ids=["the first one", "the second one"])
def test_a_booster_does_not_go_next_because_a_tap_got_lost(app, monkeypatch, down):
    """There is only one kind of other units, and nothing came of one tap on its card. That doesn't have to be its limit."""
    world = Hangs(known(app, "Game 1, Night 1"), money=2000, income=60, caps={**test_phone_practice.TWO, "2": 3})
    world.hangs = lambda: len(world.units) == down and not world.lost
    play(app, monkeypatch, world, 40, lambda: len(world.units) >= 3, slots=["2", "5"])
    assert not world.wrong and world.lost == 1 and [u["slot"] for u in world.units][:3] == ["2", "2", "2"], (world.units, world.wrong, world.said)


def test_a_booster_does_not_wait_for_ever_for_units_that_cannot_come(app, monkeypatch):
    """You press START in the middle of a match, in a game in another language. All of the others stand there already, but it doesn't know them, and
    it can't read that there can't be more. So it waited for those until the match was over, with all the money."""
    monkeypatch.setattr(app.bot, "no_more", lambda *_: False)
    world = Boosted(known(app, "Game 1, Night 1"), money=3000, income=60, caps={**test_phone_practice.TWO, "2": 1})
    world.advance(40)
    world.units.append({"x": 0.0, "z": 24.0, "slot": "2", "level": 1})
    play(app, monkeypatch, world, 100, lambda: len(world.units) > 1, slots=["2", "5"])
    assert not world.wrong and [u["slot"] for u in world.units][:2] == ["2", "5"], (world.units, world.wrong, world.said)


def test_the_dearest_unit_still_comes_next_after_a_tap_got_lost(app, monkeypatch):
    """The money for it went to upgrades then, and it came when all of those were bought."""
    world = Hangs(known(app, "Game 1, Night 1"), money=1500, income=220, caps={**test_phone_practice.SIX, "1": 1})
    world.hangs = lambda: len(world.units) == 6 and world.money >= 5000 and not world.lost
    play(app, monkeypatch, world, 60, lambda: len(world.units) == 6, slots=["1", "2", "3"])
    had, world.money, world.income = test_phone_practice.levels(world), 5200, 0          # just enough for it, though six units could go up
    play(app, monkeypatch, world, 25, lambda: len(world.units) == 7, slots=["1", "2", "3"])
    assert not world.wrong and world.lost == 1 and [u["slot"] for u in world.units][6:] == ["1"], (world.units, world.wrong, world.said)
    assert test_phone_practice.levels(world)[:6] == had, (had, world.units, world.said)


@pytest.mark.parametrize("covered", [False, True], ids=["the game hangs", "something lies on the cards"])
def test_does_not_give_up_a_map_because_no_unit_can_be_taken(app, monkeypatch, covered):
    """It said that nothing fits there, and turned the camera away from the path. But it had no unit in hand yet. And what it can take first after
    that mustn't be the one that only makes others stronger."""
    world = Hangs(known(app, "Game 1, Night 1"), money=1300, income=60)
    world.hangs = lambda: not covered and world.now < 14
    def until():
        world.bridge.above = [(640, 620, 830, 712)] if covered and world.now < 10 else []
        return len(world.units) >= 2
    play(app, monkeypatch, world, 40, until, slots=["2", "3", "5"])
    assert not world.wrong and not world.swiped and world.bot.match.view and len(world.units) >= 2, (world.swiped, world.units, world.said)
    assert "5" not in [u["slot"] for u in world.units], (world.units, world.said)


def test_the_report_says_what_it_knows(app, monkeypatch):
    """A tester's phone is far away. So the report tells whether it knew the map, how the camera stands and where each unit is, but no names."""
    class Named(test_phone_practice.Shared, PhoneNight):
        """Somebody else plays there, too, and their name is on the cards."""
    world = Named(known(app, "Game 1, Night 1"), money=3000, income=170, caps=test_phone_practice.TWO)
    play(app, monkeypatch, world, 120, lambda: sum(unit["level"] for unit in world.units if unit["slot"] != "9") >= 12)
    text = world.bot.story()[0]
    assert "knows the map: Game 1, Night 1" in text and "the camera looks down" in text and "cards of units: at the side of" in text, text
    assert text.count(" studs from the path") == len(world.bot.match.units) >= 3 and world.bot.mine, text
    said = (text + "".join(line for _, line in world.said)).lower().replace("_", "")
    assert not any(name.lower().replace("_", "") in said for name in (world.MINE, world.THEIRS, world.bot.mine)), said


PATHS = {"carpet": ([(36, 44), (-13, 20), (-40, 42)], dict(drawn=(14, 10, 30), on=(30, 21, 17))),
         "snow": ([(32, 54), (32, 16), (10, 16), (10, 39), (48, 39), (48, -1)], dict(drawn=(29, 23, 158)))}


@pytest.mark.parametrize("floor", PATHS)
@pytest.mark.parametrize("down, screen", [(18, "16 to 9"), (21, "21 to 9"), (27, "19.5 to 9"), (30, "20 to 9")])
def test_sees_the_path_however_the_camera_stands(app, monkeypatch, floor, down, screen):
    """Also with the base's bar, the waves and all the buttons in front of it."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    path, look = PATHS[floor]
    world = PhoneMap([path], money=600, reach=12, begins=14, down=down, **look, **SCREENS[screen])
    play(app, monkeypatch, world, 10, christmas=floor == "snow")
    bot, cell = world.bot, app.bot.CELL
    side, eye = bot.match.side, bot.match.eye
    assert side.middle and abs(eye.down - down) <= 1 and not world.swiped, (side.middle, eye, world.said)
    off = [min(math.dist((x * cell, z * cell - eye.behind), world.along(world.paths[0], s)) for s in np.arange(0, world.length(world.paths[0]), 0.5))
           for x, z in side.drawn]
    assert np.median(off) < 2, off
    play(app, monkeypatch, world, 12, lambda: world.units)
    assert world.units and world.away(world.units[0]) < 9 and world.now - world.begins < 4, (world.now - world.begins, world.units, world.said)


@pytest.mark.parametrize("floor, down", [("carpet", 24), ("snow", 28)])
def test_sees_the_path_from_high_above_the_floor(app, monkeypatch, floor, down):
    """The votes have named a night in which you begin on a heap of presents, but nothing here fits its map. So it goes by what it sees, and that
    is further away from up there. That is still so after your finger has tilted the camera."""
    path, look = PATHS[floor]
    night = floor == "snow", 2, 5
    one = dataclasses.replace(known(app, "Christmas 2-5"), nights=(night,))
    monkeypatch.setattr(app.bot, "LESS_SEEN", (one,))
    monkeypatch.setattr(app.maps, "find", lambda *a: None)
    world = PhoneMap([path], money=600, reach=12, begins=14, down=down, caps=ONE, **look)
    world._high = lambda: one.begin
    play(app, monkeypatch, world, 0.05, christmas=night[0])
    bot, cell = world.bot, app.bot.CELL
    bot.plays, bot.nowhere = night[1:], night                                    # it has looked all round already
    play(app, monkeypatch, world, 10)
    side, eye = bot.match.side, bot.match.eye
    off = [min(math.dist((x * cell, z * cell - eye.behind), world.along(world.paths[0], s)) for s in np.arange(0, world.length(world.paths[0]), 0.5))
           for x, z in side.drawn]
    assert side.middle and abs(eye.down - down) <= 1 and np.median(off) < 2, (side.middle, eye, off, world.said)
    play(app, monkeypatch, world, 20, lambda: world.units)
    assert world.units and world.away(world.units[0]) < 9, (world.units, world.said)
    world.bridge.yours, world.down = world.now, world.down + math.radians(5)
    play(app, monkeypatch, world, 12)
    eye = bot.match.eye
    assert abs(eye.down - down - 5) <= 1 and eye.head == app.camera.HEAD + one.begin, (eye, world.said)


def test_what_it_saw_from_another_height_was_somewhere_else(app):
    """As long as it can't read how far down the camera looks it doesn't know yet how high up you are, either."""
    bot = app.bot.Bot(None, {"slots": ["1"], "maps": []}, lambda *a: None)
    bot.match = app.bot.Match(0.0)
    bot.match.side.trail = {(0, 5): 1.0}
    bot._set_eye(app.camera.Eye(24.4, 14.0))
    assert bot.match.side.trail
    bot._set_eye(app.camera.Eye(24.4, 14.0, app.camera.HEAD + 8))
    assert not bot.match.side.trail


def test_you_stand_on_the_floor_after_you_have_walked_away(app):
    """And no longer on the heap of presents, also where the picture doesn't tell how far down the camera looks."""
    bot = app.bot.Bot(None, {"slots": ["1"], "maps": []}, lambda *a: None)
    bot.match, bot.frame = app.bot.Match(0.0), np.zeros((720, 1280, 3), np.uint8)
    bot._walked_away(0.0)
    assert bot.match.read_eye() is None                 # nothing has told that yet
    bot.match.eye = app.camera.Eye(27.0, 14.0, app.camera.HEAD + 8)
    bot._walked_away(0.0)
    assert bot.match.eye == app.camera.Eye(27.0, 14.0)


@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("walked", [0, 1], ids=["left", "right"])
def test_goes_by_the_enemies_when_two_paths_are_drawn(app, monkeypatch, walked, screen):
    """They only walk on one of them at first."""
    world = PhoneMap([[at(-40, 55), at(-32, 32), at(-65, 26)], [at(40, 55), at(32, 32), at(65, 26)]], money=600, drawn=(170, 120, 20), **SCREENS[screen])
    world.paths = world.paths[walked:walked + 1]
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=True)
    late = world.now - world.begins
    assert late < 6 and world.away(world.units[0]) < 15 and not world.swiped, (late, world.away(world.units[0]), world.said)


FLOOR = (30, 21, 17)
FLOORS = {"red": dict(drawn=(14, 10, 30), on=FLOOR), "green": dict(drawn=(16, 40, 12), on=FLOOR), "nothing drawn": {},
          "chequered": dict(drawn=(24, 17, 15), on=(20, 15, 14), squares=(150, 120, 125))}


@pytest.mark.parametrize("screen", ["16 to 9", "21 to 9"])
@pytest.mark.parametrize("floor", FLOORS)
def test_the_first_unit_stands_at_the_path_and_not_at_a_lamp(app, monkeypatch, floor, screen):
    """Lamps and screens flicker beside it all the time, before any enemy is out."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = PhoneMap([[(50, 46), (-14, 24), (-50, 40)]], money=600, reach=12, lamp=(30, 14), begins=14, **FLOORS[floor], **SCREENS[screen])
    play(app, monkeypatch, world, 40, lambda: world.units)
    late = world.now - world.begins
    assert world.reaches(world.units[0], 0) >= 13 and world.away(world.units[0]) < 9 and late < 8 and not world.swiped, (late, world.units, world.said)


class FarOut(PhoneMap):
    """The first enemies come out so far away that nothing fits there. The path is only in sight where it comes near, and the tap on Confirm does
    nothing so many times."""
    WALL = 175.0

    def __init__(self, vain=0, **more):
        path = [(84, 66), (70, 74), (58, 66), (33, 50), (22, 36), (4, 47), (-14, 40), (-30, 52), (-60, 40)]
        super().__init__([path], size=(1560, 720), down=28.5, drawn=(20, 20, 200), money=2500, **more)
        self.ground[:], self.vain = (225, 229, 233), vain
        cv2.polylines(self.ground, [np.int32((np.array(path[3:]) / self.WALL + 1) * 511)], False, self.drawn, 15)

    def free(self, spot):
        return super().free(spot) and math.hypot(*spot) < 68

    def on_tap(self, x, y):
        if self.vain and self.holding and self.hits("confirm", x, y):
            self.vain, self.holding = self.vain - 1, None
        else:
            super().on_tap(x, y)


@pytest.mark.parametrize("vain, most", [(0, 3), (1, 8)], ids=["at once", "nothing comes of Confirm"])
def test_the_first_unit_does_not_wait_because_the_first_enemies_are_far_away(app, monkeypatch, vain, most):
    """It cost a night. Ten places more than 100 studs away were red, then nothing came of Confirm, and after that it left the only unit it had enough
    money for alone for six seconds. The path was in sight all the time, much nearer."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = FarOut(vain)
    play(app, monkeypatch, world, 60, lambda: world.units, christmas=True, slots=["2"])
    first = next((t for t, text in world.said if text.startswith("placed a unit")), math.inf) - world.begins
    assert first < most and world.reaches(world.units[0], 0) >= 10, (first, world.units, world.said)
    assert (world.now - world.begins) / len(world.units) < first + 1, world.said                    # nor do the next ones


class OneWayFirst(PhoneNight):
    """The first two waves take the first of the two ways only, as they do in the game on this map."""

    def _step(self, dt):
        super()._step(dt)
        if self.wave < 3:
            self.enemies = [one for one in self.enemies if one[0] is not self.paths[1]]


@pytest.mark.parametrize("beside", [0, -60, 120])
def test_the_first_units_go_where_the_first_waves_walk(app, monkeypatch, beside):
    """A player lost this night five times out of five, on Easy: the first unit and the third one stood beside the way that nobody takes before
    the third wave."""
    world = play(app, monkeypatch, OneWayFirst(known(app, "Christmas 1-3"), beside, money=1000, income=40), 0.05, christmas=True, slots=["3"])
    world.bot.plays = 1, 3
    there = lambda: [sum(world.reaches(u, way) > 10 for u in world.units) for way in (0, 1)]
    play(app, monkeypatch, world, 60, lambda: world.wave == 2)
    first, nobody = there()
    assert first >= 2 and not nobody, (there(), world.units, world.said)
    play(app, monkeypatch, world, 60, lambda: world.wave == 3)
    assert there()[1] >= 1, (there(), world.units, world.said)                   # they come there now
    play(app, monkeypatch, world, 60, lambda: world.wave == 6)
    assert min(there()) >= 3, (there(), world.units, world.said)


class Nights(Voted):
    """One night after the other, and all of them are won. But in some the base loses health."""
    LONG, hurts = 12, ()

    def go(self, stage):
        super().go(stage)
        self.lives = 100.0
        if stage == "match":
            self.money = 4000

    def frame(self):
        return cv2.resize(ended(True), (self.w, self.h)) if self.stage == "end" else super().frame()

    def _step(self, dt):
        super()._step(dt)
        if self.stage == "match" and self.now - self.since > 10 and self.stages.count("match") in self.hurts:
            self.lives = 80.0


def test_goes_nearer_only_after_nights_without_lost_health(app, monkeypatch):
    """And back again after one in which that has cost some."""
    one = known(app, "Game 1, Night 1")
    world, nears, first = Nights(one), [], []
    world.hurts = {2}
    for _ in range(3):
        world.go("votes")
        play(app, monkeypatch, world, 60, lambda: world.stage == "choose")
        nears.append([*world.bot.nears.values()][0][:])
        first.append(np.mean([_meets(one, [(u["x"], -u["z"])])[0] for u in world.units[2:]]))   # the first two always stand where they reach most
    assert nears == [[1, 0, 1], [0, 0, 5], [0, 1, 5]], (nears, world.said)
    assert first[1] < first[0] - 5 and first[2] > first[0] - 1 and not world.wrong, (first, world.wrong, world.said)


@pytest.mark.parametrize("name, touch, steps", [("Christmas 2-2", True, [0, 0, 0]), ("Christmas 2-2", False, [0, 0, 0]), ("Christmas 2-1", False, [1, 1, 1]),
                                                ("Christmas 2-3", True, [1, 2, 2])], ids=["two short ways", "on a PC", "one step", "another map"])
def test_goes_nearer_only_on_maps_where_that_makes_sense(app, monkeypatch, name, touch, steps):
    """In pretend nights of Christmas 2-2 that saved three seconds, and one in five of those that went well before lost nearly all health or were lost."""
    monkeypatch.setattr(app.layout, "now", app.layout.PHONE if touch else app.layout.PC)
    bot, m, went = app.bot.Bot(None, dict(app.config.DEFAULTS), lambda *a: None), app.bot.Match(0.0, map=known(app, name), health=1.0), []
    for _ in steps:
        bot._comes_nearer(m, True)
        went += [step for step, *_ in bot.nears.values()]
    assert went == steps


def test_the_first_units_reach_the_short_ways_before_somebody_comes_there(app):
    """At Christmas 2-5 nobody takes those before the third wave. All but one of the first five units stood where hardly any of them is in reach, and
    in pretend nights that cost a weak account health in the seventh wave, or the whole night."""
    one, units = known(app, "Christmas 2-5"), []
    x, z, _ = one.places()
    for _ in range(5):                                                           # they stand before the first wave comes
        free = [all(np.hypot(a - c, b - d) > 4 for c, d, _ in units) for a, b in zip(x, z)]
        i = int(np.argmax(np.where(free, one.worth(units, 0), 0)))
        units.append((x[i], z[i], 1))
    assert reached(one, [unit[:2] for unit in units])[2:4].min() > 2.5, units


TRACKS = {"behind the other one": ([(-60, 70), (-30, 62), (0, 58), (30, 60), (60, 52)], [(-50, 24), (-20, 20), (10, 24), (45, 18)]),
          "beside it": ([(-70, 60), (-45, 50), (-30, 34), (-34, 16), (-50, 0)], [(20, 60), (26, 40), (22, 24), (40, 14)]),
          "far away at first": ([(84, 66), (70, 74), (58, 66), (33, 60), (12, 56), (-14, 60), (-40, 66)], [(-50, 30), (-20, 24), (10, 28), (45, 22)])}


class TwoTracks(PhoneMap):
    """There is a second track on the floor, and no enemy ever takes it."""
    WALL = 110.0

    def __init__(self, used, other, **more):
        super().__init__([used], size=(1560, 720), down=28.5, drawn=(20, 20, 200), money=2500, **more)
        self.ground[:], self.other = (225, 229, 233), np.array(other, float)
        for path in *self.paths, self.other:
            cv2.polylines(self.ground, [np.int32((path / self.WALL + 1) * 511)], False, self.drawn, 24)

    def wasted(self, u):
        """Whether it shoots at that other one, and not where they walk."""
        track, self.paths = self.paths, [self.other]
        there = self.reaches(u, 0)
        self.paths = track
        return there > self.reaches(u, 0)


@pytest.mark.parametrize("christmas", [True, False], ids=["Christmas", "another night"])
@pytest.mark.parametrize("track", TRACKS)
def test_no_unit_goes_to_a_track_where_nobody_walks(app, monkeypatch, track, christmas):
    """A player saw that. It took every track on the floor for theirs as soon as the good places at the one they walked on were taken."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = TwoTracks(*TRACKS[track])
    play(app, monkeypatch, world, 40, lambda: len(world.units) >= 4, christmas=christmas, slots=["2"])
    first = next((t for t, text in world.said if text.startswith("placed a unit")), math.inf) - world.begins
    assert len(world.units) >= 3 and first < 5 and not any(map(world.wasted, world.units)), (first, world.units, world.said)


@pytest.mark.parametrize("path, seen, turns, most", [([at(-150, 62), at(-75, 34), at(0, 30), at(40, 45)], None, False, 17),
                                                     ([at(-140, 45), at(-62, 26), at(0, 30), at(40, 45)], (28, 24, 145), False, 10),
                                                     ([at(120, 55), at(180, 25), at(-120, 50)], None, True, 30)],
                         ids=["still on their way", "from behind you", "they never come by"])
def test_turns_only_when_nobody_comes_by(app, monkeypatch, path, seen, turns, most):
    """The first enemies can take ten seconds to get to where they can be seen. Each turn is a swipe, or two."""
    world = PhoneMap([path], money=600, **(dict(drawn=seen) if seen else dict(lamp=(17, 12))))
    play(app, monkeypatch, world, 60, lambda: world.units, christmas=bool(seen))
    late = world.now - world.begins
    assert bool(world.swiped) == turns and late < most and world.covered(0), (late, world.swiped, world.said)


@pytest.mark.parametrize("falls", [2.0, 4.0])
def test_stays_where_it_is_while_you_fall(app, monkeypatch, falls):
    """A match begins high above the map, and there is no path to be seen until you are down."""
    path = [(-4, 44), (2, 30), (18, 37), (28, 20), (46, 29), (46, 17), (28, 9), (9, -1), (0, 18), (-12, 11)]
    world = PhoneMap([path], money=600, drawn=(170, 120, 20), falls=falls)
    play(app, monkeypatch, world, 40, lambda: world.units, christmas=True)
    late = world.now - world.begins
    assert not world.swiped and late < 4.5, (late, world.swiped, world.said)


def test_does_not_turn_while_nobody_gets_through(app, monkeypatch):
    """More units would only stand around on another side. It looks round once the base loses health."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = PhoneMap([FRONT], money=3000, income=300)
    play(app, monkeypatch, world, 60, lambda: len(world.units) >= 5)
    world.blocked, world.money, had = [(0, 0, 300)], 90000, world.lives        # from now on nothing fits anywhere, and no level is too dear
    play(app, monkeypatch, world, 40)
    assert world.lives == had and not world.swiped, (world.lives, world.swiped, world.said)
    world.lives -= 3
    play(app, monkeypatch, world, 60)                  # there is one more level to save for, and that helps for sure
    assert world.swiped, world.said


@pytest.mark.parametrize("knows", [True, False], ids=["known map", "unknown map"])
def test_knows_where_its_units_are_after_a_little_turn(app, monkeypatch, knows):
    """It can't read the money there, because something green is right behind that. So it turns the camera a little."""
    how = dict(money=700, income=40, caps=ONE)
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), **how) if knows else PhoneMap([FRONT], **how), 40)
    there, had, yaw = list(world.units), sum(u["level"] for u in world.units), world.yaw
    world.hidden, world.income = (yaw - 10, yaw + 10), 70
    play(app, monkeypatch, world, 60, lambda: sum(u["level"] for u in there) >= had + 2)
    assert 10 < abs(world.yaw - yaw) < 20 and bool(world.bot.match.view) == knows, (world.yaw - yaw, world.said)
    assert len(there) == 2 and sum(u["level"] for u in there) >= had + 2 and not world.wrong, (had, there, world.wrong, world.said)


@pytest.mark.parametrize("down, screen", [(21, "19.5 to 9"), (24, "19.5 to 9"), (24, "21 to 9")])
def test_looks_after_the_enemies_that_the_bar_of_the_base_hides(app, monkeypatch, down, screen):
    """One of the three ways is behind that. From another side they can be seen, but it thought that it had them in sight all the time."""
    monkeypatch.setattr(app.bot, "MAPS", ())
    world = PhoneNight(known(app, "Game 1, Night 3"), -8, money=600, income=60, reach=12, begins=12, down=down, **SCREENS[screen])
    play(app, monkeypatch, world, 72)
    assert all(world.covered(way) for way in range(3)) and world.lives >= 80, (world.lives, world.units, world.said)


def test_no_good_place_is_left_on_a_map_it_knows(app, monkeypatch):
    """It had seen the path on the floor before it knew which map that is. From then on only the map counts."""
    world = play(app, monkeypatch, PhoneNight(known(app, "Game 1, Night 1"), money=600, income=60), 14)
    bot = world.bot
    bot.match.side.drawn, bot.match.side.middle = {(0, 5), (1, 5)}, (1.0, 15.0)
    slot, tried = bot._pick_slot(20000, world.now), []
    while bot._spots([], slot)[1] and len(tried) < 400:
        tried += bot._spots([], slot)[0][:10]
        for spot in tried[-10:]:
            bot.match.side.tries[slot.key].spots[spot] += 1
    assert bot.match.view and tried and bot._spots([], slot)[1] == 0


@pytest.mark.parametrize("knows", [True, False], ids=["known map", "unknown map"])
def test_upgrades_while_it_waits_for_a_better_place(app, monkeypatch, knows):
    """At first the base's bar is in front of some of the path and of the enemies there, so there can be good places soon."""
    if not knows:
        monkeypatch.setattr(app.bot, "MAPS", ())
    spots = app.bot.Bot._spots
    world = PhoneNight(known(app, "Game 1, Night 1"), money=1000, begins=12)
    play(app, monkeypatch, world, 40, lambda: world.units and world.now > world.begins + 1)
    before = sum(u["level"] for u in world.units)
    monkeypatch.setattr(app.bot.Bot, "_spots", lambda self, *a: (spots(self, *a)[0], 0))
    world.money = 2500
    play(app, monkeypatch, world, 5)
    after = sum(u["level"] for u in world.units)
    assert bool(world.bot.match.view) == knows and after > before, (before, world.units, world.said)


def test_looks_at_the_floor_once_a_second(app, monkeypatch):
    """That takes as long as all the rest of a look, and a phone only shows three pictures a second. The first looks at it come one after
    the other, from all three angles, so that it knows the path right away."""
    world, path, tilt = PhoneMap([[(30, 50), (-13, 25), (-36, 52)]], begins=60, down=21, drawn=(14, 10, 30), on=(30, 21, 17)), [], []
    monkeypatch.setattr(app.bot, "MAPS", ())
    monkeypatch.setattr(app.bot.Bot, "wants_hands", lambda self, now: False)
    carpet, upright = app.bot.carpet, app.camera.upright
    monkeypatch.setattr(app.bot, "carpet", lambda img, eye: path.append(eye.down) or carpet(img, eye))
    monkeypatch.setattr(app.camera, "upright", lambda img: tilt.append(world.now) or upright(img))
    play(app, monkeypatch, world, 3)
    match = world.bot.match
    assert match.side.middle and sorted(down - match.eye.down for down in path[-3:]) == [-1, 0, 1], (match.side, path, match.eye)
    play(app, monkeypatch, world, 22)
    assert 20 < len(path) <= 30 and 5 <= len(tilt) <= 12, (len(path), tilt)


# ---- what isn't there
def test_places_behind_a_button_do_not_count(app, monkeypatch):
    """Neither for a unit nor for whether the best places are in sight."""
    world = PhoneNight(known(app, "Game 1, Night 1"), money=100)
    play(app, monkeypatch, world, 5)
    x, y, away, which = world.bot._in_sight()
    assert len(x) > 20 and not any(app.layout.inside(*place, app.layout.now.hud) for place in zip(x, y))


def owned(app, img, name):
    """What the macro reads on that picture of a card once such a name stands above it. On a phone the line is as wide as that."""
    card = app.vision.unit_card(img)
    _, middle, _, y, w, h = card.buttons
    img = img.copy()
    shapes.owner(img, name, middle + 0.485 * w, y - 4.9 * h, min(0.41 * h, 3.61 * w / len(f"Owner: @{name}")))
    return app.vision.owner(img, card)


@pytest.mark.parametrize("screen", SCREENS)
def test_learns_its_own_name_from_its_cards(app, monkeypatch, screen):
    """No log of Roblox tells it here. The letters are small, and some of them can hardly be told apart."""
    world = PhoneMap([FRONT], **SCREENS[screen])
    play(app, monkeypatch, world, 0.1)
    world.units = [world.selected] = [{"x": 5.0, "z": 20.0, "slot": "2", "level": 1}]
    cards = {name: owned(app, world.frame(), name) for name in ("Blue_Fox99", "Lily_Max", "SillyNight46", "Player1234567890ab", "GoldenWolf")}
    for name, letters in cards.items():
        world.bot.mine, world.bot.paid = None, app.bot.Counter()
        for _ in range(2):                               # its money went down for the button on that card
            world.bot._is_own(letters)
        others = [world.bot._whose(card) for other, card in cards.items() if other != name]
        assert world.bot.mine and world.bot._whose(letters) is not False and others == [False] * 4, (name, world.bot.mine, others)


@pytest.mark.parametrize("name", ["Blue_Fox99", "abc", "NightOwl_1987", "SeventeenLetters1", "AVeryLongName_123456"])
def test_whose_unit_it_is(app, name):
    for picture in "card_800", "card_1200":
        letters = owned(app, phone.shot(picture), name)
        assert app.vision.is_name(letters, name) and app.vision.is_name(letters, "Somebody") is False, app.vision.name_in(letters)
