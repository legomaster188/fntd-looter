"""Getting a newer version, from a pretend GitHub on this computer. Nothing here reaches the real one."""
import hashlib
import http.server
import json
import os
import socket
import ssl
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import updates as U  # noqa: E402

EXE = b"MZ this is the new version" * 50


@pytest.fixture
def github(monkeypatch, tmp_path):
    """github.release("9.0.0") puts a version out; github.asked: what was asked for."""
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            github.asked.append(self.path)
            body = github.files.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    github = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    github.files, github.asked = {}, []
    at = f"http://127.0.0.1:{github.server_port}"

    def release(version, body=EXE, digest=None, address=None):
        assets = []
        for name in (U.SETUP, U.SINGLE):
            github.files[f"/files/v{version}/{name}"] = body
            assets.append({"name": name, "browser_download_url": address or f"{at}/files/v{version}/{name}",
                           "digest": "sha256:" + hashlib.sha256(EXE).hexdigest() if digest is None else digest})
        github.files["/latest"] = json.dumps({"tag_name": f"v{version}", "assets": assets}).encode()
    github.release = release
    monkeypatch.setattr(U, "LATEST", f"{at}/latest")
    monkeypatch.setattr(U, "FILES", f"{at}/files/")
    monkeypatch.setattr(U, "FOLDER", tmp_path / "update")
    monkeypatch.setattr(U, "__version__", "2.0.2")
    monkeypatch.setattr(U, "trusted", lambda: None)             # this one has no certificate, and it takes a while
    threading.Thread(target=github.serve_forever, daemon=True).start()
    yield github
    github.shutdown(), github.server_close()


def test_says_what_went_wrong(github, monkeypatch):
    """A version that doesn't open on somebody's computer: that is worth a report."""
    github.release("2.0.3")
    u, wrong = _updates(monkeypatch, runs=False), []
    u.wrong = lambda what, bot=None, more="": wrong.append(what)
    u.look()
    u.ready = "2.0.3", Path("2.0.3 new.exe")
    monkeypatch.setattr(U, "same", lambda path, checksum: True)
    monkeypatch.setattr(U, "put_in", lambda file: 1 / 0)
    u._go()
    assert wrong == ["version 2.0.3 doesn't run", "version 2.0.3 could not go in"]


def _updates(monkeypatch, mine=U.SINGLE, runs=True, **settings):
    monkeypatch.setattr(U, "mine", lambda: mine)
    monkeypatch.setattr(U, "runs", lambda exe: runs)
    said = []
    cfg = {"updates": True, "update_got": "", "update_tried": "", **settings}
    u = U.Updates(cfg, lambda who, text: said.append(text), lambda: False)
    u.said = said
    return u


@pytest.mark.parametrize("there, here, newer", [
    ("2.0.3", "2.0.2", True), ("2.0.10", "2.0.9", True), ("2.1", "2.0.9", True), ("3.0.0", "2.9.9", True),
    ("2.0.2", "2.0.2", False), ("2.0.1", "2.0.2", False), ("test", "2.0.2", False)])
def test_knows_what_is_newer(there, here, newer):
    assert (U.number(there) > U.number(here)) is newer


@pytest.mark.parametrize("mine", [U.SINGLE, U.SETUP])
def test_gets_a_newer_version_ready(github, monkeypatch, mine):
    github.release("2.0.3")
    u = _updates(monkeypatch, mine)
    u.look()
    version, file = u.ready
    assert version == "2.0.3" and file.name.endswith(mine) and file.read_bytes() == EXE and u.by_hand is None
    assert not u.waited and any("2.0.3" in text for text in u.said)
    before = len(github.asked)
    u.look()                                            # it has one already
    assert len(github.asked) == before
    assert [p.name for p in U.FOLDER.iterdir()] == [file.name]


def test_the_next_time_it_is_there_already(github, monkeypatch):
    """Then it can go in as soon as the app opens."""
    github.release("2.0.3")
    _updates(monkeypatch).look()
    github.asked.clear()
    u = _updates(monkeypatch, runs=False)               # that was looked at before
    u.look()
    assert u.ready[0] == "2.0.3" and u.ready[1].read_bytes() == EXE and u.waited and github.asked == ["/latest"]
    assert u.coming is None                             # or it would ask, for a moment, what it does by itself anyway


def test_what_is_there_is_not_taken_on_trust(github, monkeypatch):
    github.release("2.0.3")
    _updates(monkeypatch).look()
    file = next(U.FOLDER.iterdir())
    file.write_bytes(b"something else")
    u = _updates(monkeypatch)
    u.look()
    assert not u.waited and u.ready == ("2.0.3", file) and file.read_bytes() == EXE


@pytest.mark.parametrize("version", ["2.0.2", "2.0.1", "nonsense", "9" * 5000, "9." * 99 + "9", "\u0669.\u0669.\u0669"],
                         ids=["the same", "older", "nonsense", "a number without end", "numbers without end", "other digits"])
def test_nothing_newer(github, monkeypatch, version):
    github.release(version)
    u = _updates(monkeypatch)
    u.look()
    assert (u.ready, u.by_hand, u.said, github.asked) == (None, None, [], ["/latest"])


@pytest.mark.parametrize("what", [{"body": EXE + b"!"}, {"digest": ""}, {"address": "http://127.0.0.1:9/other/FNTD-Looter-2.exe"}],
                         ids=["another file", "no checksum", "from elsewhere"])
def test_takes_nothing_but_the_file_github_lists(github, monkeypatch, what):
    github.release("2.0.3", **what)
    u = _updates(monkeypatch)
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3"
    assert not list(U.FOLDER.glob("*")) if U.FOLDER.exists() else True


def test_a_version_that_does_not_run_here_stays_out(github, monkeypatch):
    github.release("2.0.3")
    u = _updates(monkeypatch, runs=False)
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and not list(U.FOLDER.iterdir())
    assert u.cfg["update_tried"] == "2.0.3"             # so it isn't downloaded again every hour


def test_a_download_that_breaks_off_is_tried_again(github, monkeypatch):
    github.release("2.0.3", body=EXE[:99])
    u = _updates(monkeypatch)
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and u.cfg["update_tried"] == ""
    github.release("2.0.3")
    u.look()
    assert u.ready[0] == "2.0.3" and u.by_hand is None


@pytest.mark.parametrize("works", [True, False])
def test_says_so_as_soon_as_it_knows(github, monkeypatch, works):
    """The download can take minutes, and by then you have pressed Start."""
    github.release("2.0.3")
    u, seen, fetch = _updates(monkeypatch), [], U.fetch
    assert u.coming is None

    def slow(address, path):
        seen.append(u.coming)
        return fetch(address, path) if works else 1 / 0
    monkeypatch.setattr(U, "fetch", slow)
    u.look()
    assert seen == ["2.0.3"] and u.coming is None and bool(u.ready) is works and u.by_hand == (None if works else "2.0.3")


def test_never_puts_the_same_version_in_twice(github, monkeypatch):
    """A release with an old exe in it would otherwise be put in over and over again."""
    github.release("2.0.3")
    u = _updates(monkeypatch, update_tried="2.0.3")
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and github.asked == ["/latest"]


def test_a_mac_only_says_that_there_is_one(github, monkeypatch):
    """Without a signature from Apple every new version loses its permissions there."""
    github.release("2.0.3")
    u = _updates(monkeypatch, mine=None)
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and github.asked == ["/latest"]


def test_switched_off_it_does_not_even_ask(github, monkeypatch):
    github.release("2.0.3")
    u = _updates(monkeypatch, updates=False)
    u.look()
    assert github.asked == [] and u.ready is None and u.by_hand is None


def test_without_internet_nothing_happens(monkeypatch):
    monkeypatch.setattr(U, "LATEST", "http://127.0.0.1:9/latest")
    u = _updates(monkeypatch)
    u.look()
    assert (u.ready, u.by_hand) == (None, None)
    assert len(u.said) == 1 and u.said[0].startswith("couldn't look for a newer version: ")


@pytest.mark.parametrize("answer", [b"", b"nonsense\r\n\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{",
                                    b"HTTP/1.1 200 OK\r\n\r\n<html>Sign in to use this wifi</html>",
                                    b"HTTP/1.1 200 OK\r\n\r\n[]", b'HTTP/1.1 200 OK\r\n\r\n{"tag_name": null}'])
def test_an_answer_it_cannot_use(monkeypatch, answer):
    """It looks again in an hour, so nothing in there may end that."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        def give():
            line = server.accept()[0]
            line.recv(4096), line.sendall(answer), line.close()
        threading.Thread(target=give, daemon=True).start()
        monkeypatch.setattr(U, "LATEST", f"http://127.0.0.1:{server.getsockname()[1]}/latest")
        u = _updates(monkeypatch)
        u.look()
    assert (u.ready, u.by_hand, len(u.said)) == (None, None, 1)


def test_an_answer_without_end(github, monkeypatch):
    github.release("2.0.3")
    github.files["/latest"] += b" " * 5_000_000
    u = _updates(monkeypatch)
    u.look()
    assert (u.ready, u.by_hand, github.asked) == (None, None, ["/latest"]) and "too big" in u.said[0]


def test_a_file_without_end(github, monkeypatch):
    """It would fill the disk."""
    github.release("2.0.3")
    monkeypatch.setattr(U, "MOST", len(EXE) - 1)
    u = _updates(monkeypatch)
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and not list(U.FOLDER.iterdir())
    monkeypatch.setattr(U, "MOST", len(EXE))
    u.look()
    assert u.ready[0] == "2.0.3"


def test_a_virus_scanner_that_takes_the_download_away(github, monkeypatch):
    """It would do that again every time, with a warning each time. So once is enough."""
    github.release("2.0.3")
    u, real = _updates(monkeypatch), U.fetch

    def taken(address, path):
        real(address, path)
        path.unlink()
    monkeypatch.setattr(U, "fetch", taken)
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and u.cfg["update_tried"] == "2.0.3"


@pytest.mark.parametrize("holds, goes_in", [(4, True), (999, False)], ids=["for a few seconds", "for good"])
@pytest.mark.parametrize("mine", [U.SINGLE, U.SETUP])
def test_a_virus_scanner_that_holds_the_download(github, monkeypatch, mine, holds, goes_in):
    """Windows' own one looks at a new program before anybody else may open it. A tester stayed on 2.1 because of that."""
    github.release("2.0.3")
    u, real, slept = _updates(monkeypatch, mine), U.same, []
    monkeypatch.setattr(U.time, "sleep", slept.append)

    def held(path, checksum):
        if len(slept) < holds:
            raise PermissionError(13, "The file is in use", str(path), 32)
        return real(path, checksum)
    monkeypatch.setattr(U, "same", held)
    u.look()
    blocked = [text for text in u.said if "blocked" in text]
    assert (u.ready is not None) is goes_in and (u.cfg["update_tried"] == "") is goes_in and sum(slept) <= 30
    number = "(32)" if sys.platform == "win32" else "(13)"                  # only Windows has numbers of its own for that
    assert blocked == [] if goes_in else len(blocked) == 1 and f"in use {number}" in blocked[0] and str(U.FOLDER) not in blocked[0]


def test_a_virus_scanner_that_takes_it_away_later(github, monkeypatch):
    github.release("2.0.3")
    u = _updates(monkeypatch)
    u.look()
    assert u.cfg["update_got"] == "2.0.3"
    u.ready[1].unlink(), github.asked.clear()
    u = _updates(monkeypatch, update_got="2.0.3")
    u.look()
    assert u.ready is None and u.by_hand == "2.0.3" and github.asked == ["/latest"]


def test_trusts_what_the_browser_trusts(monkeypatch):
    """Python is stricter with certificates than browsers are. Some virus scanners and schools put one of their own in between
    that a browser takes and Python doesn't, and then nobody there would ever get a newer version."""
    asked = []
    monkeypatch.setattr(U.urllib.request, "urlopen", lambda ask, **how: asked.append(how["context"]))
    U._open("https://github.example/")
    context = asked[0]
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname and context.get_ca_certs()
    assert not context.verify_flags & ssl.VERIFY_X509_STRICT


def test_looks_every_few_hours_but_not_while_it_plays(monkeypatch):
    """A download slows the game down."""
    did, plays = [], iter([True, True, False])
    u = U.Updates({}, None, lambda: next(plays))
    monkeypatch.setattr(U, "clean_up", lambda: did.append("clean up"))
    monkeypatch.setattr(u, "look", lambda: did.append("look"))

    def sleep(seconds):
        did.append(seconds)
        if did.count(U.EVERY_S) == 2:
            raise KeyboardInterrupt
    monkeypatch.setattr(U.time, "sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        u.run()
    assert did == ["clean up", "look", U.EVERY_S, 2, 2, "look", U.EVERY_S]          # you have just stopped it: tell you now


# ---------------------------------------------------------------- taking the old one's place

def test_takes_the_old_ones_place(tmp_path):
    here, new = tmp_path / "FNTD-Looter-2 (1).exe", tmp_path / "new.exe"
    here.write_bytes(b"old"), new.write_bytes(b"new")
    here.with_suffix(U.OLD).write_bytes(b"even older")
    old = U.swap(new, here)
    assert here.read_bytes() == b"new" and old.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([here.name, old.name, new.name])


def test_the_new_one_is_on_the_disk_before_the_old_one_goes(monkeypatch, tmp_path):
    """A PC can lose its power any moment, and Windows writes a copy to the disk seconds later."""
    here, new, real, was = tmp_path / "FNTD-Looter-2.exe", tmp_path / "new.exe", os.fsync, []
    here.write_bytes(b"old"), new.write_bytes(b"new")
    monkeypatch.setattr(U.os, "fsync", lambda file: was.append((here.read_bytes(), here.with_suffix(U.NEW).read_bytes())) or real(file))
    U.swap(new, here)
    assert was == [(b"old", b"new")] and here.read_bytes() == b"new"


def test_a_disk_that_can_not_do_that_gets_the_update_all_the_same(monkeypatch, tmp_path):
    """Some network drives refuse it. And the copy is flushed through the file it was written with: opened once more for that, a virus
    scanner that holds it could keep the update out for good."""
    here, new, real, opened = tmp_path / "FNTD-Looter-2.exe", tmp_path / "new.exe", open, []

    def refuses(file):
        raise OSError("not here")
    monkeypatch.setattr("builtins.open", lambda file, *how, **more: opened.append(os.path.basename(str(file))) or real(file, *how, **more))
    monkeypatch.setattr(U.os, "fsync", refuses)
    here.write_bytes(b"old"), new.write_bytes(b"new")
    U.swap(new, here)
    assert here.read_bytes() == b"new" and opened.count(here.with_suffix(U.NEW).name) == 1


def test_the_old_one_is_back_when_that_fails(tmp_path):
    here = tmp_path / "FNTD-Looter-2.exe"
    here.write_bytes(b"old")
    with pytest.raises(OSError):
        U.swap(tmp_path / "missing.exe", here)
    assert here.read_bytes() == b"old" and [p.name for p in tmp_path.iterdir()] == [here.name]


@pytest.fixture
def frozen(monkeypatch, tmp_path):
    """As if it ran as an exe in a folder of its own. started: what gets started. comes: whether that says that it is there.
    ends: its exit code, when it doesn't go on."""
    run = SimpleNamespace(started=[], comes=True, ends=None, stopped=[], here=tmp_path / "FNTD Looter 2.exe")

    def start(*command):
        run.started.append([str(c) for c in command])
        if run.comes:
            U.say_here()
        return SimpleNamespace(poll=lambda: run.ends)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(run.here))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "somewhere" / "_MEI1234"), raising=False)
    monkeypatch.setattr(U, "__version__", "2.0.2")
    monkeypatch.setattr(U, "FOLDER", tmp_path / "update")
    monkeypatch.setattr(U, "_start", start)
    monkeypatch.setattr(U, "_stop", run.stopped.append)
    run.here.write_bytes(b"old"), U.FOLDER.mkdir()
    return run


def test_which_file_this_copy_is_updated_with(frozen, monkeypatch, tmp_path):
    assert U.mine() == U.SINGLE
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal-2.0.2"))
    assert U.mine() is None                             # a copied folder: the installer would put it somewhere else
    (tmp_path / "unins000.exe").touch()
    assert U.mine() == U.SETUP
    monkeypatch.setattr(sys, "platform", "darwin")
    assert U.mine() is None
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delattr(sys, "frozen")
    assert U.mine() is None                             # from the source


@pytest.mark.parametrize("says, blocked", [(None, False), (OSError(22, "Invalid argument"), True), (PermissionError(13, "Permission denied"), False)])
def test_knows_when_a_virus_scanner_blocks_it(frozen, monkeypatch, says, blocked):
    """When Microsoft Defender calls a file a virus nobody can open it any more, and to Python that is an invalid argument."""
    def opens(path, how):
        assert path == str(frozen.here) and how == "rb"
        if says:
            raise says
        return open(path, how)
    monkeypatch.setattr(U, "open", opens, raising=False)
    assert U.blocked() == blocked
    monkeypatch.delattr(sys, "frozen")
    assert not U.blocked()                              # from the source there is no file like that


def _new(name):
    file = U.FOLDER / f"2.0.3 {name}"
    file.write_bytes(b"new")
    return file


def test_the_single_exe_is_replaced_and_started(frozen, monkeypatch, tmp_path):
    U.put_in(_new(U.SINGLE))
    assert frozen.here.read_bytes() == b"new" and frozen.started == [[str(frozen.here), "--updated"]] and not frozen.stopped
    monkeypatch.setattr(U, "__version__", "2.0.3")      # that is what runs now
    U.clean_up()
    assert [p.name for p in tmp_path.iterdir()] == [frozen.here.name]


@pytest.mark.parametrize("how", ["it can't be started", "it breaks", "it never says that it is there"])
def test_the_old_one_is_back_when_the_new_one_does_not_come(frozen, monkeypatch, tmp_path, how):
    """Nothing has happened then: this one is still open, and it is the one that opens the next time."""
    frozen.comes, frozen.ends = False, 1 if how == "it breaks" else None
    monkeypatch.setattr(U, "RUNS_S", 0.3)
    if how == "it can't be started":
        def blocked(*command):
            raise OSError("the virus scanner took it")
        monkeypatch.setattr(U, "_start", blocked)
    with pytest.raises(OSError):
        U.put_in(_new(U.SINGLE))
    assert frozen.here.read_bytes() == b"old" and not list(tmp_path.glob("*before*"))
    assert len(frozen.stopped) == (0 if how == "it can't be started" else 1)


def test_the_old_one_is_back_even_if_the_new_one_takes_a_moment_to_end(frozen, monkeypatch):
    frozen.comes, frozen.ends, tries, real = False, 1, [], Path.replace

    def busy(path, to):
        tries.append(path)
        if len(tries) < 4:
            raise PermissionError("in use")
        return real(path, to)
    monkeypatch.setattr(Path, "replace", busy)
    with pytest.raises(OSError):
        U.put_in(_new(U.SINGLE))
    assert frozen.here.read_bytes() == b"old" and len(tries) == 4


def test_an_installed_one_gets_the_installer(frozen, tmp_path):
    U.put_in(_new(U.SETUP))
    (command,) = frozen.started
    assert command[0].endswith(U.SETUP) and {"/SILENT", "/CURRENTUSER", "/update=1", f"/here={U.FOLDER / U.HERE}"} <= set(command)
    assert f"/DIR={tmp_path}" in command                # this copy, wherever it is, and not the one it finds in the registry
    assert frozen.here.read_bytes() == b"old"           # that is the installer's work


def test_an_installer_that_does_not_come(frozen):
    frozen.comes, frozen.ends = False, 2
    with pytest.raises(OSError):
        U.put_in(_new(U.SETUP))
    assert frozen.here.read_bytes() == b"old"


def test_looks_at_it_once_more_before_it_goes_in(github, monkeypatch):
    """It can have been there for hours, where other programs get at it."""
    github.release("2.0.3")
    u, put = _updates(monkeypatch), []
    monkeypatch.setattr(U, "put_in", put.append)
    u.look()
    file, content = u.ready[1], u.ready[1].read_bytes()
    file.write_bytes(b"something else")
    u._go()
    assert put == [] and u.ready is None and u.by_hand == "2.0.3" and not u.there
    file.write_bytes(content)
    u.ready = "2.0.3", file
    u._go()
    assert put == [file] and u.there


def test_whatever_goes_wrong_there_is_the_download(monkeypatch):
    u = _updates(monkeypatch)
    u.ready, u.going = ("2.0.3", Path("2.0.3 new.exe")), True

    def broken(file):
        raise RuntimeError("nobody thought of this")
    monkeypatch.setattr(U, "same", lambda path, checksum: True)
    monkeypatch.setattr(U, "put_in", broken)
    u._go()
    assert u.ready is None and u.by_hand == "2.0.3" and not u.going


@pytest.mark.parametrize("comes", [True, False])
def test_the_window_goes_on_while_it_goes_in(frozen, monkeypatch, comes):
    frozen.comes, frozen.ends = comes, None if comes else 1
    u = _updates(monkeypatch)
    u.ready, u.checksum = ("2.0.3", _new(U.SINGLE)), "sha256:" + hashlib.sha256(b"new").hexdigest()
    u.go()
    until = time.monotonic() + 10
    while u.going and not u.there and time.monotonic() < until:
        time.sleep(0.02)
    if comes:
        assert u.there and u.by_hand is None            # now the window has to close
    else:
        assert not u.there and u.ready is None and u.by_hand == "2.0.3" and "could not go in" in u.said[-1]


def test_notes_that_it_tries_before_it_goes_in(frozen, monkeypatch):
    """When the installer has to give up, the one before opens again. It mustn't try the same version then."""
    u, noted = _updates(monkeypatch, update_tried="2.0.3"), []
    u.ready, u.checksum = ("2.0.3", _new(U.SETUP)), "sha256:" + hashlib.sha256(b"new").hexdigest()
    monkeypatch.setattr(U, "put_in", lambda file: noted.append(json.loads(U.config.FILE.read_text())["update_tried"]))
    u._go()
    assert noted == ["2.0.3"] and u.there


def test_stays_out_where_that_cannot_be_noted(frozen, monkeypatch):
    """With a full disk, or settings that can't be written, it would go in again and again."""
    u, tried = _updates(monkeypatch, update_tried="2.0.3"), []
    u.ready, u.checksum = ("2.0.3", _new(U.SETUP)), "sha256:" + hashlib.sha256(b"new").hexdigest()

    def full(cfg):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(U.config, "save", full), monkeypatch.setattr(U, "put_in", tried.append)
    u._go()
    assert not tried and not u.there and not u.going and u.by_hand == "2.0.3" and "No space left" in u.said[-1]


def test_cleaning_up_only_takes_what_it_left_there_itself(frozen, tmp_path):
    """Settings next to the exe put the download there too, and that may be somebody's desktop."""
    others = [U.FOLDER / "homework.txt", U.FOLDER / U.SINGLE, U.FOLDER / f"my {U.SINGLE}", tmp_path / "FNTD Looter 2.old",
              U.FOLDER / f"2.0.3 {U.SINGLE}"]           # the last one still has to go in
    left = [U.FOLDER / U.PART, U.FOLDER / U.HERE, U.FOLDER / f"2.0.1 {U.SINGLE}", U.FOLDER / f"2.0.2 {U.SETUP}",
            (tmp_path / "FNTD Looter 2.exe").with_suffix(U.OLD)]
    for path in others + left:
        path.write_bytes(b"x")
    U.clean_up()
    assert all(p.exists() for p in others) and not any(p.exists() for p in left)


def test_cleaning_up_waits_for_the_version_before(frozen, monkeypatch, tmp_path):
    """That one is still closing when the new one opens. Windows doesn't delete it until then."""
    old, slept = (tmp_path / "FNTD Looter 2.exe").with_suffix(U.OLD), []
    old.write_bytes(b"old")
    unlink = Path.unlink

    def busy(path, **how):
        if path == old and len(slept) < 3:
            raise PermissionError("in use")
        unlink(path, **how)
    monkeypatch.setattr(Path, "unlink", busy)
    monkeypatch.setattr(U.time, "sleep", slept.append)
    U.clean_up()
    assert not old.exists() and len(slept) == 3
    old.write_bytes(b"old")
    monkeypatch.setattr(Path, "unlink", lambda path, **how: busy(old))
    slept.clear()
    monkeypatch.setattr(U.time, "sleep", lambda s: slept.append(s) if len(slept) < 2 else pytest.fail("never gives up"))
    U.clean_up(tries=2)


@pytest.mark.skipif(sys.platform != "win32", reason="on a Mac nothing is put in")
@pytest.mark.parametrize("does, good", [("exit /b 0", True), ("exit /b 1", False), ("ping -n 30 127.0.0.1 >nul", False)],
                         ids=["runs", "breaks", "hangs"])
def test_whether_it_runs_here(tmp_path, monkeypatch, does, good):
    monkeypatch.setattr(U, "RUNS_S", 2)
    exe = tmp_path / "new.cmd"
    exe.write_text(f'@if not "%1"=="--check" exit /b 5\n@{does}\n')
    began = time.monotonic()
    assert U.runs(exe) is good and time.monotonic() - began < 8


@pytest.mark.skipif(sys.platform != "win32", reason="on a Mac nothing is put in")
def test_ends_a_program_with_what_belongs_to_windows(monkeypatch):
    """By its name alone, Windows would first take one that lies next to this exe. That can be somebody's downloads."""
    ran = []
    monkeypatch.setattr(U.subprocess, "run", lambda command, **how: ran.append(Path(command[0])))
    U._stop(SimpleNamespace(pid=1))
    assert ran[0].is_absolute() and ran[0].exists() and ran[0].stem == "taskkill"


def test_a_new_start_forgets_that_it_came_from_this_one(monkeypatch):
    """A program made with PyInstaller tells its children about itself. The new version must not listen to that."""
    got = {}
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "old")
    monkeypatch.setattr(U.subprocess, "Popen", lambda command, **how: got.update(how, command=command))
    U._start(Path("new.exe"), "--updated")
    assert got["command"] == ["new.exe", "--updated"] and got["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert not [k for k in got["env"] if k.startswith("_PYI")]
