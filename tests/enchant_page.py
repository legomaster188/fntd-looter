"""The page where a unit gets an enchant, drawn like the real one, with what a click on it does. A click on ENCHANT costs one of your Souls.
Right beside it Souls are sold for Robux, so whatever else gets clicked on is noted."""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import vision  # noqa: E402

LOBBY = cv2.imread(str(ROOT / "tests" / "screens" / "lobby_1.jpg"))
UNITS = {name: LOBBY[y:y + 88, x:x + 88] for name, (x, y) in {"Puppet": (300, 300), "Paperpals": (700, 200), "Endo 02": (500, 420)}.items()}
SHAPES = {**dict(zip(vision.LETTERS, vision.DOTS)), " ": np.zeros((8, 8), np.float32)}
for _letter, _rows in {"'": "3030200000000000", "!": "1818181818001800", ".": "0000000000181800", "?": "7cc60c1818001800", "+": "0018187e18180000",
                       "$": "107cd07c16fc1000", "%": "62640810264600" + "00", "=": "00007e007e000000", ",": "0000000000181830"}.items():
    SHAPES[_letter] = np.unpackbits(np.frombuffer(bytes.fromhex(_rows), np.uint8)).reshape(8, 8).astype(np.float32)
# the colours of the names, from the first letter to the last one
COLOURS = {"Damage": ((60, 60, 235), (120, 120, 240)), "Range": ((235, 110, 70), (235, 205, 120)), "Speed": ((30, 190, 255), (60, 230, 255)),
           "Boss": ((235, 45, 160), (245, 90, 220)), "Withered": ((190, 150, 235), (45, 30, 130)), "Puppet's": ((250, 90, 80), (240, 70, 190)),
           "Shadow": ((150, 120, 110), (240, 60, 230)), "None": ((235, 235, 235), (255, 255, 255))}
RARE = "Withered", "Boss Killer", "Puppet's Nightmare", "Shadow"          # before one of these is rolled away the game asks
WHITE, GREEN, RED, GOLD, BLUE = (255, 255, 255), (20, 250, 20), (12, 12, 245), (40, 180, 255), (250, 160, 25)


def write(img, text, x, y, size, colours, right=False):
    """A line with its middle at (x, y), or with its end at x, `size` pixels a letter."""
    dots = np.hstack([SHAPES[letter] for letter in text])
    wide, high = max(1, round(size * len(text))), max(1, round(size))
    mask = cv2.resize(np.kron(dots, np.ones((8, 8), np.float32)), (wide, high), interpolation=cv2.INTER_AREA)[..., None]
    first, last = (np.float32(c) for c in (colours if isinstance(colours[0], tuple) else (colours, colours)))
    colour = first + (last - first) * np.linspace(0, 1, wide, dtype=np.float32)[None, :, None]
    x0, y0 = round(x - (wide if right else wide / 2)), round(y - high / 2)
    place = img[max(0, y0):y0 + high, max(0, x0):x0 + wide]
    mask, colour = (part[max(0, -y0):, max(0, -x0):][:place.shape[0], :place.shape[1]] for part in (mask, np.broadcast_to(colour, (high, wide, 3))))
    place[:] = (place * (1 - mask) + colour * mask).astype(np.uint8)


class Enchants:
    """The page, and what clicks do there. comes: what the next rolls bring, and from then on it is Damage I."""
    IGNORES_S, SURE_S, GROWS_S, SAYS_S = 1.0, 0.8, 0.2, 1.0        # after a press ENCHANT is dead for so long, and YES after the question comes

    def __init__(self, size=(1280, 720), has="None", souls=50, comes=(), unit="Puppet", old=False, lag=0.3, deaf=(), wide=1.0, lines=1, at=0.0,
                 point=0.0, hand=False, stays=False):
        """old: how it looked before Christmas, a bit higher up. lag: until the server has answered, one for all or one for each roll. deaf:
        the presses that get lost. wide: how much it is stretched. lines: Puppet's Nightmare can stand in two of them. point: letters are so many
        pixels wide, or twice as many and so on. hand: the mouse is there, too, and a button is a bit larger under it. stays: the question whether
        you are sure is there until the server has answered."""
        self.stays = stays
        self.point, self.hand, self.mouse = point, hand, None
        self.size, self.has, self.souls, self.comes, self.unit = size, has, souls, list(comes), unit
        self.old, self.lag, self.deaf, self.wide, self.lines, self.now = old, lag, set(deaf), wide, lines, 0.0
        self.s = min(size[0] / 1024, size[1] / 576) * 1.0
        self.x, self.y = 0.539 * size[0], (0.463 if old else 0.508) * size[1] + at * size[1]
        self.open, self.asks_at, self.rolled_at, self.dead_until = True, None, -100.0, -100.0
        self.rolls = self.presses = 0
        self.elsewhere, self.too_soon, self.coming, self.did = [], 0, [], []
        self.behind = cv2.GaussianBlur(cv2.resize(LOBBY, size), (0, 0), 6) // 3

    # ---- how it looks
    def to(self, x, y):
        """Where that is in the picture: x and y are pixels from the middle of the panel when the window is 1024 x 576."""
        return self.x + x * self.s * self.wide, self.y + y * self.s

    def box(self, img, x, y, w, h, colour, thick=2.5, inside=(8, 8, 8)):
        (x0, y0), (x1, y1) = self.to(x - w / 2, y - h / 2), self.to(x + w / 2, y + h / 2)
        x0, y0, x1, y1, thick = round(x0), round(y0), round(x1), round(y1), max(1, round(thick * self.s))
        img[y0:y1, x0:x1] = colour
        img[y0 + thick:y1 - thick, x0 + thick:x1 - thick] = inside

    def text(self, img, text, x, y, size, colours, right=False):
        size *= self.s * min(1.0, self.wide)       # letters that have less room get smaller
        write(img, text, *self.to(x, y), max(self.point, size // self.point * self.point) if self.point else size, colours, right)

    def soul(self, img, x, y, colour):
        at = tuple(round(v) for v in self.to(x, y))
        cv2.circle(img, at, round(11 * self.s), colour, -1)
        cv2.circle(img, at, round(7 * self.s), (225, 215, 245), -1)

    def image(self):
        while self.coming and self.now >= self.coming[0][0]:
            self.happens(self.coming.pop(0)[1])
        img = self.behind.copy()
        if not self.open:
            return img
        for i, (y, colour, what, much) in enumerate(((-107, (70, 60, 235), "Damage", "32.52%"), (-51, (235, 110, 70), "Range", "32.52%"),
                                                     (5, (30, 190, 255), "Speed", "32.43%"), (61, (40, 250, 90), "Boss Killer", "0.97%"))):
            self.box(img, -327, y, 119, 50, colour)
            self.text(img, what, -327, y + 6, 10 if i == 3 else 17, colour)
            self.text(img, much, -327, y - 18, 7.5, colour)
        for y, much, robux in ((-117, 1, "40"), (-74, 10, "360"), (-31, 25, "800"), (12, 50, "1,600"), (55, 100, "3,040")):
            self.box(img, 335, y, 121, 38, (220, 40, 190))
            self.text(img, f"+{much} Souls", 335, y, 10, (220, 40, 190))
            self.text(img, "R$ " + robux, 372, y + 14, 9, (60, 220, 60))
        self.box(img, 0, 0, 482, 349, (34, 28, 26), 14, (3, 3, 3))
        for x in (-103, 110):
            cv2.circle(img, tuple(round(v) for v in self.to(x, -118)), round(15 * self.s), (90, 190, 70), -1)
        self.box(img, 4.5, -121.6, 139, 40, WHITE)
        self.text(img, "ENCHANTS", 4.5, -120.5, 14.7, WHITE)
        self.box(img, 198, -122, 40, 39, RED)
        self.text(img, "x", 198, -122, 20, RED)
        self.box(img, 6, -68, 122, 37, (44, 40, 38), 1)
        self.text(img, str(self.souls), 24.7, -67, 15.7, WHITE, right=True)
        self.soul(img, 46, -68, (220, 30, 120))
        if self.unit:
            self.box(img, -119, 7.4, 88, 90, (90, 90, 240))
            picture = cv2.resize(UNITS[self.unit], (round(82 * self.s * self.wide), round(84 * self.s)))
            x, y = (round(v) for v in self.to(-160, -34.6))
            img[y:y + picture.shape[0], x:x + picture.shape[1]] = picture
            self.text(img, self.unit, 109, -19, 19.4, WHITE)
        else:
            self.box(img, -119, 7.4, 88, 90, WHITE)
            self.text(img, "+", -119, 7.4, 40, WHITE)
            for line, y in (("No Tower Selected", -19),) if self.lines == 1 else (("No Tower", -28), ("Selected", -11)):
                self.text(img, line, 109, y, 10.6 if self.lines == 1 else 14, WHITE)
        grown = min(1.0, max(0.02, (self.now - self.rolled_at) / self.GROWS_S))
        colours, long = COLOURS[self.has.split()[0]], len(self.has) > 13
        if long and self.lines == 2:
            for y, line in zip((63, 79), self.has.split()):
                self.text(img, line, -119.5, y, 13 * grown, colours)
        else:
            self.text(img, self.has, -119.5, 72.5, (11.3 if long else 14.85) * grown, colours)
        more = 1.05 if self.hand and self.did and self.did[-1][1] == "ENCHANT" else 1
        self.box(img, 109.5, 23.5, 149 * more, 48 * more, BLUE, 4, (70, 35, 5))
        self.text(img, "ENCHANT", 109, 24, 14.5 * more, BLUE)
        self.text(img, "1 Enchant Reroll", 109, 70, 9.7, WHITE)
        if self.now - self.rolled_at < self.SAYS_S:
            self.text(img, "Successfuly Rolled Enchant!", 15, 118, 12.2 * grown, GREEN)
        else:
            self.box(img, -157, 124, 100, 34, (44, 40, 38), 1), self.text(img, "122", -141, 124, 14.5, WHITE, right=True)
            self.soul(img, -124, 124, GOLD)
            self.box(img, -62, 123, 59, 36, WHITE), self.text(img, "x1", -62, 123, 14, WHITE)
            self.box(img, 44, 123, 122, 36, GOLD), self.text(img, "CONVERT", 44, 123, 12.5, GOLD)
            self.text(img, "= 2", 159, 124, 14, WHITE), self.soul(img, 198, 121, (220, 30, 120))
        if self.asks_at is not None:
            self.box(img, 6, 24, 303, 211, WHITE, 2.5, (5, 5, 5))
            for y, line in zip((-50, -28, -6), ("Are you sure you", "want to reroll?", "This is a rare")):
                self.text(img, line, 6, y, 15, WHITE)
            self.text(img, "enchant.", 6, 16, 15, WHITE)
            self.box(img, -58, 89, 100, 40, RED), self.text(img, "NO", -58, 89, 18, RED)
            self.box(img, 70, 89, 100, 40, GREEN), self.text(img, "YES", 70, 89, 18, GREEN)
        if self.hand and self.mouse:                   # its tip is where it clicks
            x, y = self.mouse
            shape = np.int32([(x + a, y + b) for a, b in ((-1, -1), (4, -1), (5, 6), (16, 9), (16, 18), (12, 25), (3, 25), (-6, 14), (-4, 11), (-1, 13))])
            cv2.fillPoly(img, [shape], WHITE), cv2.polylines(img, [shape], True, (0, 0, 0), 1)
        return img

    # ---- what clicks do
    def click(self, x, y):
        self.mouse = x, y
        x, y = (x - self.x) / self.s / self.wide, (y - self.y) / self.s
        inside = lambda cx, cy, w, h: abs(x - cx) < w / 2 and abs(y - cy) < h / 2
        if self.open and self.asks_at is not None:
            what = "YES" if inside(70, 89, 100, 40) else "NO" if inside(-58, 89, 100, 40) else None
        else:
            what = "ENCHANT" if self.open and inside(109.5, 23.5, 149, 48) else None
        self.did.append((round(self.now, 2), what))
        if what is None or what == "NO":
            self.elsewhere.append((x, y))
        elif what == "YES":
            if self.now - self.asks_at < self.SURE_S:
                self.too_soon += 1
            else:
                self.asks_at = self.asks_at if self.stays else None
                self.sent()
        else:
            self.presses += 1
            if self.presses in self.deaf:
                return
            if self.now < self.dead_until:
                self.too_soon += 1
                return
            self.dead_until = self.now + self.IGNORES_S
            if self.has in RARE:
                self.asks_at = self.now
            elif self.unit:
                self.sent()

    def sent(self):
        """The server gets to know of it, and answers a little later."""
        lag = self.lag if isinstance(self.lag, (int, float)) else self.lag[min(self.rolls + len(self.coming), len(self.lag) - 1)]
        self.coming.append((self.now + lag, "roll"))
        self.coming.sort()

    def happens(self, what):
        if self.souls < 1:
            return
        self.souls, self.rolls, self.rolled_at, self.asks_at = self.souls - 1, self.rolls + 1, self.now, None
        self.lost = [*getattr(self, "lost", []), self.has]                       # what was rolled away
        self.has = self.comes.pop(0) if self.comes else "Damage I"
