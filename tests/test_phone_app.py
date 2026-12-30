"""What the app on a phone calls (looter/phone.py), and whether both languages mean the same by it."""
import ast
import inspect
import itertools
import json
import re
import threading
import time
from pathlib import Path

import numpy as np
import pytest

import phone
from practice import at
from test_phone_practice import NIGHT_1, Night

ROOT = Path(__file__).resolve().parent.parent
JAVA = ROOT / "android" / "app" / "src" / "main" / "java" / "fntd" / "looter"


@pytest.fixture
def app(tmp_path):
    with phone.on_android(tmp_path) as app:
        yield app
        app.phone.end()


class Slow(phone.Shown):
    """The same picture again and again, in real time."""
    now = property(lambda self: time.monotonic(), lambda self, to: None)

    def advance(self, seconds):
        time.sleep(min(seconds, 0.02))


def begin(app, thread=True, world=None):
    bridge = phone.Bridge(world or Slow("calm"))
    app.phone.begin(bridge, "0.1, a phone", thread)
    return bridge


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "that never came"
        time.sleep(0.01)
    return True


def started(app, monkeypatch, *pictures):
    """START was pressed on a phone that shows this. Everything goes by the clock of its world, and what goes wrong is in `wrong`."""
    world = phone.Shown(*pictures)
    monkeypatch.setattr(time, "sleep", lambda s: world.advance(max(0.001, s)))         # one that is too short to count would never end
    monkeypatch.setattr(time, "monotonic", lambda: world.now)
    bridge = begin(app, False, world)
    bridge.wrong, app.phone.runner.wrong = [], lambda what, *_: bridge.wrong.append(what)
    app.phone.play(True)
    return bridge


def goes_on(app, bridge, seconds):
    """What the bar says after so long."""
    end = bridge.world.now + seconds
    while bridge.world.now < end:
        app.phone.runner.turn()
        app.phone.runner._rest()
    return shown(bridge)[-1][0]


def shown(bridge):
    """What the bar got to know."""
    return [it for it in bridge.said if isinstance(it, tuple)]


def notes(bridge):
    return [it for it in bridge.said if isinstance(it, str)]


# ---- start and stop
def test_begins_once(app):
    """The app begins when its page is opened, and again when it gets switched on."""
    begin(app)
    runner, threads = app.phone.runner, threading.active_count()
    begin(app)
    assert app.phone.runner is runner and threading.active_count() == threads


def test_takes_no_pictures_while_it_does_not_play(app):
    bridge = begin(app)
    time.sleep(0.8)
    assert bridge.asked < 0 and not bridge.lit and not app.phone.runner.running


def test_plays_until_it_is_stopped(app):
    bridge = begin(app)
    assert app.phone.play(True) and app.phone.runner.running
    until(lambda: bridge.lit == [True] and shown(bridge)[-1][1] and "match started" in "".join(notes(bridge)))
    assert not app.phone.play(False)
    until(lambda: bridge.lit == [True, False] and shown(bridge)[-1] == ("", False))
    last = bridge.asked
    time.sleep(0.8)
    assert bridge.asked == last
    assert app.phone.play(True) and until(lambda: bridge.asked > last)


def test_start_twice_is_still_start(app):
    begin(app)
    assert app.phone.play(True) and app.phone.play(True) and app.phone.runner.running
    assert not app.phone.play(False) and not app.phone.play(False) and not app.phone.runner.running


def test_a_mistake_does_not_end_it(app, monkeypatch):
    bridge = begin(app)
    fails = iter([True])
    real = app.runner.Runner.turn
    monkeypatch.setattr(app.runner.Runner, "turn", lambda self: 1 / 0 if next(fails, False) else real(self))
    app.phone.play(True)
    until(lambda: any("ZeroDivisionError" in line for line in notes(bridge)) and bridge.asked > 0)


# ---- what it says
def test_the_log_is_about_no_account(app):
    """There is only one here."""
    bridge = begin(app)
    app.phone.play(True)
    until(lambda: any("match started" in line for line in notes(bridge)))
    assert not any("ccount" in line for line in notes(bridge)), notes(bridge)


def test_nobody_else_places_units_for_it(app):
    """A PC knows your other accounts in the same match: its boosters wait for the units of those, and go to them. A phone has only one, and no
    log that tells which server that is on."""
    begin(app, thread=False)
    app.phone.runner.refresh()
    bot, = app.phone.runner.bots.values()
    bot.match = app.bot.Match(time.monotonic(), map=app.plans.MAPS[0])
    assert bot.others() == [] and bot.server == "" and not bot._allies() and not bot._theirs() and not bot._ahead()


def test_the_bar_says_when_it_waits_for_you(app):
    bridge = begin(app)
    app.phone.play(True)
    until(lambda: shown(bridge)[-1:] and shown(bridge)[-1][0].startswith("Wave"))
    bridge.yours = bridge.world.now
    until(lambda: shown(bridge)[-1] == ("Waits for you", True))


@pytest.mark.parametrize("screen, says", [("lobby", "Walk into an elevator"), ("hidden", "Open the game"), ("choose", "Picking a night"),
                                          ("question", "Roblox asks something")])
def test_the_bar_says_what_to_do(app, screen, says):
    begin(app, thread=False)
    app.phone.change("elevator", "false")
    app.phone.play(True)
    app.phone.bot.screen = screen
    assert app.phone.doing() == says


def test_the_bar_says_what_is_wrong(app):
    """In the words of the PC. Otherwise it would say "Wave 7 of 15" for as long as something covers the money."""
    begin(app, thread=False)
    app.phone.change("elevator", "false")
    app.phone.play(True)
    b, now = app.phone.bot, time.monotonic()
    b.screen, b.since, b.match = "match", now - 400, app.bot.Match(now - 400, wave=7, total=15)

    def says(lost=0):
        b.stats["lost_in_a_row"], b.trouble = lost, b.problem()
        return app.phone.doing()
    assert says() == says(4) == "Wave 7 of 15" and says(5) == "Lost the last 5 nights"
    b.match.blind = now - 60
    assert says() == "Can't see the money"
    b.match.blind, b.screen = None, "question"
    assert says() == "Roblox asks something"
    b.screen = "lobby"
    assert says(5) == "Walk into an elevator"


def test_the_bar_says_how_far_endless_is(app):
    begin(app, thread=False)
    app.phone.play(True)
    b = app.phone.bot
    b.screen, b.match = "match", app.bot.Match(time.monotonic(), wave=48)
    b.match.units = [app.bot.Unit(0.5, 0.5, "2")]
    assert app.phone.doing() == "Endless, wave 48"
    b.match.to_sell = []
    assert app.phone.doing() == "Selling units"


def test_robloxs_own_pages_are_not_the_game(app, monkeypatch):
    """They are upright, and its bar is there as well. There is nothing wrong then: you only have to open the game. The same when Roblox
    has closed that. The log says why it waits, once each time, also when a picture is missing now and then."""
    pages = np.full((1561, 720, 3), 30, np.uint8)
    bridge = started(app, monkeypatch, pages)
    takes, asked = bridge.picture, itertools.count(1)
    bridge.picture = lambda: takes() if next(asked) % 5 else None
    assert goes_on(app, bridge, 2) == "Open the game" == goes_on(app, bridge, 60) and not bridge.done
    bridge.world.all = [phone.shot("calm")]
    assert goes_on(app, bridge, 5) == "Wave 1 of 15"
    bridge.world.all, taps = [pages], len(bridge.done)
    assert goes_on(app, bridge, 2) == "Open the game" == goes_on(app, bridge, 60) and len(bridge.done) == taps
    said = [line for line in notes(bridge) if "page" in line or "picture" in line]
    assert said == ["the screen is: one of Roblox's own pages, so it waits until you open the game"] * 2 and not bridge.wrong, (said, bridge.wrong)


def test_it_says_when_android_gives_no_pictures(app, monkeypatch):
    """The game is there, but it can't see it. That can be so on some kind of phone from the start, so the maker of this has to know, too."""
    bridge = started(app, monkeypatch, "calm")
    assert goes_on(app, bridge, 5) == "Wave 1 of 15"
    takes, bridge.picture = bridge.picture, lambda: None
    assert goes_on(app, bridge, 15) == "Wave 1 of 15" and not bridge.wrong                # a moment without one is nothing
    assert goes_on(app, bridge, 60) == "Can't see the game" and bridge.wrong == ["Android gives no pictures of the game"], bridge.wrong
    line, = [line for line in notes(bridge) if "pictures" in line]
    assert "Android" in line and "restart" in line and "window" not in line
    bridge.picture = takes
    assert goes_on(app, bridge, 5) == "Wave 1 of 15"


UNKNOWN, NO_MONEY = np.full((720, 1561, 3), (180, 140, 90), np.uint8), phone.shot("calm").copy()
NO_MONEY[196:226, 640:920] = 40


@pytest.mark.parametrize("before, away", [(None, 200), (UNKNOWN, 200), ("calm", 400), (NO_MONEY, 200)],
                         ids=["no picture", "a page it doesn't know", "the same wave", "no money"])
def test_what_was_before_stop_does_not_count(app, monkeypatch, before, away):
    """It doesn't look until START, so it can't say for how long anything has been so. A PC goes on looking meanwhile. When you have only just come
    back to the game, there is no picture for a moment after START either."""
    bridge = started(app, monkeypatch, "calm")
    takes = bridge.picture

    def shows(what, seconds):
        bridge.picture = (lambda: None) if what is None else takes
        bridge.world.all = [phone.shot(what) if isinstance(what, str) else what]
        return goes_on(app, bridge, seconds)

    shows("calm", 5)
    shows(before, 25)
    app.phone.play(False)
    bridge.world.advance(away)
    bridge.wrong.clear()
    app.phone.play(True)
    assert shown(bridge)[-1][0] == shows(None, 1) == "Looking" and not bridge.wrong, (shown(bridge)[-1], bridge.wrong)
    assert not shows(before, 1).startswith(("Can't", "Stuck")) and not bridge.wrong, bridge.wrong


def test_a_long_call_in_a_match_is_no_problem(app, monkeypatch):
    """The game goes on meanwhile. When it is back, a wave from before that says nothing, nor does money that couldn't be read then."""
    bridge = started(app, monkeypatch, "calm")
    goes_on(app, bridge, 5)
    for before, seconds in (phone.shot("calm"), 400), (NO_MONEY, 200):
        bridge.world.all = [before]
        goes_on(app, bridge, 3)
        bridge.there = False
        assert goes_on(app, bridge, seconds) == app.phone.SAYS["Minimized"]
        bridge.there, bridge.world.all = True, [phone.shot("enemies")]
        assert goes_on(app, bridge, 1).startswith("Wave") and not bridge.wrong, bridge.wrong


def test_a_long_pause_after_play_again_is_no_problem(app, monkeypatch):
    """A player came back to the page for picking after 20 minutes, and a report said that it was stuck on Endless. The title there was in
    another language, so at first that could be the page of Endless."""
    bridge = started(app, monkeypatch, "end_lost")
    goes_on(app, bridge, 4)
    assert bridge.done                                                                   # YES
    app.phone.play(False)
    bridge.world.advance(1200)
    page = phone.shot("choose")
    at = app.vision.Templates().find(page, "choose_game").center
    page[at[1] - 30:at[1] + 30, at[0] - 250:at[0] + 250] = 0
    bridge.world.all, bridge.wrong[:] = [page], []
    app.phone.play(True)
    assert goes_on(app, bridge, 4) == "Picking a night" and not bridge.wrong, bridge.wrong


@pytest.mark.parametrize("comes", ["the lobby", "one of Roblox's pages", "the match"])
def test_the_lobby_after_a_match_you_have_left_yourself(app, monkeypatch, comes):
    """After STOP that is no problem of the macro's. When it has seen that match again since, it is one."""
    bridge = started(app, monkeypatch, "calm")
    app.phone.change("elevator", "false")
    goes_on(app, bridge, 5)
    app.phone.play(False)
    bridge.world.advance(8)
    app.phone.play(True)
    lobby = lambda: monkeypatch.setattr(app.bot, "classify", lambda *_: ("lobby", {}))        # there is no picture of it from a phone yet
    if comes == "the lobby":
        lobby()
    elif comes == "one of Roblox's pages":
        bridge.world.all = [np.full((1561, 720, 3), 30, np.uint8)]
    goes_on(app, bridge, 5)
    lobby()
    bridge.world.all = [phone.shot("calm")]
    assert goes_on(app, bridge, 5) == "Walk into an elevator"
    assert bridge.wrong == (["back in the lobby after a match"] if comes == "the match" else []), bridge.wrong


def test_what_a_report_tells_of_a_match_is_so_on_a_phone(app, monkeypatch):
    """There is no mouse, no other window and no other account."""
    bridge = started(app, monkeypatch, "calm")
    goes_on(app, bridge, 3)
    bridge.yours = bridge.world.now
    goes_on(app, bridge, 3)
    bridge.above = [(0, 0, 1561, 720)]
    goes_on(app, bridge, 6)
    story = app.phone.bot.story()[0]
    assert re.search(r"the last wave it saw: 1, 1\d s ago\n", story) and not re.search("mouse|window|account", story), story
    assert re.search(r"\d s lost while you played yourself\n\d s lost while something else was in front\n", story), story


def test_a_night_that_can_not_be_picked(app, monkeypatch):
    """The bar says so, and the log why and what to do. It doesn't go on tapping then, until another one is chosen on the app's page."""
    bridge = started(app, monkeypatch, "choose")
    app.phone.change("night", "6")                       # that page has five
    assert goes_on(app, bridge, 5) == "Picking a night"
    assert goes_on(app, bridge, 40) == "Can't pick that night" and not bridge.done
    assert [line for line in notes(bridge) if "Night" in line] == ["There is no Night 6 on the page. Is it unlocked on this account? Choose another night in the app"]
    app.phone.change("night", "2")
    goes_on(app, bridge, 2)
    assert [(round(x, -1), round(y, -1)) for _, x, y in bridge.done] == [(1080, 310)], bridge.done


def test_another_night_is_no_advice_when_vote_does_nothing(app, monkeypatch):
    bridge = started(app, monkeypatch, "choose_vote")
    app.phone.change("level", '"Nightmare"')             # all that it wants is picked there
    assert goes_on(app, bridge, 60) == "Can't pick that night" and bridge.done
    said = [line for line in notes(bridge) if "VOTE" in line]
    assert len(said) == 1 and "another night" not in said[0] and "in the game yourself" in said[0], notes(bridge)


def test_every_text_fits_in_the_bar(app):
    """That is about 13 letters wide and has room for three lines."""
    states = re.findall(r'"([A-Z][^"]+)"', "".join(inspect.getsource(it).split('"""')[2] for it in (app.bot.Bot.state, app.phone.trouble))
                        + inspect.getsource(app.lobby.Way.state))
    assert {"Going to an elevator", "Can't see it", "Roblox asks something", "Wave {m.wave} of {m.total}", "Loading", "Can't reconnect"} <= set(states), states
    assert set(app.phone.SAYS) <= set(states)
    says = [app.phone.SAYS.get(it, it) for it in states]
    for text in [*(re.sub("{.*?}", "150", it) for it in says), app.phone.WAITS, app.phone.COVERED, app.phone.ASKS, app.phone.MISTAKE,
                 app.phone.NO_UNIT, app.phone.DEAR]:
        lines, line = 1, 0
        for word in text.split():
            lines, line = (lines, line + 1 + len(word)) if line and line + 1 + len(word) <= 13 else (lines + bool(line), len(word))
        assert lines <= 3, text


@pytest.mark.parametrize("where, what", [("bot", "classify"), ("bot", "health"), ("system", "flashes")], ids=["the page", "the match", "the round"])
def test_the_bar_says_when_everything_goes_wrong(app, monkeypatch, where, what):
    """It said "Wave 1 of 15" for the whole night, and did nothing any more."""
    bridge = started(app, monkeypatch, "calm")
    assert goes_on(app, bridge, 5) == "Wave 1 of 15"
    with monkeypatch.context() as broken:
        broken.setattr(getattr(app, where), what, lambda *_, **__: 1 / 0)
        assert goes_on(app, bridge, 45) == app.phone.MISTAKE
        assert json.loads(app.phone.state())["todo"].startswith("A mistake. This app")
    assert goes_on(app, bridge, 10).startswith("Wave")


def test_the_log_says_after_each_start_where_a_mistake_is(app, monkeypatch):
    """It said so once until the app was closed, and that can be weeks. A report that you send yourself has nothing but the log."""
    bridge = started(app, monkeypatch, "calm")
    for evening in 1, 2:
        with monkeypatch.context() as broken:
            broken.setattr(app.bot, "health", lambda *_, **__: 1 / 0)
            goes_on(app, bridge, 3)
        assert sum("Traceback" in note for note in notes(bridge)) == evening
        app.phone.play(False)
        app.phone.play(True)


def in_a_match(app, monkeypatch, slow=0.0, **more):
    """It plays on the practice map."""
    world = phone.PhoneMap([[at(-45, 45), at(-15, 20), at(40, 24)]], **more)
    world.advance(12)
    monkeypatch.setattr(time, "sleep", lambda s: world.advance(max(0.001, s)))
    monkeypatch.setattr(time, "monotonic", lambda: world.now)
    bridge = begin(app, False, world)
    bridge.slow = slow
    app.phone.play(True)
    goes_on(app, bridge, 4)
    assert app.phone.bot.screen == "match"
    return world, bridge


def test_the_bar_says_that_it_waits_when_something_covers_the_units(app, monkeypatch):
    """You have left a unit in hand, and another app lies on all of them, so it can't put that back. The bar went on with "Wave 1 of 15"."""
    world, bridge = in_a_match(app, monkeypatch, money=0)
    world.holding, world.money, bridge.yours, bridge.above = "2", 5000, world.now, [(500, 560, 1100, 720)]
    assert goes_on(app, bridge, 12) == app.phone.COVERED


def test_the_bar_does_not_say_that_it_waits_while_it_plays(app, monkeypatch):
    """The first turn after your finger can take some seconds, and the bar only heard of it at its end."""
    world, bridge = in_a_match(app, monkeypatch, 0.5, money=9000)
    bridge.yours, touch, said = world.now, bridge._touch, []
    assert goes_on(app, bridge, 1) == app.phone.WAITS
    monkeypatch.setattr(bridge, "_touch", lambda *what: said.append(shown(bridge)[-1][0]) or touch(*what))
    goes_on(app, bridge, 12)
    assert said and app.phone.WAITS not in said, said


def test_state(app):
    begin(app)
    app.phone.change("night", "3")
    assert json.loads(app.phone.state()) == {"running": False, "text": "", "todo": "", "wins": 0, "losses": 0, "runs": 0, "best_wave": 0,
                                             "night": "Game 1, Night 3, Easy"}


def test_the_page_says_what_to_do_about_what_is_wrong(app, monkeypatch):
    """On a PC a line below the accounts says it. The bar has no room for that, and once you look at the page the game isn't in front any more."""
    img = phone.shot("calm")
    img[190:228, 640:920] = img[232:270, 640:920]        # something lies on the money
    bridge = started(app, monkeypatch, img)
    assert goes_on(app, bridge, 60) == "Can't see the money"
    assert notes(bridge).count("can't read the money") == 1               # else only a report would say so
    app.phone.bot.screen = "hidden"
    app.phone.tell()
    assert app.phone.doing() == "Open the game" and json.loads(app.phone.state())["todo"].startswith("Can't see the money. Is something")
    app.phone.bot.screen, app.phone.bot.trouble = "match", None
    monkeypatch.setattr(app.phone, "trouble", lambda b: None)
    app.phone.tell()
    assert json.loads(app.phone.state())["todo"] == ""


def test_the_page_says_more_when_the_bar_sends_you_there(app):
    sends = [text for text in vars(app.phone).values() if isinstance(text, str) and text.endswith(": see the app")]
    assert {app.phone.NO_UNIT, app.phone.MISTAKE} <= set(sends)
    assert not [text for text in sends if text != app.phone.ASKS and not text.startswith(tuple(app.phone.TO_DO))]          # that one the page asks itself


def test_there_is_advice_for_all_that_needs_you(app):
    says = ("Stuck? Have a look", "Pick a night", "Walk into an elevator", "Disconnected", "Roblox asks something", "Can't see the money",
            "Can't reconnect", "Can't see it", "Lost the last 5 nights", "No unit slot is on")
    advice = lambda line: next(what for begins, what in app.phone.TO_DO.items() if line.startswith(begins))
    assert "open it again" in advice("Roblox needs a restart") and "Answer it" in advice("Roblox asks something")
    assert "5 minutes" in advice("Roblox is frozen") and "Play Store" in advice("Roblox has an update")
    for begins in app.runner.NEEDS_YOU:
        if begins == "Controller":                               # only on a PC: a finger goes where it is put, whatever is connected
            continue
        mine = [app.phone.SAYS.get(one, one) for one in says if one.startswith(begins)]
        assert mine and all(one.startswith(tuple(app.phone.TO_DO)) for one in mine), (begins, mine)


def test_counts_on_when_android_has_closed_it_in_the_middle_of_a_night(tmp_path):
    """Else the page says in the morning that it has only played since then. After START it counts from the beginning."""
    seen = []
    for by_itself in False, True, True, False:
        with phone.on_android(tmp_path) as app:
            begin(app, thread=False)
            if by_itself:
                app.phone.again()
            app.phone.play(True)
            app.phone.bot.stats["wins"] += 3
            app.phone.bot.stats["runs"] += 1
            app.phone.bot.stats["best_wave"] = max(app.phone.bot.stats["best_wave"], 150 - len(seen))
            app.phone.runner.turn()
            have = json.loads(app.phone.state())
            seen.append((have["wins"], have["runs"], have["best_wave"]))
    assert seen == [(3, 1, 150), (6, 2, 150), (9, 3, 150), (3, 1, 147)]


def test_knows_after_that_how_near_to_the_entrance_units_may_go(tmp_path):
    """A night went wrong with units closer to where the enemies come in, so it tries that again after five good ones. Each time that Android closed the app
    it tried it again after the first one, and the base lost health once more."""
    night, seen = ("Christmas 2-1", None), []
    for by_itself in False, True, True, False:
        with phone.on_android(tmp_path) as app:
            begin(app, thread=False)
            if by_itself:
                app.phone.again()
            app.phone.play(True)
            seen.append(app.phone.bot.nears.get(night))
            app.phone.bot.nears[night] = [0, len(seen), 5]
            app.phone.runner.turn()
    assert seen == [None, [0, 1, 5], [0, 2, 5], None]


@pytest.mark.parametrize("stage, there", [("match", 20), ("end", 1)])
def test_goes_on_from_where_android_has_closed_it(tmp_path, monkeypatch, stage, there):
    """The new one knows nothing of what was before, and nobody is there to help it."""
    world = Night([NIGHT_1], income=60)
    monkeypatch.setattr(time, "sleep", world.advance)
    monkeypatch.setattr(time, "monotonic", lambda: world.now)
    for closed in lambda: world.stage == stage and world.now - world.since > there, lambda: world.stages.count("match") == 2 and world.units:
        with phone.on_android(tmp_path) as app:
            bridge, end = begin(app, False, world), world.now + 150
            if len(world.stages) > 1:
                app.phone.again()
            else:
                for name, value in {"game": 1, "night": 1, "level": "Nightmare"}.items():
                    app.phone.change(name, json.dumps(value))
            app.phone.play(True)
            while world.now < end and not closed():
                app.phone.runner.turn()
                app.phone.runner._rest()
            have = json.loads(app.phone.state())
        world.advance(6)
    assert world.stages == ["choose", "votes", "match", "end", "choose", "votes", "match"] and world.units, (world.stages, notes(bridge))
    assert (have["wins"], have["losses"]) == (0, 1) and not world.wrong, (have, world.wrong, notes(bridge))


def test_the_bar_reminds_you_of_the_question_after_a_night(app):
    """Without an answer nothing is ever reported by itself, and the page that asks isn't in sight while you play."""
    bridge = begin(app, thread=False)
    app.phone.tell()
    assert shown(bridge)[-1:] in ([], [("", False)])
    app.phone.bot.stats["losses"] = 1
    app.phone.tell()
    assert shown(bridge)[-1] == ("A question: see the app", False)
    app.phone.change("reports", "false")
    assert shown(bridge)[-1] == ("", False)


def test_the_bar_reminds_you_of_it_after_a_run_on_endless_as_well(app):
    begin(app, thread=False)
    app.phone.bot.stats["runs"] = 1
    assert app.phone.doing() == "A question: see the app"


# ---- settings
def test_settings_stay_after_a_restart(tmp_path):
    for _ in range(2):
        with phone.on_android(tmp_path) as app:
            begin(app, thread=False)
            if not _:
                for name, value in {"game": 2, "night": 4, "level": "Hard", "slots": ["3", "1"], "upgrade": False, "speed": False,
                                    "place": "end", "elevator": False, "lift": "endless", "reconnect": False, "endless_slots": ["6", "2"], "endless_end": 0,
                                    "naughty": True}.items():
                    app.phone.change(name, json.dumps(value))
            have = json.loads(app.phone.settings())
            assert {name: have[name] for name in ("game", "night", "level", "slots", "upgrade", "speed", "place", "elevator", "lift", "reconnect", "endless_slots", "endless_end",
                                                 "naughty")} == {
                "game": 2, "night": 4, "level": "Hard", "slots": ["1", "3"], "upgrade": False, "speed": False, "place": "end", "elevator": False,
                "lift": "endless", "reconnect": False, "endless_slots": ["2", "6"], "endless_end": 0, "naughty": True}


def test_what_a_card_said_about_a_unit_stays_after_a_restart(tmp_path):
    """That it only makes others stronger. The picture of it is in the app's own folder, which an update leaves alone."""
    for again in False, True:
        with phone.on_android(tmp_path) as app:
            begin(app, thread=False)
            prices, img = app.phone.bot.prices, phone.shot("calm")
            assert prices.boosters(img) == {"1": again, "2": False, "3": False, "4": False, "5": True}
            assert prices.learn(img, "1") and prices.boosters(img)["1"]
            assert [path.parent for path in tmp_path.rglob("*.png")] == [app.config.FILE.parent / "boosters"]


def test_every_setting_can_be_changed_on_the_page(app):
    page = "".join(map(java, PAGES))
    there = set(re.findall(r'(?:choose|onOff)\(\w+, "[^"]+", "(\w+)"', page)) | set(re.findall(r'change\("(\w+)"', page))
    begin(app)
    assert there == set(json.loads(app.phone.settings())) - {"choices", "guide", "won", "takes"}
    names = set(re.findall(r'case "([^"]*)":\s+return', page))
    assert names == {*app.phone.CHOICES["lift"], *app.phone.CHOICES["place"]}, "each elevator and each place needs a name there"


def test_the_first_settings(app):
    begin(app)
    have = json.loads(app.phone.settings())
    assert [have[name] for name in ("game", "night", "level", "slots", "upgrade", "speed", "place", "elevator", "lift", "reconnect", "endless_slots", "endless_end", "naughty", "reports")] == [
        1, 1, "Easy", ["1", "2", "3", "4", "5"], True, True, "", False, "", True, ["1", "2", "3", "4", "5"], 150, False, None]
    assert have["endless_end"] in have["choices"]["endless_end"] and 0 in have["choices"]["endless_end"]            # 0: never
    assert have["choices"]["night"] == [1, 2, 3, 4, 5, 6] and "Nightmare" in have["choices"]["level"]


def test_the_settings_say_with_which_units_a_night_was_won(app):
    """Players found the first page crowded, so that stands beside the units' slots."""
    begin(app)
    have = json.loads(app.phone.settings())
    assert re.fullmatch(r"Game 1, Night 1 was won most often with (\d+ [^,.]+)(, \d+ [^,.]+)*\. You don't need those units\.", have["won"]), have["won"]
    assert "Won" not in have["guide"], have["guide"]
    app.phone.change("night", "3")
    assert json.loads(app.phone.settings())["won"].startswith("Game 1, Night 3 was won")


def test_the_page_says_what_a_night_pays(app):
    """A PC has the Night guide for that. There the nights of Christmas pay more, and they have the same numbers."""
    begin(app)
    for game, night, level in itertools.product(*(app.phone.CHOICES[name] for name in ("game", "night", "level"))):
        for name, value in ("game", game), ("night", night), ("level", level):
            have = json.loads(app.phone.change(name, json.dumps(value)))
        assert re.match(r"Boss: [\w ]+\. A win pays \d+ tokens and takes about \d minutes", have["guide"]), have["guide"]
        assert ("At Christmas: " in have["guide"]) == (night < 6), have["guide"]
    for level, tokens in ("Easy", (140, 250)), ("Nightmare", (220, 350)):
        for name, value in ("game", 1), ("night", 5), ("level", level):
            have = json.loads(app.phone.change(name, json.dumps(value)))
        assert re.findall(r"pays (\d+) tokens", have["guide"]) == [str(n) for n in tokens], have["guide"]
    assert '"data/nights.json"' in (Path(__file__).resolve().parent.parent / "android/app/build.gradle").read_text(encoding="utf-8")


@pytest.mark.parametrize("name, value", [("game", "3"), ("game", "true"), ("night", "0"), ("night", '"1"'), ("level", '"easy"'), ("slots", '["7"]'),
                                         ("slots", '"12"'), ("slots", "null"), ("upgrade", "1"), ("speed", "null"), ("reports", "null"),
                                         ("endless_slots", '["7"]'), ("endless_end", "true"), ("endless_end", "false"), ("endless_end", '"150"'),
                                         ("endless_end", "-1"), ("endless_end", "null"),
                                         ("copy", '"1234"'), ("nonsense", "1"), ("night", "not JSON"), ("night", "")])
def test_a_wrong_value_changes_nothing(app, name, value):
    begin(app)
    before = app.phone.settings()
    assert app.phone.change(name, value) == before == app.phone.settings()


def test_plays_the_night_that_was_chosen(app):
    begin(app)
    for name, value in ("game", "2"), ("night", "5"), ("level", '"Hard"'):
        app.phone.change(name, value)
    bot = app.phone.bot
    assert bot.wanted() == {"game": 2, "night": 5, "level": "Hard"} and bot.picks_itself()


def test_a_full_disk_is_no_disaster(app, monkeypatch):
    bridge = begin(app)
    monkeypatch.setattr(app.config, "save", lambda cfg: (_ for _ in ()).throw(OSError("No space left on device")))
    assert json.loads(app.phone.change("night", "2"))["night"] == 2
    assert any("No space left" in line for line in notes(bridge))


# ---- both languages
PAGES = "Page", "MainActivity", "SettingsPage"


def test_android_knows_all_pages():
    """One that isn't in the manifest ends the app when it is opened. Other apps have no business on any but the first."""
    here = (Path(__file__).resolve().parent.parent / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    there = dict(re.findall(r'<activity\s+android:name="\.(\w+)"[^>]*?android:exported="(\w+)"', here))
    assert there == {"MainActivity": "true", "SettingsPage": "false", "Allow": "false"}


def java(name):
    return (JAVA / f"{name}.java").read_text(encoding="utf-8")


def python(*names):
    return "".join((ROOT / "looter" / f"{name}.py").read_text(encoding="utf-8") for name in names)


def test_bridge_has_what_python_calls():
    """Python only finds out while it runs whether that is there, and Java is strict: a float is no int."""
    has = {name: re.findall(r"(\w+) \w+(?:,|$)", arguments) for name, arguments in re.findall(r"^    public \w+ (\w+)\((.*)\) \{", java("Bridge"), re.M)}
    assert has.keys() == set(re.findall(r"\bbridge\.(\w+)", python("android", "phone", "touch")))
    for name, types in has.items():
        assert len(inspect.signature(getattr(phone.Bridge, name)).parameters) == 1 + len(types), name
    assert {name: types for name, types in has.items() if types} == {
        "covered": ["int"] * 2, "tap": ["int"] * 3, "swipe": ["int"] * 5, "walk": ["int"] * 5, "show": ["String", "boolean"], "awake": ["boolean"], "note": ["String"]}


def test_a_picture_has_what_python_reads():
    has = {name for names in re.findall(r"^    public final \S+ ([\w, ]+);", java("Shot"), re.M) for name in names.split(", ")}
    assert has == set(re.findall(r"\bshot\.(\w+)", python("android"))) == vars(phone.Picture(phone.shot("calm"))).keys()


def calls(source, start):
    """The arguments of each call that begins like that, as they are written there."""
    for found in re.finditer(re.escape(start), source):
        depth, quoted, all, last = 0, False, [], found.end()
        for at in range(found.end(), len(source)):
            char = source[at]
            quoted ^= char == '"' and source[at - 1] != "\\"
            if quoted:
                continue
            if depth == 0 and char in ",)":
                all.append(source[last:at].strip())
                last = at + 1
                if char == ")":
                    break
            depth += (char in "([{") - (char in ")]}")
        yield all


def test_java_calls_what_phone_has(app):
    asked = [call[1:] for name in ("App", "Bar", "LooterService", *PAGES) for how in ("Brain.ask(", "Brain.askAside(") for call in calls(java(name), how)]
    asked += [call[1:] for call in calls(java("Brain"), "        ask(")] + list(calls(java("Brain"), "module.callAttr("))
    assert {name.strip('"') for name, *_ in asked} == {"again", "begin", "change", "play", "report", "settings", "state", "wrong"}
    for name, *arguments in asked:
        inspect.signature(getattr(app.phone, name.strip('"'))).bind(*arguments)


def test_all_say_the_same_about_reports():
    """One of the three stands where Android asks whether it may see the screen and tap on it."""
    here = Path(__file__).resolve().parent.parent / "android"
    for text in ((here / "README.md").read_text(encoding="utf-8"), (here / "app/src/main/res/values/strings.xml").read_text(encoding="utf-8"),
                 re.sub(r'"\s*\+\s*"', "", java("Page"))):
        assert "the log, your settings, the kind of phone and pictures of the game" in " ".join(text.split())
        assert "a random number of this copy of the app" in " ".join(text.split())
        assert "your first night, your first run on Endless and your first way to each kind of elevator" in " ".join(text.split()), "what _firsts() has"


def test_both_send_the_same_way():
    address, letters = re.search(r'ADDRESS = "(\S+)"', python("reports"))[1], re.search(r"LINES, CHARS = \d+, ([\d_]+)", python("reports"))[1]
    assert f'to = "{address}"' in java("Sender") and f"MOST = {letters};" in java("Sender")


def test_the_phones_opencv_has_all_that_the_macro_asks_for():
    """release.py looks for these names in the APK, but only after half an hour of tests and building. The phone's Python has the phone's OpenCV here, too."""
    import cv2
    here = Path(__file__).resolve().parent.parent
    only_pcs = set(re.findall(r'"looter/(\w+)\.py"', (here / "android/app/build.gradle").read_text(encoding="utf-8")))
    asked = {(name, p.name) for p in (here / "looter").glob("*.py") if p.stem not in only_pcs
             for name in re.findall(r"\bcv2\.([A-Za-z_]\w*)", p.read_text(encoding="utf-8"))}
    assert not [one for one in asked if not hasattr(cv2, one[0])]


def test_the_public_page_keeps_every_command_on_a_line_of_its_own():
    """release.py makes one line of each paragraph for it, and had made one of the three commands for a Chromebook as well. Nobody could use that."""
    script, guide = ((ROOT / "android" / name).read_text(encoding="utf-8") for name in ("release.py", "README.md"))
    own = {"re": re}                                    # all of the script wants Google's tools and the key
    exec(next(ast.get_source_segment(script, part) for part in ast.parse(script).body if getattr(part, "name", "") == "for_players"), own)
    page = own["for_players"](guide).split("\n")
    assert [line.strip() for line in page if re.match(r" *(sudo|adb) ", line)] == [
        "sudo apt install adb", "adb connect arc", "adb install FNTD-Looter-2-Chromebook.apk"]
    assert not [(one, two) for one, two in zip(page, page[1:]) if one and re.match(r" {0,3}[A-Za-z*`(]", two)], "a paragraph is one line"


@pytest.mark.parametrize("name", sorted(p.stem for p in (ROOT / "looter").glob("*.py")))
def test_no_number_is_set_twice(name):
    """Two of the versions for phones had one with the name of another that a new version for PCs brought along. Git sees nothing wrong in that, and the
    one further down holds for both."""
    found = {}
    for part in ast.parse(python(name)).body:
        if isinstance(part, ast.Assign) and not isinstance(part.value, (ast.BinOp, ast.Compare)):              # those are made in several steps
            for to in part.targets:
                for one in to.elts if isinstance(to, ast.Tuple) else [to]:
                    found.setdefault(getattr(one, "id", None), []).append(part.lineno)
    assert not {one: lines for one, lines in found.items() if one and len(lines) > 1}
