"""FNTD Looter 2: a screen-reading macro for Five Nights TD Legacy. F1 start/stop, F6 mark a spot, F7 forget the
spots or the night. This file is the window, a sidebar at the edge of the screen; what plays is looter/runner.py
and looter/bot.py."""
import json
import os
import platform
import queue
import re
import sys
import threading
import time
import tkinter as tk
import webbrowser

import cv2

from looter import __version__, config, lobby, posts, reports, system, ui, updates, watch
from looter.bot import Bot, classify
from looter.picker import LEVELS, NIGHTS, name_of
from looter.runner import LOCKED, NEEDS_YOU, Runner, trouble
from looter.ui import px
from looter.vision import ASSETS, load

NAME = "FNTD Looter 2"
F1 = "fn F1" if ui.MAC else "F1"                         # a Mac's F keys need fn held
UPDATES = (("Look for updates", "Says when there is a newer version. On a Mac you have to download it yourself.") if ui.MAC else
           ("Automatic updates", "Says when there is a newer version. It goes in when you press Update now, or the next time "
            "you open this."))
SEND = "Send this log"
START = "Move the mouse yourself and it waits 5 seconds." + ("" if ui.MAC else " If the F1 key does nothing, hold fn with it.")
FLASHES = "For computers where Roblox flashes white while this is open. There it switches itself on."
NO_GAME = "Open Five Nights TD Legacy in Roblox. It shows up here by itself."
FIRST_STEPS = "Choose the night above and press Start. From the lobby it goes to an elevator by itself."
FIRST_WALK = "Choose the night above and press Start. Then walk into an elevator in the game."
STOPPED = "It is stopped, so it picks no night here. Press Start to go on."
SWITCH_ON = "Switch on the accounts that should play, then press Start."
OWN_NIGHT = "To give an account its own night, click its name."
HAS_OWN = "It has settings of its own, so its night is chosen there and not here."
OWN = "Switch this on to give this account its own night, slots and Endless wave. Until then it plays like the others."
YOU_PICK = "Pick a night in the game once. After every match it picks the same one again."
SEND_IT = f"If that doesn't help, open Log and press {SEND}." if reports.ADDRESS else ""
REPORTS = ("When something goes wrong, the log, without your account names, and pictures of the game go to the maker of this. "
           "A name above a player can be in a picture.")
DISCORD = ((("Off", "", "The Discord bot hears nothing from here."),
            ("Problems", "problems", "The Discord bot writes to you when a night was lost, and when an account may need you."),
            ("All", "all", "The Discord bot writes to you how every match went, and when an account may need you.")),)
MENU = "Settings", "Log", "Help"
GUIDE = "Night guide"                                    # it is at the end of the settings
NOBODY = "No account is switched on. Click on the switch beside its name."
BLOCKED = ("Your virus scanner blocks this app, so it may not open again once you close it. What it has found is in Windows Security under "
           "Protection history")
# What to do about such a line, by how it begins
ADVICE = {"Walk": "Once you are in one, it does the rest. For Endless take the Endless elevator.",
          "Stuck": f"Have a look at the game: is something in the way? {SEND_IT}",
          "Can't see the": f"Is something on top of the money in the game? Move it away. {SEND_IT}",
          "Can't see it": f"Leave the game open with nothing on top of it. {SEND_IT}",
          "Can't reconnect": "Check your internet, then join the game again.",
          "Controller": "Unplug it, or close the program that acts as one. With it, units go to the white dot in the middle of the game, not to the "
                        "mouse. If the dot stays, start Roblox again.",
          "Can't read its": "Bloxstrap has put another font into this Roblox. Take it out there under Mods > Use custom font, then start "
                        "Roblox again.",
          "Disconnected": "The game window says why. Most often you can just join again.",
          "Roblox has": "The game only lets the new version in. Close that window and join the game again, Roblox updates itself then.",
          "Roblox needs": "It doesn't draw the frames of the game's buttons. Close that window and open it again.",
          "Roblox is": "Nothing has moved in it for 5 minutes. Close Roblox and join again.",
          "Roblox": "Answer it in the game window, then this goes on.",
          "Pick a": "Pick the night in the game yourself, then this goes on.",
          "Minimized": "Open that window again. Others may cover it, but don't minimize it.",
          "No unit": "Choose under Settings which units it may place. If it has its own settings, those are under its name.",
          "Lost": "Choose an easier night under Night to play, or bring stronger units."}
NIGHT = "Night to play"
CHRISTMAS = "Christmas nights count the same: for 1-1 choose Game 1, Night 1, and walk into the elevator for Christmas."
ENDLESS = "For Endless choose the game here, and walk into the elevator for Endless. The night and the difficulty don't matter there."
GAMES = {800: "Christmas game 1", 801: "Christmas game 2"}
WIDE, EDGE = 200, 16                                     # the controls, and the room left and right of them
SQUARE, GAP = 29, 4.6                                    # buttons with a digit: six of them fit into WIDE at any scaling
OPENING_S = 20                                           # an update goes in by itself only this soon after the app opened
LAST_WAVE = 999                                          # the highest one that fits into its field
HELP = (
    ("Getting started",
     "1. Open Five Nights TD Legacy. Each Roblox window shows up in the sidebar.",
     f"2. Choose the night under Night to play, and press Start or {F1}.",
     "3. Walk into an elevator in the game. From there it does the rest, again and again. If it should walk there as well, switch on Walk to "
     "the elevator under Settings: it goes from where you come into the lobby.",
     "You don't need certain units: it plays with the ones in the bar at the bottom of the game.",
     CHRISTMAS,
     "To pick the night in the game instead, switch off Pick it for me. It remembers what you click there and picks the "
     "same after Play Again."),
    ("While it plays",
     "It picks the night, places units near the path the enemies take, upgrades them to level 4, sets 1.5x speed and presses "
     "Play Again.",
     "It uses your mouse and brings Roblox to the front. Move the mouse yourself and it waits 5 seconds, and F1 stops it.",
     "Leave the computer unlocked and its screen on. On a locked one it can't play.",
     "When the base loses health to enemies it can't see, it turns the camera to look at the other sides, and puts units there "
     "as well if enemies come from there."),
    ("Keys that work in the game" + (" (hold fn)" if ui.MAC else ""),
     ("F1", "Start or stop." + ("" if ui.MAC else " Some laptops need fn held, too.")),
     ("F6 in a match", "Mark the spot under the cursor for this map. Marked spots are used first."),
     ("F7", "Forget the marked spots of this map. While you pick a night: forget the last one you picked.")),
    ("Endless",
     ENDLESS,
     "The units go near the exit, because all enemies come by there.",
     "At the wave you set, it sells every unit so the run ends, then plays again. The last present comes at wave 150, but on Christmas Endless every "
     "tenth wave pays. For more of those set a higher one, or switch Endless until off.",
     "In a match with other players, the run goes on until their units are gone too."),
    ("Several accounts",
     "The switches say which of them play.",
     "To play different nights, click an account's name, switch on Own settings and choose its night there.",
     "Roblox allows one window at a time. Several Roblox windows, under Settings, lifts that, so each account can have its own. "
     "If a second window still won't open, close every Roblox window and its icon near the clock, then open them again. "
     "Roblox doesn't support this, so it is at your own risk.",
     "The accounts share one mouse: it goes from one to the next, whenever one has something to do. Their windows may "
     "cover each other, but don't minimize them.",
     "Names come from the log file Roblox keeps for each window, and stay on this computer. A window without one is "
     "called Account 1, 2 and so on."),
    ("The Discord bot",
     "It can write to you on Discord how it goes, with a picture of the game. Under Settings choose Problems for lost nights and when an account may "
     "need you, or All for every match as well.",
     "Then press Link and type the code on Discord: with /link, in a server that has the bot or in a message to it. There /status shows how every "
     "account is doing, and /unlink ends it.",
     "The bot only tells. Nobody can start, stop or change anything here with it. It doesn't get the names of your accounts, but calls them Account 1, "
     "2 and so on: click on an account to see which one it is. In the pictures the chat and the list of players are blurred, and nobody keeps them."),
    ("If something goes wrong",
     "What is in amber below the name of an account needs you, and the line below the accounts says what to do.",
     *([f"Log says what it did and why. {SEND} at the bottom of that page sends it to the maker of this. The end of it is "
        "still there after an update."] if reports.ADDRESS else [])),
)


def allow_line(missing, version=platform.mac_ver()[0]):
    """What to switch on before a Mac lets this see the game and use the mouse."""
    who = NAME if getattr(sys, "frozen", False) else "Terminal"
    older = version and int(version.split(".")[0]) < 13
    where = "System Preferences > Security & Privacy > Privacy" if older else "System Settings > Privacy & Security"
    return f"Allow {who} under {where} > {' and '.join(missing)}, then quit {who} and open this again."


# ---------------------------------------------------------------- what the pages say

def count(n, thing):
    return f"{n:,} {thing}{'' if n == 1 else 's'}"


def doing(bot, fits=lambda line: True):
    """What an account is doing and how it went so far, in one line. What is too long gets shorter until it fits. In a match the
    wave goes before the counts do. Anything else it is doing stays, because that may be what needs you."""
    s, state = bot.stats, bot.state()
    went = [f"{s[how]} {word}" for how, word in (("wins", "won"), ("losses", "lost")) if s[how]]
    if s["runs"] and (bot.endless or not went):
        went = [f"best {s['best_wave']}"]
    lines = [", ".join([start, *went]) for start in (state, state.replace(" of ", "/"), state.split(" of ")[0])]
    if went and " of " in state:
        lines.append(", ".join(went))
    return next(filter(fits, lines), state)


def next_step(bots, chosen, running, needs):
    """What to do now, in a line or two, or "" when it needs nothing. needs: (account, line) for each that needs you."""
    if not bots:
        return NO_GAME
    if needs:                                            # walking into an elevator can wait, the others play already
        who, line = min(needs, key=lambda one: one[1].startswith("Walk"))
        advice = next((text for begins, text in ADVICE.items() if line.startswith(begins)), "").strip()
        return f"{who}: {advice}" if advice and len(bots) > 1 else advice
    if running:                                          # that no account is switched on is at the bottom then
        return ""
    ready = [b for b in bots if b.win.hwnd in chosen]
    screens = {b.screen for b in ready}
    first = FIRST_STEPS if all(b.on_its_way() for b in ready if b.screen == "lobby") else FIRST_WALK
    step = SWITCH_ON if not ready else first if "lobby" in screens else STOPPED if "choose" in screens else ""
    return "\n\n".join(filter(None, (step, OWN_NIGHT if len(bots) > 1 else "")))


def details(bot, linked=False):
    """The same with everything it has done so far. linked: whether the Discord bot hears about it."""
    s, lines = bot.stats, [bot.state()]
    if bot.match is not None and bot.match.units:
        lines.append(f"{count(len(bot.match.units), 'unit')} placed")
    if s["wins"] or s["losses"]:
        lines.append(f"{s['wins']} won, {s['losses']} lost")
    if s["runs"]:
        lines.append(f"{count(s['runs'], 'run')}, best wave {s['best_wave']}")
    if re.fullmatch(r"Account \d+", bot.name) and not s["wins"] + s["losses"] + s["runs"]:
        lines.append("Its name comes with its first match")
    if linked and bot.name != f"Account {bot.number}":
        lines.append(f"The Discord bot calls it Account {bot.number}")
    return "\n".join(lines)


def guide(data):
    """The night guide: ([(game, [(night, boss, win time, what it pays, what won it)])], [(wave, reward, reached after)])"""
    minutes = lambda s, digits=1: f"{s / 60:.{digits}f} min" if s else ""
    games, endless = {}, {}
    for n in data.get("nights", []):
        hour, setups = (n.get("tokens_per_hour") or {}).get("fast"), n.get("setups") or []
        won = max(setups, key=lambda s: s["wins"])["units"] if setups else []
        games.setdefault(GAMES.get(n["game"], f"Game {n['game']}"), []).append(
            (str(n["night"]), n["boss"], minutes(n.get("secs_fast")),
             f"{n['tokens']['Easy']} tokens" + (f", {hour:,} an hour" if hour else ""),
             ", ".join(f"{u['count']} {u['name']}" for u in won)))
    for e in data.get("endless", []):
        for m in e["milestones"]:
            reward = ", ".join(m["rewards"])
            row = endless.setdefault(m["wave"], [str(m["wave"]), reward, minutes(m["secs_fast"], 0)])
            if reward not in row[1]:
                row[1] += f" (game {e['game']}: {reward.split()[0]})"
    return list(games.items()), [tuple(row) for row in endless.values()]


# ---------------------------------------------------------------- the window

LIFTS = ((("Last played", "", "The elevator you played in last, or else the one for nights."), ("Nights", "night", "The elevator for nights.")),
         (("Endless", "endless", "The elevator for Endless."), ("Christmas", "christmas", "The one for Christmas nights, in the snow.")),
         (("Christmas Endless", "christmas endless", "The one in the room behind the snow."),))


PLACES = ((("Automatic", "", "On Easy units stand close to where the enemies come in, so nights go faster. On harder nights they stand where they "
                             "reach most of the path, and come closer once a night went well."),
           ("Entrance", "start", "Close to where the enemies come in, until the base gets hurt. That makes nights faster.")),
          (("Middle", "middle", "Where they reach most of the path. On Christmas Endless inside the ring, beside the tree."),
           ("Exit", "end", "Close to where the enemies go out.")))
SLOTS = "slots", "endless_slots"


class Options(tk.Frame):
    """The settings that an account can have for itself."""

    def __init__(self, parent, tell, changed, pick=None):
        """pick: opens the page for the night. None where that has its place elsewhere."""
        super().__init__(parent, bg=ui.BG)
        self.cfg, self.tell, self.changed, self.controls = None, tell, changed, {}
        self.night = pick and night_line(self, lambda: pick(self.cfg), tell)
        if pick:
            self.controls["night to play"] = self.night
            self.night.pack(anchor="w", pady=(0, px(4)))
        for name, text, note in (("upgrade", "Upgrade units", "Upgrades every unit it placed up to level 4."),
                                 ("speed", "1.5x speed", "Sets the match to 1.5x speed when it starts."),
                                 ("reconnect", "Reconnect", "When the connection is lost, it presses Reconnect in Roblox and plays on. "
                                                            "Switched off, the account stays out."),
                                 ("elevator", "Walk to the elevator", "From the lobby it goes to an elevator by itself, and you choose which. "
                                                                      "Switched off, you walk into one yourself.")):
            self._switch(name, text, lambda name=name: self._set(name, not self.cfg[name]), note)
            if name == "speed":
                ui.label(self, "Preferred placement", colour=ui.DIM).pack(anchor="w", pady=(px(4), px(6)))
                self._one_of(self, "place", PLACES)
        self.lifts = tk.Frame(self, bg=ui.BG)
        self._one_of(self.lifts, "lift", LIFTS)
        self._switch("all slots", "All unit slots", self._all_slots, "It plays with the units in all five slots of the bar at the bottom of the game. "
                                                                     "Switched off, you choose them here.")
        self.slots, self.picks = tk.Frame(self, bg=ui.BG), False       # and whether you choose, even if that is all of them right now
        self._slots("For nights", "slot", "slots", "on a night")
        self._slots("For Endless", "endless slot", "endless_slots", "on Endless")
        self.wave = tk.StringVar()
        self._switch("endless", "Endless until", lambda: self._set("endless_end", 0 if self.cfg["endless_end"] else
                                                                  int(self.wave.get() or config.DEFAULTS["endless_end"])),
                     "At this wave it sells every unit, so the run ends and it can play again.")
        self.field = ui.Field(self, self.wave, 48, 26, tell=tell, validate="key",
                              note="The last present comes at wave 150, about 35 minutes into a run. On Christmas Endless every tenth wave pays, "
                                   "so a higher one can be worth it there.",
                              validatecommand=(self.register(lambda t: t == "" or t.isdigit() and len(t) <= 3), "%P"))
        self.field.place(in_=self.controls["endless"], relx=1, x=-px(48), rely=0.5, anchor="e")
        self.field.entry.bind("<Return>", lambda e: self._take_wave())
        self.field.entry.bind("<FocusOut>", lambda e: self._take_wave(), add="+")
        self.typing = None                               # what comes once you have stopped typing there
        self.wave.trace_add("write", lambda *_: self._wave_typed())
        self._switch("naughty", "Vote Naughty", lambda: self._set("naughty", not self.cfg["naughty"]),
                     "On Christmas Endless it votes Nice, for 25% more Cookies from every boss. Switch this on for Naughty: "
                     "the waves are harder, but every boss can drop a present.")

    def _one_of(self, parent, key, rows):
        """A button for everything that this setting can be."""
        for row in rows:
            line = tk.Frame(parent, bg=ui.BG)
            line.pack(anchor="w", pady=(0, px(6)))
            for text, value, note in row:
                button = ui.Button(line, text, lambda value=value: self._set(key, value), None, 30, tell=self.tell, note=note)
                button.pack(side="left", padx=(0, px(GAP) if value != row[-1][1] else 0))
                self.controls[f"{key} {value}"] = button

    def _slots(self, title, name, key, where):
        ui.label(self.slots, title, colour=ui.DIM).pack(anchor="w", pady=(0, px(6)))
        row = tk.Frame(self.slots, bg=ui.BG)
        row.pack(anchor="w", pady=(0, px(8)))
        for k in "123456":
            slot = ui.Button(row, k, lambda k=k: self._set(key, sorted(set(self.cfg[key]) ^ {k})), SQUARE, 30, tell=self.tell,
                             note=f"Blue: it may place the unit in slot {k} of the bar at the bottom of the game {where}.")
            slot.pack(side="left", padx=(0, px(GAP) if k != "6" else 0))
            self.controls[f"{name} {k}"] = slot

    def _switch(self, name, text, command, note):
        self.controls[name] = ui.Switch(self, text, command, WIDE, h=36, note=note, tell=self.tell)
        self.controls[name].pack(anchor="w")

    def _set(self, name, value):
        self.cfg[name] = value
        self.changed()

    def _all_slots(self):
        self.picks = self.controls["all slots"].on
        if not self.picks:
            self.cfg.update({key: config.DEFAULTS[key][:] for key in SLOTS})
        self.changed()

    def _fold(self, what, below, shown):
        """What only matters while the switch above it stands one way is only there then."""
        if shown != bool(what.winfo_manager()):
            what.pack(anchor="w", after=self.controls[below]) if shown else what.pack_forget()

    def _wave_typed(self):
        """With every key there is another number, and at a wave that is over already it sells every unit. So a lower one has to
        stay for two seconds. A higher one counts at once: you may press Start right after it, and it can't sell too early.
        Whoever types one wants it, so that switches it on: a click beside the number switches it off, which is easy to miss."""
        if self.typing:
            self.after_cancel(self.typing)
        text, self.typing = self.wave.get(), None
        if self.cfg is None:
            return
        if not self.cfg["endless_end"] and text.isdigit() and int(text):
            self._set("endless_end", LAST_WAVE)
        if text.isdigit() and int(text) > self.cfg["endless_end"]:
            self._take_wave()
        else:
            self.typing = self.after(2000, self._take_wave)

    def _take_wave(self):
        text = self.wave.get()
        if self.cfg is not None and self.cfg["endless_end"] and text.isdigit() and int(text) not in (0, self.cfg["endless_end"]):
            self._set("endless_end", int(text))

    def show(self, cfg):
        """Shows the settings in `cfg`, and changes them from now on."""
        if cfg is not self.cfg:
            self._take_wave()                            # what you have just typed is for the account before
            self.cfg, self.picks = None, False
            self.wave.set(str(cfg["endless_end"] or config.DEFAULTS["endless_end"]))
            self.cfg = cfg
        for name, key in (("slot", "slots"), ("endless slot", "endless_slots")):
            for k in "123456":
                self.controls[f"{name} {k}"].set(look="picked" if k in cfg[key] else "plain")
        for name in "upgrade", "speed", "reconnect", "elevator", "endless", "naughty":
            self.controls[name].set(on=bool(cfg["endless_end" if name == "endless" else name]))
        for key, values in ("lift", lobby.WAYS), ("place", config.PLACES):
            for value in "", *values:
                self.controls[f"{key} {value}"].set(look="picked" if cfg[key] == value else "plain")
        picks = self.picks or any(cfg[key] != config.DEFAULTS[key] for key in SLOTS)
        self.controls["all slots"].set(on=not picks)
        self._fold(self.slots, "all slots", picks), self._fold(self.lifts, "elevator", cfg["elevator"])
        if self.night:
            self.night.set(below=night_in_words(cfg))


def night_line(parent, command, tell):
    """The line that says which night gets played, and opens the page where that is chosen."""
    return ui.Link(parent, NIGHT, command, WIDE, tell=tell, note="Which night it plays, again and again.")


def night_in_words(cfg):
    night = config.night_of(cfg)
    return name_of(night) if night else "The one you picked last" if cfg["vote_steps"] else "You pick one in the game"


class Night(tk.Frame):
    """The page where the night to play is chosen."""

    def __init__(self, parent, tell, changed, theirs):
        """theirs(window): opens the page with the night of an account that has settings of its own."""
        super().__init__(parent, bg=ui.BG)
        self.cfg, self.changed, self.controls = None, changed, {}
        self.tell, self.opens, self.top, self.theirs = tell, theirs, tk.Frame(self, bg=ui.BG), {}
        self.last = dict(config.FIRST)
        pick = ui.Switch(self, "Pick it for me", lambda: self._set(False if config.night_of(self.cfg) else self.last), WIDE, h=36,
                         tell=tell, note="Off: it repeats what you clicked the last time you picked a night.")
        pick.pack(anchor="w")
        self.controls["pick"] = pick
        self.choice = tk.Frame(self, bg=ui.BG)
        for title, key, rows in (("Game", "game", [(1, 2)]), ("Night", "night", [range(1, NIGHTS + 1)]),
                                 ("Difficulty", "level", [LEVELS[:3], LEVELS[3:]])):
            ui.label(self.choice, title).pack(anchor="w", pady=(px(8), px(6)))
            for values in rows:
                row = tk.Frame(self.choice, bg=ui.BG)
                row.pack(anchor="w", pady=(0, px(6)))
                for value in values:
                    button = ui.Button(row, str(value), lambda key=key, value=value: self._set({**self.last, key: value}),
                                       SQUARE if key != "level" else None, 30, tell=tell)
                    button.pack(side="left", padx=(0, px(GAP) if value != values[-1] else 0))
                    self.controls[value if key == "level" else f"{key} {value}"] = button
        ui.label(self.choice, ENDLESS + "\n\n" + CHRISTMAS, 12, ui.DIM, wraplength=px(WIDE), justify="left"
                 ).pack(anchor="w", pady=px(10))
        self.yours = ui.label(self, YOU_PICK, 12, ui.DIM, wraplength=px(WIDE), justify="left")

    def _set(self, night):
        self.cfg["night"] = night
        self.changed()

    def show(self, cfg):
        """Shows the night in `cfg`, and changes that one from now on."""
        self.cfg, night = cfg, config.night_of(cfg)
        self.last = night or self.last
        self.controls["pick"].set(on=bool(night))
        for name, control in self.controls.items():
            if name != "pick":
                key, _, n = name.partition(" ")
                control.set(look="picked" if (self.last["level"] == name if not n else str(self.last[key]) == n) else "plain")
        if bool(night) != bool(self.choice.winfo_manager()):
            self.choice.pack(anchor="w") if night else self.choice.pack_forget()
        if bool(night) == bool(self.yours.winfo_manager()):
            self.yours.pack_forget() if night else self.yours.pack(anchor="w", pady=px(6))

    def but(self, own):
        """Says for whom the night of all does nothing. own: the accounts with settings of their own, by their windows."""
        if list(own) != list(self.theirs):
            for line in self.theirs.values():
                line.destroy()
            self.theirs = {hwnd: ui.Link(self.top, "", lambda hwnd=hwnd: self.opens(hwnd), WIDE, tell=self.tell, note=HAS_OWN) for hwnd in own}
            for line in self.theirs.values():
                line.pack(anchor="w")
            self.top.pack(anchor="w", before=self.controls["pick"], pady=(0, px(8))) if own else self.top.pack_forget()
        for hwnd, b in own.items():
            self.theirs[hwnd].set(text=b.name, below=f"Its own: {night_in_words(b.own)}")


class News(tk.Toplevel):
    """The small window that says that there is a newer version. It is above all others, as the game often covers this app,
    and comes without taking the keyboard from what you are doing. That is why there is a new one each time: Tk hands the
    keyboard to a window that is shown again."""

    WIDE = 288

    def __init__(self, parent, answer):
        """answer(yes): a button was pressed."""
        super().__init__(parent, bg=ui.BG)
        self.withdraw()
        self.title("Update")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        if not ui.MAC:
            self.attributes("-toolwindow", True)         # nothing in the title bar but the x
        self.head = ui.label(self, size=15, bold=True)
        self.head.pack(anchor="w", padx=px(EDGE), pady=(px(14), px(4)))
        self.text = ui.label(self, size=12, colour=ui.DIM, wraplength=px(self.WIDE), justify="left")
        self.text.pack(anchor="w", padx=px(EDGE))
        tk.Frame(self, bg=ui.BG, width=px(self.WIDE + 2 * EDGE), height=px(EDGE)).pack(side="bottom")     # keeps it as wide
        self.row = tk.Frame(self, bg=ui.BG)
        half = (self.WIDE - 8) // 2
        self.yes = ui.Button(self.row, "", lambda: answer(True), half, 34, look="blue")
        self.no = ui.Button(self.row, "Later", lambda: answer(False), half, 34)
        self.no.pack(side="right")
        self.protocol("WM_DELETE_WINDOW", lambda: answer(False))

    def say(self, head, text, yes="", no=True):
        """yes: what the blue button says, if there is one. no: whether there is a Later."""
        if (head, text) != (self.head.cget("text"), self.text.cget("text")):
            self.head.configure(text=head), self.text.configure(text=text)
            self.yes.set(text=yes)
            self.yes.pack(side="left", padx=(0, px(8))) if yes else self.yes.pack_forget()
            self.row.pack(anchor="w", padx=px(EDGE), pady=(px(14), 0)) if yes or no else self.row.pack_forget()

    def come(self):
        """Shows it, to the left of where the app is at home. Nothing may be worked out before that (update_idletasks), or Tk
        takes it for a window that is shown again. It can't be seen until its title bar has the right colour."""
        left, top, right, bottom = system.work_area()
        self.geometry(f"+{right - px(WIDE + self.WIDE + 4 * EDGE + 32)}+{top + px(32)}")
        self.attributes("-alpha", 0)
        self.deiconify()
        self.update_idletasks()
        ui.dress(self)
        self.attributes("-alpha", 1)


class App(tk.Tk):
    def __init__(self, looks=True):
        """looks: False only builds the window, without showing it or doing anything."""
        super().__init__()
        if not looks:
            self.withdraw()
        self.title(NAME)
        ui.start(self)
        self.configure(bg=ui.BG)
        self.icon = tk.PhotoImage(file=str(ASSETS / "icon.png")) if (ASSETS / "icon.png").exists() else None
        if self.icon:
            self.iconphoto(True, self.icon)
        self.cfg = config.load()
        self.said, self.last, self.last_at, self.note = queue.Queue(), "", -100.0, None
        self.logged = self.account = None                # who and when the log's last heading says; the page's window
        self.reports, self.mail = reports.Reports(self.cfg, self.log), ""           # and how sending the log yourself is going
        self.runner = Runner(self.cfg, self.log)
        self.posts = posts.Posts(self.cfg, self.log, lambda: list(self.runner.bots.values()))
        self.runner.over, self.runner.alert = self.posts.over, self.posts.alert
        self.updates = updates.Updates(self.cfg, self.log, lambda: self.runner.running)
        self.runner.wrong = self.updates.wrong = self.reports.wrong
        self.news, self.later, self.wanted = None, None, False       # the small window, the version it is quiet about, and
        self.opened, self.closed = time.monotonic(), False           # whether one goes in as soon as it is here
        self.blocked, self.tried_at = False, time.monotonic()        # whether a virus scanner does that, and when it tried to open its own file
        self.controls, self.accounts, self.menu, self.columns = {}, {}, {}, {}
        missing = system.to_allow(anew=looks)
        self.trouble = allow_line(missing) if missing else ""
        self._build()
        self.show("Home")
        self.refresh()
        self.resizable(False, True)
        self.minsize(1, px(360))
        self.geometry(self.place_for(system.work_area(), (0, 28) if ui.MAC else (px(8), px(31))))
        ui.dress(self)
        self.protocol("WM_DELETE_WINDOW", self._close)
        if looks:
            self.say_updated()
            if missing:
                self.log("", f"this Mac doesn't allow it yet: {' and '.join(missing)}")
            self.after(50, self._dock)
            self.runner.start(), self.updates.start()
            system.hotkeys({name: lambda does=does: self._key(does) for name, does in
                            (("f1", self.runner.toggle), ("f6", self.runner.mark), ("f7", self.runner.clear))})
            self.after(100, self._tick)

    def _build(self):
        begin = ui.Button(self, "Start", self.runner.toggle, WIDE, 40, look="blue", size=15, after=F1, tell=self.tell,
                          note=START)
        begin.pack(padx=px(EDGE), pady=(px(EDGE), px(12)))
        self.controls["start"] = begin
        self.nav = tk.Frame(self, bg=ui.BG)
        for name in MENU:
            self.menu[name] = ui.Button(self.nav, name, lambda name=name: self.show(name), WIDE + 16, 34, "quiet", left=8,
                                        after="send it here" if name == "Log" and reports.ADDRESS else "")
            self.menu[name].pack()
        self.foot = tk.Frame(self, bg=ui.BG)
        self.foot.pack(side="bottom", fill="x", padx=(px(EDGE) - 1, px(EDGE)), pady=px(10))
        self.line = ui.label(self.foot, size=12, wraplength=px(WIDE), justify="left", anchor="w")
        # there is always room for three lines: otherwise a button above it jumps away from under the cursor when its note shows up
        tk.Frame(self.foot, bg=ui.BG, width=1, height=3 * self.line.winfo_reqheight()).pack(side="left")
        self.line.pack(side="bottom", fill="x")
        self.get = ui.Button(self, "", self._newer, WIDE, 34, tell=self.tell)
        self.ask = self._question()
        self.back = ui.Button(self, "", lambda: self.show(self.before) or self.refresh(), WIDE + 16, 34, "quiet", 15, left=8)
        self.body = tk.Frame(self, bg=ui.BG)
        self.body.pack(fill="both", expand=True)
        self.pages = {"Home": self._home(), "Account": self._account(), "Settings": self._settings(), NIGHT: self._night(),
                      GUIDE: self._nights(), "Log": self._log(), "Help": self._help()}
        for options in (self.options, self.own_options):       # else Roblox gets the keyboard in the middle of a number
            options.field.entry.bind("<Key>", lambda e: e.char and self.runner.hands.yours())       # F1 has none
        self.bind("<MouseWheel>", lambda e: self.page in self.columns and
                  self.columns[self.page].wheel(e.delta / (6 if ui.MAC else 120)))

    watching = None                                      # the window that shows what it sees, once it was opened

    def _watch(self):
        if self.watching is None or not self.watching.winfo_exists():
            self.watching = watch.Watch(self, self.runner)
            self.watching.come()
        self.watching.lift()

    def _key(self, does):
        """What an F key does. That comes from another thread, and a mistake would be the end of it."""
        try:
            does()
        except Exception as ex:
            self.runner.failed("key", ex)

    def log(self, who, text):
        self.said.put((who, text))
        self.reports.heard(who, text)

    def _question(self):
        """Asked once, above the last line: may it report what goes wrong?"""
        ask = tk.Frame(self, bg=ui.BG)
        ui.label(ask, "Tell the maker when something goes wrong? That sends the log, without your account names, and pictures "
                 "of the game.", size=12, wraplength=px(WIDE), justify="left").pack(anchor="w", pady=(0, px(8)))
        for name, yes in (("Yes", True), ("No", False)):
            self.controls[name] = ui.Button(ask, name, lambda yes=yes: self._may_report(yes), (WIDE - 8) // 2, 30, tell=self.tell)
            self.controls[name].pack(side="left", padx=(0, px(8) if yes else 0))
        if reports.ADDRESS and self.cfg["reports"] is None:
            ask.pack(side="bottom", after=self.foot, padx=px(EDGE), pady=(0, px(4)))
        return ask

    def _may_report(self, yes):
        self.ask.pack_forget()
        self.options._set("reports", yes)

    def place_for(self, area, frame):
        """Along the right edge of the screen, from the top down. frame: how thick the window's border and title are."""
        self.update_idletasks()
        left, top, right, bottom = area
        wide, (border, title) = px(WIDE + 2 * EDGE), frame
        return f"{wide}x{bottom - top - title}+{right - wide - border}+{top}"

    def _dock(self):
        """Once more when the real border is known."""
        if self.winfo_viewable():
            self.geometry(self.place_for(system.work_area(),
                                         (self.winfo_rootx() - self.winfo_x(), self.winfo_rooty() - self.winfo_y())))

    def show(self, name, before="Home"):
        """before: the page that the way back leads to."""
        self.page, self.before, self.mail = name, before, ""
        for page in self.pages.values():
            page.pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        if name == "Log":
            self.log_box.yview_moveto(1)                 # what has happened last is at its end
        if name == "Home":
            self.back.pack_forget()
            self.nav.pack(side="bottom", before=self.foot, pady=(0, px(8)))
        else:
            if name in self.columns:
                self.columns[name].yview_moveto(0)       # it begins at its top, wherever you left it the last time
            self.nav.pack_forget()
            self.back.set(text=f"‹  {name}")
            self.back.pack(before=self.body, pady=(0, px(6)))

    def _column(self, name):
        """A page, and where its controls go. They don't all fit on a small screen, so the wheel scrolls them."""
        page = tk.Frame(self.body, bg=ui.BG)
        self.columns[name] = column = ui.Column(page, WIDE)
        column.pack(fill="y", expand=True, anchor="w", padx=px(EDGE))
        return page, column.inside

    # ---- the accounts
    def _home(self):
        page = tk.Frame(self.body, bg=ui.BG)
        self.controls["night to play"] = night_line(page, lambda: self._its_night(self.only) if self.only else self._choose(self.cfg), self.tell)
        self.controls["night to play"].pack(anchor="w", padx=px(EDGE), pady=(0, px(6)))
        self.column = self.columns["Home"] = ui.Column(page)
        self.column.pack(fill="both", expand=True, padx=(px(EDGE - 8), px(EDGE)))
        self.nobody = ui.label(self.column.inside, "No Roblox window open", colour=ui.DIM)
        self.nobody.pack(anchor="w", padx=px(8), pady=(px(7), 0))
        self.hint = ui.label(self.column.inside, size=12, wraplength=px(WIDE), justify="left")
        self.hint.pack(anchor="w", padx=px(8), pady=px(7))
        return page

    def _show_accounts(self, bots):
        """A line for each Roblox window: whose it is, what it is doing, and whether it plays."""
        r = self.runner
        if list(self.accounts) != list(bots):
            for row in self.accounts.values():
                row.destroy()
            self.accounts = {hwnd: ui.Switch(self.column.inside, "", lambda hwnd=hwnd: self._plays(hwnd), WIDE + 16,
                                             hwnd in r.chosen, 44, 8, lambda hwnd=hwnd: self._open(hwnd), tell=self.tell,
                                             note="The switch lets it play. The name opens its page, with its own settings and its window.")
                             for hwnd in bots}
            for row in self.accounts.values():
                row.pack(anchor="w", before=self.hint)
            if bots:
                self.nobody.pack_forget()
            else:
                self.nobody.pack(anchor="w", padx=px(8), pady=(px(7), 0), before=self.hint)
            self.update_idletasks()
            self.column.measure()
        for hwnd, b in bots.items():
            row, plays = self.accounts[hwnd], hwnd in r.chosen
            line = doing(b, row.fits)
            if plays and r.running and b.screen == "lobby" and not b.odd_font and not b.on_its_way():
                line = "Walk into an elevator"
            elif plays and r.running and b.screen != "hidden" and not line.startswith((*NEEDS_YOU, "Waits")):
                line = trouble(b) or line
            row.set(text=b.name, below=line, on=plays, dim=not plays, busy=hwnd == r.acting,
                    alarm=plays and (b.screen == "hidden" or line.startswith(NEEDS_YOU)))
        needs = [(row.text, row.below) for row in self.accounts.values() if row.alarm]
        step = "" if self.trouble else next_step(list(bots.values()), r.chosen, r.running, needs)            # nothing else helps then
        colour = ui.AMBER if r.running else ui.DIM
        if (step, colour) != (self.hint["text"], self.nobody["fg"]):
            self.hint.configure(text=step), self.nobody.configure(fg=colour)

    def _plays(self, hwnd):
        self.runner.play(hwnd, hwnd not in self.runner.chosen)
        self.refresh()

    # ---- one account
    def _account(self):
        page, side = self._column("Account")
        self.did = ui.label(side, colour=ui.DIM, justify="left")
        self.did.pack(anchor="w", pady=(px(2), px(10)))
        self.which = ui.Link(side, "Show its window", self._which, WIDE, 36, tell=self.tell, note="Brings the Roblox window of this account to the front.")
        self.which.pack(anchor="w")
        self.own = ui.Switch(side, "Own settings", self._own, WIDE, h=36, tell=self.tell,
                             note="Off: this account plays the same as the others.")
        self.own.pack(anchor="w")
        self.why_own = ui.label(side, OWN, 12, ui.DIM, wraplength=px(WIDE), justify="left")
        self.own_options = Options(side, self.tell, self._changed, self._choose)
        return page

    def _open(self, hwnd):
        self.account = hwnd
        self.show("Account")
        self.refresh()

    def _which(self):
        bot = self.runner.bots.get(self.account)
        if bot:
            system.focus(bot.win.hwnd)

    def _own(self):
        self.runner.own(self.account, not self.own.on)
        self.refresh()

    def _show_account(self, b):
        self.back.set(text=f"‹  {b.name}")
        self.did.configure(text=details(b, bool(self.cfg["discord"] and self.cfg["bot_key"])))
        own = bool(b.own.get("own"))
        self.own.set(on=own)
        if own:
            self.own_options.show(b.own)
        if own != bool(self.own_options.winfo_manager()):
            self.own_options.pack(anchor="w", pady=(px(8), 0)) if own else self.own_options.pack_forget()
        if own == bool(self.why_own.winfo_manager()):
            self.why_own.pack_forget() if own else self.why_own.pack(anchor="w", pady=px(6))

    # ---- the settings
    def _settings(self):
        page, side = self._column("Settings")
        self.options = Options(side, self.tell, self._changed)
        self.options.pack(anchor="w")
        self.controls.update(self.options.controls)
        self.wave = self.options.wave
        for name, text, command, note in (
                ("several", "Several Roblox windows", lambda: self.options._set("several", not self.cfg["several"]),
                 "Lets more than one Roblox run at a time, one for each account."),
                ("all_windows", "New windows play too", lambda: self.runner.play_all(not self.cfg["all_windows"]) or
                 self.refresh(), "Every Roblox window plays, also those you open later."),
                *([("from_screen", "Stop white flashes", lambda: self.options._set("from_screen", not self.cfg["from_screen"]), FLASHES)]
                  if not ui.MAC else []),
                ("updates", UPDATES[0], lambda: self.options._set("updates", not self.cfg["updates"]), UPDATES[1]),
                *([("reports", "Report problems", lambda: self._may_report(not self.cfg["reports"]), REPORTS)]
                  if reports.ADDRESS else [])):
            self.controls[name] = ui.Switch(side, text, command, WIDE, h=36, note=note, tell=self.tell)
            self.controls[name].pack(anchor="w")
        self._discord(side)
        self.menu[GUIDE] = ui.Link(side, GUIDE, lambda: self.show(GUIDE, before="Settings"), WIDE, 36, tell=self.tell)
        self.controls["watch"] = ui.Link(side, watch.NAME, self._watch, WIDE, 36, tell=self.tell, note="Opens a window with the game and what this makes out of it.")
        for link in (self.menu[GUIDE], self.controls["watch"]):
            link.pack(anchor="w")
        ui.label(side, f"Version {__version__}", colour=ui.DIM).pack(anchor="w", pady=px(10))
        return page

    def _discord(self, side):
        """What the bot tells you there, and below that the link to it, as long as it does."""
        ui.label(side, "Discord bot", colour=ui.DIM).pack(anchor="w", pady=(px(4), px(6)))
        self.discord = tk.Frame(side, bg=ui.BG)
        self.discord.pack(anchor="w")
        self.options._one_of(self.discord, "discord", DISCORD)
        self.controls.update(self.options.controls)
        self.linked = tk.Frame(side, bg=ui.BG)
        self.controls["link"] = ui.Button(self.linked, "Link", self._link, (WIDE - 8) // 2, 30, tell=self.tell)
        self.controls["link"].pack(anchor="w", pady=(0, px(6)))
        self.about_link = ui.label(self.linked, size=12, colour=ui.DIM, wraplength=px(WIDE), justify="left")
        self.about_link.pack(anchor="w", pady=(0, px(6)))

    def _link(self):
        """Gets a code. As long as nobody has typed that it copies it, and after that it ends the link."""
        if self.cfg["bot_key"]:
            self.posts.unlink()
        elif self.posts.code:
            self.clipboard_clear()
            self.clipboard_append(self.posts.code)
        elif not self.posts.trying:
            self.posts.link()
        self.refresh()

    def _show_discord(self):
        for value in posts.POSTS:
            self.controls[f"discord {value}"].set(look="picked" if self.cfg["discord"] == value else "plain")
        there = self.cfg["discord"] in posts.POSTS[1:]
        if there != bool(self.linked.winfo_manager()):
            self.linked.pack(anchor="w", after=self.discord) if there else self.linked.pack_forget()
        self.controls["link"].set(text="Unlink" if self.cfg["bot_key"] else "Copy code" if self.posts.code else "Link")
        if self.about_link["text"] != self.posts.says():
            self.about_link.configure(text=self.posts.says())

    def _night(self):
        page, side = self._column(NIGHT)
        self.night = Night(side, self.tell, self._changed, self._its_night)
        self.night.pack(anchor="w")
        return page

    def _choose(self, cfg):
        """Opens the page with the night that is in these settings."""
        self.night.show(cfg)
        self.show(NIGHT, before=self.page)

    only = None                                          # the window of the only account, if it has settings of its own

    def _its_night(self, hwnd):
        """Opens the page with the night of an account that has settings of its own. From there the way back leads to those."""
        self.account = hwnd
        self.night.show(self.runner.bots[hwnd].own)
        self.show(NIGHT, before="Account")
        self.refresh()

    def _changed(self):
        config.save(self.cfg)
        self.refresh()

    def tell(self, note):
        """What the control under the cursor does."""
        self.note = note
        self._say()

    def _say(self):
        """The text at the bottom: that, or what needs you, or why it waits, or for a few seconds what just happened."""
        r, news = self.runner, self.last if time.monotonic() - self.last_at < 10 else ""
        trouble = (self.trouble or (BLOCKED if self.blocked else "") or (LOCKED if r.several is False else "")
                   or (NOBODY if r.running and r.bots and not r.chosen else ""))
        waits = r.running and r.hands.waits()
        text, colour = ((self.note, ui.TEXT) if self.note else (trouble, ui.AMBER) if trouble else
                        (waits, ui.TEXT) if waits else (news, ui.DIM))
        if (text, colour) != (self.line["text"], self.line["fg"]):
            self.line.configure(text=text, fg=colour)

    # ---- nights, log and help
    def _text(self, **more):
        page = tk.Frame(self.body, bg=ui.BG)
        text = tk.Text(page, bg=ui.BG, fg=ui.TEXT, bd=0, highlightthickness=0, wrap="word", font=ui.font(13), width=1,
                       height=1, padx=0, pady=0, spacing1=px(4), selectbackground="#2B4A70", insertwidth=0, cursor="arrow",
                       **more)
        text.pack(fill="both", expand=True, padx=px(EDGE))
        text.tag_configure("head", font=ui.font(15, True), spacing1=px(20), spacing3=px(2))
        text.tag_configure("first", spacing1=0)
        text.tag_configure("dim", foreground=ui.DIM, font=ui.font(12))
        text.tag_configure("bold", font=ui.font(13, True))
        ui.mark(text)
        return page, text

    def _nights(self):
        path = ASSETS.parent / "data" / "nights.json"
        games, endless = guide(json.loads(path.read_text(encoding="utf-8")) if path.exists() else {})
        page, text = self._text(tabs=(px(18), px(WIDE - 2), "right"))
        text.insert("end", "What each night pays, and the units that won it most often. You don't need those units.\n", "dim")
        text.tag_configure("below", foreground=ui.DIM, font=ui.font(12), lmargin1=px(18), lmargin2=px(18), spacing1=0)
        text.tag_configure("wave", tabs=(px(30), px(WIDE - 2), "right"), lmargin2=px(30))
        for name, nights in games:
            text.insert("end", name + "\n", "head")
            for night, boss, win, pays, won in nights:
                text.insert("end", f"{night}\t", "dim", f"{boss}\t{win}\n", "", pays + "\n", "below",
                            won and won + "\n", "below")
        if endless:
            text.insert("end", "Endless\n", "head")
            for wave, reward, after in endless:
                text.insert("end", f"{wave}\t{reward}\t{after}\n", "wave")
        text.insert("end", "\nTokens are for Easy, each step up pays 20 more (25 at Christmas). Times are at 1.5x speed.", "dim")
        text.configure(state="disabled")
        return page

    def _log(self):
        page, self.log_box = self._text(state="disabled")
        self.log_box.tag_configure("who", foreground=ui.DIM, font=ui.font(12), spacing1=px(10))
        self.log_box.configure(state="normal")
        self.log_box.insert("end", "".join(line + "\n" for line in self.reports.remember()), "dim")           # from the last time
        self.log_box.configure(state="disabled")
        if reports.ADDRESS:
            send = ui.Button(page, SEND, self._send, WIDE, 34, tell=self.tell,
                             note="Sends the log, without your account names, and pictures of the game to the maker of this.")
            send.pack(side="bottom", before=self.log_box, pady=(px(8), 0))
            self.controls["send"] = send
        return page

    def _send(self):
        """The button under the log."""
        if self.mail != "Sending":
            self.mail = "Sending"
            threading.Thread(target=self._sending, daemon=True).start()

    def _sending(self):
        with self.runner.lock:
            bots = list(self.runner.bots.values())
        bots.sort(key=lambda b: b.win.hwnd not in self.runner.chosen)          # rather one that plays
        self.mail = "Sent" if self.reports.send("sent by hand", bots[0] if bots else None) else "Not sent, try again"

    def _help(self):
        page, text = self._text()
        for i, (head, *lines) in enumerate(HELP):
            text.insert("end", head + "\n", ("head", "first") if not i else "head")
            for line in lines:
                if isinstance(line, tuple):
                    text.insert("end", line[0] + "\n", "bold", line[1] + "\n", "")
                else:
                    text.insert("end", line + "\n")
        text.configure(state="disabled")
        return page

    # ---- keeping up
    def refresh(self):
        """Shows what the runner is up to now."""
        r, on = self.runner, self.controls
        self._update()
        while not self.said.empty():
            who, text = self.said.get()
            self.last, self.last_at = f"{who}: {text}" if who else text, time.monotonic()
            self.log_box.configure(state="normal")
            if self.logged != (who, time.strftime("%H:%M")):
                self.logged = who, time.strftime("%H:%M")
                self.log_box.insert("end", f"{self.logged[1]}  {who}\n", "who")
            self.log_box.insert("end", text + "\n")
            self.log_box.configure(state="disabled")
            self.log_box.see("end")
        self._say()
        on["start"].set(text="Stop" if r.running else "Start", look="red" if r.running else "blue")
        self.options.show(self.cfg)
        for name in ("several", "all_windows", "from_screen", "updates", "reports"):
            if name in on:
                on[name].set(on=bool(self.cfg[name]))
        if "send" in on:
            on["send"].set(text=self.mail or SEND)
        on["several"].set(alarm=r.several is False)
        self._show_discord()
        with r.lock:
            bots = dict(r.bots)
        own = {hwnd: b for hwnd, b in bots.items() if b.own.get("own")}
        self.only = next(iter(own), None) if len(bots) == 1 else None
        on["night to play"].set(below=night_in_words(own[self.only].own if self.only else self.cfg))
        self._show_accounts(bots)
        if "Account" in (self.page, self.before):
            b = bots.get(self.account)
            if b is None:
                self.show("Home")
            elif self.page == NIGHT and not b.own.get("own"):          # once its name is known, other settings can count
                self.show("Account")
        if self.page == NIGHT:
            self.night.show(bots[self.account].own if self.before == "Account" else self.cfg)
            self.night.but({} if self.before == "Account" else own)
        elif self.page == "Account":
            self._show_account(bots[self.account])
        self._ask_about_it()

    # ---- a newer version
    def say_updated(self):
        """What became of the last update. That isn't saved here: with a full disk the app wouldn't even open."""
        tried = self.cfg["update_tried"]
        if tried == __version__:
            self.cfg["update_tried"] = ""
            self.log("", f"this is version {__version__} now")
        elif updates.number(tried) > updates.number(__version__):
            self.log("", f"version {tried} could not go in")

    def _update(self):
        """A newer version that is here since the last time goes in as soon as the app is open. After that you may be picking
        a night, and it would miss that: then it asks you, and there is a button."""
        u = self.updates
        if u.going or not self.cfg["updates"]:
            return
        if u.ready and u.waited:
            u.waited = False
            if not self.runner.running and time.monotonic() - self.opened < OPENING_S:
                return self._put_in()
        text = f"Update to {u.ready[0]}" if u.ready else f"Get version {u.by_hand}" if u.by_hand else ""
        if text != self.get.text:
            self.get.set(text=text, note="Puts it in now. Otherwise that happens the next time you open this." if u.ready else
                         "There is a newer version. This opens the page with the download.")
            self.get.pack(side="bottom", after=self.foot, padx=px(EDGE), pady=(0, px(4)))
            config.save(self.cfg)                        # what it got, or that it doesn't work here

    def _ask_about_it(self):
        """The small window. Not while it plays: the clicks for the game would land on it."""
        u, plays = self.updates, self.runner.running
        version = u.ready[0] if u.ready else u.by_hand or u.coming
        self.wanted = self.wanted and not plays and not u.by_hand
        if self.wanted and u.ready and not u.going:
            self._put_in()
        if not version or plays or version == self.later or not self.cfg["updates"] or u.going and not self.news:
            if self.news:
                self.news.destroy()
                self.news = None
            return
        if not self.news and not system.undisturbed():   # it comes as soon as you look at the app again
            return
        new = self.news or News(self, self._answer)
        if u.going:
            new.say(f"Updating to {version}", "This opens again by itself in a few seconds.", no=False)
        elif self.wanted:
            new.say(f"Downloading {version}", "It goes in as soon as it is here.")
        elif u.by_hand:
            new.say(f"FNTD Looter {version} is out", "This opens the page with the download.", "Download")
        else:
            new.say(f"FNTD Looter {version} is out", "It takes a few seconds, then this opens again. With Later it goes in "
                    "the next time you open this.", "Update now")
        if new is not self.news:
            self.news = new
            new.come()

    def _answer(self, yes):
        """A button of the small window."""
        u = self.updates
        if self.runner.running:                          # that click was for the game
            return
        if yes and not u.by_hand:
            self.wanted = True
        else:
            self.wanted, self.later = False, u.ready[0] if u.ready else u.by_hand or u.coming
            if yes:
                webbrowser.open(updates.PAGE)

    def _newer(self):
        """The button."""
        if self.updates.by_hand:
            webbrowser.open(updates.PAGE)
        elif not self.updates.going:
            self._put_in()

    def _put_in(self):
        version = self.updates.ready[0]
        self.cfg["update_tried"] = version               # also when it goes wrong: once is enough
        self.log("", f"version {version} goes in now, then this opens again by itself")
        self.updates.go()

    def _tick(self):
        if self.updates.there:                           # it waits for this one to close
            return self._close()
        try:
            self._watch_file()
            self.refresh()
            self.posts.look()
        except Exception as ex:                          # otherwise the window would stand still from now on
            self.runner.failed("window", ex)
        self.after(300, self._tick)

    def _watch_file(self):
        """Once a minute. Some minutes can pass until a virus scanner has made up its mind, and all that is already open goes on."""
        if not self.blocked and time.monotonic() - self.tried_at >= 60:
            self.tried_at, self.blocked = time.monotonic(), updates.blocked()
            if self.blocked:
                self.log("", BLOCKED)
                self.runner.wrong("a virus scanner blocks the app")

    def report_callback_exception(self, kind, ex, where):
        """A mistake in what a button does. Tk would only print it, and nobody sees that."""
        self.runner.failed("button", ex)

    def _close(self):
        self.closed = self.runner.stop_flag = True
        self.runner.running = False                      # so it lets go of the keys with which it walks through the lobby
        try:
            for options in (self.options, self.own_options):       # a wave you have just typed
                options._take_wave()
            config.save(self.cfg)
            self.reports.keep()
        finally:                                         # also with a full disk
            if self.runner.is_alive():
                self.runner.join(1)
            self.destroy()


def selftest():
    """--selftest: load everything, read every Roblox window once, write selftest.txt and a picture of what it saw
    in each, exit (no window)."""
    from looter.vision import MoneyReader, Templates
    T, M, lines = Templates(), MoneyReader(), []
    config.HOME.mkdir(parents=True, exist_ok=True)
    lines.append(f"templates {len([T._tpl(name) for name in T.meta])}, glyphs {len(M.labels)}, nights file {(ASSETS.parent / 'data' / 'nights.json').exists()}")
    for w in system.roblox_windows():
        img = system.grab(w)
        if img is not None:
            lines.append(f"{w.hwnd:x} {img.shape[1]}x{img.shape[0]} {classify(img, T)[0]} money {M.read(img)}")
            (config.HOME / f"selftest_{w.hwnd:x}.png").write_bytes(cv2.imencode(".png", img)[1])
    missing = system.to_allow()
    if missing:
        lines.append(allow_line(missing))
    (config.HOME / "selftest.txt").write_text("\n".join(lines), encoding="utf-8")
    sys.exit(0)


def check():
    """--check: does this version run on this computer? The one it is about to replace asks that, and only the exit code
    answers. It does what happens when the app is opened, and looks at a picture, but shows and touches nothing."""
    try:
        start()
        window = App(looks=False)
        window.update()
        bot = Bot(None, window.cfg, window.log)
        good = classify(load(ASSETS / "icon.png"), bot.T)[0] == "loading"
        system.hotkeys({}), updates.trusted()            # these need parts that come with the app
        window.destroy()
    except Exception:
        good = False
    sys.stdout and sys.stdout.flush()
    os._exit(0 if good else 1)


def start():
    system.share_the_processor()
    cv2.setNumThreads(1)                                 # more take half as much again of the processor and aren't faster


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    if "--check" in sys.argv:
        check()
    updated = "--updated" in sys.argv
    if updated:                                          # now the version before closes
        updates.say_here()
    if not system.already_running(NAME, wait=120 if updated else 0):        # the installer counts as one until it is through
        start()
        App().mainloop()
