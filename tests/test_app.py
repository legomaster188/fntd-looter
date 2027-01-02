"""The window and the app's own helpers. The window is made for real but never shown."""
import gc
import json
import math
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app  # noqa: E402
from looter import bot as botmod, config, lobby, picker, posts, reports, runner as runmod, ui, updates  # noqa: E402

FRAME = cv2.imread(str(ROOT / "tests" / "frames" / "match_eb05c0.png"))        # $2,347 on the HUD


# ---------------------------------------------------------------- helpers without a window

def test_says_what_the_mac_still_has_to_allow():
    line = app.allow_line(["Screen Recording", "Accessibility"])
    assert "Privacy & Security > Screen Recording and Accessibility" in line and "Terminal" in line


@pytest.mark.parametrize("version", ["10.15.7", "11.7.10", "12.7.6"])
def test_names_the_settings_the_way_an_older_mac_does(version):
    line = app.allow_line(["Accessibility"], version)
    assert "System Preferences > Security & Privacy > Privacy > Accessibility" in line and "System Settings" not in line


def test_the_mac_app_is_what_has_to_be_allowed_when_it_runs_as_an_app(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    line = app.allow_line(["Accessibility"])
    assert "FNTD Looter 2" in line and "Terminal" not in line


def test_selftest_writes_what_it_sees(tmp_path, monkeypatch):
    home = tmp_path / "José 日本" / "not there yet"       # the user's name can be in there
    monkeypatch.setattr(app.config, "HOME", home)
    monkeypatch.setattr(app.system, "roblox_windows", lambda: [SimpleNamespace(hwnd=0xAB)])
    monkeypatch.setattr(app.system, "grab", lambda win: FRAME)
    monkeypatch.setattr(app.system, "to_allow", lambda: ["Accessibility"])
    with pytest.raises(SystemExit):
        app.selftest()
    text = (home / "selftest.txt").read_text(encoding="utf-8")
    assert "ab 1280x720 match money 2347" in text and "Accessibility" in text
    assert np.array_equal(cv2.imdecode(np.fromfile(home / "selftest_ab.png", np.uint8), cv2.IMREAD_COLOR), FRAME)


def watched(endless=False, **stats):
    b = SimpleNamespace(name="Kiki_77", state=lambda: "Wave 4 of 15", match=SimpleNamespace(units=[0] * 6), endless=endless,
                        stats={"wins": 0, "losses": 0, "runs": 0, "best_wave": 0, "placed": 0, "upgrades": 0, "sold": 0})
    b.stats.update(stats)
    return b


@pytest.mark.parametrize("stats,row,page", [
    ({}, "Wave 4 of 15", ["Wave 4 of 15", "6 units placed"]),
    ({"wins": 3, "losses": 1}, "Wave 4 of 15, 3 won, 1 lost", ["Wave 4 of 15", "6 units placed", "3 won, 1 lost"]),
    ({"losses": 40}, "Wave 4 of 15, 40 lost", ["Wave 4 of 15", "6 units placed", "0 won, 40 lost"]),
    ({"runs": 1, "best_wave": 150}, "Wave 4 of 15, best 150", ["Wave 4 of 15", "6 units placed", "1 run, best wave 150"]),
    ({"runs": 1, "best_wave": 150, "wins": 3, "endless": True}, "Wave 4 of 15, best 150",
     ["Wave 4 of 15", "6 units placed", "3 won, 0 lost", "1 run, best wave 150"]),
])
def test_says_what_an_account_is_doing(stats, row, page):
    assert app.doing(watched(**stats)) == row
    assert app.details(watched(**stats)).split("\n") == page


def test_what_an_account_is_doing_gets_shorter_until_it_fits():
    """How many were won and lost goes last: a letter more or less in the wave says little next to that."""
    b, lines = watched(wins=103, losses=40), []
    for _ in range(5):
        lines.append(app.doing(b, lambda line: line not in lines))
    assert lines == ["Wave 4 of 15, 103 won, 40 lost", "Wave 4/15, 103 won, 40 lost", "Wave 4, 103 won, 40 lost", "103 won, 40 lost",
                     "Wave 4 of 15"]
    assert app.doing(watched(), lambda line: False) == "Wave 4 of 15"       # nothing won or lost yet, and never an empty line


@pytest.mark.parametrize("state", ["Roblox asks something", "Stuck? Have a look", "Waits while you pick", "Disconnected"])
def test_what_needs_you_is_never_left_out_for_the_counts(state):
    b = watched(wins=103, losses=40)
    b.state = lambda: state
    assert app.doing(b, lambda line: len(line) < 20) == state


def test_night_guide():
    data = json.loads((ROOT / "data" / "nights.json").read_text(encoding="utf-8"))
    games, endless = app.guide(data)
    assert [name for name, _ in games] == ["Game 1", "Game 2", "Christmas game 1", "Christmas game 2"]
    assert games[0][1][0] == ("1", "Mangled Bonnie", "4.0 min", "100 tokens, 1,300 an hour", "3 Withered Foxy, 8 Freddy")
    assert games[1][1][2] == ("3", "Dreadful Chica", "6.0 min", "170 tokens", "")          # no setup on record
    assert games[2][1][0] == ("1", "Giant Present Boy", "", "150 tokens", "")               # nor a time
    assert ("60", "Random Present", "17 min") in endless and len(endless) == 12
    assert ("100", "Endo Present (game 2: Puppet)", "25 min") in endless


# ---------------------------------------------------------------- the window

@pytest.fixture(scope="module", autouse=True)
def nothing_left_behind():
    """What is left of the windows goes away here. In a thread of a later test, each of their pictures would take a second."""
    yield
    gc.collect()


class Win:
    def __init__(self, hwnd):
        self.hwnd = hwnd

    def client_rect(self):
        return 0, 0, 1280, 720

    def minimized(self):
        return False


def opened():
    """The app's window. Under pytest, and only there, Tk now and then can't read its files, so it tries that a few times."""
    for left in range(4, -1, -1):
        try:
            window = app.App()
            break
        except app.tk.TclError:
            if app.tk._default_root:                    # half a window: the pictures of the next one would go there
                app.tk._default_root.destroy()
            if not left:
                raise
    window.withdraw()
    return window


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """The real window with made-up Roblox windows, never shown. desk.open: which are open."""
    d = SimpleNamespace(open=[], free=True, hotkeys={}, logs={}, fonts=())
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    for name, stand_in in (("roblox_windows", lambda: [Win(h) for h in d.open]), ("grab", lambda win: FRAME),
                           ("hotkeys", d.hotkeys.update), ("log_of", lambda win: d.logs.get(win.hwnd)),
                           ("other_font", lambda win: win.hwnd in d.fonts), ("several_windows", lambda on: d.free if on else None),
                           ("to_allow", lambda anew=False: []), ("front", lambda: 0), ("undisturbed", lambda: True), ("stay_awake", lambda on: None)):
        monkeypatch.setattr(app.system, name, stand_in)
    make = app.tk.Tk.__init__

    def unseen(self, *args, **more):
        """Hidden from the first moment on: a window that shows up only for a blink takes the keyboard away from you."""
        make(self, *args, **more)
        self.withdraw()
    monkeypatch.setattr(app.tk.Tk, "__init__", unseen)
    monkeypatch.setattr(app.tk.Toplevel, "deiconify", lambda self: None)
    monkeypatch.setattr(runmod.Runner, "start", lambda self: None)          # the test turns the loop by hand
    monkeypatch.setattr(updates.Updates, "start", lambda self: None)
    d.window = opened()

    def look():
        d.window.runner.refresh()
        d.window.runner.turn()
        d.window.refresh()

    def sign_in(hwnd, name):
        d.logs[hwnd] = tmp_path / f"{hwnd}.log"
        d.logs[hwnd].write_text(f'"UserName"%3a"{name}"%2c')
    d.look, d.sign_in = look, sign_in
    yield d
    if not d.window.closed:
        d.window._close()


def test_every_setting_has_a_control_and_is_kept(desk):
    w = desk.window
    before = {k: w.cfg[k] for k in ("upgrade", "speed", "elevator", "reconnect", "naughty", "several", "all_windows", "updates") + (() if ui.MAC else ("from_screen",))}
    for name in before:
        w.controls[name].press()
    assert {k: w.cfg[k] for k in before} == {k: not v for k, v in before.items()}
    assert {k: json.loads(config.FILE.read_text())[k] for k in before} == {k: not v for k, v in before.items()}
    for lift in *lobby.WAYS, "":
        w.controls[f"lift {lift}"].press()
        assert w.cfg["lift"] == lift and [other for other in ("", *lobby.WAYS) if w.controls[f"lift {other}"].on] == [lift]
    for place in *config.PLACES, "":
        w.controls[f"place {place}"].press()
        assert w.cfg["place"] == place and [other for other in ("", *config.PLACES) if w.controls[f"place {other}"].on] == [place]
    w.controls["slot 6"].press()
    w.controls["slot 1"].press()
    assert w.cfg["slots"] == ["2", "3", "4", "5", "6"] and w.cfg["endless_slots"] == ["1", "2", "3", "4", "5"]
    w.controls["endless slot 2"].press()
    assert w.cfg["endless_slots"] == ["1", "3", "4", "5"] and not w.controls["endless slot 2"].on
    assert w.cfg["slots"] == ["2", "3", "4", "5", "6"] and w.controls["slot 2"].on


def test_shows_which_window_an_account_is_in(desk, monkeypatch):
    """Roblox says who is in a window when that goes into its first match. A tester had two accounts without a name until then."""
    desk.open, front = [7, 8], []
    monkeypatch.setattr(app.system, "focus", front.append)
    desk.sign_in(7, "Kiki_77"), desk.look()
    w = desk.window
    for hwnd, name, waits in ((8, "Account 2", True), (7, "Kiki_77", False)):
        w._open(hwnd), w.refresh()
        assert name in w.back.text and ("first match" in w.did["text"]) == waits
        w.which.press()
    assert front == [8, 7]
    w.runner.bots[8].stats["wins"] = 1                         # it has no log that could be read, so its name doesn't come any more
    w._open(8), w.refresh()
    assert "first match" not in w.did["text"]
    w.runner.bots.clear()
    w.which.press()                                            # that window has just been closed
    assert front == [8, 7]


def test_knows_an_account_that_has_played_before_while_it_is_in_the_lobby(desk):
    desk.open, joins = [7], "FLog::GameJoinLoadTime] placeid:1, userid:123, \n"
    desk.sign_in(7, "x"), desk.logs[7].write_text(joins + '"UserId"%3a123%2c"UserName"%3a"Kiki_77"%2c'), desk.look()
    assert desk.window.runner.bots[7].name == "Kiki_77" and json.loads(config.FILE.read_text())["ids"] == {"123": "Kiki_77"}
    desk.open = []
    desk.look()
    desk.open = [8]
    desk.sign_in(8, "x"), desk.logs[8].write_text(joins), desk.look()
    assert desk.window.runner.bots[8].name == "Kiki_77"


@pytest.mark.parametrize("own", [False, True], ids=["everybody", "one account"])
def test_plays_with_all_slots_and_only_shows_them_when_you_want_to_choose(desk, own):
    desk.open = [7]
    desk.sign_in(7, "Kiki_77"), desk.look()
    w, all_five = desk.window, ["1", "2", "3", "4", "5"]
    w.runner.own(7, own), w._open(7), w.refresh()
    options, cfg = (w.own_options, w.runner.bots[7].own) if own else (w.options, w.cfg)
    slots = lambda: (cfg["slots"], cfg["endless_slots"], options.controls["all slots"].on, bool(options.slots.winfo_manager()))  # noqa: E731
    assert slots() == (all_five, all_five, True, False)
    options.controls["all slots"].press()
    assert slots() == (all_five, all_five, False, True), "to choose from, and nothing is different yet"
    options.controls["slot 1"].press()
    assert slots() == (["2", "3", "4", "5"], all_five, False, True)
    options.controls["slot 1"].press()
    assert slots() == (all_five, all_five, False, True), "they don't go away while you choose"
    options.controls["endless slot 5"].press(), options.controls["slot 6"].press()
    options.controls["all slots"].press()
    assert slots() == (all_five, all_five, True, False) and json.loads(config.FILE.read_text())["slots"] == all_five
    assert cfg["slots"] is not config.DEFAULTS["slots"] and config.DEFAULTS["slots"] == all_five


def test_slots_that_you_chose_before_are_kept_and_shown(desk):
    w = desk.window
    w.cfg["endless_slots"] = ["2", "3"]
    w.refresh()
    assert not w.controls["all slots"].on and w.options.slots.winfo_manager()
    assert [k for k in "123456" if w.controls[f"endless slot {k}"].on] == ["2", "3"] == w.cfg["endless_slots"]


def test_you_only_choose_an_elevator_when_it_walks_there(desk):
    w = desk.window
    assert not w.cfg["elevator"] and not w.options.lifts.winfo_manager(), "as it comes, you walk yourself"
    w.controls["elevator"].press()
    assert w.cfg["elevator"] and w.options.lifts.winfo_manager()
    below = w.options.pack_slaves()
    assert below.index(w.options.lifts) == below.index(w.controls["elevator"]) + 1
    w.controls["elevator"].press()
    assert not w.cfg["elevator"] and not w.options.lifts.winfo_manager()


def leave(options, event="<FocusOut>"):
    """You type a wave, and are through with it. This window never has the keyboard, so what happens then is done by hand."""
    entry = options.field.entry
    entry.tk.eval(re.sub("%.", "0", entry.bind(event)))


def test_endless_wave_can_be_changed_and_switched_off(desk):
    w = desk.window
    assert w.controls["endless"].on and w.wave.get() == "150"
    w.wave.set("100"), leave(w.options)
    assert w.cfg["endless_end"] == 100
    w.wave.set(""), leave(w.options)                            # half typed: nothing changes yet
    assert w.cfg["endless_end"] == 100
    w.wave.set("100")
    w.controls["endless"].press(), leave(w.options)
    assert w.cfg["endless_end"] == 0 and not w.controls["endless"].on
    w.controls["endless"].press()
    assert w.cfg["endless_end"] == 100
    w.wave.set("12a"), leave(w.options)
    assert w.cfg["endless_end"] == 100


def test_a_wave_counts_once_you_have_typed_all_of_it(desk, monkeypatch):
    """With every key there is another number in the field, and at a wave that is over already it sells every unit."""
    w, due = desk.window, []
    monkeypatch.setattr(app.Options, "after", lambda self, ms, do: due.append((ms, do)) or "later")
    monkeypatch.setattr(app.Options, "after_cancel", lambda self, which: due.clear())
    for text in ("15", "1", "", "1", "12", "120"):
        w.wave.set(text)
        assert w.cfg["endless_end"] == 150 and [ms for ms, _ in due] == [2000]
    due.pop()[1]()
    assert w.cfg["endless_end"] == json.loads(config.FILE.read_text())["endless_end"] == 120
    for text, event in (("100", "<Return>"), ("90", "<FocusOut>")):
        w.wave.set(text)
        assert w.cfg["endless_end"] != int(text)
        leave(w.options, event)
        assert w.cfg["endless_end"] == int(text)
    for text, end in (("2", 90), ("20", 90), ("200", 200)):     # a later one sells nothing, and you may press Start right after
        w.wave.set(text)
        assert w.cfg["endless_end"] == end


def test_a_wave_you_type_while_it_is_off_switches_it_on(desk, monkeypatch):
    """One click beside the number switches it off. A wave typed after that did nothing, and every run went on until it was lost."""
    w, due = desk.window, []
    monkeypatch.setattr(app.Options, "after", lambda self, ms, do: due.append((ms, do)) or "later")
    monkeypatch.setattr(app.Options, "after_cancel", lambda self, which: due.clear())
    switch = w.controls["endless"]
    switch.press()
    for text in ("", "0"):
        w.wave.set(text), leave(w.options)
        assert w.cfg["endless_end"] == 0 and not switch.on
    for text in ("5", "50"):                                    # it can be seen at once, but no run ends at wave 5
        w.wave.set(text)
        assert switch.on and w.cfg["endless_end"] == 999 and [ms for ms, _ in due] == [2000]
    due.pop()[1]()
    assert switch.on and w.cfg["endless_end"] == json.loads(config.FILE.read_text())["endless_end"] == 50
    switch.press(), leave(w.options)                            # off stays off as long as you type nothing
    assert w.cfg["endless_end"] == 0 and not switch.on
    w.wave.set("60"), leave(w.options, "<Return>")
    assert switch.on and w.cfg["endless_end"] == 60
    switch.press(), w.wave.set("70"), switch.press(), due.pop()[1]()                # and when you switch it off right after that
    assert w.cfg["endless_end"] == 0 and not switch.on


def test_a_wave_you_typed_right_before_you_close_it_is_kept(desk):
    w = desk.window
    w.wave.set("100")
    w.tk.call(w.protocol("WM_DELETE_WINDOW"))
    assert w.closed and json.loads(config.FILE.read_text())["endless_end"] == 100


def test_lets_go_of_the_keys_before_it_closes(desk, monkeypatch):
    """It may be walking through the lobby. What holds a key down ends with the app, and then you would walk on there until you press that key."""
    w, held = desk.window, ["W"]

    def walks():
        while w.runner.running:
            time.sleep(0.01)
        held.clear()
    monkeypatch.setattr(w.runner, "run", walks)
    w.runner.running = True
    threading.Thread.start(w.runner)
    w.tk.call(w.protocol("WM_DELETE_WINDOW"))
    assert not held


def test_the_wave_goes_to_the_account_you_typed_it_for(desk):
    """The next account has the same field, and you can be there before that number counts."""
    desk.open = [7, 8]
    desk.sign_in(7, "Kiki_77"), desk.sign_in(8, "Momo88")
    desk.look()
    w, (kiki, momo) = desk.window, desk.window.runner.bots.values()
    for hwnd in (7, 8):
        w.runner.own(hwnd, True)
    w.accounts[7].clicked(10)
    w.own_options.wave.set("100")
    w.back.press(), w.accounts[8].clicked(10)
    assert (kiki.own["endless_end"], momo.own["endless_end"], w.own_options.wave.get()) == (100, 150, "150")


def test_it_waits_while_you_type_a_wave(desk):
    """Your mouse lies still then. Roblox would come to the front in the middle of the number, and half of it would count."""
    w = desk.window
    w.runner.toggle()
    assert not w.runner.hands.user_active()
    leave(w.options, "<Key>")
    assert w.runner.hands.user_active()
    w.runner.toggle()


def test_start_and_stop(desk):
    w = desk.window
    w.controls["start"].press()
    w.refresh()
    assert w.runner.running and w.controls["start"].text == "Stop"
    desk.hotkeys["f1"]()
    w.refresh()
    assert not w.runner.running and w.controls["start"].text == "Start"


def test_a_key_that_goes_wrong_is_in_the_log(desk, monkeypatch):
    """The keys belong to another thread. It would end there, and from then on no key would do anything."""
    def gone(b):
        raise OSError("that window has just closed")
    monkeypatch.setattr(desk.window.runner, "_fg_bot", lambda: gone(None))
    desk.hotkeys["f6"](), desk.window.refresh()
    assert "key failed: OSError: that window has just closed" in desk.window.log_box.get("1.0", "end")


def test_says_why_nothing_happens(desk, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(app.time, "monotonic", lambda: now[0])
    w, r = desk.window, desk.window.runner
    line = lambda: (w.refresh(), w.line["text"], w.line["fg"])[1:]
    desk.open = [7, 8]
    desk.look()
    r.toggle(), w.refresh()
    now[0] += 60
    assert line() == ("No account is switched on. Click on the switch beside its name.", app.ui.AMBER)
    r.play(7, True)
    assert line()[0] == ""
    r.hands.left_at = ((5, 5),)                                     # it has put the mouse there, and you have moved it
    monkeypatch.setattr(app.system, "cursor", lambda: (300, 200), raising=False)
    r.hands.user_active()                                           # the loop asks that every time
    assert line() == ("The mouse is yours, so it waits until you leave it alone for 5 seconds.", app.ui.TEXT)
    now[0] += 6
    assert line()[0] == ""
    r.toggle(), w.refresh()
    now[0] += 60
    r.play(7, False)
    assert line()[0] == ""                                          # it is stopped


def test_one_row_for_each_roblox_window(desk):
    w = desk.window
    assert not w.accounts and w.nobody.winfo_manager()
    desk.open = [7, 8]
    desk.look()
    assert list(w.accounts) == [7, 8] and not w.nobody.winfo_manager()
    w.accounts[8].press()
    assert w.runner.chosen == {8} and w.accounts[8].on and not w.accounts[7].on
    w.accounts[8].press()
    assert w.runner.chosen == set()
    desk.open = [8]
    desk.look()
    assert list(w.accounts) == [8]
    desk.open = []
    desk.look()
    assert not w.accounts and w.nobody.winfo_manager()


@pytest.mark.parametrize("n", [2, 17])
def test_long_texts_are_cut_and_never_reach_the_switch(desk, monkeypatch, n):
    desk.open = list(range(1, n + 1))
    monkeypatch.setattr(botmod.Bot, "state", lambda self: "Pick a night, or have a look " * 3)
    desk.look()
    assert len(desk.window.accounts) == n
    for row in desk.window.accounts.values():
        assert row.itemcget(row.second, "text").endswith("…")
        assert row.bbox(row.second)[2] < row.bbox(row.back)[0]


def test_rows_have_the_names_of_the_accounts(desk):
    desk.open = [7, 8]
    desk.sign_in(8, "Kiki_77")
    desk.look()
    assert [row.text for row in desk.window.accounts.values()] == ["Account 1", "Kiki_77"]


def test_an_account_that_had_its_own_settings_in_an_older_version_opens(desk):
    """That one knew fewer of them, and the page of such an account stayed empty after the update."""
    desk.window._close()
    config.FILE.write_text(json.dumps({"reports": True, "accounts": {"Kiki_77": {
        "own": True, "plays": True, "slots": ["2"], "endless_slots": ["1"], "upgrade": True, "speed": False, "endless_end": 90,
        "night": {"game": 1, "night": 3, "level": "Hard"}, "vote_steps": [], "steps_before": [], "endless_steps": []}}}))
    desk.window, desk.open = opened(), [7]
    desk.sign_in(7, "Kiki_77"), desk.look()
    w = desk.window
    w.accounts[7].clicked(10)
    w.refresh()
    on = lambda name: w.own_options.controls[name].on  # noqa: E731
    assert w.page == "Account" and w.own.on and w.own_options.winfo_manager()
    assert (on("speed"), on("upgrade"), on("place "), on("reconnect"), on("elevator")) == (False, True, True, True, False)
    w.own_options.controls["elevator"].press()
    assert w.runner.bots[7].cfg["elevator"] and not w.cfg["elevator"]


def test_an_account_opens_its_own_settings(desk):
    desk.open = [7, 8]
    desk.sign_in(7, "Kiki_77"), desk.sign_in(8, "Momo88")
    desk.look()
    w = desk.window
    row = w.accounts[7]
    row.clicked(10)                                                 # on the name
    assert w.page == "Account" and "Kiki_77" in w.back.text and w.runner.chosen == set()
    assert not w.own.on and not w.own_options.winfo_manager()
    w.own.press()
    assert w.own.on and w.own_options.winfo_manager()
    w.own_options.controls["slot 1"].press()
    w.own_options.controls["speed"].press()
    w.own_options.wave.set("100"), leave(w.own_options)
    kiki, momo = w.runner.bots.values()
    assert (kiki.cfg["slots"], kiki.cfg["speed"], kiki.cfg["endless_end"]) == (["2", "3", "4", "5"], False, 100)
    assert (momo.cfg["slots"], momo.cfg["speed"], momo.cfg["endless_end"]) == (["1", "2", "3", "4", "5"], True, 150)
    assert json.loads(config.FILE.read_text())["accounts"]["Kiki_77"]["endless_end"] == 100
    w.back.press()
    w.accounts[8].clicked(10)                                       # the other one still has the general ones
    assert "Momo88" in w.back.text and not w.own.on
    w.show("Home")
    row.clicked(row.winfo_reqwidth() - 12)                          # on the switch
    assert w.page == "Home" and w.runner.chosen == {7}


def test_the_page_of_a_closed_window_closes_too(desk):
    desk.open = [7, 8]
    desk.look()
    desk.window.accounts[7].clicked(10)
    assert "Account 1" in desk.window.back.text
    desk.sign_in(7, "Kiki_77")                                      # its name is there a moment later
    desk.look()
    assert "Kiki_77" in desk.window.back.text
    desk.open = [8]
    desk.look()
    assert desk.window.page == "Home"


def test_a_row_shows_who_has_the_mouse_and_who_needs_you(desk, monkeypatch):
    desk.open = [7, 8]
    desk.look()
    w = desk.window
    w.runner.chosen, w.runner.acting = {7, 8}, 8
    monkeypatch.setattr(botmod.Bot, "state", lambda b: "Minimized" if b.number == 1 else "In a match")
    w.runner.bots[7].screen = "hidden"
    w.refresh()
    assert [(r.alarm, r.busy) for r in w.accounts.values()] == [(True, False), (False, True)]
    w.runner.bots[7].screen = "error"
    monkeypatch.setattr(botmod.Bot, "state", lambda b: "Disconnected" if b.number == 1 else "In a match")
    w.refresh()
    assert w.accounts[7].alarm
    for state, alarm in (("Pick a night", True), ("Picking a night", False), ("Waits while you pick", False)):
        monkeypatch.setattr(botmod.Bot, "state", lambda b, state=state: state)
        w.refresh()
        assert w.accounts[7].alarm == alarm
    monkeypatch.setattr(botmod.Bot, "state", lambda b: "Disconnected" if b.number == 1 else "In a match")
    w.runner.chosen = {8}                                       # one that doesn't play needs nobody
    w.refresh()
    assert not w.accounts[7].alarm


def test_a_sidebar_along_the_right_edge(desk):
    w = desk.window
    w.update_idletasks()
    size, x, y = w.place_for((0, 0, 1920, 1040), frame=(8, 31)).replace("x", "+").rsplit("+", 2)
    wide, high = map(int, size.split("+"))
    assert wide <= app.px(240) and int(x) + 8 + wide == 1920                # flush with the edge
    assert int(y) == 0 and int(y) + 31 + high == 1040                      # from the top down to the taskbar


def test_the_first_page_is_only_start_the_night_accounts_and_the_menu(desk):
    desk.open = [7, 8]
    desk.look()
    w = desk.window

    def shown(widget):
        for child in widget.winfo_children():
            if child.winfo_manager():
                if isinstance(child, app.ui.Control):
                    yield child.text
                yield from shown(child)
    assert sorted(shown(w)) == sorted(["Start", "Night to play", *(row.text for row in w.accounts.values()), "Settings", "Log", "Help"])
    w.menu["Settings"].press()
    assert w.page == "Settings" and "Night to play" not in shown(w)
    assert {"Upgrade units", "All unit slots", "Night guide", "What it sees"} <= set(shown(w))
    assert not {"1", "Last played", "Christmas", "Auto enchant"} & set(shown(w)), "only what you need there to begin with"
    w.menu["Night guide"].press()
    assert w.page == "Night guide" and "Upgrade units" not in shown(w)
    w.back.press()
    assert w.page == "Settings"
    w.back.press()
    assert w.page == "Home"


def test_many_accounts_scroll(desk):
    w = desk.window
    desk.open = list(range(1, 80))
    desk.look()
    w.update_idletasks()
    assert w.column.inside.winfo_reqheight() > w.winfo_screenheight()
    w.column.wheel(-3)
    assert w.column.yview()[0] > 0


@pytest.mark.parametrize("page", ["Settings", "Account", "Night to play"])
def test_the_settings_scroll_on_a_small_screen(desk, page):
    """On 1920x1080 at 175% and on 1366x768 at 125% the last ones were below the edge, and out of reach."""
    desk.open = [7]
    desk.look()
    w = desk.window
    w.accounts[7].clicked(10)
    w.own.press(), w.own_options.controls["night to play"].press(), w.show(page)
    last = {"Settings": w.controls["updates"], "Account": w.own_options.controls["endless"],
            "Night to play": w.night.controls["Nightmare"]}[page]
    column = last
    while column is not w and not isinstance(column, app.ui.Column):
        column = column.master
    assert column is not w, "nothing scrolls it"

    def shown(high, wheel):
        """Which part of the page is in the window when there is that much room for it, after turning the wheel over the last
        control. This window is never shown, so nobody else gives the page any room."""
        w.body.pack_forget(), w.body.place(x=0, y=0, width=ui.px(232), height=high)
        w.update_idletasks(), last.winfo_id()
        for _ in range(20):
            last.event_generate("<MouseWheel>", delta=wheel)
        return column.yview()
    w.update_idletasks()
    need = column.inside.winfo_reqheight()
    assert shown(need, -120) == (0, 1)                              # all of it fits
    assert shown(need // 2, 120)[0] == 0 and shown(need // 2, -120)[1] == 1
    w.body.pack(), w.show("Home"), w.show(page)
    assert column.yview()[0] == 0                                   # it begins at its top again
    assert shown(need, 0) == (0, 1)


def test_news_goes_away_but_what_needs_you_stays(desk, monkeypatch):
    w, now = desk.window, [100.0]
    monkeypatch.setattr(app.time, "monotonic", lambda: now[0])
    w.runner.log("1", "match started")
    w.refresh()
    assert "match started" in w.line.cget("text")
    now[0] += 60
    w.refresh()
    assert w.line.cget("text") == ""
    w.runner.several = False
    w.refresh()
    assert "close every Roblox window" in w.line.cget("text")


def test_says_that_a_virus_scanner_blocks_it(desk, monkeypatch):
    """Until it is closed it goes on. After that Windows doesn't open it any more, and nobody would know why."""
    w, now, blocked, told = desk.window, [0.0], [], []
    monkeypatch.setattr(app.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(app.updates, "blocked", lambda: bool(blocked))
    monkeypatch.setattr(w.runner, "wrong", lambda *what: told.append(what))
    began = w.tried_at
    for after, blocked[:], says in (61, [], ("", 0)), (122, [1], (app.BLOCKED, 1)), (183, [1], (app.BLOCKED, 1)), (244, [], (app.BLOCKED, 1)):
        now[0] = began + after
        w._watch_file(), w.refresh()
        assert (w.line.cget("text"), len(told)) == says, after


def test_new_windows_play_too_starts_the_open_ones(desk):
    desk.open = [7, 8]
    desk.look()
    desk.window.controls["all_windows"].press()
    assert desk.window.runner.chosen == {7, 8}


def test_warns_when_roblox_is_held_to_one_window(desk):
    desk.free = False
    desk.look()
    assert desk.window.controls["several"].alarm
    desk.free = True
    desk.look()
    assert not desk.window.controls["several"].alarm


def test_log_and_last_line(desk):
    w = desk.window
    w.runner.log("Kiki_77", "match started")
    w.runner.log("Kiki_77", "placed a unit")
    w.refresh()
    assert "Kiki_77\nmatch started\nplaced a unit" in w.log_box.get("1.0", "end")
    assert w.line.cget("text") == "Kiki_77: placed a unit"
    w.controls["upgrade"].tell(True)                                # the cursor on it: what it does
    assert "level 4" in w.line.cget("text")
    w.controls["upgrade"].tell(False)
    assert "placed a unit" in w.line.cget("text")


def test_says_which_night_is_next(desk):
    w = desk.window
    row = w.controls["night to play"]
    assert row.below == "Game 1, Night 1, Easy", "somebody new only has to press Start"
    w.cfg["vote_steps"] = [[0.5, 0.5]] * 4
    w.refresh()
    assert row.below == "The one you picked last"
    w.cfg.update(night=False, vote_steps=[])
    w.refresh()
    assert row.below == "You pick one in the game"
    w.cfg["night"] = {"game": 2, "night": 4, "level": "Nightmare"}
    w.refresh()
    assert row.below == "Game 2, Night 4, Nightmare"
    assert row.itemcget(row.second, "text") == row.below, "all of it has room"


def test_a_night_can_be_chosen(desk):
    w = desk.window
    kept = lambda: json.loads(config.FILE.read_text())["night"]  # noqa: E731
    w.controls["night to play"].press()
    on = w.night.controls
    assert w.page == "Night to play" and "Night to play" in w.back.text
    assert w.night.choice.winfo_manager() and {name for name, control in on.items() if control.on} == {"pick", "game 1", "night 1", "Easy"}
    for name in ("game 2", "night 4", "Nightmare"):
        on[name].press()
    assert w.cfg["night"] == kept() == {"game": 2, "night": 4, "level": "Nightmare"}
    assert {name for name, control in on.items() if control.on} == {"pick", "game 2", "night 4", "Nightmare"}
    on["pick"].press()
    assert kept() is False and not w.night.choice.winfo_manager()
    on["pick"].press()
    assert kept() == {"game": 2, "night": 4, "level": "Nightmare"}, "it is still the one from before"
    w.back.press()
    assert w.page == "Home"


def test_every_night_of_the_game_can_be_chosen(desk):
    w = desk.window
    w.controls["night to play"].press()
    for n in range(1, 7):
        w.night.controls[f"night {n}"].press()
        assert w.cfg["night"]["night"] == n
    for level in picker.LEVELS:
        w.night.controls[level].press()
        assert w.cfg["night"]["level"] == level


def test_an_account_can_have_its_own_night(desk):
    desk.open = [7]
    desk.sign_in(7, "Kiki_77")
    desk.look()
    w = desk.window
    w.accounts[7].clicked(10)
    w.own.press()
    w.own_options.controls["night to play"].press()
    w.night.controls["night 3"].press()
    desk.look()
    assert w.page == "Night to play" and w.cfg["night"] is None
    assert w.runner.bots[7].cfg["night"] == {"game": 1, "night": 3, "level": "Easy"}
    w.back.press()
    assert w.page == "Account" and "Kiki_77" in w.back.text
    assert w.own_options.controls["night to play"].below == "Game 1, Night 3, Easy"
    w.own_options.controls["night to play"].press()
    desk.open = []                                                  # its window closes meanwhile
    desk.look()
    assert w.page == "Home"


def test_the_first_page_shows_the_night_that_gets_played(desk):
    """The only account has settings of its own, so the night of all does nothing for it."""
    desk.open = [7]
    desk.sign_in(7, "Kiki_77")
    desk.look()
    w, line = desk.window, desk.window.controls["night to play"]
    w.accounts[7].clicked(10)
    w.own.press(), w.back.press()
    w.cfg["night"] = {"game": 2, "night": 3, "level": "Easy"}               # chosen on this page while that was off
    w.refresh()
    assert w.page == "Home" and line.below == "Game 1, Night 1, Easy"
    line.press()
    w.night.controls["night 5"].press()
    desk.look()
    assert w.page == "Night to play" and w.runner.bots[7].cfg["night"] == {"game": 1, "night": 5, "level": "Easy"}
    assert w.cfg["night"] == {"game": 2, "night": 3, "level": "Easy"}
    w.back.press()
    assert w.page == "Account" and w.own.on, "here one sees that it has its own"
    w.own.press(), w.back.press()
    assert line.below == "Game 2, Night 3, Easy"


def test_the_night_of_all_says_for_whom_it_does_not_count(desk):
    desk.open = [7, 8]
    desk.sign_in(7, "Kiki_77"), desk.sign_in(8, "Momo88")
    desk.look()
    w, line = desk.window, desk.window.controls["night to play"]
    line.press()
    assert not w.night.theirs
    w.back.press(), w.accounts[7].clicked(10), w.own.press(), w.back.press()
    line.press()
    w.night.controls["night 3"].press()
    assert line.below == "Game 1, Night 3, Easy" and [(one.text, one.below) for one in w.night.theirs.values()] == [("Kiki_77", "Its own: Game 1, Night 1, Easy")]
    w.night.theirs[7].press()
    assert w.page == "Night to play" and not w.night.theirs and w.night.controls["night 1"].look == "picked"
    w.night.controls["night 2"].press()
    assert [w.runner.bots[hwnd].cfg["night"]["night"] for hwnd in (7, 8)] == [2, 3]
    w.back.press(), w.own.press(), w.back.press()
    line.press()
    assert not w.night.theirs, "it plays like the others again"


@pytest.mark.parametrize("own", [True, False], ids=["with settings", "without"])
def test_the_name_of_an_account_comes_while_its_night_is_chosen(desk, own):
    """The settings of that name count from then on, so it has to be those that are changed. And they stay switched on."""
    desk.open = [7]
    desk.look()
    w = desk.window
    w.accounts[7].clicked(10)
    w.own.press(), w.own_options.controls["night to play"].press()
    w.cfg["accounts"]["Kiki_77"] = {**{k: w.cfg[k] for k in config.PER_ACCOUNT}, "own": own, "night": {"game": 2, "night": 5, "level": "Hard"}}
    desk.sign_in(7, "Kiki_77")
    desk.look()
    assert w.page == "Night to play" and w.night.controls["night 5"].look == "picked"
    w.night.controls["night 2"].press()
    assert w.runner.bots[7].cfg["night"] == w.cfg["accounts"]["Kiki_77"]["night"] == {"game": 2, "night": 2, "level": "Hard"}
    w.back.press()
    assert w.page == "Account" and w.own.on


def test_another_account_signs_in_while_its_night_is_chosen(desk):
    """That one has no settings of its own, so there is nothing to choose for it."""
    desk.open = [7]
    desk.sign_in(7, "Kiki_77")
    desk.look()
    w = desk.window
    w.accounts[7].clicked(10)
    w.own.press(), w.own_options.controls["night to play"].press()
    desk.sign_in(7, "Momo88"), w.runner.names.forget(7)
    desk.look()
    assert w.page == "Account" and "Momo88" in w.back.text and not w.own.on


def test_what_needs_you_is_in_amber(desk):
    desk.open = [7]
    desk.look()
    w, b = desk.window, desk.window.runner.bots[7]
    b.cfg["night"], b.cfg["elevator"], b.hits = False, False, {"choose_game": None}           # that title is on the page where you pick one
    for running, screen, needs in ((False, "question", True), (False, "lobby", False), (True, "lobby", True), (False, "choose", True)):
        w.runner.running, b.screen = running, screen
        w.refresh()
        assert (w.accounts[7].itemcget(w.accounts[7].second, "fill") == app.ui.AMBER) == needs, screen
        assert (w.accounts[7].below == "Walk into an elevator") == (running and screen == "lobby")
    w.runner.running = False


def test_tells_you_to_walk_only_when_it_does_not_go_there_by_itself(desk):
    desk.open = [7]
    desk.look()
    w, r = desk.window, desk.window.runner
    b = r.bots[7]
    r.running, b.screen, b.trouble, b.since = True, "lobby", "back in the lobby after a match", app.time.monotonic() - 400
    w.controls["elevator"].press()

    def line():
        w.refresh()
        return w.accounts[7].below, w.accounts[7].alarm, w.hint["text"]
    yours = "Walk into an elevator", True, app.ADVICE["Walk"]
    assert line() == ("In the lobby", False, ""), "it is about to look around"
    b.way = SimpleNamespace(state=lambda: "Going to an elevator", failed=None, knows_not=False)
    assert line() == ("Going to an elevator", False, "")
    b.way.knows_not = True
    assert line() == yours
    b.way.knows_not, b.way.failed = False, "something is in the way"
    assert line() == yours
    b.way, b.goes = None, 0
    assert line() == yours
    b.goes = 3
    assert line()[0] == "In the lobby"
    w.controls["elevator"].press()
    assert line() == yours
    r.running = False


def test_says_what_to_do_next(desk):
    """Below the accounts, where somebody new looks: open the game, start, walk into an elevator. And nothing once it plays."""
    w, r = desk.window, desk.window.runner
    hint = lambda: (w.refresh(), w.hint["text"])[1]  # noqa: E731
    assert hint() == app.NO_GAME and w.nobody["fg"] == ui.DIM
    r.running = True
    assert hint() == app.NO_GAME and w.nobody["fg"] == ui.AMBER, "F1 without a game: it seems to do nothing"
    r.running, desk.open = False, [7]
    desk.look()
    b = r.bots[7]
    b.screen = "lobby"
    assert hint() == app.FIRST_WALK and "walk into an elevator" in app.FIRST_WALK
    w.controls["elevator"].press()
    assert hint() == app.FIRST_STEPS and "by itself" in app.FIRST_STEPS
    w.controls["elevator"].press()
    for running, screen, says in ((False, "lobby", app.FIRST_WALK), (True, "lobby", app.ADVICE["Walk"]), (True, "match", ""),
                                  (False, "choose", app.STOPPED), (True, "choose", ""), (False, "match", "")):
        r.running, b.screen = running, screen
        assert hint() == says, (running, screen)
    r.play(7, False)
    assert hint() == app.SWITCH_ON
    desk.open = [7, 8]
    desk.look()
    assert hint() == app.SWITCH_ON + "\n\n" + app.OWN_NIGHT
    r.play(7, True)
    assert hint() == app.OWN_NIGHT, "it is in a match"
    assert w.hint.winfo_manager() and w.column.inside.pack_slaves()[-1] is w.hint, "below the accounts"


def test_says_what_to_do_about_what_is_in_amber(desk):
    """What stops an account goes before one that only has to walk into an elevator. Whose it is only counts with several."""
    desk.open = [7, 8]
    desk.sign_in(7, "Kiki_77"), desk.sign_in(8, "Momo88")
    desk.look()
    w, r = desk.window, desk.window.runner
    r.running, r.chosen = True, {7, 8}
    r.bots[7].screen, r.bots[8].screen = "lobby", "question"
    w.refresh()
    assert w.hint["text"] == "Momo88: " + app.ADVICE["Roblox"]
    r.bots[8].screen = "match"
    w.refresh()
    assert w.hint["text"] == "Kiki_77: " + app.ADVICE["Walk"]
    r.bots[7].screen, desk.open = "question", [7]
    desk.look(), setattr(r.bots[7], "screen", "question"), w.refresh()
    assert w.hint["text"] == app.ADVICE["Roblox"]
    r.running = False


def test_there_is_advice_for_every_line_that_needs_you():
    lines = ["Stuck? Have a look", "Pick a night", "Walk into an elevator", "Disconnected", "Roblox asks something", "Can't see it", "Roblox has an update",
             "Can't see the money", "Can't reconnect", "Can't read its font", "Lost the last 5 nights", "No unit slot is on", "Minimized, 3 won",
             "Controller connected"]
    assert all(any(line.startswith(begins) for line in lines) for begins in app.NEEDS_YOU)
    for line in lines:
        assert app.next_step([None], set(), True, [("Kiki_77", line)]), line
    assert "updates itself" in str(app.next_step([None], set(), True, [("Kiki_77", "Roblox has an update")]))


def test_the_advice_is_about_what_it_can_not_read():
    assert "open it again" in app.next_step([None], set(), True, [("Kiki_77", "Roblox needs a restart")])
    assert "join again" in app.next_step([None], set(), True, [("Kiki_77", "Roblox is frozen")])
    assert "Bloxstrap" in app.next_step([None], set(), True, [("Kiki_77", "Can't read its font")])


def test_says_what_to_do_about_another_font_also_before_start(desk, monkeypatch):
    monkeypatch.setattr(app.system, "grab", lambda win: np.zeros_like(FRAME))        # it can read nothing there
    desk.open, desk.fonts = [7], [7]
    desk.look()
    w = desk.window
    shown = lambda: (w.accounts[7].below, w.accounts[7].alarm, w.hint["text"])
    assert shown() == ("Can't read its font", True, app.ADVICE["Can't read its"])
    w.runner.running, w.runner.bots[7].screen = True, "lobby"              # walking into an elevator wouldn't help
    w.refresh()
    w.runner.running = False
    assert shown() == ("Can't read its font", True, app.ADVICE["Can't read its"])


def test_says_how_an_account_gets_its_own_night(desk):
    desk.open = [7, 8]
    desk.look()
    w = desk.window
    w.accounts[7].clicked(10)
    assert w.why_own.winfo_manager() and not w.own_options.winfo_manager()
    w.own.press()
    assert not w.why_own.winfo_manager() and w.own_options.winfo_manager()
    w.own.press()
    assert w.why_own.winfo_manager()


def test_says_that_you_pick_the_night_only_when_you_do(desk):
    w = desk.window
    w.controls["night to play"].press(), w.refresh()
    assert w.night.choice.winfo_manager() and not w.night.yours.winfo_manager()
    w.night.controls["pick"].press()
    assert w.night.yours.winfo_manager() and not w.night.choice.winfo_manager()
    w.night.controls["pick"].press()
    assert w.night.choice.winfo_manager() and not w.night.yours.winfo_manager()


def test_the_menu_says_where_the_log_is_sent(receiver, desk):
    assert [name for name in app.MENU if desk.window.menu[name].after_text] == ["Log"]


def test_trouble_that_lasts_is_in_amber(desk):
    """In the words of a player, and only while it plays. What is over in seconds is none."""
    desk.open = [7]
    desk.look()
    w, b, now = desk.window, desk.window.runner.bots[7], app.time.monotonic()
    w.runner.running, b.match, b.cfg["vote_steps"] = True, botmod.Match(now, wave=7, total=15), [[0.5, 0.5, 1]]

    def line(screen, seconds, hits={}, **more):
        """What it says about that screen after so many seconds, and whether that is in amber."""
        b.screen, b.since, b.hits = screen, now - seconds, hits
        b.__dict__.update(more)
        b.trouble = b.problem()
        w.refresh()
        return w.accounts[7].below, w.accounts[7].alarm
    assert line("match", 400) == ("Wave 7 of 15", False)
    b.match.blind = now - 60
    assert line("match", 400) == ("Can't see the money", True)
    assert line("hidden", 400) == ("Minimized", True)                       # that is what you have to do something about
    b.match.blind = None
    gone, strange, nights = {"number": 277, "button": True}, {"strange": True}, {"choose_game": None}
    assert line("error", 400, gone, reconnects=1) == ("Reconnecting", False)
    assert line("error", 5, gone, reconnects=0) == ("Can't reconnect", True)
    assert line("end", 5, strange) == ("Match over", False) and line("end", 400, strange) == ("Stuck? Have a look", True)
    assert line("choose", 5, nights) == ("Picking a night", False)
    assert line("choose", 400, nights) == ("Stuck? Have a look", True)
    assert line("choose", 400, nights, who="you", vote_at=now + 60) == ("Waits while you pick", False)
    assert line("votes", 400, other_nights=3) == ("About to start", False)   # somebody else voted for that one
    w.runner.running = False
    assert line("end", 400, strange) == ("Match over", False)


def test_says_when_no_unit_slot_is_on(desk):
    """A tester had switched off all of them for one account, and it lost night after night without a unit."""
    desk.open = [7]
    desk.look()
    w, b, now = desk.window, desk.window.runner.bots[7], app.time.monotonic()
    w.runner.running, b.cfg["elevator"] = True, False

    def line(slots, endless_slots, endless=False, screen="match", wave=7):
        b.cfg.update(slots=slots, endless_slots=endless_slots)
        b.screen, b.endless, b.match = screen, endless, botmod.Match(now, wave=wave, total=0 if endless else wave and 15)
        w.refresh()
        return w.accounts[7].below, w.accounts[7].alarm
    assert line([], ["1"]) == line(["1"], [], True) == ("No unit slot is on", True)
    assert line([], ["1"], True)[1] is line(["1"], [])[1] is False
    assert line([], ["1"], wave=None)[1] is False                  # started in the middle, so it may be Endless
    assert line([], [], screen="lobby") == ("Walk into an elevator", True)
    b.last, b.hits, b.screen = b.match, {"you_lost": True}, "end"
    assert b.problem() is None, "nobody has to look for a bug then"
    b.cfg["slots"] = ["1"]
    assert b.problem() == "lost the night without placing a unit"


def test_many_nights_lost_in_a_row_are_in_amber(desk):
    desk.open = [7]
    desk.look()
    w, b = desk.window, desk.window.runner.bots[7]
    w.runner.running, b.match, b.cfg["elevator"] = True, botmod.Match(app.time.monotonic(), wave=7, total=15), False

    def line(in_a_row, screen="match", endless=False):
        b.stats.update(losses=40, lost_in_a_row=in_a_row)
        b.screen, b.endless = screen, endless
        w.refresh()
        return w.accounts[7].below, w.accounts[7].alarm
    assert line(4) == ("Wave 7 of 15, 40 lost", False)
    assert line(5) == line(5, "end") == ("Lost the last 5 nights", True) and line(40) == ("Lost the last 40 nights", True)
    assert line(5, endless=True) == ("Wave 7 of 15, 40 lost", False)
    assert line(5, "lobby") == ("Walk into an elevator", True)
    w.runner.running = False
    assert line(5) == ("Wave 7 of 15, 40 lost", False)


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3])
def test_how_it_went_has_room_next_to_the_switch(desk, monkeypatch, scale):
    """What is too long gets shorter. Cut at its end, nobody would see how many were lost."""
    monkeypatch.setattr(app.ui, "S", scale)
    desk.open = [7]
    desk.look()
    w, b, wave = desk.window, desk.window.runner.bots[7], 17
    row, b.state = w.accounts[7], lambda: f"Wave {wave} of 20"
    for won, lost in ((3, 1), (23, 40), (103, 40 if ui.MAC else 240)):          # its letters are wider
        b.stats.update(wins=won, losses=lost)
        w.refresh()
        counts = f"{won} won, {lost} lost"               # alone where the letters are widest, as on some Macs
        assert row.below in [f"{start}, {counts}" for start in ("Wave 17 of 20", "Wave 17/20", "Wave 17")] + [counts]
        assert row.below == row.itemcget(row.second, "text"), "all of it has room"
    forms = set()
    for wave in range(10, 20):                          # a 1 is narrower, but the line doesn't change its form with every wave
        for lost in range(10, 20):
            b.stats.update(wins=3, losses=lost)
            w.refresh()
            forms.add(re.sub(r"\d", "0", row.below))
    assert len(forms) == 1
    for state in "Waits while you pick", "Waits for the elevator", "Going to an elevator":
        b.state = lambda: state  # noqa: B023
        w.refresh()
        assert row.below == row.itemcget(row.second, "text") == state


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3])
def test_six_buttons_fit_next_to_each_other(desk, monkeypatch, scale):
    monkeypatch.setattr(app.ui, "S", scale)
    options = app.Options(desk.window, None, None, None)
    options.slots.pack(), options.lifts.pack()           # what is only there when you want to choose
    for page in options, app.Night(desk.window, None, None, None):
        page.update_idletasks()
        assert 0.97 * 200 * scale < page.winfo_reqwidth() <= round(200 * scale)
        page.destroy()


def test_every_page_opens(desk):
    w = desk.window
    for name in ("Settings", "Night guide", "Log", "Help", "Home"):
        w.show(name)
        assert w.page == name


# ---------------------------------------------------------------- a newer version

@pytest.fixture
def newer(desk, monkeypatch):
    """A newer version is ready to go in. newer.gone: what was put in so far."""
    u, gone = desk.window.updates, []

    def go():
        u.going = True
        gone.append(u.ready[0])
    monkeypatch.setattr(u, "go", go)
    u.ready = "9.9.9", Path("9.9.9 new.exe")
    return SimpleNamespace(window=desk.window, updates=u, gone=gone)


def test_one_from_the_last_time_goes_in_as_soon_as_the_app_is_open(newer):
    w = newer.window
    newer.updates.waited = True
    w.refresh(), w.refresh()
    assert newer.gone == ["9.9.9"] and "9.9.9 goes in now" in w.line.cget("text") and popup(w) is None
    assert w.cfg["update_tried"] == "9.9.9"


def test_closes_once_the_new_one_is_there(newer):
    w = newer.window
    newer.updates.waited = True
    w._tick()
    assert newer.gone and not w.closed
    newer.updates.there = True
    w._tick()
    assert w.closed


def test_a_newer_version_waits_for_you(newer):
    """You may be picking a night right then, and it would miss that."""
    w = newer.window
    w.refresh(), w.refresh()
    assert newer.gone == [] and w.get.winfo_manager() and w.get.text == "Update to 9.9.9"
    w.get.press(), w.get.press()
    assert newer.gone == ["9.9.9"]


@pytest.mark.parametrize("when", ["before it is found", "long before it is found"])
def test_a_newer_version_waits_once_you_have_begun(newer, monkeypatch, when):
    w = newer.window
    newer.updates.waited = True
    if when == "long before it is found":                # GitHub took that long to answer
        monkeypatch.setattr(app.time, "monotonic", lambda real=app.time.monotonic: real() + 60)
    else:
        w.runner.toggle()
    w.refresh(), w.refresh()
    assert newer.gone == [] and w.get.text == "Update to 9.9.9"


def test_a_newer_version_stays_out_once_that_is_switched_off(newer):
    newer.updates.waited = True
    newer.window.controls["updates"].press()
    newer.window.refresh()
    assert newer.gone == []


def test_a_newer_version_that_could_not_go_in(newer, monkeypatch):
    """No right to write there, or a virus scanner in between: this one stays, with a button to the download."""
    opened = []
    monkeypatch.setattr(app.webbrowser, "open", opened.append)
    w, u = newer.window, newer.updates
    u.waited = True
    w.refresh()
    u.ready, u.by_hand, u.going = None, "9.9.9", False
    w.refresh()
    assert w.get.winfo_manager() and w.get.text == "Get version 9.9.9"
    w.get.press()
    assert opened == [updates.PAGE] and len(newer.gone) == 1


def popup(window):
    """What the small window about a newer version says, and its buttons. None when there is none."""
    n = window.news
    return n and (n.head.cget("text"), [b.text for b in (n.yes, n.no) if b.winfo_manager() and n.row.winfo_manager()])


def test_a_small_window_says_that_there_is_a_newer_version(newer):
    w = newer.window
    w.refresh(), w.refresh()
    assert popup(w) == ("FNTD Looter 9.9.9 is out", ["Update now", "Later"]) and newer.gone == []
    w.news.yes.press(), w.refresh()
    assert newer.gone == ["9.9.9"] and popup(w) == ("Updating to 9.9.9", [])       # until the new one is there


@pytest.mark.parametrize("how", ["the button", "the x of the window"])
def test_later_means_the_next_time_you_open_it(newer, how):
    w = newer.window
    w.refresh()
    w.news.no.press() if how == "the button" else w.tk.call(w.news.protocol("WM_DELETE_WINDOW"))
    w.refresh(), w.refresh()
    assert popup(w) is None and newer.gone == [] and w.get.text == "Update to 9.9.9"
    newer.updates.ready = "9.9.10", Path("9.9.10 new.exe")
    w.refresh()
    assert popup(w)[0] == "FNTD Looter 9.9.10 is out"


def test_the_small_window_stays_away_while_it_plays(newer):
    """It is above all others, so the clicks for the game would land on it."""
    w = newer.window
    w.runner.toggle(), w.refresh()
    assert popup(w) is None
    w.runner.toggle(), w.refresh()
    assert popup(w)
    w.runner.toggle()
    w.news.yes.press(), w.news.no.press()               # such a click, before it was gone
    w.refresh()
    assert popup(w) is None and newer.gone == []
    w.runner.toggle(), w.refresh()
    assert popup(w) and newer.gone == []


def test_the_small_window_takes_the_keyboard_from_nobody(newer, monkeypatch):
    """On a Mac the whole app would come to the front with it, over the game or whatever you do there."""
    w = newer.window
    monkeypatch.setattr(app.system, "undisturbed", lambda: False)
    w.refresh()
    assert popup(w) is None and w.get.text == "Update to 9.9.9"
    monkeypatch.setattr(app.system, "undisturbed", lambda: True)
    w.refresh()
    assert popup(w)
    monkeypatch.setattr(app.system, "undisturbed", lambda: False)
    w.refresh()
    assert popup(w), "it is there now, and stays until you say something"


def test_you_can_say_so_while_it_is_still_coming(newer):
    w, u = newer.window, newer.updates
    ready, u.ready, u.coming = u.ready, None, "9.9.9"
    w.refresh()
    assert popup(w) == ("FNTD Looter 9.9.9 is out", ["Update now", "Later"]) and not w.get.winfo_manager()
    w.news.yes.press(), w.refresh()
    assert popup(w) == ("Downloading 9.9.9", ["Later"]) and newer.gone == []
    u.ready, u.coming = ready, None
    w.refresh()
    assert newer.gone == ["9.9.9"]


@pytest.mark.parametrize("instead", ["later", "start"])
def test_you_can_think_again_while_it_is_still_coming(newer, instead):
    w, u = newer.window, newer.updates
    ready, u.ready, u.coming = u.ready, None, "9.9.9"
    w.refresh(), w.news.yes.press(), w.refresh()
    w.news.no.press() if instead == "later" else w.runner.toggle()
    w.refresh()
    u.ready, u.coming = ready, None
    w.refresh()
    if instead == "start":
        w.runner.toggle(), w.refresh()
        assert popup(w)[0] == "FNTD Looter 9.9.9 is out"
    assert newer.gone == []


def test_the_small_window_when_it_could_not_go_in(newer, monkeypatch):
    opened = []
    monkeypatch.setattr(app.webbrowser, "open", opened.append)
    w, u = newer.window, newer.updates
    w.refresh(), w.news.yes.press(), w.refresh()
    u.ready, u.by_hand, u.going = None, "9.9.9", False
    w.refresh()
    assert popup(w) == ("FNTD Looter 9.9.9 is out", ["Download", "Later"]) and opened == []
    w.news.yes.press(), w.refresh()
    assert opened == [updates.PAGE] and popup(w) is None and newer.gone == ["9.9.9"]


def test_no_small_window_once_updates_are_switched_off(newer):
    w = newer.window
    w.refresh()
    w.controls["updates"].press(), w.refresh()
    assert popup(w) is None


def test_a_newer_version_you_have_to_download_yourself(desk):
    w = desk.window
    assert not w.get.winfo_manager()
    w.updates.by_hand, w.cfg["update_tried"] = "9.9.9", "9.9.9"                 # it doesn't run on this computer
    w.refresh()
    assert w.get.winfo_manager() and w.get.text == "Get version 9.9.9"
    assert json.loads(config.FILE.read_text())["update_tried"] == "9.9.9"


def _full(cfg):
    raise OSError(28, "No space left on device")


def test_says_that_it_is_the_new_version(desk, monkeypatch):
    """Also when there is no room left for the settings: the update may have taken the last of it, and then it wouldn't open."""
    w = desk.window
    w.cfg["update_tried"] = app.__version__
    with monkeypatch.context() as disk:
        disk.setattr(config, "save", _full)
        w.say_updated(), w.refresh()
    assert f"this is version {app.__version__} now" in w.log_box.get("1.0", "end") and w.cfg["update_tried"] == ""


@pytest.mark.parametrize("tried, says", [("9.9.9", True), ("1.0.0", False), ("", False)])
def test_says_that_an_update_did_not_go_in(desk, tried, says):
    """It broke off halfway, and the installer has opened this one again. An older one you have long got past."""
    w = desk.window
    w.cfg["update_tried"] = tried
    w.say_updated(), w.refresh()
    assert ("could not go in" in w.log_box.get("1.0", "end")) is says and w.cfg["update_tried"] == tried


@pytest.mark.parametrize("how", ["the x of the window", "an update"])
def test_closes_even_if_it_cannot_save(newer, monkeypatch, how):
    """With a full disk the window stayed, but nothing in it worked any more."""
    w = newer.window
    monkeypatch.setattr(config, "save", _full)
    if how == "an update":
        newer.updates.there = True
        w.after(0, w._tick), w.update()
    else:
        w.tk.call(w.protocol("WM_DELETE_WINDOW"))
    assert app.tk._default_root is None and w.closed


# ---------------------------------------------------------------- problem reports

@pytest.fixture
def receiver(monkeypatch):
    """There is somebody to report to. receiver.got: what would have been sent. Has to come before desk."""
    r = SimpleNamespace(got=[], takes=True)
    monkeypatch.setattr(reports, "ADDRESS", "http://127.0.0.1:9/")
    monkeypatch.setattr(reports.Reports, "_send", lambda self, parts: r.got.append(parts) or r.takes)
    return r


def test_without_a_receiver_nothing_is_said_about_reports(desk):
    w = desk.window
    assert "reports" not in w.controls and "send" not in w.controls and not w.ask.winfo_manager()


@pytest.mark.parametrize("answer, kept", [("Yes", True), ("No", False)])
def test_asks_once_whether_problems_may_be_reported(receiver, desk, answer, kept):
    w = desk.window
    assert w.ask.winfo_manager() and w.cfg["reports"] is None
    w.controls[answer].press()
    assert not w.ask.winfo_manager() and json.loads(config.FILE.read_text())["reports"] is kept
    assert w.controls["reports"].on is kept
    w.controls["reports"].press()
    assert json.loads(config.FILE.read_text())["reports"] is not kept
    w.refresh()
    assert not w.ask.winfo_manager()


def test_what_goes_wrong_is_reported_with_the_log(receiver, desk):
    w = desk.window
    w.controls["Yes"].press()
    w.log("Somebody", "won, playing again")
    for part in (w.runner, w.updates):
        part.wrong(f"trouble in {type(part).__name__}")
    for _ in range(100):
        if len(receiver.got) == 2:
            break
        app.time.sleep(0.02)
    assert {r["what"] for r in receiver.got} == {"trouble in Runner", "trouble in Updates"}
    assert all("Somebody: won, playing again" in r["log"] for r in receiver.got)


def test_the_log_of_the_last_time_is_still_there(receiver, desk):
    """An update closes the app, and right after that many want to show what has happened before."""
    w = desk.window
    w.log("Somebody", "lost, playing again"), w._close()
    desk.window = w = opened()
    w.log("", "started"), w.refresh()
    shown = w.log_box.get("1.0", "end")
    assert shown.index("Somebody: lost, playing again") < shown.index("started")
    w._sending()
    assert "Somebody: lost, playing again" in receiver.got[0]["log"] and "Somebody" in w.reports.names


def test_a_button_stays_where_it_is_when_its_note_shows_up(receiver, newer):
    """The note is below it and took the room for that from the page, so the button jumped away from under the cursor."""
    w = newer.window
    w.refresh(), w.update_idletasks()
    before = w.foot.winfo_reqheight()
    for button in (w.controls["send"], w.get):
        w.tell(button.note), w.update_idletasks()
        assert len(button.note) > 60 and w.line["text"] == button.note and w.foot.winfo_reqheight() == before
    w.tell("something long " * 20), w.update_idletasks()
    assert w.foot.winfo_reqheight() > before             # nothing of it is cut off
    w.tell(None)


def test_a_mistake_in_the_window_is_reported_and_it_goes_on(receiver, desk, monkeypatch):
    w = desk.window
    w.controls["Yes"].press()
    waits = []
    with monkeypatch.context() as broken:
        broken.setattr(w, "refresh", lambda: 1 / 0)
        broken.setattr(w, "after", lambda ms, what: waits.append(what))
        w._tick()
        w._tick()
    for _ in range(100):
        if receiver.got:
            break
        app.time.sleep(0.02)
    assert waits == [w._tick, w._tick]
    assert [r["what"] for r in receiver.got] == ["window failed: ZeroDivisionError"] and "in _tick" in receiver.got[0]["log"]


def test_a_mistake_in_a_button_is_reported(receiver, desk, monkeypatch):
    w, wrong = desk.window, []
    w.runner.wrong = lambda what, bot=None, more="": wrong.append((what, "in broken" in more))

    def broken():
        raise ValueError("nobody thought of this")
    w.after(0, broken), w.after(100, w.quit)
    w.mainloop()                                         # update() never ends for a hidden window with the Tk of the older Macs
    w.refresh()
    assert wrong == [("button failed: ValueError", True)] and "nobody thought of this" in w.log_box.get("1.0", "end")


@pytest.mark.parametrize("takes, says", [(True, "Sent"), (False, "Not sent, try again")])
def test_you_can_send_the_log_yourself(receiver, desk, takes, says):
    w, receiver.takes = desk.window, takes
    desk.open = [1, 2]
    desk.look()
    w.controls["No"].press()
    w.show("Log")
    w.controls["send"].press()
    for _ in range(100):
        if w.mail != "Sending":
            break
        app.time.sleep(0.02)
    w.refresh()
    assert w.controls["send"].text == says and receiver.got[0]["picture"] is not None
    w.show("Home"), w.show("Log"), w.refresh()
    assert w.controls["send"].text == "Send this log"


# ---------------------------------------------------------------- the Discord bot

KEY = "0123456789abcdef" * 4


@pytest.fixture
def bot_there(desk, monkeypatch):
    """A pretend bot. there.got: (what it was asked, the key, what it was told). there.typed: whether somebody has typed the code. there.copied: what
    this has put in the clipboard, never that of this computer."""
    there = SimpleNamespace(window=desk.window, desk=desk, got=[], typed=False, copied=[])

    def ask(what, key="", parts=None):
        there.got.append((what, key, json.loads(parts["about"]) if parts else None))
        return (200, json.dumps({"key": KEY, "code": "K7QM-X2PD", "minutes": 15}), 0) if what == "begin" else (204 if there.typed else 202, "", 0)
    monkeypatch.setattr(posts.Posts, "_ask", staticmethod(ask))
    monkeypatch.setattr(posts, "ASKS_S", 0.01)
    monkeypatch.setattr(desk.window, "clipboard_clear", there.copied.clear)
    monkeypatch.setattr(desk.window, "clipboard_append", there.copied.append)
    return there


def all_texts(widget):
    """Every text that is in that part of the window, also what can't be seen right now."""
    texts = [str(widget.cget("text"))] if "text" in widget.keys() else []
    if isinstance(widget, app.tk.Canvas):
        texts += [widget.itemcget(i, "text") for i in widget.find_all() if widget.type(i) == "text"]
    if isinstance(widget, app.tk.Text):
        texts.append(widget.get("1.0", "end"))
    return texts + [text for one in widget.winfo_children() for text in all_texts(one)]


def until(done):
    for _ in range(200):
        if done():
            return
        app.time.sleep(0.02)
    assert done()


def test_the_discord_bot_hears_nothing_until_you_want_that(bot_there):
    w = bot_there.window
    assert w.cfg["discord"] == "" and w.controls["discord "].on and not w.linked.winfo_manager()
    w.controls["discord all"].press()
    assert w.linked.winfo_manager() and w.about_link["text"] == posts.HOW and "Link" in all_texts(w.linked)
    assert w.controls["discord all"].on and not w.controls["discord "].on
    assert json.loads(config.FILE.read_text())["discord"] == "all"
    w.controls["discord "].press()
    w._tick()
    assert not w.linked.winfo_manager() and not bot_there.got


def test_links_the_discord_bot_and_ends_that_again(bot_there):
    """The key is never in the window: people send pictures of that around."""
    w = bot_there.window
    w.controls["discord problems"].press(), w.controls["link"].press()
    until(lambda: w.posts.code)
    w.refresh()
    assert "K7QM-X2PD" in w.about_link["text"] and "Copy code" in all_texts(w.linked)
    w.controls["link"].press()
    assert bot_there.copied == ["K7QM-X2PD"] and [what for what, *_ in bot_there.got].count("begin") == 1, "the same code goes on counting"
    bot_there.typed = True
    until(lambda: w.cfg["bot_key"])
    until(lambda: w.posts.says() == posts.LINKED)
    w.refresh()
    assert w.about_link["text"] == posts.LINKED and "Unlink" in all_texts(w.linked) and json.loads(config.FILE.read_text())["bot_key"] == KEY
    assert KEY not in " ".join(all_texts(w))
    w.controls["link"].press()
    until(lambda: bot_there.got[-1][:2] == ("end", KEY))
    assert w.about_link["text"] == posts.HOW and "Link" in all_texts(w.linked) and json.loads(config.FILE.read_text())["bot_key"] == ""


def test_what_happens_in_the_game_gets_to_the_discord_bot(bot_there):
    w, desk, bot_there.typed = bot_there.window, bot_there.desk, True
    w.cfg.update(discord="all", bot_key=KEY)
    desk.open[:] = [7, 8]
    desk.sign_in(8, "Somebody")
    desk.look()
    b = w.runner.bots[8]
    b.stats["wins"] = 1
    w.runner.over(b, "won", "Wave 15 of 15"), w.runner.alert(b, "the game is frozen")
    until(lambda: len(bot_there.got) == 2)
    told = [about for _, _, about in bot_there.got]
    assert [about["post"]["title"] for about in told] == ["Won", "The game is frozen"] and {about["post"]["name"] for about in told} == {"Account 2"}
    assert [one["name"] for one in told[0]["accounts"]] == ["Account 1", "Account 2"] and "Somebody" not in json.dumps(told)
    w._open(8), w.refresh()
    assert b.name == "Somebody" and w.did["text"].endswith("The Discord bot calls it Account 2")
    b.stats["wins"], w.posts.told_at = 2, -math.inf
    w._tick()
    until(lambda: len(bot_there.got) == 3)
    assert bot_there.got[2][2]["post"] is None, "and now and then how they are doing"


# ---------------------------------------------------------------- the lines that only run when somebody opens the app

def _open(*arguments, before="", folder=ROOT):
    """Runs app.py as a program of its own, up to where its window comes. With an input: on a Mac, Tk makes a console for programs
    that have none, and with older parts from uv it doesn't find what it needs for that. The finished app does."""
    start = ("import cv2, runpy, sys, tkinter\nsys.path.insert(0, '.')\nfrom looter import system\nused = []\n"
             "cv2.setNumThreads = used.append\n"
             f"sys.argv[1:] = {list(arguments)!r}\n{before}\n"
             "runpy.run_path('app.py', run_name='__main__')")
    return subprocess.run([sys.executable, "-c", start], cwd=folder, text=True, capture_output=True, timeout=120, input="")


@pytest.mark.parametrize("arguments, waits", [([], 0), (["--updated"], 120)])
def test_starts(arguments, waits):
    """It is to use only one processor core for its pictures: more cost half as much again and aren't faster. After an
    update it tells the version before that it is there, and waits until that one has closed and the installer is through."""
    done = _open(*arguments, before="from looter import updates\nupdates.say_here = lambda: print('here')\n"
                                    "system.already_running = lambda name, wait: print(wait)\n"
                                    "tkinter.Tk.__init__ = lambda *a, **k: sys.exit(f'{used} threads')")
    assert done.stdout.split() == (["here"] if waits else []) + [str(waits)] and done.stderr.strip() == "[1] threads"


def test_shows_the_version_before_it_that_it_runs_here():
    """--check: everything as when it is opened, but for the window. A mistake in there has to come out as one."""
    assert _open("--check").returncode == 0
    assert _open("--check", before="from looter import vision\nvision.Templates.find = None").returncode == 1


def test_runs_for_somebody_with_special_letters_in_their_name(tmp_path):
    """The app lies in the user's folder, and there OpenCV can't open its pictures by itself."""
    home = tmp_path / "José 日本"
    for part in ("looter", "assets", "data"):
        shutil.copytree(ROOT / part, home / part, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "app.py", home)
    assert _open("--check", folder=home).returncode == 0


def test_says_nothing_but_what_the_mac_has_to_allow_as_long_as_that_is_missing(desk, monkeypatch):
    """What lies on top of the game makes no difference then."""
    desk.window._close()
    monkeypatch.setattr(app.system, "grab", lambda win: None)
    monkeypatch.setattr(app.system, "to_allow", lambda anew=False: ["Screen Recording"] if anew else pytest.fail("it has to ask anew"))
    w, desk.open = opened(), [1]
    desk.window = w
    desk.look()
    w.runner.running, w.runner.bots[1].dark = True, app.time.monotonic() - 100
    w.refresh()
    w.tell("")
    assert w.accounts[1].below == "Can't see it" and not w.hint["text"], (w.accounts[1].below, w.hint["text"])
    assert "Privacy & Security > Screen Recording" in w.line["text"], w.line["text"]
    assert "this Mac doesn't allow it yet: Screen Recording" in w.log_box.get("1.0", "end")
