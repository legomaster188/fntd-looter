"""Windows of every shape: the end screen, the night picker and Roblox's own pop-up have to be recognized in all of them, and
nothing else may be taken for them. The first tester played in a small window, where Play Again was never pressed."""
import itertools
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import night_page  # noqa: E402
import shapes  # noqa: E402
from looter import bot as B, vision  # noqa: E402
from looter.vision import Templates, yes_state  # noqa: E402

T = Templates()
SHAPES = pytest.mark.parametrize("size", shapes.WINDOWS, ids=lambda s: "%dx%d" % s)
TEXTS = ("width", "height")                 # what holds the size of a text back isn't known, so it has to work with both


def _at_yes(hit, size):
    x, y = hit.center
    return abs(x / size[0] - 0.425) < 0.02 and abs(y / size[1] - 0.84) < 0.02


@SHAPES
@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
def test_the_end_screen(size, won):
    for how in TEXTS:
        screen, hits = B.classify(shapes.end(*size, how, won=won), T)
        assert screen == "end" and _at_yes(hits["yes"], size), how
        assert ("you_lost" in hits) is not won, how


@SHAPES
@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
def test_the_end_screen_in_another_language(size, won):
    """There is another title. But it is red after a lost night and golden after a won one everywhere."""
    for how in TEXTS:
        screen, hits = B.classify(shapes.end(*size, how, won=won, foreign=True), T)
        assert screen == "end" and _at_yes(hits["yes"], size), how
        assert ("you_lost" in hits) is not won, how


@pytest.mark.parametrize("won", [False, True], ids=["lost", "won"])
def test_the_end_screen_in_a_very_large_window(won):
    """The title is further up there. Where it is in others, only something that is behind the end screen can be seen: on the
    Christmas map often a red door, and won nights were counted as lost because of that."""
    for foreign in (False, True):
        img = shapes.end(2560, 1440, won=won, foreign=foreign, at=0.14)
        for x in (725, 1700):
            cv2.circle(img, (x, 364), 44, (14, 10, 51), -1)
        screen, hits = B.classify(img, T)
        assert screen == "end" and ("you_lost" in hits) is not won, foreign


@SHAPES
def test_whether_yes_was_pressed(size):
    """It is lit up then, and Back To Lobby is dim. Before that it is the other way round, and on Endless both stay dim."""
    for pressed, state in ((True, "pressed"), (False, "waiting"), (None, "dim")):
        img = shapes.end(*size, pressed=pressed)
        assert yes_state(img) == state
        assert B.classify(img, T)[0] == "end", pressed
    assert yes_state(shapes.match(cv2.imread(str(ROOT / "tests/screens/match_night_15x.jpg")), *size, None)) == "dim"


@SHAPES
def test_sees_that_the_game_aims_with_a_controller(size):
    """At a small white dot, always at the same place. Two testers lost night after night with one."""
    match = shapes.match(cv2.imread(str(ROOT / "tests/screens/match_night_15x.jpg")), *size, None)
    for img in match, np.full_like(match, 12), np.full_like(match, 250):                 # in front of something dark, and of the sky
        assert not vision.aims_in_the_middle(img)
        for bigger in (1, 1.25, 1.5, 2):
            assert vision.aims_in_the_middle(shapes.dot(img, bigger)), bigger
        assert not vision.aims_in_the_middle(shapes.dot(img, 1, (4, 0))) and not vision.aims_in_the_middle(shapes.dot(img, 1, (0, 9)))
    square = match.copy()
    cv2.rectangle(square, (size[0] // 2 - 7, round(0.38 * size[1]) - 7), (size[0] // 2 + 6, round(0.38 * size[1]) + 6), (225, 225, 225), -1)
    assert not vision.aims_in_the_middle(square)


@pytest.mark.parametrize("name", sorted(p.name for p in (ROOT / "tests/screens").glob("*.jpg")))
def test_nothing_else_looks_like_that_dot(name):
    assert not vision.aims_in_the_middle(cv2.imread(str(ROOT / "tests/screens" / name)))


@SHAPES
def test_knows_for_sure_that_a_night_is_over(size):
    """By both buttons. What it is doing in a match ends there, so nothing else may look like that: it would never get anything done."""
    for pressed in True, False, None:
        img = shapes.end(*size, pressed=pressed)
        assert vision.is_over(img), pressed
        img[:, size[0] // 2:] = 40                                  # just something green that is as big as YES
        assert vision.yes_button(img) and not vision.is_over(img), pressed


WHEN = pytest.mark.parametrize("when", [{"won": True}, {"won": False}, {"won": False, "two": True}, {"won": True, "morning": True}, {"won": False, "morning": True}],
                               ids=["won", "lost", "Christmas Endless", "won in the first hours", "lost in the first hours"])


def _on_again(hit, size, **when):
    """Whether a click in the middle of that is on Play Again, and well inside of it."""
    x, y = (v / size[i] for i, v in enumerate(hit.center))
    return abs(x - shapes.ENDS[shapes.layout_of(**when)]["again"]) < 0.05 and abs(y - 0.837) < 0.018


@SHAPES
@WHEN
def test_presses_play_again_and_nothing_beside_it(size, when):
    """What is beside it is as green and leads to another night. It pressed that one, and everybody who played one night over and over was sent on to
    the next. A few hours later the game moved all of them, so now the button is read."""
    for light in (1, 2.5):
        img = shapes.ended(*size, **when)
        screen, hits = B.classify(img if light == 1 else shapes.brighter(img, light), T)
        assert screen == "end" and "strange" not in hits and _on_again(hits["yes"], size, **when), light
        assert ("you_lost" in hits) is not when["won"], light
        assert vision.is_over(img), light


@SHAPES
@WHEN
def test_presses_play_again_in_a_game_in_another_language(size, when):
    """Then it can't read the button, and goes by where that is."""
    screen, hits = B.classify(shapes.ended(*size, foreign=True, **when), T)
    assert screen == "end" and "strange" not in hits and _on_again(hits["yes"], size, **when)


@SHAPES
@WHEN
def test_presses_play_again_when_one_of_them_is_covered(size, when):
    there = shapes.ENDS[shapes.layout_of(**when)]
    for missing, foreign in itertools.product(("title", *there), (False,) if when.get("morning") else (False, True)):
        img = shapes.ended(*size, foreign=foreign, shown=[one for one in ("title", *there) if one != missing], **when)
        screen, hits = B.classify(img, T)
        assert screen == "end" and _on_again(hits["yes"], size, **when), (missing, foreign)


@SHAPES
def test_what_it_presses_when_it_sees_none_of_them_is_on_play_again_in_all_of_todays_cases(size):
    """After a match that can be one of three or one of two, and the question from before is still there, for when the game can't go on on the same
    server. YES is as wide as the buttons were in the first hours."""
    for img in shapes.ended(*size, shown=["title"]), np.zeros((*size[::-1], 3), np.uint8):
        x, y = (v / size[i] for i, v in enumerate(vision.yes_place(img).center))
        assert all(abs(x - middle) < wide / 2 - 0.015 for middle, wide in ((0.3443, 0.1391), (0.425, 0.1391), (0.425, 0.1156))) and abs(y - 0.837) < 0.018


@SHAPES
def test_two_boxes_beside_each_other_in_a_match_are_no_end_screen(size):
    """A question of the game's has them as well, and it is answered with a green and a red one. They aren't around the middle of the window."""
    w, h = size
    for x in 0.3, 0.42, 0.55, 0.62:
        for morning in False, True:
            img = np.full((h, w, 3), 90, np.uint8)
            wide, high = (0.1156, 0.0556) if morning else (0.1391, 0.0653)
            for i, colour in enumerate(((19, 250, 20), (35, 31, 238))):
                left = x + i * 1.13 * wide
                cv2.rectangle(img, (round(left * w), round(0.81 * h)), (round((left + wide) * w), round((0.81 + high) * h)), colour, max(2, w // 640))
            middle = x + 1.065 * wide
            if abs(middle - 0.5) > 0.03 and abs(x + wide / 2 - 0.5) > 0.03:
                seen = vision.ending(img)
                assert not seen.again and not seen.lobby and not vision.is_over(img), (x, morning)


@WHEN
@pytest.mark.parametrize("size", shapes.WINDOWS, ids=str)
def test_sees_that_one_more_has_chosen_play_again(size, when):
    """Above the button stands how many of the players have. After its own click it has to be one more."""
    assert vision.again_count(shapes.ended(*size, **when)) is None
    seen = [vision.again_count(shapes.ended(*size, votes=votes, **when)) for votes in ("0/4", "1/4", "2/4", "3/4", "4/4")]
    for i, j in itertools.product(range(5), repeat=2):
        assert vision.is_same_count(seen[i], seen[j]) == (i == j), (i, j)
    assert not vision.is_same_count(seen[0], None) and not vision.is_same_count(None, seen[0])


@pytest.mark.parametrize("name, when", [("end_won_different", {"won": True}), ("end_lost_different", {"won": False}), ("end_won_next", {"won": True, "morning": True}),
                                        ("end_lost_again", {"won": False, "morning": True})])
def test_the_real_end_screens_of_2027(name, when):
    real = cv2.imread(str(ROOT / "tests/screens" / f"{name}.jpg"))
    for wide in 800, 1280, 1920, 2560:
        img = cv2.resize(real, (wide, round(wide * real.shape[0] / real.shape[1])), interpolation=cv2.INTER_AREA if wide < 1280 else cv2.INTER_CUBIC)
        screen, hits = B.classify(img, T)
        assert screen == "end" and "strange" not in hits and _on_again(hits["yes"], img.shape[1::-1], **when), wide
        assert ("you_lost" in hits) is not when["won"] and vision.is_over(img), wide


@pytest.mark.parametrize("missing", ["title", "again", "yes"])
def test_the_end_screen_with_a_part_that_looks_different(missing):
    """That's the one with a question. Any two of the three have to do."""
    shown = [p for p in ("title", "again", "yes") if p != missing]
    for size in shapes.WINDOWS[::3]:
        screen, hits = B.classify(shapes.end(*size, shown=shown), T)
        assert screen == "end" and _on_again(hits["yes"], size, won=False, morning=True), size


@SHAPES
def test_the_night_picker(size):
    for how in TEXTS:
        assert B.classify(shapes.choose(*size, how), T)[0] == "choose", how
        assert B.classify(shapes.votes(*size, how), T)[0] == "votes", how


@SHAPES
def test_the_votes_in_another_language(size):
    """The title is another one then, so it goes by the card in the middle."""
    page = night_page.foreign(night_page.votes(2, 3, "Hard"))
    for how in TEXTS:
        assert B.classify(shapes.votes(*size, how, page), T) == ("votes", {}), how


@SHAPES
def test_the_place_where_you_get_rewards_for_being_away(size):
    """It has a green button there, too: RETURN. It is almost twice as wide as YES, so a part of it is as large as that."""
    img, (w, h) = np.zeros((*size[::-1], 3), np.uint8), size
    x0, y0, x1, y1, line = round(0.3859 * w), round(0.7653 * h), round(0.607 * w), round(0.8486 * h), max(2, round(6 * h / 720))
    img[y0:y1, x0:x1] = 62, 253, 38
    img[y0 + line:y1 - line, x0 + line:x1 - line] = 0
    assert vision.yes_button(img) is None and B.classify(img, T)[0] == "loading"


@SHAPES
def test_the_big_christmas_tree_behind_the_hotbar_is_no_button(size):
    """On Christmas Endless it stands in the middle, as green as YES. What can be seen of it above the hotbar can be as wide as that, and then the
    match was over: the macro forgot all of its units and began again."""
    (w, h), night = size, cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg"))
    for wide in 0.10, 0.115, 0.125:
        for low in 0.825, 0.835, 0.845:                         # where the hotbar begins
            img = shapes.match(night, w, h, None)
            corners = [(0.42 - wide / 2, low), (0.42 + wide / 2, low), (0.42 + wide / 3, 0.70), (0.42 - wide / 3, 0.70)]
            cv2.fillPoly(img, [np.array([(round(x * w), round(y * h)) for x, y in corners], np.int32)], (48, 162, 64))
            img[round(low * h):, round(0.34 * w):round(0.66 * w)] = 12
            assert vision.yes_button(img) is None and B.classify(img, T)[0] == "match", (wide, low)


@pytest.mark.parametrize("path", sorted((ROOT / "tests").glob("*/match_*.*")) + sorted((ROOT / "tests" / "screens").glob("lo*.jpg")),
                         ids=lambda p: p.stem)
def test_nothing_else_is_taken_for_them(path):
    img = cv2.imread(str(path))
    for size in shapes.WINDOWS[::4] + [(1920, 1017)]:
        assert B.classify(cv2.resize(img, size, interpolation=cv2.INTER_AREA), T)[0] not in ("end", "choose", "votes"), size


def _x_of(size, height, scale):
    """Where the X of a pop-up is: 42 from its left edge and 24 from its top."""
    return size[0] / 2 - (200 - 42) * scale, height + 24 * scale


NIGHT = cv2.imread(str(ROOT / "tests" / "screens" / "match_night_15x.jpg"))


@SHAPES
def test_robloxs_popups_have_the_same_size_in_every_window(size):
    match = cv2.resize(NIGHT, size)
    assert "popup" not in B.classify(match, T)[1]
    for scale in (1, 1.25, 1.5, 2):                                 # Windows can show everything bigger
        if 426 * scale < size[1]:
            hit = B.classify(shapes.popup(match, size=scale), T)[1].get("popup")
            assert hit, scale
            x, y = _x_of(size, max((size[1] + 58) / 2, 213 * scale) - 211 * scale, scale)
            assert abs(hit.center[0] - x) < 5 * scale and abs(hit.center[1] - y) < 6 * scale, scale
        for height in (220, 300, 520):                              # not only the one about an event
            if height * scale < size[1] and 400 * scale < size[0]:
                hit = B.classify(shapes.prompt(match, height=height, size=scale), T)[1].get("popup")
                x, y = _x_of(size, size[1] / 2 - height * scale / 2, scale)
                assert hit and abs(hit.center[0] - x) < 5 * scale and abs(hit.center[1] - y) < 6 * scale, (scale, height)


TITLES = "Join Community", "Buy Item", "Xbox Friends", "Kick", "Moments", "| | | |"


@SHAPES
def test_a_title_is_no_x(size):
    """On some of Roblox's pop-ups the title is where others have their X, and that is on the right."""
    match = cv2.resize(NIGHT, size)
    for scale in (1, 1.25, 1.5, 2):
        if 300 * scale < size[1] and 400 * scale < size[0]:
            for title in TITLES:
                hit = B.classify(shapes.prompt(match, title, size=scale, x="right"), T)[1].get("popup")
                x, y = _x_of(size, size[1] / 2 - 150 * scale, scale)
                assert hit and abs(hit.center[0] - x - 316 * scale) < 6 * scale and abs(hit.center[1] - y) < 6 * scale, (scale, title)
                assert B.classify(shapes.prompt(match, title, size=scale, x="none"), T) == ("question", {}), (scale, title)


@SHAPES
def test_closes_robloxs_newer_boxes_too(size):
    """They come in three widths. The game's end screen has a panel in the same colour, so without an X it isn't one."""
    match = cv2.resize(NIGHT, size)
    for scale in (1, 1.25, 1.5, 2):
        for wide, high in ((320, 220), (480, 280), (640, 420)):
            if wide * scale < size[0] - 8 and high * scale < size[1]:
                for behind in (0.25, 1):                            # most of them darken the game a lot
                    hit = B.classify(shapes.dialog(match, wide, high, scale, behind=behind), T)[1].get("popup")
                    x, y = size[0] / 2 + (wide / 2 - 34) * scale, size[1] / 2 - (high / 2 - 34) * scale
                    assert hit and abs(hit.center[0] - x) < 6 * scale and abs(hit.center[1] - y) < 6 * scale, (scale, wide, behind)
                    screen, hits = B.classify(shapes.dialog(match, wide, high, scale, False, behind), T)
                    assert screen not in ("question", "error") and "popup" not in hits, (scale, wide, behind)


def test_a_box_with_narrow_margins():
    """Whatever this is: looking at it is no mistake."""
    for colour, *_ in vision.BOXES:
        for size in (1, 1.5, 2):
            for wide in range(10, 30):
                img, half = np.zeros((720, 1280, 3), np.uint8), int(200 * size)
                for x in (640 - half, 640 + half - wide):
                    img[250:480, x:x + wide] = colour
                assert vision.roblox_box(img) in (None, ("question", None, None))


@pytest.mark.parametrize("path", sorted((ROOT / "tests" / "frames").glob("*.png")), ids=lambda p: p.stem)
def test_the_popup_in_real_windows(path):
    """Most of them had Roblox's Join Event in front, one of them in a window of 800 x 599."""
    img = cv2.imread(str(path))
    hit = B.classify(img, T)[1].get("popup")
    if path.stem in ("match_21d051a", "match_5f0708", "match_e10b9e"):
        assert hit is None
    else:
        assert abs(hit.center[0] - (img.shape[1] / 2 - 158)) < 3 and abs(hit.center[1] - (215 if img.shape[0] == 599 else 202)) < 3


@SHAPES
@pytest.mark.parametrize("number", [278, 529, 267, 273, 276, 268, 277, 279, 264, 103, 1025, 1026, 1033])
def test_robloxs_error_box(size, number):
    for scale in (1, 1.25, 1.5, 2):
        if 400 * scale < size[0] and 250 * scale < size[1]:
            for behind in (NIGHT, np.zeros_like(NIGHT)):
                screen, hits = B.classify(shapes.error(cv2.resize(behind, size), number, scale), T)
                assert screen == "error" and hits["number"] == number, scale
                if number == 267:                                  # it has only an OK
                    assert hits["button"] is None
                    continue
                x, y = hits["button"].center
                assert abs(x - size[0] / 2 - 93 * scale) < 6 * scale and abs(y - size[1] / 2 - 87 * scale) < 6 * scale, scale


@pytest.mark.parametrize("words", [
    "(Fehlercode: #)", "(Código de error: #)", "(Code Erreur : #)", "(Hata Kodu: #)", "(Kode Eror: #)", "(Mã Lỗi: #)", "(Код ошибки: #)",
    "(エラーコード: #)", "(오류 코드: #)", "(错误代码： #)", "(รหัสข้อผิดพลาด: #)", "(# :أطخلا زمر)"])
def test_robloxs_error_box_in_another_language(words):
    """It isn't in English for everybody. Then the box was taken for a question, and the app waited for good. In Arabic the
    number is on the left."""
    for number in (264, 267, 268, 273, 277, 278, 279, 529, 610, 769, 1026):
        for scale in (1, 1.25, 1.5, 2):
            screen, hits = B.classify(shapes.error(NIGHT, number, scale, words), T)
            assert screen == "error" and hits["number"] == number and hits["button"], (number, scale)


@pytest.mark.parametrize("letters", shapes.LARGER)
def test_robloxs_error_box_with_larger_letters(letters):
    """Somebody has chosen those in Roblox's settings. Then the box was taken for a question, and nobody was brought back into the game."""
    for line, number in shapes.ERROR_LINES.items():
        for scale in (1, 1.25, 1.5, 2):
            screen, hits = B.classify(shapes.larger(NIGHT, line, letters, scale), T)
            assert screen == "error" and hits["number"] == number and hits["button"], (line, scale)


@pytest.mark.parametrize("letters", shapes.LARGER)
def test_a_question_with_larger_letters_is_no_error(letters):
    """2771 of something isn't error 771, whatever size its letters have."""
    for line in shapes.OTHER_LINES:
        for scale in (1, 1.25, 1.5, 2):
            assert B.classify(shapes.larger(NIGHT, line, letters, scale), T) == ("question", {}), (line, scale)


@pytest.mark.parametrize("last", ["(277)", "Gems (277)", "(277 Gems)", "(Pack 277)", "(Gems: 199)", "(Gems: 1277)",
                                  "(Gems: 277 Robux)", "(Gems: 277)?", "Gems: 277", "Gems: 277)", "(Gems: 277"])
def test_a_question_with_a_number_is_no_error(last):
    """The names of things you can buy can have a number, too. Its white button would buy them."""
    for scale in (1, 1.25, 1.5, 2):
        for old in (True, False):
            assert B.classify(shapes.purchase(NIGHT, scale, old, last), T) == ("question", {}), (scale, old)


@pytest.mark.parametrize("x", [3, 200, 386])
def test_a_box_whose_last_line_is_too_short_for_a_number(x):
    """At the side of the box there isn't even room for the digits it would be compared with."""
    box = cv2.imread(str(shapes.BOXES / "error_529.png"))
    box[60:190] = np.median(box[60:90, 30:370].reshape(-1, 3), axis=0)
    box[134:150, x:x + 3] = box[134:150, x + 8:x + 11] = 230
    assert vision.error_number(box) is None


@SHAPES
def test_never_presses_the_button_that_buys_something(size):
    for scale in (1, 1.25, 1.5, 2):
        if 400 * scale < size[0] and 250 * scale < size[1]:
            for name in ("match_night_15x", "choose_1", "end_lost_1", "lobby_1"):
                behind = cv2.resize(cv2.imread(str(ROOT / "tests" / "screens" / f"{name}.jpg")), size)
                for old in (True, False):
                    assert B.classify(shapes.purchase(behind, scale, old), T) == ("question", {}), (scale, name, old)


@pytest.mark.parametrize("path", sorted((ROOT / "tests" / "screens").glob("*.jpg")), ids=lambda p: p.stem)
def test_nothing_else_is_taken_for_robloxs_boxes(path):
    img = cv2.imread(str(path))
    dark = [(round(1280 * wide / 392), 720) for wide in (320, 400, 480, 640)]       # its end screen's panel is as wide then
    for size in shapes.WINDOWS[::4] + [(1280, 720)] + dark:
        screen, hits = B.classify(cv2.resize(img, size, interpolation=cv2.INTER_AREA), T)
        assert screen not in ("error", "question") or path.stem == "match_popup_over_end", size
        assert "popup" not in hits or path.stem == "match_popup_over_end", size
