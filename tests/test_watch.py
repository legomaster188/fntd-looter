"""The window "What it sees" itself. It is made for real but never shown."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import seen, watch  # noqa: E402
from test_app import FRAME, desk  # noqa: E402, F401


@pytest.fixture
def eyes(desk):  # noqa: F811
    """The same, opened with its button. eyes.look(): the app looks at the game, and this window at what came of it."""
    desk.open = [7]
    desk.look()
    assert desk.window.watching is None and not [b for b in desk.window.runner.bots.values() if b.seen.on]
    desk.window.controls["watch"].press()

    def look():
        desk.window.watching.look(), desk.look(), desk.window.watching.look()
        return desk.window.watching
    desk.see = look
    return desk


def shown(w):
    return w.picture.width(), w.picture.height()


def test_shows_what_the_app_saw_last(eyes):
    w = eyes.see()
    bot = eyes.window.runner.bots[7]
    assert w.snap.img is bot.frame and "Not playing" in w.line["text"] and bot.state() in w.line["text"]
    assert not w.names and shown(w) == w.room == watch.room_on(w.winfo_screenwidth(), w.winfo_screenheight())
    assert len(w.signs) == len(seen.LEGEND)
    before = w.picture
    w.look()
    assert w.picture is before                                       # there is nothing new to draw


def test_there_is_only_one(eyes):
    first = eyes.window.watching
    eyes.window.controls["watch"].press()
    assert eyes.window.watching is first
    first.destroy()
    eyes.window.controls["watch"].press()
    assert eyes.window.watching is not first and eyes.see().snap


def test_costs_nothing_any_more_once_it_is_closed(eyes, monkeypatch):
    bot = eyes.window.runner.bots[7]
    w = eyes.see()
    assert bot.seen.latest()
    w.destroy()
    monkeypatch.setattr(seen, "snapshot", lambda *a, **k: pytest.fail("nobody asked for that"))
    eyes.look()
    assert not bot.seen.on and bot.seen.latest() is None and not bot.seen.errors


def test_follows_the_account_at_work_until_you_pick_one(eyes):
    eyes.open = [7, 8, 9]
    eyes.sign_in(7, "Kiki_77"), eyes.sign_in(8, "Momo88")
    w, r = eyes.see(), eyes.window.runner
    assert [button.text for button in w.names.values()] == ["Kiki_77", "Momo88", "Account 3"]
    r.chosen = {7, 8}
    r.last_act = {7: 5.0, 8: 9.0, 9: 20.0}                           # the last one doesn't play any more
    w.look()
    assert w.shown == 8 and w.line["text"].startswith("Momo88: ")
    r.acting = 7
    w.look()
    assert w.shown == 7
    w.names[8].press()
    assert w.shown == 8 and w.names[8].on and not w.names[7].on and w.hint["text"] == watch.STAYS
    w.names[8].press()
    assert w.shown == 7 and not w.names[8].on and w.hint["text"] == watch.FOLLOWS
    w.names[8].press()
    eyes.open = [7, 9]                                               # the one you picked is closed
    eyes.window.runner.acting = None
    assert eyes.see().shown == 7 and w.pinned is None


def test_many_accounts_go_on_in_the_next_row(eyes):
    eyes.open = list(range(1, 18))
    w = eyes.see()
    w.update_idletasks()
    assert len(w.names) == 17 and len(w.rows) > 1
    assert max(row.winfo_reqwidth() for row in w.rows) <= w.room[0]


def test_the_picture_is_as_large_as_the_screen_has_room_for(monkeypatch):
    monkeypatch.setattr(watch.ui, "S", 1.0)
    assert [watch.room_on(*screen) for screen in ((3440, 1440), (1920, 1080), (1366, 768), (1280, 720), (800, 600))] == [
        (960, 540), (960, 540), (672, 378), (640, 360), (640, 360)]
    for wide in range(1280, 1920, 7):                                # a picture of the game that is 16 wide and 9 high fills it all
        w, h = watch.room_on(wide, 1200)
        assert w % 16 == 0 and h * 16 == w * 9 and wide // 2 - 16 < w <= wide // 2
    monkeypatch.setattr(watch.ui, "S", 1.5)                          # a screen where everything is half as large again
    assert watch.room_on(1920, 1080) == (960, 540) and watch.room_on(3840, 2160) == (1440, 810)


def test_a_window_of_the_game_that_is_higher_than_wide_fits_too(eyes, monkeypatch):
    w = eyes.see()
    tall = seen.Snapshot(img=np.zeros((1000, 958, 3), np.uint8))
    w._show(tall)
    assert shown(w)[1] == w.room[1] and shown(w)[0] < w.room[0]
    w.update_idletasks()
    assert (w.frame.winfo_reqwidth(), w.frame.winfo_reqheight()) == w.room       # the window stays as it is


def test_no_window_open(eyes):
    eyes.open = []
    w = eyes.see()
    assert w.shown is None and w.line["text"] == "No Roblox window is open."
    w.save.press()                                                   # there is nothing to save


def test_saves_the_picture_that_is_there(eyes, monkeypatch, tmp_path):
    w = eyes.see()
    monkeypatch.setattr(watch, "pictures", lambda: tmp_path / "José 日本")
    monkeypatch.setattr("looter.system.cursor", lambda: (0, 0))
    snap, caption = w.snap, w.line["text"]
    w.save.press()                                                   # no window asks where to: the bot would have to wait for it
    (there,) = (tmp_path / "José 日本" / "FNTD Looter 2").glob("What it sees *.png")
    img = cv2.imdecode(np.fromfile(there, np.uint8), cv2.IMREAD_COLOR)
    assert np.array_equal(img, seen.with_words(snap)) and img.shape[1] == FRAME.shape[1]
    assert w.line["text"] == f"Saved to {there.parent}" and not w.runner.hands.user_active()
    w.said_until = 0.0                                               # some seconds later
    w.look()
    assert w.line["text"] == caption


def test_knows_your_folder_for_pictures():
    assert watch.pictures().is_absolute()


def test_says_so_when_it_can_not_be_saved(eyes, monkeypatch, tmp_path):
    w = eyes.see()
    (tmp_path / "taken").write_text("")                              # a file where the folder would have to be
    monkeypatch.setattr(watch, "pictures", lambda: tmp_path / "taken")
    w.save.press()
    eyes.window.refresh()
    assert w.line["text"] == "Couldn't save the picture." and "couldn't save the picture" in eyes.window.log_box.get("1.0", "end")


def test_goes_on_after_a_mistake(eyes, monkeypatch):
    w, failed = eyes.see(), []
    monkeypatch.setattr(w.runner, "failed", lambda what, ex, b=None: failed.append(what))
    monkeypatch.setattr(seen, "draw", lambda *a: 1 / 0)
    w.after_cancel(w.next)
    eyes.look(), w._tick()
    assert failed == ["window"] and w.next


def test_closes_with_the_app(eyes):
    eyes.see()
    bot = eyes.window.runner.bots[7]
    eyes.window._close()
    assert not bot.seen.on


def test_a_game_under_it_is_seen_all_the_same(desk, monkeypatch):  # noqa: F811
    """With pictures from the screen, what the app's own windows cover is black in them. This one stays open, so it tells that it does."""
    apart = []
    monkeypatch.setattr(watch.system, "apart", apart.append)
    desk.open = [7]
    desk.look()
    desk.window.controls["watch"].press()
    assert apart == [desk.window.watching.wm_frame()]
