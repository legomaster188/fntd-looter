"""The end of a night on a phone: whether it was won, and what it looks like while it goes away."""
import cv2
import numpy as np
import pytest

import phone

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
