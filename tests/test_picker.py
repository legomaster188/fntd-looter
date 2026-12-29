"""Picking the night, on a page that is drawn like the real one (night_page.py)."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
from looter import bot, picker  # noqa: E402
from looter.vision import Templates, evened  # noqa: E402
from night_page import SPANISH, WHITE, Endless, Night, endless_votes, votes, write  # noqa: E402

T = Templates()
SIZES = [(1280, 720), (1920, 1009), (816, 638), (3440, 1377)]


def pick(page, seconds=60, before=None, titled=True, **want):
    """Lets it pick a night. Gives it back, with all it clicked on. titled: whether the page has the title of the one for nights."""
    want = {"game": 1, "night": 1, "level": "Easy", **want} if titled else want
    p, did, seen = picker.Picker(want, before), [], None
    while page.now < seconds and not page.voted and not p.failed:
        img = page.image()
        if img is not seen:
            seen, title = img, T.find(img, "choose_game") if titled else None
            assert title or not titled, "it has to be the page for the night picker"
        at = p.next(img, title, page.now)
        if at:
            did.append(page.click(*at))
            p.clicked(page.now)
        page.now += 0.3
    return p, did


WANTED = [dict(game=1, night=1, level="Nightmare"), dict(game=1, night=1, level="Easy"), dict(game=2, night=4, level="Medium"),
          dict(game=2, night=6, level="Hard"), dict(game=1, night=3, level="Impossible")]
PRESSES = {"Easy": 0, "Medium": 1, "Hard": 2, "Impossible": 2, "Nightmare": 1}         # of an arrow, from Easy


@pytest.mark.parametrize("want", WANTED, ids=picker.name_of)
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_picks_the_night_you_want(size, want):
    page = Night(size)
    p, did = pick(page, **want)
    assert page.voted == want and not p.failed, (did, p.failed)
    assert p.voted and page.now < 15
    assert len(did) == 3 + PRESSES[want["level"]]           # game, difficulty, night, vote: no click for nothing


@pytest.mark.parametrize("n", range(len(shapes.WINDOWS)), ids=lambda n: "%dx%d" % shapes.WINDOWS[n])
def test_picks_it_in_a_window_of_any_size(n):
    want = dict(game=2, night=1 + n % 6, level=picker.LEVELS[n % 5])
    page = Night(shapes.WINDOWS[n])
    p, did = pick(page, **want)
    assert page.voted == want, (did, p.failed)


@pytest.mark.parametrize("deaf", [1, 2])
@pytest.mark.parametrize("lag", [0.2, 2.0])
@pytest.mark.parametrize("want", WANTED[:3], ids=picker.name_of)
def test_clicks_get_lost_and_the_server_is_slow(want, lag, deaf):
    page = Night(lag=lag, deaf=deaf)
    p, did = pick(page, **want)
    assert page.voted == want and len(did) == deaf + 3 + PRESSES[want["level"]], (did, p.failed)


@pytest.mark.parametrize("level", picker.LEVELS)
def test_something_is_picked_already(level):
    """You did that, or your vote was turned down: then the page comes back as it was."""
    for game, night in ((1, 3), (2, 3), (1, 5), (1, None)):
        page = Night()
        page.game, page.night, page.level = game, night, level
        p, did = pick(page, game=1, night=3, level="Medium")
        assert page.voted == dict(game=1, night=3, level="Medium"), (game, night, did, p.failed)
        if (game, night, level) == (1, 3, "Medium"):
            assert did == ["vote"]


def test_a_vote_that_was_turned_down():
    page = Night()
    p, did = pick(page, level="Nightmare")
    page.voted, page.now = None, page.now + 3
    p.next(page.image(), T.find(page.image(), "choose_game"), page.now)
    again, did = pick(page, seconds=page.now + 30, before=p, level="Nightmare")
    assert page.voted == dict(game=1, night=1, level="Nightmare") and did == ["vote"]
    page.voted = None
    again, did = pick(page, seconds=page.now + 30, before=again, level="Impossible")
    assert page.voted == dict(game=1, night=1, level="Impossible") and did == ["back", "vote"]


def _until(page, p, done):
    """Lets it click until something is the case, and goes no further."""
    while not done():
        img = page.image()
        at = p.next(img, T.find(img, "choose_game"), page.now)
        if at:
            page.click(*at), p.clicked(page.now)
        page.now += 0.1
        assert page.now < 30 and not p.failed


def test_you_choose_another_one_right_after_its_click_on_the_difficulty():
    """It hasn't seen yet that this click led to Nightmare, which can't be read."""
    page, p = Night(slow=0.5), picker.Picker(dict(game=2, night=4, level="Nightmare"))
    _until(page, p, lambda: p.step[0] == "level" and p.tries)
    page.now += 1
    again, did = pick(page, before=p, game=1, night=1, level="Medium")
    assert page.voted == dict(game=1, night=1, level="Medium"), (did, again.failed)


@pytest.mark.parametrize("when", [("night", 0), ("night", 1), ("vote", 0)],
                         ids=["before it does", "right after it did", "before it votes"])
def test_you_click_on_another_night(when):
    page, p = Night(lag=0), picker.Picker(dict(game=1, night=1, level="Easy"))
    _until(page, p, lambda: (p.step[0], p.tries) == when)
    x0, y0, x1, y1 = page.places["night", 2]
    page.click((x0 + x1) // 2, (y0 + y1) // 2)
    _until(page, p, lambda: page.voted)
    assert page.voted == dict(game=1, night=1, level="Easy")


def test_nightmare_is_chosen_already():
    """You did that, and it doesn't know about it: it was started after that."""
    for size, night in zip(shapes.WINDOWS[::4], (None, 3, 5, None, 3, 5)):
        page = Night(size)
        page.game, page.night, page.level = 1, night, "Nightmare"
        p, did = pick(page, game=1, night=3, level="Nightmare")
        assert page.voted == dict(game=1, night=3, level="Nightmare"), (size, night, did, p.failed)
        assert did == (["vote"] if night == 3 else [("night", 3), "vote"])


def test_another_difficulty_than_nightmare():
    """That one is black, so neither the word nor its arrows can be seen. They are where they always are."""
    for size in shapes.WINDOWS[::5]:
        page = Night(size)
        page.game, page.night, page.level = 1, 3, "Nightmare"
        p, did = pick(page, game=1, night=5, level="Hard")
        assert page.voted == dict(game=1, night=5, level="Hard"), (size, p.failed)
        assert did == ["back", "back", ("night", 5), "vote"]


def behind(page, *nights, shade=0):
    """The page with something in front of these nights, such as another window."""
    draw = page.draw
    def covered():
        img = draw()
        for n in nights if page.game else ():
            x0, y0, x1, y1 = page.places["night", n]
            img[y0 - 2:y1 + 2, x0 - 9:x1 + 9] = shade
        return img
    page.draw = covered
    return page


@pytest.mark.parametrize("size", [(1280, 720), (801, 599), (828, 1000)], ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("nights", [(1,), (1, 2), (2, 3)], ids=str)
@pytest.mark.parametrize("want", [1, 2, 4])
def test_some_nights_are_covered(size, nights, want):
    """In a small window no number can be read alone. The first row it saw was Night 1 for it then, and it picked Night 2."""
    page = behind(Night(size), *nights)
    p, did = pick(page, night=want, level="Nightmare")
    assert page.voted == dict(game=1, night=want, level="Nightmare"), (did, p.failed)
    assert did == [("game", 1), "back", ("night", want), "vote"]


def test_a_covered_night_that_is_picked_already():
    """Nothing else is green, and VOTE is lit. A click on it would undo that."""
    page = behind(Night((828, 1000)), 2)
    page.game, page.night = 1, 2
    p, did = pick(page, night=2)
    assert page.voted == dict(game=1, night=2, level="Easy") and did == ["vote"], (did, p.failed)


def test_something_stays_in_front_of_the_night():
    """The clicks go to that. So this one can't be picked."""
    page = behind(Night(locked=[1]), 1)
    page.game, page.night = 1, 3
    p, did = pick(page, night=1)
    assert not page.voted and p.failed == "Night 1 can't be picked. Is it unlocked on this account?" and set(did) == {("night", 1)}


@pytest.mark.parametrize("wide", [1280, 1100, 958, 888, 828, 801, 700])
@pytest.mark.parametrize("hidden", [(), (1,), (1, 2), (1, 2, 3), (2,), (3, 4), (1, 4)], ids=str)
def test_knows_the_rows_of_the_real_page(wide, hidden):
    """Night 3 and Nightmare are picked on it."""
    k, part = wide / 1280, cv2.imread(str(ROOT / "tests" / "nights" / "christmas.png"))
    img = np.zeros((672, 1280, 3), np.uint8)
    img[140:510, 480:1040] = part
    for n in hidden:
        img[int(184.5 + 28.8 * n):int(212 + 28.8 * n), 830:1025] = 0
    img = cv2.resize(img, (wide, round(672 * k)), interpolation=cv2.INTER_AREA)
    page = picker.read(img, T.find(img, "choose_game"))
    assert [box.colour for box in page.nights] == ["hidden" if n in hidden else "green" if n == 3 else "white" for n in range(1, 6)]
    for n, box in enumerate(page.nights, 1):
        assert abs(box.center[0] / k - 927) < 5 and abs(box.center[1] / k - (198 + 28.8 * n)) < 4, (n, box)
    assert page.vote and page.level is None
    for (x, y), right in zip(page.arrows, (853, 1001)):
        assert abs(x / k - right) < 12 and abs(y / k - 435) < 10, page.arrows


@pytest.mark.parametrize("slow", [1.0, 2.0, 3.0])
@pytest.mark.parametrize("want", WANTED[:3], ids=picker.name_of)
def test_a_page_that_answers_late(want, slow):
    """A second click on a game closes it again, and one too many on an arrow is the wrong difficulty."""
    page = Night(slow=slow)
    p, did = pick(page, seconds=120, **want)
    assert page.voted == want and len(did) <= 12, (did, p.failed)


def test_never_clicks_on_and_on():
    """Every click changes something, but it doesn't get anywhere."""
    page = Night(skips=("Nightmare",))
    p, did = pick(page, seconds=300, level="Nightmare")
    assert not page.voted and len(did) <= picker.CLICKS and page.now < 60
    assert p.failed == "Nightmare can't be picked. Is it unlocked on this account?"
    page = Night(slow=30.0)
    p, did = pick(page, seconds=300, game=2, level="Hard")
    assert p.failed and len(did) <= picker.CLICKS


def test_its_time_is_up_right_after_its_vote(monkeypatch):
    """The page stays for a few seconds then. That is no reason to say that voting doesn't work."""
    page = Night()
    pick(page)
    monkeypatch.setattr(picker, "LIMIT_S", page.now + 1)
    page = Night(mute=True)
    p, did = pick(page)
    assert did.count("vote") == 1 and page.now > picker.LIMIT_S + picker.WAITS["vote"] - 2 and p.failed


def test_a_page_that_never_stays_the_same():
    """After a change it waits a moment before it clicks. It doesn't do only that for the rest of the night."""
    p, now = picker.Picker({"game": 2, "night": 1, "level": "Easy"}), 0
    whole = Night().image()
    title, bare = T.find(whole, "choose_game"), whole.copy()
    bare[title.y + 2 * title.h:] = 0
    while now < 200 and not p.failed:
        assert p.next(whole if round(now / 0.3) % 2 else bare, title, now) is None
        now += 0.3
    assert p.failed and now < picker.LIMIT_S + 1


def test_waits_for_vote_to_light_up():
    """It never does. It is there, but one sees through it."""
    page = Night(dim=True)
    p, did = pick(page, game=2, night=2, level="Medium")
    assert p.failed == "can't read this page." and did == [("game", 2), "next", ("night", 2)]


def test_a_vote_that_does_nothing():
    page = Night(mute=True)
    p, did = pick(page, night=2)
    assert p.failed == "VOTE doesn't do anything." and did == [("game", 1), ("night", 2)] + ["vote"] * 3 and p.voted


def test_a_night_or_a_game_that_is_not_unlocked():
    page = Night(locked=(4, 5, 6), closed=(2,))
    p, did = pick(page, night=5)
    assert not page.voted and p.failed == "Night 5 can't be picked. Is it unlocked on this account?"
    assert did == [("game", 1)] + [("night", 5)] * 3
    page = Night(closed=(2,))
    p, did = pick(page, game=2)
    assert not page.voted and p.failed == "Game 2 can't be picked. Is it unlocked on this account?"


def test_christmas_has_fewer_nights():
    page = Night(nights=5)
    p, did = pick(page, night=5, level="Hard")
    assert page.voted == dict(game=1, night=5, level="Hard")
    page = Night(nights=5)
    p, did = pick(page, night=6)
    assert not page.voted and p.failed == "There is no Night 6 on the page. Is it unlocked on this account?"
    assert did == [("game", 1)]


ENDLESS_SIZES = [(1280, 720), (958, 599), (801, 599), (1920, 1009)]


@pytest.mark.parametrize("look", Endless.LOOKS)
@pytest.mark.parametrize("size", ENDLESS_SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_endless_has_only_games(size, look):
    """It picks the game and votes, whether a night was chosen in the app too or only the game is known. Nothing else on the
    page gets a click, however much it looks like a button."""
    for want in (dict(game=2, night=4, level="Hard"), dict(game=1), dict(game=2)):
        page = Endless(size, look)
        p, did = pick(page, titled=False, **want)
        assert did == [("game", want["game"]), "vote"] and page.voted["game"] == want["game"], (want, did, p.failed)


def test_a_page_for_nights_after_all():
    """Its title couldn't be made out. When the nights show up, it leaves them to the player."""
    for size in ENDLESS_SIZES[:2]:
        page = Night(size)
        p, did = pick(page, titled=False, game=1)
        assert did == [("game", 1)] and p.failed == picker.NIGHTS_HERE and not page.voted


@pytest.mark.parametrize("size, locked, level", [((1280, 720), (), "Nightmare"), ((958, 599), (2, 3, 4, 5, 6), "Nightmare"), ((801, 599), (), "Nightmare"),
                                                 ((828, 1000), (5, 6), "Nightmare"), ((1920, 1009), (2, 3, 4, 5, 6), "Hard"),
                                                 ((3440, 1377), (), "Nightmare")], ids=lambda s: str(s))
def test_the_page_for_nights_in_another_language(size, locked, level):
    """Its title is another one, so it goes by the rest. Nightmare is black, and in a small window no night can be read alone."""
    page = Night(size, words=SPANISH, locked=locked)
    p, did = pick(page, titled=False, game=1, night=1, level=level)
    assert page.voted == dict(game=1, night=1, level=level), (did, p.failed)
    assert len(did) == 3 + PRESSES[level] and p.page.nights


@pytest.mark.parametrize("size", ENDLESS_SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_nightmare_is_chosen_already_in_another_language(size):
    page = Night(size, words=SPANISH, locked=(2, 3, 4, 5))
    page.game, page.level = 1, "Nightmare"
    p, did = pick(page, titled=False, game=1, night=1, level="Nightmare")
    assert page.voted == dict(game=1, night=1, level="Nightmare") and did == [("night", 1), "vote"], (did, p.failed)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_difficulty_in_other_colours_is_not_taken_for_nightmare(size):
    """A filter for the colours of the screen can do that. It was taken for Nightmare then, and Easy got played."""
    for level in ("Nightmare", "Easy"):
        page = Night(size, tint=lambda colour: (colour[2] // 2, colour[1] // 2, colour[0]))
        p, did = pick(page, level=level)
        assert not page.voted and p.failed == "can't read which difficulty is chosen." and did == [("game", 1)], (level, did)


def _screen(red, green, blue):
    """What a screen makes of red, green and blue: how much of the three it shows for each."""
    mix = np.float32([row[::-1] for row in (blue, green, red)])
    return lambda img: (255 * np.clip((img.astype(np.float32) / 255) ** 2.2 @ mix.T, 0, 1) ** (1 / 2.2)).round().astype(np.uint8)


SCREENS = {"a Mac's": _screen((0.82, 0.18, 0), (0.03, 0.97, 0), (0.02, 0.07, 0.91)),              # both as on the pictures of testers
           "a PC's": _screen((1.045, -0.045, 0), (0.06, 0.88, 0.06), (0, 0.085, 0.915)),
           "pale": lambda img: (255 * (img / 255.0) ** 0.6).round().astype(np.uint8), "dark": lambda img: (0.7 * img).round().astype(np.uint8),
           "bluish": lambda img: (img * (1, 0.9, 0.7)).round().astype(np.uint8), "warm": lambda img: (img * (0.6, 0.85, 1)).round().astype(np.uint8),
           "washed out": lambda img: (0.75 * img + 0.25 * img @ np.float32([0.11, 0.59, 0.3])[:, None]).round().astype(np.uint8)}
of_screens = pytest.mark.parametrize("screen", SCREENS.values(), ids=SCREENS)


@of_screens
@pytest.mark.parametrize("size", [(1920, 1009), (816, 638)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_picks_every_difficulty_on_a_screen_with_other_colours(size, screen):
    """There it took the first letter of Easy for the arrow beside it, and clicked on that until it gave up. Hard was Impossible for it."""
    for level, presses in PRESSES.items():
        page = Night(size)
        draw = page.draw
        page.draw = lambda: screen(draw())
        p, did = pick(page, game=2, night=3, level=level)
        assert page.voted == dict(game=2, night=3, level=level), (level, did, p.failed)
        assert len(did) == 3 + presses, (level, did)


@of_screens
def test_reads_the_difficulty_of_the_votes_on_a_screen_with_other_colours(screen):
    for level in picker.LEVELS:
        assert picker.chosen(screen(votes(2, 3, level))) == {"game": 2, "night": 3, "level": None if level == "Nightmare" else level}


@pytest.mark.parametrize("screen", [None, *SCREENS.values()], ids=["", *SCREENS])
@pytest.mark.parametrize("size", [(1920, 1009), (1278, 664), (816, 638)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_picks_every_difficulty_while_only_the_first_night_is_open(size, screen):
    """The others are red then and the first one is green, so none of them is white. It took the yellow of both together for the white of that
    screen, and the white line round Nightmare had a colour that no difficulty has."""
    for level, presses in PRESSES.items():
        page = Night(size, locked=(2, 3, 4, 5, 6), red=True, outline=0.5)
        draw = page.draw
        page.draw = lambda: screen(draw()) if screen else draw()
        p, did = pick(page, game=1, night=1, level=level)
        assert page.voted == dict(game=1, night=1, level=level), (level, did, p.failed)
        assert len(did) == 3 + presses, (level, did)


LIGHTS = [1.6, 2.0, 2.6, 3.0, 3.4, 3.7, 4.0, 5.0, 6.0]
RED_IS_FULL = 3.8                       # with more light the dark red of Impossible is as strong as the one of Hard, and it can't tell them apart


def _in_hdr_mode(img, light):
    """What it gets to see of a picture from a screen in HDR mode."""
    return evened(shapes.brighter(img, light), light)


@pytest.mark.parametrize("light", LIGHTS)
@pytest.mark.parametrize("size", [(1920, 1080), (1280, 720), (816, 638)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_picks_every_difficulty_on_a_screen_in_hdr_mode(size, light):
    """The button to vote had the green of Easy there, where the white line behind it shows through. Nightmare has no colour, so that was taken
    for the difficulty, and it went back and forth between Nightmare and Impossible until it gave up."""
    for level, presses in PRESSES.items():
        if level == "Impossible" and light > RED_IS_FULL:
            continue
        page = Night(size)
        draw = page.draw
        page.draw = lambda: _in_hdr_mode(draw(), light)
        p, did = pick(page, game=2, night=3, level=level)
        assert page.voted == dict(game=2, night=3, level=level), (level, did, p.failed)
        assert len(did) == 3 + presses, (level, did)


@pytest.mark.parametrize("night", [None, 1], ids=["dim", "lit"])
@pytest.mark.parametrize("light", LIGHTS)
def test_nightmare_has_no_colour_on_a_screen_in_hdr_mode(light, night):
    """The thin line round it can be of any grey. Where one of the three colours just reached the most there is and the others didn't, it was
    red."""
    for outline in np.linspace(0.3, 1, 29):
        page = Night((1920, 1080), outline=outline)
        page.game, page.level, page.night = 1, "Nightmare", night
        img = _in_hdr_mode(page.image(), light)
        seen = picker.read(img, T.find(img, "choose_game"))
        assert seen.level is None and not seen.coloured and len(seen.nights) == 6, (round(outline, 3), seen.level)


@pytest.mark.parametrize("light", LIGHTS)
def test_reads_a_real_page_with_nightmare_on_a_screen_in_hdr_mode(light):
    img = _in_hdr_mode(cv2.imread(str(ROOT / "tests" / "phone" / "choose_vote.jpg")), light)
    page = picker.read(img, T.find(img, "choose_game"))
    assert page.vote and page.level is None and not page.coloured


@pytest.mark.parametrize("light", LIGHTS)
def test_reads_the_difficulty_of_the_votes_on_a_screen_in_hdr_mode(light):
    for level in picker.LEVELS:
        seen = {"Nightmare": None, "Impossible": "Hard" if light > RED_IS_FULL else level}.get(level, level)
        assert picker.chosen(_in_hdr_mode(votes(2, 3, level), light)) == {"game": 2, "night": 3, "level": seen}


@pytest.mark.parametrize("which", ["left", "right", "both"])
def test_an_arrow_that_is_not_seen_is_where_it_always_is(which):
    """The mouse can be in front of it, or a window."""
    for size in shapes.WINDOWS[::4]:
        page = Night(size)
        page.game = 1
        img = page.image().copy()
        for name in {"left": ["back"], "right": ["next"], "both": ["back", "next"]}[which]:
            x0, y0, x1, y1 = (round(at) for at in page.places[name])
            img[y0:y1, x0:x1] = 0
        found = picker.read(img, T.find(img, "choose_game"))
        assert found.level == "Easy" and [page.click(*at) for at in found.arrows] == ["back", "next"], (size, found.arrows)


def test_the_word_nightmare_has_no_colour():
    """On a real page. Its outline is white."""
    page = cv2.imread(str(ROOT / "tests" / "nights" / "christmas.png"))
    img = np.zeros((672, 1280, 3), np.uint8)
    img[140:510, 480:1040] = page
    for wide in (801, 958, 1280, 1920):
        small = cv2.resize(img, (wide, 672 * wide // 1280), interpolation=cv2.INTER_AREA if wide <= 1280 else cv2.INTER_CUBIC)
        page = picker.read(small, T.find(small, "choose_game"))
        assert page.nights and page.level is None and not page.coloured


def test_the_mouse_is_in_front_of_a_number():
    """It is left where it clicked, and the game draws it."""
    page = Endless(closed=(2,))
    known = picker.two_games(page.image())
    x, y = known[0].center
    img = page.image().copy()
    cv2.fillPoly(img, [np.array([(x, y), (x, y + 19), (x + 13, y + 13)])], (255, 255, 255))
    assert len(picker.two_games(img, known)) == 2 and bot.classify(img, T, known)[0] == "choose"


@pytest.mark.parametrize("folder", ["screens", "frames", "cards"])
def test_nothing_else_has_the_two_games(folder):
    for path in sorted((ROOT / "tests" / folder).glob("*.jpg")):
        img = cv2.imread(str(path))
        for size in (img.shape[1::-1], (958, 599), (801, 599), (1920, 1009)):
            found = picker.two_games(cv2.resize(img, size, interpolation=cv2.INTER_AREA))
            assert not found or path.name.startswith("choose"), (path.name, size)


def test_reads_which_game_of_endless_gets_played():
    for game in (1, 2):
        img = endless_votes(game)
        assert picker.endless_game(img) == game and picker.chosen(img) is None and not picker.is_christmas(img)
    for night in (votes(1, 2, "Easy"), votes(800, 1, "Easy"), votes(801, 2, "Hard")):
        assert picker.endless_game(night) is None and picker.chosen(night)


@pytest.mark.parametrize("look", Endless.LOOKS)
@pytest.mark.parametrize("size", ENDLESS_SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_knows_the_page_of_endless(size, look):
    """By its two boxes: the rest of it isn't where it is on the page for nights, nor as big."""
    for game, closed in ((None, ()), (1, ()), (2, ()), (None, (2,)), (1, (2,))):
        page = Endless(size, look, closed=closed)
        page.game = game
        assert bot.classify(page.image(), T)[0] == "choose", (game, closed)


def test_a_page_it_cannot_read():
    """Whatever it is: it doesn't click around on it, and leaves the night to you."""
    page = Night()
    page.draw = lambda: shapes.choose(1280, 720)                # as if the game's boxes didn't react
    p, did = pick(page)
    assert p.failed and page.now < 20
    empty = shapes.choose(1280, 720)
    empty[240:320, 550:720] = 0
    page.draw, page.now, page.drawn = lambda: empty, 0.0, {}
    p, did = pick(page)
    assert p.failed == "can't read this page." and did == []


# ---------------------------------------------------------------- what is going to be played

@pytest.mark.parametrize("size", shapes.WINDOWS, ids=lambda s: f"{s[0]}x{s[1]}")
def test_reads_what_was_chosen(size):
    for how in ("width", "height"):
        assert picker.chosen(shapes.votes(*size, how)) == {"game": 1, "night": 1, "level": "Easy"}, how


@pytest.mark.parametrize("look", ["the real one", "in Spanish"])
@pytest.mark.parametrize("size", [(683, 705), (816, 638), (1280, 720)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_page_of_endless_is_not_the_one_with_the_votes(size, look):
    """Its boxes are near the middle, too. With the mouse in front of one it isn't known by the two of them."""
    for game in (1, 2):
        page = Endless(size, look)
        page.game = game
        img = page.image().copy()
        x0, y0, x1, y1 = page.places["game", 1]
        img[(y0 + y1) // 2:y1 + 9, (x0 + x1) // 2:(x0 + x1) // 2 + 12] = 255
        assert not picker.is_votes(img) and bot.classify(img, T)[0] != "votes"


def test_reads_the_other_nights_too():
    for game, night, level in ((2, 6, "Hard"), (1, 3, "Medium"), (800, 5, "Impossible"), (801, 2, "Nightmare"), (2, 4, "Easy")):
        page = votes(game, night, level)
        assert picker.chosen(page) == {"game": {800: 1, 801: 2}.get(game, game), "night": night,
                                       "level": None if level == "Nightmare" else level}
        assert picker.is_christmas(page) == (game > 10)


@pytest.mark.parametrize("width", [801, 958, 1100, 1920])
def test_reads_a_number_that_cuts_its_box_in_two(width):
    """800 is as wide as its box. Its black edge has as many pixels in every window, so in a small one it hides both sides of
    the box. There the first game of Christmas was a night like any other."""
    for game, night in ((800, 1), (800, 5), (801, 4), (1, 3)):
        page = votes(game, night, "Hard", edge=round(4 * 1280 / width))
        page = cv2.resize(page, (width, width * 9 // 16), interpolation=cv2.INTER_AREA)
        assert picker.chosen(page) == {"game": {800: 1, 801: 2}.get(game, game), "night": night, "level": "Hard"}, (game, night)
        assert picker.is_christmas(page) == (game > 10)


@pytest.mark.parametrize("shade", [100, 135, 180])
def test_the_card_around_it_is_not_the_box_of_the_game(shade):
    """Its outline is grey, now a little darker and now a little brighter than what counts. Then the 1 of Night 1 was the game, and
    the seconds until it starts were the night: 30."""
    page = votes(800, 1, "Nightmare")
    page[200:315] = page[545:] = 0
    cv2.rectangle(page, (505, 205), (775, 545), (shade,) * 3, 2)
    write(page, "Automatically starting in 30", 640, 600, 12, WHITE)
    assert picker.chosen(page) == {"game": 1, "night": 1, "level": None}


@pytest.mark.parametrize("page", ["votes", "lobby", "drawn"])
def test_a_page_that_ends_at_the_bottom_of_a_box(page):
    """While its window changes its size, the picture can end right below any box. There is no night below it then, and the look at that
    page ended with an error."""
    img = np.zeros((1000, 958, 3), np.uint8)
    cv2.rectangle(img, (450, 930), (508, 999), WHITE, 2)
    whole = {"votes": votes(1, 1, "Easy"), "lobby": cv2.imread(str(ROOT / "tests" / "screens" / "lobby_1.jpg")), "drawn": img}[page]
    for high in range(whole.shape[0] // 2, whole.shape[0] + 1) if page != "drawn" else [1000]:
        part = whole[:high]
        assert picker.chosen(part) in (None, {"game": 1, "night": 1, "level": "Easy"}, {"game": 1, "night": 1, "level": None}), high
    assert bot.classify(img, T)[0] == "loading"


@pytest.mark.parametrize("page", [Night, Endless])
def test_a_page_that_is_cut_off_anywhere(page):
    """It can't be read yet then, and that is all."""
    page = page((958, 599))
    page.game = page.night = 1
    img = page.image()
    title = T.find(img, "choose_game")
    for high in range(100, 599, 23):
        for part in (img[:high], img[599 - high:]):
            bot.classify(part, T), picker.read(part), picker.read(part, T.find(part, "choose_game"))
            if title and title.y + title.h <= high:
                picker.read(img[:high], title)
    for wide in range(100, 958, 41):
        for part in (img[:, :wide], img[:, 958 - wide:]):
            bot.classify(part, T), picker.read(part), picker.read(part, T.find(part, "choose_game"))


def test_no_game_has_a_night_30():
    assert picker.chosen(votes(1, 30, "Easy")) is None and picker.is_votes(votes(1, 30, "Easy"))


def test_reads_the_night_in_other_languages():
    """In some of them, like Turkish, the number comes first. Then it can't tell which night that is, but whether it is one of
    Christmas."""
    for words in ("Noche {}", "Nacht {}", "Nuit {}", "Notte {}"):
        assert picker.chosen(votes(2, 4, "Easy", words=words)) == {"game": 2, "night": 4, "level": "Easy"}, words
    for game in (800, 801, 1):
        page = votes(game, 5, "Hard", words="{} Gece")
        assert picker.is_christmas(page) == (game > 10) and picker.chosen(page) is None


@pytest.mark.parametrize("edge", [4, 7])
@pytest.mark.parametrize("game", [800, 801])
def test_half_a_number_is_none(game, edge):
    """With two windows side by side on a small screen the 8 can't be read. Without it these are Endless and the first game."""
    page = cv2.resize(votes(game, 5, "Hard", edge), (683, 384), interpolation=cv2.INTER_AREA)
    assert (picker.chosen(page), picker.endless_game(page)) == (None, None)


@pytest.mark.parametrize("name", ["choose_1", "choose_2"])
def test_a_dark_page_is_not_one_without_frames(name):
    """Behind something dark the lines round the games are lost before their numbers are. That is no reason to open Roblox again."""
    whole = cv2.imread(str(ROOT / "tests" / "screens" / f"{name}.jpg"))
    for wide in 1000, 1280, 1920:
        img = cv2.resize(whole, None, fx=wide / whole.shape[1], fy=wide / whole.shape[1])
        title = T.find(img, "choose_game")
        for light in range(30, 101, 2):
            assert not picker.read((img * (light / 100)).astype(np.uint8), title).bare, (wide, light)


@pytest.mark.parametrize("path", sorted((ROOT / "tests" / "screens").glob("*.jpg")), ids=lambda p: p.stem)
def test_reads_nothing_elsewhere(path):
    if path.stem != "votes_1":
        assert picker.chosen(cv2.imread(str(path))) is None
