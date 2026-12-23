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
DEFAULTS = {"slots": ["1", "2", "3", "4", "5"], "endless_slots": ["1", "2", "3", "4", "5"], "upgrade": True, "speed": True,
            "endless_end": 150,              # the Endless wave to sell everything at and start over, 0 for never
            "several": True,                 # keep Roblox's one-window lock open
            "all_windows": False,            # windows opened later play too
            "updates": True,                 # look for a newer version, and put it in where that can be done
            "reports": None,                 # tell the maker of this what goes wrong. None: nobody was asked yet
            "copy": "",                      # a random number, so that reports from this copy can be told from others
            "update_got": "",                # the version that was downloaded last
            "update_tried": "",              # the version that was put in last. If another one runs, that went wrong
            "night": None,                   # the one to pick: {"game": 1, "night": 1, "level": "Easy"}. None: as you did last
            "vote_steps": [],                # the clicks you picked your last night with
            "steps_before": [],              # those from before that, in case the last ones don't pick one
            "maps": [],
            "accounts": {}}                  # name -> {"plays", "own": has its own settings, and those}
# what they can be
PER_ACCOUNT = ("slots", "endless_slots", "upgrade", "speed", "endless_end", "night", "vote_steps", "steps_before")


def load():
    cfg = copy.deepcopy(DEFAULTS)
    if FILE.exists():
        try:
            kept = json.loads(FILE.read_text(encoding="utf-8"))
            for one in (kept, *kept.get("accounts", {}).values()):
                if "slots" in one:                       # before 2.0.4 there was one choice for nights and Endless
                    one.setdefault("endless_slots", one["slots"][:])
                    one.setdefault("night", None)
                    one.setdefault("steps_before", [])
            cfg.update(kept)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return cfg


def save(cfg):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
