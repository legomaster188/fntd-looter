"""Everything that talks to the operating system. windows.py and mac.py have the same functions, and android.py those that are needed
there; the rest of the app gets the ones for this computer from here."""
import sys

if hasattr(sys, "getandroidapilevel"):
    from .android import (clicked, covered, cursor, flashes, focus, from_screen, front, front_program, grab, log_of, now,  # noqa: F401
                          roblox_windows, several_windows, stay_awake, swapped, waited, zoom)
elif sys.platform == "darwin":
    from .mac import (already_running, apart, button, clicked, covered, cursor, flashes, focus, from_screen, front,  # noqa: F401
                      front_program, grab, hotkeys, key, let_the_game_go_first, log_of, move, roblox_windows, sell, several_windows, stay_awake,
                      swapped, to_allow, undisturbed, work_area, zoom)
else:
    from .windows import (already_running, apart, button, clicked, covered, cursor, flashes, focus, from_screen, front,  # noqa: F401
                          front_program, grab, hotkeys, key, let_the_game_go_first, log_of, move, roblox_windows, sell, several_windows,
                          stay_awake, swapped, to_allow, undisturbed, work_area, zoom)
