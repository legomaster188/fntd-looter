"""The loop: watches every chosen Roblox window in the background and hands the mouse to one
window at a time when it has something to do. Hotkeys: F1 start/stop, F6 mark, F7 clear."""
import ctypes
import threading
import time

from . import capture, config
from .bot import Bot, same_map, MAP_MATCH
from .inputs import Hands, cursor

u32 = ctypes.windll.user32


class Runner(threading.Thread):
    def __init__(self, cfg, log):
        super().__init__(daemon=True)
        self.cfg, self.log = cfg, log
        self.bots = {}                 # hwnd -> Bot
        self.chosen = set(cfg.get("windows") or [])
        self.running = False
        self.stop_flag = False
        self.hands = Hands()
        self.lock = threading.Lock()
        self.last_act = {}
        self.found_at = 0.0

    # ---- windows
    def refresh(self):
        wins = {w.hwnd: w for w in capture.roblox_windows()}
        with self.lock:
            for hwnd in list(self.bots):
                if hwnd not in wins:
                    self.log(f"{hwnd:x}", "window closed")
                    del self.bots[hwnd]
            for hwnd, w in wins.items():
                if hwnd not in self.bots:
                    self.bots[hwnd] = Bot(w, self.cfg, self.log)
            if not self.chosen and len(wins) == 1:
                self.chosen = set(wins)              # one window: just use it
        self.found_at = time.monotonic()

    def set_chosen(self, hwnds):
        self.chosen = set(hwnds)
        self.cfg["windows"] = []                      # hwnds change every launch: not kept

    def toggle(self):
        self.running = not self.running
        self.log("", "started" if self.running else "stopped")

    # ---- the loop
    def run(self):
        while not self.stop_flag:
            now = time.monotonic()
            if now - self.found_at > 5:
                self.refresh()
            with self.lock:
                bots = [b for h, b in self.bots.items() if h in self.chosen]
            for b in bots:
                try:
                    b.observe()
                except Exception as ex:                # a window closing mid-grab
                    self.log(b.name, f"look failed: {type(ex).__name__}: {ex}")
            if self.running and not self.hands.user_active():
                ready = [b for b in bots if b.wants_hands(time.monotonic())]
                if ready:
                    b = min(ready, key=lambda b: self.last_act.get(b.win.hwnd, 0))
                    self.last_act[b.win.hwnd] = time.monotonic()
                    try:
                        b.act(self.hands, time.monotonic())
                    except Exception as ex:
                        self.log(b.name, f"step failed: {type(ex).__name__}: {ex}")
                        b.next_at = time.monotonic() + 2
            time.sleep(0.15 if self.running else 0.5)

    # ---- F6 / F7: marking
    def _fg_bot(self):
        fg = u32.GetForegroundWindow()
        with self.lock:
            return self.bots.get(fg)

    def mark(self):
        b = self._fg_bot()
        if b is None or b.frame is None:
            self.log("", "F6: click into a Roblox window first")
            return
        x, y, w, h = b.win.client_rect()
        cx, cy = cursor()
        fx, fy = round((cx - x) / max(1, w), 4), round((cy - y) / max(1, h), 4)
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            self.log(b.name, "F6: the cursor is outside the window")
            return
        if b.screen == "match" and b.match is not None:
            entry = self._map_entry(b, create=True)
            entry["spots"].append([fx, fy])
            self.log(b.name, f"marked spot {len(entry['spots'])} for this map ({fx:.2f}, {fy:.2f})")
        else:
            self.cfg["vote_steps"].append([fx, fy])
            self.log(b.name, f"night pick click {len(self.cfg['vote_steps'])} recorded ({fx:.2f}, {fy:.2f})")
        config.save(self.cfg)

    def clear(self):
        b = self._fg_bot()
        if b is not None and b.screen == "match" and b.match is not None:
            entry = self._map_entry(b, create=False)
            if entry:
                self.cfg["maps"].remove(entry)
            self.log(b.name, "cleared the marked spots for this map")
        else:
            self.cfg["vote_steps"] = []
            self.log("", "cleared the recorded night pick clicks")
        config.save(self.cfg)

    def _map_entry(self, b, create):
        best, entry = MAP_MATCH, None
        for e in self.cfg["maps"]:
            d = same_map(e["sig"], b.match.sig)
            if d < best:
                best, entry = d, e
        if entry is None and create:
            entry = {"sig": b.match.sig.tolist(), "spots": []}
            self.cfg["maps"].append(entry)
        return entry
