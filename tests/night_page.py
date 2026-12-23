"""The page where a night is picked, put together in many ways, with what clicks on it do. Of the real one there is only a
picture of its upper half: what the lower one has is known, but not where it is and how big."""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import shapes  # noqa: E402
from looter import picker  # noqa: E402

FIRST = cv2.imread(str(ROOT / "tests" / "screens" / "choose_1.jpg"))
WHITE, GREEN, RED = (255, 255, 255), (0, 255, 0), (4, 0, 255)
COLOURS = {**picker.COLOURS, "Nightmare": (1, 1, 13)}
LETTERS = {"B": (252, 198, 198, 252, 198, 198, 252, 0), "E": (254, 192, 192, 252, 192, 192, 254, 0),
           "H": (198, 198, 198, 254, 198, 198, 198, 0), "I": (126, 24, 24, 24, 24, 24, 126, 0),
           "M": (198, 238, 254, 254, 214, 198, 198, 0), "N": (198, 230, 246, 254, 222, 206, 198, 0),
           "O": (124, 198, 198, 198, 198, 198, 124, 0), "S": (120, 204, 192, 124, 6, 198, 124, 0),
           "T": (126, 24, 24, 24, 24, 24, 24, 0), "U": (198, 198, 198, 198, 198, 198, 124, 0),
           "V": (198, 198, 198, 238, 124, 56, 16, 0), "a": (0, 0, 124, 6, 126, 198, 126, 0),
           "b": (192, 192, 252, 198, 198, 198, 124, 0), "c": (0, 0, 126, 192, 192, 192, 126, 0),
           "d": (6, 6, 126, 198, 198, 198, 126, 0), "e": (0, 0, 124, 198, 254, 192, 124, 0),
           "g": (0, 0, 126, 198, 198, 126, 6, 124), "h": (192, 192, 252, 198, 198, 198, 198, 0),
           "i": (24, 0, 56, 24, 24, 24, 126, 0), "k": (192, 192, 206, 252, 248, 220, 206, 0),
           "l": (56, 24, 24, 24, 24, 24, 126, 0), "m": (0, 0, 252, 182, 182, 182, 182, 0),
           "n": (0, 0, 252, 198, 198, 198, 198, 0), "o": (0, 0, 124, 198, 198, 198, 124, 0),
           "p": (0, 0, 252, 198, 198, 252, 192, 192), "r": (0, 0, 110, 112, 96, 96, 96, 0),
           "s": (0, 0, 124, 192, 124, 6, 252, 0), "t": (24, 24, 126, 24, 24, 24, 24, 0),
           "u": (0, 0, 198, 198, 198, 198, 126, 0), "x": (0, 0, 198, 254, 56, 254, 198, 0),
           "y": (0, 0, 198, 198, 198, 126, 6, 124), " ": (0,) * 8,
           **{str(d): rows for d, rows in picker.DIGITS.items()}}

# how the lower half could look, in pixels of a 1280x720 window and from the middle of the page. nights: where their first
# box is, how big they are, how many in a row, and what is on them. row: the difficulty, and how far its arrows are out.
# info: where the rewards appear once a night is picked, and how far all the rest moves to the left then.
LOOKS = {
    "three in a row": dict(nights=(-430, -30, 100, 56, 3, "Night {}"), row=(-270, 130, 110), vote=(-330, 160, 120, 34),
                           info=(40, -30, 54, 0)),
    "all in a row": dict(nights=(-425, -30, 130, 60, 6, "Night {}"), row=(0, 60, 150), vote=(-75, 100, 150, 44), info=(-300, 160, 44, 0)),
    "one below the other": dict(nights=(-420, -40, 180, 34, 1, "Night {}"), row=(-60, -20, 100), vote=(-120, 20, 120, 34),
                                info=(120, -40, 60, 0)),
    "squares like those of the games": dict(nights=(-217, -30, 67, 67, 6, "{}"), row=(0, 70, 120), vote=(-60, 110, 120, 40),
                                            info=(-217, 160, 44, 0)),
    "all moves over": dict(nights=(-190, -30, 120, 60, 3, "Night {}"), row=(0, 120, 120), vote=(-70, 150, 140, 40), info=(240, -20, 70, 210)),
}


def write(img, text, x, y, px, colour):
    """The game's dotted letters, `px` high, with their middle at x, y."""
    dots = np.hstack([[[row >> (7 - c) & 1 for c in range(8)] for row in LETTERS[letter]] for letter in text]).astype(np.uint8)
    size = max(1, round(len(text) * px)), max(1, round(px))
    mask = cv2.resize(dots * 255, size, interpolation=cv2.INTER_AREA if px < 8 else cv2.INTER_NEAREST).astype(np.float32) / 255
    x0, y0 = round(x - size[0] / 2), round(y - size[1] / 2)
    place = img[max(0, y0):y0 + size[1], max(0, x0):x0 + size[0]]
    mask = mask[max(0, -y0):, max(0, -x0):][:place.shape[0], :place.shape[1], None]
    place[:] = (place * (1 - mask) + np.array(colour, np.float32) * mask).astype(np.uint8)


def number(img, n, x, y, high, colour):
    """A number the way it stands in the boxes of the games: bigger dots, 5 of them high."""
    rows = [np.array([[row >> (3 - c) & 1 for c in range(4)] for row in picker.BIG_DIGITS[int(d)]], np.uint8) for d in str(n)]
    dots = np.hstack([np.pad(digit[:, digit.any(axis=0)], ((0, 0), (0, 1))) for digit in rows])[:, :-1]
    mask = cv2.resize(dots, (round(high * dots.shape[1] / 5), round(high)), interpolation=cv2.INTER_NEAREST) > 0
    x0, y0 = round(x - mask.shape[1] / 2), round(y - high / 2)
    img[y0:y0 + mask.shape[0], x0:x0 + mask.shape[1]][mask] = colour


class Night:
    """The page, and what clicks on it do."""

    def __init__(self, look="three in a row", size=(1280, 720), nights=6, locked=(), closed=(), lag=0.7, endless=False, deaf=0,
                 slow=0.0, skips=(), dim=False, mute=False):
        self.look, self.size, self.count, self.endless = LOOKS[look], size, nights, endless
        self.locked, self.closed, self.deaf = locked, closed, deaf          # nights, games; and clicks that get lost
        self.lag, self.slow = lag, slow                  # until a click on a night shows, and one on anything else
        self.skips, self.dim, self.mute = skips, dim, mute     # difficulties one can't get to; VOTE never lights, or does nothing
        self.game = self.night = None
        self.level, self.voted, self.clicks, self.now = "Easy", None, 0, 0.0
        self.coming, self.drawn = [], {}                 # clicks, and when they show
        self.x, self.y, self.s = shapes.page(*size)
        self.places = {}

    def at(self, x, y):
        return self.x + (x - self.left) * self.s, self.y + y * self.s

    def box(self, img, name, x, y, w, h, colour=WHITE, light=1.0):
        (x0, y0), (x1, y1) = self.at(x, y), self.at(x + w, y + h)
        x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
        thick = max(1, round(2.5 * self.s))
        img[y0:y1, x0:x1] = [int(c * light) for c in colour]
        img[y0 + thick:y1 - thick, x0 + thick:x1 - thick] = 8
        if name:
            self.places[name] = x0, y0, x1, y1
        return (x0 + x1) / 2, (y0 + y1) / 2

    def text(self, img, text, x, y, px, colour=WHITE):
        write(img, text, *self.at(x, y), px * self.s, colour)

    def padlock(self, img, middle, high):
        lock = FIRST[246:308, 645:694]
        high = max(4, round(high * self.s))
        lock = cv2.resize(lock, (max(3, round(high * 49 / 62)), high), interpolation=cv2.INTER_AREA)
        x, y = round(middle[0] - lock.shape[1] / 2), round(middle[1] - high / 2)
        img[y:y + high, x:x + lock.shape[1]] = lock

    def image(self):
        while self.coming and self.now >= self.coming[0][0]:
            self.happens(self.coming.pop(0)[1])
        state = self.game, self.night, self.level
        if state not in self.drawn:
            self.drawn = {state: (self.draw(), self.places)}
        img, self.places = self.drawn[state]
        return img

    def draw(self):
        w, h = self.size
        img, self.places, self.left = np.zeros((h, w, 3), np.uint8), {}, 0
        look = self.look
        self.box(img, None, -462, -224, 924, 448, (255, 235, 235))           # a glowing frame round it all
        if self.night and self.game:
            self.left = look["info"][3]
        img[20:22, w - 150:w - 10] = img[50:52, w - 150:w - 10] = img[20:52, w - 150:w - 148] = img[20:52, w - 12:w - 10] = (50, 255, 120)
        write(img, "UNITS", w - 80, 36, 14, (50, 255, 120))                  # a button in the corner, as wide as VOTE
        title = cv2.resize(FIRST[182:214, 500:780], None, fx=self.s, fy=self.s, interpolation=cv2.INTER_AREA)
        self.left, left = 0, self.left
        x, y = (round(v) for v in self.at(-140, -170))
        img[y:y + title.shape[0], x:x + title.shape[1]] = title
        for i in (1, 2):
            colour = GREEN if self.game == i else WHITE
            middle = self.box(img, ("game", i), -78 + 74 * (i - 1), -117, 67, 67, colour)
            if i in self.closed:
                self.padlock(img, middle, 60)
            else:
                number(img, i, *middle, 31 * self.s, colour)
        self.left = left
        if self.game and self.endless:
            for i in range(12):
                self.box(img, None, -400 + 60 * (i % 4), -20 + 60 * (i // 4), 50, 50)
            for i in range(5):
                self.text(img, "Somebody 20" + str(i), 200, -20 + 30 * i, 14)
            self.box(img, "vote", -80, 130, 140, 40)
            self.text(img, "VOTE", -10, 150, 20)
            self.box(img, "units", -80, 80, 140, 40)
            self.text(img, "UNITS", -10, 100, 20)
        elif self.game:
            x, y, bw, bh, cols, label = look["nights"]
            for n in range(1, self.count + 1):
                i, colour = n - 1, GREEN if self.night == n else WHITE
                place = x + (bw + 8) * (i % cols), y + (bh + 8) * (i // cols)
                middle = self.box(img, ("night", n), *place, bw, bh, colour)
                self.text(img, label.format(n), place[0] + bw / 2, place[1] + bh / 2, min(bw / len(label.format(n)) * 0.9, bh * 0.5), colour)
                if n in self.locked:
                    self.padlock(img, middle, 0.86 * bh)
            x, y, out = look["row"]
            colour = COLOURS[self.level]
            self.text(img, self.level, x, y, 16, colour)
            for side, name in ((-1, "back"), (1, "next")):
                ax, ay = self.at(x + side * out, y)
                d = 9 * self.s
                cv2.fillPoly(img, [np.array([(ax + side * d, ay), (ax - side * d, ay - d), (ax - side * d, ay + d)], np.int32)], colour)
                self.places[name] = ax - 1.6 * d, ay - 1.6 * d, ax + 1.6 * d, ay + 1.6 * d
            light = 1.0 if self.night and not self.dim else 0.4
            x, y, bw, bh = look["vote"]
            self.box(img, "vote" if light == 1 else "dim vote", x, y, bw, bh, WHITE, light)
            self.text(img, "Vote", x + bw / 2, y + bh / 2, 18, [int(255 * light)] * 3)
            if self.dim:
                self.box(img, "units", x, y + bh + 8, bw, bh)
                self.text(img, "UNITS", x + bw / 2, y + 1.5 * bh + 8, 16)
            if self.night:
                x, y, side, _ = look["info"]
                for i in range(4):
                    middle = self.box(img, None, x + (side + 6) * i, y, side, side)
                    cv2.circle(img, (round(middle[0]), round(middle[1])), round(side * self.s / 4), (40, 160, 220), -1)
                self.text(img, "Boss 100", x + 100, y + side + 20, 12)
        return img

    def click(self, x, y):
        self.clicks += 1
        self.image()                                                        # it goes on without anybody looking at it
        if self.clicks <= self.deaf:
            return None
        name = next((name for name, (x0, y0, x1, y1) in self.places.items() if x0 <= x < x1 and y0 <= y < y1), "nothing")
        if name == "vote" and not self.mute:
            self.voted = {"game": self.game, "night": self.night, "level": self.level}
        elif name in ("back", "next") or isinstance(name, tuple) and name[1] not in (self.closed if name[0] == "game" else self.locked):
            self.coming.append((self.now + (self.lag if name[0] == "night" else self.slow), name))
            self.coming.sort(key=lambda click: click[0])
        return name

    def happens(self, name):
        if name in ("back", "next"):
            ways = [level for level in picker.LEVELS if level not in self.skips or level == self.level]
            self.level = ways[(ways.index(self.level) + (1 if name == "next" else -1)) % len(ways)]
        elif name[0] == "game":
            self.game, self.night = None if self.game == name[1] else name[1], None
            self.coming = [click for click in self.coming if click[1][0] != "night"]
        else:
            self.night = None if self.night == name[1] else name[1]


def votes(game, night, level):
    """The page that says which night will be played."""
    img = cv2.imread(str(ROOT / "tests" / "screens" / "votes_1.jpg"))
    for x0, y0, x1, y1 in ((604, 325, 676, 395), (560, 425, 720, 510)):
        img[y0:y1, x0:x1] = img[300, 480]
    number(img, game, 640, 360, 38 if game < 10 else 24, WHITE)
    write(img, f"Night {night}", 640, 442, 21, WHITE)
    write(img, level, 640, 492, 24, COLOURS[level])
    return img
