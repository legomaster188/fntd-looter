"""settings.json: which hotbar slots to use, upgrades, speed, the clicks you picked your last night with, the spots you
marked per map, and what differs between accounts."""
import copy
import json
import os
import sys
from pathlib import Path


def home():
    """The folder for the settings: next to the source. The built app has them in your own app folder, unless there is a
    settings.json next to the exe."""
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent.parent
    beside = Path(sys.executable).parent
    if (beside / "settings.json").exists():
        return beside
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FNTD Looter 2"
    return Path(os.environ["LOCALAPPDATA"]) / "FNTD Looter 2"


HOME = home()
FILE = HOME / "settings.json"
DEFAULTS = {"slots": ["1", "2", "3", "4", "5"], "upgrade": True, "speed": True,
            "endless_end": 150,              # the Endless wave to sell everything at and start over, 0 for never
            "several": True,                 # keep Roblox's one-window lock open
            "all_windows": False,            # windows opened later play too
            "updates": True,                 # look for a newer version, and put it in where that can be done
            "reports": None,                 # tell the maker of this what goes wrong. None: nobody was asked yet
            "copy": "",                      # a random number, so that reports from this copy can be told from others
            "update_got": "",                # the version that was downloaded last
            "update_tried": "",              # the version that was put in last. If another one runs, that went wrong
            "vote_steps": [], "maps": [],
            "accounts": {}}                  # name -> {"plays", "own": has its own settings, and those}
PER_ACCOUNT = ("slots", "upgrade", "speed", "endless_end", "vote_steps")     # what those can be


def load():
    cfg = copy.deepcopy(DEFAULTS)
    if FILE.exists():
        try:
            cfg.update(json.loads(FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            pass
    return cfg


def save(cfg):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
