"""The window "What it sees": the last picture of the game with what the bot has made out of it. What that is, and how it is drawn, is in
looter/seen.py."""
import os
import sys
import time
import tkinter as tk
from pathlib import Path

import cv2

from . import seen, system, ui
from .ui import px

NAME = "What it sees"
ROOM, LEAST, EVERY_MS = (960, 540), 640, 500     # so large the picture is at most and so wide at least, and so often there is a new one
EDGE, ROUND, REST = 14, 8, 300          # round all of it, how round the corners of the picture are, and how high all but the picture is
SAID_S = 8.0                            # so long it says where a saved picture went
NOTHING = seen.Snapshot()
FOLLOWS, STAYS = "Press a name to stay with that account.", "Press the name again to see the account it is working on."


def room_on(wide, high):
    """How large the picture is on a screen of that size, in its pixels: half as wide as the screen, as far as the screen is high
    enough for the rest of the window below it."""
    w = min(px(ROOM[0]), max(px(LEAST), wide // 2), max(px(LEAST), (high - px(REST)) * 16 // 9)) // 16 * 16
    return w, w * 9 // 16                                # so that a picture of the game that is 16 wide and 9 high fills it


def pictures():
    """Your folder for pictures. Windows knows where that is, also when it was moved, to OneDrive for one."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, "My Pictures")[0]))
        except OSError:
            pass
    return Path.home() / "Pictures"


class Watch(tk.Toplevel):
    """It isn't kept above other windows: a click for the game would land on it, and it could be in the pictures of the game."""

    def __init__(self, parent, runner):
        super().__init__(parent, bg=ui.BG)
        self.withdraw()                                  # until its title bar has the right colour
        self.title(NAME)
        self.resizable(False, False)
        self.runner, self.pinned, self.shown, self.names, self.rows = runner, None, None, {}, []
        self.snap = self.drawn = self.next = None
        self.said, self.said_until = "", 0.0             # where a picture went, and until when it says so
        self.room = wide, high = room_on(self.winfo_screenwidth(), self.winfo_screenheight())
        self.accounts = tk.Frame(self, bg=ui.BG)
        self.hint = ui.label(self.accounts, FOLLOWS, 12, ui.DIM)
        self.hint.pack(side="bottom", anchor="w")
        self.frame = tk.Frame(self, bg=ui.BG, width=wide, height=high)         # always that large: the picture is in the middle of it
        self.frame.pack(padx=px(EDGE), pady=(px(EDGE), 0))
        self.frame.pack_propagate(False)
        self.view = tk.Label(self.frame, bg=ui.BG, bd=0)
        self.view.place(relx=0.5, rely=0.5, anchor="center")
        words = tk.Frame(self, bg=ui.BG)
        words.pack(fill="x", padx=px(EDGE), pady=(px(10), 0))
        self.save = ui.Button(words, "Save picture", self._save, h=30)
        self.save.pack(side="right", anchor="n")
        self.line = ui.label(words, "Waits for a picture of the game.", wraplength=wide - int(self.save["width"]) - px(16),
                             justify="left", anchor="nw", height=2)
        self.line.pack(side="left", fill="x", expand=True)
        foot, ground = tk.Frame(self, bg=ui.BG), ui.bgr(ui.BG)
        foot.pack(fill="x", padx=px(EDGE), pady=(px(6), px(EDGE)))
        self.signs = [ui.photo(seen.sign(kind, ui.S, ground)) for _, kind in seen.LEGEND]      # Tk only keeps a picture that is kept here
        for (text, _), sign in zip(seen.LEGEND, self.signs):
            tk.Label(foot, image=sign, bg=ui.BG, bd=0).pack(side="left")
            ui.label(foot, text, 11, ui.DIM).pack(side="left", padx=(px(3), px(12)))
        self._show(None)
        self._tick()

    def come(self):
        """Shows it, at the left end of the screen: the app is at the right one."""
        self.geometry(f"+{px(32)}+{px(32)}")
        self.attributes("-alpha", 0)
        self.deiconify()
        self.update_idletasks()
        ui.dress(self)
        system.apart(self.wm_frame())                    # a game under it has to be seen all the same
        self.attributes("-alpha", 1)

    def _tick(self):
        try:
            self.look()
        except Exception as ex:                          # it may work again the next time
            self.runner.failed("window", ex)
        self.next = self.after(EVERY_MS, self._tick)

    def look(self):
        """Takes what there is, and asks for the next one."""
        if self.state() == "iconic":                     # nobody sees it
            return
        r = self.runner
        with r.lock:
            bots = dict(r.bots)
        self.pinned = self.pinned if self.pinned in bots else None
        self._name_them(bots)
        self.shown = self.pinned if self.pinned is not None else self.at_work(bots)
        for bot in bots.values():                        # all of them, as the next one can come any moment
            bot.seen.ask()
        if self.shown is None:
            self.snap, words = None, "No Roblox window is open."
        else:
            self.snap, words = bots[self.shown].seen.latest(), "Waits for a picture of the game."
            if self.snap is not None:
                words = ("" if r.running and self.shown in r.chosen else "Not playing. ") + self.snap.caption
            if len(bots) > 1:
                words = f"{bots[self.shown].name}: {words}"
        if time.monotonic() < self.said_until:
            words = self.said
        self._show(self.snap)
        if words != self.line["text"]:
            self.line.configure(text=words)

    def at_work(self, bots):
        """The window that has the mouse, or had it last."""
        if self.runner.acting in bots:
            return self.runner.acting
        return max(bots, key=lambda hwnd: (hwnd in self.runner.chosen, self.runner.last_act.get(hwnd, 0)), default=None)

    def _show(self, snap):
        """Without a picture they all look the same, so there is one of those for good: the same again isn't drawn."""
        snap = snap if snap is not None and snap.img is not None else NOTHING
        if snap is not self.drawn:
            self.drawn, self.picture = snap, ui.photo(ui.rounded(seen.draw(snap, self.room), px(ROUND), ui.BG))
            self.view.configure(image=self.picture)

    def _name_them(self, bots):
        """A name for each account, if there are several. They go on in the next row where one is full."""
        names = {hwnd: bot.name for hwnd, bot in bots.items()} if len(bots) > 1 else {}
        if names != {hwnd: button.text for hwnd, button in self.names.items()}:
            for row in self.rows:
                row.destroy()
            self.names, self.rows, left = {}, [], 0
            for hwnd, name in names.items():
                wide = ui.tkfont.Font(font=ui.font(13, True)).measure(name) + px(30)
                if wide > left:
                    self.rows.append(tk.Frame(self.accounts, bg=ui.BG))
                    self.rows[-1].pack(anchor="w", pady=(0, px(6)))
                    left = self.room[0]
                left -= wide
                self.names[hwnd] = ui.Button(self.rows[-1], name, lambda hwnd=hwnd: self._pin(hwnd), h=28)
                self.names[hwnd].pack(side="left", padx=(0, px(8)))
            if names:
                self.accounts.pack(before=self.frame, fill="x", padx=px(EDGE), pady=(px(EDGE), 0))
            else:
                self.accounts.pack_forget()
        for hwnd, button in self.names.items():
            button.set(look="picked" if hwnd == self.pinned else "plain")
        self.hint.configure(text=FOLLOWS if self.pinned is None else STAYS)

    def _pin(self, hwnd):
        self.pinned = None if hwnd == self.pinned else hwnd
        self.look()

    def _save(self):
        """The picture that is there now, as large as in the game. It goes to your pictures without a question: a window that asks
        where to would lie on the game, and the bot would have to wait until it is gone."""
        snap = self.snap
        if snap is None or snap.img is None:
            return
        folder = pictures() / "FNTD Looter 2"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{NAME} {time.strftime('%Y-%m-%d %H.%M.%S')}.png").write_bytes(cv2.imencode(".png", seen.with_words(snap))[1])
            self.said = f"Saved to {folder}"
        except OSError as ex:                            # a full disk, or a folder nobody may write to
            self.said = "Couldn't save the picture."
            self.runner.log("", f"couldn't save the picture: {ex.strerror or ex}")
        self.said_until = time.monotonic() + SAID_S
        self.look()

    def destroy(self):
        """Closed, or the app is. From now on nobody makes pictures any more."""
        if self.next:
            self.after_cancel(self.next)
            self.next = None
        for bot in list(self.runner.bots.values()):
            bot.seen.forget()
        super().destroy()
