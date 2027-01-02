"""What the Discord bot gets told, sent to a pretend one on this computer. Nothing here reaches the real one. What that makes of it: bot/test.mjs."""
import http.server
import json
import re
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
import test_accounts as games  # noqa: E402
from looter import bot as B, config, posts as P, reports, runner as R  # noqa: E402
from test_accounts import desk  # noqa: E402, F401

FRAME = cv2.imread(str(ROOT / "tests" / "frames" / "match_eb05c0.png"))        # 1280x720
KEY, OTHER = "0123456789abcdef" * 4, "fedcba9876543210" * 4
CODE = json.dumps({"key": KEY, "code": "K7QM-X2PD", "minutes": 15})


@pytest.fixture
def server(monkeypatch):
    """server.got: what came, each with its path, key, post, accounts and picture. server.answers: (status, text, how long to wait) for each of
    them, the last one stays. Or what gives that for a path and a key."""
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body, parts = self.rfile.read(int(self.headers["Content-Length"])), {}
            if body:
                edge = b"--" + re.search(r"boundary=(\S+)", self.headers["Content-Type"])[1].encode()
                assert body.endswith(edge + b"--\r\n")
                for part in body.split(edge)[1:-1]:
                    head, content = part[2:-2].split(b"\r\n\r\n", 1)
                    parts[re.search(rb'name="([\w\[\]]+)"', head)[1].decode()] = content
            about = json.loads(parts.get("about", b'{"post": null, "accounts": null}'))
            key, answers = (self.headers["Authorization"] or "").removeprefix("Bearer "), server.answers
            server.got.append(SimpleNamespace(path=self.path, key=key, **about, all=body, picture=parts.get("picture")))
            status, text, *wait = answers(self.path, key) if callable(answers) else answers.pop(0) if len(answers) > 1 else answers[0]
            self.send_response(status)
            self.send_header("Content-Length", str(len(text)))
            for seconds in wait:
                self.send_header("Retry-After", str(seconds))
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    server.got, server.answers = [], [(204, "")]
    monkeypatch.setattr(P, "ADDRESS", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(P, "PAUSES", (0, 0))
    monkeypatch.setattr(P, "ASKS_S", 0.01)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown(), server.server_close()


def _posts(what="all", key=KEY, bots=()):
    said = []
    posts = P.Posts({**config.DEFAULTS, "discord": what, "bot_key": key}, lambda who, text: said.append(text), lambda: list(bots))
    posts.said = said
    return posts


def _bot(number=1, **match):
    """An account that has just finished a match."""
    win = SimpleNamespace(hwnd=1, client_rect=lambda: (0, 0, 1280, 720), minimized=lambda: False)
    bot = B.Bot(win, {**config.DEFAULTS}, lambda *a: None, number)
    bot.name, bot.frame, bot.plays, bot.level = "Somebody", FRAME, (1, 2), "Easy"
    bot.stats.update(wins=32, losses=1, runs=21, best_wave=195)
    bot.last = B.Match(time.monotonic() - 171.2, **{"wave": 15, "total": 15, "money": 820, "health": 1.0, **match})
    return bot


def _wait(done):
    until = time.monotonic() + 10
    while not done() and time.monotonic() < until:
        time.sleep(0.01)
    assert done()


# ---------------------------------------------------------------- the link

def test_shows_a_code_until_somebody_has_typed_it(server):
    server.answers = [(200, CODE), (202, ""), (202, ""), (202, "")]
    posts = _posts(key="")
    assert posts.says() == P.HOW
    posts.link()
    assert posts.says() == P.STARTS
    _wait(lambda: len(server.got) > 3)
    assert posts.says() == "Type /link on Discord, and then this code: K7QM-X2PD. It works once, for 15 minutes." and posts.cfg["bot_key"] == ""
    assert posts.code == "K7QM-X2PD"
    server.answers[:] = [(204, "")]
    _wait(lambda: posts.cfg["bot_key"])
    _wait(lambda: posts.says() == P.LINKED)
    assert posts.cfg["bot_key"] == json.loads(config.FILE.read_text())["bot_key"] == KEY and posts.code == ""
    assert [one.path for one in server.got[:2]] == ["/begin", "/sent"] and {one.key for one in server.got[1:]} == {KEY} and not any(one.post for one in server.got)


def test_a_code_that_nobody_types_is_no_good_any_more(server):
    server.answers = [(200, CODE), (202, ""), (410, "")]
    posts = _posts(key="")
    posts.link()
    _wait(lambda: posts.says() == P.LATE)
    assert posts.cfg["bot_key"] == "" and posts.trying is None


@pytest.mark.parametrize("answer", [(500, ""), (200, "<html>blocked by your school"), (200, "[1]"), (200, CODE.replace(KEY, "../../x")), (200, CODE.replace("K7QM", "<b>"))])
def test_says_so_when_it_gets_no_code(server, answer):
    server.answers = [answer]
    posts = _posts(key="")
    posts.link()
    _wait(lambda: posts.says() == P.FAILS)
    assert len(server.got) == 1 and posts.cfg["bot_key"] == ""


def test_only_the_last_code_counts(server):
    """You have pressed the button twice. Whoever types the first code then doesn't link anything."""
    codes, typed = iter((CODE, CODE.replace(KEY, OTHER))), set()
    server.answers = lambda path, key: (200, next(codes)) if path == "/begin" else (204 if key in typed else 202, "")
    posts = _posts(key="")
    posts.link()
    _wait(lambda: any(one.key == KEY for one in server.got))
    posts.link()
    _wait(lambda: any(one.key == OTHER for one in server.got))
    typed.add(KEY)
    time.sleep(0.1)
    assert posts.cfg["bot_key"] == "" and posts.trying
    typed.add(OTHER)
    _wait(lambda: posts.trying is None)
    assert posts.cfg["bot_key"] == OTHER and posts.says() == P.LINKED


def test_ends_the_link(server):
    posts = _posts()
    posts.unlink()
    assert posts.cfg["bot_key"] == "" and posts.says() == P.HOW and json.loads(config.FILE.read_text())["bot_key"] == ""
    _wait(lambda: server.got)
    assert (server.got[0].path, server.got[0].key) == ("/end", KEY)


def test_ends_the_link_without_internet_too(monkeypatch):
    def nobody(*args, **more):
        raise OSError("no internet")
    monkeypatch.setattr(P.urllib.request, "urlopen", nobody)
    posts = _posts()
    posts.unlink()
    assert posts.cfg["bot_key"] == "" and posts.says() == P.HOW


# ---------------------------------------------------------------- what it tells

def test_tells_how_a_night_went_with_a_picture(server):
    bot = _bot(2)
    posts = _posts(bots=[bot, _bot(1)])
    posts.over(bot, "won", "Wave 15 of 15, 7 units, 100% health, $820 left")
    _wait(lambda: server.got)
    got = server.got[0]
    assert (got.path, got.key) == ("/sent", KEY)
    assert got.post == {"name": "Account 2", "how": "won", "title": "Won Game 1, Night 2, Easy", "text": "Wave 15 of 15, 7 units, 100% health, $820 left",
                        "foot": "32 won, 1 lost. This one took 2:51"}
    assert [one["name"] for one in got.accounts] == ["Account 1", "Account 2"]
    assert got.accounts[1] == {"name": "Account 2", "doing": bot.state(), "won": 32, "lost": 1, "runs": 21, "wave": 195}
    assert cv2.imdecode(np.frombuffer(got.picture, np.uint8), 1).shape == FRAME.shape and not posts.said


def test_never_tells_the_names_of_your_accounts(server):
    """They are on nobody's business but yours, and the bot can write where others read it as well."""
    one, two = _bot(1), _bot(2)
    one.name, two.name = "Somebody", "Some.Body_2"
    two.state = lambda: "waits for Somebody"
    posts = _posts(bots=[one, two])
    posts.alert(two, "plays the same account as Some.Body_2 and Somebody")
    _wait(lambda: server.got)
    assert server.got[0].post["title"] == "Plays the same account as Account 2 and Account 1" and server.got[0].accounts[1]["doing"] == "waits for Account 1"
    assert b"Some" not in server.got[0].all


@pytest.mark.parametrize("know, title", [({}, "Lost Game 1, Night 2, Easy"), ({"christmas": True}, "Lost Christmas Game 1, Night 2, Easy"),
                                         ({"level": None}, "Lost Game 1, Night 2"), ({"plays": None}, "Lost")])
def test_says_which_night_it_was_as_far_as_it_knows(server, know, title):
    posts, bot = _posts(), _bot()
    for name, value in know.items():
        setattr(bot, name, value)
    posts.over(bot, "lost", "")
    _wait(lambda: server.got)
    assert server.got[0].post["title"] == title and server.got[0].post["text"] == ""


@pytest.mark.parametrize("sold, left, text", [(13, 0, "Sold 13 units"), (1, 2, "Sold 1 unit, 2 are left"), (0, 9, "how it went")])
def test_tells_how_far_a_run_of_endless_came(server, sold, left, text):
    """After it has sold everything it has no units, and no money that matters: that says nothing about the run."""
    posts = _posts()
    posts.over(_bot(total=None, wave=152, joined=True, sold=sold, units=[B.Unit(.4, .5, "1")] * left), "run", "how it went")
    _wait(lambda: server.got)
    post = server.got[0].post
    assert (post["title"], post["text"]) == ("Endless ended at wave 152", text)
    assert post["foot"] == "21 runs, best wave 195"                            # it came in the middle, so it doesn't know how long that took


@pytest.mark.parametrize("what, title, text", [
    ("back in the lobby after a match", "Back in the lobby after a match", "Walk into an elevator, it takes over from there."),
    ("lost the connection, error 277", "Lost the connection, error 277", "It presses Reconnect by itself."),
    ("the game is frozen", "The game is frozen", "Close Roblox and join again."),
    ("the wave hasn't changed for 5 minutes", "The wave hasn't changed for 5 minutes", "")])
def test_tells_when_an_account_may_need_you(server, what, title, text):
    posts, bot = _posts("problems"), _bot()
    bot.hits = {"number": 277, "button": True}
    posts.alert(bot, what)
    _wait(lambda: server.got)
    post = server.got[0].post
    assert (post["how"], post["title"], post["text"]) == ("alert", title, text) and server.got[0].picture


def test_goes_by_what_is_switched_on(server):
    posts, bot = _posts(), _bot()
    bot.cfg.update(reconnect=False, elevator=True)
    bot.hits, bot.screen = {"number": 277, "button": True}, "lobby"
    posts.alert(bot, "lost the connection, error 277"), posts.alert(bot, "back in the lobby after a match")
    _wait(lambda: len(server.got) == 2)
    assert [one.post["text"] for one in server.got] == [
        "Lost the connection (error 277). Reconnect is switched off in Settings, so it stays out.", "It walks back to the elevator by itself."]


def test_a_lost_night_is_told_once(server):
    """It is a result, and a problem as well."""
    posts = _posts()
    posts.alert(_bot(), "lost the night"), posts.alert(_bot(), "lost the night without placing a unit"), posts.over(_bot(), "lost", "")
    _wait(lambda: server.got)
    time.sleep(0.1)
    assert [one.post["title"] for one in server.got] == ["Lost Game 1, Night 2, Easy"]


@pytest.mark.parametrize("what, key, got", [("all", KEY, ["won", "lost", "run", "alert"]), ("problems", KEY, ["lost", "alert"]), ("", KEY, []), ("all", "", [])])
def test_tells_only_what_you_want(server, what, key, got):
    posts = _posts(what, key)
    for how in "won", "lost", "run":
        posts.over(_bot(), how, "")
    posts.alert(_bot(), "the game is frozen")
    _wait(lambda: len(server.got) >= len(got))
    time.sleep(0.1)
    assert [one.post["how"] for one in server.got] == got


def test_does_nothing_at_all_while_it_is_off():
    """Whoever doesn't use it can't have any trouble with it either."""
    for posts in _posts("", bots=[None]), _posts("all", "", bots=[None]):
        for how in "won", "lost", "run":
            posts.over(None, how, None)
        posts.alert(None, "the game is frozen"), posts.look()
        assert not posts.waiting and not posts.busy


def test_says_now_and_then_what_each_account_is_doing(server, monkeypatch):
    bot, clock = _bot(), [1000.0]
    monkeypatch.setattr(P, "time", SimpleNamespace(sleep=time.sleep, monotonic=lambda: clock[0]))
    posts = _posts("problems", bots=[bot])
    posts.look(), posts.look()
    _wait(lambda: server.got)
    assert server.got[0].post is None and server.got[0].picture is None and server.got[0].accounts[0]["won"] == 32
    clock[0] += P.OFTEN_S + 1
    posts.look()                                               # nothing has happened since
    bot.stats["wins"] = 33
    posts.look()
    time.sleep(0.1)
    assert len(server.got) == 1
    clock[0] += P.OFTEN_S + 1
    posts.look()
    _wait(lambda: len(server.got) == 2)
    assert server.got[1].accounts[0]["won"] == 33


def test_makes_a_large_picture_smaller_and_goes_without_one(server):
    posts, bot = _posts(), _bot()
    bot.frame = np.zeros((1440, 2560, 3), np.uint8)
    posts.over(bot, "won", "")
    bot.frame = None                                           # its window has never given one
    posts.over(bot, "won", "")
    _wait(lambda: len(server.got) == 2)
    assert cv2.imdecode(np.frombuffer(server.got[0].picture, np.uint8), 1).shape == (720, 1280, 3) and server.got[1].picture is None


def test_a_page_it_does_not_know_is_only_small(server):
    """That can be Roblox's own page, with your friends on it, and others may read that channel."""
    posts, bot = _posts(), _bot()
    bot.screen = "loading"
    posts.alert(bot, "stuck on a screen it doesn't know")
    _wait(lambda: server.got)
    assert cv2.imdecode(np.frombuffer(server.got[0].picture, np.uint8), 1).shape[1] == round(1280 / reports.FAR)


# ---------------------------------------------------------------- when that doesn't get there

def test_waits_as_long_as_it_is_told_to(server, monkeypatch):
    slept = []
    monkeypatch.setattr(P, "time", SimpleNamespace(sleep=slept.append, monotonic=time.monotonic))
    server.answers = [(503, "later", 7), (429, "too many"), (503, "later", 9999), (204, "")]
    posts = _posts()
    posts.over(_bot(), "won", "")
    _wait(lambda: len(server.got) == 4)
    assert slept == [7, 1, P.LONGEST] and all(one.post == server.got[0].post for one in server.got) and not posts.said


def test_gives_up_when_it_is_never_wanted(server, monkeypatch):
    monkeypatch.setattr(P, "time", SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic))
    server.answers = [(503, "later", 1)]
    posts = _posts()
    posts.over(_bot(), "won", "")
    _wait(lambda: posts.said)
    assert posts.said == ["couldn't tell the Discord bot: error 503"] and len(server.got) == P.WAITS + len(P.PAUSES) + 1


def test_forgets_a_link_that_is_gone(server):
    server.answers = [(410, "")]
    posts = _posts()
    posts.over(_bot(), "won", "")
    _wait(lambda: posts.said)
    assert posts.cfg["bot_key"] == "" and len(server.got) == 1 and "link it again" in posts.said[0] and KEY not in posts.said[0]
    assert json.loads(config.FILE.read_text())["bot_key"] == "" and posts.says() == P.GONE, "the settings say so as well"


def test_a_new_link_is_not_forgotten_because_of_the_old_one(server):
    posts = _posts()

    class Answers(list):
        def __getitem__(self, i):
            posts.cfg["bot_key"] = OTHER                       # you have made another one while that was on its way
            return 410, ""
    server.answers = Answers([0])
    posts.over(_bot(), "won", "")
    _wait(lambda: server.got)
    time.sleep(0.1)
    assert posts.cfg["bot_key"] == OTHER and not posts.said


def test_tries_again_and_says_only_once_that_it_does_not_work(server):
    server.answers = [(500, "")]
    posts = _posts()
    posts.over(_bot(), "won", ""), posts.over(_bot(), "won", "")
    _wait(lambda: len(server.got) == 6)
    _wait(lambda: posts.said)
    assert posts.said == ["couldn't tell the Discord bot: error 500"] and posts.cfg["bot_key"] == KEY
    server.answers = [(204, "")]
    posts.over(_bot(), "won", "")
    _wait(lambda: len(server.got) == 7)
    _wait(lambda: not posts.fails)
    assert len(posts.said) == 1


def test_what_is_refused_is_not_sent_again(server):
    server.answers = [(400, "I can't read that")]
    posts = _posts()
    posts.over(_bot(), "won", "")
    _wait(lambda: posts.said)
    assert len(server.got) == 1 and posts.said == ["couldn't tell the Discord bot: error 400"]


def test_without_internet_nothing_waits_for_it(monkeypatch):
    """The part that plays must not stand still because of this, and what is waiting must not fill the memory."""
    monkeypatch.setattr(P, "PAUSES", (3600,))
    tried = threading.Event()

    def nobody(*args, **more):
        tried.set()
        raise OSError("no internet")
    monkeypatch.setattr(P.urllib.request, "urlopen", nobody)
    posts, began = _posts(), time.monotonic()
    for _ in range(3 * P.MOST):
        posts.over(_bot(), "won", "")
    assert tried.wait(5) and time.monotonic() - began < 5 and len(posts.waiting) == P.MOST and not posts.said


def test_never_writes_the_key_into_the_log(monkeypatch):
    def nobody(ask, **more):
        raise ValueError(f"something with {ask.headers}")
    monkeypatch.setattr(P.urllib.request, "urlopen", nobody)
    posts = _posts()
    posts.over(_bot(), "won", "")
    _wait(lambda: posts.said)
    assert posts.said == ["couldn't tell the Discord bot: ValueError"]


# ---------------------------------------------------------------- where it comes from

def test_every_match_is_told_once():
    bot, told = _bot(), []
    bot.over = lambda how, went: told.append((how, went))
    bot._count("wins"), bot._count("losses")
    bot.last.total = None                                      # as on Endless
    bot._count("wins")
    assert [how for how, _ in told] == ["won", "lost", "run"] and told[0][1] == "Wave 15 of 15, 0 units, 100% health, $820 left"


def _runner(monkeypatch, wins, **settings):
    monkeypatch.setattr(R.system, "roblox_windows", lambda: wins)
    monkeypatch.setattr(R.system, "several_windows", lambda on: True)
    monkeypatch.setattr(R.system, "other_font", lambda win: False)
    monkeypatch.setattr(R.system, "log_of", lambda win: None)
    monkeypatch.setattr(config, "save", lambda cfg: None)
    said, told = [], []
    runner = R.Runner({**config.DEFAULTS, "ids": {}, "accounts": {}, **settings}, lambda who, text: said.append(text))
    runner.over, runner.alert = (lambda b, *what: told.append((b.name, *what))), (lambda b, *what: told.append((b.name, *what)))
    runner.said, runner.told = said, told
    runner.refresh()
    return runner


def _win(hwnd):
    return SimpleNamespace(hwnd=hwnd, client_rect=lambda: (0, 0, 1280, 720), minimized=lambda: False)


def test_the_loop_passes_on_results_and_problems(monkeypatch):
    wins = [_win(1), _win(2)]
    runner = _runner(monkeypatch, wins, all_windows=True)
    first, second = runner.bots.values()
    first.over("won", "how it went")
    assert runner.told == [("Account 1", "won", "how it went")]
    runner.running, runner.told[:] = True, []
    first.problem = lambda: "the game is frozen"
    runner._check(first), runner._check(first)
    assert runner.told == [("Account 1", "the game is frozen")]                # once for each match
    wins.pop()
    runner.told.clear(), runner.refresh()
    assert runner.told == [("Account 2", "its Roblox window is closed")]


@pytest.mark.parametrize("running, chosen", [(False, True), (True, False)])
def test_a_window_you_close_yourself_is_no_problem(monkeypatch, running, chosen):
    """One that didn't play, or while it is stopped."""
    wins = [_win(1), _win(2)]
    runner = _runner(monkeypatch, wins, all_windows=chosen)
    runner.running = running
    wins.pop(), runner.refresh()
    assert not runner.told and "window closed" in runner.said


def test_a_mistake_in_there_does_not_hold_up_the_game(monkeypatch):
    runner = _runner(monkeypatch, [_win(1)])
    bot = runner.bots[1]

    def fails(*args):
        raise ValueError("no")
    runner.over = runner.alert = fails
    bot.last = B.Match(0.0, wave=3, total=15)
    bot._count("wins")
    runner.running, bot.problem = True, lambda: "the game is frozen"
    runner._check(bot)
    assert bot.stats["wins"] == 1 and any("post failed" in text for text in runner.said)


@pytest.mark.parametrize("mode, waves, title, text, foot", [
    ("night", games.NIGHT, "Lost", r"^Wave \d+ of 15, [1-9] units, ", r"^0 won, 1 lost\. This one took \d:\d\d$"),
    ("endless", games.ENDLESS, "Endless ended at wave 150", r"^Sold [1-9] units$", r"^1 run, best wave 150$")])        # that one had begun already
def test_from_the_game_to_the_bot(server, desk, monkeypatch, mode, waves, title, text, foot):
    """Two matches of a game that is played, and all of the app takes part in that."""
    monkeypatch.setattr(P, "time", B.time)
    game, runner = desk.open(1, games.Game(mode, waves, seconds=10)), games._runner(vote_steps=games._steps(), discord="all", bot_key=KEY)
    posts = P.Posts(runner.cfg, runner.log, lambda: list(runner.bots.values()))
    runner.over, runner.alert = posts.over, posts.alert
    runner.refresh(), runner.toggle()
    games._until(desk, runner, lambda: game.runs > 2, seconds=900)
    _wait(lambda: len(server.got) >= 2 and not posts.waiting)
    assert [one.post["title"] for one in server.got[:2]] == [title] * 2
    first = server.got[0]
    assert re.search(text, first.post["text"]) and re.search(foot, first.post["foot"]) and first.picture and first.accounts[0]["name"] == "Account 1"
    assert not [text for _, text in runner.said if "failed" in text or "Discord" in text]


# ---------------------------------------------------------------- the key is a secret: whoever has it can write to you through the bot

def test_a_report_never_has_the_key():
    cfg = {**config.DEFAULTS, "accounts": {}, "reports": True, "discord": "all", "bot_key": KEY}
    parts = reports.Reports(cfg, lambda who, text: None)._parts("sent by hand", None, "")
    assert parts and not any(KEY in str(part) for part in parts.values())


def test_a_damaged_setting_is_no_problem(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.FILE.write_text(json.dumps({"discord": True, "bot_key": 5}))
    cfg = config.load()
    assert cfg["discord"] == "" and cfg["bot_key"] == ""
