"""Hours in the lobby. A night can end there while you sleep, and nothing goes on until you walk into an elevator. So the phone has to stay cool
until then, nobody needs to hear of it twice, and the app has to say what it waits for."""
import json
import re
from pathlib import Path

import cv2
import numpy as np
import pytest

import phone
from test_phone_app import app, goes_on, notes, shown, started  # noqa: F401

SAYS = "Walk into an elevator"
DARK = np.zeros((720, 1561, 3), np.uint8)               # what is there while the game takes you to another server


def lobby(x=0.918, y=0.719, size=0.96):
    """The lobby of a PC, as wide as a phone, with the button that it is known by where a phone has it. Pictures from a phone have names on them."""
    whole = cv2.imread(str(Path(__file__).resolve().parent / "screens" / "lobby_1.jpg"))
    button = cv2.resize(whole[438:534, 1160:1260], None, fx=size, fy=size, interpolation=cv2.INTER_AREA)
    img = cv2.resize(whole, (1561, 878))[79:799]
    img[440:590, 1400:1561] = img[440:590, 1100:1261]
    (h, w), left, top = button.shape[:2], round(x * 1561), round(y * 720)
    img[top - h // 2:top - h // 2 + h, left - w // 2:left - w // 2 + w] = button
    return img


def stands(app, monkeypatch, *pictures, look=0.4):
    """START was pressed on a phone that shows this. Reading a picture takes it so long (`look`). `read`: when it has read which screen."""
    bridge, known, real = started(app, monkeypatch, *pictures), {}, app.bot.classify

    def classify(img, *more):
        bridge.world.advance(bridge.look)
        what = img[::16, ::16].tobytes()                # the same picture for hours: it is only read once here
        known[what] = known.get(what) or real(img, *more)
        bridge.read.append((bridge.world.now, known[what][0]))
        return known[what][0], dict(known[what][1])
    bridge.read, bridge.look = [], look
    monkeypatch.setattr(app.bot, "classify", classify)
    return bridge


def later(bridge, seconds, do):
    """What happens there by itself after so long, whatever the app does then."""
    world, goes, at = bridge.world, type(bridge.world).advance, bridge.world.now + seconds

    def advance(seconds):
        goes(world, seconds)
        if world.now >= at:
            del world.advance
            do()
    world.advance = advance
    return at


# ---- a look at it
@pytest.mark.parametrize("x, y, size", [(0.918, 0.719, 0.96), (0.903, 0.718, 0.95), (0.945, 0.66, 0.8), (0.93, 0.78, 1.15), (0.07, 0.6, 0.96), (0.5, 0.3, 1.1)],
                         ids=["a Galaxy", "a TECNO", "smaller", "larger", "on the left", "anywhere"])
def test_knows_the_lobby_wherever_its_button_is(app, x, y, size):
    screen, hits = app.bot.classify(lobby(x, y, size), app.vision.Templates())
    at = hits["lobby_swords"].center
    assert screen == "lobby" and abs(at[0] - x * 1561) < 5 and abs(at[1] - y * 720) < 5, (screen, hits)


def test_a_look_at_the_lobby_does_not_search_all_of_the_picture(app, monkeypatch):
    """On one phone it took 0.8 seconds, again and again all night, and most of that went into looking everywhere for that button."""
    searched, look = [], app.vision.Templates._look
    monkeypatch.setattr(app.vision.Templates, "_look", staticmethod(lambda gray, *more: searched.append(gray.size / 720 / 1561) or look(gray, *more)))
    assert app.bot.classify(lobby(), app.vision.Templates())[0] == "lobby"
    assert sum(searched) < 0.8, searched


def test_the_log_says_how_long_a_look_at_the_lobby_takes(app, monkeypatch):
    """A report from there is sent as soon as it gets there, so what that says is how long the looks at the match took."""
    bridge = stands(app, monkeypatch, "calm")
    for img, bridge.look in (phone.shot("calm"), 0.07), (lobby(), 0.37):
        bridge.world.all = [img]
        for _ in range(45):
            app.phone.runner._look(app.phone.bot)
    assert [line for line in notes(bridge) if "a look at" in line] == [f"a look at {what} on this phone" for what in (
        "a match takes 0.07 s", "the lobby takes 0.37 s")]


# ---- how often it looks
def test_the_lobby_is_only_looked_at_now_and_then(app, monkeypatch):
    """There it took a picture every second or two until the morning, and the phone got warm of that."""
    bridge = stands(app, monkeypatch, lobby())
    goes_on(app, bridge, 20)
    bridge.read.clear()
    assert goes_on(app, bridge, 600) == SAYS
    assert 200 < len(bridge.read) < 250, len(bridge.read)
    bridge.world.all = [phone.shot("votes_game1")]      # and on every other page it looks as often as ever
    goes_on(app, bridge, 5)
    bridge.read.clear()
    goes_on(app, bridge, 10)
    assert len(bridge.read) > 8, len(bridge.read)


@pytest.mark.parametrize("page, look", [("choose", 0.1), ("votes_game1", 0.1), ("choose", 0.4), ("choose", 0.8)])
def test_notices_soon_that_you_have_walked_into_an_elevator(app, monkeypatch, page, look):
    """Whenever that is between two looks, and also with a gamepad: that touches nothing."""
    here, there, late = lobby(), phone.shot(page), []
    bridge = stands(app, monkeypatch, here, look=look)
    for after in np.arange(0.1, 2.8, 0.25):
        bridge.world.all = [here]
        goes_on(app, bridge, 8)
        bridge.read.clear()
        comes = later(bridge, after, lambda: setattr(bridge.world, "all", [there]))
        goes_on(app, bridge, 7)
        late.append(next(at for at, screen in bridge.read if screen != "lobby") - comes)
    assert 0 < max(late) < 3 + look, late               # 3 seconds until it has the picture, and then it has to read that


def test_start_counts_at_once_in_the_lobby(app, monkeypatch):
    """It is in its break then, and that is a long one there."""
    bridge = stands(app, monkeypatch, lobby())
    app.phone.change("elevator", "false")
    goes_on(app, bridge, 60)
    pressed = []
    later(bridge, 0.5, lambda: (app.phone.play(False), later(bridge, 0.3, lambda: (app.phone.play(True), pressed.append(bridge.world.now)))))
    bridge.read.clear()
    while not pressed:
        app.phone.runner._rest()
    app.phone.runner.turn()
    assert bridge.read[0][0] - pressed[0] < 0.6 and shown(bridge)[-1] == (SAYS, True), (bridge.read, pressed)


# ---- who hears of it
def test_a_night_that_ends_in_the_lobby_is_reported_once(tmp_path, monkeypatch):
    """About every 18 minutes the game takes whoever stands there to another server, and then that was a new report, at most one an hour. Nothing new
    has happened either when you press STOP and START there, when Android has closed the app, or when there is another version. That it didn't find
    the way from there is a second one: with the picture that shows why."""
    sent, here = [], lobby()
    for version, by_itself in ("0.4", False), ("0.4", True), ("0.5", False):
        with phone.on_android(tmp_path) as app, monkeypatch.context() as patch:
            patch.setattr(app.reports, "ADDRESS", "nowhere")
            patch.setattr(app.phone.Mail, "_parts", lambda self, what, *_: sent.append((version, what)) or {})
            patch.setattr(app.phone.Mail, "_deliver", lambda self, parts: False)
            patch.setattr(app.phone, "begin", lambda bridge, about, thread, real=app.phone.begin: real(bridge, f"Android app {version}, a phone", thread))
            bridge = stands(app, patch, here if sent else "calm")
            app.phone.change("reports", "true")
            app.phone.change("elevator", "true")
            app.phone.play(False)
            app.phone.runner.wrong = app.phone.mail.wrong
            if by_itself:
                app.phone.again()
            for moves in 1 if sent else 4, 1:           # the first time for more than an hour, and then once more after STOP and START
                app.phone.play(True)
                goes_on(app, bridge, 5)
                bridge.look = 15                        # so slow that it doesn't look often
                for img in [here, DARK] * moves + [here]:
                    bridge.world.all = [img]
                    goes_on(app, bridge, 1080 if img is here else 25)
                assert shown(bridge)[-1] == (SAYS, True)
                app.phone.play(False)
                bridge.world.advance(5)
            assert sum(screen == "loading" for _, screen in bridge.read) >= 2
            app.phone.end()
    assert sent == [("0.4", "back in the lobby after a match"), ("0.4", "couldn't tell where it stands in the lobby")]


def test_the_page_says_that_nothing_goes_on_in_the_lobby(app, monkeypatch):
    """It only said "It is started, for Game 1, Night 1", also when it had been in the lobby for hours. You read that page in the morning, and once you
    do the game isn't in front any more."""
    bridge = stands(app, monkeypatch, "calm")
    page = lambda: json.loads(app.phone.state())["todo"]
    goes_on(app, bridge, 5)
    assert page() == ""
    bridge.world.all = [lobby()]
    assert goes_on(app, bridge, 60) == SAYS
    bridge.there = False
    assert goes_on(app, bridge, 10) == "Open the game"
    assert re.match(r"Walk into an elevator\. .*lobby.* until you do\.$", page()), page()
    bridge.there, bridge.world.all = True, [phone.shot("calm")]
    goes_on(app, bridge, 5)
    assert page() == ""
