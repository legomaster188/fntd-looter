"""FNTD Looter 2: a screen-reading macro for Five Nights TD Legacy.
F1 start/stop  ·  F6 mark (a spot in a match, or a night-pick click)  ·  F7 clear marks"""
import json
import queue
import time
import tkinter as tk

import customtkinter as ctk
import keyboard

from looter import config
from looter.vision import ASSETS
from looter.runner import Runner

ctk.set_appearance_mode("dark")
DIM = "#8a8f98"
HELP = (
    "Start a night yourself (walk into an elevator, pick it), then press F1.\n"
    "It places units where their preview turns green, nearest the path it sees enemies walk,\n"
    "upgrades with E, sets 1.5x and presses Play Again.\n\n"
    "F6 in a match: mark the spot under the cursor for this map (used first).\n"
    "F6 on the night-pick screens: record your clicks once (game, night, difficulty, play);\n"
    "after a Play Again it repeats them. F7 clears what F6 recorded on that screen.\n"
    "Move the mouse yourself and it waits 5 seconds. It never sells (X)."
)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("FNTD Looter 2")
        self.geometry("760x620")
        self.cfg = config.load()
        self.logq = queue.Queue()
        self.runner = Runner(self.cfg, lambda who, msg: self.logq.put((who, msg)))
        self.win_vars = {}
        self.nights = self._load_nights()
        self._build()
        self.runner.start()
        keyboard.add_hotkey("f1", self.runner.toggle)
        keyboard.add_hotkey("f6", self.runner.mark)
        keyboard.add_hotkey("f7", self.runner.clear)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(300, self._tick)

    # ---- layout
    def _build(self):
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 6))
        self.start_btn = ctk.CTkButton(top, text="Start (F1)", width=120, command=self.runner.toggle)
        self.start_btn.pack(side="left")
        self.state_lbl = ctk.CTkLabel(top, text="stopped", text_color=DIM)
        self.state_lbl.pack(side="left", padx=12)
        ctk.CTkButton(top, text="Help", width=60, fg_color="#333", command=self._help).pack(side="right")

        mid = ctk.CTkFrame(self, fg_color="transparent")
        mid.pack(fill="x", padx=14)
        left = ctk.CTkFrame(mid)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        ctk.CTkLabel(left, text="Roblox windows", anchor="w").pack(fill="x", padx=10, pady=(8, 0))
        self.win_box = ctk.CTkFrame(left, fg_color="transparent")
        self.win_box.pack(fill="both", expand=True, padx=10, pady=6)

        right = ctk.CTkFrame(mid)
        right.pack(side="left", fill="y")
        ctk.CTkLabel(right, text="Hotbar slots to use", anchor="w").pack(fill="x", padx=10, pady=(8, 0))
        row = ctk.CTkFrame(right, fg_color="transparent")
        row.pack(padx=10, pady=4)
        self.slot_vars = {}
        for k in "123456":
            v = tk.BooleanVar(value=k in self.cfg["slots"])
            ctk.CTkCheckBox(row, text=k, variable=v, width=40, command=self._save_opts).pack(side="left")
            self.slot_vars[k] = v
        self.up_var = tk.BooleanVar(value=self.cfg["upgrade"])
        self.speed_var = tk.BooleanVar(value=self.cfg["speed"])
        ctk.CTkSwitch(right, text="Upgrade units", variable=self.up_var, command=self._save_opts).pack(anchor="w", padx=10, pady=2)
        ctk.CTkSwitch(right, text="1.5x speed", variable=self.speed_var, command=self._save_opts).pack(anchor="w", padx=10, pady=(2, 8))
        self.marks_lbl = ctk.CTkLabel(right, text="", text_color=DIM, justify="left", anchor="w")
        self.marks_lbl.pack(fill="x", padx=10, pady=(0, 8))

        guide = ctk.CTkFrame(self)
        guide.pack(fill="x", padx=14, pady=6)
        head = ctk.CTkFrame(guide, fg_color="transparent")
        head.pack(fill="x", padx=10, pady=(8, 0))
        ctk.CTkLabel(head, text="Night guide").pack(side="left")
        names = [self._night_name(n) for n in self.nights.get("nights", [])] or ["(no data)"]
        self.night_menu = ctk.CTkOptionMenu(head, values=names, width=260, command=self._show_night)
        self.night_menu.pack(side="left", padx=10)
        ctk.CTkLabel(head, text=f"from logged wins, {self.nights.get('built', '?')}", text_color=DIM).pack(side="right")
        self.night_lbl = ctk.CTkLabel(guide, text="", justify="left", anchor="w")
        self.night_lbl.pack(fill="x", padx=10, pady=8)
        self._show_night(names[0])

        self.log_box = ctk.CTkTextbox(self, height=180)
        self.log_box.pack(fill="both", expand=True, padx=14, pady=(6, 12))
        self.log_box.configure(state="disabled")

    # ---- night guide
    def _load_nights(self):
        p = ASSETS.parent / "data" / "nights.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    @staticmethod
    def _night_name(n):
        return f"Game {n['game']} night {n['night']}: {n['boss']}"

    def _show_night(self, name):
        n = next((n for n in self.nights.get("nights", []) if self._night_name(n) == name), None)
        if not n:
            self.night_lbl.configure(text="")
            return
        lines = [f"{n['waves']} waves, start cash ${n['start_cash']:,}, Easy pays {n['tokens'].get('Easy', '?')} tokens"]
        if n.get("secs_fast"):
            tph = n.get("tokens_per_hour") or {}
            lines.append(f"median win {n['secs_fast'] / 60:.1f} min at 1.5x ({n['secs_slow'] / 60:.1f} at 1x), "
                         f"~{tph.get('fast', '?')} tokens/hour, {n['wins_logged']:,} wins logged")
        else:
            lines.append("not measured yet")
        for s in n.get("setups", [])[:3]:
            units = ", ".join(f"{u['count']}x {u['name']}" for u in s["units"])
            lines.append(f"  won with {units}  ({s['wins']} wins, {s['secs_fast'] / 60:.1f} min)")
        self.night_lbl.configure(text="\n".join(lines))

    # ---- options
    def _save_opts(self):
        self.cfg["slots"] = [k for k, v in self.slot_vars.items() if v.get()]
        self.cfg["upgrade"] = self.up_var.get()
        self.cfg["speed"] = self.speed_var.get()
        config.save(self.cfg)

    def _help(self):
        top = ctk.CTkToplevel(self)
        top.title("How it works")
        ctk.CTkLabel(top, text=HELP, justify="left").pack(padx=16, pady=16)

    # ---- refresh
    def _tick(self):
        while not self.logq.empty():
            who, msg = self.logq.get()
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"{time.strftime('%H:%M:%S')} {who + ' ' if who else ''}{msg}\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        r = self.runner
        self.start_btn.configure(text="Stop (F1)" if r.running else "Start (F1)")
        self.state_lbl.configure(text="running" if r.running else "stopped")
        with r.lock:
            bots = dict(r.bots)
        for hwnd in list(self.win_vars):
            if hwnd not in bots:
                self.win_vars.pop(hwnd)[1].destroy()
        for hwnd, b in bots.items():
            if hwnd not in self.win_vars:
                v = tk.BooleanVar(value=hwnd in r.chosen)
                cb = ctk.CTkCheckBox(self.win_box, text="", variable=v, command=self._chosen)
                cb.pack(anchor="w", pady=1)
                self.win_vars[hwnd] = (v, cb)
            st = b.stats
            units = len(b.match.units) if b.match else 0
            self.win_vars[hwnd][1].configure(
                text=f"{b.name}  {b.screen:<8}  units {units}  {st['wins']}W {st['losses']}L  "
                     f"placed {st['placed']}  upgrades {st['upgrades']}")
        self.marks_lbl.configure(text=f"night-pick clicks: {len(self.cfg['vote_steps'])}\n"
                                      f"maps with marked spots: {len(self.cfg['maps'])}")
        self.after(400, self._tick)

    def _chosen(self):
        self.runner.set_chosen([h for h, (v, _) in self.win_vars.items() if v.get()])

    def _close(self):
        self.runner.stop_flag = True
        config.save(self.cfg)
        self.destroy()


def selftest():
    """--selftest: load everything, read every Roblox window once, write selftest.txt, exit (no window)."""
    import sys
    from looter import capture
    from looter.bot import classify
    from looter.vision import MoneyReader, Templates
    T, M, lines = Templates(), MoneyReader(), []
    lines.append(f"templates {len(T.meta)}, glyphs {len(M.labels)}, nights file {(ASSETS.parent / 'data' / 'nights.json').exists()}")
    for w in capture.roblox_windows():
        img = capture.grab(w)
        if img is not None:
            lines.append(f"{w.hwnd:x} {img.shape[1]}x{img.shape[0]} {classify(img, T)[0]} money {M.read(img)}")
    (config.HOME / "selftest.txt").write_text("\n".join(lines), encoding="utf-8")
    sys.exit(0)


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        selftest()
    App().mainloop()
