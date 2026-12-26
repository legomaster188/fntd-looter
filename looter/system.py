"""Everything that talks to the operating system. windows.py and mac.py have the same functions;
the rest of the app gets the ones for this computer from here."""
import sys

if sys.platform == "darwin":
    from .mac import (already_running, apart, button, clicked, comes_back, covered, cursor, flashes, focus, from_screen, front,  # noqa: F401
                      front_program, grab, hotkeys, key, let_the_game_go_first, log_of, move, other_font, press, roblox_windows,
                      sell, several_windows, stay_awake, swapped, to_allow, under, undisturbed, work_area, zoom)
else:
    from .windows import (already_running, apart, button, clicked, comes_back, covered, cursor, flashes, focus, from_screen, front,  # noqa: F401
                          front_program, grab, hotkeys, key, let_the_game_go_first, log_of, move, other_font, press,
                          roblox_windows, sell, several_windows, stay_awake, swapped, to_allow, under, undisturbed, work_area, zoom)
