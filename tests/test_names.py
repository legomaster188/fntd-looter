"""Whose window is it: the account's name out of the log file Roblox writes for each window. The logs here are made up."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import accounts  # noqa: E402
from looter.accounts import Names  # noqa: E402

JOIN = ('2026-12-22T22:12:40.100Z,21.1,1e50,6,Info [FLog::UgcExperienceController] doTeleport: joinScriptUrl https://'
        'assetgame.roblox.com/Game/Join.ashx?ticketVersion=2&ticket={"UserId"%3a123456%2c"UserName"%3a"NAME"%2c'
        '"DisplayName"%3a"Somebody Else"%2c"CharacterFetchUrl"%3a"x"}&signature=secret\n')


def names(path):
    return Names(lambda win: path)


def test_reads_the_name_of_the_account(tmp_path):
    log = tmp_path / "a.log"
    log.write_text("2026-12-22T22:12:19.142Z,0.1,1e50,6 [FLog::RobloxStarter] Starting\n" + JOIN.replace("NAME", "Kiki_77"))
    assert names(log).of(SimpleNamespace(hwnd=1)) == "Kiki_77"


def test_also_when_the_quotes_are_written_as_codes(tmp_path):
    log = tmp_path / "a.log"
    log.write_text(JOIN.replace("NAME", "Kiki_77").replace('"', "%22"))
    assert names(log).of(SimpleNamespace(hwnd=1)) == "Kiki_77"


def test_a_name_that_comes_later_or_changes(tmp_path, monkeypatch):
    log, win, clock = tmp_path / "a.log", SimpleNamespace(hwnd=1), [100.0]
    monkeypatch.setattr(accounts.time, "monotonic", lambda: clock[0])
    log.write_text("nothing yet\n")
    n = names(log)
    assert n.of(win) == ""
    line = JOIN.replace("NAME", "Kiki_77")
    for part in (line[:230], line[230:]):                          # Roblox may be in the middle of writing the line
        with open(log, "a") as f:
            f.write(part)
        found = n.of(win)
    assert found == "Kiki_77" and n.of(win) == "Kiki_77"
    with open(log, "a") as f:                                      # signed out, and in again as somebody else
        f.write("x" * 5000 + JOIN.replace("NAME", "Momo88"))
    assert n.of(win) == "Kiki_77"                                  # it doesn't read the file at every look
    clock[0] += 6
    assert n.of(win) == "Momo88"


LOBBIES = "2026-12-22T22:12:21.300Z,2.1,1e50,6 [FLog::GameJoinLoadTime] Report game_join_loadtime: placeid:1, clienttime:1.5, userid:NUMBER, \n"


def test_remembers_the_name_that_goes_with_a_number(tmp_path):
    """In the lobby Roblox writes only the number of the account. Its name comes with the first match."""
    log, win, ids, kept = tmp_path / "a.log", SimpleNamespace(hwnd=1), {}, []
    log.write_text(LOBBIES.replace("NUMBER", "123456"))
    n = Names(lambda win: log, ids, lambda: kept.append(dict(ids)))
    assert n.of(win) == "" and not ids and not kept
    with open(log, "a") as f:
        f.write(JOIN.replace("NAME", "Kiki_77") + LOBBIES.replace("NUMBER", "123456"))
    assert n.of(win) == "Kiki_77" and ids == {"123456": "Kiki_77"} and kept == [ids]
    log.write_text(LOBBIES.replace("NUMBER", "123456"))            # the next day, in the lobby
    again = Names(lambda win: log, ids, lambda: kept.append(dict(ids)))
    assert again.of(win) == "Kiki_77" and len(kept) == 1


def test_somebody_else_in_the_same_window_has_another_number(tmp_path, monkeypatch):
    log, win, clock = tmp_path / "a.log", SimpleNamespace(hwnd=1), [100.0]
    monkeypatch.setattr(accounts.time, "monotonic", lambda: clock[0])
    log.write_text(LOBBIES.replace("NUMBER", "123456") + JOIN.replace("NAME", "Kiki_77") + LOBBIES.replace("NUMBER", "123456"))
    n = Names(lambda win: log, {"77": "Momo88"})
    assert n.of(win) == "Kiki_77"
    with open(log, "a") as f:
        f.write("x" * 5000 + LOBBIES.replace("NUMBER", "77")[:-3])         # half written: it could be 771
    clock[0] += 6
    assert n.of(win) == "Kiki_77"
    with open(log, "a") as f:
        f.write(", \n")
    clock[0] += 6
    assert n.of(win) == "Momo88" and n.ids == {"77": "Momo88", "123456": "Kiki_77"}
    log.write_text(LOBBIES.replace("NUMBER", "77") + JOIN.replace("NAME", "Mira_1").replace("123456", "77"))      # it has another name by now
    n.forget(1)
    assert n.of(win) == "Mira_1" and n.ids["77"] == "Mira_1"


LOBBY, MATCH = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa", "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"       # made up, like the rest


def joined(name, server):
    """The same line with what a real one says next: the server that the account joins."""
    return JOIN.replace("NAME", name).replace('"x"}', '"x"%2c"GameId"%3a"' + server + '"%2c"PlaceId"%3a1%2c"UniverseId"%3a2}')


def test_reads_which_server_the_window_is_on(tmp_path, monkeypatch):
    """Every match is on a server of its own, so it looks again every few seconds."""
    log, win, clock = tmp_path / "a.log", SimpleNamespace(hwnd=1), [100.0]
    monkeypatch.setattr(accounts.time, "monotonic", lambda: clock[0])
    log.write_text(JOIN.replace("NAME", "Kiki_77"))                # a line that doesn't say it
    n = names(log)
    assert n.server(win) == "" and n.of(win) == "Kiki_77"
    for server, quote in ((LOBBY, '"'), (MATCH, "%22")):
        with open(log, "a") as f:
            f.write("x" * 5000 + joined("Kiki_77", server).replace('"', quote))
        clock[0] += 6
        assert n.server(win) == server and n.of(win) == "Kiki_77"
    assert Names(lambda win: None).server(win) == ""


def test_no_log_no_name(tmp_path):
    n = Names(lambda win: None)
    assert n.of(SimpleNamespace(hwnd=1)) == ""
    assert names(tmp_path / "gone.log").of(SimpleNamespace(hwnd=1)) == ""


def test_a_window_number_used_again_is_a_new_window(tmp_path):
    a, b, win = tmp_path / "a.log", tmp_path / "b.log", SimpleNamespace(hwnd=1)
    a.write_text(JOIN.replace("NAME", "Kiki_77")), b.write_text(JOIN.replace("NAME", "Momo88"))
    logs = [a, b]
    n = Names(lambda win: logs[0])
    assert n.of(win) == "Kiki_77"
    logs.pop(0)
    n.forget(1)
    assert n.of(win) == "Momo88"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_finds_the_log_of_a_window_by_the_thread_that_made_it(tmp_path, monkeypatch):
    import os
    from looter import windows as w
    monkeypatch.setattr(w, "LOGS", tmp_path)
    mine, other = w.k32.GetCurrentThreadId(), "00ab"
    line = "[FLog::Output] All use of Roblox services must comply\n2026-12-22T22:12:19.142Z,0.2,{},6,Warning [FLog::X] hi\n"
    for i, (name, thread) in enumerate((("old", f"{mine:04x}"), ("mine", f"{mine:04x}"), ("other", other), ("empty", None))):
        path = tmp_path / f"0.7.1_20261222T22361{i}Z_Player_{name}_last.log"
        path.write_text(line.format(thread) if thread else "")
        os.utime(path, (1000 + i, 1000 + i))
    hwnd = w.u32.CreateWindowExW(0, "STATIC", "", 0, 0, 0, 0, 0, w.wt.HWND(-3), 0, 0, 0)    # a window nobody sees
    assert hwnd
    try:
        assert "_mine_" in w.log_of(w.Window(hwnd, 0, "")).name                          # the newest of the two
    finally:
        w.u32.DestroyWindow(hwnd)
    monkeypatch.setattr(w, "LOGS", tmp_path / "nowhere")
    assert w.log_of(w.Window(hwnd, 0, "")) is None
