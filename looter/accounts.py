"""Whose window is it, and which server is it on? Roblox writes a log file for each of its windows, and when an account joins
a game its name and the number of that server are in there. Only these two are taken out of it, and they stay on this computer."""
import re
import time

NAME = re.compile(rb'(?i)(?:"|%22)UserName(?:"|%22)(?::|%3a)(?:"|%22)(\w{3,20})(?:"|%22)')
SERVER = re.compile(rb'(?i)(?:"|%22)GameId(?:"|%22)(?::|%3a)(?:"|%22)([0-9a-f-]{36})(?:"|%22)')
OVERLAP = 100                           # a line can be half written when it is read: look at the end of it again
AGAIN_S = 5.0                           # every match is on another server, and somebody can sign out and in again as another account


class Names:
    def __init__(self, log_of):
        self.log_of = log_of            # gives the log file of a window, or None
        self.known = {}                 # window -> [its log, how far that is read, the name, when to look again, the server]

    def of(self, win):
        """The name of the account in this window, or "" as long as it isn't known."""
        if win.hwnd not in self.known:
            path = self.log_of(win)
            if path is None:
                return ""
            self.known[win.hwnd] = [path, 0, "", 0.0, ""]
        path, start, name, again, server = entry = self.known[win.hwnd]
        now = time.monotonic()
        if name and now < again:
            return name
        try:
            with open(path, "rb") as f:
                f.seek(start)
                new = f.read()
        except OSError:
            return name
        found, where = NAME.findall(new), SERVER.findall(new)          # the last one counts
        entry[1:] = (start + max(0, len(new) - OVERLAP), found[-1].decode() if found else name, now + AGAIN_S,
                     where[-1].decode() if where else server)
        return entry[2]

    def server(self, win):
        """Which of the game's servers this window is on, or "" as long as it isn't known. Windows in one match are on the same one."""
        self.of(win)
        return self.known[win.hwnd][4] if win.hwnd in self.known else ""

    def forget(self, hwnd):
        self.known.pop(hwnd, None)
