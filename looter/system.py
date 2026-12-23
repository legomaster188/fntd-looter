"""Everything that talks to the operating system. windows.py and mac.py have the same functions;
the rest of the app gets the ones for this computer from here."""
import sys

if sys.platform == "darwin":
    from .mac import (already_running, button, cursor, focus, front, grab, hotkeys, key, log_of, move,  # noqa: F401
                      roblox_windows, several_windows, to_allow, work_area)
else:
    from .windows import (already_running, button, cursor, focus, front, grab, hotkeys, key, log_of, move,  # noqa: F401
                          roblox_windows, several_windows, to_allow, work_area)
