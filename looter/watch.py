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
ROOM, EVERY_MS = (640, 480), 500        # so large the picture is at most, and so often there is a new one
SAID_S = 8.0                            # so long it says where a saved picture went
NOTHING = seen.Snapshot()
FOLLOWS, STAYS = "Press a name to stay with that account.", "Press the name again to see the account it is working on."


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
        self.accounts = tk.Frame(self, bg=ui.BG)
        self.hint = ui.label(self.accounts, FOLLOWS, 12, ui.DIM)
        self.hint.pack(side="bottom", anchor="w")
        self.view = tk.Label(self, bg=ui.BG, bd=0)
        self.view.pack(padx=px(12), pady=(px(12), 0))
        self.line = ui.label(self, "Waits for a picture of the game.", wraplength=px(ROOM[0]), justify="left", anchor="nw", height=2)
        self.line.pack(fill="x", padx=px(12), pady=px(8))
        foot = tk.Frame(self, bg=ui.BG)
        foot.pack(fill="x", padx=px(12), pady=(0, px(12)))
        for text, colour in seen.LEGEND:
            ui.label(foot, "●", 9, "#%02X%02X%02X" % colour[::-1]).pack(side="left", padx=(0, px(3)))
            ui.label(foot, text, 11, ui.DIM).pack(side="left", padx=(0, px(8)))
        self.save = ui.Button(foot, "Save picture", self._save, h=28)
        self.save.pack(side="right")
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
            self.drawn, self.picture = snap, ui.photo(seen.draw(snap, tuple(map(px, ROOM))))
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
                    left = px(ROOM[0])
                left -= wide
                self.names[hwnd] = ui.Button(self.rows[-1], name, lambda hwnd=hwnd: self._pin(hwnd), h=28)
                self.names[hwnd].pack(side="left", padx=(0, px(8)))
            if names:
                self.accounts.pack(before=self.view, fill="x", padx=px(12), pady=(px(12), 0))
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
