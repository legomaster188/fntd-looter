"""The macro's hands on a phone. There is no mouse and there are no keys, so what the rest of it knows as one of them is a tap on the
button that does the same, and only while that can be seen. An arrow key is a swipe: the camera turns by about a degree for every
point of the screen. How far it really is on this phone, it finds out the first time it turns."""
import math
import time
from collections import deque

from . import android, camera, config, layout
from .inputs import YOURS, Hands, HandsOff, Unseen
from .vision import PriceReader, card_close, confirm_button, open_chat, unit_card

OLD_S = 10.0                            # it taps nothing by a picture older than this: the phone can hold the whole app up for a while
SETTLES_S = 0.2                         # so soon the game shows what came of a touch
SHOWN_S = 0.5                           # and so soon on a slow phone, too: for what may not be done twice
STILL_S = 1.0                           # and so soon surely, also on a slow phone that is still loading the map: for what is measured once and kept
TRY, KNOWN, SURE = 12.0, (0.4, 2.5), camera.ENOUGH          # so many degrees it turns to find out how far that goes, how many times as
#                                         far as it should that may be, and how many things have to say so, because it is kept
AGAIN_S = 5.0                           # and so much later it tries again if it couldn't: after your finger it turns up to nine times in a row
WRONG = 0.05                            # what it has kept is wrong if the map says that a turn went that much further, or less far
SIGN = 6.0                              # so many points a swipe goes to and fro that is only a sign of life
FREE = 0.42, 0.96, 0.36, 0.68           # where a swipe may be: left, right, top, bottom. On the left it would make you walk
STICK = 0.33, 0.72                      # free floor on the left, as parts of the picture: beside an open card, and above Confirm
WALKS = [(x, y) for y in (0.66, 0.56, 0.76, 0.46) for x in (0.24, 0.2, 0.28, 0.16)]           # where the one that walks may begin: no button of
DRAG = 80                               # the lobby is there. And so many points it goes from there. On a phone 20 are full speed, on a tablet 40
CHATS = 4                               # so many taps in a row may find the chat open. When closing it doesn't help, that button is something else
CARD = 0.25, 4.6, 1.25, 1.45            # how far a card goes to the left of its first button and up, and from the last one's left to the right and
#                                         down, in widths and heights of a button
BEST, ROOM = (0.62, 0.5), 0.2           # it begins about there, and so far from every unit if it can, as a part of the height
CARDS = 0.43                            # so far from the middle the cards for naughty and nice reach at most, in heights. A swipe that begins on
#                                         one of them is a vote for it, also one of a few points
EDGE = 0.88                             # a swipe has to begin left of that, further right are buttons
SMALL = 0.03                            # of the height. On all phones so far a button on the card of a unit is 0.12 to 0.15 wide, and on a card right
#                                         above a unit that is 60 studs away it would be 0.034


class TouchHands(Hands):
    """See inputs.Hands. cfg: the settings, where it keeps how far a swipe turns the camera."""
    eight = False

    def __init__(self, go=lambda: True, cfg=None):
        super().__init__(go)
        self.cfg = {} if cfg is None else cfg
        self.prices = PriceReader()              # that finds the units in the bar
        self.slot, self.holds = None, False      # the unit it took last, and whether that is still in hand
        self.unsure = True                       # a unit of yours may be in hand, or a card open
        self.over = False                        # the end screen or a box of Roblox's is there: nothing that shows behind it reacts
        self.units = []                          # where units are in the picture
        self.asked = False                       # Christmas Endless may be asking whether you are naughty or nice, or ask it any moment
        self.eye = None                          # how the camera stands, if that is known
        self.tried_at = -AGAIN_S                 # when it last tried to measure one
        self.points = 0.0                        # how far it has swiped to the right for the last turn, in points of the screen
        self.begun = -self.PAUSE_S
        self.diary = deque(maxlen=30)            # its last touches for a report: when, what for and where, and whether Android let it through
        self.chats = CHATS
        self.stays, self.stays_at = (), -AGAIN_S         # the outline of an open card that doesn't close, and when it last tried to close that

    def begin(self):
        super().begin()
        self.begun, self.unsure = time.monotonic(), True

    def user_active(self) -> bool:
        now = time.monotonic()
        touched = now - android.touched()
        if touched > max(self.begun, self.user_at) + 0.01:
            self.user_at, self.why, self.unsure = touched, YOURS, True
        return now - self.user_at < self.PAUSE_S

    def has_clicked(self):
        return True

    def focus(self, hwnd) -> bool:
        self.window = hwnd
        self._reaches()
        if self.unsure and not self.over:
            self._put_away()
            self.unsure = False
            time.sleep(SHOWN_S)                          # what comes next looks once more, and has to see what came of that
        if self.stays and not self._sees(open_card):
            self.stays = ()
        return True

    def covered(self, x, y):
        """A card that doesn't close lies on the game like something of another app: what is behind it waits, and the rest goes on."""
        return self._on_card(x, y) or super().covered(x, y)

    def _on_card(self, x, y):
        return bool(self.stays) and not self.over and self.stays[0] < x < self.stays[2] and self.stays[1] < y < self.stays[3]

    # ---- taps
    def _reaches(self, *at):
        super()._reaches(*at)
        if android.age() > OLD_S:
            raise HandsOff

    def _tap(self, x, y, what="the game"):
        self._reaches(x, y)
        self._did(what, x, y, android.tap(x, y))

    def _did(self, what, x, y, went):
        w, h = android.GAME.size
        self.diary.append((time.monotonic(), f"{what} at {x / w:.2f} {y / h:.2f}" + ("" if went else ", cancelled")))
        if not went:
            self._refused()

    def _refused(self):
        """Android didn't let it through. Most of the time that is because you have touched the screen."""
        self._reaches()
        raise HandsOff

    def move(self, x, y):
        """With a unit in hand it goes there."""
        self._reaches()
        if self.holds and not self._on_card(x, y):
            self._tap(x, y)

    def click(self, x=None, y=None, hold=0.06):
        if x is not None:
            if not self.over:
                self._no_card()
                if self._on_card(x, y):
                    self.covered_at, self.why = time.monotonic(), "the card of a unit doesn't close, so what is behind it waits until that is gone"
                    raise HandsOff(self.why)             # and the bar says that it waits
            return self._tap(x, y)
        there, self.holds = self._sees(confirm_button), False
        if there:                                # without it there is nothing in hand
            self._tap(*there.center, "Confirm")
        return bool(there)

    def uncover(self, x, y):
        """Roblox's thumbstick rests at the lower left until something touches the floor there, in every match anew. On some phones that is right
        on Confirm. x, y: where the unit in hand has to be again after that touch. Whether Confirm was there then, and got its tap."""
        self._tap(round(STICK[0] * android.GAME.size[0]), round(STICK[1] * android.GAME.size[1]), "the floor")
        for _ in range(2):                               # one can get lost, and then the unit would go down where the thumbstick was
            self._tap(x, y)
        for _ in range(3):
            time.sleep(SETTLES_S)
            there = self._sees(confirm_button)
            if there:
                self._tap(*there.center, "Confirm")
                return True
        return False

    def key(self, name, hold=0.05):
        self._reaches()
        if name in ("LEFT", "RIGHT"):
            angle = max(0.0, hold - camera.LATE_S) * camera.DEGREES_S
            self._turn(angle if name == "RIGHT" else -angle)
        elif name == "SIGN":
            for way in (1, -1):
                self._swipe(way * SIGN)
        elif name == "Q":
            self._put_away()
        elif name == "E":
            card = self._sees(open_card)
            if card and card.upgrade:
                x, y, w, h = card.upgrade
                self._tap(x + w // 2, y + h // 2, "Upgrade")
        else:
            self._take(name)

    def sell(self, is_open, hold=0.05):
        """A tap on Sell, on the card of a unit. Not through click(): that closes the card first."""
        card = open_card(android.last) if is_open() else None
        if card is None or not card.sell or super().covered(*card.sell):
            return False
        self._tap(*card.sell, "Sell")
        return True

    @staticmethod
    def _sees(what):
        img = android.fresh()
        return what(img) if img is not None else None

    def _take(self, slot):
        if self._sees(confirm_button):           # there is one in hand already
            self._put_away()
        self._no_card()
        places, (w, h) = self._sees(self.prices.places) or {}, android.GAME.size
        if slot not in places:
            raise Unseen(f"it can't see the unit in slot {slot}, so it goes on without that one until it can")
        if self.covered(*places[slot]) and not self.covered(w // 2, h // 2):         # else all of the game is covered, and it has to wait
            raise Unseen(f"something is in front of the unit in slot {slot}, so it goes on without that one until that is gone")
        self._tap(*places[slot], f"slot {slot}")
        self.slot, self.holds = slot, True

    def _no_card(self):
        """Closes the card of a unit before it taps anything behind that: there is a button to sell it. And before that Roblox's chat, if you have
        left it open: it lies on top of the card's X, and a tap on its line for typing brings the keyboard. When the X does nothing, a tap on the
        floor beside the card closes it as well. And when not even that helps, it goes on beside the card, and tries it again a little later."""
        self._reaches()
        chat = self._sees(lambda img: open_chat(img, android.point()))
        self.chats = max(0, self.chats - 1) if chat else CHATS
        if chat and self.chats:
            self._tap(*chat.center)
            time.sleep(SETTLES_S)
        card = self._sees(open_card)
        if card and not (self.stays and time.monotonic() - self.stays_at < AGAIN_S):
            self.stays, self.stays_at = (), time.monotonic()
            self._put_away()
            time.sleep(SETTLES_S)
            card = self._sees(open_card)
            if card:
                self.stays = _outline(card)              # so no place on it counts as floor: on a folding phone it can reach that far
                floor = [part * size for part, size in zip(STICK, android.GAME.size)]
                self._tap(*map(round, self._begins(0) if self.covered(*floor) else floor), "the floor beside a card")
                time.sleep(SHOWN_S)
                card = self._sees(open_card)
        self.stays = _outline(card) if card else ()

    def _put_away(self):
        """A unit in hand goes back when it is tapped in the bar once more. Which one you have in hand can't be seen, and something can
        be in front of the one that it took itself: then the first tap takes another one instead, and the second one puts that back.
        An open card has an X."""
        for _ in range(3):
            if not self._sees(confirm_button):
                break
            places = {slot: at for slot, at in (self._sees(self.prices.places) or {}).items() if not self.covered(*at)}
            if not places:
                self.covered_at, self.why = time.monotonic(), "it can't see any of the units, so it waits until it can"
                raise HandsOff(self.why)                 # and the bar says that it waits
            slot = self.slot if self.slot in places else min(places)
            self._tap(*places[slot], f"slot {slot} once more")
            if self.holds and slot == self.slot:
                self.holds = False
                return
            self.slot = slot
            time.sleep(SHOWN_S)                          # one look too early, and the next tap takes it again
        self.holds = False
        card = self._sees(open_card)
        cross = card and card_close(android.last, card)
        if cross and not super().covered(*cross.center):         # else the floor beside the card closes it
            self._tap(*cross.center, "the X of a card" if cross.score else "where the X of a card has to be")

    # ---- walking
    def walk(self, angle, seconds):
        """See Hands. You walk as long as a touch on the left of the screen lasts, in the direction in which it has moved."""
        (w, h), far, way = android.GAME.size, DRAG * android.point(), math.radians(angle)
        places = [(x * w, y * h) for x, y in WALKS]
        x, y = next((place for place in places if not self.covered(*place)), places[0])
        self.walked = 0.0
        self._reaches(x, y)
        began = time.monotonic()
        went = android.walk(x, y, x + far * math.sin(way), y - far * math.cos(way), 1000 * seconds)
        self.walked = seconds if went else min(seconds, time.monotonic() - began)
        self._did(f"walks {seconds:.1f} s, {angle:.0f} degrees to the right,", x, y, went)
        return seconds

    # ---- swipes
    def _turn(self, angle):
        """Turns the camera so many degrees to the right, or to the left if that is less than 0."""
        self.points = 0.0
        if not self.cfg.get("turn") and abs(angle) >= TRY and time.monotonic() - self.tried_at >= AGAIN_S:
            self.tried_at = time.monotonic()
            angle -= self._try_out(math.copysign(TRY, angle))
        self._swipes(angle)

    @property
    def knows_turns(self):
        return bool(self.cfg.get("turn"))

    def turn(self, angle):
        """See Hands. There the floor tells how far that really was, see went(), so it doesn't try that out first."""
        self.points, self.units = 0.0, []                # those were in the match
        try:
            self._swipes(angle, 0.4)                     # a longer one to the left would begin on the buttons at the right edge there
        finally:
            self.turned = self.points * (self.cfg.get("turn") or 1.0)

    def _swipes(self, angle, part=0.8):
        """Each of them takes at most that part of the room there is."""
        points = angle / (self.cfg.get("turn") or 1.0)
        most = min((FREE[1] - FREE[0]) * part, (FREE[1] - self._left()) * 0.8) * android.GAME.size[0] / android.point()
        for _ in range(math.ceil(abs(points) / most)):
            self._swipe(points / math.ceil(abs(points) / most))

    def _try_out(self, angle):
        """The first turn on this phone: a part of it, and how far that went. Kept once it could be measured."""
        before = android.fresh()
        self._swipe(angle)
        time.sleep(STILL_S)
        after = android.grab()
        if before is None or after is None:
            return angle
        seen = camera.Change(camera.small(before), camera.small(after), self.eye)
        if not seen.angle or len(seen.at) < SURE or not KNOWN[0] < abs(seen.angle / angle) < KNOWN[1]:
            return angle
        self._keep(seen.angle / angle)
        return seen.angle

    def _keep(self, far):
        if not self.user_active():                     # else your finger may have turned it as well
            self.cfg["turn"] = round(far, 3)
            config.save(self.cfg)

    def went(self, angle):
        """On a map that it knows, that tells how far the camera has turned, also where two pictures have too little in common, and after
        you have set another speed for the camera."""
        can = [(angle % 360 + more) / self.points for more in (-360, 0, 360)] if abs(self.points) >= 2 * TRY else []
        can = [far for far in can if KNOWN[0] < far < KNOWN[1]]
        if len(can) == 1 and abs(can[0] / (self.cfg.get("turn") or 1e9) - 1) > WRONG:
            self._keep(can[0])

    def _swipe(self, points):
        dx = points * android.point()
        x, y = self._begins(dx)
        self._reaches(x, y)
        self._did(f"a swipe by {points:.0f} points", x, y, android.swipe(x, y, x + dx, y, 150 + 2.2 * abs(points)))
        self.points += points

    def _left(self):
        """How far to the left a swipe may begin, as a part of the width: beside the cards of that question while it may be there. On an
        open folding phone that is almost square there is no room beside them."""
        w, h = android.GAME.size
        beside = 0.5 + CARDS * h / w
        return beside if self.asked and beside < EDGE else FREE[0]

    def _begins(self, dx):
        """Where a swipe begins that goes so far to the right: on no button, on nothing that is in front of the game, and as far from
        the units as there is room for. One that begins on a unit opens its card."""
        (w, h), (left, right, top, low) = android.GAME.size, FREE
        places = [(x * w, y * h) for x in _spread(self._left(), right, 14) for y in _spread(top, low, 9)
                  if left * w <= x * w + dx <= right * w and not layout.inside(x, y, layout.now.hud)]
        room = lambda p: min([ROOM * h, *(math.dist(p, one) for one in self.units)])
        places.sort(key=lambda p: (-round(room(p) / h, 2), math.dist(p, (BEST[0] * w - dx / 2, BEST[1] * h))))
        return next((p for p in places if not self.covered(*p)), places[0])


def open_card(img):
    """The open card of a unit, when it is large enough to be one. On Christmas Endless something tiny among the gifts can look like it."""
    card = unit_card(img)
    return card if card and card.buttons[4] >= SMALL * img.shape[0] else None


def _outline(card):
    """(x0, y0, x1, y1) of all of an open card, by its three buttons. The first of them may not be to be seen."""
    _, middle, last, y, w, h = card.buttons
    left, up, right, down = CARD
    return 2 * middle - last - left * w, y - up * h, last + right * w, y + down * h


def _spread(a, b, many):
    return [a + (b - a) * i / (many - 1) for i in range(many)]
