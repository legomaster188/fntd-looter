"""The page where a night is picked, drawn like the real one, with what clicks on it do. Only the one of Endless is made up:
there is no picture of it. What stands on it is known, but not where and how big, so it is drawn in several ways."""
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
LIME = 20, 247, 110                     # VOTE on Endless: from more yellow at the top to more green at the bottom, on average this
COLOURS = {**picker.COLOURS, "Nightmare": (1, 1, 13)}
LETTERS = {"A": (56, 108, 198, 198, 254, 198, 198, 0), "B": (252, 198, 198, 252, 198, 198, 252, 0), "C": (124, 198, 192, 192, 192, 198, 124, 0), "D": (252, 198, 198, 198, 198, 198, 252, 0),
           "E": (254, 192, 192, 252, 192, 192, 254, 0), "F": (254, 192, 192, 252, 192, 192, 192, 0), "G": (124, 198, 192, 222, 198, 198, 124, 0),
           "H": (198, 198, 198, 254, 198, 198, 198, 0), "I": (126, 24, 24, 24, 24, 24, 126, 0),
           "J": (6, 6, 6, 6, 6, 198, 124, 0), "L": (192, 192, 192, 192, 192, 192, 254, 0), "X": (198, 238, 124, 56, 124, 238, 198, 0),
           "M": (198, 238, 254, 254, 214, 198, 198, 0), "N": (198, 230, 246, 254, 222, 206, 198, 0),
           "O": (124, 198, 198, 198, 198, 198, 124, 0), "P": (252, 198, 198, 252, 192, 192, 192, 0), "R": (252, 198, 198, 252, 216, 204, 198, 0), "S": (120, 204, 192, 124, 6, 198, 124, 0),
           "T": (126, 24, 24, 24, 24, 24, 24, 0), "U": (198, 198, 198, 198, 198, 198, 124, 0),
           "V": (198, 198, 198, 238, 124, 56, 16, 0), "W": (198, 198, 214, 254, 254, 238, 198, 0),
           "a": (0, 0, 124, 6, 126, 198, 126, 0),
           "b": (192, 192, 252, 198, 198, 198, 124, 0), "c": (0, 0, 126, 192, 192, 192, 126, 0),
           "d": (6, 6, 126, 198, 198, 198, 126, 0), "e": (0, 0, 124, 198, 254, 192, 124, 0),
           "g": (0, 0, 126, 198, 198, 126, 6, 124), "h": (192, 192, 252, 198, 198, 198, 198, 0),
           "i": (24, 0, 56, 24, 24, 24, 126, 0), "k": (192, 192, 206, 252, 248, 220, 206, 0),
           "l": (56, 24, 24, 24, 24, 24, 126, 0), "m": (0, 0, 252, 182, 182, 182, 182, 0),
           "n": (0, 0, 252, 198, 198, 198, 198, 0), "o": (0, 0, 124, 198, 198, 198, 124, 0),
           "p": (0, 0, 252, 198, 198, 252, 192, 192), "r": (0, 0, 110, 112, 96, 96, 96, 0),
           "s": (0, 0, 124, 192, 124, 6, 252, 0), "t": (24, 24, 126, 24, 24, 24, 24, 0),
           "u": (0, 0, 198, 198, 198, 198, 126, 0), "v": (0, 0, 198, 198, 238, 124, 56, 0), "x": (0, 0, 198, 254, 56, 254, 198, 0),
           "y": (0, 0, 198, 198, 198, 126, 6, 124), " ": (0,) * 8,
           **{str(d): rows for d, rows in picker.DIGITS.items()}}

# the letters of the font with bigger dots: 5 rows of them. Its digits are in the picker
BIG_LETTERS = {"N": ("#..#", "##.#", "#.##", "#..#", "#..#"), "I": ("#", "#", "#", "#", "#"), "G": (".###", "#...", "#.##", "#..#", ".###"),
               "H": ("#..#", "#..#", "####", "#..#", "#..#"), "T": ("###", ".#.", ".#.", ".#.", ".#."), " ": ("..",) * 5,
               "O": (".##.", "#..#", "#..#", "#..#", ".##."), "C": (".###", "#...", "#...", "#...", ".###"), "E": ("####", "#...", "###.", "#...", "####")}
# what stands on the page for an account that has the game in Spanish. There the nights that are locked are red
SPANISH = {"CHOOSE GAME": "ELIGE EL JUEGO", "CHOOSE NIGHT": "ELIGE LA NOCHE", "NIGHT": "NOCHE", "Vote": "Votar", "Easy": "Facil", "Medium": "Medio",
           "Hard": "Duro", "Impossible": "Imposible", "Nightmare": "Pesadilla"}


def write(img, text, x, y, px, colour, light=1.0):
    """The game's dotted letters, `px` high, with their middle at x, y. light: how much of them one sees."""
    dots = np.hstack([[[row >> (7 - c) & 1 for c in range(8)] for row in LETTERS[letter]] for letter in text]).astype(np.uint8)
    size = max(1, round(len(text) * px)), max(1, round(px))
    mask = cv2.resize(dots * 255, size, interpolation=cv2.INTER_AREA if px < 8 else cv2.INTER_NEAREST).astype(np.float32) * (light / 255)
    x0, y0 = round(x - size[0] / 2), round(y - size[1] / 2)
    place = img[max(0, y0):y0 + size[1], max(0, x0):x0 + size[0]]
    mask = mask[max(0, -y0):, max(0, -x0):][:place.shape[0], :place.shape[1], None]
    place[:] = (place * (1 - mask) + np.array(colour, np.float32) * mask).astype(np.uint8)


def number(img, text, x, y, high, colour, apart=1):
    """What stands in the boxes of the games and the nights: bigger dots, 5 of them high. apart: dots between two of them."""
    def dots(letter):
        rows = [[c == "#" for c in row] for row in BIG_LETTERS[letter]] if letter in BIG_LETTERS else [
            [row >> (3 - c) & 1 for c in range(4)] for row in picker.BIG_DIGITS[int(letter)]]
        rows = np.array(rows, np.uint8)
        return rows if letter == " " else rows[:, rows.any(axis=0)]
    all_of_it = np.hstack([np.pad(dots(letter), ((0, 0), (0, apart))) for letter in str(text)])[:, :-apart] * 255
    size = max(1, round(high * all_of_it.shape[1] / 5)), max(1, round(high))
    mask = cv2.resize(all_of_it, size, interpolation=cv2.INTER_AREA if high < 10 else cv2.INTER_NEAREST).astype(np.float32)[..., None] / 255
    x0, y0 = round(x - size[0] / 2), round(y - size[1] / 2)
    place = img[y0:y0 + size[1], x0:x0 + size[0]]
    place[:] = (place * (1 - mask) + np.array(colour, np.float32) * mask).astype(np.uint8)


class Night:
    """The page, and what clicks on it do."""

    def __init__(self, size=(1280, 720), nights=6, locked=(), closed=(), lag=0.7, deaf=0, slow=0.0, skips=(), dim=False, mute=False, words=None,
                 tint=None, outline=1.0, red=False):
        self.size, self.count = size, nights
        self.words, self.tint = words or {}, tint        # in another language; and what the colours of the difficulty are changed by
        self.outline = outline                           # how white the thin line round Nightmare is: in a small window it is less than a dot wide
        self.locked, self.closed, self.deaf = locked, closed, deaf          # nights, games; and clicks that get lost
        self.red = red or bool(words)                    # nights that are locked are red, and not white with a padlock
        self.lag, self.slow = lag, slow                  # until a click on a night shows, and one on anything else
        self.skips, self.dim, self.mute = skips, dim, mute     # difficulties one can't get to; VOTE never lights, or does nothing
        self.game = self.night = None
        self.level, self.voted, self.clicks, self.now = "Easy", None, 0, 0.0
        self.coming, self.drawn = [], {}                 # clicks, and when they show
        self.x, self.y, self.s = shapes.page(*size)
        self.places = {}

    def at(self, x, y):
        return self.x + x * self.s, self.y + y * self.s

    def box(self, img, name, x, y, w, h, colour=WHITE, light=1.0, thick=2.5):
        """light: how much of it one sees. What is behind it shows through."""
        (x0, y0), (x1, y1) = self.at(x, y), self.at(x + w, y + h)
        x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
        thick, place = max(1, round(thick * self.s)), img[y0:y1, x0:x1]
        new = np.full(place.shape, colour, np.float32)
        new[thick:-thick, thick:-thick] = 8
        place[:] = (new * light + place * (1 - light)).astype(np.uint8)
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

    def bare(self):
        """What is there on both pages."""
        w, h = self.size
        img, self.places = np.zeros((h, w, 3), np.uint8), {}
        self.box(img, None, -462, -224, 924, 448, (255, 235, 235))           # a glowing frame round it all
        img[20:22, w - 150:w - 10] = img[50:52, w - 150:w - 10] = img[20:52, w - 150:w - 148] = img[20:52, w - 12:w - 10] = (50, 255, 120)
        write(img, "UNITS", w - 80, 36, 14, (50, 255, 120))                  # a button in the corner, as wide as VOTE
        return img

    def title(self, img, x, y, size=1.0):
        """CHOOSE GAME, with its middle there."""
        piece = cv2.resize(FIRST[182:214, 500:780], None, fx=self.s * size, fy=self.s * size,
                           interpolation=cv2.INTER_AREA if size <= 1 else cv2.INTER_LINEAR)
        x, y = (round(v) for v in self.at(x - 140 * size, y - 16 * size))
        img[y:y + piece.shape[0], x:x + piece.shape[1]] = piece

    def draw(self):
        img = self.bare()
        if self.words:
            self.text(img, self.words["CHOOSE GAME"], 0, -154, 19)
        else:
            self.title(img, 0, -154)
        for i in (1, 2):
            colour = GREEN if self.game == i else WHITE
            middle = self.box(img, ("game", i), -78 + 74 * (i - 1), -117, 67, 67, colour)
            if i in self.closed:
                self.padlock(img, middle, 60)
            else:
                number(img, i, *middle, 31 * self.s, colour)
        if self.game:
            self.panel(img, 195, self.words.get("CHOOSE NIGHT", "CHOOSE NIGHT"))
            for n in range(1, self.count + 1):
                colour, y = GREEN if self.night == n else RED if self.red and n in self.locked else WHITE, -113 + 28.8 * (n - 1)
                middle = self.box(img, ("night", n), 202, y, 170, 24, colour, thick=1.6)
                number(img, f"{self.words.get('NIGHT', 'NIGHT')} {n}", middle[0], middle[1] + 1.4 * self.s, 10.6 * self.s, colour)
                if n in self.locked and not self.red:
                    self.padlock(img, middle, 19)
            colour, level = COLOURS[self.level], self.words.get(self.level, self.level)
            colour, px = self.tint(colour) if self.tint else colour, min(14.2, 128 / len(level))
            ways = [(1, 0), (-1, 0), (0, 1), (0, -1)] if self.level == "Nightmare" else []       # that is black, in a thin white line
            line = tuple(round(255 * self.outline + c * (1 - self.outline)) for c in COLOURS["Nightmare"])
            for dx, dy in ways:
                self.text(img, level, 286 + dx, 108 + dy, px, line)
            self.text(img, level, 286, 108, px, colour)
            for side, name in ((-1, "back"), (1, "next")):
                x, y = self.at(286.5 + side * 74.5, 108)
                wide, high = side * 4 * self.s, 6 * self.s
                arrow, thick = np.array([(x - wide, y - high), (x + wide, y), (x - wide, y + high)], np.int32), max(1, round(3 * self.s))
                if ways:
                    cv2.polylines(img, [arrow], False, line, thick + 2 * max(1, round(self.s)))
                cv2.polylines(img, [arrow], False, colour, thick)
                self.places[name] = x - 14 * self.s, y - 14 * self.s, x + 14 * self.s, y + 14 * self.s
            self.button(img, self.words.get("Vote", "Vote"), 228, 128, 1.0 if self.night and not self.dim else 0.4)
            if self.night:
                self.panel(img, -393, "NIGHT INFO")
                self.text(img, "Boss Mouse", -300, 0, 12, (40, 200, 255))
                self.text(img, "REWARDS", -330, 24, 12, (255, 170, 40))
                for i in range(5):
                    middle = self.box(img, None, -381 + 54.5 * (i % 3), 44 + 52 * (i // 3), 49, 45, thick=2)
                    cv2.circle(img, (round(middle[0]), round(middle[1])), round(13 * self.s), (40, 160, 220), -1)
                    self.text(img, "100", -356 + 54.5 * (i % 3), 81 + 52 * (i // 3), 9, (57, 255, 252))
        return img

    def panel(self, img, x, title):
        self.box(img, None, x, -154, 184, 311, thick=4.4)
        self.text(img, title, x + 92, -134, 166 / 12)

    def button(self, img, text, x, y, light=1.0):
        """The one to vote with. As long as not all is picked, one sees through it."""
        self.box(img, "vote" if light == 1 else "dim vote", x, y, 117, 45, GREEN, light, 5)
        write(img, text, *self.at(x + 58, y + 23), 19 * self.s, GREEN, light)        # the white line behind it can be seen through this, too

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


class Endless(Night):
    """The page of Endless: only the game is picked on it. Then what the waves pay and who got how far shows up beside that."""
    # choose: the middle and the size of CHOOSE GAME. boxes: left, top, side, how far apart and how thick. number: how high, and
    # whether its dots are the big ones. vote: left, top, width, height, how high its text is, the text and the colour. wave: the
    # word on the rewards. The two with one are like a tester's picture, the others are from before there was any
    LOOKS = {
        "big boxes": dict(choose=(0, -136, 0.6), boxes=(-107, -112, 96, 22, 4), number=(44, True), vote=(-60, 20, 120, 44, 20, "VOTE", GREEN)),
        "small boxes": dict(choose=(0, -178, 1.5), boxes=(-52, -40, 48, 8, 1.6), number=(26, False), vote=(228, 134, 117, 45, 19, "Vote", GREEN)),
        "the real one": dict(choose=(0, -166, 0.8), boxes=(-78, -122, 71, 14, 2), number=(34, True), vote=(-102, 9, 204, 62, 23, "VOTE", LIME), wave="Wave"),
        "in Spanish": dict(choose="ELIGE EL JUEGO", boxes=(-78, -122, 71, 14, 2), number=(34, True), vote=(-102, 9, 204, 62, 23, "VOTAR", LIME), wave="Ola"),
        "far apart": dict(choose=(0, 130, 0.55), boxes=(-130, -60, 78, 100, 2.5), number=(36, True), vote=(-50, 165, 100, 32, 14, "VOTE", WHITE))}

    def __init__(self, size=(1280, 720), look="big boxes", late=0.0, **more):
        super().__init__(size, **more)
        self.look, self.late = {**self.LOOKS[look]}, late                    # late: when the outlines of the boxes show up
        self.framed_at = None

    def image(self):
        self.framed_at = self.now + self.late if self.framed_at is None else self.framed_at
        if self.now >= self.framed_at > 0:
            self.framed_at, self.drawn = 0, {}
        return super().image()

    def draw(self):
        img, look = self.bare(), self.look
        self.text(img, "ENDLESS", 0, -212, 12)
        self.title(img, *look["choose"]) if isinstance(look["choose"], tuple) else self.text(img, look["choose"], 0, -166, 21)
        left, top, side, apart, thick = look["boxes"]
        high, big = look["number"]
        for i in (1, 2):
            colour, x = GREEN if self.game == i else WHITE, left + (side + apart) * (i - 1)
            middle = self.at(x + side / 2, top + side / 2)
            if self.framed_at == 0 or self.late == 0:
                middle = self.box(img, ("game", i), x, top, side, side, colour, thick=thick)
            if i in self.closed:
                self.padlock(img, middle, 0.9 * side)
            elif big:
                number(img, i, *middle, high * self.s, colour)
            else:
                write(img, str(i), *middle, high * self.s, colour)
        if self.game and "wave" in look:
            self.beside(img, look["wave"])
        elif self.game:
            self.header(img, "REWARDS", -448, 14)
            for i in range(12):
                x, y = -448 + 72 * (i % 4), -118 + 74 * (i // 4)
                middle = self.box(img, ("reward", i), x, y, 66, 66, thick=2)
                cv2.circle(img, (round(middle[0]), round(middle[1])), round(13 * self.s), (40, 160, 220), -1)
                self.text(img, f"Wave {10 * i + 10}", x + 33, y + 10, 7)
                self.text(img, "X250", x + 33, y + 56, 10, (57, 255, 252))
            self.box(img, None, 195, -154, 184, 311, thick=4.4)
            self.header(img, "LEADERBOARD", 202, 12)
            for i in range(8):                           # framed, and as wide as the nights are on their page
                y = -116 + 30 * i
                self.box(img, ("leader", i), 202, y, 170, 24, thick=1.6)
                self.box(img, None, 206, y + 3, 18, 18, (90, 160, 200), thick=9)
                self.text(img, "Somebody 20", 278, y + 12, 7)
                self.text(img, str(300 - 11 * i), 352, y + 12, 9)
        if self.game and look["vote"]:
            x, y, wide, tall, high, text, colour = look["vote"]
            self.text(img, text, *self.inner(self.box(img, "vote", x, y, wide, tall, colour, thick=4)), high, colour)
        return img

    def beside(self, img, wave):
        """Who got how far is on the left, and the rewards are on the right. The texts on those cover parts of their outlines."""
        self.box(img, None, -406, -205, 200, 60, (40, 190, 255), thick=4)
        self.box(img, None, -425, -138, 262, 323, thick=5)
        for i in range(5):
            y = -97 + 46.8 * i
            self.box(img, ("leader", i), -412, y, 236, 44, thick=1.6)
            self.text(img, "Somebody", -330, y + 22, 13)
            self.text(img, str(240 - 5 * i), -210, y + 22, 15)
        self.box(img, None, 203, -202, 161, 56, (235, 190, 20), thick=5)
        for i in range(12):
            x, y = 155 + 88.6 * (i % 3), -134 + 83.4 * (i // 3)
            middle = self.box(img, ("reward", i), x, y, 79, 65.5, (230, 170, 30), thick=1.6)
            cv2.circle(img, (round(middle[0]), round(middle[1])), round(20 * self.s), (40, 190, 240), -1)
            for text, right, down in ((f"X{25 * (i % 4 + 1)}", 59, 9.5), (f"{wave} {10 * i + 10}", 39, 70)):
                (x0, y0), (x1, y1) = (self.at(x + right + way * (6 * len(text) + 3), y + down + way * 9) for way in (-1, 1))
                img[round(y0):round(y1), round(x0):round(x1)] = 0
                self.text(img, text, x + right, y + down, 12)

    def happens(self, name):
        if name[0] == "game":                            # a click on anything else there does nothing
            super().happens(name)

    def inner(self, middle):
        return (middle[0] - self.x) / self.s, (middle[1] - self.y) / self.s

    def header(self, img, text, x, px):
        """It looks like a button."""
        middle = self.box(img, ("header", text), x, -149, 130, 28, thick=2.5)
        self.text(img, text, *self.inner(middle), min(px, 118 / len(text)))


def endless_votes(game):
    """The page with the votes before a run of Endless: the number of the game stands where a night has its own."""
    img = cv2.imread(str(ROOT / "tests" / "screens" / "votes_endless.jpg"))
    if game != 1:
        img[425:462, 560:720] = img[300, 480]
        write(img, f"Night {game}", 640, 442, 21, WHITE)
    return img


def votes(game, night, level, edge=4, words="Night {}"):
    """The page that says which night will be played. edge: how wide the black one around the number of the game is."""
    img = cv2.imread(str(ROOT / "tests" / "screens" / "votes_1.jpg"))
    for x0, y0, x1, y1 in ((604, 325, 676, 395), (560, 425, 720, 510)):
        img[y0:y1, x0:x1] = img[300, 480]
    if game > 10:                                        # as wide as its box, and its black outline hides a part of that
        for dx, dy in ((-edge, 0), (edge, 0), (0, -edge), (0, edge)):
            number(img, game, 640 + dx, 360 + dy, 23, img[300, 480].tolist(), 2)
    number(img, game, 640, 360, 38 if game < 10 else 23, WHITE, 2)
    write(img, words.format(night), 640, 442, 21, WHITE)
    write(img, level, 640, 492, 24, COLOURS[level])
    return img


def foreign(img):
    """The page with the votes in another language: the letters of its title stand on their heads."""
    img[96:134, 412:866] = img[96:134, 412:866][::-1].copy()
    return img
