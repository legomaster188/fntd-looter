"""Rolling for an enchant (looter/enchant.py), on a page that is drawn like the real one (enchant_page.py). Every press costs a Soul, an enchant that
is rolled away is gone, and right beside it Souls cost Robux. So most of this is about what it must not do."""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from enchant_page import COLOURS, RARE, Enchants  # noqa: E402
from looter import bot as B, config, enchant, runner  # noqa: E402

ALL = ("Damage I", "Damage II", "Damage III", "Range I", "Range II", "Range III", "Speed I", "Speed II", "Speed III", "Withered", "Boss Killer",
       "Puppet's Nightmare", "Shadow")
SIZES = [(1280, 720), (1024, 576), (1920, 1009), (816, 638), (3440, 1377), (683, 705), (1561, 720), (2340, 1080)]
of_size = pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")


# ---------------------------------------------------------------- reading the page

@of_size
def test_tells_every_enchant_apart(size):
    read = {name: enchant.read(Enchants(size, name).image()) for name in ("None", *ALL)}
    assert {name: page and page.name for name, page in read.items()} == {name: name for name in read}


@of_size
def test_reads_the_souls(size):
    many = 0, 1, 9, 10, 45, 78, 122, 236, 2970, 13608
    assert [enchant.read(Enchants(size, souls=souls).image()).souls for souls in many] == list(many)


@of_size
@pytest.mark.parametrize("step", [1, 2.6], ids=["PC", "phone"])
def test_the_letters_have_whole_sizes(size, step):
    """So in most windows they are a bit smaller than the page would have them, on a phone up to several pixels."""
    if step > 1 and min(size) < 700:
        pytest.skip("no phone has so few pixels")
    for name, souls in (("Damage I", 7), ("Damage II", 45), ("Damage III", 2970), ("Range III", 60), ("Speed II", 188), ("Boss Killer", 359), ("Withered", 13608)):
        page = enchant.read(Enchants(size, name, souls, point=step).image())
        assert (page.name, page.souls) == (name, souls)


@of_size
def test_the_mouse_lies_on_the_button_after_a_press(size):
    """The game draws it into the picture, and the button gets larger under it."""
    page = Enchants(size, "Speed III", 45, hand=True)
    bot = enchant.Enchanter(enchant.read(page.image()), ["Shadow"], 0, lambda text: None, 0.0)
    for now in (0.5, 1.0):
        bot.look(enchant.read(page.image()), None, now)
    page.click(*bot.next(1.2))
    page.now = 0.1
    again = enchant.read(page.image())
    assert page.presses == 1 and not page.elsewhere and (again.name, again.souls) == ("Speed III", 45) and enchant.same_unit(again.unit, bot.unit)
    page.click(*again.button.center)                       # and right on its letters, when you have done it
    assert enchant.read(page.image()).name == "Speed III"


@pytest.mark.parametrize("wide", [0.8, 1.25])
def test_a_page_that_is_stretched(wide):
    """The game's other pages keep their shape in every window. Should this one not do that, its letters still do."""
    for name in "Range II", "Withered", "Puppet's Nightmare":
        page = enchant.read(Enchants((1280, 720), name, 45, wide=wide).image())
        assert (page.name, page.souls) == (name, 45)


@of_size
def test_the_longest_name_can_stand_in_two_lines(size):
    assert enchant.read(Enchants(size, "Puppet's Nightmare", lines=2).image()).name == "Puppet's Nightmare"


@pytest.mark.parametrize("grown", [0.02, 0.3, 0.6, 0.85])
def test_a_name_that_still_grows_is_not_read_yet(grown):
    """After a roll it takes a moment until it has its size."""
    page = Enchants(has="Damage II", souls=45)
    page.now, page.rolled_at = 5 + grown * page.GROWS_S, 5
    assert enchant.read(page.image()).name in (None, "Damage II") and (grown > 0.8 or enchant.read(page.image()).name is None)


@pytest.mark.parametrize("name", ["Damage IV", "Damage", "Range V", "Frozen", "Boss Slayer", "Shadow II", "Withered I", "Nightmare"])
def test_a_name_it_does_not_know_is_none_of_the_others(name, monkeypatch):
    """An update of the game can bring new ones, and those are likely to be good."""
    monkeypatch.setitem(COLOURS, name.split()[0], COLOURS.get(name.split()[0], ((90, 230, 120), (200, 250, 90))))
    assert enchant.read(Enchants(has=name).image()).name is None


def test_souls_behind_something_are_not_read():
    page = Enchants(souls=2970)
    img = page.image()
    (x0, y0), (x1, y1) = (tuple(round(v) for v in page.to(x, y)) for x, y in ((-50, -90), (-14, -50)))
    img[y0:y1, x0:x1] = 120
    assert enchant.read(img).souls is None


@of_size
def test_sees_whether_a_unit_is_chosen(size):
    assert enchant.read(Enchants(size).image()).unit is not None
    for lines in 1, 2:
        assert enchant.read(Enchants(size, unit=None, lines=lines).image()).unit is None, lines


def test_sees_that_it_is_another_unit():
    one, again, other, colder = (enchant.read(page.image()) for page in (Enchants(has="Range I", souls=9), Enchants(has="Shadow", souls=8),
                                                                       Enchants(unit="Paperpals"), Enchants(unit="Endo 02")))
    assert enchant.same_unit(one.unit, again.unit) and not enchant.same_unit(one.unit, other.unit) and not enchant.same_unit(one.unit, colder.unit)


@of_size
def test_sees_the_question_before_a_rare_one_goes(size):
    page = Enchants(size, "Shadow")
    before = enchant.read(page.image())
    assert enchant.asks(page.image(), before.button) is None
    page.now = 9.0
    page.click(*before.button.center)
    page.now = 10.0
    assert page.asks_at is not None and enchant.read(page.image()) is None
    page.click(*enchant.asks(page.image(), before.button).center)
    assert page.did[-1][1] == "YES" and not page.elsewhere


PICTURES = sorted(path for folder in ("screens", "frames", "phone", "nights", "boxes", "open_cards") for path in (ROOT / "tests" / folder).glob("*.*g"))


@pytest.mark.parametrize("path", PICTURES, ids=lambda p: f"{p.parent.name} {p.stem}")
def test_no_other_page_is_that_one(path):
    img = cv2.imread(str(path))
    assert enchant.read(img) is None and not enchant.is_open(img)


def test_the_page_is_a_screen_of_its_own():
    """It lies over the lobby, and the lobby's button can still be seen beside it."""
    for size in SIZES:
        assert B.classify(Enchants(size).image(), B.Templates())[0] == "enchant", size


def changed(page):
    """The game has made another page of it: where ENCHANT was there is something else."""
    img = page.image()
    (x0, y0), (x1, y1) = (tuple(round(v) for v in page.to(x, y)) for x, y in ((20, -10), (200, 60)))
    img[y0:y1, x0:x1] = 90
    return img


@of_size
def test_a_page_that_it_cannot_read_is_not_the_lobby(size):
    """The button of the lobby is there beside it, and from the lobby it walks to an elevator. The game has changed this page before."""
    screen, hits = B.classify(changed(Enchants(size)), B.Templates())
    assert screen == "enchant" and "page" not in hits
    asked = Enchants(size, "Shadow")
    asked.asks_at = 0.0
    assert B.classify(asked.image(), B.Templates())[0] == "enchant"


@of_size
@pytest.mark.parametrize("has", ["Shadow", "Puppet's Nightmare"])
def test_the_question_is_no_end_screen(size, has):
    """Its YES is green, as the one for Play Again is. That gets pressed at any time, and here it would roll a rare one away."""
    page = Enchants(size, has)
    page.asks_at = 0.0
    screen, hits = B.classify(page.image(), B.Templates())
    assert screen != "end" and "yes" not in hits


# ---------------------------------------------------------------- how many Souls it takes

def test_says_how_many_souls_it_takes():
    assert enchant.takes(RARE) == (40, 90)              # on average, and in 9 of 10 cases no more than that
    assert enchant.takes(["Damage I", "Range I", "Speed I"]) == (2, 4)
    assert enchant.takes(["Shadow"]) == (1000, 2400)
    assert enchant.takes([]) is None and sum(enchant.CHANCES.values()) == pytest.approx(100, abs=0.1)


# ---------------------------------------------------------------- rolling

class Win:
    hwnd = 7

    def __init__(self, page):
        self.page = page

    def client_rect(self):
        return 0, 0, *self.page.size

    def minimized(self):
        return False


class Hands:
    def __init__(self, page):
        self.page = page

    def focus(self, hwnd):
        return True

    def covered(self, x, y):
        return False

    def click(self, x, y):
        self.page.click(x, y)
        self.page.now += 0.1

    def key(self, name, hold=0.05):
        assert name == "Q"


def start(monkeypatch, page, want=RARE, most=0, pressed=True, **settings):
    """An account on that page, and you have just pressed Start. bot.said: its log."""
    monkeypatch.setattr(B.system, "grab", lambda win: page.image())
    monkeypatch.setattr(B.time, "sleep", lambda s: setattr(page, "now", page.now + s))
    monkeypatch.setattr(B.time, "monotonic", lambda: page.now)
    said, page.now = [], max(page.now, 100.0)
    bot = B.Bot(Win(page), {**config.DEFAULTS, "enchants": list(want), "enchant_souls": most, **settings}, lambda who, text: said.append(text))
    bot.said_all, bot.begins = said, B.BEGINS if pressed else 0
    return bot


def goes_on(bot, seconds=600.0, look=0.3, until=lambda: False, past=False):
    """Goes on until it has come to an end, or past that. Gives back what it says about itself then."""
    page, hands = bot.win.page, Hands(bot.win.page)
    end = page.now + seconds
    while page.now < end and not until() and (past or not (bot.enchanter and bot.enchanter.over)):
        bot.observe()
        if bot.wants_hands(page.now):
            bot.act(hands, page.now)
        page.now += look
    bot.observe()
    assert not page.elsewhere and not page.too_soon, (page.did, page.elsewhere)
    return bot.state()


@of_size
def test_rolls_until_the_unit_has_one_of_them(monkeypatch, size):
    page = Enchants(size, "Range I", 50, ["Damage I", "Speed III", "Damage I", "Range II", "Boss Killer", "Shadow"])
    bot = start(monkeypatch, page)
    assert goes_on(bot) == "Got Boss Killer"
    assert (page.has, page.souls, page.rolls) == ("Boss Killer", 45, 5) and bot.said_all[-1].startswith("got Boss Killer after 5 Souls")
    assert goes_on(bot, 60, past=True) == "Got Boss Killer" and page.rolls == 5


def test_a_roll_takes_no_longer_than_it_has_to(monkeypatch):
    page = Enchants(comes=["Damage I"] * 39 + ["Shadow"])
    bot = start(monkeypatch, page)
    goes_on(bot)
    assert page.has == "Shadow" and page.now - 100 < 40 * 2


def test_the_same_one_again_is_a_roll_too(monkeypatch):
    page = Enchants(has="Damage I", souls=9, comes=["Damage I"] * 3 + ["Withered"])
    assert goes_on(start(monkeypatch, page)) == "Got Withered" and page.rolls == 4


def test_asks_nobody_for_what_you_do_not_want(monkeypatch):
    """You only want Shadow, so the other rare ones go, and the game asks each time whether that is all right."""
    page = Enchants(has="Withered", souls=20, comes=["Boss Killer", "Puppet's Nightmare", "Range I", "Withered", "Shadow", "Damage I"])
    bot = start(monkeypatch, page, ["Shadow"])
    assert goes_on(bot) == "Got Shadow" and page.rolls == 5
    assert [what for _, what in page.did] == ["ENCHANT", "YES", "ENCHANT", "YES", "ENCHANT", "YES", "ENCHANT", "ENCHANT", "YES"]


@pytest.mark.parametrize("want, comes, keeps", [
    (["Speed III"], ["Damage I", "Damage III", "Shadow", "Speed III"], "Shadow"), (["Range III", "Damage III"], ["Range II", "Withered", "Range III"], "Withered"),
    (["Speed III", "Shadow"], ["Withered", "Speed III"], "Speed III"), (["Withered"], ["Boss Killer", "Withered"], "Withered"),
    (["Withered"], ["Puppet's Nightmare", "Withered"], "Puppet's Nightmare")])
def test_never_rolls_a_rarer_one_away(monkeypatch, want, comes, keeps):
    """Who wants Speed III doesn't want to lose a Shadow. But who has chosen Shadow as well has seen the other rare ones, and left them out."""
    page = Enchants(souls=50, comes=comes)
    bot = start(monkeypatch, page, want)
    assert goes_on(bot) == f"Got {keeps}" and page.has == keeps
    assert ("rarer" in bot.said_all[-1]) == (keeps not in want)


@pytest.mark.parametrize("has", ["Shadow", "Boss Killer"])
def test_a_unit_that_has_one_already_keeps_it(monkeypatch, has):
    page = Enchants(has=has)
    bot = start(monkeypatch, page)
    assert goes_on(bot) == f"Got {has}" and not page.did and "already" in bot.said_all[-1]


def test_stops_when_there_are_no_souls_left(monkeypatch):
    page = Enchants(souls=7)
    bot = start(monkeypatch, page)
    assert goes_on(bot) == "No Souls left" and (page.rolls, page.presses) == (7, 7) and "7 Souls" in bot.said_all[-1]
    page = Enchants(souls=0)
    assert goes_on(start(monkeypatch, page)) == "No Souls left" and not page.did


def test_the_last_soul_can_be_the_lucky_one(monkeypatch):
    page = Enchants(souls=3, comes=["Damage I", "Range I", "Shadow"])
    assert goes_on(start(monkeypatch, page)) == "Got Shadow" and page.souls == 0


@pytest.mark.parametrize("most", [1, 5, 25])
def test_spends_no_more_souls_than_you_allow(monkeypatch, most):
    page = Enchants(souls=50)
    bot = start(monkeypatch, page, most=most)
    assert goes_on(bot) == f"Spent {most} Soul{'s' * (most > 1)}" and page.souls == 50 - most and "none of what you chose" in bot.said_all[-1]


def test_you_buy_souls_meanwhile(monkeypatch):
    """That is no roll, and those are not spent."""
    page = Enchants(souls=4)
    bot = start(monkeypatch, page, most=6)
    goes_on(bot, until=lambda: page.souls == 2 and not bot.enchanter.waits)
    page.souls += 25
    assert goes_on(bot) == "Spent 6 Souls" and page.rolls == 6


# ---- only when you mean it
def test_does_nothing_on_a_page_that_you_open_later(monkeypatch):
    """It rolls when you press Start with the page open. One that is opened later you may only want to look at."""
    page = Enchants(comes=["Shadow"])
    page.open = False
    bot = start(monkeypatch, page)
    goes_on(bot, 5)
    page.open = True
    goes_on(bot, 60)
    assert not page.did and bot.screen == "enchant" and any("press Start" in line for line in bot.said_all)


def test_something_can_be_in_the_way_as_you_press_start(monkeypatch):
    """Like your mouse, on its way from there."""
    page = Enchants(comes=["Shadow"])
    bot = start(monkeypatch, page)
    real = page.image
    monkeypatch.setattr(page, "image", lambda: page.behind if page.now < 100.5 else real())
    assert goes_on(bot) == "Got Shadow"


def test_what_you_press_yourself_stays_up_to_you(monkeypatch):
    """It is started, but not to roll. You press ENCHANT, and think about the question for a while."""
    page = Enchants(has="Shadow")
    bot = start(monkeypatch, page, pressed=False)
    goes_on(bot, 5)
    page.click(*page.to(*page.ENCHANT[:2]))
    goes_on(bot, 60)
    assert [what for _, what in page.did] == ["ENCHANT"] and page.has == "Shadow"


def test_says_so_when_an_update_has_changed_the_page(monkeypatch):
    page, covered = Enchants(), True
    bot = start(monkeypatch, page)
    monkeypatch.setattr(B.system, "grab", lambda win: changed(page) if page.open and covered else page.image())
    goes_on(bot, 60)
    assert not page.did and bot.state() == "Can't read this page" and bot.problem() == "enchanting: can't read the page"
    assert sum("can't read" in line for line in bot.said_all) == 1
    covered = False                                    # so it was only something on top of it
    goes_on(bot, 5)
    assert not page.did and bot.state() == "On the Enchant page" and bot.problem() is None
    page.open, covered = False, True
    goes_on(bot, 5)
    page.open = True
    goes_on(bot, 5)
    assert bot.state() == "On the Enchant page" and bot.problem() is None, "you only look at it"


@pytest.mark.parametrize("want", [[], ["Shadow II"]], ids=["none", "one that there isn't"])
def test_does_nothing_until_you_have_chosen_one(monkeypatch, want):
    page = Enchants()
    bot = start(monkeypatch, page, want=want)
    goes_on(bot, 60)
    assert not page.did and bot.state() == "Choose an enchant" and config.DEFAULTS["enchants"] == []


def test_does_nothing_without_a_unit(monkeypatch):
    page = Enchants(unit=None)
    bot = start(monkeypatch, page)
    goes_on(bot, 60)
    assert not page.did and bot.state() == "Choose a unit"


def test_another_unit_is_not_rolled_for(monkeypatch):
    page = Enchants(has="Range I", comes=["Damage I"] * 30)
    bot = start(monkeypatch, page)
    goes_on(bot, until=lambda: page.rolls == 4)
    page.unit, page.has = "Paperpals", "Damage III"
    rolls = page.rolls + len(page.coming)
    goes_on(bot, 60)
    assert page.rolls == rolls and "another unit" in bot.said_all[-1].lower()
    bot.begins = True                                      # and Start goes on with that one
    page.comes = ["Shadow"]
    bot.observe()
    assert goes_on(bot) == "Got Shadow"


@pytest.mark.parametrize("x", [(-84, -28), (-155, -28), (-84, 41), (-155, 41), (-52, 6), (-119, 100), (-25, 71)], ids=str)
def test_the_button_that_takes_an_enchant_off_is_not_another_unit(monkeypatch, x):
    """It comes with the first enchant, and nobody has seen yet where."""
    page = Enchants(comes=["Range I", "Damage III", "Speed II", "Shadow"], x=x, unit="Endo 02")
    bot = start(monkeypatch, page)
    assert goes_on(bot) == "Got Shadow" and page.rolls == 4


def test_leaves_it_to_the_game_when_that_rolls_by_itself(monkeypatch):
    """It has an auto enchant of its own now, which stops at what you left open there. ENCHANT does nothing meanwhile."""
    page = Enchants(auto=True, comes=["Withered", "Shadow"])
    bot = start(monkeypatch, page, ["Shadow"])
    assert goes_on(bot, 30) == "The game rolls" and not page.did and bot.problem() is None
    assert any("STOP ENCHANTING" in line for line in bot.said_all)
    page = Enchants(comes=["Damage I", "Range I", "Damage II", "Withered", "Shadow"])
    bot = start(monkeypatch, page, ["Shadow"])
    goes_on(bot, until=lambda: page.rolls == 2)
    page.auto = True                                   # you press that one meanwhile
    did = len(page.did)
    assert goes_on(bot, 30) == "The game rolls" and len(page.did) <= did + 1


def test_the_page_closes_in_the_middle(monkeypatch):
    page = Enchants()
    bot = start(monkeypatch, page)
    goes_on(bot, until=lambda: page.rolls == 3)
    page.open = False
    goes_on(bot, 20)
    did = len(page.did)
    page.open = True
    goes_on(bot, 30)
    assert len(page.did) == did and bot.enchanter is None and any("closed" in line for line in bot.said_all)


# ---- what must never happen: a good one that is rolled away
@pytest.mark.parametrize("lag", [0.05, 0.3, 0.9, 1.4, 3.0, 7.0])
def test_a_slow_server_is_waited_for(monkeypatch, lag):
    """A second press before the answer to the first one is there would roll away what that has brought."""
    page = Enchants(has="Damage I", comes=["Range I", "Speed II", "Shadow", "Damage I"], lag=lag)
    assert goes_on(start(monkeypatch, page)) == "Got Shadow" and page.presses == 3 and "Shadow" not in page.lost


@pytest.mark.parametrize("stays, lag", [(True, 0.3), (True, 1.5), (True, 2.5), (True, 4.0), (True, 8.0), (False, 9.5)])
def test_yes_is_pressed_once_for_each_question(monkeypatch, stays, lag):
    """Nobody has seen yet whether the question stays until the server has answered. A second press would roll away what the first one has brought."""
    page = Enchants(has="Withered", comes=["Shadow", "Damage I", "Damage II"], lag=lag, stays=stays)
    assert goes_on(start(monkeypatch, page, ["Shadow"])) == "Got Shadow"
    assert [what for _, what in page.did] == ["ENCHANT", "YES"] and "Shadow" not in page.lost


def test_a_yes_that_does_nothing_is_left_to_you(monkeypatch):
    page = Enchants(has="Withered", lag=math.inf, stays=True)
    bot = start(monkeypatch, page, ["Shadow"])
    assert goes_on(bot) == "Press YES yourself" and bot.problem() == "enchanting: YES does nothing"
    assert goes_on(bot, 60, past=True) == "Press YES yourself" and [what for _, what in page.did].count("YES") == enchant.VAIN


@pytest.mark.parametrize("deaf", [(1,), (3, 4)])
def test_a_press_that_gets_lost_is_made_again(monkeypatch, deaf):
    page = Enchants(comes=["Range I", "Speed II", "Shadow"], deaf=deaf)
    assert goes_on(start(monkeypatch, page)) == "Got Shadow" and page.presses == 3 + len(deaf)


def test_a_button_that_does_nothing_is_not_pressed_all_night(monkeypatch):
    page = Enchants(deaf=range(1, 1000))
    bot = start(monkeypatch, page)
    assert goes_on(bot) == "ENCHANT does nothing" and page.presses <= 4


def test_a_question_that_it_cannot_read_is_left_to_you(monkeypatch):
    """Nobody has a picture of the real one yet. So this has to go well even if that looks quite different."""
    page = Enchants(has="Withered", comes=["Damage I", "Shadow"])
    monkeypatch.setattr(enchant, "asks", lambda *_: None)
    bot = start(monkeypatch, page, ["Shadow"])
    assert goes_on(bot) == "Press YES yourself" and bot.problem() == "enchanting: can't find YES when the game asks before a rare enchant goes"
    assert goes_on(bot, 30, past=True) == "Press YES yourself" and len(page.did) == 1, "it still says so when you look at it later"
    page.click(*page.to(70, 89))
    goes_on(bot, 5, past=True)
    assert page.rolls == 1 and len(page.did) == 2
    bot.begins = True
    bot.observe()
    assert goes_on(bot) == "Got Shadow"


def test_what_goes_wrong_there_goes_into_a_report(monkeypatch):
    page = Enchants(deaf=range(1000))
    bot = start(monkeypatch, page)
    goes_on(bot)
    assert bot.problem() == "enchanting: ENCHANT does nothing" and "wants Withered, " in bot.story()[0] and "50 Souls, 0 spent" in bot.story()[0]
    for page in Enchants(comes=["Shadow"]), Enchants(souls=0), Enchants(unit=None):
        bot = start(monkeypatch, page)
        goes_on(bot, 10)
        assert bot.problem() is None, "that is how it should be"


def test_stops_at_one_that_it_cannot_read(monkeypatch):
    """It could be a new one, or something is on top of it."""
    monkeypatch.setitem(COLOURS, "Frozen", ((250, 220, 90), (255, 250, 200)))
    page = Enchants(comes=["Damage I", "Frozen", "Range I"])
    bot = start(monkeypatch, page)
    assert goes_on(bot) == "Can't read the enchant" and page.has == "Frozen" and page.rolls == 2


def test_the_souls_go_before_the_new_name_is_there(monkeypatch):
    """The game shows both by two different messages of the server. In between the old name is still there."""
    page = Enchants(has="Damage I", souls=9, comes=["Range I", "Shadow", "Damage I"])
    real, late = page.happens, []

    def happens(what):
        if what == "roll":                             # so late the name comes after the Souls
            page.souls -= 1
            page.coming.append((page.now + 0.5, "name"))
        else:
            page.souls += 1
            real("roll")
    page.happens = happens
    assert goes_on(start(monkeypatch, page), look=0.15) == "Got Shadow" and not late and "Shadow" not in page.lost


@pytest.mark.parametrize("seed", range(6))
def test_whatever_comes_nothing_good_is_lost(monkeypatch, seed):
    """Thousands of Souls, with the game's own odds, on a server that is slow now and then."""
    rng = np.random.default_rng(seed)
    want = [["Shadow"], list(RARE), ["Puppet's Nightmare", "Shadow"], ["Speed III"], ["Damage III", "Range III"], ["Boss Killer"]][seed]
    odds = np.array([enchant.CHANCES[name] for name in ALL])
    comes = [ALL[i] for i in rng.choice(len(ALL), 400, p=odds / odds.sum())]
    page = Enchants(comes=comes[:], souls=400, lag=[float(v) for v in rng.exponential(0.6, 400)], has="Damage II")
    bot = start(monkeypatch, page, want)
    state = goes_on(bot, 4000, look=float(rng.uniform(0.15, 0.7)))
    least = min(enchant.CHANCES[name] for name in want)
    keeps = [i for i, name in enumerate(comes) if name in want or enchant.CHANCES[name] < least]
    assert (state, page.rolls) == ((f"Got {comes[keeps[0]]}", keeps[0] + 1) if keeps else ("No Souls left", 400))


def test_says_now_and_then_how_far_it_is(monkeypatch):
    page = Enchants(souls=60)
    bot = start(monkeypatch, page)
    states = set()
    goes_on(bot, until=lambda: states.add(bot.state()) or page.rolls == 57)
    assert {"Enchanting", "Enchanting, 1 Soul", "Enchanting, 30 Souls"} <= states
    assert 1 <= sum("so far" in line for line in bot.said_all) <= 3 and len(bot.said_all) < 8


def test_start_counts_for_the_accounts_that_play(monkeypatch):
    r = runner.Runner({**config.DEFAULTS}, lambda *_: None)
    r.bots = {n: B.Bot(type("W", (), {"hwnd": n})(), r.cfg, lambda *_: None) for n in (1, 2)}
    r.chosen = {2}
    r.toggle()
    assert [bool(b.begins) for b in r.bots.values()] == [False, True]
    r.play(1, True)
    assert all(b.begins for b in r.bots.values())
    r.play(2, False)
    assert [bool(b.begins) for b in r.bots.values()] == [True, False]
    r.toggle()
    assert not any(b.begins for b in r.bots.values())
