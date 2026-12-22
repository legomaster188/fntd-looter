"""One Roblox window's player: looks at its frames (in the background), works out which screen
it is on, and when it is its turn with the mouse, does the next thing a player would do.

Match policy (this is how 3,700+ logged nights were won):
  - the first 6 units go down as soon as they can, the dearest affordable one first;
    after that a placement and an upgrade take turns
  - spots: the ones you marked for this map first, then the free spots nearest the enemy path,
    which is learned by watching what moves while the camera stands still
  - a spot is only clicked when the unit's range preview there turns green; a placement or an
    upgrade only counts when the money on the HUD drops
  - 1.5x speed on, "Play Again? YES" at the end, Roblox's Join Event pop-up closed
Never: X (sell), Back To Lobby, Notify Me, anything in a shop."""
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import capture
from .vision import MoneyReader, PathHeat, Templates, preview_verdict, ui_scale

PLAY_AREA = (0.07, 0.19, 0.93, 0.60)   # where spots may go (clear of the HUD, hotbar and unit card)
GRID = (14, 6)                          # candidate spots across x, y
MIN_GAP = 0.055                         # fraction of the width kept between units
FIRST_UNITS = 6
HEAT_WAIT_S = 10.0                      # look at the path this long before the first unit (unless a spot is marked)
SLOT_COOL_S = 6.0
BLIND_TRIES = 3                         # clicks on spots whose preview tint could not be read
END_COOL_S = 6.0
SPEED_COOL_S = 5.0
MAP_MATCH = 22.0                        # mean grey difference under which two maps count as the same


def map_signature(img):
    """A small grey picture of the middle of the screen: tells maps apart for marked spots."""
    h, w = img.shape[:2]
    mid = img[int(h * 0.2):int(h * 0.75), int(w * 0.1):int(w * 0.9)]
    return cv2.resize(cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY), (48, 24), interpolation=cv2.INTER_AREA)


def same_map(a, b) -> float:
    return float(np.abs(np.asarray(a, np.float32) - np.asarray(b, np.float32)).mean())


@dataclass
class Unit:
    fx: float
    fy: float
    slot: str
    level: int = 1
    last_cost: int = 0
    short_at: int = 0          # money it was too little at
    fails: int = 0
    maxed: bool = False


@dataclass
class Slot:
    key: str
    price: int = 0             # learned from the money drop when it was placed
    floor: int = 0             # money it was too little at
    cool_until: float = 0.0
    refused: int = 0           # green clicks that didn't take money: the unit's cap
    capped: bool = False


@dataclass
class Match:
    started: float
    sig: object = None
    heat: PathHeat = field(default_factory=PathHeat)
    units: list = field(default_factory=list)
    slots: dict = field(default_factory=dict)
    bad: set = field(default_factory=set)
    turn: str = "place"


class Bot:
    def __init__(self, win, cfg, log):
        self.win, self.cfg, self.log = win, cfg, log
        self.T = Templates()
        self.money = MoneyReader()
        self.screen, self.since, self.frame, self.hits = "none", time.monotonic(), None, {}
        self.match = None
        self.stats = {"wins": 0, "losses": 0, "placed": 0, "upgrades": 0}
        self.next_at = 0.0
        self.said = set()
        self.end_at = self.speed_at = self.vote_at = 0.0

    @property
    def name(self):
        return f"{self.win.hwnd:x}"

    def say_once(self, key, text):
        if key not in self.said:
            self.said.add(key)
            self.log(self.name, text)

    # ------------------------------------------------------------ looking (no input)
    def observe(self):
        img = capture.grab(self.win)
        if img is None:
            return
        self.frame = img
        screen, hits = classify(img, self.T)
        if screen != self.screen:
            self.screen, self.since = screen, time.monotonic()
            self.said.discard("lobby")
            if screen == "match" and self.match is None:
                self.match = Match(time.monotonic(), sig=map_signature(img))
                self.log(self.name, "match started")
            if screen in ("end", "choose", "votes", "lobby"):
                self.match = None
        self.hits = hits
        if screen == "lobby":
            self.say_once("lobby", "in the lobby: walk into an elevator and pick a night; it takes over from the match")
        if screen == "choose" and not self.cfg.get("vote_steps"):
            self.say_once("novote", "night pick screen: pick it yourself, or record your clicks once with F6 (see Help)")
        if self.match is not None and screen == "match":
            self.match.heat.add(img)

    def wants_hands(self, now) -> bool:
        """True when the next step needs the mouse (the window in front)."""
        if self.frame is None or now < self.next_at:
            return False
        s = self.screen
        if self.hits.get("join_event"):
            return True
        if s == "end":
            return now >= self.end_at
        if s == "choose":
            return bool(self.cfg.get("vote_steps")) and now >= self.vote_at
        if s == "match":
            return True
        return False

    # ------------------------------------------------------------ doing (window in front)
    def act(self, hands, now):
        img = self.frame
        if not hands.focus(self.win.hwnd):
            self.log(self.name, "couldn't bring the window to the front; trying again soon")
            self.next_at = now + 3
            return
        if self.hits.get("join_event"):
            hit = self.hits["join_event"]
            s = ui_scale(img)
            cx, cy = hit.center
            self._click(hands, cx - int(158 * s), cy)      # the pop-up's X, left of its title
            self.log(self.name, "closed the Join Event pop-up")
            self.next_at = now + 1.0
            return
        if self.screen == "end":
            self._end(hands, now)
        elif self.screen == "choose":
            self._vote(hands, now)
        elif self.screen == "match":
            self._play(hands, now)

    def _click(self, hands, x, y):
        cx, cy, _, _ = self.win.client_rect()
        hands.click(cx + x, cy + y)

    def _move(self, hands, x, y):
        cx, cy, _, _ = self.win.client_rect()
        hands.move(cx + x, cy + y)

    def _end(self, hands, now):
        lost = bool(self.hits.get("you_lost"))
        self.stats["losses" if lost else "wins"] += 1
        self.log(self.name, ("lost" if lost else "won") + f" — Play Again ({self.stats['wins']}W / {self.stats['losses']}L)")
        self._click(hands, *self.hits["yes"].center)
        self.end_at = now + END_COOL_S

    def _vote(self, hands, now):
        h, w = self.frame.shape[:2]
        for fx, fy in self.cfg["vote_steps"]:
            self._click(hands, int(fx * w), int(fy * h))
            time.sleep(0.9)
        self.log(self.name, f"voted with your {len(self.cfg['vote_steps'])} recorded clicks")
        self.vote_at = now + 20

    # ---- the match
    def _play(self, hands, now):
        m, img = self.match, self.frame
        if m is None:
            return
        h, w = img.shape[:2]
        sp = self.hits.get("speed")
        if self.cfg.get("speed", True) and sp and sp[0] == "1x" and now >= self.speed_at:
            self._click(hands, *sp[1].center)
            self.speed_at = now + SPEED_COOL_S
            self.log(self.name, "speed 1.5x")
            self.next_at = now + 0.5
            return
        money = self.money.read(img)
        if money is None:
            self.next_at = now + 0.5
            return
        marked = self._marked_spots()
        if not marked and now - m.started < HEAT_WAIT_S and not m.units:
            self.next_at = now + 1.0                   # watching where the enemies walk
            return
        slot = self._pick_slot(money, now)
        up = self._pick_upgrade(money) if self.cfg.get("upgrade", True) else None
        if slot and (not up or len(m.units) < FIRST_UNITS or m.turn == "place"):
            m.turn = "upgrade"
            self._place(hands, slot, money, now, marked)
        elif up:
            m.turn = "place"
            self._upgrade(hands, up, money, now)
        else:
            self.next_at = now + 1.0

    def _slot(self, key):
        m = self.match
        if key not in m.slots:
            m.slots[key] = Slot(key)
        return m.slots[key]

    def _pick_slot(self, money, now):
        """A slot whose price isn't known yet and might be covered (to learn it), else the dearest
        slot the money covers."""
        known, unknown = [], []
        for key in self.cfg.get("slots", ["1", "2", "3", "4", "5"]):
            s = self._slot(key)
            if s.capped or now < s.cool_until:
                continue
            if s.price:
                if s.price <= money:
                    known.append(s)
            elif money > s.floor:
                unknown.append(s)
        if unknown:
            return unknown[0]
        return max(known, key=lambda s: s.price) if known else None

    def _pick_upgrade(self, money):
        best = None
        for u in self.match.units:
            if u.maxed or (u.short_at and money < u.short_at * 1.15):
                continue
            guess = int(u.last_cost * 1.4) if u.last_cost else 0
            if guess > money:
                continue
            if best is None or guess < best[0]:
                best = (guess, u)
        return best[1] if best else None

    def _spots(self, marked):
        """Candidate spots as fractions, best first."""
        m = self.match
        taken = [(u.fx, u.fy) for u in m.units]
        free = lambda p: all(abs(p[0] - a) > MIN_GAP or abs(p[1] - b) > MIN_GAP * 1.6 for a, b in taken)
        out = [p for p in marked if free(p) and p not in m.bad]
        x0, y0, x1, y1 = PLAY_AREA
        grid = [(x0 + (x1 - x0) * (i + 0.5) / GRID[0], y0 + (y1 - y0) * (j + 0.5) / GRID[1])
                for i in range(GRID[0]) for j in range(GRID[1])]
        grid = [p for p in grid if free(p) and p not in m.bad]
        grid.sort(key=lambda p: (-m.heat.score(*p), abs(p[0] - 0.5) + abs(p[1] - 0.4)))   # no heat yet: centre out
        return out + grid

    def _place(self, hands, slot, money, now, marked):
        m, img = self.match, self.frame
        h, w = img.shape[:2]
        s = ui_scale(img)
        spots = self._spots(marked)[:10]
        if not spots:
            self.say_once("nospot", "no free spot left on screen")
            slot.cool_until = now + 20
            return
        px = lambda p: (int(p[0] * w), int(p[1] * h))
        self._move(hands, *px(spots[0]))
        time.sleep(0.12)
        before = capture.grab(self.win)
        hands.key(slot.key)
        time.sleep(0.3)
        tint_seen, blind = False, 0
        for p in spots:
            x, y = px(p)
            self._move(hands, x, y)
            time.sleep(0.18)
            after = capture.grab(self.win)
            v = preview_verdict(before, after, x, y, int(45 * s)) if before is not None and after is not None else None
            if v == "red":
                tint_seen = True
                m.bad.add(p)
                continue
            if v is None:
                # no tint read here (no preview, or one too faint to see): a click costs nothing,
                # and only a money drop counts as a placement
                if blind >= BLIND_TRIES:
                    break
                blind += 1
            else:
                tint_seen = True
            hands.click()
            time.sleep(0.8)
            after_img = capture.grab(self.win)
            m2 = self.money.read(after_img) if after_img is not None else None
            if m2 is not None and m2 < money - 5:
                slot.price = max(slot.price, money - m2)
                slot.refused = 0
                m.units.append(Unit(p[0], p[1], slot.key, last_cost=slot.price))
                self.stats["placed"] += 1
                self.log(self.name, f"placed slot {slot.key} (${slot.price:,}) at {p[0]:.2f},{p[1]:.2f} — {len(m.units)} units")
                self.next_at = now + 0.4
                return
            if v is None:
                continue                                 # a blind click that didn't take: next spot
            slot.refused += 1                            # green, clicked, no money taken: the unit's cap
            if slot.refused >= 2 and slot.price and money >= slot.price:
                slot.capped = True
                self.log(self.name, f"slot {slot.key} is at its limit this match")
            break
        hands.key("Q")                                   # let go of the preview
        if not tint_seen:
            slot.floor = max(slot.floor, money)
        slot.cool_until = now + SLOT_COOL_S
        self.next_at = now + 0.4

    def _upgrade(self, hands, u, money, now):
        h, w = self.frame.shape[:2]
        self._click(hands, int(u.fx * w), int(u.fy * h))
        time.sleep(0.35)
        img = capture.grab(self.win)
        m0 = self.money.read(img) if img is not None else money
        hands.key("E")
        time.sleep(0.45)
        img = capture.grab(self.win)
        m1 = self.money.read(img) if img is not None else None
        hands.key("Q")
        if m0 is not None and m1 is not None and m1 < m0 - 5:
            u.last_cost, u.level, u.short_at, u.fails = m0 - m1, u.level + 1, 0, 0
            self.stats["upgrades"] += 1
            self.log(self.name, f"upgraded slot {u.slot} unit to level {u.level} (${u.last_cost:,})")
        else:
            u.fails += 1
            u.short_at = m0 or money
            if u.fails >= 3 and u.last_cost and (m0 or 0) > u.last_cost * 4:
                u.maxed = True                           # plenty of money and still no upgrade: maxed
        self.next_at = now + 0.4

    def _marked_spots(self):
        """Spots you marked (F6) for the map that looks like this one."""
        m = self.match
        best, pts = MAP_MATCH, []
        for entry in self.cfg.get("maps", []):
            d = same_map(entry["sig"], m.sig)
            if d < best:
                best, pts = d, [tuple(p) for p in entry["spots"]]
        return pts


def classify(img, T):
    """(screen, hits): end / choose / votes / lobby / match / loading, plus the buttons found."""
    hits = {}
    pop = T.find(img, "join_event")
    if pop:
        hits["join_event"] = pop
    yes = T.find(img, "yes")
    if yes:
        hits["yes"] = yes
        lost = T.find(img, "you_lost")
        if lost:
            hits["you_lost"] = lost
        return "end", hits
    for name in ("choose_game", "votes"):
        if T.find(img, name):
            return ("choose" if name == "choose_game" else "votes"), hits
    a, b = T.find(img, "speed_1x"), T.find(img, "speed_15x")
    if a or b:
        hits["speed"] = ("1x", a) if a and (not b or a.score > b.score) else ("1.5x", b)
        return "match", hits
    if T.find(img, "lobby_swords"):
        return "lobby", hits
    return "loading", hits
