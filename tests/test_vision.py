"""Vision checks on real FNTD Legacy frames (tests/frames, tests/money). Run: python -m pytest tests"""
import json
import math
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
from looter import camera, vision  # noqa: E402
from practice import Practice, at  # noqa: E402
from looter.vision import (MoneyReader, PathHeat, PriceReader, WaveReader, _glyph_boxes, _lines, _runs, exact_price, green_text,  # noqa: E402
                           in_hand, is_there, no_more, preview_verdict, says_else, ui_scale, unit_card)

MONEY = sorted((ROOT / "tests" / "money").glob("*.png"))
TREE = sorted((ROOT / "tests" / "tree").glob("*.png"))          # wave_money. On the maps of Christmas there are a fir tree
#                                                                 and a wall of light, both green
PATH = sorted((ROOT / "tests" / "path").glob("*_*_*.png"))      # what_x_y: pieces of pictures that were 640 wide, and where they
#                                                                 were. Five paths, and what isn't one
FRAMES = sorted((ROOT / "tests" / "frames").glob("match_*.png"))
SCREENS = ROOT / "tests" / "screens"
WAVES = json.loads((ROOT / "tests" / "frames" / "waves.json").read_text(encoding="utf-8"))      # read by eye
PRICES = json.loads((ROOT / "tests" / "frames" / "prices.json").read_text(encoding="utf-8"))    # read by eye, too
reader, waves, prices = MoneyReader(), WaveReader(), PriceReader()


def _read_crop(path):
    img = cv2.imread(str(path))
    mask = green_text(img)
    lines = [ln for ln in _lines(_glyph_boxes(mask, 1.0)) if len(ln) >= 2]
    line = max(lines, key=len)
    return "".join(reader.classify(mask, b)[0] for b in line)


def test_opens_its_pictures_wherever_they_are(tmp_path, monkeypatch):
    """Also below the folder of a user whose name has letters like these. A picture that is missing is a mistake."""
    home = shutil.copytree(ROOT / "assets", tmp_path / "José 日本" / "assets")
    monkeypatch.setattr(vision, "ASSETS", home)
    there, here = vision.Templates(home / "templates"), vision.Templates()
    assert here.meta and all(np.array_equal(there._tpl(name), here._tpl(name)) for name in here.meta)
    box = cv2.imread(str(ROOT / "tests" / "boxes" / "error_529.png"))
    assert vision.error_number(box) == 529
    with pytest.raises(FileNotFoundError):
        there._tpl("not there")


@pytest.mark.parametrize("path", MONEY[1::2], ids=lambda p: p.stem)
def test_money_held_out(path):
    """Crops the glyphs were not built from."""
    assert _read_crop(path) == "$" + path.stem.split("_")[0]


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
def test_money_in_full_frame(path):
    """Every saved match frame has money on screen: it is found and read as a number."""
    img = cv2.imread(str(path))
    got = reader.read(img)
    assert got is not None and got >= 0


def test_money_small_window():
    """The 800x600 window (UI at ~0.62 scale) still reads."""
    small = [p for p in FRAMES if cv2.imread(str(p)).shape[1] < 1000]
    if not small:
        pytest.skip("no small frame saved")
    assert reader.read(cv2.imread(str(small[0]))) is not None


def _prices(name, size=None, blur=0):
    """What it reads on the five unit cards of a saved frame, shown in a window of another size if you like."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
    if size:
        shrinks = size[0] < img.shape[1]
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA if shrinks else cv2.INTER_CUBIC)
    got = prices.read(cv2.GaussianBlur(img, (0, 0), blur) if blur else img)
    return [got.get(k) for k in "12345"] if set(got) == set("12345") else got


@pytest.mark.parametrize("size", [None, (640, 360), (801, 451), (958, 539), (1100, 620), (1366, 768), (1920, 1080), (2560, 1440)], ids=str)
def test_reads_what_the_units_cost(size):
    wrong = {n: got for n, right in PRICES.items() if n != "2dd06fa" and (got := _prices(n, size)) != right}
    assert wrong == {}


@pytest.mark.parametrize("size", [None, (801, 451), (958, 539), (1920, 1080)], ids=str)
@pytest.mark.parametrize("empty", ["5", "2", "45", "135", "2345"])
def test_a_slot_can_be_empty(size, empty):
    """The hotbar shows it as well: a white frame with nothing in it, and no price."""
    for name, right in PRICES.items():
        if name == "2dd06fa":
            continue
        img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
        for slot in empty:
            x = round(640 + 91.4 * (int(slot) - 3))
            img[608:703, x - 42:x + 42] = 4
            cv2.rectangle(img, (x - 39, 611), (x + 39, 688), (255, 255, 255), 3)
        img = cv2.resize(img, size or (1280, 720), interpolation=cv2.INTER_AREA if size and size[0] < 1280 else cv2.INTER_CUBIC)
        assert prices.read(img) == {str(slot): price for slot, price in enumerate(right, 1) if str(slot) not in empty}, name


@pytest.mark.parametrize("empty, wide", [("5", "1"), ("5", "4"), ("1", "5"), ("4", "2")])
def test_an_empty_slot_stays_empty_when_one_price_box_is_wider(empty, wide):
    """The green frame of a card can touch the box with its price, so that this one looks wider than the others. The places of the slots further away
    were off then, and the side of the white frame of an empty one was taken for a unit. It cost $0, and 20 seconds went by until it noticed."""
    failed = []
    for name, right in PRICES.items():
        if name == "2dd06fa" or len(right) != 5:
            continue
        real = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
        x = round(640 + 91.4 * (int(empty) - 3))
        real[608:703, x - 42:x + 42] = 4
        cv2.rectangle(real, (x - 39, 611), (x + 39, 688), (255, 255, 255), 3)
        for high in range(700, 1100, 25):
            img = cv2.resize(real, (round(high * 16 / 9), high), interpolation=cv2.INTER_AREA if high < 720 else cv2.INTER_CUBIC)
            low, row = prices.cards(img)
            (x0, y0, w, h), top = row[wide], len(img) - len(low)
            green = img[top + y0 + h // 2, x0 + 1].tolist()
            cv2.rectangle(img, (x0 - 1, top + y0), (x0 + w, top + y0 + h - 1), green, 2)
            got = prices.read(img)
            if empty in got or sorted(got) != sorted(set("12345") - {empty}):
                failed.append((name, high, got))
    assert not failed, (len(failed), failed[:5])


def test_reads_the_prices_in_the_smallest_window():
    """A real one, 800x599. The frame of a price is a pixel thin there, and the stars on the pictures of two units break its upper edge. Those
    prices were never read, so their units were tried first in every match, and testers lost on Endless before anything stood there."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_2dd06fa.png"))
    assert prices.read(img) == {"1": 600, "2": 1000, "3": 1200, "4": 5000, "5": 25000}


@pytest.mark.parametrize("size", [(800, 450), (958, 539), (1366, 768), (1920, 1080), (2560, 1440)], ids=str)
@pytest.mark.parametrize("what", ["something green", "stars", "feet"])
def test_what_is_on_the_picture_of_a_unit_does_not_hide_its_price(size, what):
    """It goes down to the frame of the price: a green coat becomes one with it, and something light breaks it."""
    for name, right in PRICES.items():
        if name == "2dd06fa":
            continue
        img = cv2.resize(cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png")), size, interpolation=cv2.INTER_AREA if size[0] < 1280 else cv2.INTER_CUBIC)
        low, row = prices.cards(img)
        for x, y, w, h in list(row.values())[1:4]:
            thin, y = max(1, round(h / 13)), y + len(img) - len(low)
            if what == "something green":
                cv2.rectangle(img, (x - w // 8, y - h), (x + w + w // 8, y - 1), (60, 190, 40), -1)
            for at in (0.2, 0.7) if what == "stars" else (0.06, 0.94) if what == "feet" else ():
                x0 = round(x + at * w)
                cv2.rectangle(img, (x0 - 2 * thin, y - 2 * thin), (x0 + 2 * thin, y + thin - 1), (235, 235, 235) if what == "stars" else (150, 180, 200), -1)
        assert list(prices.read(img).values()) == right, name


def test_a_covered_price_is_not_an_empty_slot():
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    img[676:706, 700:762] = 90, 140, 200
    assert prices.read(img) == {str(i): price if i != 4 else None for i, price in enumerate(PRICES["5f0708"], 1)}


def test_reads_them_on_a_very_wide_screen():
    img = cv2.resize(cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png")), (2560, 1440))
    assert list(prices.read(cv2.copyMakeBorder(img, 0, 0, 440, 440, cv2.BORDER_REPLICATE)).values()) == PRICES["5f0708"]


@pytest.mark.parametrize("size", [None, (960, 540), (1024, 576), (1100, 620), (1366, 768), (1920, 1080)], ids=str)
@pytest.mark.parametrize("blur", [0, 0.6, 1])
def test_a_price_is_never_read_as_another(size, blur):
    """Better no price than a wrong one: then it finds out by trying."""
    for name, right in PRICES.items():
        got = _prices(name, size, blur)
        assert got == {} or all(g in (None, r) for g, r in zip(got, right)), (name, got, right)


def test_reads_the_prices_of_the_first_units():
    """Their cards have a green frame, and that touches the green box with the price. (This picture was sent as a JPEG, so
    it is blurred a bit. A number that can't be read is no harm.)"""
    img = np.zeros((688, 1278, 3), np.uint8)
    img[560:688, 400:880] = cv2.imread(str(ROOT / "tests" / "cards" / "first_units.png"))
    got = prices.read(img)
    assert (got["1"], got["2"], got["4"]) == (300, 3000, 500) and got["3"] in (None, 12500) and got["5"] in (None, 5000)


@pytest.mark.parametrize("size", [None, (1600, 900), (1920, 1080), (2560, 1440)], ids=str)
@pytest.mark.parametrize("green", ["1", "25", "134", "12345"])
def test_any_of_the_cards_can_have_a_green_frame(size, green):
    for name, right in PRICES.items():
        if name == "2dd06fa":
            continue
        img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
        low = img[int(0.65 * img.shape[0]):]
        for slot, (x, y, w, h) in prices._row(prices._boxes(green_text(low)), low, ui_scale(img)).items():
            if slot in green:                            # as wide as the card is, and down to the middle of the price
                y += int(0.65 * img.shape[0])
                wide, low = round(0.14 * w), y + round(0.35 * h)
                old = img[y - 1:y + h + 1, x - 1:x + w + 1].copy()
                cv2.rectangle(img, (x - wide, y - round(2.1 * h)), (x + w + wide, low), (40, 250, 60), 2)
                img[y - 1:y + h + 1, x - 1:x + w + 1] = old
        if size:
            img = cv2.resize(img, size, interpolation=cv2.INTER_CUBIC)
        assert list(prices.read(img).values()) == right, name


@pytest.mark.parametrize("path", [p for p in sorted(SCREENS.glob("*.jpg")) if p.stem.startswith(("choose", "votes"))],
                         ids=lambda p: p.stem)
def test_no_prices_where_no_units_are(path):
    assert prices.read(cv2.imread(str(path))) == {}


@pytest.mark.parametrize("size", [None, (801, 451), (958, 539), (1366, 768), (1920, 1080), (2560, 1440)], ids=str)
def test_tells_by_the_picture_on_its_card_who_only_makes_others_stronger(size):
    """On all of these the one for $1,000 is an Endo, some with sparks on them, and under different words."""
    for name, right in PRICES.items():
        if name == "2dd06fa":
            continue
        img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
        if size:
            img = cv2.resize(img, size, interpolation=cv2.INTER_AREA if size[0] < 1280 else cv2.INTER_CUBIC)
        assert prices.boosters(img) == {str(slot): price == 1000 for slot, price in enumerate(right, 1)}, name


@pytest.mark.parametrize("size", [None, (801, 451), (958, 539), (1366, 768), (1920, 1080), (2560, 1440)], ids=str)
def test_others_for_the_same_price_are_not_taken_for_them(size):
    """A Toy Bonnie costs what an Endo does, and a Nutcracker Chica and a Shadow Freddy (in slot 4) what two others of them
    do. One that is taken for a booster by mistake would have to wait for the others."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    for slot, name in (1, "toy_bonnie"), (3, "nutcracker_chica"):
        card, x = cv2.imread(str(ROOT / "tests" / "cards" / f"{name}.png")), round(640 + 91.4 * (slot - 3))
        img[607:705, x - 42:x + 42] = card
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA if size[0] < 1280 else cv2.INTER_CUBIC)
    assert prices.boosters(img) == {"1": False, "2": True, "3": False, "4": False, "5": False}


@pytest.mark.parametrize("size", [None, (640, 360), (801, 451), (958, 539), (1366, 768), (1920, 1080), (2560, 1440)], ids=str)
def test_knows_the_endo_tree_by_its_picture(size):
    """It came with an event. In a small window the letters on its open card can't be read, so there it counted as one that hits."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    for slot in 1, 5:
        x = round(640 + 91.4 * (slot - 3))
        img[607:705, x - 42:x + 42] = cv2.imread(str(ROOT / "tests" / "cards" / "endo_tree.png"))
    half = img.copy()
    half[630:676, round(640 - 2 * 91.4):round(640 - 2 * 91.4) + 34] = 0
    if size:
        img, half = (cv2.resize(it, size, interpolation=cv2.INTER_AREA if size[0] < 1280 else cv2.INTER_CUBIC) for it in (img, half))
    told, covered = prices.boosters(img), prices.boosters(half)
    assert told == {"1": True, "2": True, "3": False, "4": False, "5": True}
    assert covered["1"] is not False and {**covered, "1": True} == told


def test_does_not_know_that_before_the_picture_is_there():
    """The cards come up with their prices, and the pictures some seconds later."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    for slot in 2, 4:
        x = round(640 + 91.4 * (slot - 3))
        img[634:674, x - 36:x + 36] = 2
    assert prices.boosters(img) == {"1": False, "2": None, "3": False, "4": None, "5": False}


@pytest.mark.parametrize("size", [None, (801, 451)], ids=str)
def test_cannot_tell_who_it_is_when_something_covers_half_of_the_picture(size):
    """That is no reason to take it for one that hits. Of the others it still knows that they are none of those, covered or not."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    for slot in range(1, 6):
        x = round(640 + 91.4 * (slot - 3))
        img[630:676, x:x + 34] = 0
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    assert prices.boosters(img) == {"1": False, "2": None, "3": False, "4": False, "5": False}


def test_gives_the_picture_of_a_card_also_when_it_cannot_tell_who_that_is():
    """What an opened card said is kept together with that picture, for the next matches. Only a card that hasn't come up has none."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))
    whole = prices.plain(img, "2")
    for slot in range(1, 6):
        x = round(640 + 91.4 * (slot - 3))
        img[630:676, x:x + 34] = 0
    half = prices.plain(img, "2")
    assert prices.boosters(img)["2"] is None and half is not None and half.shape == whole.shape and 0.2 < float((half * whole).sum()) < 0.9
    img[600:680] = 0
    assert prices.plain(img, "2") is None and prices.plain(img, "9") is None


def test_never_takes_one_for_another_in_the_smallest_window():
    """The picture on the card is 25 pixels wide there. Who only makes others stronger may be one it can't tell, but none that hits."""
    for name, right in PRICES.items():
        if name == "2dd06fa":
            continue
        img = cv2.resize(cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png")), (640, 360), interpolation=cv2.INTER_AREA)
        for (slot, yes), price in zip(prices.boosters(img).items(), right):
            assert yes in (True, None) if price == 1000 else yes is False, (name, slot)


@pytest.mark.parametrize("behind", ["match_night_15x.jpg", "loading_grey.jpg", 20, 128, 235])
@pytest.mark.parametrize("w, h, size", [(800, 599, 1.0), (1280, 720, 1.0), (1366, 697, 1.0), (1920, 1080, 1.0), (1920, 991, 1.25), (2560, 1369, 1.5), (3440, 1369, 1.0),
                                        (3840, 2160, 2.0)])
def test_sees_that_the_list_of_players_is_open(w, h, size, behind):
    img = np.full((h, w, 3), behind, np.uint8) if isinstance(behind, int) else cv2.resize(cv2.imread(str(SCREENS / behind)), (w, h))
    assert not vision.list_open(img, size)
    for rows in 1, 4, 12:
        assert vision.list_open(shapes.people(img, rows, size), size)


def test_sees_no_open_list_of_players_where_there_is_none():
    folders = "boxes", "frames", "nights", "path", "screens"
    pictures = [p for folder in folders for p in sorted((ROOT / "tests" / folder).glob("*.*g")) if p.name != "list_of_players.png"]
    seen = [(p.name, size) for p in pictures for size in (1.0, 1.25, 1.5, 2.0) if vision.list_open(cv2.imread(str(p)), size)]
    assert len(pictures) > 50 and seen == []


@pytest.mark.parametrize("size", shapes.WINDOWS, ids=str)
def test_sees_that_the_unit_manager_is_open(size):
    """By its SELL ALL, which is the last thing that may be clicked by accident."""
    match = shapes.match(cv2.imread(str(SCREENS / "match_night_15x.jpg")), *size, None)
    assert vision.manager(match) is None
    for light in 1, 2, 3.8:
        img = shapes.manager(match)
        found = vision.manager(img if light == 1 else shapes.brighter(img, light))
        assert found and abs(found.center[0] / size[0] - 0.906) < 0.06 and 0.6 < found.center[1] / size[1] < 0.9, light


def test_sees_no_open_unit_manager_where_there_is_none():
    folders = "boxes", "frames", "nights", "path", "screens", "phone", "open_cards", "unit_cards"
    pictures = [p for folder in folders for p in sorted((ROOT / "tests" / folder).glob("*.*g")) if p.name != "unit_manager.png"]
    assert len(pictures) > 50 and [p.name for p in pictures if vision.manager(cv2.imread(str(p)))] == []


def test_a_green_box_without_a_picture_on_its_card():
    """It is right below where the part of the picture with the hotbar begins."""
    for down in range(5):
        img = np.zeros((720, 1280, 3), np.uint8)
        cv2.rectangle(img, (620, 468 + down), (659, 481 + down), (60, 230, 60), 2)
        assert set(prices.cards(img)[1]) == {"3"} and prices.boosters(img) == {"3": None}, down


def _money_in(path, size, blur):
    """That money on the HUD of a window of this size, squashed and blurred the way a picture can get."""
    top = np.zeros((300, 1280, 3), np.uint8)
    top[140:190, 510:770] = cv2.imread(str(path))
    if blur:
        top = cv2.GaussianBlur(top, (0, 0), blur)
    img = np.zeros((size[1], size[0], 3), np.uint8)
    img[:size[1] * 300 // 720] = cv2.resize(top, (size[0], size[1] * 300 // 720), interpolation=cv2.INTER_AREA)
    return img


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 720), (1024, 768), (960, 540), (800, 600)], ids=str)
def test_money_is_never_read_as_another_number(size):
    """Digits that touch or fade may make it unreadable, but a part of the number must not pass for all of it."""
    read = {(path.stem, blur): reader.read(_money_in(path, size, blur)) for path in MONEY for blur in (0, 0.8, 1.1)}
    assert {k: got for k, got in read.items() if got not in (None, int(k[0].split("_")[0]))} == {}
    clear = [got for (_, blur), got in read.items() if not blur]
    assert clear.count(None) <= len(clear) * (0 if size[0] >= 960 else 0.5)


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1017), (1024, 768), (816, 638)], ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("path", TREE, ids=lambda p: p.stem)
def test_money_in_front_of_a_green_tree(path, size):
    img = np.zeros((720, 1280, 3), np.uint8)
    img[70:190, 380:900] = cv2.imread(str(path))
    img = shapes.match(img, *size, (slice(74, 100), slice(540, 740)), (slice(155, 176), slice(590, 692)))
    wave, money = map(int, path.stem.split("_"))
    assert (waves.read(img), reader.read(img)) == ((wave, 15), money)


@pytest.mark.parametrize("path", TREE, ids=lambda p: p.stem)
def test_money_in_front_of_a_green_tree_in_other_colours(path):
    """The green isn't exactly the same everywhere."""
    img = np.zeros((720, 1280, 3), np.uint8)
    img[70:190, 380:900] = cv2.imread(str(path))
    for quality in (70, 80, 90):
        assert reader.read(cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], 1)) == int(path.stem.split("_")[1])


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1017), (816, 638)], ids=str)
def test_money_in_front_of_all_kinds_of_green_things(size):
    """Mostly it can be read, and it never becomes another number."""
    rng, read = np.random.default_rng(3), []
    for path in MONEY:
        text, img = cv2.imread(str(path)), np.zeros((720, 1280, 3), np.uint8)
        for _ in range(4):
            img[:] = (200, 210, 215)
            for x, y in rng.integers((470, 100), (770, 200), (5, 2)):        # like branches, blades of grass, a wall
                corners = (rng.integers(-60, 60, (3, 2)) * (1, rng.choice([0.3, 3])) + (x, y)).astype(np.int32)
                cv2.fillPoly(img, [corners], [int(c) for c in rng.integers((0, 160, 0), (60, 255, 60))])
            letters = cv2.dilate(green_text(text), np.ones((5, 5), np.uint8)) > 0
            img[140:190, 510:770][letters] = text[letters]
            seen = shapes.match(img, *size, (slice(140, 190), slice(510, 770)))
            read.append((int(path.stem.split("_")[0]), reader.read(seen)))
    assert [r for r in read if r[1] not in (None, r[0])] == []
    assert sum(right == got for right, got in read) >= 0.8 * len(read)


@pytest.mark.parametrize("size", [(1080, 1857), (1080, 1920), (1440, 2497), (720, 1217)], ids=str)
def test_money_on_an_upright_monitor(size):
    """There it goes by the height, so it is much larger than all the rest: 33 dots in a window of 1080 x 1857, and 11 in one of 1280 x 720.
    It was never read, and a tester lost five nights."""
    (w, h), read = size, []
    for path in MONEY:
        text, img = cv2.imread(str(path)), np.full((h, w, 3), 60, np.uint8)
        text = cv2.resize(text, None, fx=3 * h / 1857, fy=3 * h / 1857, interpolation=cv2.INTER_CUBIC)
        high, wide = text.shape[:2]
        top, left = round(0.188 * h - high / 2), (w - wide) // 2
        img[top:top + high, left:left + wide] = text
        read.append((int(path.stem.split("_")[0]), reader.read(img)))
    assert [r for r in read if r[0] != r[1]] == []


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 720), (960, 540), (800, 600)], ids=str)
@pytest.mark.parametrize("path", MONEY, ids=lambda p: p.stem)
def test_money_below_zero_is_not_the_same_money_above_it(path, size):
    """A real one was -$2,028, with a minus of 7 x 2 pixels in front of a $ that was 12 x 11."""
    img = np.zeros((720, 1280, 3), np.uint8)
    img[140:190, 510:770] = cv2.imread(str(path))
    _, line, (x0, _) = reader.find_line(img)
    x, y, w, h = line[0]
    x += x0
    wide, high = round(0.58 * w), round(0.18 * h)
    at = x - round(0.17 * w) - wide, y + round(0.45 * h)
    text = img[y + 1:y + h - 1, x:x + w].reshape(-1, 3)
    cv2.rectangle(img, (at[0] - 2, at[1] - 2), (at[0] + wide + 1, at[1] + high + 1), (0, 0, 0), -1)
    img[at[1]:at[1] + high, at[0]:at[0] + wide] = text[text[:, 1].argmax()]
    img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    own = vision.MoneyReader()
    assert own.read(img) is None
    if size[0] >= 1280:
        assert own.below
    assert own.read(np.zeros((720, 1280, 3), np.uint8)) is None and not own.below


def test_the_bar_of_an_enemy_beside_the_money_is_no_minus():
    """It is green as well, and where it goes on behind the money only its left end can be seen, right in front of the $."""
    assert reader.read(cv2.imread(str(ROOT / "tests" / "frames" / "match_6b09e8.png"))) == 156975


def test_a_dollar_with_nothing_behind_it():
    """Something green that looks like one, right where the part of the picture ends in which the money is. That ended a match on a tester's PC."""
    img, there = np.zeros((2, 720, 1280, 3), np.uint8)
    img[140:190, 510:770] = cv2.imread(str(MONEY[0]))
    mask, line, (x0, _) = reader.find_line(img)
    x, y, w, h = line[0]
    end = x0 + mask.shape[1]
    there[y - 1:y + h + 1, end - w:end] = img[y - 1:y + h + 1, x0 + x:x0 + x + w]
    mask, line, _ = reader.find_line(there)
    assert line[0][0] + line[0][2] == mask.shape[1]
    assert reader.read(there) is None


def test_money_none_on_black():
    assert reader.read(np.zeros((720, 1280, 3), np.uint8)) is None


def _counter(text):
    wave, total = text.split("/")
    return int(wave), None if total == "∞" else int(total)


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
@pytest.mark.parametrize("width", [None, 960, 1600, 2560], ids=lambda w: f"{w or 'own'} wide")
def test_wave_counter(path, width):
    img = cv2.imread(str(path))
    if width:
        k = width / img.shape[1]
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    assert waves.read(img) == _counter(WAVES[path.stem.split("_")[1]])


@pytest.mark.parametrize("size", [(1280, 720), (958, 599), (801, 599), (958, 539), (640, 480), (1920, 1080)], ids=lambda s: "%dx%d" % s)
@pytest.mark.parametrize("behind", ["nothing", "lamps", "tiles"])
def test_reads_every_wave_whatever_is_behind_it(size, behind):
    """Lamps and tiles are as white as the letters, and show between them."""
    rng, read = np.random.default_rng(3), []
    for wave in (1, 4, 67, *range(20, 200, 14), 150):
        img = np.full((720, 1280, 3), (58, 46, 40), np.uint8)
        for _ in range(4 if behind == "lamps" else 0):
            (x, y), wide = rng.integers((540, 62), (740, 108)).tolist(), int(rng.integers(3, 15))
            cv2.line(img, (x, y), (x + int(rng.integers(20, 90)), y + int(rng.integers(-12, 12))), (255, 255, 255), wide)
        for i in range(90 if behind == "tiles" else 0):
            x, y, a = 480 + i % 30 * 11, 66 + i // 30 * 11, 11
            img[y:y + a, x:x + a] = 235 if (i % 30 + i // 30) % 2 else 40
        read.append((wave, waves.read(shapes.match(shapes.counter(img, f"{wave}/∞"), *size, (slice(72, 105), slice(530, 750))))))
    assert [got for got in read if got[1] != (got[0], None)] == []


@pytest.mark.parametrize("size", [(1280, 720), (958, 599), (801, 599), (1366, 697), (1920, 1009)], ids=lambda s: "%dx%d" % s)
def test_wave_counter_in_another_language(size):
    """A tester's game is in Spanish: "Ola 18/∞". The word can be anything there, and as long as it wants."""
    for word in ("eva", "a", "evaeva", "Wavea", "W a"):
        for text in ("0/15", "4/15", "15/15", "18/∞", "150/∞", "7/∞"):
            img = shapes.counter(np.full((720, 1280, 3), (58, 46, 40), np.uint8), text, word)
            got = WaveReader().read(shapes.match(img, *size, (slice(72, 105), slice(480, 800))))
            assert got == _counter(text), (word, text, got)


@pytest.mark.parametrize("much", [0.5, 1.0, 1.4], ids=["small", "as usual", "large"])
def test_tells_what_comes_nearest_to_a_wave_it_cannot_read(much):
    """For a report: whether the text is somewhere else, or in another size, or not there at all."""
    img = shapes.window(1280, 720, "Wave 95/∞", (58, 46, 40))
    part = cv2.resize(img[60:120], None, fx=much, fy=much, interpolation=cv2.INTER_AREA if much < 1 else cv2.INTER_LINEAR)
    there = np.full_like(img, (58, 46, 40))
    h, w = part.shape[:2]
    left = max(0, w - 1280) // 2
    there[60:60 + h, max(0, 640 - w // 2):max(0, 640 - w // 2) + min(w, 1280)] = part[:, left:left + 1280]
    word, size = re.match(r"Wave fits ([\d.]+) at ([\d.]+)", WaveReader().nearest(there)).groups()
    assert float(word) <= 0.12 and abs(float(size) - much) <= 0.05
    nothing = WaveReader().nearest(np.full_like(img, (58, 46, 40)))
    assert float(re.match(r"Wave fits ([\d.]+)", nothing)[1]) > 0.3


BRIGHT = 205, 218, 226                  # the ground on the Christmas maps
LARGE = [(1920, 1009), (1920, 1080), (2560, 1377), (2560, 1440), (3440, 1377), (3440, 1440), (3840, 2097), (3840, 2160)]


@pytest.mark.parametrize("word", ["Wave", "eva"])
@pytest.mark.parametrize("size", [(958, 599), (960, 1017), (1280, 697), *LARGE], ids=lambda s: "%dx%d" % s)
def test_wave_counter_as_it_is_in_that_window(size, word):
    """The larger the window, the thinner the edge of the letters is next to them, and the further up they are. In a narrow
    one they are smaller. Matches in 2560x1440 began 15 seconds late, because the counter couldn't be read there."""
    read = [(text, WaveReader().read(shapes.window(*size, f"{word} {text}", BRIGHT)))
            for text in (*(f"{wave}/15" for wave in range(16)), "7/∞", "26/∞", "134/∞", "150/∞", "189/∞")]
    assert [got for got in read if got[1] != _counter(got[0])] == []


def test_wave_counter_when_the_window_changes():
    """In a large one it is larger, compared with the window. In the size it had before, 15/15 is 5/1 between two letters that
    can't be read."""
    one, read = WaveReader(), []
    for size in ((800, 599), *LARGE):
        for wave in (15, 12, 10):
            assert one.read(shapes.window(800, 599, "eva 7/15", BRIGHT)) == (7, 15)
            read.append((size, wave, one.read(shapes.window(*size, f"eva {wave}/15", BRIGHT))))
    assert [got for got in read if got[2] != (got[1], 15)] == []


@pytest.mark.parametrize("word", ["Wave", "eva"])
@pytest.mark.parametrize("size", [(958, 599), (1280, 720), (1920, 1080), (2560, 1440)], ids=lambda s: "%dx%d" % s)
def test_a_part_of_the_wave_counter_is_no_other_number(size, word):
    """Something plain in front of a digit looks like no digit, but 3/15 instead of 13/15 would be a new match."""
    digit = len(word) + 1
    for text in ("13/15", "15/15", "150/∞", "112/∞"):
        for hidden in ((-99, digit), (digit, digit), (digit, digit + 1), (digit + len(text) - 1, 99)):
            got = WaveReader().read(shapes.window(*size, f"{word} {text}", BRIGHT, hidden=hidden))
            assert got is None, (text, hidden, got)


def _in_front_of_a_window(text, begins, size=(1280, 720)):
    """That counter in front of a wall in which a bright window with dark bars begins, so many letters after its text does."""
    (w, h), behind = size, np.full((size[1], size[0], 3), (88, 78, 104), np.uint8)
    letter = min(0.0277 * (h - 58), 0.0232 * w)
    left = round(w / 2 + (begins - len(text) / 2) * letter)
    behind[:, left:left + 90] = 214, 221, 236
    for x in range(left - 3, left + 90, 24):
        behind[:, x:x + 3] = 70, 60, 50
    behind[14::26, left:left + 90] = behind[15::26, left:left + 90] = 70, 60, 50
    return shapes.window(w, h, text, behind)


@pytest.mark.parametrize("size", [(1280, 720), (958, 599)], ids=lambda s: "%dx%d" % s)
@pytest.mark.parametrize("word", ["eva", "evae", "evaeva"])
def test_a_window_behind_the_space_is_no_digit(word, size):
    """On a phone in Portuguese the window of a house was behind "Onda 25/∞", and the space in it looked a little like a digit. So the app
    thought for a whole match that this was wave 1. The word is as long as it was then, so there can't be one more digit."""
    wrong = []
    for text in ("25/∞", "125/∞", "7/15", "12/15"):
        first = f"1/{text.split('/')[1]}"
        for begins in np.arange(len(word) - 0.5, len(word) + 1.5, 0.1):
            one = WaveReader()
            assert one.read(shapes.window(*size, f"{word} {first}", BRIGHT)) == _counter(first)
            got = one.read(_in_front_of_a_window(f"{word} {text}", begins, size))
            wrong += [(text, round(float(begins), 1), got)] if got != _counter(text) else []
    assert wrong == []


@pytest.mark.parametrize("text", ["113/∞", "13/15", "15/15", "10/15"])
def test_a_digit_that_is_hard_to_read_is_not_left_out(text):
    """Also when it knows how long the word is: 13 instead of 113 would be a new match."""
    one, read = WaveReader(), set()
    for strong in np.arange(0.1, 1, 0.05):
        for k in (0, len(text) - 1):
            assert one.read(shapes.window(1280, 720, "eva 1/" + text.split("/")[1], BRIGHT)) == _counter("1/" + text.split("/")[1])
            img, size = shapes.window(1280, 720, f"eva {text}", BRIGHT), 0.0277 * (720 - 58)
            x = round(640 + (4 + k - (4 + len(text)) / 2) * size)
            part = img[70:105, x:x + round(size)]
            part[:] = part * (1 - strong) + strong * 150
            read.add(one.read(img))
    assert read == {_counter(text), None}


def test_the_health_of_the_base_is_no_wave_counter():
    """That is "100/100", in the same letters, and in the middle, too."""
    for text in ("100/100", "72/100", "9/100"):
        img = np.full((720, 1280, 3), (58, 46, 40), np.uint8)
        for c, x in shapes._places(text):
            letter, where = shapes._letters()[c]
            img[75:102, x:x + 24][where] = letter[where]
        assert WaveReader().read(img) is None, text


def test_wave_counter_on_a_night():
    assert waves.read(cv2.imread(str(SCREENS / "match_night_15x.jpg"))) == (4, 15)
    assert waves.read(cv2.imread(str(SCREENS / "match_night_1x.jpg"))) == (0, 15)


@pytest.mark.parametrize("path", [p for p in sorted(SCREENS.glob("*.jpg")) if "night" not in p.stem], ids=lambda p: p.stem)
def test_no_wave_counter_on_other_screens(path):
    assert waves.read(cv2.imread(str(path))) is None


CARDS = {"17609d4": (911, 205), "950882": (916, 205), "1cd053a": (845, 161), "2dd06fa": (446, 158),       # by eye
         "2770a74": (1089, 176), "1c90a22": (1039, 203), "2f70978": (1012, 230), "6b09e8": (1090, 206)}


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
def test_reads_an_open_unit_card(path):
    """Eight of the saved frames have a unit's card open. All of them are at their highest level."""
    got, want = unit_card(cv2.imread(str(path))), CARDS.get(path.stem.split("_")[1])
    if want is None:
        assert got is None
    else:
        assert abs(got.sell[0] - want[0]) <= 3 and abs(got.sell[1] - want[1]) <= 2 and got.most and got.price == 0


@pytest.mark.parametrize("x, y", [(549, 144), (396, 148), (676, 134), (172, 190)])
def test_reads_a_unit_card_beside_something_in_its_colours(x, y):
    """There are green and red lines on that wall, and they end right at the card."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_e10b9e.png"))
    img[y:y + 42, x:x + 80] = cv2.imread(str(ROOT / "tests" / "frames" / "match_17609d4.png"))[174:216, 850:930]
    got = unit_card(img)
    assert abs(got.sell[0] - x - 61) <= 3 and abs(got.sell[1] - y - 31) <= 2 and got.most


@pytest.mark.parametrize("size", [0.832, 0.75, 0.667])
@pytest.mark.parametrize("name", CARDS)
def test_reads_an_open_unit_card_in_a_small_window(name, size):
    img, (x, y) = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png")), CARDS[name]
    got = unit_card(cv2.resize(img, None, fx=size, fy=size, interpolation=cv2.INTER_AREA))
    assert abs(got.sell[0] / size - x) <= 4 and abs(got.sell[1] / size - y) <= 3 and got.most


@pytest.mark.parametrize("path", sorted(SCREENS.glob("*.jpg")), ids=lambda p: p.stem)
def test_no_unit_card_on_other_screens(path):
    assert unit_card(cv2.imread(str(path))) is None


@pytest.mark.parametrize("size", [0.75, 1.5, 3])
@pytest.mark.parametrize("name", sorted(set(CARDS) - {"2dd06fa"}))
def test_reads_unit_cards_at_other_sizes(name, size):
    """The card is bigger the closer the camera is."""
    x, y = CARDS[name]
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))[y - 40:y + 10, x - 75:x + 25]
    scene = np.full((720, 1280, 3), 70, np.uint8)
    card = cv2.resize(img, None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_LINEAR)
    scene[100:100 + card.shape[0], 300:300 + card.shape[1]] = card
    got = unit_card(scene)
    x, y = got.sell
    assert abs(x - (300 + 75 * size)) <= 3 * size and abs(y - (100 + 40 * size)) <= 2 * size and got.most


@pytest.mark.parametrize("path", sorted((ROOT / "tests" / "unit_cards").glob("*.png")), ids=lambda p: p.stem)
@pytest.mark.parametrize("size", [0.8, 1, 1.7])
def test_tells_from_a_unit_card_whether_there_is_an_upgrade_and_how_long_its_price_is(path, size):
    """The bottom of real cards, seen from near and far. With the last digit wiped out it is a shorter price."""
    card, price = cv2.imread(str(path)), path.stem.split("_")[0]
    pictures = [(card, 0 if price == "max" else 10 ** (len(price) - 1))]
    if price == "1200":
        shorter = card.copy()
        shorter[14:31, 55:73] = shorter[15, 60]
        pictures.append((shorter, 100))
    for picture, least in pictures:
        picture = cv2.resize(picture, None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_CUBIC)
        h, w = picture.shape[:2]
        scene = np.full((720, 1280, 3), 70, np.uint8)
        scene[200:200 + h, 400:400 + w] = picture
        got = unit_card(scene)
        assert (got.most, got.price) == (price == "max", int(price) if got.exact else least)
        assert not (got.exact and least == 100), "a digit is gone there"
        assert got.exact or (size, least) != (1, 1000) or price not in ("1200", "2200"), "that is clear enough to read all of it"
        assert got.sell[0] == pytest.approx(400 + 0.79 * w, abs=0.05 * w) and got.sell[1] == pytest.approx(200 + 0.58 * h, abs=0.1 * h)


UPGRADES = (40000, 20000, 16000, 10000, 100000, 2200, 100000, 14000, 13500, 12000, 1250, 1400, 1200, 30000, 1400, 1600, 29000, 17500, 45000, 1700,
          7000, 70000, 2200, 22000, 40000, 25000, 5000, 1750, 1400, 800, 30000)
BLURRED = 2000, 2000, 11000, 31000, 800, 1700, 10000, 1400, 1400              # these are too small or too blurred to be sure


def test_reads_to_the_dollar_what_the_next_level_costs():
    """The buttons of real cards on PCs and phones, side by side: 31 clear ones, 9 that are small or blurred, and 12 that say MAX. A tester's
    app only counted the digits. So $1,200 was "$1,000 or more", and it tried that again and again without the money for it."""
    strip = cv2.imread(str(ROOT / "tests" / "prices" / "upgrades.png"))
    gone = (strip == (255, 0, 255)).all(axis=2)
    buttons = [strip[:np.count_nonzero(~gone[:, x0]), x0:x1] for x0, x1 in _runs(~gone.all(axis=0))]
    assert len(buttons) == len(UPGRADES) + len(BLURRED) + 12
    read = [exact_price(button) for button in buttons]
    assert read[:len(UPGRADES)] == list(UPGRADES)
    assert all(got in (0, price) for got, price in zip(read[len(UPGRADES):], BLURRED)), read[len(UPGRADES):]
    assert not any(read[len(UPGRADES) + len(BLURRED):])


def test_a_price_with_something_in_front_of_it_is_not_read():
    """A digit less, or another one, would be a price it doesn't have."""
    strip = cv2.imread(str(ROOT / "tests" / "prices" / "upgrades.png"))
    button = strip[:94, :133]
    assert exact_price(button) == 40000
    for x in range(20, 112, 4):
        behind = button.copy()
        behind[45:75, x:x + 12] = 0                      # as wide as a digit
        assert exact_price(behind) in (0, 40000), x


@pytest.mark.parametrize("high", range(4, 12))
def test_a_card_that_is_only_coming_up_says_nothing_else_yet(high):
    """It grows out of its unit. A tester's app read one whose buttons were 13 wide and 4 high, and there was nothing on them to compare."""
    scene, wide = np.full((552, 943, 3), 70, np.uint8), 3 * high + 1
    for i, colour in enumerate([(30, 230, 30), (250, 160, 20), (30, 30, 230)]):
        x = 400 + i * (wide + 2)
        cv2.rectangle(scene, (x, 300), (x + wide - 1, 300 + high - 1), colour, 1)
    card = unit_card(scene)
    assert card.green.shape[:2] == (high, wide)
    assert not says_else(card, scene) and not says_else(card, np.roll(scene, (2, 2), (0, 1)))


@pytest.mark.parametrize("size", [0.5, 0.8, 1, 1.7])
def test_sees_that_a_card_says_another_price(size):
    """In 1,049 pictures of the game nothing on that button changed as long as nobody bought a level, and after 22 of 23 levels it did."""
    card = cv2.imread(str(ROOT / "tests" / "unit_cards" / "1800.png"))
    other = card.copy()                                  # its 8 and the 0 after that change places
    other[13:32, 50:60], other[13:32, 61:71] = card[13:32, 61:71], card[13:32, 50:60]

    def scene(card, light=1.0):
        part = cv2.resize(card, None, fx=size, fy=size, interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_CUBIC)
        out = np.full((720, 1280, 3), 70, np.uint8)
        out[200:200 + part.shape[0], 400:400 + part.shape[1]] = part * light
        return out
    before = unit_card(scene(card))
    assert says_else(before, scene(other)) and says_else(before, scene(other, 0.6))
    assert not says_else(before, scene(card)) and not says_else(before, scene(card, 0.6))         # it only got darker
    assert not says_else(before, np.full((720, 1280, 3), 70, np.uint8)), "it is closed"
    said = scene(card)
    cv2.line(said, (400, 200 + round(20 * size)), (400 + round(110 * size), 200 + round(26 * size)), (20, 10, 245), max(1, round(5 * size)))
    assert unit_card(said) and not says_else(before, said), "the game writes something across it in red"
    for dx, dy in [(1, 0), (0, -1), (-2, 1), (2, 2)]:
        moved, news = np.roll(scene(card), (dy, dx), (0, 1)), np.roll(scene(other), (dy, dx), (0, 1))
        assert unit_card(moved) and not says_else(before, moved), "it only came to rest a bit further on"
        assert says_else(before, news)
    left, smaller = (400 + round(30 * size), 720), (700, 230)                  # the window has got smaller meanwhile, or cuts it off
    for w, h in (left, smaller):
        assert says_else(before, scene(other)[:h, :w]) in (True, False)
    cut = unit_card(scene(card)[:, :400 + round(290 * size)])
    assert cut is None or says_else(cut, scene(other)[:, :400 + round(290 * size)]) in (True, False)


@pytest.mark.parametrize("name", ["1200", "1800", "10000", "max"])
def test_reads_a_unit_card_that_the_picture_cuts_off(name):
    """Next to the right edge its Sell button is outside."""
    card = cv2.imread(str(ROOT / "tests" / "unit_cards" / f"{name}.png"))
    w = round(0.8 * card.shape[1])
    scene = np.full((720, 1280, 3), 70, np.uint8)
    scene[200:200 + card.shape[0], 1280 - w:] = card[:, :w]
    got = unit_card(scene)
    assert (got.sell, got.most, got.price) == (None, name == "max", 0 if name == "max" else int(name) if got.exact else 10 ** (len(name) - 1))


def test_specks_of_the_three_colours_are_no_card():
    """Fairy lights, say. This is a blue line with a bit hanging down from it, between a green speck and a red one."""
    img = np.zeros((40, 60, 3), np.uint8)
    img[10, 14:32] = img[10:14, 20:23] = 200, 130, 0
    img[10:14, 17:20], img[10:14, 23:26] = (0, 200, 0), (0, 0, 200)
    assert unit_card(img) is None


@pytest.mark.parametrize("name", ["1200", "max"])
@pytest.mark.parametrize("size", [(800, 599), (1280, 720), (2560, 1411)], ids=str)
def test_a_floor_that_shines_blue_is_no_card(size, name):
    """In the light of the units there. It is as wide as the picture, so the green and the red button could only be outside of that. Every
    unit seemed to have a card like that, which didn't close: nothing got sold, and hardly anything better."""
    img = np.full((size[1], size[0], 3), 30, np.uint8)
    top, thick = round(0.46 * size[1]), max(2, size[1] // 200)
    cv2.rectangle(img, (0, top), (size[0] - 1, size[1] - 1), (160, 100, 20), thick)
    assert unit_card(img) is None
    card = cv2.imread(str(ROOT / "tests" / "unit_cards" / f"{name}.png"))
    at = round(0.6 * size[1])
    img[at:at + card.shape[0], 300:300 + card.shape[1]] = card
    assert unit_card(img).most == (name == "max"), "and it sees the one that is open there"


@pytest.mark.parametrize("high", [6, 9, 13, 20])
@pytest.mark.parametrize("size", [(800, 599), (958, 599), (1280, 720), (1536, 953), (1920, 1080)], ids=str)
def test_the_games_feedback_button_beside_something_blue_is_no_card(size, high):
    """It has a green frame, too, and is so near to the right edge that the red button could only be outside of the picture. Any blue wall behind
    it made a card out of that, which didn't close: whole runs on Endless ended with nothing sold."""
    (w, h), k = size, size[1] / 720
    img = np.full((h, w, 3), 30, np.uint8)
    at = lambda x, y: (w - round((1280 - x) * k), round(y * k))
    for wide in 9, 10, 11:
        cv2.rectangle(img, at(1124, 13), at(1279 - wide, 44), (60, 250, 90), max(2, round(3 * k)))
        cv2.rectangle(img, at(1280 - wide, 45 - high), (w - 1, at(0, 44)[1]), (110, 90, 0), -1)
        assert unit_card(img) is None


@pytest.mark.parametrize("wide, high", [(10, 6), (14, 10), (25, 15), (26, 14), (33, 16), (48, 15)])
@pytest.mark.parametrize("size", [(800, 599), (1280, 720), (1920, 1080)], ids=str)
def test_something_blue_at_the_left_edge_beside_a_red_curtain_is_no_card(size, wide, high):
    """There it is the green button that could only be outside."""
    (w, h), k = size, size[1] / 720
    img = np.full((h, w, 3), 90, np.uint8)
    top, wide, high = h // 2, max(10, round(wide * k)), max(4, round(high * k))
    img[top - 60:top + 60, wide + round(4 * k):wide + round(120 * k)] = 30, 25, 130
    img[top:top + high, :wide] = 250, 160, 20
    assert unit_card(img) is None


@pytest.mark.parametrize("seen", [0.4, 0.55, 0.7, 0.9])
@pytest.mark.parametrize("name", ["1200", "1800", "10000", "max"])
def test_reads_a_card_that_the_edge_cuts_through(name, seen):
    """seen: so much of its blue button is left. It took what was left for all of it, and that mostly read as MAX: such a unit got no more levels."""
    row = cv2.imread(str(ROOT / "tests" / "unit_cards" / f"{name}.png"))
    img = np.full((720, 1280, 3), 70, np.uint8)
    img[300:300 + row.shape[0], 500:500 + row.shape[1]] = row
    whole = unit_card(img)
    _, x, _, _, w, _ = whole.buttons
    card = unit_card(img[:, :x + round(seen * w)])
    assert (card.most, card.price, card.aside, card.sell) == (whole.most, whole.price, False, None)
    assert max(abs(a - b) for a, b in zip(card.buttons, whole.buttons)) <= 3
    off = x + w - round(seen * w)
    card = unit_card(img[:, off:])
    assert (card.most, card.price, card.aside, card.upgrade) == (False, 0, False, None) and abs(card.sell[0] + off - whole.sell[0]) <= 3
    assert max(abs(a + b - c) for a, b, c in zip(card.buttons, (off, off, off, 0, 0, 0), whole.buttons)) <= 3


@pytest.mark.parametrize("off", [0, -20, 20], ids=["whole", "cut on the left", "cut on the right"])
def test_leaves_out_what_only_looks_like_a_card(off):
    """It says where that is, and is asked with the same place then."""
    row = cv2.imread(str(ROOT / "tests" / "unit_cards" / "1200.png"))
    img = np.full((720, 1280, 3), 70, np.uint8)
    img[300:300 + row.shape[0], 500:500 + row.shape[1]] = row
    _, x, _, _, w, _ = unit_card(img).buttons
    img = img if not off else img[:, x - off:] if off < 0 else img[:, :x + w - off]
    card = unit_card(img)
    assert card and unit_card(img, (card.buttons[1:4:2],)) is None


@pytest.mark.parametrize("left", [False, True], ids=["right", "left"])
@pytest.mark.parametrize("many", [1, 2], ids=["one line", "two lines"])
@pytest.mark.parametrize("price", ["MAX", "$ 800", "$ 2200", "$ 10000"])
@pytest.mark.parametrize("size", [(683, 705), (801, 599), (958, 599), (1280, 720), (1366, 705), (1920, 1080), (2560, 1440), (3440, 1440)], ids=str)
def test_reads_the_card_at_the_side_of_the_screen(size, price, many, left):
    """A setting of the game moves it there from above the unit. Its buttons are nearly square, and no unit was ever sold with it."""
    img = cv2.resize(cv2.imread(str(SCREENS / "match_night_15x.jpg")), size)
    assert unit_card(img) is None
    card, (x, y), sell = shapes.side_card(*size, price, left, many)
    img[y:y + card.shape[0], x:x + card.shape[1]] = card
    got = unit_card(img)
    assert got is not None and math.dist(got.sell, sell) <= max(3, size[0] / 300)
    least = 0 if price == "MAX" else 10 ** (len(price) - 3)
    small = size[0] < 900 and many == 1 and len(price) > 6          # letters of 6 pixels. A digit less only means that it tries
    assert got.most == (price == "MAX") and got.price in ([least, least // 10] if small else [least])


@pytest.mark.parametrize("name, digits", [("1200", 4), ("1800", 4), ("1800", 3), ("10000_near", 5), ("max", 0)])
@pytest.mark.parametrize("size", [(66, 54), (88, 65), (132, 97), (176, 130), (237, 123)], ids=str)
def test_reads_real_letters_in_one_line_on_a_button_at_the_side(name, digits, size):
    """The $ is higher than the digits, so in a large window every price was MAX, and no unit got better."""
    card = cv2.imread(str(ROOT / "tests" / "unit_cards" / f"{name}.png"))
    green = (card[..., 1] > 90) & (card[..., 2] < 60)
    x, y, w, h, _ = max(cv2.connectedComponentsWithStats(green.astype(np.uint8))[2][1:].tolist(), key=lambda s: s[2] * s[3])
    edge = max(3, round(h / 6))
    text = card[y + edge:y + h - edge, x + edge:x + w - edge]
    lit = vision._lit(text)
    rows, columns = np.flatnonzero(lit.any(axis=1)), np.flatnonzero(lit.any(axis=0))
    right = columns[-1]
    if digits == 3:                                                 # without the last one
        right = columns[np.flatnonzero(np.diff(columns) > 1)[-1]]
    text = text[rows[0]:rows[-1] + 1, columns[0]:right + 1]
    (wide, high), scale = size, (0.78 if digits else 0.5) * size[0] / text.shape[1]
    text = cv2.resize(text, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    button = np.full((high, wide, 3), 14, np.uint8)
    cv2.rectangle(button, (0, 0), (wide - 1, high - 1), (16, 250, 16), 7)
    top, left = (high - text.shape[0]) // 2, (wide - text.shape[1]) // 2
    button[top:top + text.shape[0], left:left + text.shape[1]] = text
    assert vision._says_aside(button) == (not digits, digits)


@pytest.mark.parametrize("much", [0.45, 0.6, 0.72])
@pytest.mark.parametrize("price", ["MAX", "$ 800", "$ 2200", "$ 10000"])
@pytest.mark.parametrize("size", [(958, 599), (1002, 1051), (1278, 688), (1366, 705), (1920, 1061), (3440, 1369)], ids=str)
def test_a_bit_of_the_frame_is_no_price(size, price, much):
    """How thick the frame is depends on the window, and its last row can be half there. That row was taken for the last line of the
    text, one pixel high, with a hundred digits and more. No unit got better where the card said that."""
    card, _, _ = shapes.side_card(*size, price, many=2)
    img = np.pad(card, ((9, 9), (9, size[0]), (0, 0)))                     # as wide as a window: a card is only a small part of it
    x, _, _, y, w, h = unit_card(img).buttons
    button = img[y:y + h, x:x + w].copy()
    inside = np.flatnonzero(vision._lit(button).mean(axis=1) < vision.FRAMED)[-1]
    for row in inside - 2, inside - 1:
        button[row, 6:6 + round(much * w)] = 16, 250, 16
    assert vision._says_aside(button) == (price == "MAX", 0 if price == "MAX" else len(price) - 2)


def test_max_with_an_accent_is_max():
    """As a Spanish game writes it. The accent was a line above it, and what is below one was taken for a price."""
    word = np.hstack([vision.DOTS[vision.LETTERS.index(letter)] for letter in "MAXIMO"])
    word = np.vstack([np.zeros((3, word.shape[1])), word])
    word[0, 11:13] = 1                                              # two free rows, and then the letters
    for size in 1, 2, 3:
        text = np.kron(word, np.ones((size, size))) > 0
        button = np.full((54 * size, 64 * size, 3), 14, np.uint8)
        cv2.rectangle(button, (0, 0), (64 * size - 1, 54 * size - 1), (16, 250, 16), 4 * size - 1)
        top, left = 27 * size - text.shape[0] // 2, 32 * size - text.shape[1] // 2
        button[top:top + text.shape[0], left:left + text.shape[1]][text] = 16, 250, 16
        assert vision._says_aside(button) == (True, 0)


# ---------------------------------------------------------------- whose unit it is

OWNERS = "TestFox_12", "TestFox_21", "SomebodyElse", "Nobody_7", "abc", "AVeryLongName_123456"        # nobody is one of them
ABOVE = cv2.imread(str(ROOT / "tests" / "frames" / "match_17609d4.png"))[174:216, 850:930]


def _owned(img, name, near=0, left=False):
    """That picture with the card of a unit of theirs: above it if near tells how near the camera is, else at the side of the screen."""
    img, (h, w) = img.copy(), img.shape[:2]
    if near:
        shapes.owned_above(img, name, ABOVE, round(0.45 * w), round(0.5 * h), near * h / 720)
    else:
        shapes.owned(img, name, left=left)
    return img


def _whose(img):
    return vision.owner(img, unit_card(img))


@pytest.mark.parametrize("size, near, left", [
    (size, near, left) for size in [(640, 360), (801, 599), (958, 599), (1280, 720), (1366, 705), (1920, 1080), (2560, 1440), (3440, 1440)]
    for near, left in ((0, False), (0, True), (2, False), (2.6, False)) if not near or 2 <= near * size[1] / 720 <= 3.5], ids=str)
def test_reads_whose_unit_it_is(size, near, left):
    """Names can differ in a single letter. Some of those look so much alike that it doesn't say for sure that it is another one."""
    for name in OWNERS[:4]:
        letters = _whose(_owned(np.full((*size[::-1], 3), 70, np.uint8), name, near, left))
        assert vision.is_name(letters, name) is True and vision.name_in(letters) in (name, None), name
        for other in *OWNERS[:4], name[:-1] + "_", "_" + name[1:]:
            assert other == name or vision.is_name(letters, other) is False, (name, other)
        for other in name[:-1] + "z", name[:-1] + "8", name + "1", name[:-1]:
            assert not vision.is_name(letters, other), (name, other)


@pytest.mark.parametrize("left", [False, True], ids=["on the right", "on the left"])
@pytest.mark.parametrize("size", [(1366, 705), (1920, 1009), (1920, 1057), (2560, 1411), (3440, 1440)], ids=str)
def test_reads_a_name_with_all_the_letters_it_can_have(size, left):
    """With 20 of them that line filled all of the place where it looked, up to the dark edge in front of it. So an account with such a name never
    knew its own units, and in Endless it sold none of them."""
    letters = _whose(_owned(np.full((*size[::-1], 3), 70, np.uint8), OWNERS[5], 0, left))
    assert len(OWNERS[5]) == 20 and vision.is_name(letters, OWNERS[5]) is True
    assert vision.is_name(letters, "SomeOtherLongName_99") is False


@pytest.mark.parametrize("near", [0, 1, 1.5, 2, 3], ids=["at the side", "far away", "nearer", "near", "very near"])
@pytest.mark.parametrize("size", [(800, 450), (958, 599), (1280, 720), (1920, 1080)], ids=str)
def test_never_takes_its_own_unit_for_one_of_another_player(size, near):
    """Behind that line can be anything, and the wave and the money in front of it. When that makes it hard to read, it can't tell."""
    for i, path in enumerate(FRAMES[::4]):
        img = cv2.resize(cv2.imread(str(path)), size, interpolation=cv2.INTER_AREA)
        name = OWNERS[i % len(OWNERS)]
        letters = _whose(_owned(img, name, near, i % 2))
        assert vision.is_name(letters, name) is not False and vision.name_in(letters) in (name, None), path.stem
        assert not any(vision.is_name(letters, other) for other in OWNERS if other != name), path.stem


@pytest.mark.parametrize("colour", [(255, 255, 255), (60, 200, 40), (40, 40, 200), (0, 0, 0)], ids=["snow", "a tree", "red", "black"])
@pytest.mark.parametrize("near", [0, 3], ids=["at the side", "above the unit"])
def test_cannot_tell_whose_unit_it_is_when_something_is_in_front_of_the_name(near, colour):
    """Not of all of it, so some letters are still there."""
    plain = np.full((720, 1280, 3), 70, np.uint8)
    img = _owned(plain, "TestFox_12", near)
    y0, y1 = np.flatnonzero((img != plain).any(axis=(1, 2)))[[0, 0]] + (0, 24)
    x0, x1 = np.flatnonzero((img[y0:y1] != plain[y0:y1]).any(axis=(0, 2)))[[0, -1]]
    for begins, ends in ((0.55, 0.8), (0.75, 1), (0.45, 1), (0, 0.5)):          # of the whole line, and the name is the second half
        hidden = img.copy()
        hidden[y0 - 4:y1, round(x0 + begins * (x1 - x0)):round(x0 + ends * (x1 - x0)) + 1] = colour
        letters = _whose(hidden)
        assert vision.is_name(letters, "TestFox_12") is None and vision.name_in(letters) is None
        assert not vision.is_name(letters, "SomebodyElse")


@pytest.mark.parametrize("x", [-50, 1100, 1150])
def test_cannot_tell_whose_unit_it_is_when_the_name_is_cut_off(x):
    img = np.full((720, 1280, 3), 70, np.uint8)
    shapes.owned_above(img, "TestFox_12", ABOVE, x, 300, 3)
    letters = _whose(img)
    assert vision.is_name(letters, "TestFox_12") is not False and not vision.is_name(letters, "TestFox_1")


def test_a_name_that_is_not_known_yet_tells_nothing():
    letters = _whose(_owned(np.full((720, 1280, 3), 70, np.uint8), "TestFox_12"))
    assert vision.is_name(letters, "Account 1") is None and vision.is_name(letters, "") is None
    assert vision.is_name(None, "TestFox_12") is None and vision.name_in(None) is None
    assert vision.is_name(letters, "TestFox_l2") is not False           # an l looks nearly like a 1


# ---------------------------------------------------------------- the base's health, enemies, and which way the camera looks

LEFT = {1.0: "121017e 21d051a 2900a70 2f70978 35208b0 5f0708 6b09e8 950882 df0bd0", 0.9: "4740aac", 0.8: "23f0704",
        0.7: "1c90a22 29b003c 2dd06fa 780732 eb05c0", 0.3: "17609d4 1cd053a 2770a74 84005e 8c057c e10b9e"}           # read by eye


@pytest.mark.parametrize("path", FRAMES + sorted(SCREENS.glob("*")), ids=lambda p: p.stem)
def test_reads_how_much_health_the_base_has_left(path):
    real = next((left for left, names in LEFT.items() if path.stem[6:] in names.split()), None)
    real = {"match_night_1x": 1.0, "match_night_15x": 0.4}.get(path.stem, real)
    assert vision.health(cv2.imread(str(path))) == (real and pytest.approx(real, abs=0.012))


@pytest.mark.parametrize("size", [(960, 1009), (683, 697), (800, 918), (2560, 1080), (3440, 1369)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("name, real", [("match_2dd06fa", 0.7), ("match_23f0704", 0.8), ("match_17609d4", 0.3)])
def test_reads_it_in_a_window_of_any_shape(size, name, real):
    """Two of them side by side are nearly square, and there are very wide screens. The bar is as wide and high as the window makes it."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"{name}.png"))
    assert vision.health(cv2.resize(img, size, interpolation=cv2.INTER_AREA)) == pytest.approx(real, abs=0.02)


def _with_an_empty_bar(name):
    """That frame with nothing left of the green in the bar, only the black and the number."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"{name}.png"))
    h, w = img.shape[:2]
    bar = img[int(0.145 * h):int(0.215 * h), int(0.31 * w):int(0.69 * w)]
    b, g, r = (bar[:, :, i].astype(int) for i in range(3))
    bar[(g > 40) & (g - np.maximum(b, r) > 25)] = 0
    return img


@pytest.mark.parametrize("size", [(1280, 720), (960, 1009), (683, 697), (800, 918), (2560, 1080), (3440, 1369)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("name", ["match_17609d4", "match_1c90a22", "match_4740aac"])
def test_an_empty_bar_is_a_base_with_nothing_left(size, name):
    """Not one that can't be seen: else a base that goes from full to nothing has never lost any health."""
    assert vision.health(cv2.resize(_with_an_empty_bar(name), size, interpolation=cv2.INTER_AREA)) == 0.0


def test_other_black_things_are_no_empty_bar():
    img = _with_an_empty_bar("match_17609d4")
    h, w = img.shape[:2]
    for box in (0, h, 0, w), (0, h // 3, 0, w), (int(0.14 * h), int(0.21 * h), 0, w):          # a black screen, or black bands with a text
        black = img.copy()
        number = black[int(0.15 * h):int(0.2 * h), int(0.45 * w):int(0.55 * w)].copy()
        black[box[0]:box[1], box[2]:box[3]] = 0
        black[int(0.15 * h):int(0.2 * h), int(0.45 * w):int(0.55 * w)] = number
        assert vision.health(black) is None, box
    img[int(0.15 * h):int(0.2 * h), int(0.42 * w):int(0.58 * w)] = 0                           # the bar has a number on it
    assert vision.health(img) is None


def test_something_else_that_is_green_is_not_the_base():
    img = cv2.imread(str(ROOT / "tests" / "frames" / "match_21d051a.png"))
    img[57:77, 402:422] = 40, 230, 90                               # the ring round a unit you hold comes up there
    assert vision.health(img) == pytest.approx(1.0, abs=0.012)


ENEMIES = {"121017e": 2, "21d051a": 7, "23f0704": 1, "2900a70": 1, "29b003c": 1, "35208b0": 2, "6b09e8": 1, "780732": 1,
           "950882": 1}                                             # some where they can be told apart by eye, too


@pytest.mark.parametrize("name", ENEMIES)
def test_finds_the_enemies(name):
    found = vision.enemies(cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png")))
    assert len(found) == ENEMIES[name] and all(0.02 < wide < 0.1 for _, _, wide in found)


def test_knows_where_their_feet_are():
    """Read by eye: the one in front, and how far to the right and down it stands."""
    x, y, wide = max(vision.enemies(cv2.imread(str(ROOT / "tests" / "frames" / "match_35208b0.png"))), key=lambda e: e[2])
    assert (x, y) == (pytest.approx(0.872, abs=0.01), pytest.approx(0.64, abs=0.05))


@pytest.mark.parametrize("name, left, right", [("35208b0", 1062, 1171), ("6b09e8", 303, 367), ("780732", 296, 323), ("2900a70", 933, 966),
                                               ("84005e", 343, 403), ("e10b9e", 134, 206), ("df0bd0", 1036, 1071)])
def test_measures_how_wide_a_bar_is(name, left, right):
    """Read by eye. Four of them have lost some health: that part is red. How far away an enemy is depends on this."""
    img = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png"))
    found = [(round((x - wide / 2) * 1280), round((x + wide / 2) * 1280)) for x, _, wide in vision.enemies(img)]
    assert [f for f in found if abs(f[0] - left) <= 1 and abs(f[1] - right) <= 1], found


def test_tells_enemies_apart_that_walk_close_together():
    """Read by eye: the bars of all but the two on the right touch each other, or nearly."""
    found = vision.enemies(cv2.imread(str(SCREENS / "match_night_15x.jpg")))
    bars = [(327, 387), (394, 448), (452, 501), (502, 542), (572, 612)]
    got = [(round((x - wide / 2) * 1280), round((x + wide / 2) * 1280)) for x, _, wide in found]
    assert all(any(abs(a - left) <= 2 and abs(b - right) <= 2 for a, b in got) for left, right in bars), sorted(got)


@pytest.mark.parametrize("path", [p for p in sorted(SCREENS.glob("*")) if p.stem != "match_night_15x"], ids=lambda p: p.stem)
def test_no_enemies_on_other_screens(path):
    assert vision.enemies(cv2.imread(str(path))) == []


def test_an_enemy_has_a_number_in_its_bar():
    """The price on a unit's card is green on black as well, and its lines are as thin as a bar far away."""
    img = np.full((720, 1280, 3), 90, np.uint8)
    img[300:340, 600:680] = 12
    for x, wide in ((610, 7), (622, 8), (640, 6), (650, 9)):
        img[310:312, x:x + wide] = img[322:324, x:x + wide] = 0, 255, 0
    assert vision.enemies(img) == []
    img[498:505, 298:343], img[500:503, 300:341] = 10, (60, 200, 40)
    assert vision.enemies(img) == []
    img[500:503, 316:325] = 230
    (x, y, wide), = vision.enemies(img)
    assert (x * 1280, wide * 1280) == (pytest.approx(320.5, abs=1), pytest.approx(41, abs=1)) and 570 < y * 720 < 595


def test_measures_which_way_the_camera_looks_on_real_pictures():
    """From the first of three to the last one it is as far as over the one in between."""
    see = lambda name: camera.small(cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png")))
    for names in (("17609d4", "6b09e8", "950882"), ("35208b0", "780732", "8c057c"), ("17609d4", "eb05c0", "950882")):
        a, b, c = map(see, names)
        assert camera.Change(a, b).angle + camera.Change(b, c).angle == pytest.approx(camera.Change(a, c).angle, abs=1.0)
        assert abs(camera.Change(a, c).angle) > 2


def test_two_maps_are_not_the_same_place():
    here = camera.small(cv2.imread(str(SCREENS / "match_night_1x.jpg")))
    for path in FRAMES[::3]:
        there = cv2.imread(str(path))
        assert there.shape != (720, 1280, 3) or path.stem == "match_5f0708" or camera.Change(here, camera.small(there)).angle is None


def test_preview_verdict_tints():
    rng = np.random.default_rng(1)
    before = rng.integers(40, 90, (720, 1280, 3)).astype(np.uint8)
    green = before.copy()
    green[300:420, 580:700, 1] = np.clip(green[300:420, 580:700, 1].astype(int) + 60, 0, 255)
    red = before.copy()
    red[300:420, 580:700, 2] = np.clip(red[300:420, 580:700, 2].astype(int) + 60, 0, 255)
    assert preview_verdict(before, green, 640, 360, 50) == "green"
    assert preview_verdict(before, red, 640, 360, 50) == "red"
    assert preview_verdict(before, before, 640, 360, 50) is None


IN_HAND = ROOT / "tests" / "in_hand"      # cut out of real matches: the picture before, and the one after


@pytest.mark.parametrize("scale", [0.83, 1.0, 1.5])
@pytest.mark.parametrize("path", sorted(IN_HAND.glob("green_*.jpg")) + sorted(IN_HAND.glob("red_*.jpg")), ids=lambda p: p.stem)
def test_the_colour_of_a_unit_in_hand(path, scale):
    """The game paints all of it green or red. Others can stand in front of it, and then there is a red block round each of them,
    as long as a unit is in hand. Whatever else changes near it doesn't count: health bars, money, the eye of a boss."""
    before, after = (cv2.resize(one, None, fx=scale, fy=scale) for one in np.hsplit(cv2.imread(str(path)), 2))
    colour, body = in_hand(before, after, round(90 * scale), round(140 * scale), scale)
    if path.stem.startswith("green"):
        assert colour == "green" and len(body) >= 100 * scale ** 2
    else:
        assert colour != "green"


def test_a_unit_that_flies_is_in_hand_as_well():
    """A plane is a good way above the place it is held over."""
    before = np.full((720, 1280, 3), 200, np.uint8)
    for colour, painted in (("green", (30, 225, 40)), ("red", (25, 20, 235))):
        after = before.copy()
        cv2.ellipse(after, (640, 330), (45, 16), 0, 0, 360, painted, -1)
        found, body = in_hand(before, after, 640, 410, 1.0)
        assert found == colour and abs(np.median(body[:, 0]) - 330) < 4
    after = before.copy()                                # and this one isn't above it
    cv2.circle(after, (700, 330), 14, (30, 225, 40), -1)
    assert in_hand(before, after, 640, 410, 1.0)[0] is None


@pytest.mark.parametrize("scale", [0.83, 1.0, 1.5])
@pytest.mark.parametrize("path", sorted(IN_HAND.glob("down_*.jpg")) + sorted(IN_HAND.glob("refused_*.jpg")), ids=lambda p: p.stem)
def test_what_came_of_the_click(path, scale):
    """Either the unit stands where it was held, or nothing does. There can be a fight, a red block, or something the game says."""
    before, held, after = (cv2.resize(one, None, fx=scale, fy=scale) for one in np.hsplit(cv2.imread(str(path)), 3))
    body = in_hand(before, held, round(90 * scale), round(140 * scale), scale)[1]
    assert is_there(before, after, body) == path.stem.startswith("down")
    assert not is_there(before, held, body)              # it is still in hand


@pytest.mark.parametrize("scale, wide", [(0.83, 1280), (1.0, 1280), (1.5, 1280), (0.83, 960)], ids=["0.83", "1.0", "1.5", "4:3"])
@pytest.mark.parametrize("path", sorted(IN_HAND.glob("said_*.jpg")), ids=lambda p: p.stem)
def test_the_game_says_when_a_unit_is_at_its_limit(path, scale, wide):
    """In red letters below the money. It says other things there as well, and those can still be fading away."""
    shown = []
    for part in np.vsplit(cv2.imread(str(path)), 2):
        img = np.full((720, 1280, 3), 90, np.uint8)
        img[140:250, 200:1080] = part
        img = img[:, (1280 - wide) // 2:(1280 + wide) // 2]
        shown.append(cv2.resize(img, None, fx=scale, fy=scale))
    assert no_more(*shown) == path.stem.startswith("said_at_the_limit")


def _snow(img, rng, flakes, size=4):
    """White flakes in front of the picture, somewhere else each time."""
    h, w = img.shape[:2]
    for x, y, r, a in zip(rng.integers(0, w, flakes), rng.integers(0, h, flakes), rng.uniform(1, size, flakes), rng.uniform(0.5, 1, flakes)):
        spot = img[max(0, y - round(r)):y + round(r) + 1, max(0, x - round(r)):x + round(r) + 1]
        spot[:] = (spot * (1 - a) + 255 * a).astype(np.uint8)
    return img


def test_a_preview_on_snow():
    """The floors of the Christmas maps are white, and flakes fall in front of them."""
    rng = np.random.default_rng(1)
    before = rng.integers(225, 256, (720, 1280, 3)).astype(np.uint8)
    for name, colour in (("green", (0, 255, 0)), ("red", (0, 0, 255)), (None, None)):
        after = before.copy()
        if name:
            after[300:420, 580:700] = (0.6 * after[300:420, 580:700] + 0.4 * np.array(colour)).astype(np.uint8)
        assert preview_verdict(_snow(before.copy(), rng, 1500), _snow(after, rng, 1500), 640, 360, 50) == name


@pytest.mark.parametrize("path", FRAMES, ids=lambda p: p.stem)
def test_reads_the_wave_and_the_money_in_front_of_snow(path):
    """Everything white but the bar between the two, and the letters with their black outline."""
    frame = cv2.imread(str(path))
    others = [(816, 638), (1000, 700), (1600, 900), (1920, 1080)] if frame.shape[1] == 1280 else []
    for w, h in (frame.shape[1::-1], *others):
        img = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA if w < 1280 else cv2.INTER_LINEAR)
        wave, money = waves.read(img), reader.read(img)
        text = cv2.bitwise_or(cv2.inRange(img, (201,) * 3, (255,) * 3) // 255, green_text(img))
        dark = cv2.dilate(text, np.ones((3, 3), np.uint8), iterations=-(-h // 240)) == 0
        dark[int(0.148 * h):int(0.205 * h), int(0.28 * w):int(0.72 * w)] = False
        img[dark] = 250
        assert (waves.read(img), reader.read(img)) == (wave, money), (w, h)


@pytest.mark.parametrize("flakes", [0, 400, 800, 1500])
def test_finds_the_path_in_falling_snow(flakes):
    rng, heat = np.random.default_rng(1), PathHeat()
    base = cv2.imread(str(SCREENS / "match_night_15x.jpg"))
    for t in range(40):
        f = base.copy()
        for k in range(6):                                  # enemies walking along y = 0.7
            x = 250 + (t * 17 + k * 125) % 750
            f[476:532, x - 14:x + 14] = 40, 90, 160
        heat.add(_snow(f, rng, flakes))
    assert heat.score(0.5, 0.7) > 1.3 * heat.score(0.5, 0.15) > 0 or heat.score(0.5, 0.7) > 0 == heat.score(0.5, 0.15)


@pytest.mark.parametrize("far", [40, 120])
def test_a_moving_camera_is_no_path(far):
    base, heat = cv2.imread(str(SCREENS / "match_night_15x.jpg")), PathHeat()
    for t in range(6):
        heat.add(np.roll(base, t * far, axis=1))
    assert heat.heat is None


@pytest.mark.parametrize("x, y", [(640, 80), (640, 112), (640, 165), (640, 660), (46, 575), (1200, 30), (640, 400)],
                         ids=["wave", "base", "money", "hotbar", "speed", "corner", "you"])
def test_what_moves_there_is_no_enemy(x, y):
    heat, base = PathHeat(), np.full((720, 1280, 3), 60, np.uint8)
    for i in range(10):
        f = base.copy()
        f[y - 12:y + 12, x - 25:x + 25] = 220 * (i % 2)
        heat.add(f)
    assert heat.heat.sum() == 0


def test_path_heat_prefers_motion():
    heat = PathHeat()
    base = np.full((720, 1280, 3), 60, np.uint8)
    for i in range(10):
        f = base.copy()
        x = 100 + i * 100
        f[500:540, x:x + 40] = 220          # something walking along y ~ 0.72
        heat.add(f)
    assert heat.score(0.5, 0.72) > heat.score(0.5, 0.2)


# ---------------------------------------------------------------- how far the camera looks down
@pytest.mark.parametrize("size", [(1280, 720), (801, 599), (1920, 1009), (3440, 1369)], ids=str)
@pytest.mark.parametrize("down, back", [(18, 19), (21, 13), (24, 16), (27, 19), (30, 13)], ids=lambda v: str(v))
def test_reads_how_far_the_camera_looks_down(size, down, back):
    """The game picks that anew for every match. What stands upright shows it."""
    world = Practice([[at(-45, 45), at(-15, 20), at(40, 24)]], size=size, down=down, back=back)
    for world.yaw in -14, 0, 100:
        read = camera.tilt(camera.upright(world.frame()))
        assert read is not None and abs(read - down) <= 1, (world.yaw, read)


def test_several_looks_at_it_count_together():
    world = Practice([[at(-45, 45), at(-15, 20), at(40, 24)]], down=19)
    looks = [camera.upright(world.frame()) for world.yaw in (0, 72)]
    assert abs(camera.tilt(sum(looks)) - 19) <= 1


MATCHES = [*FRAMES, *sorted(SCREENS.glob("match_night_*.jpg")), *sorted((ROOT / "tests" / "path").glob("endless_[ac].png"))]


@pytest.mark.parametrize("path", MATCHES, ids=lambda p: p.stem)
def test_every_real_match_shows_how_far_it_looks_down(path):
    """The game picks 18 to 30 degrees."""
    assert 18 <= camera.tilt(camera.upright(cv2.imread(str(path)))) <= 30


def test_one_or_two_lines_do_not_tell_how_far_it_looks_down():
    """Both sides of one white line on the floor seemed to stand upright, and nothing else said anything. The first picture is a real one,
    and it looks down 26 degrees there, not 31.5. The other one has a single door in it, 18 degrees and not 22.5."""
    assert camera.tilt(camera.upright(cv2.imread(str(ROOT / "tests" / "path" / "endless_b.png")))) is None
    world = Practice([[(30, 50), (-13, 25), (-36, 52)]], down=18, drawn=(14, 10, 30), on=(30, 21, 17))
    world.doors = 2
    assert camera.tilt(camera.upright(world.frame())) is None


@pytest.mark.parametrize("down", [12, 38])
def test_does_not_believe_what_the_game_never_does(down):
    world = Practice([[at(-45, 45), at(-15, 20), at(40, 24)]], down=down)
    assert camera.tilt(camera.upright(world.frame())) is None


@pytest.mark.parametrize("what", ["nothing", "noise", "a page"])
def test_does_not_guess_how_far_it_looks_down(what):
    img = {"nothing": lambda: np.full((720, 1280, 3), 60, np.uint8),
           "noise": lambda: np.random.default_rng(3).integers(0, 255, (720, 1280, 3)).astype(np.uint8),
           "a page": lambda: cv2.imread(str(SCREENS / "choose_1.jpg"))}[what]()
    assert camera.tilt(camera.upright(img)) is None


# ---------------------------------------------------------------- what an open card says the unit does

OPEN = {name: cv2.imread(str(ROOT / "tests" / "open_cards" / f"{name}.png")) for name in ("booster", "hits")}


def _opened(card, size, near, behind=None):
    """That card above a unit in a window of this size. near: how much larger it is than in the picture, by how near the camera is."""
    img = np.full((*size[::-1], 3), 70, np.uint8) if behind is None else cv2.resize(behind, size, interpolation=cv2.INTER_AREA)
    card = cv2.resize(card, None, fx=near, fy=near, interpolation=cv2.INTER_AREA if near < 1 else cv2.INTER_CUBIC)
    y, x = round(0.3 * size[1]), round(0.3 * size[0])
    img[y:y + card.shape[0], x:x + card.shape[1]] = card
    return img


def _only_boosts(img):
    return vision.only_boosts(img, unit_card(img))


@pytest.mark.parametrize("size, near", [((801, 599), 0.75), ((801, 599), 1), ((958, 599), 1.2), ((1280, 720), 1), ((1366, 705), 1.4),
                                        ((1920, 1009), 0.85), ((1920, 1009), 2)], ids=str)
@pytest.mark.parametrize("name", OPEN)
def test_reads_on_an_open_card_whether_a_unit_only_makes_others_stronger(name, size, near):
    for behind in None, cv2.imread(str(FRAMES[3])):
        assert _only_boosts(_opened(OPEN[name], size, near, behind)) is (name == "booster")


@pytest.mark.parametrize("name", OPEN)
def test_reads_that_on_a_card_at_the_side_of_the_screen(name):
    """The same lines, as wide as they can be there."""
    img = np.full((720, 1280, 3), 70, np.uint8)
    card, (x, y), _ = shapes.side_card(1280, 720)
    high, wide = card.shape[:2]
    for n, top in enumerate((28, 40, 52, 63)):
        line = OPEN[name][top:top + 11, 20:192]
        line = cv2.resize(line, None, fx=0.76 * wide / 172, fy=0.76 * wide / 172, interpolation=cv2.INTER_CUBIC)
        down, right = round((0.29 + 0.1 * n) * high), round(0.12 * wide)
        card[down:down + line.shape[0], right:right + line.shape[1]] = line
    img[y:y + card.shape[0], x:x + card.shape[1]] = card
    assert unit_card(img).aside and _only_boosts(img) is (name == "booster")


@pytest.mark.parametrize("name", OPEN)
def test_cannot_tell_what_a_unit_does_when_its_card_is_not_all_there(name):
    """Its lines can come up late, something can be in front of them, and next to an edge some of it is outside."""
    black, w = OPEN[name].copy(), OPEN[name].shape[1]
    black[24:75, 16:204] = 8
    assert _only_boosts(_opened(black, (1280, 720), 1)) is None
    for top in 28, 40, 52, 63:                           # without one of its lines it is no normal one
        less = OPEN[name].copy()
        less[top:top + 11, 16:204] = 8
        assert _only_boosts(_opened(less, (1280, 720), 1)) in ((None, True) if name == "booster" else (None,)), top
    words = OPEN[name].copy()
    words[24:75, 60:120] = 20, 20, 230
    assert _only_boosts(_opened(words, (1280, 720), 1)) is None
    assert _only_boosts(_opened(OPEN[name], (1280, 720), 0.45)) is None
    img = np.full((720, 1280, 3), 70, np.uint8)
    img[:109 - 40, 300:300 + w] = OPEN[name][40:]
    assert unit_card(img) and _only_boosts(img) is None


@pytest.mark.parametrize("wide", [1, 3, 8, 30, 170])
def test_specks_and_bars_on_a_card_say_nothing(wide):
    card = OPEN["booster"].copy()
    card[24:75, 16:204] = 8
    for top in 29, 41, 53, 65:
        card[top:top + 5, 24:24 + wide] = 230
    assert _only_boosts(_opened(card, (1280, 720), 1)) is None


@pytest.mark.parametrize("word", ["BURST", "BONUS", "BLAST", "TOTAL", "BOOST"])
def test_another_word_than_boost_is_not_taken_for_it(word):
    """Nearly all of the line is the same then."""
    card = OPEN["hits"].copy()
    line = cv2.resize(vision._words(f"DAMAGE {word}:", 1.17, 1), None, fx=1.17 / 4, fy=1 / 4, interpolation=cv2.INTER_AREA)
    card[26:39, 16:204] = 8
    card[29:29 + line.shape[0], 24:24 + line.shape[1], 2] = 8 + 200 * line
    assert _only_boosts(_opened(card, (1280, 720), 1)) is (True if word == "BOOST" else None)


def test_never_takes_the_unit_of_a_saved_picture_for_one_that_only_boosts():
    """Those cards are too small to be read, or only the bottom of them is there."""
    for path in *FRAMES, *sorted((ROOT / "tests" / "unit_cards").glob("*.png")):
        img = cv2.imread(str(path))
        if path not in FRAMES:
            img = np.pad(img, ((200, 200), (300, 300), (0, 0)), constant_values=70)
        for size in 1, 2:
            big = cv2.resize(img, None, fx=size, fy=size, interpolation=cv2.INTER_CUBIC)
            assert unit_card(big) is None or not _only_boosts(big), path.stem


# ---------------------------------------------------------------- pictures of units it has learned about

def _hotbar():
    return cv2.imread(str(ROOT / "tests" / "frames" / "match_5f0708.png"))


def test_remembers_the_picture_of_a_unit_that_only_makes_others_stronger(tmp_path):
    folder, img = tmp_path / "boosters", _hotbar()
    first = PriceReader(folder)
    before = first.boosters(img)
    slot = next(key for key, it in before.items() if it is False)
    assert not folder.exists() and first.learn(img, slot) and first.boosters(img) == {**before, slot: True}
    assert first.learn(img, slot) and len(list(folder.iterdir())) == 1                  # it knows that one by now
    assert PriceReader(folder).boosters(img) == {**before, slot: True}                  # and so it does the next time
    assert PriceReader().boosters(img) == before
    first.forget(img, slot)
    assert first.boosters(img) == before == PriceReader(folder).boosters(img) and not list(folder.iterdir())


def test_a_unit_it_knew_anyway_is_neither_saved_nor_forgotten(tmp_path):
    img, reader = _hotbar(), PriceReader(tmp_path / "boosters")
    slot = next(key for key, it in reader.boosters(img).items() if it)
    assert reader.learn(img, slot) and not (tmp_path / "boosters").exists()
    reader.forget(img, slot)
    assert reader.boosters(img)[slot]


def test_does_not_remember_what_is_in_front_of_all_the_cards(tmp_path):
    img, reader = _hotbar(), PriceReader(tmp_path / "boosters")
    low, row = reader.cards(img)
    top = len(img) - len(low)
    for n, (x, y, w, h) in enumerate(row.values()):
        img[top + y - round(0.7 * w):top + y - 2, x:x + w] = np.linspace(0, 200, w)[None, :, None] if n < 2 else 2
    slots = list(row)
    assert not reader.learn(img, slots[0]) and not reader.learn(img, slots[3]) and not reader.learn(img, "9")
    assert not (tmp_path / "boosters").exists() and len(reader.known) == len(PriceReader().known)


def test_only_so_many_pictures_are_kept_and_broken_ones_do_no_harm(tmp_path):
    for i in range(20):
        cv2.imwrite(str(tmp_path / f"{i:02}.png"), np.random.default_rng(i).integers(0, 255, (24, 36, 3), np.uint8))
    assert len(PriceReader(tmp_path).learned) == vision.KEPT == 12
    (tmp_path / "00.png").write_bytes(b""), (tmp_path / "01.png").write_bytes(b"no picture")
    cv2.imwrite(str(tmp_path / "02.png"), np.zeros((9, 9, 3), np.uint8))
    img, reader = _hotbar(), PriceReader(tmp_path)
    assert len(reader.learned) == 9 and reader.learn(img, "1") and len(list(tmp_path.iterdir())) == 20 and reader.boosters(img)["1"]


def _windows(img):
    """The same in windows of 20 sizes."""
    return [cv2.resize(img, (w, round(w * 9 / 16)), interpolation=cv2.INTER_AREA) for w in range(900, 1280, 19)]


def test_the_picture_of_a_unit_is_saved_once_for_all_the_windows(tmp_path):
    """Each has its own reader, and in a window of another size the picture is a slightly different one."""
    sizes = _windows(_hotbar())
    readers = [PriceReader(tmp_path / "boosters") for _ in sizes]
    assert all(reader.learn(img, "1") for reader, img in zip(readers, sizes)) and len(list((tmp_path / "boosters").iterdir())) == 1
    assert readers[0].learn(sizes[0], "3") and len(list((tmp_path / "boosters").iterdir())) == 2
    assert all(reader.boosters(img)["3"] for reader, img in zip(readers, sizes))        # and what one learns, all of them know


def _saved_by_each(folder, sizes):
    """A picture of the unit in slot 1 from each of these windows, as if none of them had seen those of the others."""
    folder.mkdir()
    for i, img in enumerate(sizes):
        PriceReader(folder.parent / str(i)).learn(img, "1")
        next((folder.parent / str(i)).iterdir()).rename(folder / f"{i:02}.png")


def test_a_picture_that_was_wrong_is_forgotten_in_all_the_windows(tmp_path):
    """Whoever saved it, and also those that look like another one. Otherwise it would be back after a restart."""
    folder, sizes = tmp_path / "boosters", _windows(_hotbar())
    _saved_by_each(folder, sizes)
    readers = [PriceReader(folder) for _ in range(3)]
    assert len(list(folder.iterdir())) == 20 and all(reader.boosters(sizes[0])["1"] for reader in readers)
    assert readers[0].forget(sizes[0], "1") and not list(folder.iterdir())
    assert not any(reader.boosters(img)["1"] for reader in (*readers, PriceReader(folder)) for img in sizes)


def test_a_window_still_knows_that_a_picture_was_a_learned_one_after_another_window_forgot_it(tmp_path):
    """Its own slot may count as one that only makes others stronger until its card is read. Forgetting has to tell that apart
    from a picture that came with the app, which counts more than a card."""
    img, folder = _hotbar(), tmp_path / "boosters"
    first, second = PriceReader(folder), PriceReader(folder)
    assert first.learn(img, "1") and second.boosters(img)["1"]
    assert first.forget(img, "1") and second.forget(img, "1")
    assert not second.forget(img, "2") and second.boosters(img)["2"] and not second.forget(img, "3")
    assert second.learn(img, "1") and first.boosters(img)["1"]                          # it can be learned again
    assert first.forget(img, "1") and not second.boosters(img)["1"]                     # and the one that saved it notices, too


def test_a_picture_that_cannot_be_deleted_is_forgotten_all_the_same(tmp_path, monkeypatch):
    img, folder = _hotbar(), tmp_path / "boosters"
    first, second = PriceReader(folder), PriceReader(folder)
    assert first.learn(img, "1") and second.boosters(img)["1"]

    def locked(*_, **__):
        raise PermissionError
    monkeypatch.setattr(Path, "unlink", locked)
    assert first.forget(img, "1") and len(list(folder.iterdir())) == 1
    assert first.learn(img, "3") and not first.boosters(img)["1"] and not second.boosters(img)["1"] and second.boosters(img)["3"]


def test_a_picture_that_cannot_be_opened_for_a_moment_is_still_known(tmp_path, monkeypatch):
    """A virus scanner holds the file while another window saves a second one. What it knew of the first still holds."""
    img, folder = _hotbar(), tmp_path / "boosters"
    first, second = PriceReader(folder), PriceReader(folder)
    assert first.learn(img, "1") and second.boosters(img)["1"]
    held, saved = next(folder.iterdir()), PriceReader._saved

    def busy(self, path):
        if path == held:
            raise PermissionError
        return saved(self, path)
    monkeypatch.setattr(PriceReader, "_saved", busy)
    assert first.learn(img, "3")                         # the folder has changed, so they open all of it again
    assert second.boosters(img)["1"] and second.boosters(img)["3"] and first.boosters(img)["1"]
    monkeypatch.undo()
    assert second.boosters(img)["1"] and len(second.learned) == 2


def test_a_folder_that_cannot_be_used_does_no_harm(tmp_path, monkeypatch):
    """There is a file in its place, it can't be opened, or somebody deletes it: then what it learns lasts until it is closed."""
    img = _hotbar()
    (tmp_path / "file").write_bytes(b"")
    reader = PriceReader(tmp_path / "file")
    assert reader.learn(img, "1") and reader.boosters(img)["1"] and reader.forget(img, "1") and not reader.boosters(img)["1"]
    reader = PriceReader(tmp_path / "boosters")
    assert reader.learn(img, "1")
    shutil.rmtree(tmp_path / "boosters")
    assert not reader.boosters(img)["1"] and reader.learn(img, "1") and reader.boosters(img)["1"]

    def locked(*_, **__):
        raise PermissionError
    monkeypatch.setattr(vision.os, "scandir", locked)
    assert reader.boosters(img)["1"] and PriceReader(tmp_path / "boosters").boosters(img)["1"] is False


def test_only_looks_into_the_folder_again_when_something_changed(tmp_path, monkeypatch):
    img, reader, opened, load = _hotbar(), PriceReader(tmp_path), [], vision.load
    assert reader.learn(img, "1") and reader.boosters(img)["1"]
    monkeypatch.setattr(vision, "load", lambda *a: (opened.append(a), load(*a))[1])
    assert all(reader.boosters(img)["1"] for _ in range(5)) and not opened


def test_a_unit_that_looks_a_bit_like_one_it_knows_can_be_learned(tmp_path):
    """From its picture alone it can't tell, so there its card is all it has."""
    img, reader = _hotbar(), PriceReader(tmp_path)
    low, row = reader.cards(img)
    reader.known = [0.42 * reader._plain(reader.picture(low, row["1"]))]                # as much as they have in common
    assert reader.boosters(img)["1"] is None and reader.learn(img, "1") and reader.boosters(img)["1"]


def test_nothing_to_forget_where_no_picture_is(tmp_path):
    """The green box is at the very top of the part with the hotbar."""
    img = np.zeros((720, 1280, 3), np.uint8)
    cv2.rectangle(img, (620, 468), (659, 481), (60, 230, 60), 2)
    reader = PriceReader(tmp_path)
    assert reader.forget(img, "3") is False and reader.learn(img, "3") is False


# ---------------------------------------------------------------- the path on the maps of Christmas
MIDDLE = {"red": (0.72, 0.37), "orange": (0.80, 0.42), "blue": (0.81, 0.52), "pale": (0.35, 0.43), "glow": (0.23, 0.46), "presents": None,
          "door": None}


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (960, 540)], ids=str)
@pytest.mark.parametrize("path", PATH, ids=lambda p: p.stem.split("_")[0])
def test_sees_where_the_path_is_drawn_on_the_floor(path, size):
    (what, x, y), piece = path.stem.split("_"), cv2.imread(str(path))
    img = np.full((360, 640, 3), 215, np.uint8)
    img[int(y):int(y) + piece.shape[0], int(x):int(x) + piece.shape[1]] = piece
    right, ahead, sure = vision.drawn_path(cv2.resize(img, size, interpolation=cv2.INTER_CUBIC))
    assert sure.any() == (MIDDLE[what] is not None)
    if sure.any():
        assert np.allclose(camera.Eye().on_screen(right[sure].mean(), ahead[sure].mean(), img.shape), MIDDLE[what], atol=0.03)


# ---------------------------------------------------------------- and on the other maps
CARPETS = {"frames/match_5f0708.png": [(0.31, 0.34), (0.35, 0.40), (0.53, 0.34)], "screens/match_night_1x.jpg": [(0.31, 0.34), (0.35, 0.40), (0.53, 0.34)],
           "screens/match_night_15x.jpg": [(0.17, 0.39), (0.26, 0.46), (0.42, 0.40)]}


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (960, 540)], ids=str)
@pytest.mark.parametrize("name", CARPETS, ids=lambda n: n.split("/")[1])
def test_sees_a_dark_carpet_on_a_dark_floor(name, size):
    """Game 1, Night 1. Right of it are red stools, and a wall with dark squares and a red edge along the floor. Those are no path."""
    img = cv2.resize(cv2.imread(str(ROOT / "tests" / name)), size, interpolation=cv2.INTER_AREA)
    right, ahead, sure = vision.carpet(img)
    for place in CARPETS[name]:
        x, z = camera.Eye().ground(*place, img.shape)
        assert np.hypot(right[sure] - x, ahead[sure] - z).min(initial=99) < 3, place
    x, y = camera.Eye().on_screen(right, ahead, img.shape)
    assert ((x > 0.58) & (y > 0.33)).mean() < 0.16 and x.max() < 0.71, (x.max(), ((x > 0.58) & (y > 0.33)).mean())


POPUPS = [p for p in sorted((ROOT / "tests" / "frames").glob("match_*.png")) if p.stem[6:] not in ("5f0708", "e10b9e", "21d051")]


@pytest.mark.parametrize("path", POPUPS, ids=lambda p: p.stem)
def test_neither_a_window_of_the_game_nor_a_beam_of_light_is_a_path(path):
    """There is a window in the middle of all of these. And some of the units shoot with light."""
    img = cv2.imread(str(path))
    right, ahead, sure = vision.carpet(img)
    x, y = camera.Eye().on_screen(right[sure], ahead[sure], img.shape)
    assert not ((abs(x - 0.5) < 0.15) & (y > 0.3) & (y < 0.8)).any()
    colours = img[(y * img.shape[0]).astype(int), np.clip(x * img.shape[1], 0, img.shape[1] - 1).astype(int)]
    assert len(colours) == 0 or np.median(colours.max(axis=1)) < 160, np.median(colours, axis=0)
