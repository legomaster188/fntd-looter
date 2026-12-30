"""Problem reports, sent to a pretend receiver on this computer. Nothing here reaches the real one."""
import http.server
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
import shapes  # noqa: E402
from looter import config, reports as R  # noqa: E402

FRAME = cv2.imread(str(ROOT / "tests" / "frames" / "match_eb05c0.png"))        # 1280x720


def R_seen(frame):
    """A picture as it arrives."""
    return cv2.imdecode(np.frombuffer(R.picture(frame), np.uint8), 1)


@pytest.fixture
def receiver(monkeypatch):
    """receiver.got: the reports that came in, each as {part: bytes}. receiver.answers: what it says to them."""
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            edge = b"--" + re.search(r"boundary=(\S+)", self.headers["Content-Type"])[1].encode()
            parts = {}
            for part in body.split(edge)[1:-1]:
                head, content = part[2:-2].split(b"\r\n\r\n", 1)
                parts[re.search(rb'name="(\w+)"', head)[1].decode()] = content
            assert body.endswith(edge + b"--\r\n")
            receiver.got.append(parts)
            self.send_response(receiver.answers)
            self.end_headers()

        def log_message(self, *args):
            pass

    receiver = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    receiver.got, receiver.answers = [], 204
    monkeypatch.setattr(R, "ADDRESS", f"http://127.0.0.1:{receiver.server_port}/")
    threading.Thread(target=receiver.serve_forever, daemon=True).start()
    yield receiver
    receiver.shutdown(), receiver.server_close()


def _reports(yes=True, **settings):
    said = []
    r = R.Reports({**config.DEFAULTS, "accounts": {}, "reports": yes, **settings}, lambda who, text: said.append(text))
    r.said = said
    return r


def _window(name="Account 1", frame=FRAME, played=None, sides=(), story="", row=None, screen="match", **settings):
    return SimpleNamespace(name=name, frame=frame, played=played, screen=screen, state=lambda: "Wave 4 of 15", win=SimpleNamespace(hwnd=0),
                           story=lambda: (story, list(sides)), close_up=lambda: row,
                           cfg={**config.DEFAULTS, **settings})


def _wait(receiver, n=1):
    until = time.monotonic() + 5
    while len(receiver.got) < n and time.monotonic() < until:
        time.sleep(0.01)
    return receiver.got


def test_a_report_has_the_log_the_versions_and_a_picture(receiver):
    r = _reports()
    r.heard("", "started")
    r.heard("Account 1", "match started, window 816 x 638")
    r.wrong("back in the lobby after a match", _window())
    got, = _wait(receiver)
    assert got["what"] == b"back in the lobby after a match"
    assert R.__version__.encode() in got["about"] and b"1280 x 720" in got["about"] and b"Wave 4 of 15" in got["about"]
    assert re.search(rb", \d+ GB of memory", got["about"]) or R.system.memory()[0] == 0
    assert re.search(rb", the app has \d+\.\d and [\d.]+ are left with the page file", got["about"]) or R.system.own_memory() == (None, None)
    assert re.search(rb"\d\d:\d\d:\d\d  started\n\d\d:\d\d:\d\d  Account 1: match started, window 816 x 638", got["log"])
    picture = cv2.imdecode(np.frombuffer(got["picture"], np.uint8), 1)
    assert picture.shape[1] == R.WIDE and len(got["picture"]) < 200_000


def test_a_report_shows_how_the_match_looked_last(receiver):
    """Back in the lobby: what it took for a match right before that is what one wants to see."""
    end = np.full_like(FRAME, 30)
    cv2.putText(end, "Play Again?", (500, 480), 0, 1, (255, 255, 255), 2)
    r = _reports()
    r.wrong("back in the lobby after a match", _window(played=end))
    got, = _wait(receiver)
    before = cv2.imdecode(np.frombuffer(got["before"], np.uint8), 1)
    assert cv2.absdiff(before, R_seen(end)).mean() < 3 and "picture" in got
    r.wrong("stuck", _window(played=FRAME))                                     # it is still that one
    assert "before" not in _wait(receiver, 2)[1]


SMALL = 240, 427                                       # a third of FRAME


@pytest.mark.parametrize("sides", [[], [np.full((360, 640, 3), 90, np.uint8)]], ids=["one side", "two sides"])
def test_a_picture_of_a_page_it_does_not_know_is_small(receiver, sides):
    """That can be Roblox's own page with your friends on it. How the match looked last is the game, so that stays large."""
    r = _reports()
    r.wrong("stuck on a screen it doesn't know", _window(screen="loading", played=np.full_like(FRAME, 30), sides=sides))
    got, = _wait(receiver)
    picture, before = (cv2.imdecode(np.frombuffer(got[part], np.uint8), 1) for part in ("picture", "before"))
    assert picture.shape[:2] == SMALL and before.shape[1] == R.WIDE and b"1280 x 720" in got["about"]


def test_a_page_it_does_not_know_is_not_sent_twice(receiver):
    """And a window without a picture is still reported."""
    r = _reports()
    r.wrong("stuck", _window(screen="loading", played=FRAME))
    r.wrong("step failed", _window(screen="loading", frame=None))
    got = {g["what"]: g for g in _wait(receiver, 2)}
    assert cv2.imdecode(np.frombuffer(got[b"stuck"]["picture"], np.uint8), 1).shape[:2] == SMALL and "before" not in got[b"stuck"]
    assert "picture" not in got[b"step failed"]


@pytest.mark.parametrize("agreed", [True, False])
@pytest.mark.parametrize("played", [None, np.full_like(FRAME, 30)], ids=["no match seen", "a match seen"])
def test_a_log_that_you_send_later_shows_the_page_it_did_not_know(receiver, agreed, played):
    """A tester's app saw nothing of a whole match. They started Roblox again, played on, and sent the log: with a picture of a match
    that was fine. The page goes with it small, below how the last match looked. It can be from a window of another size."""
    odd = np.full((599, 958, 3), (200, 40, 120), np.uint8)
    r = _reports(yes=agreed)
    r.wrong("stuck on a screen it doesn't know", _window(screen="loading", frame=odd))
    assert len(_wait(receiver, 1) if agreed else receiver.got) == agreed
    assert r.send("sent by hand", _window(played=played))
    before = cv2.imdecode(np.frombuffer(receiver.got[-1]["before"], np.uint8), 1)
    there = (np.abs(before.astype(int) - (200, 40, 120)).max(axis=2) < 25).sum()
    assert there == pytest.approx((958 // 3) * (599 // 3), rel=0.05) and before.shape[1] == (R.WIDE if played is not None else 958 // 3)


@pytest.mark.parametrize("last, size", [(np.full_like(FRAME, 30), SMALL), (FRAME, (720, 1280))], ids=["another one", "of a match"])
def test_after_a_mistake_only_a_picture_of_a_match_is_large(receiver, last, size):
    """It may have been in the middle of telling what that page is, and what it says about it is from the one before."""
    _reports().wrong("look failed: error", _window(played=last), "Traceback: line 5")
    got, = _wait(receiver)
    assert cv2.imdecode(np.frombuffer(got["picture"], np.uint8), 1).shape[:2] == size


@pytest.mark.parametrize("zoom", [1.25, 1.5])
def test_the_chat_cannot_be_read_either_where_windows_shows_everything_larger(receiver, monkeypatch, zoom):
    """What stood in the box of the chat could be read on a tester's picture: at 125% it reaches further down."""
    monkeypatch.setattr(R.system, "zoom", lambda win: zoom)
    frame = np.full((981, 1624, 3), 40, np.uint8)
    x, y = round(420 * zoom), round(330 * zoom)
    cv2.putText(frame, "hello there", (x - 100, y), 0, 0.5 * zoom, (255, 255, 255), 1, cv2.LINE_AA)
    assert _reports(yes=False).send("sent by hand", _window(frame=frame))
    picture = cv2.imdecode(np.frombuffer(receiver.got[0]["picture"], np.uint8), 1)
    there = lambda img: img[(y - 15) * img.shape[1] // 1624:(y + 5) * img.shape[1] // 1624, (x - 100) * img.shape[1] // 1624:x * img.shape[1] // 1624]
    assert np.ptp(there(frame)) > 150 and np.ptp(there(picture)) < 40


def test_a_report_shows_every_side_it_has_looked_at(receiver):
    """After a lost night one wants to know where they came from. Nobody can read the chat on those pictures either."""
    end, side = np.full_like(FRAME, 30), np.full((360, 640, 3), (40, 90, 40), np.uint8)
    for y in range(20, 170, 9):
        cv2.putText(side, "Somebody: hello there", (5, y), 0, 0.3, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.circle(side, (500, 250), 40, (0, 0, 255), -1)
    r = _reports()
    r.wrong("lost the night", _window(played=end, sides=[side, side[:, ::-1]], story="side 1: enemies"))
    got, = _wait(receiver)
    before = cv2.imdecode(np.frombuffer(got["before"], np.uint8), 1)
    h, w = before.shape[:2]
    assert w == R.WIDE and h == 720 + w // 3 * 9 // 16 and len(got["before"]) < 200_000 and b"side 1: enemies" in got["log"]
    row = cv2.resize(before[720:], (1920, 360))
    assert np.allclose(row[250, [500, 640 + 139]], (0, 0, 255), atol=30) and row[:, 1300:].max() < 12        # and none in third place
    sharp = lambda img: cv2.Laplacian(img[20:170, 5:180], cv2.CV_64F).std()
    assert sharp(row) < 0.15 * sharp(side)


def test_a_report_has_the_settings_and_which_copy_it_is_from(receiver):
    r = _reports()
    r.wrong("stuck", _window(slots=["2", "4"], endless_end=95, vote_steps=[[0.5, 0.5]] * 4, steps_before=[[0.25, 0.5]]))
    r.wrong("step failed")
    one, two = _wait(receiver, 2)
    for setting in (b'"slots": ["2", "4"]', b'"endless_end": 95', b'"steps_before": [[0.25, 0.5]]'):
        assert setting in one["log"] + two["log"]
    copy = r.cfg["copy"]
    assert re.fullmatch("[0-9a-f]{4}", copy) and copy.encode() in one["about"] and copy.encode() in two["about"]


def test_a_report_says_that_the_account_has_settings_of_its_own(receiver):
    """Then the night on the first page isn't the one it plays."""
    r = _reports()
    b = _window(night={"game": 1, "night": 1, "level": "Easy"})
    r.wrong("stuck", b)
    b.own, r.cfg["night"] = {"own": True}, {"game": 2, "night": 3, "level": "Easy"}
    r.wrong("lost the night", b)
    one, two = sorted(_wait(receiver, 2), key=lambda parts: parts["what"], reverse=True)
    assert b"night of all" not in one["log"] and b'"own": false' in one["log"]
    assert b'"own": true' in two["log"] and b'"night of all": {"game": 2, "night": 3, "level": "Easy"}' in two["log"]


def test_says_that_it_has_reported_something(receiver):
    r = _reports()
    r.wrong("stuck", _window())
    until = time.monotonic() + 5
    while not r.said and time.monotonic() < until:
        time.sleep(0.01)
    assert r.said == ["reported a problem: stuck"]
    receiver.answers = 502
    r.wrong("step failed", _window())
    _wait(receiver, 2)
    time.sleep(0.2)
    assert len(r.said) == 1


def test_what_went_wrong_in_the_app_itself_has_no_picture(receiver):
    _reports().wrong("step failed", more="Traceback: line 5")
    got, = _wait(receiver)
    assert "picture" not in got and b"Traceback: line 5" in got["log"]


@pytest.mark.parametrize("yes", [None, False])
def test_nothing_is_sent_without_a_yes(receiver, yes):
    _reports(yes).wrong("step failed", _window())
    time.sleep(0.3)
    assert not receiver.got


def test_nothing_is_sent_when_there_is_no_receiver(receiver, monkeypatch):
    asked = []
    monkeypatch.setattr(R, "ADDRESS", "")
    monkeypatch.setattr(R.urllib.request, "urlopen", lambda *a, **k: asked.append(a))
    _reports().wrong("step failed", _window())
    time.sleep(0.3)
    assert not asked


def test_the_same_problem_is_not_reported_again_and_again(receiver, monkeypatch):
    r, now = _reports(), [1000.0]
    monkeypatch.setattr(R, "time", SimpleNamespace(monotonic=lambda: now[0], strftime=time.strftime))
    for _ in range(3):
        r.wrong("step failed", _window())
    r.wrong("stuck", _window())
    now[0] += R.AGAIN_S + 1
    r.wrong("step failed", _window())
    _wait(receiver, 3)
    time.sleep(0.3)
    assert sorted(g["what"] for g in receiver.got) == [b"step failed", b"step failed", b"stuck"]


def test_it_never_floods(receiver, monkeypatch):
    r = _reports()
    for n in range(R.MOST + 10):
        r.wrong(f"problem {n}")
    _wait(receiver, R.MOST)
    time.sleep(0.3)
    assert len(receiver.got) == R.MOST


def test_the_names_of_the_accounts_stay_here(receiver):
    r = _reports(accounts={"SomebodyElse": {}, "Some": {}})
    r.heard("Somebody_12", "won, playing again")
    r.heard("", "SomebodyElse: window closed, C:\\Users\\Realname\\file")
    r.wrong("step failed in Somebody_12", _window("Somebody_12"), more=f'File "{Path.home()}\\x.py"')
    got, = _wait(receiver)
    everything = b"".join(got[k] for k in ("what", "about", "log"))
    assert b"Some" not in everything and b"Realname" not in everything and str(Path.home()).encode() not in everything
    assert b"Account A: won, playing again" in got["log"]


def test_nobody_can_read_the_chat_or_the_list_of_players(receiver):
    frame = np.full((638, 816, 3), 40, np.uint8)
    for y in range(30, 340, 18):                                                # a chat full of text
        cv2.putText(frame, "Somebody: hello there", (10, y), 0, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(frame, "Somebody_12", (700, y), 0, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(frame, "YES", (330, 540), 0, 0.8, (0, 255, 0), 2)
    before = frame.copy()
    picture = cv2.imdecode(np.frombuffer(R.picture(frame), np.uint8), 1)
    sharp = lambda img, x0, y0, x1, y1: cv2.Laplacian(img[y0:y1, x0:x1], cv2.CV_64F).std()
    assert sharp(picture, 0, 0, 180, 330) < 0.15 * sharp(frame, 0, 0, 180, 330)
    assert sharp(picture, 690, 0, 816, 330) < 0.15 * sharp(frame, 690, 0, 816, 330)
    assert sharp(picture, 320, 510, 400, 550) > 0.7 * sharp(frame, 320, 510, 400, 550)
    assert np.array_equal(frame, before)                                        # the bot still looks at this one


@pytest.mark.parametrize("w, h, zoom", [(1920, 1080, 1.0), (1366, 768, 1.0), (958, 599, 1.0), (1920, 1080, 1.25)])
def test_nobody_can_read_a_long_list_of_players(w, h, zoom):
    """In the lobby it goes far down, and it is wider than what is hidden while it is closed."""
    rows = int((0.8 * h / zoom - 110) // 41)
    frame = shapes.people(cv2.resize(FRAME, (w, h)), rows, zoom)
    picture = cv2.resize(cv2.imdecode(np.frombuffer(R.picture(frame, zoom=zoom), np.uint8), 1), (w, h))
    sharp = lambda img, x0, y0, x1, y1: cv2.Laplacian(img[y0:y1, x0:x1], cv2.CV_64F).std()
    names = w - round(322 * zoom), round(100 * zoom), w - 4, round((105 + 41 * rows) * zoom)
    assert sharp(picture, *names) < 0.15 * sharp(frame, *names)
    assert sharp(picture, int(0.35 * w), int(0.6 * h), int(0.6 * w), h) > 0.1 * sharp(frame, int(0.35 * w), int(0.6 * h), int(0.6 * w), h)


def test_nobody_can_read_the_list_of_players_in_the_small_pictures_either():
    """Those are what it looked like in other directions, and its X is only a few pixels large in them."""
    frame = shapes.people(cv2.resize(FRAME, (1920, 1080)), 18)
    side = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
    got = cv2.imdecode(np.frombuffer(R.picture(frame, [side], wide=1920), np.uint8), 1)
    small, was = got[-360:, :640], cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
    sharp = lambda img: cv2.Laplacian(img[34:280, 640 - 107:638], cv2.CV_64F).std()
    assert got.shape[0] == 1080 + 360 and sharp(small) < 0.15 * sharp(was)


def test_a_phones_pictures_stay_as_they_were(monkeypatch):
    """There is no such list on a phone, but the wave is where it would be."""
    monkeypatch.setattr(R.layout, "now", R.layout.PHONE)
    noise = np.random.default_rng(1).integers(0, 255, (720, 1560, 3), np.uint8)
    assert np.array_equal(R._private(noise, 1560)[:350, 1560 - 330:1560 - 200], noise[:350, 1560 - 330:1560 - 200])


def test_a_report_has_the_buttons_of_the_card_that_kept_it_from_an_upgrade(receiver):
    row = np.zeros((60, 300, 3), np.uint8)
    row[::2, ::2] = 255
    assert _reports(yes=False).send("sent by hand", _window(played=FRAME.copy(), row=row))
    before = cv2.imdecode(np.frombuffer(receiver.got[0]["before"], np.uint8), 1)
    assert before.shape[:2] == (720 + 2 * 60, 1280) and before[720:, :600].max() > 200


def test_the_buttons_of_a_card_come_as_they_were(receiver):
    """What a unit's card said is in letters a few pixels high: made smaller with the rest of the picture, nobody can read them."""
    frame = np.full((1080, 1920, 3), 40, np.uint8)
    row = np.zeros((60, 300, 3), np.uint8)
    row[::2, ::2] = 255                                                         # a pattern that any other size would blur
    picture = cv2.imdecode(np.frombuffer(R.picture(frame, (), row), np.uint8), 1)
    assert picture.shape[:2] == (720 + 2 * 60, 1280)
    part = picture[720:, :600].astype(int)
    assert part[::4, ::4].mean() > 200 and part[2::4, 2::4].mean() < 55 and picture[720:, 600:].max() < 40


def test_pictures_of_other_sides_do_not_replace_the_buttons_of_a_card():
    """A match nearly always has those, and then the one thing that tells why no unit got better was missing."""
    frame, side, row = (np.full((*size, 3), light, np.uint8) for size, light in (((720, 1280), 60), ((240, 426), 120), ((40, 300), 250)))
    without, with_it = (cv2.imdecode(np.frombuffer(R.picture(frame, [side] * 2, one), np.uint8), 1) for one in (None, row))
    assert len(without) < 720 + 250 and len(with_it) == len(without) + 80
    assert with_it[-70:-10, 10:590].min() > 230


@pytest.mark.parametrize("answers, went", [(204, True), (429, False), (502, False)])
def test_sending_it_yourself(receiver, answers, went):
    receiver.answers = answers
    r = _reports(yes=False)
    r.heard("", "started")
    assert r.send("sent by hand", _window()) is went
    assert receiver.got[0]["what"] == b"sent by hand"


def test_no_internet_is_no_problem(monkeypatch):
    monkeypatch.setattr(R, "ADDRESS", "http://127.0.0.1:9/")
    assert _reports().send("sent by hand") is False


def test_the_log_is_still_there_after_an_update(receiver, monkeypatch, tmp_path):
    """An update closes the app. Two testers sent the log right after it, and there was nothing in it."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    before = _reports()
    for n in range(R.LINES):
        before.heard("Somebody 日本", f"lost {n}, playing again")
    before.keep()
    r = _reports()
    old = r.remember()
    assert len(old) == R.LINES and "Somebody 日本: lost 399, playing again" in old[-2]
    r.heard("", "this is version 9.9.9 now")
    assert r.send("sent by hand")
    log = receiver.got[0]["log"].decode()
    assert re.search(r"Account A: lost 399, playing again\n\d\d:\d\d:\d\d  closed on \d{4}-\d\d-\d\d\n\d\d:\d\d:\d\d  this is version 9.9.9 now",
                     log) and "Somebody" not in log


def test_what_happened_hours_ago_is_still_in_the_log(receiver, monkeypatch, tmp_path):
    """After a night only the upgrades of the last hour were in it, and not that two windows had closed. It leaves out what every match has."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    r = _reports()
    r.heard("", "started")
    r.heard("Somebody 日本", "window closed")
    for n in range(R.LINES):
        for text in f"upgraded a slot 4 unit to level {n} for $26,434", "placed a unit from slot 2 for $1,200 (4 down now)", "speed set to 1.5x":
            r.heard("Somebody 日本", text)
    r.keep()
    after = _reports()
    assert len(after.remember()) == R.LINES
    after.heard("", "this is version 9.9.9 now")
    assert after.send("sent by hand")
    log = receiver.got[0]["log"].decode()
    first = re.search(r"\n\d\d:\d\d:\d\d  started\n\d\d:\d\d:\d\d  Account A: window closed\n(.+)\n\d\d:\d\d:\d\d  Account A: (upgraded|placed|speed)", log)
    assert first and "Somebody" not in log and log.count("upgraded a slot") <= R.LINES / 3 + 1


def test_not_more_than_so_many_of_those_lines(monkeypatch, tmp_path):
    r = _reports()
    for n in range(3 * R.LINES):
        r.heard("", f"lost {n}, playing again")
    assert len(r.earlier) == R.EARLIER and "lost 799," in r.earlier[-1] and "lost 800," in r.lines[0]


@pytest.mark.parametrize("kept", [None, "", "{", "[]", '{"names": [], "lines": 4}', '{"names": 3, "lines": []}', '{"names": [1], "lines": [null]}',
                                  '{"names": [], "lines": [], "earlier": 4}', '{"names": [], "lines": ["1"], "earlier": [null]}'])
def test_a_damaged_log_keeps_nothing_from_opening(monkeypatch, tmp_path, kept):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    if kept is not None:
        (tmp_path / R.KEPT).write_text(kept)
    r = _reports()
    assert r.remember() == [] and not r.lines and not r.earlier and r.names == []


def test_a_log_that_cannot_be_kept_is_no_problem(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "not there" / "settings.json")
    r = _reports()
    r.heard("", "started")
    r.keep()


def test_a_very_long_log_is_cut(receiver):
    r = _reports()
    for n in range(5000):
        r.heard("Account 1", f"line {n} " + "x" * 200)
    r.wrong("step failed")
    got, = _wait(receiver)
    assert b"line 4999" in got["log"] and b"line 100 " not in got["log"] and len(got["log"]) < 200_000
