"""What the window "What it sees" shows: what is kept of each look, and how it is drawn. Without any window."""
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import bot as B, camera, endless, maps, plans, seen as S, ui  # noqa: E402
from looter.vision import Card, Hit  # noqa: E402
from test_bot import FakeHands, FakeWin, World  # noqa: E402

GREY = 90
SIZES = [(800, 600), (1280, 720), (1920, 1080), (3440, 1440), (816, 1200)]


def grey(w=1280, h=720):
    return np.full((h, w, 3), GREY, np.uint8)


def there(out, x, y, colour, near=6):
    """Whether something of that colour is that close to a place in the picture (fractions)."""
    h, w = out.shape[:2]
    near = round(near * max(1, S.size_of(out)))
    x, y = round(x * w), round(y * h)
    part = out[max(0, y - near):y + near + 1, max(0, x - near):x + near + 1].astype(int)
    return bool((np.abs(part - colour).max(axis=2) < 40).any())


@pytest.fixture
def sim(monkeypatch):
    world, said = World(money=1000), []
    monkeypatch.setattr(B.system, "grab", lambda win: world.frame())
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bot = B.Bot(FakeWin(), {"slots": ["1", "2"], "upgrade": True, "speed": True, "maps": []}, lambda who, text: said.append(text))
    bot.money.read = lambda img: world.money
    bot.match = B.Match(started=-100.0, sig=np.zeros((24, 48)))
    bot.match.wave, bot.match.total = 4, 15
    bot.screen, bot.frame, bot.hits = "match", world.frame(), {"speed": ("1.5x", Hit(100, 500, 60, 40, 1.0))}
    bot.said_all = said
    return bot, world, FakeHands(world)


def look(bot):
    bot.seen.ask()
    bot.seen.look(bot)
    return bot.seen.latest()


# ---------------------------------------------------------------- what is kept

def test_costs_nothing_while_nobody_looks(sim, monkeypatch):
    """A whole match goes by, and nothing is worked out for a window that isn't open."""
    bot, world, hands = sim
    monkeypatch.setattr(S, "snapshot", lambda *a, **k: pytest.fail("nobody asked for that"))
    for i in range(6):
        bot.seen.look(bot)
        if bot.wants_hands(float(i)):
            bot.act(hands, float(i))
        bot.frame = world.frame()
    assert bot.match.units and bot.seen.latest() is None and not bot.seen.errors


def test_one_picture_for_each_time_it_is_asked(sim, monkeypatch):
    bot, _, _ = sim
    made, real = [], S.snapshot
    monkeypatch.setattr(S, "snapshot", lambda *a, **k: made.append(1) or real(*a, **k))
    first = look(bot)
    bot.seen.look(bot), bot.seen.look(bot)
    assert len(made) == 1 and bot.seen.latest() is first
    assert look(bot) is not first and len(made) == 2


def test_the_picture_itself_is_not_copied(sim):
    bot, _, _ = sim
    before = bot.frame.copy()
    snap = look(bot)
    S.draw(snap, (640, 480)), S.draw(snap)
    assert snap.img is bot.frame and np.array_equal(bot.frame, before)


def test_nothing_is_kept_once_the_window_is_closed(sim):
    bot, _, _ = sim
    assert look(bot)
    bot.seen.forget()
    bot.seen.look(bot)
    assert bot.seen.latest() is None


def test_closing_it_while_a_picture_is_being_made(sim, monkeypatch):
    bot, _, _ = sim
    real = S.snapshot
    monkeypatch.setattr(S, "snapshot", lambda *a, **k: bot.seen.forget() or real(*a, **k))
    bot.seen.ask()
    bot.seen.look(bot)
    assert bot.seen.latest() is None


def test_keeps_what_the_bot_knows_in_a_match(sim):
    bot, world, hands = sim
    bot.match.units = [B.Unit(0.6, 0.4, "2", level=3), B.Unit(0.2, 0.5, "1", side=2)]
    bot.match.side.trail = {(k, 8): 0.0 for k in range(-3, 4)}
    snap = look(bot)
    assert snap.units == ((0.6, 0.4, "2", 3),)                       # the other one is out of sight
    right, ahead = np.array(sorted(bot.match.side.trail)).T * B.CELL
    x, y = bot.match.eye.on_screen(right, ahead, world.base.shape)
    assert np.allclose(sorted(map(tuple, snap.pieces)), sorted(zip(x, y)))
    (x, y, w, h, text), = snap.boxes
    assert np.allclose((x, y, w, h), (100 / 1280, 500 / 720, 60 / 1280, 40 / 720)) and "1.5x" in text
    assert snap.caption.startswith("Wave 4 of 15")


def test_the_places_it_weighed_come_with_the_same_look(sim):
    bot, _, hands = sim
    look(bot)
    assert not bot.seen.latest().spots
    assert bot.wants_hands(0.0)
    snap = bot.seen.latest()
    assert len(snap.spots) > 20 and snap.picked == snap.spots[0] and snap.good and "slot" in snap.caption
    bot.match.side.tries.clear()
    bot.match.sides[0] = B.Side(walked=True)                         # the camera has turned: they are somewhere else now
    assert not look(bot).spots


def test_the_places_stay_until_the_next_time_it_weighs_some(sim, monkeypatch):
    """Else they would blink: the picture is there a little earlier than what it makes out of it."""
    bot, _, _ = sim
    now = [50.0]
    monkeypatch.setattr(S.time, "monotonic", lambda: now[0])
    look(bot), bot.wants_hands(0.0)
    now[0] += 1
    assert look(bot).spots
    now[0] += S.OLD_S
    assert not look(bot).spots


def test_shows_where_it_holds_a_unit_and_what_came_of_it(sim):
    bot, world, hands = sim
    world.money, shots, real = 5000, [], bot.seen.hold
    bot.cfg["slots"] = ["2"]

    def hold(b, *more):
        b.seen.ask()
        real(b, *more)
        shots.append(b.seen.latest())
    bot.seen.hold = hold
    bot.match.side.trail = {(k, 5): 0.0 for k in range(-8, -2)}      # on the left, where everything is red
    bot.seen.ask()
    assert bot.wants_hands(0.0)
    bot.act(hands, 0.0)
    assert shots and all(shot.tried and shot.picked == shot.tried[-1][:2] for shot in shots)
    assert {shot.tried[-1][2] for shot in shots} <= {"red", "green", None} and shots[0].tried[0][2] == "red"
    assert [len(shot.tried) for shot in shots] == list(range(1, len(shots) + 1))
    assert "red" in shots[0].caption


def test_remembers_the_last_click_for_a_moment(sim, monkeypatch):
    bot, _, hands = sim
    now = [50.0]
    monkeypatch.setattr(S.time, "monotonic", lambda: now[0])
    bot._click(hands, 320, 180)                                      # also one from before the window was opened
    assert look(bot).click == (0.25, 0.25)
    now[0] += S.CLICK_S + 1
    assert look(bot).click is None


def test_a_click_that_places_a_unit_counts_too(sim):
    bot, world, hands = sim
    world.money = 5000
    bot.wants_hands(0.0), bot.act(hands, 0.0)
    u = bot.match.units[0]
    assert np.allclose(look(bot).click, (u.fx, u.fy), atol=0.002)


def test_shows_the_open_card_of_a_unit(sim, monkeypatch):
    bot, world, _ = sim
    card = Card((700, 310), False, 100, False, (560, 610, 660, 300, 48, 20))
    monkeypatch.setattr(B, "unit_card", lambda img, but=(): card)
    bot.seen.ask()
    bot._card(True)
    snap = bot.seen.latest()
    x, y, w, h, text = next(box for box in snap.boxes if "card" in box[4])
    assert np.allclose((x, y, x + w, y + h), (560 / 1280, 300 / 720, 708 / 1280, 320 / 720)) and "card" in snap.caption


@pytest.mark.parametrize("which", ["endless", "night", "raised"])
def test_draws_the_path_of_a_map_it_knows(sim, which):
    bot, _, _ = sim
    m, up = bot.match, 0.0
    if which == "endless":
        m.map, m.view = endless, endless.View(0.0, 109.0, 0.0, float(np.radians(24)), 11.0)
        on = 0.0, 60.0
    elif which == "raised":                             # there the path lies higher than the floor, and you begin even higher
        m.map, on, up = next(one for one in plans.LESS_SEEN if one.name == "Christmas 2-5"), (-42.1, 0.0), 4.9
        m.view = maps.Stands(*map(float, maps.stand(np.radians(270), np.radians(24), 16.0, camera.HEAD + m.map.begin)))
    else:
        m.map = plans.MAPS[0]
        m.view = maps.Stands(*map(float, maps.stand(np.radians(40), np.radians(24), 16.0)))
        on = 40.0, -24.6
    snap = look(bot)
    x, y, away = m.view.on_screen(*on, bot.frame.shape, up)
    assert away > 1 and snap.lines and not len(snap.pieces)
    assert min(np.hypot(*(np.asarray(line) - (x, y)).T).min() for line in snap.lines) < 0.03
    assert all(np.isfinite(line).all() for line in snap.lines)


@pytest.mark.parametrize("screen, hits, words", [
    ("end", {"yes": Hit(474, 589, 140, 32, 1.0), "you_lost": Hit(500, 100, 200, 60, 1.0)}, {"Play Again", "You lost"}),
    ("end", {"yes": Hit(474, 589, 140, 32, 0.0), "strange": True}, {"Play Again should be here"}),
    ("error", {"button": Hit(500, 400, 90, 30, 1.0), "number": 277}, {"Reconnect"}),
    ("error", {"button": None, "number": 267}, set()),
    ("match", {"speed": ("1x", None), "popup": Hit(900, 200, 20, 20, 1.0)}, {"Closes this pop-up"}),
    ("choose", {"choose_game": Hit(300, 90, 272, 40, 1.0)}, {"Page for picking a night"}),
    ("votes", {"votes": Hit(300, 90, 272, 40, 1.0)}, {"Votes"}),
    ("lobby", {"lobby_swords": Hit(30, 300, 40, 40, 1.0)}, {"Lobby button"}),
    ("loading", {}, set()),
])
def test_names_what_it_recognised(sim, screen, hits, words):
    bot, _, _ = sim
    bot.screen, bot.hits, bot.match, bot.since = screen, hits, None, time.monotonic()
    snap = look(bot)
    assert {box[4] for box in snap.boxes} == words and snap.caption


def test_real_screens(sim):
    """Every kind of screen goes through the bot's own eyes and gets drawn."""
    bot, world, _ = sim
    for path in sorted((ROOT / "tests" / "screens").glob("*.jpg")):
        world.frame = lambda img=cv2.imread(str(path)): img
        bot.observe()
        snap = look(bot)
        assert not bot.seen.errors and snap.img is bot.frame and S.draw(snap, (640, 480)).shape[1] <= 640


def test_a_minimized_window_has_no_picture(sim):
    bot, world, _ = sim
    world.frame, bot.win = lambda: None, type("Win", (FakeWin,), {"hidden": True})()
    bot.observe()
    snap = look(bot)
    assert snap.img is None and "inimized" in snap.caption and S.draw(snap, (640, 480)).any()


def test_a_look_without_a_picture_keeps_the_one_before(sim):
    """That happens now and then, and it isn't worth a black window."""
    bot, world, _ = sim
    snap = look(bot)
    world.frame = lambda: None
    bot.observe()
    assert look(bot) is snap


# ---------------------------------------------------------------- it can't break the bot

def test_a_mistake_in_it_never_reaches_the_bot(sim, monkeypatch):
    bot, world, hands = sim
    monkeypatch.setattr(S, "snapshot", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(S, "Plan", lambda *a, **k: 1 / 0)
    world.money = 5000
    for i in range(4):
        bot.seen.ask()
        bot.seen.look(bot)
        if bot.wants_hands(float(i)):
            bot.act(hands, float(i))
        bot.frame = world.frame()
    bot._click(hands, 10, 10), bot._card(False)
    assert bot.match.units and bot.seen.errors > 4
    assert sum("What it sees" in text for text in bot.said_all) == 1         # said once


def test_not_even_when_nothing_can_be_said_about_it(sim):
    bot, _, hands = sim
    bot.log = lambda *a: 1 / 0
    bot.frame, bot.match = "no picture", None
    for wrong in (lambda: bot.seen.look(bot), lambda: bot.seen.look(None), lambda: bot.seen.hold(None, None, None, None, None),
                  lambda: bot.seen.click(None, "a", None)):
        bot.seen.ask()
        wrong()
    assert bot.seen.errors == 4


def test_handing_over_between_two_threads(sim):
    bot, _, _ = sim
    done, wrong, got = threading.Event(), [], 0

    def bots():
        i = 0
        while not done.is_set():
            i += 1
            bot.match.units = [B.Unit(0.5, 0.5, str(i), level=i)] * (i % 7)
            bot.match.side.trail[i % 40, 8] = 0.0
            bot.seen.look(bot)
    thread = threading.Thread(target=bots)
    thread.start()
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        bot.seen.ask()
        snap = bot.seen.latest()
        if snap is not None:
            got += 1
            if len({(u[2], u[3]) for u in snap.units}) > 1 or any(int(u[2]) != u[3] for u in snap.units):
                wrong.append(snap)
            S.draw(snap, (320, 240))
        if got % 50 == 49:
            bot.seen.forget()
    done.set(), thread.join()
    assert got and not wrong and not bot.seen.errors


# ---------------------------------------------------------------- how it is drawn

FULL = S.Snapshot(caption="Wave 4 of 15", spots=((0.7, 0.4), (0.72, 0.6), (0.8, 0.5)), good=2, picked=(0.7, 0.4),
                  tried=((0.3, 0.6, "red"),), units=((0.35, 0.35, "2", 3),), click=(0.55, 0.65),
                  pieces=np.array([(0.2, 0.5), (0.25, 0.5)]), lines=(np.array([(0.1, 0.25), (0.6, 0.25)]),),
                  boxes=((0.05, 0.7, 0.05, 0.05, "1.5x speed"),))


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("room", [None, (640, 480)])
def test_marks_are_where_they_should_be(size, room):
    out = S.draw(replace(FULL, img=grey(*size)), room)
    h, w = out.shape[:2]
    assert (w, h) == size if room is None else w <= 640 and h <= 480 and (w == 640 or h == 480)
    assert abs(w / h - size[0] / size[1]) < 0.01
    for x, y, colour in ((0.7, 0.4, S.PICKED), (0.72, 0.6, S.SPOT), (0.8, 0.5, S.POOR), (0.3, 0.6, S.RED), (0.35, 0.35, S.UNIT),
                         (0.55, 0.65, S.CLICK), (0.2, 0.5, S.PATH), (0.4, 0.25, S.PATH), (0.05, 0.72, S.BOX)):
        assert there(out, x, y, colour), (x, y, colour)
    assert (out[round(0.9 * h):, round(0.5 * w):] == GREY).all()     # and nothing where nothing is


@pytest.mark.parametrize("field", ["caption", "spots", "picked", "tried", "units", "click", "pieces", "lines", "boxes", "img"])
def test_anything_can_be_missing(field):
    empty = S.Snapshot()
    snap = replace(FULL, **{"img": grey(), field: getattr(empty, field)})
    for room in (None, (640, 480)):
        assert S.draw(snap, room).dtype == np.uint8 and S.with_words(snap).ndim == 3


def test_an_empty_one_and_strange_places():
    assert S.draw(S.Snapshot(), (640, 480)).ndim == S.with_words(S.Snapshot()).ndim == 3
    odd = ((-3.0, 0.5), (0.5, 9.0), (float("nan"), 0.5), (float("inf"), 0.5), (1e12, -1e12))
    S.draw(replace(FULL, img=grey(), spots=odd, picked=odd[2], click=odd[3], tried=tuple((*p, None) for p in odd),
                   units=tuple((*p, "1", None) for p in odd), pieces=np.array(odd), lines=(np.array(odd),),
                   boxes=tuple((*p, 0.1, 0.1, "") for p in odd)), (640, 480))


def test_the_path_is_dots_that_are_evenly_apart():
    """However many places the row of the path has: near the camera those are far apart, and far from it they are close."""
    row = np.linspace(0, 1, 500) ** 2 * 0.8 + 0.1
    few = S.draw(S.Snapshot(img=grey(), lines=(np.array([(0.1, 0.5), (0.9, 0.5)]),)), (640, 480))
    many = S.draw(S.Snapshot(img=grey(), lines=(np.stack([row, np.full(500, 0.5)], axis=1),)), (640, 480))
    assert np.array_equal(few, many)
    green = (np.abs(few.astype(int) - S.PATH).max(axis=2) < 40).astype(np.uint8)
    assert 50 < cv2.connectedComponents(green)[0] - 1 < 64 and not green[:, :60].any() and not green[:, 580:].any()


def test_ways_that_run_together_have_one_row_of_dots():
    """Two ways of a map often share a stretch. There the dots of the second would lie between those of the first."""
    first = np.array([(0.1, 0.5), (0.9, 0.5)])
    second = np.array([(0.3, 0.92), (0.3, 0.5), (0.9, 0.5)])        # comes from below and goes on with the first

    def dots(*lines):
        out = S.draw(S.Snapshot(img=grey(), lines=lines), (640, 360))
        green = (np.abs(out.astype(int) - S.PATH).max(axis=2) < 40).astype(np.uint8)
        return out, cv2.connectedComponents(green)[0] - 1
    (alone, a), (_, own), (both, n), (_, turned) = dots(first), dots(second[:2]), dots(first, second), dots(second, first)
    assert own > 12 and abs(n - (a + own)) <= 2 and abs(turned - n) <= 2
    assert np.array_equal(both[:, 220:], alone[:, 220:])              # past where they meet it is as with the first alone
    assert not np.array_equal(both[:, :220], alone[:, :220])


def much(out, colour):
    """How much of each pixel has that colour, on a ground that has the colour of the marks' edges."""
    return ((out[..., 2].astype(float) - S.EDGE[2]) / (colour[2] - S.EDGE[2])).clip(0, 1)


def lot(out, colour):
    """How many pixels of that colour there are: a pixel between the two colours counts as the part of it that is the colour."""
    return much(out, colour).sum()


@pytest.mark.parametrize("wide", [640, 800, 960, 1280, 1920])
def test_dots_are_round_however_small(wide):
    """OpenCV draws a disc of less than some pixels with four corners. A place for a unit is one, and each dot of a level. It
    also draws every disc half a pixel larger than asked, and the small ones are as large as that would be."""
    dark = np.full((wide * 9 // 16, wide, 3), S.EDGE, np.uint8)
    s = S.size_of(dark)
    for spots, good, colour, r in ((((0.5, 0.5),), 1, S.SPOT, 2.3), (((0.5, 0.5),), 0, S.POOR, 1.6)):
        out = S.draw(S.Snapshot(img=dark, spots=spots, good=good))
        assert lot(out, colour) == pytest.approx(np.pi * (r * s + 0.5) ** 2, rel=0.1), (colour, lot(out, colour))
        y, x = dark.shape[0] // 2, wide // 2
        near = much(out[y - 12:y + 13, x - 12:x + 13], colour)
        for across, straight in ((np.trace(near), near[12].sum()), (np.trace(near[::-1]), near[:, 12].sum())):
            assert 0.86 < across * 2 ** 0.5 / straight < 1.2          # with four corners it is 0.7: not as wide from corner to corner
    levels = [lot(S.draw(S.Snapshot(img=dark, units=((0.5, 0.5, "1", level),))), S.WHITE) for level in (None, 1, 4)]
    assert levels[1] - levels[0] == pytest.approx(np.pi * (1.3 * s + 0.5) ** 2, rel=0.12)
    assert levels[2] - levels[0] == pytest.approx(4 * np.pi * (1.3 * s + 0.5) ** 2, rel=0.12)


def test_a_small_dot_is_where_it_should_be_to_a_part_of_a_pixel():
    """Else the dots of a path are in a row that isn't quite even."""
    dark = np.full((360, 640, 3), S.EDGE, np.uint8)
    for x, y in ((320.5, 180.0), (100.25, 50.75), (7.75, 300.5)):
        got = much(S.draw(S.Snapshot(img=dark, spots=((x / 640, y / 360),), good=1)), S.SPOT)
        rows, columns = np.indices(got.shape)
        assert (columns * got).sum() / got.sum() == pytest.approx(x, abs=0.13)
        assert (rows * got).sum() / got.sum() == pytest.approx(y, abs=0.13)


def test_small_dots_at_the_edge_of_the_picture():
    """Half of one is in the picture then, and the rest of it nowhere."""
    edges = ((0.0, 0.0), (1.0, 1.0), (0.0, 0.5), (0.5, 1.0), (1.002, 0.3), (-0.002, 0.7), (0.4, -0.004))
    out = S.draw(S.Snapshot(img=grey(640, 360), spots=edges, good=len(edges), pieces=np.array(edges)))
    assert out.shape == (360, 640, 3) and (out[0, 0] != GREY).any() and (out[-1, -1] != GREY).any() and (out[180, 0] != GREY).any()
    assert (out[40:320, 8:632] == GREY).all()


@pytest.mark.parametrize("level", [-1, 0, float("nan"), float("inf"), -float("inf"), 10 ** 30, "3", "x", (), object()])
def test_the_level_of_a_unit_can_be_anything(level):
    out = S.draw(S.Snapshot(img=grey(), units=((0.5, 0.5, "1", level),)), (640, 480))
    assert there(out, 0.5, 0.5, S.UNIT)


def test_a_unit_shows_its_slot_and_a_dot_for_each_level():
    def one(slot, level):
        return S.draw(S.Snapshot(img=grey(), units=((0.5, 0.5, slot, level),)), (640, 480)).astype(int)
    plain, two, five = one("2", None), one("2", 2), one("2", 5)
    assert there(plain, 0.5, 0.5, S.UNIT) and there(plain, 0.5, 0.5, S.WHITE)
    number = np.argwhere((plain != one("4", None)).any(axis=2))
    assert len(number) and (np.abs(number - (180, 320)) < 8).all()                # the number is in the middle of it
    for few, more in ((plain, two), (two, five)):
        dots = np.argwhere((few != more).any(axis=2))
        assert len(dots) and (dots[:, 0] > 180 + 7).all() and (np.abs(dots[:, 1] - 320) < 12).all()        # the dots are below it
    assert np.ptp(np.argwhere((plain != five).any(axis=2))[:, 1]) > np.ptp(np.argwhere((plain != two).any(axis=2))[:, 1])
    assert np.array_equal(one("2", 6), one("2", 40))                              # there is an end to them


def test_labels_stay_in_the_picture():
    out = S.draw(S.Snapshot(img=grey(), boxes=((0.97, 0.0, 0.03, 0.03, "Closes this pop-up"),)), (640, 480))
    changed = (out != GREY).any(axis=2)
    assert changed[:, 480:].any() and changed.any(axis=0).sum() > 80


def test_only_the_best_places_are_drawn():
    """On Endless there are hundreds, and all of them hide the floor."""
    spots = tuple((0.1 + 0.8 * (i % 40) / 40, 0.3 + 0.03 * (i // 40)) for i in range(3 * S.MOST))
    out = S.draw(S.Snapshot(img=grey(), spots=spots, good=len(spots)))
    assert there(out, *spots[S.MOST - 1], S.SPOT, 2) and not there(out, *spots[S.MOST], S.SPOT, 2)


def test_names_of_things_side_by_side_are_not_on_top_of_each_other(monkeypatch):
    kept, real = [], S._tag
    monkeypatch.setattr(S, "_tag", lambda *a: (real(*a), kept.append(a[-1])))
    S.draw(S.Snapshot(img=grey(), boxes=((0.40, 0.5, 0.04, 0.06, "Game 1"), (0.45, 0.5, 0.04, 0.06, "Game 2"),
                                         (0.97, 0.5, 0.03, 0.06, "Game 3"))), (640, 480))
    boxes = kept[-1]
    assert len(boxes) == 3 and all(0 <= x0 and x1 <= 640 for x0, _, x1, _ in boxes)
    assert not [1 for i, a in enumerate(boxes) for b in boxes[:i] if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]]


def test_the_saved_picture_has_the_words_below_it():
    snap = replace(FULL, img=grey(1280, 720), caption="Wave 4 of 15. " + "It wants to place a unit from slot 2. " * 9)
    out = S.with_words(snap)
    assert out.shape[1] == 1280 and out.shape[0] > 720 and np.array_equal(out[:720], S.draw(snap))
    words = out[720:]
    assert (words.max(axis=2) > 150).any() and not (words[:, -4:].max(axis=2) > 150).any()       # none runs out of it
    for _, kind in S.LEGEND:
        assert (np.abs(words.astype(int) - S.OF[kind]).max(axis=2) < 10).any()


@pytest.mark.parametrize("text, kind", S.LEGEND)
def test_each_mark_has_a_small_picture_of_itself(text, kind):
    """For the window, next to what the mark means."""
    for s in (1.0, 1.5, 2.25):
        one = S.sign(kind, s, (10, 20, 30))
        assert one.shape == (round(16 * s), round(S.SIGN * s), 3) and (one[0, 0] == (10, 20, 30)).all()
        assert (np.abs(one.astype(int) - S.OF[kind]).max(axis=2) < 60).any()


def test_without_a_picture_it_is_as_large_as_the_room():
    assert S.draw(S.Snapshot(), (800, 450)).shape == (450, 800, 3) and S.draw(S.Snapshot()).shape == (*S.EMPTY, 3)
    assert len(np.unique(S.draw(S.Snapshot(), (800, 450)).reshape(-1, 3), axis=0)) > 1        # and it says so


def test_it_writes_without_the_font_of_the_app_too(monkeypatch):
    """An OpenCV before 5 can't draw with a font: then the letters are thin lines. The same if a font lets it down later."""
    snap = replace(FULL, img=grey())
    usual, marks, has_one = S.with_words(snap), S.draw(replace(snap, boxes=(), units=())), S._face(True) is not None
    for faces in ({True: None, False: None}, {True: object(), False: object()}):
        monkeypatch.setattr(S, "FACES", faces)
        thin = S.with_words(snap)
        assert faces == {True: None, False: None}
        assert thin.shape[1] == usual.shape[1] and (thin[720:].max(axis=2) > 150).any() and not (thin[720:, -4:].max(axis=2) > 150).any()
        assert np.array_equal(thin[:720], usual[:720]) != has_one                 # other letters
        assert np.array_equal(S.draw(replace(snap, boxes=(), units=())), marks)   # and the marks without any are the same
    monkeypatch.setattr(S, "FACES", {False: object()})                             # one that lets it down while it writes
    img = grey(100, 40)
    S._write(img, "abc", 5, 25, S.WHITE, 1.0)
    assert (img != GREY).any() and S.FACES == {False: None}


def test_round_corners_for_the_window():
    img = grey(64, 36)
    out = ui.rounded(img, 8, "#102030")
    assert out is img and (out[0, 0] == (0x30, 0x20, 0x10)).all() and (out[-1, -1] == (0x30, 0x20, 0x10)).all()
    assert (out[8:-8] == GREY).all() and (out[:, 8:-8] == GREY).all()
    assert ui.rounded(grey(4, 2), 8, "#102030").shape == (2, 4, 3)                # smaller than its corners


def test_drawing_is_quick():
    """In the largest window there is, and with all there can be on it. It happens twice a second, on slow computers as well. What
    else runs here doesn't count."""
    ways = tuple(np.stack([np.linspace(0.02, 0.98, 300), 0.3 + 0.1 * way + 0.05 * np.sin(np.linspace(0, 9, 300))], axis=1) for way in range(3))
    snap = replace(FULL, img=grey(3440, 1440), spots=tuple((x / 40, y / 20) for x in range(40) for y in range(20)), good=60, lines=ways,
                   units=tuple((0.1 + 0.08 * i, 0.8, str(i % 5 + 1), i % 7) for i in range(10)))
    for room in ((640, 360), (1920, 1080)):
        S.draw(snap, room)
        began = time.process_time()
        for _ in range(10):
            S.draw(snap, room)
        assert (time.process_time() - began) / 10 < 0.1, room
