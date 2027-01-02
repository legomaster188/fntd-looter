"""What the game looks like on a phone: pictures from a Galaxy A55, made 720 high, without anybody's name and chat."""
import dataclasses
import itertools
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import phone  # noqa: E402
import shapes  # noqa: E402
from looter import bot as B, camera, layout, picker, vision as V  # noqa: E402

PHONE = {path.stem: path for path in sorted((ROOT / "tests" / "phone").glob("*.jpg"))}
MATCHES = {"calm": ((1, 15), 240, 1.0), "card_1200": ((4, 15), 502, 0.8), "card_800": ((3, 15), 245, 0.8), "christmas": ((2, 15), 632, 1.0),
           "enemies": ((15, 15), 14735, 0.8), "green": ((1, 15), 48, 1.0), "no_money": ((0, 15), 300, 1.0), "red": ((0, 15), 0, 1.0),
           "start_christmas": ((0, 15), 600, 1.0), "start_game1": ((0, 15), 300, 1.0)}
T = V.Templates()


@pytest.fixture(autouse=True)
def on_a_phone(monkeypatch):
    monkeypatch.setattr(layout, "now", layout.PHONE)


def shown(name):
    return cv2.imread(str(PHONE[name]))


def near(at, x, y, off=6):
    return at is not None and abs(at[0] - x) <= off and abs(at[1] - y) <= off


def made_smaller(img):
    """What the app does with a picture of the whole screen."""
    h, w = img.shape[:2]
    return cv2.resize(img, (round(w * 720 / h), 720), interpolation=cv2.INTER_AREA)


def first_click(one, img, title):
    """Where a picker clicks once it has seen the page for a moment."""
    return [one.next(img, title, now) for now in (10.0, 11.0)][-1]


@pytest.mark.parametrize("name", MATCHES)
def test_reads_wave_money_health(name):
    img, (wave, money, health) = shown(name), MATCHES[name]
    assert B.classify(img, T)[0] == "match"
    assert V.WaveReader().read(img) == wave
    assert V.MoneyReader().read(img) == money
    assert V.health(img) == pytest.approx(health, abs=0.01)


@pytest.mark.parametrize("name", MATCHES)
def test_the_big_christmas_tree_behind_the_hotbar_is_no_button(name):
    """A Samsung took a match on Christmas Endless for finished because of it: between the top of the part where YES would be and the hotbar there
    were 36 rows of green, and YES is 40 high."""
    for left, right in (553, 743), (560, 720), (590, 780):
        img = shown(name)
        cv2.fillPoly(img, [np.array([(left, 600), (right, 600), (right - 20, 500), (left + 10, 500)], np.int32)], (48, 162, 64))
        assert V.yes_button(img) is None and B.classify(img, T)[0] == "match", (left, right)


def test_health_with_a_high_number_on_it():
    """It says how much is left in the middle of the bar. Where that is a little larger, the bar is in two parts."""
    for name, much in ("card_1200", 0.8), ("calm", 1.0):
        img = shown(name)
        img[156:186, 740:822] = 10
        assert V.health(img) == pytest.approx(much, abs=0.01)


@pytest.mark.parametrize("x", [500, 524, 551, 602])
def test_the_base_with_something_over_the_end_of_its_bar(x):
    """A video in a small window, for example. Every look at the match ended in a mistake then."""
    img = cv2.resize(phone.shot("full"), (1560, 720), interpolation=cv2.INTER_AREA)
    img[130:215, 200:x] = 22
    assert V.health(img) in (None, pytest.approx(1, abs=0.01))


def emptied(img):
    """That picture with nothing left in the base's bar: the black stays, and the number on it."""
    h, w = img.shape[:2]
    bar = img[int(0.2 * h):int(0.27 * h), int(0.3 * w):int(0.7 * w)]
    b, g, r = (bar[:, :, i].astype(int) for i in range(3))
    bar[(g > 40) & (g - np.maximum(b, r) > 25)] = 0
    return img


@pytest.mark.parametrize("name", ["calm", "card_1200", "enemies", "green"])
def test_an_empty_bar_is_a_base_with_nothing_left(name):
    """Not one that can't be seen: else a base that goes from full to nothing has never lost any health."""
    img = emptied(shown(name))
    assert V.health(img) == 0.0
    for h, top, low, inset in (720, 0.10, 0.25, 0), (720, 0.15, 0.25, 60), (720, 0.18, 0.28, 120):     # as high and wide as it is on other phones
        bar, w = img[int(0.2 * h):int(0.27 * h), 510:1051], img.shape[1]
        other = np.full_like(img, 90)
        bar = cv2.resize(bar, (round((w - 2 * inset) * 0.375 / 0.347 * bar.shape[1] / w), bar.shape[0]), interpolation=cv2.INTER_AREA)
        y, x = int(top * h), (w - bar.shape[1]) // 2
        other[y:y + bar.shape[0], x:x + bar.shape[1]] = bar
        assert V.health(other) == 0.0, (top, inset)


def test_other_black_things_are_no_empty_bar():
    img = emptied(shown("calm"))
    h, w = img.shape[:2]
    for box in (0, h, 0, w), (0, h // 3, 0, w), (int(0.19 * h), int(0.28 * h), 0, w):          # a black screen, or black bands with a text
        black = img.copy()
        number = black[int(0.215 * h):int(0.26 * h), int(0.46 * w):int(0.54 * w)].copy()
        black[box[0]:box[1], box[2]:box[3]] = 0
        black[int(0.215 * h):int(0.26 * h), int(0.46 * w):int(0.54 * w)] = number
        assert V.health(black) is None, box
    img[int(0.2 * h):int(0.27 * h), int(0.42 * w):int(0.58 * w)] = 0                           # the bar has a number on it
    assert V.health(img) is None


def test_the_speed_button():
    for name in MATCHES:
        what, at = B.classify(shown(name), T)[1]["speed"]
        assert what == ("1.5x" if name in ("enemies", "no_money") else "1x") and near(at.center, 107, 592)


def test_night_page():
    img = shown("choose")
    screen, hits = B.classify(img, T)
    page = picker.read(img, hits["choose_game"])
    assert screen == "choose"
    assert [box.colour for box in page.games] == ["green", "white"] and near(page.games[1].center, 810, 299)
    assert len(page.nights) == 5 and near(page.nights[0].center, 1082, 281)
    assert page.level == "Easy" and near(page.arrows[0], 1003, 500) and near(page.arrows[1], 1160, 500)
    assert page.vote is None                             # it isn't lit yet


def test_picks_the_night():
    img = shown("choose")
    title, easy = B.classify(img, T)[1]["choose_game"], {"game": 1, "night": 2, "level": "Easy"}
    assert near(first_click(picker.Picker(easy), img, title), 1082, 311)
    assert near(first_click(picker.Picker({**easy, "level": "Medium"}), img, title), 1160, 500)
    assert near(first_click(picker.Picker({**easy, "game": 2}), img, title), 810, 299)


def test_votes_for_it():
    img = shown("choose_vote")
    hits = B.classify(img, T)[1]
    assert near(picker.read(img, hits["choose_game"]).vote, 1082, 547)
    one = picker.Picker({"game": 1, "night": 1, "level": "Nightmare"})
    one.level = "Nightmare"                              # black, so only its last click tells
    assert near(first_click(one, img, hits["choose_game"]), 1082, 547)


@pytest.mark.parametrize("name", ["choose", "choose_vote"])
def test_no_tap_on_what_is_picked_already(monkeypatch, name):
    """That would undo it. Whichever night you want, and whatever is picked on the page when it comes."""
    img, (h, w) = shown(name), shown(name).shape[:2]
    title = B.classify(img, T)[1]["choose_game"]
    page = picker.read(img, title)
    window = SimpleNamespace(frame=img, _picks=lambda: page)
    for box in page.games + page.nights:
        x, y = box.center
        assert B.Bot._is_picked(window, [x / w, y / h]) == (box.colour == "green"), box
    monkeypatch.setattr(picker, "read", lambda *_: page)
    for game, night, level in itertools.product((1, 2), range(1, 6), picker.LEVELS):
        one, taps = picker.Picker({"game": game, "night": night, "level": level}), []
        for now in np.arange(10, 30, 0.4):
            at = one.next(img, title, now)
            if at:
                taps.append(at)
                one.clicked(now)
        assert taps and not [box for box in page.games + page.nights for at in taps if box.colour == "green" and box.has(*at)], (one.want, taps)


def behind(img, *nights):
    """The page with something in front of these nights."""
    for n in nights:
        middle = round(280.5 + 30.5 * (n - 1))
        img[middle - 15:middle + 15, 984:1181] = 90
    return img


@pytest.mark.parametrize("nights", [(1,), (1, 2), (2, 3), (1, 2, 4), (3, 4)], ids=str)
@pytest.mark.parametrize("want", [1, 2, 3, 5])
def test_some_nights_are_covered(nights, want):
    """By a message, or the bubble of a chat. The first row that can be seen isn't Night 1 then."""
    img = shown("choose")
    title = B.classify(img, T)[1]["choose_game"]
    one = picker.Picker({"game": 1, "night": want, "level": "Easy"})
    assert near(first_click(one, behind(img, *nights), title), 1082, 280.5 + 30.5 * (want - 1))


def test_a_covered_night_that_is_picked_already():
    """No other one is green, and VOTE is lit. A tap on it would undo that."""
    img = shown("choose_vote")
    title = B.classify(img, T)[1]["choose_game"]
    one = picker.Picker({"game": 1, "night": 1, "level": "Nightmare"})
    one.level = "Nightmare"
    assert near(first_click(one, behind(img, 1), title), 1082, 547)


@pytest.mark.parametrize("name", ["votes_christmas", "votes_game1"])
def test_votes_page(name):
    img = shown(name)
    assert B.classify(img, T)[0] == "votes"
    assert picker.chosen(img) == {"game": 1, "night": 1, "level": None}
    assert picker.is_christmas(img) == (name == "votes_christmas")


@pytest.mark.parametrize("name, price", [("card_1200", 1200), ("card_800", 800)])
def test_card(name, price):
    img = shown(name)
    card = V.unit_card(img)
    assert card.price == price and card.exact and not card.most and card.aside
    x, y, w, h = card.upgrade
    assert near(card.sell, 361, 535) and near((x + w / 2, y + h / 2), 139, 535)
    assert near(V.card_close(img, card).center, 389, 270)


def test_the_highest_level():
    img = shown("card_1200")
    img[515:548, 96:182] = 12                            # so large MAX would be there, in the middle
    cv2.putText(img, "MAX", (107, 546), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (16, 250, 16), 3)
    card = V.unit_card(img)
    assert card.most and not card.price


@pytest.mark.parametrize("fat", [False, True], ids=["as on this phone", "fat"])
@pytest.mark.parametrize("price", ["$ 75", "$ 300", "$ 2200", "$ 10000", "$ 42500"])
def test_no_price_is_taken_for_the_highest_level(price, fat):
    """All units would stay as they are, and get tapped again and again. In a window on a PC that was so for prices in one line. The letters on
    this phone are thin. If they are fatter on another one, some of them are one, and the price seems to have fewer digits."""
    for name in "card_800", "card_1200":
        for lines in [price], price.split():
            card = V.unit_card(phone.priced(shown(name), lines, wide=1.0 if fat else 0.78))
            assert not card.most and (card.price < 10 ** (len(price) - 2) if fat else card.price == 10 ** (len(price) - 3)), (name, lines, card)


def test_sees_that_a_card_says_another_price():
    """That tells of a level when as much money came in meanwhile. In 91 pairs of real pictures of this phone it was right 89 times, and the other
    two times it only saw no change."""
    cheap, dear = shown("card_800"), shown("card_1200")
    before = V.unit_card(cheap)
    assert V.says_else(before, dear) and V.says_else(before, phone.priced(cheap.copy(), ["MAX"])) and V.says_else(V.unit_card(dear), cheap)
    dark = (cheap * 0.6).astype(np.uint8)
    assert not V.says_else(before, cheap) and not V.says_else(before, dark) and not V.says_else(before, shown("calm")), "it only got darker, or closed"


# phones: how large the screen is, how many pixels of it are one point, and how much Roblox keeps free on both sides
SCREENS = {"A55": ((2340, 1080), 2.81, 88), "20 to 9": ((2400, 1080), 2.63, 118), "HD": ((1600, 720), 2.0, 60), "16 to 9": ((1920, 1080), 3.0, 0),
         "tablet": ((2560, 1600), 2.0, 0)}


def opened(lines, size="A55", lower=0):
    """The screen of that phone with the open card of a unit on which these lines stand. lower: see phone.says."""
    (w, h), point, side = SCREENS[size]
    img, room = np.full((h, w, 3), 90, np.uint8), h - 58 * point
    card, (x, _), _ = shapes.side_card(w - 2 * side, round(1.106 * room), "$ 1200", left=True)
    phone.says(card, lines, lower)
    y = round(h - 0.8 * room)
    img[y:y + card.shape[0], side + x:side + x + card.shape[1]] = card
    return made_smaller(img)


def only_boosts(img):
    return V.only_boosts(img, V.unit_card(img))


@pytest.mark.parametrize("name", ["card_1200", "card_800", "A55", "20 to 9", "HD"])
def test_reads_on_an_open_card_that_a_unit_hits_somebody(name):
    assert only_boosts(opened(phone.HITS, name) if name in SCREENS else shown(name)) is False


@pytest.mark.parametrize("size", SCREENS)
@pytest.mark.parametrize("stat", V.STATS)
def test_reads_on_an_open_card_that_a_unit_only_makes_others_stronger(stat, size):
    """There is no picture of one on a phone. Its longest lines have no room there, so they go on in the next one."""
    for much in "+16.5% -> +22.2%", "+12%":
        assert only_boosts(opened([line.replace("DAMAGE", stat).replace("+16.5% -> +22.2%", much) for line in phone.BOOSTS], size)) is True, much


@pytest.mark.parametrize("lower", [0.5, 0.8])
def test_reads_what_a_unit_does_on_a_screen_with_few_pixels(lower):
    """Small letters can be lower than they are wide for: on a PC by up to 0.8 pixels. Those on such a phone are not much larger."""
    for damage, cooldown in ("10 -> 12.5", "0.5 -> 0.5"), ("151 -> 205.5", "0.15 -> 0.15"), ("15 -> 25", "6 -> 5"):
        lines = f"DAMAGE: {damage}", "RANGE: 20 -> 22", f"COOLDOWN: {cooldown}", "TYPE: SINGLE"
        assert only_boosts(opened(lines, "HD", lower)) is False, lines
    for stat in V.STATS:
        assert only_boosts(opened([line.replace("DAMAGE", stat) for line in phone.BOOSTS], "HD", lower)) is True, stat


@pytest.mark.parametrize("near", [0.85, 1, 1.4])
@pytest.mark.parametrize("name", ["booster", "hits"])
def test_reads_what_a_unit_does_on_a_card_above_it(name, near):
    """Where the cards are can be set in the game. These two are from a PC, with letters a lot smaller than those at the side of a phone."""
    img, card = np.full((720, 1561, 3), 70, np.uint8), cv2.imread(str(ROOT / "tests" / "open_cards" / f"{name}.png"))
    card = cv2.resize(card, None, fx=near, fy=near, interpolation=cv2.INTER_AREA if near < 1 else cv2.INTER_CUBIC)
    img[200:200 + card.shape[0], 600:600 + card.shape[1]] = card
    assert not V.unit_card(img).aside and only_boosts(img) is (name == "booster")


@pytest.mark.parametrize("word", ["BURST", "BONUS", "BLAST", "TOTAL"])
def test_another_word_than_boost_is_not_taken_for_it(word):
    for much in "+16.5% -> +22.2%", "+12%":
        assert only_boosts(opened([f"DAMAGE {word}: {much}", *phone.BOOSTS[1:3], "TYPE: SUPPORT"])) is None, much


@pytest.mark.parametrize("gone", range(4))
def test_cannot_tell_what_a_unit_does_when_a_line_is_not_there(gone):
    """They can come up late, and something can be in front of them."""
    less = lambda lines: ["" if n == gone else line for n, line in enumerate(lines)]
    assert only_boosts(opened(less(phone.HITS))) is None
    assert only_boosts(opened(less(phone.BOOSTS))) is (True if gone else None)
    img = opened(phone.HITS)
    y = 329 + 40 * gone
    img[y:y + 40, 150:210] = 20, 20, 230
    assert V.unit_card(img) and only_boosts(img) is None


def test_reading_a_card_holds_nothing_up(monkeypatch):
    """It took half a second on a PC, and a phone is two to four times slower. All of the macro stands still until then."""
    many, real = [], cv2.matchTemplate
    monkeypatch.setattr(cv2, "matchTemplate", lambda *what: (many.append(1), real(*what))[1])
    for img in shown("card_1200"), shown("card_800"), opened(phone.BOOSTS):
        many.clear()
        assert only_boosts(img) is not None and len(many) < 250, len(many)


def test_no_card_where_there_is_none():
    for name in PHONE:
        if "card" not in name:
            assert V.unit_card(shown(name)) is None, name


def test_confirm_only_with_a_unit_in_hand():
    for name in PHONE:
        found = V.confirm_button(shown(name))
        assert near(found.center, 299, 645) if name in ("green", "red") else found is None


def test_confirm_on_other_phones():
    """It is as high as the hotbar everywhere, so it is as large in a wider or a narrower picture."""
    img = shown("green")
    for wide in 1280, 1600, 1680:
        phone = cv2.resize(img, (wide, 720)) if wide > img.shape[1] else img[:, :wide]
        assert V.confirm_button(phone)


def test_confirm_in_front_of_the_ring():
    """Around a unit that can stand there the game draws a ring as wide as it reaches, as green as the frame of the button. It can go on behind that."""
    for name in "green", "calm":
        img = shown(name)
        for one, other in (((300, 500), (420, 719)), ((0, 640), (700, 640)), ((180, 500), (120, 719)), ((440, 400), (440, 719))):
            ringed = cv2.line(img.copy(), one, other, (0, 250, 0), 22)
            if name == "green":
                ringed[592:698, 164:435] = img[592:698, 164:435]
            found = V.confirm_button(ringed)
            assert near(found and found.center, 299, 645) if name == "green" else found is None, (name, one, other)


def test_the_whole_screen():
    """2340 x 1080 pixels, as the phone has them."""
    img = made_smaller(shown("full"))
    assert B.classify(img, T)[0] == "match"
    assert V.WaveReader().read(img) == (1, 15) and V.MoneyReader().read(img) == 144 and V.health(img) > 0.99
    assert V.PriceReader().read(img) == {"1": 5000, "2": 600, "3": 500, "4": 7500, "5": 1000}


def test_slots():
    for name in "full", "calm", "enemies", "card_800":
        places = V.PriceReader().places(made_smaller(shown(name)))
        for slot, x in zip("12345", (611, 695, 780, 865, 949)):
            assert near(places[slot], x, 653, 8)


def test_tells_by_the_picture_on_its_card_who_only_makes_others_stronger():
    """The one for $1,000 is an Endo, and looks like one to 0.96: its card is cut out in the same place as on a PC. Two pixels beside that it's 0.7."""
    prices = V.PriceReader()
    for name in "full", *MATCHES:
        assert prices.boosters(made_smaller(shown(name))) == {"1": False, "2": False, "3": False, "4": False, "5": True}, name
    low, row = prices.cards(made_smaller(shown("full")))
    assert prices._alike(prices._plain(prices.picture(low, row["5"])), prices.known, 0.9)


def test_a_card_under_your_finger_is_not_taken_for_another_unit():
    """It gets a little larger, and the lower edge of its price is cut off. While it can't tell because of that, it learns nothing, either."""
    calm, right = made_smaller(shown("full")), {"1": False, "2": False, "3": False, "4": False, "5": True}
    for slot in right:
        img, prices, x = calm.copy(), V.PriceReader(), round(484 + 84.5 * int(slot))
        img[606:706, x:x + 84] = cv2.resize(calm[606:712, x:x + 84], None, fx=1.05, fy=1.05, interpolation=cv2.INTER_CUBIC)[:100, 2:86]
        got = prices.boosters(img)
        assert got in (right, {**right, slot: None}) and prices.learn(img, slot) == (got[slot] is not None), (slot, got)


def with_hotbar(bar, size, lines, beside):
    """That hotbar of a PC on a phone with so many lines, as the app gets to see it. size: how large it is there, compared with an A55's. beside: by
    which part of a pixel it is moved."""
    img, more = np.full((lines // 4, lines * 13 // 6, 3), 90, np.uint8), lines / 720           # the lowest quarter of the screen
    much, (h, w) = size * 0.928 * more, bar.shape[:2]
    where = np.float32([[much, 0, (img.shape[1] - much * w) / 2 + beside * more], [0, much, len(img) - much * h - (2 - beside) * more]])
    cv2.warpAffine(bar, where, img.shape[1::-1], img, cv2.INTER_CUBIC, cv2.BORDER_TRANSPARENT)
    return np.vstack([np.full((540, 1560, 3), 90, np.uint8), cv2.resize(img, (1560, 180), interpolation=cv2.INTER_AREA)])


def test_knows_them_on_other_phones():
    """By the real cards of a PC, with other words on them, and some with sparks. A Toy Bonnie and a Nutcracker Chica cost what two of them do."""
    prices = V.PriceReader()
    for i, path in enumerate(sorted((ROOT / "tests" / "frames").glob("match_*.png"))):
        img = cv2.imread(str(path))
        if len(img) != 720:                              # a small window
            continue
        who = {slot: cost == 1000 for slot, cost in prices.read(img).items()}
        for x, other in ((457, "toy_bonnie"), (640, "nutcracker_chica")) if path.stem == "match_5f0708" else ():
            img[607:705, x - 42:x + 42] = cv2.imread(str(ROOT / "tests" / "cards" / f"{other}.png"))
        for j, size in enumerate((0.8, 0.9, 1.0, 1.1, 1.2)):
            lines, beside = (1080, 1440)[(i + j) % 2], (i + 2 * j) % 5 / 5
            assert prices.boosters(with_hotbar(img[590:, 390:890], size, lines, beside)) == who, (path.stem, size, lines, beside)


def test_end_screen_lost():
    img = shown("end_lost")
    screen, hits = B.classify(img, T)
    assert screen == "end" and hits["you_lost"] and not hits.get("strange")
    assert near(hits["yes"].center, 672, 614, 8)
    assert V.yes_state(img) == "waiting"


def test_end_screen_without_a_button():
    """On a PC it presses where YES always is. On a phone nobody knows yet whether that is so, and a tap could buy something."""
    img = shown("end_lost")
    img[570:660] = 6
    screen, hits = B.classify(img, T)
    assert screen == "end" and hits.get("strange") and "yes" not in hits


def test_enemies():
    assert len(V.enemies(shown("enemies"))) >= 4
    assert len(V.enemies(shown("christmas"))) >= 2
    for name in "calm", "green", "red", "no_money":
        assert V.enemies(shown(name)) == []


def test_looks_for_enemies_only_where_something_is_green(monkeypatch):
    """It does that at every look, and most of the picture isn't green. With a green dot in two corners it has to go through all of it, and
    finds the same. And so it does each of them when their bar is all there is."""
    dots, less, parts = [], [], cv2.connectedComponentsWithStats
    monkeypatch.setattr(cv2, "connectedComponentsWithStats", lambda green, **more: dots.append(green.size) or parts(green, **more))
    for name in PHONE:
        img = shown(name)
        (h, w), found, few = img.shape[:2], V.enemies(img), sum(dots)
        for x, y, wide in found:
            bar, half, alone = y * h - V.FEET * wide * w, 0.6 * wide * w, np.full_like(img, 60)
            there = slice(round(bar - 0.25 * half), round(bar + 0.25 * half)), slice(round(x * w - half), round(x * w + half))
            alone[there] = img[there]
            assert (x, y, wide) in V.enemies(alone), (name, x, y)
        dots.clear()
        img[int(0.1 * h), 0] = img[int(0.9 * h) - 1, -1] = 0, 255, 0
        assert V.enemies(img) == found, name
        less.append(few / dots[0])
        dots.clear()
    assert np.mean(less) < 0.5, dict(zip(PHONE, less))


def test_the_drawn_path():
    right, ahead, sure = V.drawn_path(shown("calm"))
    assert sure.sum() > 20


def test_no_box_of_robloxs_in_any_picture():
    for name in PHONE:
        img = made_smaller(shown(name))
        assert B.classify(img, T)[0] != "question"
        assert not V.phone_box(img) or name == "end_lost"      # there is a panel in the colour of one of them


@pytest.mark.parametrize("colour", [colour for colour, _, _ in V.BOXES])
@pytest.mark.parametrize("wide", [400, 640])
def test_a_box_of_robloxs(colour, wide):
    """So many of its pixels are as large as `density` / 160 of the phone's, and the picture is made smaller after that."""
    for name in "calm", "enemies", "choose":
        img, s = shown(name), 450 / 160 * 720 / 1080
        h, w = img.shape[:2]
        x, y = round(wide * s / 2), round(125 * s)
        cv2.rectangle(img, (w // 2 - x, h // 2 - y), (w // 2 + x, h // 2 + y), colour, -1)
        cv2.putText(img, "Do you want to buy this?", (w // 2 - 200, h // 2 - 60), cv2.FONT_HERSHEY_SIMPLEX, 1, (240, 240, 240), 2)
        assert V.phone_box(img)
        assert B.classify(img, T) == ("question", {})


SIZES = 0.9, 1.2, 1.674, 1.75, 1.834, 1.875, 2.0, 2.25      # pixels for each of Roblox's points in a picture 720 high: two tablets, then phones


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("number", [277, 279, 288, 264, 273, 276, 524, 1025, V.LOW_MEMORY])
def test_a_lost_connection(size, number):
    """That box has the same size on a phone, counted in Roblox's points. Only its letters are 3 % narrower than on a PC."""
    box = shapes.error(np.zeros((250, 400, 3), np.uint8), number)
    text = cv2.resize(box[60:190, 25:375], None, fx=0.97, fy=1, interpolation=cv2.INTER_AREA)
    box[60:190, 25:375] = np.median(box[60:90, 30:370].reshape(-1, 3), axis=0)
    box[60:190, 200 - text.shape[1] // 2:][:, :text.shape[1]] = text
    for name in "calm", "enemies", "choose", "end_lost":
        img = (made_smaller(shown(name)) * 0.5).astype(np.uint8)
        shapes._put(img, shapes._bigger(box, size), 0.5, 0.54)
        screen, hits = B.classify(img, T)
        assert screen == "error" and hits["number"] == number, (name, screen, hits)
        side = -1 if number == V.LOW_MEMORY else 1             # Keep Playing is the one that isn't white
        assert near(hits["button"].center, img.shape[1] / 2 + side * 93 * size, 0.54 * 720 + 87 * size, 6 * size), name


@pytest.mark.parametrize("size", SIZES)
def test_robloxs_pop_up(size):
    """It has a picture in the middle, so hardly anything there is plain. Behind it are the money and YES, so the macro did nothing any more."""
    for name in "calm", "enemies", "choose", "end_lost":
        img, x, _ = phone.event(made_smaller(shown(name)), size)
        assert near(B.classify(img, T)[1]["popup"].center, *x, 7 * size), name


@pytest.mark.parametrize("size", SIZES)
def test_never_taps_what_buys_something(size):
    for name in "calm", "choose", "end_lost":
        for old in True, False:
            for last in None, "Gems (277)", "(Gems: 199)", "(Gems: 277 Robux)":
                assert B.classify(shapes.purchase(made_smaller(shown(name)), size, old, last), T) == ("question", {}), (name, old, last)


@pytest.mark.parametrize("name, says", [("match_night_15x", "match"), ("loading_grey", "loading")])
def test_what_only_looks_like_a_box_of_robloxs(name, says):
    """The dark floor of Game 1, Night 1, and the page on which Roblox loads the game. With this app's own bar at the right edge, too."""
    img = cv2.imread(str(ROOT / "tests" / "screens" / f"{name}.jpg"))
    assert B.classify(img, T)[0] == says
    img[40:560, -90:] = 20
    assert B.classify(img, T)[0] == says


@pytest.mark.parametrize("name", ["choose", "end_lost", "calm"])
@pytest.mark.parametrize("behind", [1.0, 0.5, 0.25])
def test_a_question_with_the_game_dark_behind_it(name, behind):
    """That has to be told from the page on which Roblox loads the game."""
    assert B.classify(shapes.dialog(made_smaller(shown(name)), 480, 280, 1.875, False, behind), T) == ("question", {})


@pytest.mark.parametrize("wide, size", [(1280, 2.0), (1561, 1.875), (1600, 1.75), (1680, 1.75)])
@pytest.mark.parametrize("around, panel", [((15, 13, 12), (36, 31, 30)), ((49, 41, 39), (43, 37, 35)), ((12, 9, 8), (31, 26, 25))])
def test_the_page_on_which_roblox_loads_the_game_asks_nothing(wide, size, around, panel):
    """There is a plain panel in its middle, with the game's picture and name on it, and an X at the top left. size: pixels for a point."""
    img, (x, y) = np.full((720, wide, 3), around, np.uint8), (wide // 2, 360)
    side, half, icon = round(0.3 * (wide - 88 * size)), round(80 * size), round(75 * size)
    cv2.rectangle(img, (x - side, y - half), (x + side, y + half), panel, -1)
    cv2.rectangle(img, (x - icon, y - half - icon), (x + icon, y - half + icon), (190, 120, 60), -1)
    cv2.putText(img, "Game", (x - round(24 * size), y + round(24 * size)), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * size, (240, 240, 240), 2)
    cv2.putText(img, "X", (round(48 * size), round(52 * size)), cv2.FONT_HERSHEY_SIMPLEX, size, (255, 255, 255), 4)
    img[80:300, -140:-10], img[130:200, -120:-30] = 29, 69                      # this app's own bar
    cv2.putText(img, "STOP", (wide - 110, 175), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 3)
    assert B.classify(img, T) == ("loading", {})


@pytest.mark.parametrize("wide, strip", [(1561, 59), (1600, 91), (1603, 107), (1606, 115), (1616, 115)])
def test_play_again_beside_a_wide_strip(wide, strip):
    """An A55, a Pixel 7 and the three of Pixel 9. The game stays clear of the camera, on both sides, so its buttons are narrower there. In a game
    in another language only the outline of YES tells what that is."""
    img = shown("end_lost")
    for x0, y0, x1, y1 in ((578, 185, 982, 240), (676, 518, 882, 550), (600, 602, 745, 626), (822, 602, 954, 624)):
        img[y0:y1, x0:x1] = img[y0:y1, x0:x1][::-1, ::-1].copy()
    img = cv2.resize(img[:, 59:-59], (wide - 2 * strip, 720), interpolation=cv2.INTER_AREA)
    img = cv2.copyMakeBorder(img, 0, 0, strip, strip, cv2.BORDER_REPLICATE)
    screen, hits = B.classify(img, T)
    assert screen == "end" and hits["you_lost"] and near(hits["yes"].center, strip + (672 - 59) * (wide - 2 * strip) / 1443, 614, 8)


def test_unit_in_hand():
    before, green, red = shown("calm"), shown("green"), shown("red")
    x, y = round(0.695 * green.shape[1]), round(0.36 * 720)
    without = green.copy()
    without[180:300, 1040:1130] = (118, 118, 110)
    assert V.in_hand(without, green, x, y, V.ui_scale(green))[0] == "green"
    assert before.shape == green.shape and red is not None


def test_a_unit_is_tapped_at_its_head_and_beside_that():
    """Where that was while it was in hand. Your finger was at its feet, and it stands there after Confirm. Beside it is counted from there: its
    body can be a little further to one side."""
    green, (x, y) = shown("green"), (1085, 288)
    (h, w), without = green.shape[:2], green.copy()
    without[180:300, 1040:1130] = (118, 118, 110)
    _, body = V.in_hand(without, green, x, y, V.ui_scale(green))
    assert body.min(axis=0).tolist() == pytest.approx([215, 1061], abs=3) and body.max(axis=0).tolist() == pytest.approx([288, 1107], abs=3)
    stud = float(camera.Eye(25.0).stud(y / h)) * h
    head, left, right = ((x + a * w, y + b * h) for a, b in B._aims(body, x, y, w, h, stud))
    assert near(head, 1091, 226) and near(left, head[0] - 3 * stud, head[1], 1) and near(right, x + 3 * stud, head[1], 1), (head, left, right)


def test_reads_the_money_where_the_dollar_sign_is_narrow():
    """On a phone with 1480 x 720 points it is 8 points wide, and from one letter to the next it's 11. By the $ alone the digit behind the comma
    seemed to stand a place further on, so a tester's app could read no amount from $1,000 on."""
    at = np.s_[222:252, 694:790]
    img = np.full((720, 1480, 3), 60, np.uint8)
    img[at] = cv2.imread(str(ROOT / "tests" / "prices" / "money_1480.png"))
    money = V.MoneyReader()
    assert money.read(img) == 1350
    for x0, x1 in (14, 24), (27, 35), (47, 57), (58, 68), (69, 79):        # the $ and each digit in turn. Without it that is no other number
        less = img.copy()
        less[at][:, x0:x1] = 0
        assert money.read(less) is None, (x0, x1)


def test_more_money_is_not_the_limit():
    assert not V.no_more(shown("calm"), shown("no_money"))


def test_a_tap_never_goes_on_a_button():
    """Places for units, and those to look at, are clear of Roblox's buttons, this app's bar and the game's own."""
    for x, y in B._grid(0.5, 0.5):
        assert not layout.inside(x, y, layout.PHONE.hud)
    for x, y in ((0.04, 0.09), (0.93, 0.05), (0.93, 0.4), (0.89, 0.85), (0.8, 0.86), (0.07, 0.83), (0.5, 0.2)):
        assert layout.inside(x, y, layout.PHONE.hud)


@pytest.mark.parametrize("w, h, strip", [(1594, 720, 82), (1561, 720, 59), (1600, 720, 0), (1680, 720, 90), (1280, 720, 0), (1080, 720, 0), (960, 720, 0)])
def test_no_unit_goes_under_the_button_of_the_unit_manager(monkeypatch, w, h, strip):
    """It is as far to the right as the camera of the phone lets it be, and a bit below the middle. Measured on a picture of a tester's, the first of these."""
    monkeypatch.setattr(layout, "now", layout.PHONE)
    layout.fit(np.zeros((h, w, 3), np.uint8))
    wide = w - 2 * strip
    x, y, half = strip + 0.9375 * wide, 411 if strip else 395, 0.033 * wide
    for right, down in itertools.product(np.linspace(-half, half, 9), repeat=2):
        at = float((x + right) / w), float((y + down) / h)
        assert not B._free([at]) and not B._in_reach(B.Unit(*at, "1")), at


def test_the_pc_is_as_it_was():
    assert not layout.PC.touch and layout.PC.hud == ((0.895, 0.41, 1, 0.72),) and layout.PC.rest == 3
    assert layout.PC.play == (0.07, 0.19, 0.93, 0.805) and layout.PC.chat_of(1920, 1080) == (500, 350)
    assert [layout.PC.looks_in(s) for s in (0.1, 0.5, 0.6, 0.8, 1.0)] == [1, 5, 6, 8, 10]
    assert layout.PC.front == ((0, 0, 1, 0.08), (0.29, 0, 0.71, 0.21), (0.42, 0.2, 0.58, 0.26), (0.29, 0.79, 0.71, 1), (0, 0.73, 0.07, 1),
                               (0.85, 0.9, 1, 1), (0.45, 0.33, 0.55, 0.72))
    assert layout.PC.hides == ((0.29, 0, 0.71, 0.22), (0.4, 0, 0.6, 0.27))


def test_a_pc_reads_the_tilt_with_opencvs_own_way(monkeypatch):
    """What stands in for that on a phone isn't used there, although it finds the same."""
    monkeypatch.setattr(layout, "now", layout.PC)
    monkeypatch.setattr(camera, "_edges", None)
    img = cv2.imread(str(ROOT / "tests" / "screens" / "match_night_1x.jpg"))
    down = camera.tilt(camera.upright(img))
    monkeypatch.undo()
    monkeypatch.setattr(layout, "now", dataclasses.replace(layout.PC, touch=True))
    monkeypatch.setattr(cv2, "createLineSegmentDetector", None)
    assert camera.tilt(camera.upright(img)) == pytest.approx(down, abs=1)
