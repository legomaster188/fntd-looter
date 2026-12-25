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
    assert not w.names and shown(w) == (watch.px(640), watch.px(360))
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
    assert max(row.winfo_reqwidth() for row in w.rows) <= watch.px(watch.ROOM[0])


def test_no_window_open(eyes):
    eyes.open = []
    w = eyes.see()
    assert w.shown is None and w.line["text"] == "No Roblox window is open."
    w.save.press()                                                   # there is nothing to save


def test_saves_the_picture_that_is_there(eyes, monkeypatch, tmp_path):
    w, there = eyes.see(), tmp_path / "José 日本.png"
    asked = []

    def ask(**more):
        w.look()
        asked.append(w.runner.hands.user_active())                   # else Roblox comes to the front while you type a name
        w.snap = None                                                # and the game goes on meanwhile
        return str(there)
    monkeypatch.setattr(watch.filedialog, "asksaveasfilename", ask)
    monkeypatch.setattr("looter.system.cursor", lambda: (0, 0))
    snap = w.snap
    w.save.press()
    img = cv2.imdecode(np.fromfile(there, np.uint8), cv2.IMREAD_COLOR)
    assert np.array_equal(img, seen.with_words(snap)) and img.shape[1] == FRAME.shape[1] and asked == [True] and not w.saving


def test_says_so_when_it_can_not_be_saved(eyes, monkeypatch, tmp_path):
    w = eyes.see()
    monkeypatch.setattr(watch.filedialog, "asksaveasfilename", lambda **more: "")
    w.save.press()                                                   # you have changed your mind
    monkeypatch.setattr(watch.filedialog, "asksaveasfilename", lambda **more: str(tmp_path / "gone" / "a.png"))
    w.save.press()
    eyes.window.refresh()
    assert "couldn't save the picture" in eyes.window.log_box.get("1.0", "end")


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
