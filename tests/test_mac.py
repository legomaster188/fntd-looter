"""The Mac code on a pretend Mac (fakemac.py), so it can be checked on any computer. The real thing is
checked by tools/mac_check.py on a real Mac."""
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from fakemac import FakeMac, Win  # noqa: E402
from looter import bot as B, inputs, picker  # noqa: E402
from looter.vision import MoneyReader, Templates  # noqa: E402
from night_page import Night  # noqa: E402
from test_bot import World  # noqa: E402

BAR = 28
GAME, BROWSER, HELPER = 501, 502, 503
FRAME = cv2.imread(str(ROOT / "tests" / "frames" / "match_eb05c0.png"))        # $2,347 on the HUD


def window_picture(game, scale):
    """What a Mac shows for the game: a grey title bar on top, everything at the screen's pixel scale."""
    h, w = game.shape[:2]
    whole = np.vstack([np.full((BAR, w, 3), 210, np.uint8), game])
    return cv2.resize(whole, (w * scale, (h + BAR) * scale), interpolation=cv2.INTER_NEAREST)


@pytest.fixture
def mac(monkeypatch):
    m = FakeMac()
    h, w = FRAME.shape[:2]
    m.apps = {GAME: "com.roblox.RobloxPlayer", BROWSER: "com.apple.Safari", HELPER: "com.roblox.RobloxPlayer.MenuBar"}
    m.windows = [Win(20, BROWSER, (0, 25, 1400, 900)),
                 Win(10, GAME, (100, 80, w, h + BAR), window_picture(FRAME, 2)),
                 Win(11, GAME, (0, -60, 1280, 52)),                          # the strip full screen keeps off the top
                 Win(12, HELPER, (900, 0, 400, 400)),
                 Win(13, GAME, (1200, 0, 300, 300), layer=25)]
    m.active = BROWSER
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return m


@pytest.fixture(params=["macOS 26 and newer", "macOS 14", "macOS 13"])
def any_mac(request, mac, monkeypatch):
    mac.this_desktop_only = request.param == "macOS 26 and newer"
    return mac, mac.load(monkeypatch, old=request.param == "macOS 13")


# ---------------------------------------------------------------- seeing

def test_finds_only_the_game_window(mac, monkeypatch):
    assert [w.hwnd for w in mac.load(monkeypatch).roblox_windows()] == [10]


def test_the_game_starts_under_the_title_bar(mac, monkeypatch):
    win, = mac.load(monkeypatch).roblox_windows()
    assert win.client_rect() == (100, 80 + BAR, FRAME.shape[1], FRAME.shape[0])


@pytest.mark.parametrize("level", ["Easy", "Medium", "Hard", "Impossible"])
def test_a_screen_with_more_colours_shows_it_the_same_page(mac, monkeypatch, level):
    """The own screen of a MacBook shows more colours than the standard ones, and Apple hands a picture out in the numbers of
    the screen unless it is asked for the standard ones. For a tester the green of what is picked was 117 251 76 then, the red
    of Hard was read as Impossible, and after every match it said that Easy can't be picked."""
    page = Night((1280, 720))
    page.game, page.night, page.level = 2, 3, level
    mac.wide = True
    mac.window(10).frame, mac.window(10).picture = (100, 80, 1280, 720 + BAR), window_picture(page.image(), 2)
    system = mac.load(monkeypatch)
    win, = system.roblox_windows()
    img = system.grab(win)
    seen = picker.read(img, Templates().find(img, "choose_game"))
    assert (seen.level, [box.colour for box in seen.nights], bool(seen.vote)) == (
        level, ["white", "white", "green", "white", "white", "white"], True)


def test_full_screen_has_no_title_bar(mac, monkeypatch):
    mac.screens = [(0, 0, 1920, 1080), (1920, 0, 2560, 1440)]
    mac.window(10).frame = (1920, 0, 2560, 1440)
    win, = mac.load(monkeypatch).roblox_windows()
    assert win.client_rect() == (1920, 0, 2560, 1440)


def test_a_window_that_has_just_closed_has_no_place(any_mac):
    """It can close between a look at it and the click, and F6 asks for its place, too. That was an error in the log of a tester. On Windows
    such a window is nowhere and has no size, so a click there finds that it isn't in front, and the cursor is outside."""
    mac, looter = any_mac
    win, = looter.roblox_windows()
    mac.windows = [w for w in mac.windows if w.number != 10]
    assert win.client_rect() == (0, 0, 0, 0)


def test_reads_the_money_on_a_retina_screen(any_mac):
    _, looter = any_mac
    win, = looter.roblox_windows()
    img = looter.grab(win)
    assert img.shape == FRAME.shape                     # one pixel per point, title bar gone
    assert MoneyReader().read(img) == 2347
    assert np.abs(img.astype(int) - FRAME.astype(int)).max() <= 1


def test_no_picture_when_the_window_closed_or_is_black_or_not_allowed(any_mac):
    mac, looter = any_mac
    win, = looter.roblox_windows()
    mac.window(10).picture = np.zeros((1496, 2560, 3), np.uint8)
    assert looter.grab(win) is None
    mac.window(10).picture, mac.screen_ok = window_picture(FRAME, 1), False
    assert looter.grab(win) is None
    mac.screen_ok = True
    assert looter.grab(win) is not None                 # works as soon as it is allowed
    mac.windows = []
    assert looter.grab(win) is None


def test_sees_the_game_on_another_desktop(any_mac):
    """Where a full screen game is while you look at the sidebar."""
    mac, looter = any_mac
    win, = looter.roblox_windows()
    mac.window(10).onscreen = False
    assert looter.roblox_windows() == [win]
    assert MoneyReader().read(looter.grab(win)) == 2347


def test_forgets_a_window_that_is_gone(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    assert len(looter.roblox_windows()) == 1
    mac.windows = [w for w in mac.windows if w.number != 10]
    assert looter.roblox_windows() == []


def put_away(mac, how):
    if how == "in the Dock":
        mac.window(10).docked = True
    else:
        mac.hidden.add(GAME)                            # with Cmd+H


@pytest.mark.parametrize("how", ["in the Dock", "hidden"])
def test_a_window_you_put_away_is_not_closed(any_mac, how):
    mac, looter = any_mac
    win, = looter.roblox_windows()
    put_away(mac, how)
    assert looter.roblox_windows() == [win]
    assert win.minimized() and looter.grab(win) is None         # so the macro opens it again


def test_a_closed_window_is_not_minimized(mac, monkeypatch):
    """Roblox can stay open without a window, and then it may keep the closed one."""
    looter = mac.load(monkeypatch)
    looter.roblox_windows()
    mac.window(10).closed = True
    assert looter.roblox_windows() == []


# ---------------------------------------------------------------- several windows

@pytest.mark.parametrize("name", ["/robloxPlayerStartedEvent", "/RobloxPlayerUniq"])
def test_frees_the_one_window_lock(mac, monkeypatch, name):
    looter = mac.load(monkeypatch)
    assert looter.several_windows(True)                 # nothing there yet: fine
    mac.semaphores = {name, "/something.else"}
    assert looter.several_windows(True)
    assert mac.semaphores == {"/something.else"}


def test_leaves_the_lock_alone_when_switched_off(mac, monkeypatch):
    mac.semaphores = {"/RobloxPlayerUniq"}
    assert not mac.load(monkeypatch).several_windows(False)
    assert mac.semaphores == {"/RobloxPlayerUniq"}


def test_finds_every_account_also_copies_of_roblox(mac, monkeypatch):
    """Tools that open several accounts on a Mac give each copy of Roblox its own name."""
    mac.apps.update({601: "com.roblox.RobloxPlayer", 602: "com.roblox.RobloxPlayer.ram.2"})
    mac.windows += [Win(21, 601, (0, 0, 1280, 748)), Win(22, 602, (50, 50, 1280, 748))]
    looter = mac.load(monkeypatch)
    assert [w.hwnd for w in looter.roblox_windows()] == [10, 21, 22]
    mac.to_front(602)
    assert looter.front() == 22


def test_knows_when_a_window_is_minimized(mac, monkeypatch):
    win, = mac.load(monkeypatch).roblox_windows()
    assert not win.minimized()
    mac.window(10).onscreen = False
    assert win.minimized()


# ---------------------------------------------------------------- the front window

def test_front_is_the_game_even_with_another_strip_of_it_on_top(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    win, = looter.roblox_windows()
    assert looter.front() == 0 and looter.front_program() == f"App {mac.windows[0].pid}"                     # the browser is in front
    assert looter.zoom(win) == 1
    mac.to_front(GAME)
    mac.windows.insert(0, mac.windows.pop(mac.windows.index(mac.window(11))))
    assert looter.front() == 10 and looter.front_program() == f"App {GAME}"


@pytest.mark.parametrize("keeps_focus", [False, True])
def test_brings_the_game_to_the_front(mac, monkeypatch, keeps_focus):
    mac.keeps_focus = keeps_focus
    looter = mac.load(monkeypatch)
    looter.roblox_windows()
    assert looter.focus(10)
    assert mac.active == GAME and mac.windows[0].pid == GAME


@pytest.mark.parametrize("how", ["in the Dock", "hidden"])
def test_opens_a_window_you_put_away(mac, monkeypatch, how):
    """And waits until it is there. On its way out of the Dock it has other sizes, and clicks would land beside the spot."""
    looter = mac.load(monkeypatch)
    win, = looter.roblox_windows()
    before = win.client_rect()
    put_away(mac, how)
    assert looter.focus(10)
    assert win.client_rect() == before and not win.minimized() and mac.active == GAME


def test_takes_the_keys_back_when_only_the_desktop_was_clicked(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    looter.roblox_windows()
    mac.to_front(GAME)
    mac.active = BROWSER                                # the game is on top but doesn't get the keys
    assert looter.focus(10)
    assert mac.active == GAME


def test_says_so_when_the_game_will_not_come_forward(mac, monkeypatch):
    mac.keeps_focus, mac.access_ok = True, False
    looter = mac.load(monkeypatch)
    looter.roblox_windows()
    assert not looter.focus(10)
    assert not looter.focus(999)


# ---------------------------------------------------------------- mouse and keys

def test_moves_then_clicks_at_that_point(mac, monkeypatch):
    monkeypatch.setattr(inputs, "system", mac.load(monkeypatch))
    inputs.Hands().click(300, 400)
    assert [e["kind"] for e in mac.posted] == [5, 5, 1, 2]
    assert [e["at"] for e in mac.posted[1:]] == [(300, 400)] * 3


def test_a_click_that_lands_while_you_move_the_mouse(mac, monkeypatch):
    """For Play Again. After it you are back in your own app, with the cursor where you had it."""
    looter = mac.load(monkeypatch)
    monkeypatch.setattr(inputs, "system", looter)
    looter.roblox_windows()
    hands, mac.at = inputs.Hands(), (900.0, 500.0)
    hands.yours()
    mac.on_event = lambda event: event.get("kind") != 2 and setattr(mac, "at", (mac.at[0] + 40, mac.at[1]))     # you go on
    with hands.anyway():
        assert hands.focus(10) and mac.active == GAME
        hands.click(300, 400)
    assert [(e["kind"], e["at"]) for e in mac.posted[1:4]] == [(5, (300, 400)), (1, (300, 400)), (2, (300, 400))]
    assert mac.active == BROWSER and mac.windows[0].pid == BROWSER
    assert (mac.posted[-1]["kind"], mac.posted[-1]["at"]) == (5, (900, 500)) and hands.user_active()


@pytest.mark.parametrize("gone", ["the app was closed", "nothing was in front"])
def test_brings_back_only_what_is_still_there(mac, monkeypatch, gone):
    looter = mac.load(monkeypatch)
    looter.roblox_windows()
    if gone == "nothing was in front":
        mac.windows, there = [], mac.windows
    back = looter.comes_back()
    if gone == "nothing was in front":
        mac.windows = there
    else:
        del mac.apps[BROWSER]
    assert looter.focus(10)
    back()
    assert mac.active == GAME


def test_nothing_hides_a_window_from_it(mac, monkeypatch):
    assert mac.load(monkeypatch).under(10) is False


def test_notices_a_click_once(mac, monkeypatch):
    m = mac.load(monkeypatch)
    assert not m.clicked() and not m.clicked()
    m.button(True)
    assert m.clicked() and not m.clicked()
    m.button(False)
    assert not m.clicked()


def test_tells_what_is_on_one_of_the_screens(mac, monkeypatch):
    mac.screens = [(0, 0, 1440, 900), (1440, -180, 1920, 1080)]
    looter = mac.load(monkeypatch)
    assert all(looter.on_screen(*at) for at in ((0, 0), (1439, 899), (1440, -180), (3359, 899)))
    assert not any(looter.on_screen(*at) for at in ((-1, 0), (1439, 900), (3360, 0), (1500, -181), (700, -1)))


def test_a_late_cursor_is_not_taken_for_yours(mac, monkeypatch):
    monkeypatch.setattr(inputs, "system", mac.load(monkeypatch))
    hands = inputs.Hands()
    mac.lag = 6
    hands.move(300, 400)
    assert not hands.user_active()


def test_keys_use_the_mac_numbers_and_ignore_what_you_hold(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    mac.held = 1 << 20                                  # Cmd: with it, Q would quit the game
    looter.key("Q", True)
    looter.key("5", False)
    assert mac.posted == [{"key": 12, "down": True, "flags": 0}, {"key": 23, "down": False, "flags": 0}]


def test_only_the_same_keys_as_on_windows_and_never_x(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    assert sorted(looter.KEYS) == ["1", "2", "3", "4", "5", "6", "A", "D", "E", "F", "LEFT", "Q", "RIGHT", "S", "W"]
    with pytest.raises(KeyError):
        looter.key("X", True)
    assert mac.posted == []


def test_x_is_a_function_of_its_own(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    looter.sell(True)
    looter.sell(False)
    assert mac.posted == [{"key": 7, "down": True, "flags": 0}, {"key": 7, "down": False, "flags": 0}]


def test_f_keys_run_their_action(mac, monkeypatch):
    class Runner:
        done = []

        def mark(self):
            self.done.append("mark")

    mac.load(monkeypatch).hotkeys({"f1": lambda: None, "f6": Runner().mark, "f7": lambda: None})
    mac.hot[97, 0]()
    assert Runner.done == ["mark"] and set(mac.hot) == {(122, 0), (97, 0), (98, 0)}


# ---------------------------------------------------------------- permissions

def test_lists_what_still_has_to_be_allowed_and_asks_for_it(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    assert looter.to_allow() == [] and mac.asked == []
    mac.screen_ok = mac.access_ok = False
    assert looter.to_allow() == ["Screen Recording", "Accessibility"]
    assert mac.asked == ["screen", "accessibility"]


def test_asks_again_when_only_the_version_before_was_allowed(mac, monkeypatch):
    """macOS takes every version for another app. It asks, but the switch of the one before is still there and on, so there is nothing to do."""
    looter = mac.load(monkeypatch)
    monkeypatch.setattr(looter.subprocess, "run", mac.tool)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    mac.screen_ok, mac.access_ok, mac.on_for_another = False, False, {"ScreenCapture", "Accessibility"}
    assert looter.to_allow(anew=True) == ["Screen Recording", "Accessibility"]
    assert mac.asked == ["screen", "accessibility"]


def test_leaves_what_you_have_allowed_alone(mac, monkeypatch):
    looter, ran = mac.load(monkeypatch), []
    monkeypatch.setattr(looter.subprocess, "run", lambda args, **_: ran.append(args))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert looter.to_allow(anew=True) == []
    mac.screen_ok = mac.access_ok = False
    looter.to_allow()                                       # a new version only tries whether it runs here
    monkeypatch.setattr(sys, "frozen", False)
    looter.to_allow(anew=True)                              # then it is Terminal that needs it
    assert not ran


def test_that_is_the_name_the_app_is_built_with(mac, monkeypatch):
    built = (Path(__file__).parent.parent / "tools" / "build.py").read_text(encoding="utf-8")
    assert f'"--osx-bundle-identifier", "{mac.load(monkeypatch).APP}"' in built


def test_finds_that_out_before_macos_11_too(mac, monkeypatch):
    """There is no function to ask. But the titles of other programs' windows are missing when pictures aren't allowed."""
    looter = mac.load(monkeypatch, before_11=True)
    assert looter.to_allow() == [] and mac.asked == []
    mac.screen_ok = False
    assert looter.to_allow() == ["Screen Recording"] and mac.asked == ["screen"]


@pytest.mark.parametrize("version, high", [("10.15.7", 22), ("11.7.10", 28), ("13.7.8", 28), ("26.1", 28)])
def test_knows_how_high_the_title_bar_is(mac, monkeypatch, version, high):
    monkeypatch.setattr("platform.mac_ver", lambda: (version, ("", "", ""), "x86_64"))
    assert mac.load(monkeypatch).TITLE_BAR == high


def test_a_mac_without_the_new_way_to_take_pictures(mac, monkeypatch):
    """Apple's ScreenCaptureKit isn't there at all before macOS 12.3, and what comes instead of an ImportError depends."""
    real = __import__

    def missing(name, *args, **more):
        if name == "ScreenCaptureKit":
            raise ValueError("dylib /System/Library/Frameworks/ScreenCaptureKit.framework could not be found")
        return real(name, *args, **more)
    monkeypatch.setattr("builtins.__import__", missing)
    assert mac.load(monkeypatch, before_11=True).SCScreenshotManager is None


# ---------------------------------------------------------------- all of it together

def test_places_units_in_a_retina_window(mac, monkeypatch):
    """The whole macro against a small game: the clicks have to land where the picture said."""
    looter, world = mac.load(monkeypatch), World(money=1000)
    names = {code: name for name, code in looter.KEYS.items()}

    def game_gets(event):
        if "at" in event:
            world.cursor = (round(event["at"][0]) - 100, round(event["at"][1]) - 80 - BAR)
            if event["kind"] == 1:
                world.on_click()
        elif event["down"]:
            world.on_key(names[event["key"]])

    mac.on_event, mac.window(10).picture = game_gets, lambda: window_picture(world.frame(), 2)
    monkeypatch.setattr(B, "system", looter)
    monkeypatch.setattr(inputs, "system", looter)
    win, = looter.roblox_windows()
    bot = B.Bot(win, {"slots": ["1", "2"], "upgrade": False, "speed": True, "maps": []}, lambda *a: None)
    bot.money.read = lambda img: world.money
    bot.match, bot.screen = B.Match(started=-100.0, sig=np.zeros((24, 48))), "match"
    hands = inputs.Hands()
    for i in range(4):
        bot.frame = looter.grab(win)
        if bot.wants_hands(float(i * 10)):
            bot.act(hands, float(i * 10))
    assert mac.active == GAME
    assert world.down["1"] + world.down["2"] == len(bot.match.units) >= 1
    assert all(u.fx * 1280 >= 500 for u in bot.match.units)        # left of 500 the preview is red


def test_finds_the_log_of_a_window_by_when_it_was_started(mac, monkeypatch, tmp_path):
    looter = mac.load(monkeypatch)
    monkeypatch.setattr(looter, "LOGS", tmp_path)
    for second, name in ((10, "before"), (21, "mine"), (24, "next")):
        (tmp_path / f"0.7.1_20261222T2236{second}Z_Player_{name}_last.log").write_text("")
    win, = looter.roblox_windows()
    assert looter.log_of(win) is None                                            # macOS doesn't always know when
    mac.started[GAME] = 1797978980.4                                             # 22:36:20.4
    assert "_mine_" in looter.log_of(win).name
    mac.started[GAME] += 3600
    assert looter.log_of(win) is None


def test_a_new_window_waits_until_the_app_is_in_front(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    assert not looter.undisturbed()
    mac.looter_in_front = True
    assert looter.undisturbed()


def test_the_work_area_leaves_out_the_menu_bar_and_the_dock(mac, monkeypatch):
    assert mac.load(monkeypatch).work_area() == (0, 25, 2560, 1370)


def test_tells_how_much_memory_the_mac_has(mac, monkeypatch):
    looter = mac.load(monkeypatch)
    monkeypatch.setattr(looter.os, "sysconf", {"SC_PAGE_SIZE": 16384, "SC_PHYS_PAGES": 524288}.get, raising=False)
    assert looter.memory() == (8.0, None)
