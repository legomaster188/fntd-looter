"""The page with the nights on phones whose letters are smaller than those of the A55, and the one of Endless."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import night_page  # noqa: E402
import phone  # noqa: E402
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
