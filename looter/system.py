"""Everything that talks to the operating system. windows.py and mac.py have the same functions, and android.py those that are needed
there; the rest of the app gets the ones for this computer from here."""
import sys

if hasattr(sys, "getandroidapilevel"):
    from .android import (clicked, comes_back, covered, cursor, flashes, focus, from_screen, front, front_program, grab, log_of,  # noqa: F401
                          memory, now, other_font, roblox_windows, several_windows, stay_awake, swapped, under, waited, zoom)
elif sys.platform == "darwin":
    from .mac import (already_running, apart, button, clicked, comes_back, covered, cursor, flashes, focus, from_screen, front,  # noqa: F401
                      front_program, grab, hotkeys, key, log_of, memory, move, on_screen, other_font, press, roblox_windows,
                      sell, several_windows, share_the_processor, stay_awake, swapped, to_allow, under, undisturbed, work_area, zoom)
else:
    from .windows import (already_running, apart, button, clicked, closes_menu, comes_back, covered, crashed, cursor, flashes, focus,  # noqa: F401
                          from_screen, front,
                          front_program, grab, hotkeys, key, log_of, memory, move, on_screen, other_font, own_memory, press,
                          roblox_windows, sell, several_windows, share_the_processor, stay_awake, swapped, title, to_allow, under, undisturbed,
                          used, work_area, zoom)

if sys.platform != "win32":                      # only Windows can refuse to bring a window to the front
    def closes_menu():
        """Whether one of the system's own menus was in front, and has gone now."""
        return False

    def crashed(win, path):
        """Whether the Roblox that this window belonged to has crashed."""

    def own_memory():
        """How much memory the app has, and how much all programs can still get."""
        return None, None

    def title(hwnd):
        """Where to click to bring a window to the front."""

    def used():
        """How many seconds ago somebody last used the mouse or the keyboard."""
        return 3600.0
