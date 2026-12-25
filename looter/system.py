"""Everything that talks to the operating system. windows.py and mac.py have the same functions, and android.py those that are needed
there; the rest of the app gets the ones for this computer from here."""
import sys

if hasattr(sys, "getandroidapilevel"):
    from .android import (clicked, covered, cursor, flashes, focus, from_screen, front, grab, log_of, now, roblox_windows,  # noqa: F401
                          several_windows, stay_awake, swapped, waited)
elif sys.platform == "darwin":
    from .mac import (already_running, apart, button, clicked, covered, cursor, flashes, focus, from_screen, front, grab, hotkeys,  # noqa: F401
                      key, let_the_game_go_first, log_of, move, roblox_windows, sell, several_windows, stay_awake,
                      swapped, to_allow, undisturbed, work_area)
else:
    from .windows import (already_running, apart, button, clicked, covered, cursor, flashes, focus, from_screen, front, grab,  # noqa: F401
                          hotkeys, key, let_the_game_go_first, log_of, move, roblox_windows, sell, several_windows,
                          stay_awake, swapped, to_allow, undisturbed, work_area)
