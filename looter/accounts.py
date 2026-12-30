"""Whose window is it, and which server is it on? Roblox writes a log file for each of its windows. When an account joins the lobby only its
number is in there, and its name comes with its first match, next to the number of that server. So the name that goes with a number is
remembered for the next time. Nothing else is taken out of that file, and all of it stays on this computer."""
import re
import time

NAME = re.compile(rb'(?i)(?:(?:"|%22)UserId(?:"|%22)(?::|%3a)(\d+)(?:,|%2c))?(?:"|%22)UserName(?:"|%22)(?::|%3a)(?:"|%22)(\w{3,20})(?:"|%22)')
JOINS = re.compile(rb"(?i)\buserid:(\d+)\D")                    # the number of the account that has joined
SERVER = re.compile(rb'(?i)(?:"|%22)GameId(?:"|%22)(?::|%3a)(?:"|%22)([0-9a-f-]{36})(?:"|%22)')
OVERLAP = 200                           # a line can be half written when it is read: look at the end of it again
AGAIN_S = 5.0                           # every match is on another server, and somebody can sign out and in again as another account


class Names:
    def __init__(self, log_of, ids=None, learned=lambda: None):
        """ids: number of an account -> its name, which grows here. learned: called when it has."""
        self.log_of = log_of            # gives the log file of a window, or None
        self.ids, self.learned = {} if ids is None else ids, learned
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
        before, joined, where = dict(self.ids), JOINS.findall(new), SERVER.findall(new)         # the last one counts
        for number, name in ((number.decode(), name.decode()) for number, name in NAME.findall(new)):
            if number:
                self.ids[number] = name
        if joined:
            name = self.ids.get(joined[-1].decode(), name)
        entry[1:] = start + max(0, len(new) - OVERLAP), name, now + AGAIN_S, where[-1].decode() if where else server
        if self.ids != before:
            self.learned()
        return name

    def server(self, win):
        """Which of the game's servers this window is on, or "" as long as it isn't known. Windows in one match are on the same one."""
        self.of(win)
        return self.known[win.hwnd][4] if win.hwnd in self.known else ""

    def log(self, hwnd):
        """The log file of a window, or None. Also once that window is gone, until it is forgotten."""
        return self.known[hwnd][0] if hwnd in self.known else None

    def forget(self, hwnd):
        self.known.pop(hwnd, None)
