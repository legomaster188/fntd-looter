"""settings.json: which hotbar slots to use, upgrades, speed, the clicks you picked your last night with, the spots you
marked per map, and what differs between accounts."""
import copy
import json
import os
import sys
import threading
import time
from pathlib import Path


def home():
    """The folder for the settings: next to the source. The built app has them in your own app folder, unless there is a
    settings.json next to the exe. On a phone every app has a folder of its own."""
    if hasattr(sys, "getandroidapilevel"):
        return Path(os.environ["HOME"])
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
            "from_screen": False,            # copy the pictures of the game from the screen, for computers where it flashes white
            "updates": True,                 # look for a newer version, and put it in where that can be done
            "reports": None,                 # tell the maker of this what goes wrong. None: nobody was asked yet
            "copy": "",                      # a random number, so that reports from this copy can be told from others
            "update_got": "",                # the version that was downloaded last
            "update_tried": "",              # the version that was put in last. If another one runs, that went wrong
            "night": None,                   # the one to pick, like FIRST. False: as you did last. None: you haven't said yet
            "vote_steps": [],                # the clicks you picked your last night with
            "steps_before": [],              # those from before that, in case the last ones don't pick one
            "endless_steps": [],             # and how you did it on Endless, that has another page for it
            "elevator": False,               # go from the lobby into an elevator
            "lift": "",                      # and which one that is, one of lobby.WAYS. Empty: the one it played in last
            "reconnect": True,               # press Reconnect when the connection was lost
            "place": "",                     # where units stand on a night, one of PLACES. Empty: as hard as it is, and as it went the last time
            "discord": "",                   # what the Discord bot tells you, one of posts.POSTS
            "bot_key": "",                   # and the key for that. A secret: whoever has it can write to you through the bot
            "naughty": False,                # when Christmas Endless asks, vote for naughty and not for nice
            "played": "",                    # what was played last, because each has its own: one of lobby.WAYS
            "maps": [],
            "turn": None,                    # on a phone: how many times as far as it should a swipe turns the camera
            "voted": None,                   # and what the votes said last: whether it is a night of Christmas, game, night, how hard, and when
            "ids": {},                       # the number of an account at Roblox -> its name, so that a window has it before its first match
            "accounts": {}}                  # name -> {"plays", "own": has its own settings, and those, "picked": without its own
#                                              settings, how you picked a night in its window}
PLACES = "start", "middle", "end"        # near to where the enemies come in, where units reach most of their way, or near to where they go out
FIRST = {"game": 1, "night": 1, "level": "Easy"}             # the night that every account can play
# what they can be
PER_ACCOUNT = ("slots", "endless_slots", "upgrade", "speed", "place", "elevator", "lift", "reconnect", "endless_end", "naughty", "night", "vote_steps",
               "steps_before", "endless_steps")


def night_of(cfg):
    """The night that it picks by itself, or None when it goes by how you did it. Until you have done one or the other it is
    the first one, so that all a new player has to do is to press Start."""
    night = cfg.get("night")
    return dict(FIRST) if night is None and not cfg.get("vote_steps") else night or None


def _read():
    """What is in the file. A virus scanner can hold it for a moment, and with the settings it began with it would soon save those
    over yours."""
    for _ in range(30):
        try:
            return FILE.read_text(encoding="utf-8-sig")  # an editor may have put a mark in front of it
        except PermissionError:
            time.sleep(0.1)
    return FILE.read_text(encoding="utf-8-sig")


def _usable(kept, account=False):
    """Those of the settings that can be what they are for. One that was damaged must not cost all of the others."""
    good = {}
    for name, value in kept.items():
        usual = DEFAULTS.get(name)
        fine = usual is None or isinstance(value, type(usual)) and not (isinstance(value, bool) and type(usual) is int)
        if name == "night" and value:
            fine = isinstance(value, dict) and value.keys() >= FIRST.keys()
        if name == "voted" and value:
            fine = isinstance(value, list) and len(value) == 5 and isinstance(value[-1], float)
        if name == "ids":
            fine = fine and all(isinstance(who, str) for who in value.values())
        if name in ("slots", "endless_slots"):
            fine = fine and all(isinstance(key, str) for key in value)
        if fine:
            good[name] = value
    if not account:
        everybody = good.get("accounts", {}).items()
        good["accounts"] = {who: _usable(own, True) for who, own in everybody if isinstance(own, dict)}
    return good


def load():
    cfg = copy.deepcopy(DEFAULTS)
    if FILE.exists():
        try:
            kept = _usable(json.loads(_read()))
            for one in (kept, *kept.get("accounts", {}).values()):
                if "faster" in one:                      # until 2.2 units went nearer to the entrance or they didn't
                    one.setdefault("place", "" if one.pop("faster") else "middle")
                if "slots" in one:                       # before 2.0.4 there was one choice for nights and Endless
                    one.setdefault("endless_slots", one["slots"][:])
                    one.setdefault("night", None)
                    one.setdefault("steps_before", [])
                if "slots" in one:                       # and before 2.0.6 nobody knew the page of Endless
                    one.setdefault("endless_steps", [])
            cfg.update(kept)
            for one in cfg["accounts"].values():
                for name in PER_ACCOUNT if one.get("own") else ():         # and every version has some more of them
                    one.setdefault(name, copy.deepcopy(cfg[name]))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return cfg


saving = threading.Lock()                                    # the window saves, and so does the part that plays


def save(cfg):
    """The new settings take the place of the old ones once they are completely there. Otherwise a full disk, or a PC that goes off
    in the middle, would leave nothing of either."""
    new = FILE.with_suffix(".new")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with saving:                                         # one after the other, and each with what is set by then
        try:
            with open(new, "w", encoding="utf-8") as file:
                file.write(json.dumps(cfg, indent=1)), file.flush()
                os.fsync(file.fileno())                  # really there, and not only on its way
            for _ in range(10):
                try:
                    return new.replace(FILE)
                except PermissionError:                  # a virus scanner looks at one of them for a moment
                    time.sleep(0.1)
            new.replace(FILE)
        finally:
            new.unlink(missing_ok=True)
