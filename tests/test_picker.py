"""Picking the night, on a page that is put together here in many ways (night_page.py)."""
import sys
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
from looter import picker  # noqa: E402
from looter.vision import Templates  # noqa: E402
from night_page import LOOKS, Night, votes  # noqa: E402

T = Templates()


def pick(page, seconds=60, before=None, **want):
    """Lets it pick a night. Gives it back, with all it clicked on."""
    p, did, seen = picker.Picker({"game": 1, "night": 1, "level": "Easy", **want}, before), [], None
    while page.now < seconds and not page.voted and not p.failed:
        img = page.image()
        if img is not seen:
            seen, title = img, T.find(img, "choose_game")
            assert title, "it has to be the page for the night picker"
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
@pytest.mark.parametrize("look", LOOKS)
def test_picks_the_night_you_want(look, want):
    page = Night(look)
    p, did = pick(page, **want)
    assert page.voted == want and not p.failed, (did, p.failed)
    assert p.voted and page.now < 15
    assert len(did) == 3 + PRESSES[want["level"]]           # game, difficulty, night, vote: no click for nothing


@pytest.mark.parametrize("n", range(len(shapes.WINDOWS)), ids=lambda n: "%dx%d" % shapes.WINDOWS[n])
def test_picks_it_in_a_window_of_any_size(n):
    want = dict(game=2, night=5, level="Nightmare")
    for look in (list(LOOKS)[n % 5], list(LOOKS)[(n + 2) % 5]):         # all five with all sizes would take minutes
        page = Night(look, shapes.WINDOWS[n])
        p, did = pick(page, **want)
        assert page.voted == want, (look, did, p.failed)


@pytest.mark.parametrize("deaf", [1, 2])
@pytest.mark.parametrize("lag", [0.2, 2.0])
@pytest.mark.parametrize("want", WANTED[:3], ids=picker.name_of)
def test_clicks_get_lost_and_the_server_is_slow(want, lag, deaf):
    page = Night(lag=lag, deaf=deaf)
    p, did = pick(page, **want)
    assert page.voted == want and len(did) == deaf + 3 + PRESSES[want["level"]], (did, p.failed)


@pytest.mark.parametrize("look", LOOKS)
def test_something_is_picked_already(look):
    """You did that, or your vote was turned down: then the page comes back as it was."""
    for level in picker.LEVELS[:4]:
        for game, night in ((1, 3), (2, 3), (1, 5), (1, None)):
            page = Night(look)
            page.game, page.night, page.level = game, night, level
            p, did = pick(page, game=1, night=3, level="Medium")
            assert page.voted == dict(game=1, night=3, level="Medium"), (game, night, level, did, p.failed)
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
    again, did = pick(page, seconds=page.now + 30, before=again, level="Impossible")       # it knows where the arrows are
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
@pytest.mark.parametrize("look", LOOKS)
def test_you_click_on_another_night(look, when):
    page, p = Night(look, lag=0), picker.Picker(dict(game=1, night=1, level="Easy"))
    _until(page, p, lambda: (p.step[0], p.tries) == when)
    x0, y0, x1, y1 = page.places["night", 2]
    page.click((x0 + x1) // 2, (y0 + y1) // 2)
    _until(page, p, lambda: page.voted)
    assert page.voted == dict(game=1, night=1, level="Easy")


@pytest.mark.parametrize("look", LOOKS)
def test_nightmare_is_chosen_already(look):
    """You did that, and it doesn't know about it: it was started after that."""
    for size, night in zip(shapes.WINDOWS[::4], (None, 3, 5, None, 3, 5)):
        page = Night(look, size)
        page.game, page.night, page.level = 1, night, "Nightmare"
        p, did = pick(page, game=1, night=3, level="Nightmare")
        assert page.voted == dict(game=1, night=3, level="Nightmare"), (size, night, did, p.failed)
        assert did == (["vote"] if night == 3 else [("night", 3), "vote"])


@pytest.mark.parametrize("look", LOOKS)
def test_a_night_you_picked_is_not_endless(look):
    """You have picked one on Nightmare, which is black and can't be read. It wants another one, so it doesn't vote."""
    for size in shapes.WINDOWS[::5]:
        page = Night(look, size)
        page.game, page.night, page.level = 1, 3, "Nightmare"
        p, did = pick(page, game=1, night=5, level="Hard")
        assert not page.voted and did == [] and p.failed == "can't read this page.", size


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
    whole = Night(list(LOOKS)[0]).image()
    title, bare = T.find(whole, "choose_game"), whole.copy()
    bare[title.y + 2 * title.h:] = 0
    while now < 200 and not p.failed:
        assert p.next(whole if round(now / 0.3) % 2 else bare, title, now) is None
        now += 0.3
    assert p.failed and now < picker.LIMIT_S + 1


@pytest.mark.parametrize("look", LOOKS)
def test_presses_no_other_button_instead_of_vote(look):
    """VOTE can't be seen, but below it there is another button that looks like it."""
    page = Night(look, dim=True)
    p, did = pick(page, game=2, night=2, level="Medium")
    assert p.failed == "can't read this page." and did == [("game", 2), "next", ("night", 2)]


def test_a_vote_that_does_nothing():
    page = Night(mute=True)
    p, did = pick(page, night=2)
    assert p.failed == "VOTE doesn't do anything." and did == [("game", 1), ("night", 2)] + ["vote"] * 3 and p.voted


@pytest.mark.parametrize("look", LOOKS)
def test_a_night_or_a_game_that_is_not_unlocked(look):
    page = Night(look, locked=(4, 5, 6), closed=(2,))
    p, did = pick(page, night=5)
    assert not page.voted and p.failed == "Night 5 can't be picked. Is it unlocked on this account?"
    assert did == [("game", 1)] + [("night", 5)] * 3
    page = Night(look, closed=(2,))
    p, did = pick(page, game=2)
    assert not page.voted and p.failed == "Game 2 can't be picked. Is it unlocked on this account?"


def test_christmas_has_fewer_nights():
    page = Night(nights=5)
    p, did = pick(page, night=5, level="Hard")
    assert page.voted == dict(game=1, night=5, level="Hard")
    page = Night(nights=5)
    p, did = pick(page, night=6)
    assert not page.voted and p.failed == "This game has no Night 6."
    assert did == [("game", 1)]


@pytest.mark.parametrize("size", shapes.WINDOWS[::3], ids=lambda s: f"{s[0]}x{s[1]}")
def test_endless_has_only_games(size):
    page = Night(size=size, endless=True)
    p, did = pick(page, game=2, night=4, level="Hard")
    assert did == [("game", 2), "vote"], p.failed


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


def test_reads_the_other_nights_too():
    for game, night, level in ((2, 6, "Hard"), (1, 3, "Medium"), (800, 5, "Impossible"), (801, 2, "Nightmare"), (2, 4, "Easy")):
        assert picker.chosen(votes(game, night, level)) == {"game": {800: 1, 801: 2}.get(game, game), "night": night,
                                                            "level": None if level == "Nightmare" else level}


@pytest.mark.parametrize("path", sorted((ROOT / "tests" / "screens").glob("*.jpg")), ids=lambda p: p.stem)
def test_reads_nothing_elsewhere(path):
    if path.stem != "votes_1":
        assert picker.chosen(cv2.imread(str(path))) is None
