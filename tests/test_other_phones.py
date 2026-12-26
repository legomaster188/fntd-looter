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
        assert card and card.aside and card.price in (100, 1000), (name, longer, card)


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
