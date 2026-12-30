"""The page with the nights on phones whose letters are smaller than those of the A55, and the one of Endless."""
import itertools
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import night_page  # noqa: E402
import phone  # noqa: E402
import shapes  # noqa: E402
from looter import bot as B, layout, vision as V  # noqa: E402
from practice import at  # noqa: E402

T = V.Templates()


@pytest.fixture(autouse=True)
def on_a_phone(monkeypatch):
    monkeypatch.setattr(layout, "now", layout.PHONE)


@pytest.mark.parametrize("name", ["choose", "choose_vote"])
@pytest.mark.parametrize("size", [0.93, 0.945, 0.956, 1.0, 1.045])
def test_the_page_for_nights_with_smaller_letters(name, size):
    """Texts are as large as whole points of the screen let them be. With a larger Display size the title is up to 7 % smaller for its page."""
    img = cv2.imread(str(ROOT / "tests" / "phone" / f"{name}.jpg"))
    title = cv2.resize(img[196:232, 636:918], None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_CUBIC)
    img[190:236, 548:985] = 8
    x, y = 777 - title.shape[1] // 2, 214 - title.shape[0] // 2
    img[y:y + title.shape[0], x:x + title.shape[1]] = title
    screen, hits = B.classify(img, T)
    assert screen == "choose" and "choose_game" in hits and "games" not in hits, hits


@pytest.mark.parametrize("wide", [1152, 1280, 1560, 1600])
def test_the_page_of_endless_is_another_one(wide):
    """There the title is smaller than that, compared with the boxes of the games."""
    page = night_page.Endless((1280, 720), look="the real one")
    page.game = None
    part = page.image()[60:660, 160:1120]
    size = min(1.0, 0.97 * wide / 1280)
    part = cv2.resize(part, None, fx=size, fy=size, interpolation=cv2.INTER_AREA)
    img = np.zeros((720, wide, 3), np.uint8)
    x, y = (wide - part.shape[1]) // 2, 400 - part.shape[0] // 2
    img[y:y + part.shape[0], x:x + part.shape[1]] = part
    screen, hits = B.classify(img, T)
    assert screen == "choose" and len(hits.get("games", ())) == 2 and "choose_game" not in hits, hits


def full():
    """The only picture of the A55 in all of its own pixels, and as the app makes it smaller."""
    img = cv2.imread(str(ROOT / "tests" / "phone" / "full.jpg"))
    return img, cv2.resize(img, (1560, 720), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("price", [12500, 15000, 20000, 25000])
@pytest.mark.parametrize("size", [0.106, 0.111])
def test_a_price_of_five_digits(price, size):
    """Its letters are smaller than those of a shorter one, and again by whole points: each is only 0.106 to 0.111 of the box on some phones."""
    img, prices = full()[1], V.PriceReader()
    assert prices.read(img)["1"] == 5000
    low, row = prices.cards(img)
    x, y, w, h = row["1"]
    inside = low[y + 3:y + h - 3, x + 4:x + w - 4]
    inside[:] = (22, 12, 8)
    light = phone._line(f"${price}", size * w)[:inside.shape[0], :, None]
    left, top = (inside.shape[1] - light.shape[1]) // 2, (inside.shape[0] - light.shape[0]) // 2 + 1
    part = inside[top:top + light.shape[0], left:left + light.shape[1]]
    part[:] = part * (1 - light[:part.shape[0]]) + light[:part.shape[0]] * (20, 220, 15)
    assert prices.read(img)["1"] == price


def test_confirm_on_a_tablet():
    """In a game that is 16 to 10 it is a little less than twice as wide as high."""
    button = cv2.imread(str(ROOT / "tests" / "phone" / "green.jpg"))[592:698, 164:435]
    img = np.full((720, 1152, 3), 60, np.uint8)
    img[579:695, 84:301] = cv2.resize(button, (217, 116), interpolation=cv2.INTER_AREA)
    found = V.confirm_button(img)
    assert found and abs(found.center[0] - 192) < 6 and abs(found.center[1] - 637) < 6


@pytest.mark.parametrize("wide, size", [(838, (158, 115)), (838, (158, 62)), (746, (140, 119)), (746, (140, 55)), (1963, (353, 100))])
def test_confirm_on_a_folding_phone(wide, size):
    """Inside it is nearly as high as wide. Nobody has seen the button there: it can be as high as on other phones and less wide, or keep its
    shape and be small. The screen on the outside is so long that it can be four times as wide as high."""
    button = cv2.imread(str(ROOT / "tests" / "phone" / "green.jpg"))[592:698, 164:435]
    img = np.full((720, wide, 3), 60, np.uint8)
    x, y = wide // 6 + 6 * (wide > 1000), 639
    left, top = x - size[0] // 2, y - size[1] // 2
    img[top:top + size[1], left:left + size[0]] = cv2.resize(button, size, interpolation=cv2.INTER_AREA)
    found = V.confirm_button(img)
    assert found and abs(found.center[0] - x) < 6 and abs(found.center[1] - y) < 6


def test_nothing_on_an_open_card_is_taken_for_confirm():
    """The button to upgrade a unit is black in a green frame as well, on a phone whose speed button is beside it and not on its corner, too."""
    for name in "card_800", "card_1200":
        img = cv2.imread(str(ROOT / "tests" / "phone" / f"{name}.jpg"))
        assert V.confirm_button(img) is None
        x, y, w, h = V.unit_card(img).upgrade
        for wide in 1.0, 1.25, 1.6:                 # the frame closed, and the button wider
            free = img.copy()
            cv2.rectangle(free, (x + 2, y + 2), (x + round(w * wide) - 3, y + h - 3), (20, 250, 16), 5)
            free[y + 5:y + h - 5, x + 5:x + round(w * wide) - 5] = 8
            assert V.confirm_button(free) is None, (name, wide)


@pytest.mark.parametrize("size", [(19, 19), (10, 10), (14, 21), (0, 0)])
def test_closes_a_card_whose_x_is_smaller(size):
    """Inside a folding phone a card is half as wide, and nobody has seen its X there. As long as a card was open and that not found, the macro
    waited for you."""
    for name in "card_800", "card_1200":
        img = cv2.imread(str(ROOT / "tests" / "phone" / f"{name}.jpg"))
        cross = img[261:280, 380:399].copy()
        img[259:282, 378:401] = 20, 8, 9
        if any(size):
            x, y = 389 - size[0] // 2, 270 - size[1] // 2
            img[y:y + size[1], x:x + size[0]] = cv2.resize(cross, size, interpolation=cv2.INTER_AREA)
        found = V.card_close(img, V.unit_card(img))
        assert found and abs(found.center[0] - 389) < 4 and abs(found.center[1] - 270) < 4, (name, found)


@pytest.mark.parametrize("size", [28, 29, 30])
def test_money_in_smaller_letters(size):
    """On an A55 its $ is just as high as it has to be. At some display sizes all the letters are a pixel lower."""
    money, read = full()[0][288:334, 1100:1240], []
    for dx in (0, 0.33, 0.67):
        for dy in (0, 0.33, 0.67):
            much = size / 31
            way = np.float32([[much, 0, 292.5 - 70 * much + dx], [0, much, 72 - 23 * much + dy]])
            big = cv2.warpAffine(money, way, (585, 144), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            img = np.full((720, 1560, 3), 70, np.uint8)
            img[159:255, 585:975] = cv2.resize(big, (390, 96), interpolation=cv2.INTER_AREA)
            read.append(V.MoneyReader().read(img))
    assert read.count(144) >= 8 and set(read) <= {144, None}, read


@pytest.mark.parametrize("longer", [1.0, 1.15, 1.22, 1.34, 1.44])
def test_a_card_on_a_long_screen_is_at_the_side_as_well(longer):
    """On the outer screen of a folding phone its buttons are more than twice as wide as high. It counted as one above a unit there, so nobody's name was
    read on it."""
    for name in "card_800", "card_1200":
        img = cv2.imread(str(ROOT / "tests" / "phone" / f"{name}.jpg"))
        card = V.unit_card(cv2.resize(img, (round(img.shape[1] * longer), img.shape[0]), interpolation=cv2.INTER_LINEAR))
        price = int(name[5:])
        assert card and card.aside and card.price == (price if card.exact else 10 ** (len(name) - 6)), (name, longer, card)


@pytest.mark.parametrize("near", [1.5, 2, 3])
def test_reads_whose_unit_it_is_on_a_card_above_it(near):
    """Where the cards are can be set in the game, on a phone as well. The name stands somewhere else then."""
    img = np.full((720, 1561, 3), 70, np.uint8)
    shapes.owned_above(img, "TestFox_12", cv2.imread(str(ROOT / "tests" / "frames" / "match_17609d4.png"))[174:216, 850:930], 700, 400, near)
    card = V.unit_card(img)
    assert card and not card.aside and (near < 3 or V.is_name(V.owner(img, card), "TestFox_12"))


def test_a_card_above_a_unit_far_away_is_not_at_the_side():
    """Its buttons are only a few pixels high there, so they can look as wide as those at the side of a long screen. This one is from a PC."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_2f70978.png"))
    for size in 1, 0.95, 0.9, 0.8, 0.7:
        card = V.unit_card(cv2.resize(img, None, fx=size, fy=size, interpolation=cv2.INTER_AREA))
        assert card and not card.aside, (size, card)


def test_sees_the_open_chat_on_a_tablet_with_few_pixels():
    """The lines on the button beside it are thinner than two pixels there."""
    top, point = full()[0][:180, :900], 2.8125
    cv2.rectangle(top, (round(160.5 * point), round(25.5 * point)), (round(179.5 * point), round(40 * point)), (247, 247, 247), -1)      # filled: it is open
    for dx, dy in itertools.product((0, 0.25, 0.5, 0.75), repeat=2):
        big = cv2.warpAffine(top, np.float32([[1 / point, 0, dx], [0, 1 / point, dy]]), (320, 63), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        small = cv2.resize(big, None, fx=0.9, fy=0.9, interpolation=cv2.INTER_AREA)
        img = np.zeros((720, 1152, 3), np.uint8)
        img[:small.shape[0], :small.shape[1]] = small
        assert V.open_chat(img, 0.9), (dx, dy)


# ---- tablets and folding phones: 16 to 10 and narrower
SHAPES = {"16 to 9": ((1280, 720), 2.0, 0), "small tablet": ((1206, 720), 1.2, 0), "tablet": ((1152, 720), 0.96, 0), "tablet, 3 to 2": ((1080, 720), 0.76, 0),
          "tablet, 4 to 3": ((960, 720), 0.94, 0), "opened": ((799, 720), 0.96, 0), "opened, with a hole": ((746, 720), 0.85, 38)}


@pytest.mark.parametrize("shape", SHAPES)
def test_reads_a_match_on_a_tablet_and_inside_a_folding_phone(shape):
    """The game is laid out there as in the windows of PCs that are as narrow: the wave and the money are as large as anywhere, the units' bar is
    smaller and stands higher, and a card is narrow and high, with $ on a line of its own."""
    size, point, side = SHAPES[shape]
    world, money = phone.PhoneMap([[at(-45, 45), at(-15, 20), at(40, 24)]], size=size, point=point, side=side), V.MoneyReader()
    world.wave, world.lives = 7, 80.0
    img = world.frame()
    screen, hits = B.classify(img, T)
    assert screen == "match" and hits["speed"][0] == "1x" and V.WaveReader().read(img) == (7, 15) and abs(V.health(img) - 0.8) < 0.03
    prices = V.PriceReader().read(img)
    assert len(prices) == 5 and all(prices[slot] in (price, None) for slot, price in world.PRICES.items()) and list(prices.values()).count(None) < 2, prices
    for world.money in 48, 600, 1234, 14735, 250990:
        assert money.read(world.frame()) == world.money
    assert V.confirm_button(img) is None
    world.holding = "2"
    assert world.hits("confirm", *V.confirm_button(world.frame()).center)
    world.holding = None
    world.units.append(dict(slot="2", x=10, z=20, level=1, paid=600))
    world.selected = world.units[0]
    for level in 1, 2, 4:
        world.selected["level"] = level
        img = world.frame()
        card = V.unit_card(img)
        assert card and card.aside and card.most == (level == 4) and card.price <= 1000 and V.confirm_button(img) is None, (level, card)
        assert world.hits(world._card(), *V.card_close(img, card).center, (378, 246, 414, 292)), (level, V.card_close(img, card))


@pytest.mark.parametrize("wide, pitch, units", [(960, 68.5, "12345"), (865, 61.8, "12345"), (799, 57.0, "12345"), (799, 57.0, "23"), (775, 50.3, "12345"),
                                                (746, 47.8, "12345"), (746, 47.8, "23")],
                         ids=["tablet, 4 to 3", "1.2 to 1", "1.1 to 1", "1.1 to 1, two units", "1.1 to 1, with a hole", "1.04 to 1, with a hole",
                              "1.04 to 1, with a hole, two units"])
def test_finds_the_units_in_a_small_bar(wide, pitch, units):
    """The narrower the screen, the smaller is the units' bar. Inside a folding phone with a hole for the camera the frames of its prices are only a
    pixel wide, and it looked for them in vain, or took the numbers in them for the frames and gave up with an error at every look."""
    bar, prices, cost = full()[0][897:1076, 825:1516], V.PriceReader(), {"1": 5000, "2": 600, "3": 500, "4": 7500, "5": 1000}
    for slot in cost.keys() - set(units):               # one without a unit is a white square
        x = round(345 + (int(slot) - 3) * 126.75)
        bar[22:172, x - 60:x + 60] = 6
        cv2.rectangle(bar, (x - 56, 30), (x + 56, 142), (255, 255, 255), 3)
    much, read = 2.8 * pitch / 126.75, []               # as large as it is on a screen with 2016 lines, which gets 2.8 times smaller then
    big = cv2.resize(bar, None, fx=much, fy=much, interpolation=cv2.INTER_CUBIC)
    for dx, dy in itertools.product((0, 0.7, 1.4, 2.1), repeat=2):
        img = np.full((2016, round(2.8 * wide), 3), 90, np.uint8)
        way = np.float32([[1, 0, 1.4 * wide - 345 * much + dx], [0, 1, 1750 - 145 * much + dy]])
        cv2.warpAffine(big, way, img.shape[1::-1], img, cv2.INTER_LINEAR, cv2.BORDER_TRANSPARENT)
        img = cv2.resize(img, (wide, 720), interpolation=cv2.INTER_AREA)
        places = prices.places(img)
        assert "".join(places) == units and all(abs(x - wide / 2 - (int(slot) - 3) * pitch) < 3 for slot, (x, _) in places.items()), (dx, dy, places)
        read += [(price, cost[slot]) for slot, price in prices.read(img).items()]
    assert all(it in (None, price) for it, price in read) and sum(it == price for it, price in read) >= 0.97 * 16 * len(units), read


@pytest.mark.parametrize("how", [cv2.INTER_LINEAR, cv2.INTER_CUBIC, cv2.INTER_AREA], ids=["linear", "cubic", "area"])
def test_reads_the_bar_of_a_real_window_that_is_4_to_3(how):
    """One on a PC, made as high as every picture of a phone is. By touch it saw none of the five units there, or two."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_2dd06fa.png"))
    assert V.PriceReader().read(cv2.resize(img, (962, 720), interpolation=how)) == {"1": 600, "2": 1000, "3": 1200, "4": 5000, "5": 25000}


def test_a_price_whose_dollar_can_not_be_seen_is_not_the_highest_level():
    """On a tablet $ stands above the number, in thin lines. A picture from such a window had only bits of it left. The number alone counted as MAX."""
    card = cv2.imread(str(ROOT / "tests" / "unit_cards" / "2200_side.png"))
    for size in 1.0, 1.1, 1.2:                          # of a window 599 high: that is 1.2 on a tablet
        for gone in False, True:
            img = np.full((720, 1152, 3), 60, np.uint8)
            piece = card.copy()
            if gone:
                piece[40:44, 38:50] = piece[50, 30]
            piece = cv2.resize(piece, None, fx=size, fy=size, interpolation=cv2.INTER_LINEAR)
            img[500:500 + piece.shape[0], 850:850 + piece.shape[1]] = piece
            found = V.unit_card(img)
            assert found and not found.most and found.price == (2200 if found.exact else 1000), (size, gone, found)


@pytest.mark.parametrize("name", ["card_800", "card_1200"])
def test_the_highest_level_stands_a_little_below_the_middle(name):
    """On a real phone MAX is there by a thirtieth of the button's height, so that isn't yet the number below a $."""
    img = phone.priced(cv2.imread(str(ROOT / "tests" / "phone" / f"{name}.jpg")), ["MAX"])
    text = img[510:556, 94:184].copy()
    for down in 0, 5, 6:                                # it is drawn 3 pixels above the middle, and the real one is 2 below that
        img[510:556, 94:184], img[510 + down:556, 94:184] = 14, text[:46 - down]
        card = V.unit_card(img)
        assert card and card.most and not card.price, (down, card)


@pytest.mark.parametrize("size", [(126, 116), (136, 115), (128, 123)])
def test_confirm_inside_a_folding_phone_with_a_hole(size):
    """There the game is nearly as high as wide, and the frame of a button can be as thick on every side."""
    img = np.full((720, 746, 3), 60, np.uint8)
    x, y = 150 - size[0] // 2, 638 - size[1] // 2
    img[y:y + size[1], x:x + size[0]] = 20, 250, 16
    img[y + 6:y + size[1] - 6, x + 6:x + size[0] - 6] = 8
    word = cv2.imread(str(ROOT / "tests" / "phone" / "green.jpg"))[620:670, 190:412]
    word = cv2.resize(word, (size[0] - 20, round((size[0] - 20) * 50 / 222)), interpolation=cv2.INTER_AREA)
    img[638 - word.shape[0] // 2:638 - word.shape[0] // 2 + word.shape[0], x + 10:x + 10 + word.shape[1]] = word
    found = V.confirm_button(img)
    assert found and abs(found.center[0] - 150) < 6 and abs(found.center[1] - 638) < 6, found


@pytest.mark.parametrize("wide", [74, 75, 76, 77])
def test_a_unit_in_a_green_frame_is_not_confirm(wide):
    """The frame of a unit in the bar is square, and black inside until its picture is there. If that counts as Confirm, a unit seems to be in hand all
    the time, on every phone, and nothing gets placed."""
    img = full()[1]
    x, y, w, h = V.PriceReader().cards(img)[1]["1"]         # its price stands on the lower edge of the frame
    y += int(0.65 * len(img))
    price, left, low = img[y:y + h, x:x + w].copy(), x + w // 2 - wide // 2, y + h // 2
    img[low - 74:low + 1, left:left + wide] = 6
    cv2.rectangle(img, (left, low - 74), (left + wide - 1, low), (20, 250, 16), 2)
    img[y:y + h, x:x + w] = price
    assert V.confirm_button(img) is None
