"""What the reports of a phone have in them, and what they never have."""
import re
import time

import cv2
import numpy as np
import pytest

import phone
from test_reports import receiver as a_receiver

ABOUT = "Android app 0.1, samsung SM-A556B, Android 17 (37)"
CARD, VOTES, CALM = phone.shot("card_1200"), phone.shot("votes_game1"), phone.shot("calm")
POPUP = 0, 612, 123, 720                                # where the first tester had a small window of another app all the time


@pytest.fixture
def app(tmp_path):
    with phone.on_android(tmp_path) as app:
        yield app
        app.phone.end()


receiver = a_receiver


@pytest.fixture
def begin(app, receiver, monkeypatch):
    """begin(picture, ...): the app has just looked at the last one of these."""
    app.reports.ADDRESS = f"http://127.0.0.1:{receiver.server_port}/"
    app.phone.SURE_S = app.android.SLIDES_S = 0.02

    def make(*shots, yes=True, world=None):
        bridge = phone.Bridge(world or phone.Shown(*shots or [CALM]))
        app.phone.begin(bridge, ABOUT, thread=False)
        if yes is not None:
            app.phone.change("reports", "true" if yes else "false")
        app.phone.bot.observe()
        return bridge
    return make


def looks_again(app):
    """Until it is known that everything stays where it is."""
    for _ in range(2):
        app.phone.bot.observe()
        time.sleep(0.03)
    app.phone.bot.observe()


def got(receiver, many=1):
    end = time.monotonic() + 5
    while len(receiver.got) < many and time.monotonic() < end:
        time.sleep(0.01)
    assert len(receiver.got) == many
    return receiver.got[-1]


def picture(report, name="picture"):
    return cv2.imdecode(np.frombuffer(report[name], np.uint8), 1)


def write(img, x, y, text="Somebody_12"):
    """A name where the game or Roblox has one, about as large as there."""
    h, w = img.shape[:2]
    cv2.putText(img, text, (round(x * w), round(y * h)), 0, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    return img


def sharp(img, x0, y0, x1, y1):
    h, w = img.shape[:2]
    return cv2.Laplacian(img[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)], cv2.CV_64F).std()


# ---- what is in it
def test_which_phone_and_the_log_of_the_app(app, begin, receiver):
    bridge = begin()
    bridge.said.append("==== opened, a line of the Java part")
    assert app.phone.report("sent by hand")
    report = got(receiver)
    assert report["what"] == b"sent by hand" and re.search(rb", copy [0-9a-f]{4}, Android app 0.1, samsung SM-A556B, Android 17 \(37\), window 1561 x 720, ", report["about"])
    assert b"a line of the Java part" in report["log"] and b'"slots": ["1"' in report["log"] and picture(report).shape == CALM.shape


@pytest.mark.parametrize("name", ["calm", "votes_game1", "end_lost"])
@pytest.mark.parametrize("stops", [True, False], ids=["after STOP", "while it plays"])
def test_a_report_from_the_apps_page_shows_the_game(app, begin, receiver, name, stops):
    """That button is on the app's own page, so the game is never in front when somebody presses it. And while it goes away, other apps can be
    seen already before the phone says so."""
    bridge = begin(name)
    looks(app, 5)
    if not stops:
        bridge.world.all = [np.full_like(CALM, 255)]    # another app comes up
        looks(app, 1)
    bridge.there = False
    if not stops:
        looks(app, 1)
    assert app.phone.report("sent by hand")
    report = got(receiver)
    assert "picture" in report and sharp(picture(report), 0.36, 0.46, 0.64, 0.98) > 0.5 * sharp(phone.shot(name), 0.36, 0.46, 0.64, 0.98)
    assert re.search(rb", the picture is \d+ s old and shows: (match|votes|end)$", report["about"])


@pytest.mark.parametrize("told", [False, True], ids=["it passed by", "it was a problem before"])
@pytest.mark.parametrize("name", ["end_lost", "votes_game1"])
def test_a_page_it_did_not_know_is_in_a_report(app, begin, receiver, name, told):
    """It passes, and when somebody sends one, the lobby or the next match is there. It is a third as large: that shows what kind of page it is,
    and it can be one of Roblox's own, with your friends on it. On a PC only one that was a problem is kept, and not like this."""
    bridge, page = begin("calm"), cv2.resize(cv2.flip(phone.shot(name), 1), phone.SIZE)       # nothing on it is where or how it looks for it
    assert app.bot.classify(page, app.bot.Templates())[0] in ("loading", "question")
    for img in CALM, page, CALM:
        bridge.world.all = [img]
        app.phone.bot.observe()
        app.phone.bot.since -= 2
        looks(app, 5)
        if told and img is page:
            app.phone.bot.screen = "loading"
            app.phone.wrong("stuck on a screen it doesn't know")
            assert "picture" in got(receiver)
    bridge.there = False
    assert app.phone.report("sent by hand")
    report = got(receiver, 1 + told)
    sent, small = picture(report, "before"), lambda img: cv2.resize(img, (160, 74), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    assert sent.shape[:2] == (720 + 239, 1561) and np.corrcoef(small(sent[720:, :520]), small(page))[0, 1] > 0.8
    assert report["about"].endswith(b", 1 pages it didn't know, the last one 0 minutes ago")


def test_another_app_on_a_page_it_did_not_know_is_black(app, begin, receiver):
    """That page goes with the next report as well, and by then the other app can be gone."""
    bridge, page, (x0, y0, x1, y1) = begin(), cv2.resize(cv2.flip(phone.shot("votes_game1"), 1), phone.SIZE), POPUP
    page[y0:y1, x0:x1] = 255
    bridge.above, bridge.world.all = [POPUP], [page]
    looks_again(app)
    app.phone.bot.since -= 2
    looks(app, 5)
    assert app.phone.bot.screen == "loading"
    app.phone.wrong("something")
    got(receiver)
    bridge.above, bridge.world.all = [], [CALM]
    looks_again(app)
    looks(app, 5)
    assert app.phone.report("sent by hand")
    below = picture(got(receiver, 2), "before")[720:]
    assert below[-25:, :35].max() < 25 and below[:, :520].max() > 100, "where that app was, and the page itself"
    assert below[:, 530:].max() < 25, "it is there only once"


@pytest.mark.parametrize("name", ["end_lost", "votes_game1"])
def test_a_page_it_does_not_know_is_sent_a_third_as_large(app, begin, receiver, name):
    bridge, page = begin("calm"), cv2.resize(cv2.flip(phone.shot(name), 1), phone.SIZE)
    bridge.world.all = [page]
    app.phone.bot.observe()
    app.phone.bot.screen = "loading"
    looks(app, 3)
    app.phone.wrong("stuck on a screen it doesn't know")
    sent = picture(got(receiver)).shape
    assert sent[1] == (520 if app.phone.bot.screen == "loading" else 1561), (sent, app.phone.bot.screen)


@pytest.mark.parametrize("open_", [False, True], ids=["closed again", "still open"])
def test_nobody_in_robloxs_list_of_players_can_be_read(app, begin, receiver, open_):
    """That is a page it doesn't know, too, and its rows go down to the bottom."""
    bridge, page, rows = begin("calm"), (CALM * 0.25).astype(np.uint8), (0.30, 0.42, 0.54, 0.70, 0.82, 0.94)
    h, w = page.shape[:2]
    for y in rows:
        cv2.rectangle(page, (round(0.1 * w), round((y - 0.055) * h)), (round(0.9 * w), round((y + 0.03) * h)), (45, 40, 38), -1)
        cv2.putText(page, "Somebody_1", (round(0.17 * w), round(y * h)), 0, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    for img in (CALM, page) if open_ else (CALM, page, CALM):
        bridge.world.all = [img]
        app.phone.bot.observe()
        app.phone.bot.since -= 2
        looks(app, 5)
    assert app.phone.report("sent by hand")
    report = got(receiver)
    for sent in [picture(report, "before")[-239:, :520], *([picture(report)] if open_ else [])]:
        assert np.corrcoef(cv2.resize(sent, (160, 74)).ravel(), cv2.resize(page, (160, 74)).ravel())[0, 1] > 0.6       # that page is in it
        there = cv2.resize(page, sent.shape[1::-1], interpolation=cv2.INTER_AREA)
        for y in rows:
            assert sharp(sent, 0.16, y - 0.05, 0.36, y + 0.01) < 0.3 * sharp(there, 0.16, y - 0.05, 0.36, y + 0.01), y


@pytest.mark.parametrize("closed", [True, False], ids=["Roblox was closed", "still in the game"])
def test_robloxs_own_page_on_a_tablet_cannot_be_read(app, begin, receiver, closed):
    """There it is sideways, like the game, and your friends are on it."""
    bridge, page = begin("calm"), write(np.full_like(CALM, (24, 20, 18)), 0.5, 0.26)
    bridge.point = 0.9
    for bridge.there, img in (True, CALM), (not closed, CALM), (True, page):
        bridge.world.all = [img]
        looks(app, 3)
    app.phone.wrong("stuck on a screen it doesn't know")
    where = 0.5, 0.2, 0.7, 0.3
    assert (sharp(picture(got(receiver)), *where) < 0.1 * sharp(page, *where)) == closed


@pytest.mark.parametrize("first", ["the page", "no picture"])
def test_nor_when_you_went_there_while_it_was_stopped(app, begin, receiver, first):
    """It doesn't look then, so it hasn't seen that you have left the game."""
    bridge, page = begin("calm"), write(np.full_like(CALM, (24, 20, 18)), 0.5, 0.26)
    bridge.point, takes = 0.9, bridge.picture
    looks(app, 3)
    bridge.world.all = [page]
    app.phone.play(True)
    if first == "no picture":
        bridge.picture = lambda: None
        looks(app, 1)
        bridge.picture = takes
    looks(app, 3)
    app.phone.wrong("stuck on a screen it doesn't know")
    where = 0.5, 0.2, 0.7, 0.3
    assert sharp(picture(got(receiver)), *where) < 0.1 * sharp(page, *where)


def test_nor_when_you_went_there_while_it_plays(app, begin, receiver, monkeypatch):
    """From the game to the next one there are pages that it doesn't know, too. None of those is there for so long."""
    bridge, page, now = begin("calm"), write(np.full_like(CALM, (24, 20, 18)), 0.5, 0.26), time.monotonic
    bridge.point = 0.9
    looks(app, 3)
    bridge.world.all = [page]
    for late in range(0, app.phone.LONG_S + 5, 5):
        monkeypatch.setattr(time, "monotonic", lambda: now() + late)
        looks(app, 1)
    app.phone.wrong("stuck on a screen it doesn't know")
    where = 0.5, 0.2, 0.7, 0.3
    assert sharp(picture(got(receiver)), *where) < 0.1 * sharp(page, *where)


def test_the_macro_can_read_the_picture_of_a_report(app, begin, receiver):
    """When the money can't be read on somebody's phone, whoever makes this has nothing else to try it with."""
    bridge, reads = begin("calm"), app.vision.MoneyReader().read
    for many, name in enumerate(("calm", "card_1200", "enemies", "full"), 1):
        bridge.world.all = [phone.shot(name)]
        looks(app, 4)
        assert app.phone.report("sent by hand")
        assert reads(picture(got(receiver, many))) == reads(phone.shot(name)) is not None, name


def looks(app, times):
    for _ in range(times):
        time.sleep(app.android.SLIDES_S * 1.2)
        app.phone.runner._look(app.phone.bot)


def test_the_same_copy_after_a_restart(tmp_path):
    copies = set()
    for _ in range(2):
        with phone.on_android(tmp_path) as app:
            app.phone.begin(phone.Bridge(phone.Shown("calm")), ABOUT, thread=False)
            copies.add(app.phone.cfg["copy"])
    assert len(copies) == 1 and re.fullmatch("[0-9a-f]{4}", copies.pop())


def test_how_long_a_look_takes(app, begin):
    bridge = begin()
    for _ in range(45):
        app.phone.runner._look(app.phone.bot)
    line, = [it for it in bridge.said if "a look at a match takes" in it]
    assert 0 < float(re.search(r"takes (\d+\.\d\d) s on this phone", line)[1]) < 5


def test_the_log_says_which_screens_it_was_on(app, begin):
    """A page that it doesn't know on that phone passes without another word."""
    bridge = begin("calm")
    for name, screen in ("calm", "match"), (np.full_like(CALM, (60, 50, 40)), "loading"), ("votes_game1", "votes"):
        bridge.world.all = [phone.shot(name) if isinstance(name, str) else name]
        app.phone.bot.observe()
        app.phone.bot.since -= 2                        # it is there for a while
        looks(app, 2)
        assert bridge.said[-1] == f"the screen is: {screen}"
    assert len([line for line in bridge.said if "the screen is" in line]) == 3


def test_the_log_says_where_a_mistake_was(app, begin):
    """Whoever sends a report by hand may have said no to the ones that go out by themselves, and those have it."""
    bridge = begin()

    def broken():
        raise KeyError("something")
    for _ in range(2):
        try:
            broken()
        except KeyError as ex:
            app.phone.runner.failed("step", ex, app.phone.bot)
    assert "step failed: KeyError: 'something'" in bridge.log() and bridge.log().count("in broken") == 1


# ---- when there is one
@pytest.mark.parametrize("says, many", [(500, 2), (429, 1)], ids=["no answer", "too many"])
def test_one_that_could_not_be_sent_is_tried_again(app, begin, receiver, says, many):
    bridge = begin()
    app.phone.mail.TRIES, receiver.answers = (0, 0.4, 0.4), says
    app.phone.wrong("something")
    got(receiver)
    time.sleep(0.1)
    receiver.answers = 204
    time.sleep(1)
    assert len(receiver.got) == many and ("reported a problem: something" in bridge.log()) == (many == 2)
    assert f"couldn't send the report: HTTP Error {says}" in bridge.log()


@pytest.mark.parametrize("says, how", [(204, True), (429, "too many"), (500, False)], ids=["it arrives", "too many", "no answer"])
def test_the_page_gets_to_know_how_sending_one_went(app, begin, receiver, says, how):
    """The receiver takes only a few a minute from one place. The page asked then whether the phone is online."""
    begin()
    receiver.answers = says
    assert app.phone.report("sent by hand") == how


@pytest.mark.parametrize("where", ["phone._for_others", "reports.picture"])
@pytest.mark.parametrize("by_hand", [True, False])
def test_a_mistake_with_the_pictures_keeps_no_report_back(app, begin, receiver, monkeypatch, by_hand, where):
    """The report says what the mistake is, so that one has to arrive all the more."""
    begin()
    of, name = where.split(".")
    monkeypatch.setattr(getattr(app, of), name, lambda *_: 1 / 0)
    assert app.phone.report("sent by hand") if by_hand else app.phone.wrong("something") is None
    report = got(receiver)
    assert not {"picture", "before"} & set(report) and b"ZeroDivisionError" in report["log"]


def test_one_that_is_too_large_goes_without_its_pictures(app, begin, receiver):
    begin()
    receiver.answers = 413
    assert not app.phone.report("sent by hand") and ["picture" in one for one in receiver.got] == [True, False]


def test_nothing_more_goes_out_after_a_no(app, begin, receiver):
    bridge = begin()
    app.phone.mail.TRIES, receiver.answers = (0, 0.4), 500
    app.phone.wrong("something")
    got(receiver)
    app.phone.change("reports", "false")
    receiver.answers = 204
    time.sleep(1)
    assert len(receiver.got) == 1 and "reported a problem" not in bridge.log()


def test_so_many_a_day(app, begin, receiver, monkeypatch):
    """On a PC they are counted until the app is closed, and on a phone nobody closes it for weeks."""
    begin()
    most, app.phone.mail.TRIES = app.reports.MOST, (0,)
    monkeypatch.setattr(app.phone, "SURE_S", 0)
    for day in 1, 2:
        for n in range(most + 3):
            app.phone.wrong(f"something {day} {n}")
        got(receiver, day * most)
        time.sleep(0.3)
        assert len(receiver.got) == day * most
        app.phone.mail.day -= app.phone.DAY_S


def test_the_first_night_counts_once_it_has_arrived(app, begin, receiver):
    begin()
    app.phone.mail.TRIES, receiver.answers, app.phone.bot.stats["wins"] = (0,), 500, 1
    for many, arrived in (1, None), (2, "Android app 0.1"), (2, "Android app 0.1"):
        app.phone._first_night()
        got(receiver, many)
        time.sleep(0.2)
        assert app.phone.cfg.get("first_night") == arrived
        app.phone.mail.sent.clear()                     # an hour later
        receiver.answers = 204


def test_the_first_way_to_an_elevator_counts_also_when_that_arrives_in_the_match(app, begin, receiver):
    """It is out of the elevator by then."""
    begin()
    app.phone.bot.way = app.phone.lobby.Way("christmas", print, 0)
    app.phone.bot.way.inside = 1.0
    real, app.phone.mail._send = app.phone.mail._send, lambda parts: (setattr(app.phone.bot, "way", None), real(parts))[1]
    app.phone._first_night()
    got(receiver, 1)
    time.sleep(0.2)
    assert receiver.got[0]["what"] == b"the first way to an elevator for Christmas nights of Android app 0.1: in it", receiver.got[0]["what"]
    assert app.phone.cfg.get("first_way_christmas") == "Android app 0.1" and "first_way_night" not in app.phone.cfg


@pytest.mark.parametrize("yes", [False, None])
def test_nothing_goes_out_without_a_yes(app, begin, receiver, yes):
    begin(yes=yes)
    app.phone.wrong("the app was closed while it played: a crash")
    app.phone.runner.failed("look", ValueError("x"), app.phone.bot)
    time.sleep(0.3)
    assert not receiver.got


def test_what_the_phone_did_to_the_app_is_reported(app, begin, receiver):
    begin()
    app.phone.wrong("the phone held the app up")
    assert got(receiver)["what"] == b"the phone held the app up"


def test_a_phone_that_gives_no_pictures_is_reported(app, begin, receiver):
    """Nothing can be played on such a one, and what Android has answered is in the log."""
    bridge = begin()
    bridge.said.append("no picture: 4")
    app.phone.play(True)
    bridge.picture, app.phone.bot.dark = lambda: None, time.monotonic() - app.bot.DARK_S - 1
    app.phone.runner.turn()
    report = got(receiver)
    assert report["what"] == b"Android gives no pictures of the game" and b"no picture: 4" in report["log"] and "picture" not in report


def test_the_first_night_of_each_version(app, begin, receiver, monkeypatch):
    """Good nights are worth knowing, too."""
    begin()
    turn = app.phone.Player.turn
    monkeypatch.setattr(app.runner.Runner, "turn", lambda self: None)
    app.phone.play(True)
    turn(app.phone.runner)
    app.phone.bot.stats["wins"] = 1
    for _ in range(3):
        turn(app.phone.runner)
    assert got(receiver)["what"] == b"the first night of Android app 0.1: won"
    app.phone.about = ABOUT.replace("0.1", "0.2")
    turn(app.phone.runner)
    assert got(receiver, 2)["what"] == b"the first night of Android app 0.2: won"


def test_the_first_run_on_endless_of_each_version(app, begin, receiver, monkeypatch):
    """A night says nothing about it: that has other pages, and there everything gets sold."""
    begin()
    monkeypatch.setattr(app.runner.Runner, "turn", lambda self: None)
    app.phone.play(True)
    app.phone.bot.stats.update(runs=1, best_wave=152)
    for _ in range(3):
        app.phone.runner.turn()
    assert got(receiver)["what"] == b"the first run on Endless of Android app 0.1: wave 152"
    app.phone.bot.stats["wins"] = 1
    app.phone.runner.turn()
    assert got(receiver, 2)["what"] == b"the first night of Android app 0.1: won"


def test_the_first_night_waits_for_a_yes(app, begin, receiver, monkeypatch):
    begin(yes=None)
    monkeypatch.setattr(app.runner.Runner, "turn", lambda self: None)
    app.phone.play(True)
    app.phone.bot.stats["losses"] = 1
    app.phone.runner.turn()
    app.phone.change("reports", "true")
    app.phone.runner.turn()
    assert got(receiver)["what"] == b"the first night of Android app 0.1: lost"


# ---- what nobody can read
@pytest.mark.parametrize("shot, x, y", [(CARD, 0.05, 0.28), (CARD, 0.20, 0.28), (CALM, 0.02, 0.2), (CALM, 0.3, 0.6), (CALM, 0.86, 0.15), (CALM, 0.78, 0.5),
                                        (VOTES, 0.44, 0.40), (VOTES, 0.15, 0.40), (VOTES, 0.7, 0.33)],
                         ids=["owner", "owner, long", "chat", "chat, low", "players", "players, low", "vote", "vote on the left", "vote on the right"])
def test_names_and_chat_can_not_be_read(app, begin, receiver, shot, x, y):
    written = write(shot.copy(), x, y)
    begin(written)
    app.phone.wrong("something")
    place = x, y - 0.03, x + 0.08, y + 0.005
    assert sharp(written, *place) > 25 and sharp(picture(got(receiver)), *place) < 6


@pytest.mark.parametrize("x, y", [(0.42, 0.40), (0.70, 0.62)], ids=["over your head", "over somebody else's"])
def test_the_chat_over_a_head_can_not_be_read(app, begin, receiver, x, y):
    """Roblox shows what somebody says there as well, dark on a light grey plate, for a quarter of a minute."""
    written, (h, w) = CALM.copy(), CALM.shape[:2]
    cv2.rectangle(written, (round(x * w) - 15, round(y * h) - 35), (round((x + 0.16) * w), round(y * h) + 15), (247, 249, 250), -1)
    cv2.putText(written, "Somebody says", (round(x * w), round(y * h)), 0, 0.95, (61, 59, 57), 2, cv2.LINE_AA)
    begin(written)
    app.phone.wrong("something")
    sent, place = picture(got(receiver)), (x, y - 0.04, x + 0.14, y + 0.01)
    assert sharp(written, *place) > 25 and sharp(sent, *place) < 6
    assert sharp(sent, 0.36, 0.84, 0.64, 0.98) > 0.5 * sharp(CALM, 0.36, 0.84, 0.64, 0.98)          # and the rest of it can


@pytest.mark.parametrize("name, place", [("card_1200", (0.05, 0.69, 0.27, 0.79)), ("calm", (0.43, 0.16, 0.57, 0.31)), ("calm", (0.36, 0.84, 0.64, 0.98)),
                                         ("end_lost", (0.37, 0.26, 0.63, 0.33)), ("choose", (0.3, 0.3, 0.7, 0.42))],
                         ids=["buttons of a card", "wave and money", "units", "won or lost", "nights"])
def test_what_it_plays_by_can_be_seen(app, begin, receiver, name, place):
    begin(name)
    app.phone.wrong("something")
    assert sharp(picture(got(receiver)), *place) > 0.5 * sharp(phone.shot(name), *place)


def test_another_app_on_top_of_it_is_black(app, begin, receiver):
    """Something small of one can stay there all the time, and the rest shows how it goes."""
    bridge = begin()
    bridge.above = [POPUP]
    looks_again(app)
    app.phone.wrong("something")
    sent, (x0, y0, x1, y1) = picture(got(receiver)), (at / size for at, size in zip(POPUP, 2 * phone.SIZE))
    h, w = sent.shape[:2]
    assert sent[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)].max() < 25
    assert sharp(sent, 0.36, 0.84, 0.64, 0.98) > 0.5 * sharp(CALM, 0.36, 0.84, 0.64, 0.98)


def test_no_picture_when_nobody_knows_where_that_is(app, begin, receiver):
    bridge = begin()
    bridge.unsure = True
    looks_again(app)
    app.phone.wrong("something")
    assert "picture" not in got(receiver)


@pytest.mark.parametrize("comes", [True, False], ids=["comes", "goes"])
def test_no_picture_while_something_is_on_its_way(app, begin, receiver, comes):
    """It isn't where Android says it is then."""
    app.android.SLIDES_S = 60
    bridge = begin()
    bridge.above = [] if comes else [POPUP]
    looks_again(app)
    bridge.above = [POPUP] if comes else []
    looks_again(app)
    app.phone.wrong("something")
    assert "picture" not in got(receiver)


def test_nor_the_one_right_before_it(app, begin, receiver):
    """It can be on its way in already while nothing knows of it yet."""
    bridge = begin()
    before = app.phone.bot.frame
    bridge.above = [(600, 0, 1700, 200)]
    app.phone.bot.observe()
    app.phone.bot.frame = before
    app.phone.wrong("something")
    assert "picture" not in got(receiver)


@pytest.mark.parametrize("gone", [True, False], ids=["another app", "a message"])
def test_nor_the_last_one_if_something_comes_right_after_it(app, begin, receiver, gone):
    app.phone.SURE_S = 0.2
    bridge = begin()
    app.phone.wrong("something")
    bridge.there, bridge.above = not gone, [] if gone else [(600, 0, 1700, 200)]
    assert "picture" not in got(receiver)


def test_the_other_sides_only_if_nothing_came_up_in_that_match(app, begin, receiver):
    """Nobody knows when their pictures were taken."""
    small = app.camera.small(CALM)
    bridge, bot = begin(), app.phone.bot
    seen = []
    for above, new in (([], True), ([POPUP], False), ([], False), ([POPUP], True)):
        bridge.above = above
        looks_again(app)
        bot.played, bot.story = bot.frame, lambda: ("", [small])
        if new:
            bot.match = app.bot.Match(time.monotonic())
        app.phone.mail.sent.clear()
        app.phone.wrong("something")
        seen.append(picture(got(receiver, len(seen) + 1), "before"))
    high = [img.shape[0] for img in seen]
    assert high[0] == high[3] > high[1] == high[2]      # those two have a row with the other side
    third, (x0, y0, x1, y1) = seen[3].shape[1] / 3 / phone.SIZE[0], POPUP
    row = seen[3][high[1]:]
    assert row[round(y0 * third) + 1:round(y1 * third), :round(x1 * third)].max() < 30 < row.max()


def test_the_buttons_of_a_card_that_kept_it_from_an_upgrade(app, begin, receiver):
    """Only them, as large as they were. And nobody can tell what was in front of them if there was something in that match."""
    bridge, bot, high = begin(CARD), app.phone.bot, []
    for above in [], [POPUP]:
        bridge.above = above
        looks_again(app)
        bot.match, bot.played, card = app.bot.Match(time.monotonic()), bot.frame, app.vision.unit_card(bot.frame)
        bot._in_vain((card, bot.frame, None), False, False, True, False, True)
        upgrade, _, sell, _, w, h = card.buttons
        assert bot.match.row.shape == (h, sell + w - upgrade, 3)
        app.phone.mail.sent.clear()
        app.phone.wrong("something")
        high.append(picture(got(receiver, len(high) + 1), "before").shape[0])
    assert high[0] - high[1] == 2 * h


def test_the_macro_still_sees_the_names(app, begin, receiver):
    """What is sent is a copy."""
    begin(CARD)
    before = app.phone.bot.frame.copy()
    app.phone.wrong("something")
    got(receiver)
    assert np.array_equal(app.phone.bot.frame, before)
