"""Posts to Discord, sent to a pretend one on this computer. Nothing here reaches the real one."""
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
from looter import bot as B, config, reports, runner as R, webhook as W  # noqa: E402
from test_accounts import desk  # noqa: E402, F401

FRAME = cv2.imread(str(ROOT / "tests" / "frames" / "match_eb05c0.png"))        # 1280x720
KEY = "aB3-" + "x_9" * 20
GONE = '{"message": "Unknown Webhook", "code": 10015}'
LINK = f"https://discord.com/api/webhooks/123456789012345678/{KEY}"


@pytest.fixture
def discord(monkeypatch):
    """discord.got: what was posted, each with its address, message and picture. discord.answers: (status, text) for each post, the last one stays."""
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body, parts = self.rfile.read(int(self.headers["Content-Length"])), {}
            edge = b"--" + re.search(r"boundary=(\S+)", self.headers["Content-Type"])[1].encode()
            for part in body.split(edge)[1:-1]:
                head, content = part[2:-2].split(b"\r\n\r\n", 1)
                parts[re.search(rb'name="([\w\[\]]+)"', head)[1].decode()] = content
            assert body.endswith(edge + b"--\r\n")
            discord.got.append(SimpleNamespace(path=self.path, agent=self.headers["User-Agent"], **json.loads(parts["payload_json"]),
                                               picture=parts.get("files[0]")))
            status, text = discord.answers.pop(0) if len(discord.answers) > 1 else discord.answers[0]
            self.send_response(status)
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *args):
            pass

    discord = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    discord.got, discord.answers = [], [(200, "{}")]
    monkeypatch.setattr(W, "HOOKS", f"http://127.0.0.1:{discord.server_port}/")
    monkeypatch.setattr(W, "PAUSES", (0, 0))
    threading.Thread(target=discord.serve_forever, daemon=True).start()
    yield discord
    discord.shutdown(), discord.server_close()


def _hook(posts="all", link=LINK):
    said = []
    hook = W.Webhook({**config.DEFAULTS, "discord": posts, "webhook": link}, lambda who, text: said.append(text))
    hook.said = said
    return hook


def _bot(**match):
    """An account that has just finished a match."""
    win = SimpleNamespace(hwnd=1, client_rect=lambda: (0, 0, 1280, 720), minimized=lambda: False)
    bot = B.Bot(win, {**config.DEFAULTS}, lambda *a: None)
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

@pytest.mark.parametrize("text", [LINK, f"  {LINK}\n", f"here it is: {LINK} ok", LINK.replace("discord.com", "discordapp.com"),
                                  LINK.replace("discord.com", "canary.discord.com"), LINK.replace("discord.com", "ptb.discord.com"),
                                  LINK.replace("/api/", "/api/v10/"), LINK + "?wait=true"])
def test_knows_the_link_of_a_webhook(text):
    assert W.link_in(text) == LINK


def test_keeps_the_thread_that_is_in_a_link():
    assert W.link_in(f"{LINK}?thread_id=42") == f"{LINK}?thread_id=42"


@pytest.mark.parametrize("text", ["", "https://discord.com/channels/1/2", "https://discord.gg/abc", LINK.replace("https", "http"),
                                  LINK.replace("discord.com", "discord.com.evil.example"), LINK.replace("discord.com", "notdiscord.com"),
                                  LINK.replace("discord.com", "evil.example/discord.com"), "https://discord.com/api/webhooks/123/"])
def test_takes_no_other_link(text):
    """What it posts must not go anywhere else, whatever is in the clipboard or in the settings."""
    assert W.link_in(text) == ""


def test_goes_to_the_version_of_discord_that_it_was_made_for(monkeypatch):
    """Without one in the address, Discord takes its oldest. That one counts how long to wait in milliseconds."""
    asked = []

    class Took:
        __enter__ = __exit__ = lambda self, *how: None
    monkeypatch.setattr(W.urllib.request, "urlopen", lambda ask, **how: asked.append(ask.full_url) or Took())
    hook = _hook(link=f"{LINK}?thread_id=42")
    hook.over(_bot(), "won", "")
    _wait(lambda: asked)
    assert asked == [f"https://discord.com/api/v10/webhooks/123456789012345678/{KEY}?wait=true&thread_id=42"]


# ---------------------------------------------------------------- what it posts

def test_posts_how_a_night_went_with_a_picture(discord):
    hook, bot = _hook(), _bot()
    hook.over(bot, "won", "Wave 15 of 15, 7 units, 100% health, $820 left")
    _wait(lambda: discord.got)
    post, embed = discord.got[0], discord.got[0].embeds[0]
    assert post.path == f"/123456789012345678/{KEY}?wait=true"
    assert re.fullmatch(r"DiscordBot \(https://github\.com/legomaster188/fntd-looter, [\d.]+\)", post.agent)       # else it may be turned away
    assert embed["author"]["name"] == "Somebody" and embed["title"] == "Won Game 1, Night 2, Easy"
    assert embed["description"] == "Wave 15 of 15, 7 units, 100% health, $820 left"
    assert embed["footer"]["text"] == "32 won, 1 lost. This one took 2:51" and embed["color"] == W.COLOURS["won"]
    assert embed["image"]["url"] == "attachment://game.jpg"
    assert cv2.imdecode(np.frombuffer(post.picture, np.uint8), 1).shape == FRAME.shape
    assert not hook.said


def test_a_name_can_not_ping_anybody(discord):
    hook, bot = _hook(), _bot()
    bot.name = "@everyone"
    hook.over(bot, "won", "")
    _wait(lambda: discord.got)
    assert discord.got[0].allowed_mentions == {"parse": []}


@pytest.mark.parametrize("know, title", [({}, "Lost Game 1, Night 2, Easy"), ({"christmas": True}, "Lost Christmas Game 1, Night 2, Easy"),
                                         ({"level": None}, "Lost Game 1, Night 2"), ({"plays": None}, "Lost")])
def test_says_which_night_it_was_as_far_as_it_knows(discord, know, title):
    hook, bot = _hook(), _bot()
    for name, value in know.items():
        setattr(bot, name, value)
    hook.over(bot, "lost", "")
    _wait(lambda: discord.got)
    assert discord.got[0].embeds[0]["title"] == title and "description" not in discord.got[0].embeds[0]      # Discord takes no empty ones


@pytest.mark.parametrize("sold, left, text", [(13, 0, "Sold 13 units"), (1, 2, "Sold 1 unit, 2 are left"), (0, 9, "how it went")])
def test_posts_how_far_a_run_of_endless_came(discord, sold, left, text):
    """After it has sold everything it has no units, and no money that matters: that says nothing about the run."""
    hook = _hook()
    hook.over(_bot(total=None, wave=152, joined=True, sold=sold, units=[B.Unit(.4, .5, "1")] * left), "run", "how it went")
    _wait(lambda: discord.got)
    embed = discord.got[0].embeds[0]
    assert embed["title"] == "Endless ended at wave 152" and embed["description"] == text
    assert embed["footer"]["text"] == "21 runs, best wave 195"                 # it came in the middle, so it doesn't know how long that took


@pytest.mark.parametrize("what, title, text", [
    ("back in the lobby after a match", "Back in the lobby after a match", "Walk into an elevator, it takes over from there."),
    ("lost the connection, error 277", "Lost the connection, error 277", "It presses Reconnect by itself."),
    ("the game is frozen", "The game is frozen", "Close Roblox and join again."),
    ("the wave hasn't changed for 5 minutes", "The wave hasn't changed for 5 minutes", None)])
def test_posts_when_an_account_may_need_you(discord, what, title, text):
    hook, bot = _hook("problems"), _bot()
    bot.hits = {"number": 277, "button": True}
    hook.alert(bot, what)
    _wait(lambda: discord.got)
    embed = discord.got[0].embeds[0]
    assert (embed["title"], embed.get("description")) == (title, text) and embed["color"] == W.COLOURS["alert"] and discord.got[0].picture


def test_goes_by_what_is_switched_on(discord):
    hook, bot = _hook(), _bot()
    bot.cfg.update(reconnect=False, elevator=True)
    bot.hits, bot.screen = {"number": 277, "button": True}, "lobby"
    hook.alert(bot, "lost the connection, error 277"), hook.alert(bot, "back in the lobby after a match")
    _wait(lambda: len(discord.got) == 2)
    assert [post.embeds[0]["description"] for post in discord.got] == [
        "Lost the connection (error 277). Reconnect is switched off in Settings, so it stays out.", "It walks back to the elevator by itself."]


def test_says_what_an_update_of_roblox_needs(discord):
    """Then every account stands still until somebody comes, so that is worth a post in the middle of the night."""
    hook, bot = _hook("problems"), _bot()
    bot.hits, bot.screen = {"number": 280}, "error"
    hook.alert(bot, bot.problem())
    _wait(lambda: discord.got)
    embed = discord.got[0].embeds[0]
    assert embed["title"] == "Lost the connection, error 280"
    assert embed["description"] == ("Roblox has an update, and the game only lets the new version in (error 280). Close this window and join the game "
                                    "again, Roblox updates itself then.")


def test_a_lost_night_is_posted_once(discord):
    """It is a result, and a problem as well."""
    hook = _hook()
    hook.alert(_bot(), "lost the night"), hook.alert(_bot(), "lost the night without placing a unit"), hook.over(_bot(), "lost", "")
    _wait(lambda: discord.got)
    time.sleep(0.1)
    assert [post.embeds[0]["title"] for post in discord.got] == ["Lost Game 1, Night 2, Easy"]


@pytest.mark.parametrize("posts, link, got", [("all", LINK, ["won", "lost", "run", "alert"]), ("problems", LINK, ["lost", "alert"]), ("", LINK, []),
                                              ("all", "", []), ("all", "https://evil.example/1/2", [])])
def test_posts_only_what_you_want(discord, posts, link, got):
    hook, colours = _hook(posts, link), {colour: how for how, colour in W.COLOURS.items()}
    for how in "won", "lost", "run":
        hook.over(_bot(), how, "")
    hook.alert(_bot(), "the game is frozen")
    _wait(lambda: len(discord.got) >= len(got))
    time.sleep(0.1)
    assert [colours[post.embeds[0]["color"]] for post in discord.got] == got


def test_does_nothing_at_all_while_it_is_off():
    """Whoever doesn't use it can't have any trouble with it either."""
    for hook in _hook(""), _hook("all", ""):
        for how in "won", "lost", "run":
            hook.over(None, how, None)
        hook.alert(None, "the game is frozen")
        assert not hook.waiting and not hook.busy


def test_makes_a_large_picture_smaller_and_goes_without_one(discord):
    hook, bot = _hook(), _bot()
    bot.frame = np.zeros((1440, 2560, 3), np.uint8)
    hook.over(bot, "won", "")
    bot.frame = None                                           # its window has never given one
    hook.over(bot, "won", "")
    _wait(lambda: len(discord.got) == 2)
    assert cv2.imdecode(np.frombuffer(discord.got[0].picture, np.uint8), 1).shape == (720, 1280, 3)
    assert discord.got[1].picture is None and "image" not in discord.got[1].embeds[0]


def test_a_page_it_does_not_know_is_only_small(discord):
    """That can be Roblox's own page, with your friends on it, and others may read that channel."""
    hook, bot = _hook(), _bot()
    bot.screen = "loading"
    hook.alert(bot, "stuck on a screen it doesn't know")
    _wait(lambda: discord.got)
    assert cv2.imdecode(np.frombuffer(discord.got[0].picture, np.uint8), 1).shape[1] == round(1280 / reports.FAR)


# ---------------------------------------------------------------- when Discord doesn't take it

def test_waits_as_long_as_discord_says(discord, monkeypatch):
    slept = []
    monkeypatch.setattr(W, "time", SimpleNamespace(sleep=slept.append, monotonic=time.monotonic))
    discord.answers = [(429, '{"message": "You are being rate limited.", "retry_after": 1.75, "global": false}'), (200, "{}")]
    hook = _hook()
    hook.over(_bot(), "won", "")
    _wait(lambda: len(discord.got) == 2)
    assert slept == [1.75] and discord.got[0].embeds == discord.got[1].embeds and not hook.said


def test_gives_up_when_discord_never_wants_it(discord, monkeypatch):
    monkeypatch.setattr(W, "time", SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic))
    discord.answers = [(429, "<html>you are blocked")]
    hook = _hook()
    hook.greet()
    _wait(lambda: hook.says != W.SENDING)
    assert hook.says == W.FAILS and len(discord.got) == W.WAITS + 1


@pytest.mark.parametrize("status, text", [(404, GONE), (401, '{"message": "Invalid Webhook Token", "code": 50027}')])
def test_forgets_a_webhook_that_is_gone(discord, status, text):
    discord.answers = [(status, text)]
    hook = _hook()
    hook.over(_bot(), "won", "")
    _wait(lambda: hook.said)
    assert hook.cfg["webhook"] == "" and len(discord.got) == 1 and "paste" in hook.said[0] and KEY not in hook.said[0]
    assert json.loads(config.FILE.read_text())["webhook"] == "" and hook.says == W.UNKNOWN, "the settings say so as well"


def test_a_new_link_is_not_forgotten_because_of_the_old_one(discord):
    new, hook = LINK.replace("123", "999"), _hook()

    class Answers(list):
        def __getitem__(self, i):
            hook.cfg["webhook"] = new                          # you have pasted another one while that was on its way
            return 404, GONE
    discord.answers = Answers([0])
    hook.over(_bot(), "won", "")
    _wait(lambda: discord.got)
    time.sleep(0.1)
    assert hook.cfg["webhook"] == new and not hook.said


def test_tries_again_and_says_only_once_that_it_does_not_work(discord):
    discord.answers = [(500, "")]
    hook = _hook()
    hook.over(_bot(), "won", ""), hook.over(_bot(), "won", "")
    _wait(lambda: len(discord.got) == 6)
    _wait(lambda: hook.said)
    assert hook.said == ["couldn't post to Discord: error 500"] and hook.cfg["webhook"] == LINK
    discord.answers = [(200, "{}")]
    hook.over(_bot(), "won", "")
    _wait(lambda: len(discord.got) == 7)
    _wait(lambda: not hook.fails)
    assert len(hook.said) == 1


def test_a_post_that_discord_refuses_is_not_sent_again(discord):
    discord.answers = [(400, '{"message": "Invalid Form Body"}')]
    hook = _hook()
    hook.over(_bot(), "won", "")
    _wait(lambda: hook.said)
    assert len(discord.got) == 1 and hook.said == ["couldn't post to Discord: error 400"]


def test_without_internet_nothing_waits_for_it(monkeypatch):
    """The part that plays must not stand still because of this, and what is waiting must not fill the memory."""
    monkeypatch.setattr(W, "PAUSES", (3600,))
    tried = threading.Event()

    def nobody(*args, **more):
        tried.set()
        raise OSError(f"no way to {LINK}")
    monkeypatch.setattr(W.urllib.request, "urlopen", nobody)
    hook, began = _hook(), time.monotonic()
    for _ in range(3 * W.MOST):
        hook.over(_bot(), "won", "")
    assert tried.wait(5) and time.monotonic() - began < 5 and len(hook.waiting) == W.MOST and not hook.said


def test_never_writes_the_link_into_the_log(monkeypatch):
    def nobody(*args, **more):
        raise ValueError(f"unknown url type: {LINK}")
    monkeypatch.setattr(W.urllib.request, "urlopen", nobody)
    monkeypatch.setattr(W, "PAUSES", ())
    hook = _hook()
    hook.over(_bot(), "won", "")
    _wait(lambda: hook.said)
    assert hook.said == ["couldn't post to Discord: ValueError"]


# ---------------------------------------------------------------- the test you can send

@pytest.mark.parametrize("answer, says, left", [
    ((200, "{}"), W.WORKS, LINK), ((404, GONE), W.UNKNOWN, ""), ((400, '{"code": 220001}'), W.FORUM, LINK), ((500, ""), W.FAILS, LINK),
    ((404, "<html>blocked by your school"), W.FAILS, LINK), ((403, "[1]"), W.FAILS, LINK)])
def test_says_how_the_test_went(discord, answer, says, left):
    """Something on the way can answer as well, and that says nothing about the webhook."""
    discord.answers = [answer]
    hook = _hook("problems")
    hook.greet()
    assert hook.says == W.SENDING
    _wait(lambda: hook.says != W.SENDING)
    assert hook.says == says and hook.cfg["webhook"] == left and len(discord.got) == 1
    assert discord.got[0].embeds[0]["title"] == W.HELLO and discord.got[0].picture is None


# ---------------------------------------------------------------- where it comes from

def test_every_match_is_told_once(monkeypatch):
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
def test_from_the_game_to_the_channel(discord, desk, monkeypatch, mode, waves, title, text, foot):
    """Two matches of a game that is played, and all of the app takes part in that."""
    monkeypatch.setattr(W, "time", B.time)
    game, runner = desk.open(1, games.Game(mode, waves, seconds=10)), games._runner(vote_steps=games._steps(), discord="all", webhook=LINK)
    hook = W.Webhook(runner.cfg, runner.log)
    runner.over, runner.alert = hook.over, hook.alert
    runner.refresh(), runner.toggle()
    games._until(desk, runner, lambda: game.runs > 2, seconds=900)
    _wait(lambda: len(discord.got) >= 2 and not hook.waiting)
    assert [post.embeds[0]["title"] for post in discord.got[:2]] == [title] * 2
    first = discord.got[0].embeds[0]
    assert re.search(text, first["description"]) and re.search(foot, first["footer"]["text"]) and discord.got[0].picture
    assert not [text for _, text in runner.said if "failed" in text or "Discord" in text]


# ---------------------------------------------------------------- the link is a secret: whoever has it can post there

def test_a_report_never_has_the_link(monkeypatch):
    cfg = {**config.DEFAULTS, "accounts": {}, "reports": True, "discord": "all", "webhook": LINK}
    r = reports.Reports(cfg, lambda who, text: None)
    r.heard("", f"something with {LINK} in it")
    parts = r._parts("sent by hand", None, f"Traceback: {LINK}")
    text = " ".join(r._clean(part) for part in parts.values() if isinstance(part, str))
    assert KEY not in text and "123456789012345678" not in text and "something with ~ in it" in text


def test_a_damaged_setting_is_no_problem(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.FILE.write_text(json.dumps({"discord": True, "webhook": 5}))
    cfg = config.load()
    assert cfg["discord"] == "" and cfg["webhook"] == ""
