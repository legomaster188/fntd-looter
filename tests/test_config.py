"""Where the settings are kept, and that nothing gets lost on the way."""
import json
import sys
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
