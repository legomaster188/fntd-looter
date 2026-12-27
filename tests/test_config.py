"""Where the settings are kept, and that nothing gets lost on the way."""
import builtins
import errno
import io
import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import config  # noqa: E402


@pytest.fixture
def built(monkeypatch, tmp_path):
    """As if it ran as the built app, from a downloads folder."""
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(folder / "FNTD-Looter-2.exe"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "me")
    return folder


def test_run_from_source_they_are_next_to_it():
    assert config.home() == ROOT


@pytest.mark.parametrize("system,where", [("win32", "Local/FNTD Looter 2"),
                                          ("darwin", "me/Library/Application Support/FNTD Looter 2")])
def test_the_built_app_keeps_them_in_your_own_app_folder(built, monkeypatch, tmp_path, system, where):
    monkeypatch.setattr(sys, "platform", system)
    assert config.home() == tmp_path / where


def test_a_settings_file_next_to_the_exe_is_used(built):
    (built / "settings.json").write_text("{}")
    assert config.home() == built


def test_saves_into_a_folder_that_is_not_there_yet(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "new" / "settings.json")
    cfg = config.load()
    cfg["endless_end"] = 90
    config.save(cfg)
    assert config.load()["endless_end"] == 90


def test_settings_from_an_older_version_get_what_they_lack(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.FILE.write_text(json.dumps({"slots": ["2"]}))
    cfg = config.load()
    assert cfg["slots"] == ["2"] and cfg["accounts"] == {} and cfg["endless_end"] == 150


@pytest.mark.parametrize("slots", [["2"], 5], ids=["as it was saved", "with one of them damaged"])
def test_an_account_with_its_own_settings_gets_what_an_older_version_did_not_have(monkeypatch, tmp_path, slots):
    """Its page has a switch for each of them, and nothing of that page came up while one was missing."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    own = {"own": True, "plays": True, "slots": slots, "endless_slots": ["1"], "upgrade": True, "speed": False, "endless_end": 90, "night": None,
           "vote_steps": [], "steps_before": [], "endless_steps": []}                             # as 2.1.1 has written it
    config.FILE.write_text(json.dumps({"place": "end", "slots": ["3"], "accounts": {"Kiki_77": own, "Momo88": {"plays": True, "own": False}}}))
    cfg = config.load()
    kiki, momo = cfg["accounts"].values()
    assert all(name in kiki for name in config.PER_ACCOUNT) and (kiki["speed"], kiki["endless_end"], kiki["place"]) == (False, 90, "end")
    assert kiki["slots"] == (["3"] if slots == 5 else slots) and kiki["slots"] is not cfg["slots"]
    assert momo == {"plays": True, "own": False}, "that one goes by what is set for everybody"


@pytest.mark.parametrize("everybody, own, places", [(False, True, ("middle", "")), (True, False, ("", "middle")), (False, None, ("middle", "middle")), (None, None, ("", ""))])
def test_the_place_for_units_follows_from_the_switch_that_was_there_before(monkeypatch, tmp_path, everybody, own, places):
    """Until 2.2 there was only "Faster nights", also for one account."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    switch = lambda on: {} if on is None else {"faster": on}
    config.FILE.write_text(json.dumps({**switch(everybody), "accounts": {"Kiki_77": {"plays": True, "own": True, **switch(own)}}}))
    cfg = config.load()
    assert (cfg["place"], cfg["accounts"]["Kiki_77"]["place"]) == places and "faster" not in cfg and "faster" not in cfg["accounts"]["Kiki_77"]


@pytest.mark.parametrize("kept, have", [({"123": "Kiki_77"}, {"123": "Kiki_77"}), ({"123": 5}, {}), (["Kiki_77"], {})])
def test_names_that_go_with_a_number_and_what_is_left_of_a_damaged_file(monkeypatch, tmp_path, kept, have):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.FILE.write_text(json.dumps({"ids": kept, "speed": False}))
    cfg = config.load()
    assert cfg["ids"] == have and not cfg["speed"]


def test_endless_starts_with_the_slots_you_had_for_everything(monkeypatch, tmp_path):
    """Before 2.0.4 there was one choice for both: after the update nothing plays differently."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.FILE.write_text(json.dumps({"slots": ["2"], "accounts": {"Kiki_77": {"own": True, "slots": ["1", "6"]}, "Momo88": {}}}))
    cfg = config.load()
    assert cfg["endless_slots"] == ["2"] and cfg["accounts"]["Kiki_77"]["endless_slots"] == ["1", "6"]
    assert "endless_slots" not in cfg["accounts"]["Momo88"] and cfg["accounts"]["Kiki_77"]["steps_before"] == []
    cfg["endless_slots"] = ["5"]
    config.save(cfg)
    assert config.load()["endless_slots"] == ["5"] and config.load()["slots"] == ["2"]


def test_the_defaults_stay_as_they_are(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "none.json")
    config.load()["vote_steps"].append([0.5, 0.5])
    assert config.load()["vote_steps"] == []


def test_a_broken_file_does_not_stop_it(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    for broken in ("{half", "[]", "null", "[1]", '{"accounts": 5}', '{"slots": 7}'):
        config.FILE.write_text(broken)
        assert config.load() == config.DEFAULTS


@pytest.mark.parametrize("name, value", [("slots", 7), ("slots", None), ("slots", [1, 2]), ("vote_steps", None), ("endless_end", "150"),
                                         ("endless_end", None), ("night", {"game": 1}), ("night", "Easy"), ("maps", {}), ("speed", None),
                                         ("voted", 5),
                                         ("voted", [True, 1, 1, "Easy", None])])
def test_one_damaged_setting_costs_no_other(monkeypatch, tmp_path, name, value):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    fine = {"upgrade": False, "copy": "ab12"}
    config.FILE.write_text(json.dumps({**fine, name: value, "accounts": {"Kiki_77": {"plays": True, "own": True, name: value}, "Momo88": 5}}))
    usual = {**config.DEFAULTS, **fine}                        # and an account with its own settings gets that instead
    own = {"plays": True, "own": True, **{one: usual[one] for one in config.PER_ACCOUNT}}
    assert config.load() == {**usual, "accounts": {"Kiki_77": own}}


def test_every_setting_there_can_be_is_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    for night in None, False, config.FIRST:
        own = {**{one: config.DEFAULTS[one] for one in config.PER_ACCOUNT}, "plays": False, "own": True, "slots": ["1"], "endless_slots": [],
               "night": night, "elevator": True, "picked": {"vote_steps": [[0.1, 0.2, 1.5]], "steps_before": []}}
        cfg = {**config.DEFAULTS, "endless_end": 0, "reports": True, "night": night, "accounts": {"Kiki_77": own}, "from later": 1}
        config.save(cfg)
        assert config.load() == cfg


def test_settings_with_a_mark_in_front(monkeypatch, tmp_path):
    """Windows' own editor and PowerShell can put one there. All of them were gone then."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.FILE.write_text(json.dumps({"slots": ["2"], "endless_slots": ["3"]}), encoding="utf-8-sig")
    assert config.load()["slots"] == ["2"] and config.load()["endless_slots"] == ["3"]


def test_waits_for_a_file_that_somebody_holds(monkeypatch, tmp_path):
    """It opened with the settings of somebody new, and saved them over yours."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.save({**config.DEFAULTS, "slots": ["2"]})
    tries, real = [], type(config.FILE).read_text

    def held(self, *how, **more):
        tries.append(1)
        if len(tries) < 4:
            raise PermissionError(13, "The process cannot access the file")
        return real(self, *how, **more)
    monkeypatch.setattr(type(config.FILE), "read_text", held)
    assert config.load()["slots"] == ["2"]


def test_a_full_disk_costs_no_settings(monkeypatch, tmp_path):
    """There a file can still be made, or emptied, but nothing fits into it."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.save({**config.DEFAULTS, "slots": ["2"]})

    def full(path, mode="r", *how, real=io.open, **more):
        file = real(path, mode, *how, **more)
        if "w" in mode:
            file.close()
            raise OSError(errno.ENOSPC, "No space left on device")
        return file
    with monkeypatch.context() as disk:
        disk.setattr(io, "open", full), disk.setattr(builtins, "open", full)
        with pytest.raises(OSError):
            config.save({**config.DEFAULTS, "slots": ["3"]})
    assert config.load()["slots"] == ["2"] and [p.name for p in tmp_path.iterdir()] == ["settings.json"]


def test_saves_as_soon_as_another_program_lets_it(monkeypatch, tmp_path):
    """A virus scanner looks at the file for a moment, and meanwhile Windows doesn't let anybody replace it."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    config.save(config.DEFAULTS)
    looks = open(config.FILE, "rb")
    threading.Timer(0.3, looks.close).start()
    config.save({**config.DEFAULTS, "slots": ["2"]})
    assert config.load()["slots"] == ["2"]


def test_what_you_changed_last_stays(monkeypatch, tmp_path):
    """The part that plays begins to save, you change something, and that is saved first."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    cfg, begun, real = {"endless_end": 150}, threading.Event(), json.dumps

    def slow(what, **how):
        text = real(what, **how)
        if threading.current_thread() is first:
            begun.set(), time.sleep(0.2)
        return text
    monkeypatch.setattr(json, "dumps", slow)
    first = threading.Thread(target=config.save, args=(cfg,))
    first.start(), begun.wait(5)
    cfg["endless_end"] = 95
    config.save(cfg), first.join()
    assert json.loads(config.FILE.read_text()) == {"endless_end": 95}


def test_two_can_save_at_the_same_time(monkeypatch, tmp_path):
    """The window does it when you click, and the part that plays when it has learned something."""
    monkeypatch.setattr(config, "FILE", tmp_path / "settings.json")
    wrong = []

    def often():
        try:
            for _ in range(20):
                config.save(config.DEFAULTS)
        except OSError as ex:
            wrong.append(ex)
    both = [threading.Thread(target=often) for _ in range(2)]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert not wrong and json.loads(config.FILE.read_text()) == config.DEFAULTS
