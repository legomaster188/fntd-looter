"""What the app on a phone calls (looter/phone.py), and whether both languages mean the same by it."""
import inspect
import json
import re
import threading
import time
from pathlib import Path

import pytest

import phone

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


def begin(app, thread=True):
    bridge = phone.Bridge(Slow("calm"))
    app.phone.begin(bridge, "0.1, a phone", thread)
    return bridge


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "that never came"
        time.sleep(0.01)
    return True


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


def test_the_bar_says_when_it_waits_for_you(app):
    bridge = begin(app)
    app.phone.play(True)
    until(lambda: shown(bridge)[-1:] and shown(bridge)[-1][0].startswith("Wave"))
    bridge.yours = bridge.world.now
    until(lambda: shown(bridge)[-1] == ("Waits for you", True))


@pytest.mark.parametrize("screen, says", [("lobby", "Walk into an elevator"), ("hidden", "Open Roblox"), ("choose", "Picking a night"),
                                          ("question", "Roblox asks something")])
def test_the_bar_says_what_to_do(app, screen, says):
    begin(app, thread=False)
    app.phone.play(True)
    app.phone.bot.screen = screen
    assert app.phone.doing() == says


def test_the_bar_says_what_is_wrong(app):
    """In the words of the PC. Otherwise it would say "Wave 7 of 15" for as long as something covers the money."""
    begin(app, thread=False)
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


def test_the_bar_says_that_it_does_not_play_endless(app, monkeypatch):
    begin(app, thread=False)
    app.phone.play(True)
    monkeypatch.setattr(app.phone.bot, "_on_endless", lambda: True)
    app.phone.bot.screen = "choose"
    assert app.phone.doing() == "No Endless on phones yet"


def test_every_text_fits_in_the_bar(app):
    """That is about 13 letters wide and has room for three lines."""
    for text in [*app.phone.SAYS.values(), "Wave 15 of 15", "Picking a night", "Roblox asks something", "Stuck? Have a look"]:
        lines, line = 1, 0
        for word in text.split():
            lines, line = (lines, line + 1 + len(word)) if line and line + 1 + len(word) <= 13 else (lines + bool(line), len(word))
        assert lines <= 3, text


def test_state(app):
    begin(app)
    app.phone.change("night", "3")
    assert json.loads(app.phone.state()) == {"running": False, "text": "", "wins": 0, "losses": 0, "night": "Game 1, Night 3, Easy"}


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


# ---- settings
def test_settings_stay_after_a_restart(tmp_path):
    for _ in range(2):
        with phone.on_android(tmp_path) as app:
            begin(app, thread=False)
            if not _:
                for name, value in {"game": 2, "night": 4, "level": "Hard", "slots": ["3", "1"], "upgrade": False, "speed": False}.items():
                    app.phone.change(name, json.dumps(value))
            have = json.loads(app.phone.settings())
            assert {name: have[name] for name in ("game", "night", "level", "slots", "upgrade", "speed")} == {
                "game": 2, "night": 4, "level": "Hard", "slots": ["1", "3"], "upgrade": False, "speed": False}


def test_the_first_settings(app):
    begin(app)
    have = json.loads(app.phone.settings())
    assert [have[name] for name in ("game", "night", "level", "slots", "upgrade", "speed", "reports")] == [
        1, 1, "Easy", ["1", "2", "3", "4", "5"], True, True, None]
    assert have["choices"]["night"] == [1, 2, 3, 4, 5, 6] and "Nightmare" in have["choices"]["level"]


@pytest.mark.parametrize("name, value", [("game", "3"), ("game", "true"), ("night", "0"), ("night", '"1"'), ("level", '"easy"'), ("slots", '["7"]'),
                                         ("slots", '"12"'), ("slots", "null"), ("upgrade", "1"), ("speed", "null"), ("reports", "null"),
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
        "covered": ["int"] * 2, "tap": ["int"] * 3, "swipe": ["int"] * 5, "show": ["String", "boolean"], "awake": ["boolean"], "note": ["String"]}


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
    asked = [call[1:] for name in ("App", "Bar", "LooterService", "MainActivity") for how in ("Brain.ask(", "Brain.askAside(") for call in calls(java(name), how)]
    asked += [call[1:] for call in calls(java("Brain"), "        ask(")] + list(calls(java("Brain"), "module.callAttr("))
    assert {name.strip('"') for name, *_ in asked} == {"begin", "change", "play", "report", "settings", "state", "wrong"}
    for name, *arguments in asked:
        inspect.signature(getattr(app.phone, name.strip('"'))).bind(*arguments)


def test_both_send_the_same_way():
    address, letters = re.search(r'ADDRESS = "(\S+)"', python("reports"))[1], re.search(r"LINES, CHARS = \d+, ([\d_]+)", python("reports"))[1]
    assert f'to = "{address}"' in java("Sender") and f"MOST = {letters};" in java("Sender")
