"""settings.json next to the app: which hotbar slots to use, upgrades, speed, your recorded
night-pick clicks and the spots you marked per map."""
import json
import sys
from pathlib import Path

HOME = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
FILE = HOME / "settings.json"
DEFAULTS = {"slots": ["1", "2", "3", "4", "5"], "upgrade": True, "speed": True,
            "vote_steps": [], "maps": [], "windows": []}


def load():
    cfg = dict(DEFAULTS)
    if FILE.exists():
        try:
            cfg.update(json.loads(FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return cfg


def save(cfg):
    FILE.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
