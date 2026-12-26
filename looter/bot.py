"""One Roblox window's player: looks at its frames (in the background), works out which screen
it is on and what a player would do next. Only when there is something to do does it ask for the mouse.

Match policy (this is how 3,700+ logged nights were won):
  - the first 6 units go down as soon as they can, the dearest affordable one first. After that, upgrades are for what is
    left over while there will soon be enough for another unit, and with enough for both they take turns
  - what a unit costs is read off its card. Where that can't be read, trying it shows whether the money is enough
  - a unit that finds no place is tried less and less, and after a few times it is taken to be at its limit. When none of
    them has found one yet, it is the view: then it turns the camera
  - when the base loses health although units are down, or when there is no room left, it looks at the other sides. Where
    enemies walk there, units go there as well, and from then on it turns to and fro
  - money that can't be read has something of the same green behind it. A small turn puts something else there
  - spots: the ones you marked for this map first, then the free ones from which a unit reaches most of the enemies' path.
    Where that is, the bars over their heads tell, and until there were enough of them, what moves while the camera stands still
  - a spot is only clicked when the unit's range preview there turns green; a placement or an
    upgrade only counts when the money on the HUD drops
  - the top left corner comes last: Roblox's chat window is there, and a click on it opens the chat
  - every unit is upgraded until it is maxed
  - 1.5x speed on, "Play Again? YES" at the end, Roblox's pop-ups closed, Reconnect when the connection was lost
  - then the night chosen in the app (picker.py), or the clicks you picked your last one with
  - Endless pays nothing special after wave 150 and only ends by losing: at that wave (you can change it)
    every unit is sold, so the run ends and the next one starts
  - a click also opens units of other players. Whose it is stands above the card, so those are left alone. A unit counts as sold
    when it is gone
Never: a sale at any other time, the X key anywhere else, Back To Lobby, Notify Me, anything in a shop."""
import itertools
import math
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from . import camera, config, endless, maps, system
from .config import night_of
from .inputs import YOURS, HandsOff
from .picker import COLOUR, NIGHTS_HERE, UNREAD, Page, Picker, chosen, endless_game, is_beside, is_christmas, is_votes, name_of, read, two_games
from .plans import MAPS
from .seen import Seen
from .vision import SAME as SAME_UNIT
from .vision import (REF_H, Hit, MoneyReader, PathHeat, PriceReader, Templates, WaveReader, carpet, drawn_path, enemies, health, in_hand,
                     is_name, is_over, is_there, name_in, no_more, only_boosts, owner, roblox_box, says_else, ui_scale, unit_card, yes_button,
                     yes_place, yes_state)

PLAY_AREA = (0.07, 0.19, 0.93, 0.805)  # where spots may go (clear of the HUD and the hotbar)
BUTTON = 0.7                            # the round one for the speed is to the left of that, and further down than this
GRID = (14, 9)                          # so many places across x, y to look at or to click
APART, LEAST = 4.0, 0.02                # candidate spots are so many studs apart, and at least this fraction of the picture
LOW, YOU = 0.60, (0.40, 0.60)           # further down than that, the middle isn't free: you stand there, over the hotbar
GAP, SMALLER = (0.055, 0.088), (25, 45) # fractions of the width and the height kept between units, less for those further from the
#                                         camera than so many studs: they look smaller, but none may hide behind another one
# For the same money another unit does two to three times as much as an upgrade, so the units come first.
NEARLY_S, INCOME_S = 30.0, 15.0         # no upgrades while there will be enough for one this soon, going by what came in within so long
FEW = 6                                 # and with fewer units than that, none unless there is enough for all that are missing
LONGEST_S = 30.0                        # the first unit goes down after so long at the latest, even if nobody has come out
CLEAR = 400                             # so much has moved around the best spot: that is where they walk, on the maps of Christmas. On
#                                         the others there are lamps and screens that flicker
# On the Christmas maps the path is often out of sight, but it is drawn on the floor.
LANDED_S = 1.0                          # after a match has begun it takes at least so long until the camera stands still: you fall from
#                                         above, and see no path until then
SEEKS = "looks round to find out where on the map it is"
NOTHING_S, TURNS = 4.0, camera.SIDES    # how long without anybody before it turns the camera, and how often: once round
VIEW = 51.0                             # degrees from the middle of the picture to its edge
# On Endless it knows the map, and those of some nights.
TO = 0.74                               # there it wants the best places in the picture, if most of them are beside it.
#                                         Not in the middle, where the money is in front of it
MAP_S, MAP_AGAIN_S = 10.0, 2.0          # so long it waits for the map to be in sight again, and between tries to find it
MAP_CHECK_S, SIGHTS = 32.0, 4           # and so often it checks whether the camera stands as it did before, at least, with so many pictures
NEARER, TOO_NEAR = 0.75, 25.0           # as long as nothing can be placed it tries places that are so much nearer, in studs at least
MAP_SOON_S, MAP_TRIES = 0.4, 8          # after a night has begun it looks so soon which map that is, and so often if it is none it
#                                         knows, each time so much later
BEST, POOR = 0.9, 2                     # some places that are worth so much have to be in sight, and those worth less than so many
#                                         fifths of the best one are poor,
SPREAD = 5.0                            # and the ones it tries with one unit are so many studs apart: what is in the way at one of
#                                         them may be next to it as well
OFF_MAP, SEEN_ON_MAP = 7.0, 8           # it was the wrong map if most enemies walk so many studs beside the path, at so many pieces
TALLER, TOO_FLAT = 1.0, 8.0             # where somebody walks is only known by the height of the bar over their head, and that may be so many studs
#                                         more or less than thought. Pieces so many times as far away as the camera is high don't count:
#                                         there each stud of that is as many on the floor, and those who jump seem to be even further away
LOSSES = 2                              # so often the base loses health before it looks at the other sides: the very first
#                                         enemy may just have been past the first unit already
WATCH_S, WATCH, ENOUGH_S = 3.0, 6, 8.0  # so long, and for so many looks, it looks for enemies there, but on a slow computer no longer
                                        # than that. Twice as long if it sees one
SEEN = 3                                # so many pieces of the path it has to see them on
FIRST = 2                               # when it looks round, nothing else comes before the first two sides
AGAIN_S = 60.0                          # until it looks round again when there was nobody, then twice as long each time
PAST_S = 20.0                           # and after it has found some: those that are past the new unit still get through
LONG_S, DOOR_S, GONE_S = 5.0, 2.0, 4.0  # but later for those it has seen getting through here, more units help against them. The path has to be
#                                         at least so long for that, its end is so long, and so soon after that the base loses health
SAW = 0.5                               # so much they count: some are beaten there, while others get through on another side
CLOSE = 0.12                            # so far they get between two looks, as a part of the picture
SOON_S = 10.0                           # and with no room left it only does so when there is nothing to upgrade here either, for so long
KNOWN_S = 5.0                           # so long after the first enemies it looks where some came from in the match before
STAY_S = 6.0                            # so long it stays on a side before it goes to another one for an upgrade
OFF = 2.0                               # degrees it may be off when it comes back to a side
ASTRAY = (0, 24, -48, 72, -96, 48)      # and when it can't tell how far it is off, it looks around for the way back. In the end
#                                         it is where it was
SAVE_S, HOPE_S = 120.0, 10.0            # it saves up to so long for the first unit on another side: upgrades elsewhere don't help
#                                         there. After the second time it can tell whether that will be enough
CELL, REACH = 3.0, (8.0, 15.0)          # studs: the path is kept in pieces of this size. A unit reaches all that is this close,
#                                         and maybe nothing further away than that: at level 1 it is 9 to 15 for most of them
BESIDE = 4.0                            # and it has to stand so far from the middle of the path
WAVERS = 0, -1, 1                       # degrees: it looks for the path as if the camera looked down so much more, in turns
FLOOR_S, AGREES = 1.0, 5                # so often it looks at the floor, because that takes as long as the rest of a look. And how far down
#                                         the camera looks is sure when it has read the same so often in a row
FURTHEST = 24.0                         # some reach further than that. When all better places are taken it goes that far: money that
#                                         is left at the end is worth nothing
WIDE, TALL, APART_LEAST = 1.9, 6.5, 2.6 # studs: a unit is in the way of the mouse so far to its sides and up, and nothing can stand
#                                         closer to it than that
LATER, WALK_S = 5.0, 30.0               # the end of the path counts so much more than its beginning, where the first enemies have
#                                         already walked past when a unit gets there. They have walked all of it after so long
TRAIL = 4                               # with fewer pieces of the path it goes by what moves
AT_DOOR, GOES_ON = 4, 6                 # pieces: the drawn path begins that close to where the enemies come out, and up to twice so
#                                         many of it count beyond the places where some have been
SPOTS = 10                              # so many spots it tries with a unit, before it does something else,
SPOTS_S, PATIENT = 1.0, 5               # and goes on so much later, as long as there are good ones it hasn't tried. When that was in
#                                         vain more often than this, it waits twice as long each time
LATE_PREVIEW_S = 0.18                   # a slow computer shows the unit in hand so much later
CHAT, PLAYERS = (500, 350), 200         # pixels from the top left that Roblox's chat window may cover, at any window size. This game
#                                         begins with it closed. And how wide the list of players on the right is
SEND = 27                               # pixels across the round blue button of the chat that sends what was typed. All three are
#                                         for a screen at 100%: where Windows is set to more, Roblox makes them that much larger
SLOT_COOL_S = 6.0                       # a slot that placed nothing is left alone this long, then twice as long each time
SLOT_COOL_MAX_S = 300.0
MORE_MONEY = 1.15                       # a slot whose price isn't known is also tried again with this much more money
BLIND_TRIES = 3                         # clicks on spots whose preview tint could not be read
HURRY_S = 2.0                           # how often it looks at the other windows during a step that takes long
FULL = 2                                # times in a row nothing comes of a click on a green spot, before the unit counts as being at
#                                         its limit. Most of the time the game says so right away
KNOWN, TRUSTED = 2, 5                   # so many matches in a row the game has to say the same limit before it goes by that without a vain try,
#                                         and after so many more it tries again
NO_PLACE = 3                            # so often in a row nothing found a place at all, before it looks somewhere else
BLIND_S = 20.0                          # money that can't be read for this long is a problem
UNSEEN_S = 20.0                         # and so is a window without a picture
THINGS = 40                             # so many of the last things it did and saw are in a report
KEPT_S = 3.0                            # one that others lie over is only asked for a picture now and then, so its last one is good for so long
UNDER_S, HIDDEN_S = 4.0, 1.0            # and after that long without a new one it comes to the front, or already after that long when its
WAVE_S = 8.0                            # night may be over by now. No wave is shorter than this. Or when it has just begun, and nothing stands
EARLY_S = 60.0                          # there yet: every second counts then
RARELY_S = 60.0                         # for a window with nothing to do in it these waits get longer and longer, up to this
STILL_S = 300.0                         # and so is a wave that takes this long: none does
CASH_S = 15.0                           # so often it takes down the money, for a report
LOST_S = 20.0                           # and this much time in which nothing could be done is worth a word in the log
ASIDE_S, ASIDE, ASIDES = 3.0, 15.0, 6   # but after this long the camera turns by so many degrees, up to so often
ASIDE_AGAIN_S = 1.0                     # and that long after a turn that didn't help
MAX_LEVEL = 4                           # every unit in the game has three upgrades
PUSHES = 3                              # clicks in vain on the green button of a card after E bought nothing, in one match
NO_UPGRADES = 6                         # tries in vain, with enough money and before the first upgrade, until the log says what they saw
MOST_PNG = 20_000                       # bytes of the picture of a button in a report
NEXT_PRICE = 2.5                        # no upgrade costs more than this many times the unit's last price
AIMS = tuple((0, -up / REF_H) for up in (0, 28, 48))       # where to click a unit whose body it hasn't seen: its spot, then higher
#                                         up. How far away from the spot that is, as fractions of the picture
HEAD, ASIDE_OF = 0.12, 3.0              # else so far down its body, and there so many studs to the left and to the right. A click opens
#                                         whoever is in front, also up to 4 studs beside him and 7 above his feet, so of a unit behind
#                                         others only the head and the sides can be reached
BODY = HEAD, 0.5, 0.88                  # and where to click its body when nothing opened there: near its head, in the middle, at its feet
UPMOST = 6.0                            # studs above its spot at most: of one far away that row can be out of reach
LEANS = 1.0                             # and so far beside it at most
HALF = 0.8                              # and then the same places turned round, the usual ones, and so many studs to the left and to the
#                                         right: that may stick out behind another one
MISSED_COOL_S = 20.0                    # a unit that wouldn't open is left alone this long, then longer each time
MISSED_COOL_MAX_S = 300.0
BEHIND = 0.08                           # so near in the picture somebody can stand whose click opens another unit instead
YES_AGAIN_S = {"waiting": 1.5, "dim": 6.0, "pressed": 30.0}     # between clicks on YES. After a night it counts for 10 s only
SPEED_COOL_S = 5.0                      # after a click on the speed button that did nothing, then twice as long each time
SPEED_TRIES, SPEED_AGAIN = 6, 2         # so many of them, before it leaves it alone for this match, and in the next one
NO_SPEED = "1.5x speed isn't unlocked on this account: that takes a won night and joining the game's group on Roblox"
TWICE_S, TWICE_PAUSE_S = 0.6, 2.5       # a click of yours so soon after the one before it, at the same place, was a double click. Before
#                                         it does the second one, it waits so long for the first to show, and then that is left out
ENGLISH = ("it doesn't know the words on this page. If Roblox isn't in English, set its language to English (Roblox settings, "
           "Language) and join the game again. If you gave Roblox another font (Bloxstrap can do that), take that out, too")
NO_NIGHT = "the clicks you picked your last night with don't pick one here"
OPEN_COOL_S = 30.0                      # between tries to open a minimized window
SURE = 3                                # looks in a row that must show the same wave
NO_WAVE_S = 15.0                        # a match whose wave can't be read starts after this long
SIGNS_S = 4.0                           # but after this long if its money and cards are there and only the counter is hidden, or
#                                         if a slow computer sees another wave at every look
BRIGHT = 100                            # red of the title on an end screen, also while it fades in. What is behind it has less than 80
DARK = 0.1                              # of the picture is brighter than black at least, in a match and on an end screen. On the page that
#                                         only says "Teleporting." it is 0.03, and in a match it was 0.36 and more
BARE_S = 2.0                            # a match without waves, money and cards for this long is over
LOOKS, PICTURES = 3, 30                 # at the cards of the units, a second apart, before a slot counts as empty, and before it stops
#                                         waiting for the pictures on them
BOOST, TWICE = (12.0, 15.0), 0.7        # studs: a unit that only makes others stronger does so with all that are this close, and with none
#                                         further away than that. To those that have one already it is worth so much less
FRIENDS, PAYS = 3, 10                   # what it adds is a few percent of what they do. For the same money another unit or level does more
#                                         until there are so many of them, and there has been so many times as much money as it costs
AHEAD_S = 60.0                          # an account that has nothing to place but boosters waits so long for the first units of your
#                                         other accounts in its match
IN_MATCH = "match", "loading", "hidden"                    # what the window of one of those shows while its match goes on: also one
#                                                            look that it can't make out, or the window minimized for a moment
DEAR = 3                                # and its next level counts as so many times as dear
PLENTY = 3                              # with so many times as much money as a level costs, it is the time that is short, not the money
IDLE_S = 20.0                           # but it comes when there has been money for it for so long without anything being bought
BOOSTERS_COST = 1000, 1500, 2000, 15000                    # what those there are in the game cost,
LIKELY = 1000                           # and what one costs whose price can't be read
ASKS = 3                                # so often it reads on an open card what a slot's units do. In a small window the letters are too
#                                         small for that, and reading them takes a moment that every upgrade would wait for
KEEP_AWAKE_S = 600.0                    # Roblox closes a window that got no input for 20 minutes
BUTTON_WIDE, UNDER = 2.85, (-0.7, 5.4)  # studs: a button on a card above a unit, and how far to the right of the middle one and below it
#                                         the unit's spot is. So a card tells how large it is there, and whose it is
OPENS = 4.0, (-2.0, 7.5)                # studs: a click opens a unit up to so far beside it, and so far above its feet
CARD_S = 0.5                            # how long a clicked unit's card may take to open
QUICK_S = 0.1                           # and how long it waits for one where it doesn't know of a unit
SOLD_S = 1.0                            # how long the card of a sold unit may take to close
VANISH_S = 0.4                          # it closes at once, also when the game then refuses. A sold unit is gone so much later
SLIDES = 8                              # so many pictures more for a card that is still on its way to the side of the screen
STILL_SELLS_S = 30.0                    # so often it says how far it has got with that
SELL_TRIES = 3                          # on one unit of its own that won't sell
SEEMS_SOLD = 2                          # so often one may seem to be sold at the same place, if nobody knows whose they are
SAME = 4                                # pixels: a card above a unit that opens so close to where one was belongs to the same one
SEARCH_S, SEARCH_MAX_S = 60.0, 480.0    # until it looks for units that weren't sold again, then twice as long each time
STUCK_S = 180.0
LATER_S = 300.0                         # before it tries again what didn't work: picking the chosen night, reconnecting, closing a pop-up
RECONNECTS = 3                          # times it presses Reconnect in a row, before it only does so every LATER_S
RECONNECT_S = 20.0                      # between them
FADES_S = 2.0                           # so long the message can be on its way in or, after that click, out: without its button
CLOSES = 4                              # clicks on the X of a pop-up in a row
ASKED_S = 60.0                          # a question of Roblox's that nobody answers for so long is a problem
LEFT = "votes", "match", "lobby", "end", "error"        # on these, the page for picking a night is gone
FRONT_S = 60.0                          # and so is a window that can't be brought to the front for so long
SHUT = 523, 524                         # error numbers: Roblox doesn't let the account onto that server, most often after Reconnect,
ELSEWHERE, OUT = (264, 273), (267, 268)  # you opened it on another device, the game threw it out,
MOVING = range(769, 774)                # and it couldn't get from one of the game's servers to the next one
MAP_MATCH = 22.0                        # mean grey difference under which two maps count as the same


def _grid(di, dj):
    """Evenly spread places in the play area, as fractions; di and dj shift them within their cells."""
    x0, y0, x1, y1 = PLAY_AREA
    return _free([(x0 + (x1 - x0) * (i + di) / GRID[0], y0 + (y1 - y0) * (j + dj) / GRID[1])
                  for i in range(GRID[0]) for j in range(GRID[1])])


def _free(places):
    """Those that you don't stand in front of."""
    return [(x, y) for x, y in places if y < LOW or not YOU[0] < x < YOU[1]]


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
    needs: int = 0             # so much money there has to be before another try
    side: int = 0              # where the camera looked when it was placed
    stands: tuple = None       # where it is on the map of Endless, or of the night,
    under: object = None       # and how the camera stood there, as far as it knew, when it found that out
    aims: tuple = AIMS         # where to click it when others are in front of it,
    body: tuple = ()           # and where when nothing opens there, if its body was seen
    blind: bool = False        # whether the last click in vain opened nothing
    tried: tuple = ()          # what the last clicks on it did, for a report
    aim: int = 0               # and which of these is next
    misses: int = 0            # times in a row no card opened
    vain: int = 0              # so much money there was when E did nothing on a card with the name of another player
    most: int = 0              # tries since a card there said MAX, without finding one that doesn't
    ahead: frozenset = frozenset()                      # and which ones had more levels than this one when it first did (their id)
    sure: bool = False         # nothing else can be opened there
    again_at: float = 0.0

    @property
    def maxed(self):
        return self.level >= MAX_LEVEL

    @property
    def ways(self):
        """Which ways to aim at it there are. For a unit whose body it hasn't seen some of them would be the same."""
        return (0, 3, 4) if self.aims == AIMS else (0, 1, 2, 3, 4)

    def aimed(self, i, way, stud):
        """How far away from its spot to click next, or i clicks after that. It turns to the enemies, so it can lean the other way
        by now (1). And if that wasn't its body (2), where units usually are. Or somebody else's stands in front of it, and only its left
        (3) or its right half (4) can be seen. But never where there are buttons, or further out than the unit itself: a camera that has
        turned can have moved it to the edge. When the last click opened nothing, there is nobody in front of it, so then it is its body
        and not what is beside it. stud: how large one is where it stands, as a fraction of the picture's width."""
        right, down = (AIMS if way == 2 else self.blind and self.body or self.aims)[(self.aim + i) % len(AIMS)]
        if way > 2:
            right += (HALF if way == 4 else -HALF) * stud
        right, (x0, y0, x1, y1) = -right if way == 1 else right, PLAY_AREA
        y = min(max(self.fy + down, min(self.fy, y0)), max(self.fy, y1))
        x = min(max(self.fx + right, min(self.fx, x0) if y < BUTTON else x0), max(self.fx, x1))
        return x - self.fx, y - self.fy

    @property
    def next_cost(self):
        """What its next level most likely costs at least."""
        return max(self.needs, int(self.last_cost * 1.4))


@dataclass
class Slot:
    key: str
    price: int = 0             # read off its card, or learned from the money drop when it was placed
    booster: bool = None       # whether it hits nobody, and only makes those around it stronger. None while that isn't known
    says: bool = None          # the same, as an open card of one of its units says it,
    kept: bool = False         # and whether its picture is known by now
    asked: int = 0             # how often such a card was read for that
    floor: int = 0             # money it was too little at
    tried_at: float = -100.0
    refused: int = 0           # times in a row it wasn't placed although it wasn't red there
    cool_until: float = 0.0
    capped: bool = False       # at its limit, for this match


@dataclass
class Tries:
    """What came of holding a unit from one slot over the spots of one side."""
    vain: int = 0              # times in a row everything was red,
    refused: int = 0           # and how many of them were after all of the good ones
    cool_until: float = 0.0
    spots: Counter = field(default_factory=Counter)        # how often it was held over a spot in vain


@dataclass
class Side:
    """One direction the camera can look in, and what is known about it."""
    walked: bool = None        # whether enemies walk there. None while it is looking for some
    since: float = 0.0         # when it turned there last
    looks: int = 0
    bars: list = None          # the enemies at the last look
    trail: dict = field(default_factory=dict)              # pieces of the floor they have walked on, and when the first one did
    leaving: list = field(default_factory=list)            # where the ones are that have got as far as anybody ever has
    drawn: set = field(default_factory=set)                # and those where the path is drawn on it
    middle: tuple = None       # the middle of that, in studs to the right and ahead, if it is there
    seen: deque = field(default_factory=lambda: deque(maxlen=len(WAVERS)))                 # what the last looks made out of it,
    glances: int = 0           # how often it has looked for it,
    hurry: int = len(WAVERS)   # how many of the next times come right away,
    floor_at: float = 0.0      # when it may do so again after that,
    agrees: int = 0            # and how often in a row the camera looked down as far as it had thought
    new: set = field(default_factory=set)                  # those of them that can't be seen from another side they walk on
    full: int = 0              # times in a row a unit found nothing but red
    heat: PathHeat = field(default_factory=PathHeat)
    bad: set = field(default_factory=set)                  # spots that were red
    tries: dict = field(default_factory=lambda: defaultdict(Tries))
    picture: object = None     # what it looked like when the camera turned away
    astray: bool = False       # it has turned back here, but doesn't know yet where the units are now

    def in_vain(self):
        """How often in a row everything was red here."""
        return sum(it.vain for it in self.tries.values())

    def when(self, piece):
        """When somebody walked there first. A piece beside the others can turn up much later, so it counts like those."""
        x, y = piece
        return min(self.trail[p] for p in itertools.product((x - 1, x, x + 1), (y - 1, y, y + 1)) if p in self.trail)

    def path(self):
        """The pieces of the floor that are the enemies' path: where some have walked, and how that goes on if it is drawn on the
        floor. Not all of what is drawn: there can be other paths, and the first pieces are the most useful. But as long as nobody
        has walked here, that is all there is to go by."""
        if not self.trail:
            return set(self.drawn) if self.middle else set()
        gap = lambda p, q: max(abs(p[0] - q[0]), abs(p[1] - q[1]))
        ends = {min(self.drawn, key=lambda q: gap(p, q)) for p in self.trail} if self.drawn else set()
        path, rest = set(self.trail), set(self.drawn)
        more = {q for q in ends if any(gap(p, q) <= AT_DOOR for p in self.trail)}
        for _ in range(GOES_ON):
            path, rest = path | more, rest - more
            more = {q for q in rest if any(gap(p, q) <= 2 for p in more)}
        return path


@dataclass
class Match:
    started: float
    sig: object = None
    partly: bool = False       # it has forgotten what it knew of this one, so there can be more of its units than it knows
    shape: tuple = None        # how high and wide the picture is
    left: list = field(default_factory=list)               # when somebody got to the end of the path and was gone then
    night: object = None       # what it plays, if that was chosen in the app
    came: float = None         # since when enemies are out, or since the camera was turned after that
    looked: int = 0            # how often it was turned before that, to find the path,
    sought: int = 0            # and so often on Endless, until it could see where on its map it is
    turns: int = 0             # and after it, before the first unit was down
    facing: float = 0.0        # how far it has turned until then
    eye: object = camera.Eye()                             # how the camera stands,
    upright: dict = field(default_factory=dict)            # and what each view until then said about how far it looks down
    map: object = None         # the map of Endless, or of the night if it knows that one,
    proven: bool = False       # whether enemies walk where the path is on it,
    view: object = None        # where the camera stands on it,
    view_at: float = 0.0       # when it may look for that again,
    sights: list = field(default_factory=list)             # what it saw when it found out how it stood, the last times: (view, sight),
    check_at: float = 0.0      # when it compares that with what it sees now,
    check_s: float = MAP_AGAIN_S                           # and how long after that it does so again,
    strayed: Counter = field(default_factory=Counter)      # how often another direction was wrong, though it had fitted better,
    seen_at: float = 0.0       # when it was sure about it last,
    map_in: int = 0            # the look it looked for that in,
    still: bool = False        # whether the camera stood still there,
    missed: int = 0            # how often in a row it didn't find it,
    within: float = 999.0      # and how far away from there units can be placed
    at: int = 0                # the side it looks at. They are counted from where it looked when the first unit was placed
    sides: dict = field(default_factory=lambda: {0: Side(walked=True)})
    stuck: bool = False        # the camera can't be turned here
    health: float = None       # what the base has left, 0 to 1
    glance: float = None       # the same at the last look: only when two agree, it counts
    losses: float = 0          # how often it has lost some since it last looked round
    hurt: list = field(default_factory=list)               # when that was, in seconds, and what was left
    round: list = None         # the sides it still has to look at
    all_round: bool = False    # those are all the others, and not only the ones it knows from the match before
    rounds: int = 0            # how often that was in vain
    look_at: float = 0.0       # when it may do so again
    known: list = field(default_factory=list)              # directions in which enemies walked in the match before, in degrees
    chat: tuple = (0.0, 0.0)   # up to here from the top left it is known to be covered by the chat, as fractions
    yes: str = None            # what its end screen showed last, see vision.yes_state,
    asked: int = 0             # how often it has clicked YES there,
    late: float = 0.0          # for how many seconds that had been there at the first click,
    held: str = ""             # and what kept it from doing so
    gap: float = 0.0           # the longest time between two looks in which it saw something, in seconds
    waited: Counter = field(default_factory=Counter)       # for how many seconds nothing could be done here, and why
    fits: set = field(default_factory=set)                 # the slots of which a card was where it has to be for the unit it clicked,
    fronts: int = 0            # and how often the card of another one of its units opened instead
    vain: Counter = field(default_factory=Counter)         # what it saw when it tried to upgrade a unit and nothing came of it
    pushed: int = 0            # how often a click on the button of a card bought nothing either,
    ups: int = 0               # how many upgrades it has bought, and how often there was enough for one, but it got none
    failed: int = 0
    odd: Counter = field(default_factory=Counter)          # how many digits the prices had that can't be right, and the green button
    odd_button: object = None  # of the last such card
    row: object = None         # the buttons of the last card that did nothing, as they were in the window
    spent: int = 0             # what it has paid,
    bought: tuple = None       # when it saw that change last, and to what, or when there was too little for a booster,
    idle: float = 0.0          # and how many seconds ago that was
    got: deque = field(default_factory=deque)              # and that with the money there was, at the last looks: (when, how much)
    purse: tuple = None        # when it began to save for the first unit on another side, and the money it had then
    money: int = None          # what there was at the last look, and now and then: (how many seconds after the start, how much)
    cash: deque = field(default_factory=lambda: deque(maxlen=40))
    units: list = field(default_factory=list)
    slots: dict = field(default_factory=dict)
    cards: set = field(default_factory=set)              # the slots with a unit in them; empty while that isn't known
    cards_at: float = 0.0      # when it may look at them again,
    looks: int = 0             # and how often it has seen some
    turn: str = "place"
    wave: int = None           # None until it could be read
    wave_at: float = 0.0       # when that one began
    total: int = None          # waves this night has; None on Endless
    to_sell: list = None       # where to click to end an Endless run, once it is time
    sold: int = 0              # units, in this run
    searches: int = 0          # how often it has looked for all of them,
    had: int = 0               # how many were sold before the last time,
    sell_at: float = 0.0       # and when it does so again,
    pause: float = 0.0         # that long after the last time
    others: list = field(default_factory=list)             # where the cards are that belong to somebody else, or do nothing
    theirs: int = 0            # so many cards belonged to other players,
    deaf: int = 0              # and so many units of its own didn't sell
    button: bool = False       # a click on Sell has sold a unit that X didn't, so that comes first for the next ones
    told: int = None           # how many were sold when it last said so
    said_at: float = None      # when it last said how far it has got, after how many seconds it says so again,
    say_s: float = STILL_SELLS_S
    saw: str = "nothing yet"   # and what came of the last click
    doubted: set = field(default_factory=set)              # what stood on cards of others that it has tried to sell all the same
    sales: Counter = field(default_factory=Counter)        # how often another card opened at a place where it had just sold one
    blind: float = None        # since when its money can't be read
    aside: float = 0.0         # how far it has turned because of that,
    aside_at: float = 0.0      # and when it may do so again

    @property
    def endless(self):
        return self.wave is not None and self.total is None

    @property
    def side(self):
        return self.sides[self.at]

    def walks(self, s):
        """Whether it is known that enemies walk on that side."""
        s %= camera.SIDES
        return s in self.sides and self.sides[s].walked is True


class Bot:
    def __init__(self, win, cfg, log, number=1):
        self.win, self.cfg, self.log, self.number = win, cfg, log, number
        self.name, self.own = f"Account {number}", {}      # its real name once that is known, and what you chose for it
        self.mine, self.paid = None, Counter()     # what stands on the cards of its own units, once that is proven, and where it has paid
        self.T = Templates()
        self.money, self.waves, self.prices = MoneyReader(), WaveReader(), PriceReader(config.FILE.parent / "boosters")
        self.tints = self.cards = False            # a green preview, or a unit's card, was seen here before: so they can be
        self.aside = False                         # and the cards are at the side of the screen, where they may slide in
        self.misread = False                       # one of them said MAX, and there was another level all the same
        self.told = {}                             # what the open cards said that a slot's units do: (its picture, that, how often read)
        self.limits = {}                           # how many units of a slot, at that price, the game has let it place
        self.known = {}                            # and for the same night and loadout: [that number, how many matches in a row the game
        #                                            itself has said so, and how many have gone by it since]
        self.forgot = False                        # it has dropped what it knew of a match that still goes on: the next one is that one
        self.cut_short = False                     # the last step didn't get to its end
        self.screen, self.since, self.frame, self.hits = "none", time.monotonic(), None, {}
        self.match = self.last = None              # the match being played, and the one before
        self.counter, self.same = None, 0          # what the wave counter said, and for how many looks
        self.took = deque(maxlen=40)               # how many seconds the last looks took
        self.dark = None                           # since when the window has given no new picture
        self.got, self.got_at = None, time.monotonic()       # the last one, until something is done there, and when that was
        self.old = self.decided = False            # whether there was no new one at the last look, and whether it knows what the last one is for:
        self.plan = None                           # the step that it leads to
        self.uncounted = True                      # this match isn't in the stats yet
        self.left = False                          # you have left the game yourself while it was stopped here
        self.odd_font = False                      # this Roblox has another font, and it hasn't read anything there yet
        self.christmas = False                     # the night that was voted for is one of the event
        self.endless, self.endless_game = False, None        # the last match was Endless, unless it was in the lobby since; and
        self.waits = None                          # which game that was. When it pressed Play Again after it, until the next match
        self.games = []                            # the boxes of the games on a page for picking without the title of the one for
        self.untitled = 0                          # nights, so many looks at it, and whether there were nights on it after all
        self.nights_here = False
        self.yours = False                         # the next game of Endless is yours to pick if it doesn't know which you want
        self.stats = {"wins": 0, "losses": 0, "lost_in_a_row": 0, "runs": 0, "best_wave": 0, "placed": 0, "upgrades": 0, "sold": 0}
        self.todo = None
        self.clicks, self.clicked_at = [], 0.0     # all clicks on the page for picking a night but VOTE, and when the last was
        self.who = None                            # whose that was: "you", "it", or nobody's yet since the page is there
        self.learned = None                        # how you have just picked a night, and which page that was on
        self.learned_as = "vote_steps"
        self.in_vain = 0                           # how often all the clicks it knows by now didn't pick one on this page
        self.others_did, self.turned = 0, None     # matches in a row that took the other clicks, and the ones it turned round
        self.row = 0                               # clicks since it began with those
        self.looks, self.looked_at = 0, time.monotonic()    # how often it has seen something here, and when it last did
        self.fresh = False                         # nothing was done here since the last look
        self.next_at = 0.0
        self.hurry = lambda: False                 # whether there is an end screen in another window that can't wait,
        self.others_at = 0.0                       # and when a step last asked for that
        self.others = lambda: ()                   # those of your other accounts
        self.server = ""                           # which of the game's servers this window is on, if Roblox's log says so
        self.said = set()
        self.touched = time.monotonic()            # the last time this window got any input
        self.came_at = -100.0                      # and when it last came to the front only so that it could be seen, and how often in
        self.peeks = 0                             # a row there was nothing to do then
        self.trail = deque(maxlen=THINGS)          # what it did and what it saw last, and when
        self.speed_at = self.vote_at = self.open_at = 0.0
        self.yes_at, self.asks = -100.0, 0         # the last click on YES, and how many there were on this end screen
        self.reconnects, self.reconnect_at = RECONNECTS, -LATER_S
        self.closes, self.close_at = 0, 0.0        # clicks on the X of the pop-up that is there, and when the next one may come
        self.picker = self.asked = None            # the one that is picking a night, and which it has voted for
        self.plays = None                          # (game, night) that gets played, by the page with the votes
        self.before = None                         # the picker that was on this page before it
        self.came_up = False                       # whether it has brought this page to the front only to see all of it. "due": it will
        self.chat_open = False                     # whether Roblox's chat is known to lie open over the top left corner in this match
        self.behind_at = None                      # since when it can't be brought to the front, and when that failed last
        self.behind = 0.0
        self.gave_up, self.again_at = None, 0.0    # the night it couldn't pick, and when it tries that one again
        self.again = None                          # when you pressed Start, so it tries that at once
        self.other_nights = 0                      # how often in a row another night got played than the one it voted for
        self.speed_left = SPEED_TRIES
        self.bare_at = None                        # since when the match has had neither waves, nor money, nor cards
        self.trouble = None                        # what was wrong at the last look
        self.reported = {}                         # and in which match it last told of each trouble
        self.played = None                         # the last picture that it took for a match
        self.seen = Seen()                         # for the window that shows what it sees

    def _in_lobby(self):
        """What to do there, and after a night also why it wasn't played again."""
        m = self.last
        if m is None or self.page != "end" or m.yes not in ("waiting", "pressed") and not (m.asked or m.held):
            return "in the lobby: walk into an elevator, it takes over from there"
        why = ("Play Again was pressed, but the game went back anyway" if m.yes == "pressed" else
               f"Play Again didn't react to {m.asked} click" + "s" * (m.asked != 1) if m.asked and m.yes == "waiting" else
               f"Play Again was clicked {m.asked} time" + "s" * (m.asked != 1) + ", but the game went back anyway" if m.asked else
               "you used the mouse while Play Again was there" if m.held == YOURS else
               "another window was in front of Play Again" if m.held else "it was too late for Play Again")
        return f"back in the lobby: {why}. Walk into an elevator"

    def say_once(self, key, text):
        if key not in self.said:
            self.said.add(key)
            self.log(self.name, text)

    def state(self):
        """What this window is doing, in a few words."""
        m = self.match
        if self._unseen():
            return "Can't see it"
        if self.screen == "question" or self.closes >= CLOSES:
            return "Roblox asks something"
        if self.odd_font:
            return "Can't read its font"
        if self.screen == "match" and m is not None:
            if m.to_sell is not None:
                return "Selling units"
            if m.wave is None:
                return "In a match"
            return f"Endless, wave {m.wave}" if m.endless else f"Wave {m.wave} of {m.total}"
        if self.screen == "choose" and self._knows_page() and (
                self.picker is not None and self.picker.failed if self.picks_itself() else self.in_vain >= 2 * len(self._ways())):
            return "Pick a night"
        if self.screen == "choose" and self.who == "you" and time.monotonic() < self.vote_at:
            return "Waits while you pick"
        if self.screen == "loading" and time.monotonic() - self.since > STUCK_S:
            return "Stuck? Have a look"
        if self.screen == "error":
            return "Reconnecting" if self._stays_out() is None else "Disconnected"
        return {"hidden": "Minimized", "lobby": "In the lobby", "choose": "Picking a night", "votes": "About to start",
                "end": "Match over", "none": "Looking"}.get(self.screen, "Loading")

    def story(self):
        """What it knew about this match, or the one before, for a report. And what the sides it isn't looking at look like."""
        m, first, now = self.match or self.last, self._picking_story(), time.monotonic()
        if self.trail:
            first.append("the last things: " + " | ".join(f"{now - when:.1f} s {what}" for when, what in self.trail))
        if m is None:
            return "\n".join(first), []
        many = Counter(u.side for u in m.units)
        lines = [f"side {s}: {'enemies' if it.walked else 'nobody'}, {len(it.trail)} pieces of their path, {many[s]} units"
                 + (", no room left" if it.full >= NO_PLACE else "") for s, it in sorted(m.sides.items())]
        lines += [f"slot {u.slot}, level {u.level}, side {u.side}, at {u.fx:.2f} {u.fy:.2f}" + self._how_far(m, u)
                  + (f", missed {u.misses}" if u.misses else "") + (f", clicks: {'; '.join(u.tried)}" if u.tried else "") for u in m.units]
        if m.map:
            lines.append(f"knows the map: {'Endless' if m.map is endless else m.map.name}"
                         + (f", fits {m.view.fits:.2f}" if m.view else ", but can't see it")
                         + (f", turned {m.sought} times to find it" if m.sought else "")
                         + (f". Wrong directions: {', '.join(f'{n} {what}' for what, n in m.strayed.items())}" if m.strayed else "")
                         + (", you stand at {:.0f} {:.0f}, it looks {:.0f} degrees round".format(*m.view.you(), math.degrees(m.view.turn))
                            if m.view and m.map is endless else ""))
        if m.upright or m.seen_at:
            sure = m.seen_at or camera.tilt(sum(m.upright.values()))
            lines.append(f"the camera looks down {m.eye.down:.3g} degrees" + ("" if sure else ", but that is a guess"))
        lines.append("cards of units: " + ("none seen" if not self.cards else "at the side of the screen" if self.aside else "above the unit")
                     + (", one said MAX by mistake" if self.misread else "")
                     + (f", {m.fronts} times the one of a unit in front opened" if m.fronts else ""))
        if m.vain:
            lines.append("upgrades in vain: " + ", ".join(f"{n} x {what}" for what, n in m.vain.most_common()))
        if m.odd:
            lines.append("prices that can't be right: " + ", ".join(f"{n} x {digits} digits" for digits, n in m.odd.most_common()))
        if m.odd_button is not None:                     # as it was, dot by dot: what is wrong with it can't be seen in a JPEG
            png = cv2.imencode(".png", m.odd_button)[1].tobytes()
            lines.append(f"the button of the last one, a PNG in hex: {png.hex()}" if len(png) < MOST_PNG else "its button is too large to send")
        lines += [f"slot {s.key}: ${s.price:,}" + (", at its limit" if s.capped else f", refused {s.refused}" if s.refused else "")
                  for s in m.slots.values()]
        if m.wave is not None:
            lines.append(f"the last wave it saw: {m.wave}" + (f", {time.monotonic() - m.wave_at:.0f} s ago" if m.wave_at else ""))
        if m.to_sell is not None:
            lines.append(f"selling: {m.sold} sold, {m.theirs} cards of other players, {m.deaf} didn't react, "
                         f"its own name is {'known' if self.mine else 'not known yet'}")
        lines.append("money " + (", ".join(f"${much:,} after {after:.0f} s" for after, much in m.cash) or "never seen"))
        lines.append("health " + (", ".join(f"{left:.2f} after {after:.0f} s" for after, left in m.hurt[-20:]) or "never lost"))
        lines += [f"{much:.0f} s lost {why}" for why, much in m.waited.items()]
        if self.took:
            lines.append(f"a look takes {np.median(self.took):.2f} s, the longest time between two was {m.gap:.0f} s")
        if self.match is None:
            late = f", the first after {m.late:.0f} s" if m.asked else ""
            lines.append(f"YES: {m.asked} clicks{late}, the last look at it: {m.yes}" + (f". {m.held}" if m.held else "") if m.yes else
                         "no end screen seen")
        return "\n".join(first + lines), [it.picture for s, it in sorted(m.sides.items()) if it.picture is not None and s != m.at]

    def _did(self, what, *at):
        """Notes what it does in its window, for a report."""
        if at:
            x, y, w, h = self.win.client_rect()
            what += f" {(at[0] - x) / max(1, w):.2f} {(at[1] - y) / max(1, h):.2f}"
        self.trail.append((time.monotonic(), what))

    def _picking_story(self):
        """How far it has got with picking a night, for a report."""
        picker, lines = self.picker or self.before, []
        if picker is not None:
            lines.append("picking: " + picker.story())
        if self.screen == "choose" and self.frame is not None and not self.picks_itself():
            page = self._picks()
            lines.append(f"picking: goes by your clicks, {len(self.clicks)} of {len(self._steps())} done, {self.in_vain} times in vain. The "
                         f"page: games {', '.join(box.colour for box in page.games) or 'none'}; nights "
                         f"{', '.join(box.colour for box in page.nights) or 'none'}; VOTE {'lit' if page.vote else 'not lit'}")
        return lines

    def close_up(self):
        """The buttons of the last card that did nothing, for a report: what they say is too small in its other pictures."""
        m = self.match or self.last
        return m.row if m is not None else None

    @staticmethod
    def _how_far(m, u):
        """How far that unit stands from where the enemies walk, as far as it knows."""
        if u.stands and m.map and m.map is not endless:
            return f", {m.map.away(*u.stands):.0f} studs from the path"
        path = m.sides[u.side].path() if u.side in m.sides else ()
        if not path or not m.shape:
            return ""
        right, ahead = m.eye.ground(u.fx, u.fy, m.shape)
        return f", {min(math.hypot(x * CELL - right, y * CELL - ahead) for x, y in path):.0f} studs from the path"

    def problem(self):
        """What is wrong with a window that is played, or None."""
        now = time.monotonic()
        if self.screen == "question" and now - self.since > ASKED_S:
            return "Roblox asks something in front of the game"
        if self.closes >= CLOSES and now >= self.next_at:
            return "one of Roblox's pop-ups doesn't close"
        if self.behind_at is not None and self.behind - self.behind_at > FRONT_S > now - self.behind:
            return "can't bring the window to the front"
        if self.screen == "lobby" and self.last is not None and not self.left:
            return "back in the lobby after a match"
        if self.screen == "error" and self.hits.get("number") not in ELSEWHERE:
            return f"lost the connection, error {self.hits.get('number')}"
        if self.screen == "choose" and self.picker is not None and self.picker.failed:
            return f"couldn't pick the night: {self.picker.failed}"
        if self.screen == "votes" and self.other_nights:
            return "another night gets played than the chosen one"
        if self.screen == "end":
            if self.hits.get("strange"):
                return "an end screen it doesn't know"
            if self.asks >= 3 and self.frame is not None and yes_state(self.frame) == "waiting":
                return "the game doesn't react to clicks"
            if self.hits.get("you_lost") and self.last is not None and not self.last.endless:
                return "lost the night" + ("" if self.last.units else " without placing a unit")
        if self.match is not None and self.match.blind is not None and now - self.match.blind > BLIND_S:
            return "can't read the money"
        if self.match is not None and self.match.told == 0 == self.match.sold and self.match.units:
            return "can't sell its units"
        if self.screen == "match" and self.match is not None and self.match.wave_at and now - self.match.wave_at > STILL_S:
            return "the wave hasn't changed for 5 minutes"
        if self.waits is not None and now - self.waits > STUCK_S and self.screen in ("choose", "loading") and (
                self.endless or self._on_endless()):
            return "stuck after Play Again on Endless"
        if now - self.since > STUCK_S:
            return {"loading": None if self.odd_font else "stuck on a screen it doesn't know",
                    "choose": "picking the night doesn't work" if self._both() else None}.get(self.screen)

    # ------------------------------------------------------------ looking (no input)
    def _unseen(self):
        """Whether the window has had no picture for a while, although it is open. Then it plays blind: it can't press Play Again
        either, and the game sends the account to the lobby."""
        return self.dark is not None and time.monotonic() - self.dark > UNSEEN_S

    def _may_be_over(self, now):
        """Whether Play Again may be there, or come up any moment: it is, or the last wave has come, or could have since it last saw one."""
        m, blind = self.match, self.since if self.screen == "hidden" else self.dark
        gone = now - blind if blind is not None else 0.0
        return self.screen == "end" or self.screen in ("match", "hidden") and bool(m and m.total) and (m.total - m.wave) * WAVE_S <= gone

    def _is_under(self, now, seconds):
        """Whether it has had no new picture of this window for so long because others lie over it. In front only something that always
        stays on top can do that, and then there is no use in bringing it there."""
        return (self.dark is not None and now - max(self.dark, self.came_at) >= self._patience(now, seconds)
                and system.under(self.win.hwnd) and system.front() != self.win.hwnd)

    def _patience(self, now, seconds):
        """That time doubles with every look in front that was for nothing: it takes your own window away. It stays short in a match, where
        money comes in, and while the next page has to come up any moment."""
        if self.screen == "match":
            longest = 4 * UNDER_S if seconds >= UNDER_S and not self._may_be_over(now) else UNDER_S
        else:
            longest = 2 * UNDER_S if self.screen in ("end", "loading", "choose", "votes") and now - self.since < EARLY_S else RARELY_S
        return min(seconds * 2 ** min(self.peeks, 9), max(seconds, longest))

    def hurries(self, now, seconds=HIDDEN_S):
        """The same when its night may be over by now, or when it is minimized then. That can't wait for its turn."""
        return self._may_be_over(now) and (self.win.minimized() or self._is_under(now, seconds))

    def _newest(self):
        """A picture of its window, or None. One that others lie over gives a new one only now and then, no matter who asks. So whoever
        gets that keeps it for the rest, for a while."""
        img, now = system.grab(self.win), time.monotonic()
        if img is not None:
            self.got, self.got_at = img, now
        self.old = img is None
        self.dark = (self.dark or self.got_at) if self.old else None
        return self.got if self.got is not None and (not self.old or now - self.got_at < KEPT_S and system.under(self.win.hwnd)) else None

    def observe(self):
        self.win.soon = self._may_be_over(time.monotonic())
        img, before = self._newest(), self.frame
        if self.old and self.win.minimized():
            self.old, self.dark, self.frame, self.got_at = False, None, None, time.monotonic()
            self._now_on("hidden", {})
            return
        self.frame, same = img, self.old and img is not None and img is before
        self.decided = self.decided and same
        if img is None:
            if self._unseen():
                self.say_once("unseen", "can't see this window" + (
                    ', another one lies over it. With "Stop white flashes" on it can only play in front, and it goes there once you leave '
                    "the mouse alone" if system.under(self.win.hwnd) else ": it gives no picture"))
            return
        if same:                                       # it knows that one
            return
        if not self.peeks:                             # else that one is from the front, and it is under the others again right after
            self.said.discard("unseen")
        self.looks, now = self.looks + 1, time.monotonic()
        if self.match is not None:
            self.match.gap = max(self.match.gap, now - self.looked_at)
        self.looked_at = now
        screen, hits = classify(img, self.T, self.games)
        if screen == "match" and is_dark(img):         # on its way to the next server. The speed button is still there
            screen, hits = "loading", {k: v for k, v in hits.items() if k == "popup"}
        wave = self.waves.read(img) if screen == "match" else None
        if self._is_bare(img, screen, hits, wave) and time.monotonic() - self.bare_at >= BARE_S:
            screen, hits = "end", {"yes": yes_place(img), "strange": True}
        self._now_on(screen, hits)
        self.odd_font = self.odd_font and screen != "match"          # else it has read the speed, so it can read that one
        if self.odd_font:
            self.say_once("font", "Bloxstrap has put another font into this Roblox, and the app can't read the game with that. Take it out "
                                  "there under Mods > Use custom font, then start Roblox again")
        elif screen == "loading" and time.monotonic() - self.since > STUCK_S:
            self.say_once("stuck", "there has been nothing it knows in this window for 3 minutes, so it can't go on by itself. Have a look "
                                   "at it. It reads the game's words and numbers, so Roblox has to be in English and have its own font "
                                   "(Bloxstrap can change that one)")
        self.fresh = True
        if screen not in ("error", "loading", "question") and time.monotonic() - self.reconnect_at >= RECONNECT_S:
            self.reconnects = RECONNECTS               # sooner it could be the old picture, before the message comes back
            self.said.discard("later")
        if "popup" not in hits:
            self.closes, self.close_at = 0, 0.0
            self.said.discard("popup")
        if screen == "question" and time.monotonic() - self.since > 2:         # sooner it could be an error that is just opening
            self.say_once("question", "Roblox asks something in this window, so it waits until you have answered")
        if screen in ("end", "choose", "votes", "lobby"):
            self.last, self.match = self.match or self.last, None
        elif screen == "match":
            if wave or self.played is None or self.match is not None and self.match.wave is None:
                self.played = img                      # not the black ones after it, on which only the speed button is left
            if hits["speed"][0] == "1.5x" and self.speed_left < SPEED_TRIES:
                self.speed_left, self.speed_at = SPEED_TRIES, 0.0
                self.log(self.name, "speed set to 1.5x")
            self._see_wave(img, wave)
            if self.match is not None:
                self._see_shape(img)
                if self.match.came is None and self.match.wave != 0:       # what has moved before was something else
                    self.match.came, self.match.side.heat = time.monotonic(), PathHeat()
                self.match.side.heat.add(img)
                self._see_health(img)
                if not self.match.units and not self.match.view and self.match.to_sell is None:
                    self._see_floor(img)
                if self.match.side.walked is None or self._left():
                    self._see_enemies(img)
                    self._check_map()
        if screen == "votes":
            self.christmas = self.christmas or is_christmas(img)
        elif screen in ("choose", "lobby"):
            self.christmas, self.plays = False, None
        self._see_endless(img)
        if self.screen == "lobby":
            self.say_once("lobby", self._in_lobby())
        if self.screen == "choose" and self._knows_page() and not self._both() and not self.wanted():
            self.say_once("novote", "pick a night yourself: it remembers it, difficulty too, and picks the same next time")
        if screen in LEFT:
            self._see_night(img)
        if self.wanted() != self.gave_up and ("night" in (self.gave_up or {}) or self.screen == "choose" and self._knows_page()):
            self.gave_up = None                        # you chose another one meanwhile
        failed = self.picker is not None and self.picker.failed
        if self.again or failed and self.picker.want != self.wanted():
            begun, self.again, self.gave_up, self.came_up = self.again, None, None, False
            if begun:
                self.chat_open = False
                self.said.discard("chat")
            self.said.discard("pick")
            if begun and self.clicked_at < begun and self.picks_itself():      # so you are done with your own clicks there
                self.vote_at = 0.0
            if failed:
                self.before, self.picker, self.vote_at = self.picker, None, 0.0

    # ---- Endless: it has a page of its own for picking the game, and everybody expects a run to be followed by the next one
    def _see_endless(self, img):
        """Whether it is Endless that gets played here, and which game of it."""
        screen, m = self.screen, self.match
        if screen == "choose":
            self.untitled = 0 if "choose_game" in self.hits else self.untitled + 1
            self.games = self.hits.get("games", self.games)
            self.endless_game = self.endless_game or self._clicked_game(self.cfg.get("endless_steps") or [])
        elif screen == "votes":
            game = self.hits["endless"] = endless_game(img)
            if game:
                self.endless, self.endless_game, self.nights_here = True, game, False
            elif (self.endless or self.untitled) and chosen(img):
                self.endless, self.nights_here = False, True
        elif screen == "lobby":
            self.endless, self.yours = False, True
        elif screen in ("match", "end"):
            self.yours = False
            if m is not None and m.wave is not None:
                self.endless = m.endless

    def _clicked_game(self, steps):
        """The game that those clicks pick on the page of Endless, or None."""
        h, w = self.frame.shape[:2]
        return next((i for x, y, *_ in steps[::-1] for i, box in enumerate(self.games, 1) if box.has(x * w, y * h)), None)

    def _on_endless(self):
        """Whether the page for picking is the one of Endless: the title of the one for nights isn't on it. At the first look it
        could still be on its way, unless the last match was Endless, too."""
        return not self.nights_here and self.untitled > (0 if self.endless else 1)

    def _knows_page(self):
        return "choose_game" in self.hits or self.nights_here or self._on_endless()

    def wanted(self):
        """What it picks by itself, or None when it goes by your clicks: the night chosen in the app. Without one it is the game
        that was played last on the page of Endless, or the first one."""
        night = night_of(self.cfg)
        if self.cfg.get("night") or not self._on_endless() or night is None and self.yours and not self.endless_game:
            return night
        return {"game": self.endless_game or 1}

    def picks_itself(self):
        """Whether it goes for that one, and not for the one you picked last."""
        night = self.wanted()
        return night is not None and (night != self.gave_up or time.monotonic() >= self.again_at)

    def _see_night(self, img):
        """What came of picking a night. Says which one gets played if it has voted."""
        if self.who == "you" and self.screen in ("votes", "match"):
            self.learned, self.learned_as, self.in_vain = self.clicks[:], self._kept_as()[0], 0
            if self.picker is not None and self.picker.failed:              # it goes by your clicks from now on
                self.gave_up, self.again_at = self.picker.want, math.inf
        elif self.who == "it" and self.screen == "votes" and self.picker is None:
            self.others_did = self.others_did + 1 if self.in_vain // 2 % 2 else 0
            if self.others_did == 2:
                self.others_did, self.turned = 0, self._both() if self.turned != self._both() else None
        if self.picker is not None:
            self.asked = self.picker.want if self.picker.voted else None
            self.before, self.picker = self.picker, None
        self.who, vote = None, (self.learned or self._steps())[-1:]
        if self.screen != "votes":
            self.before, self.clicks, self.in_vain, self.vote_at = None, [], 0, 0.0
        self.came_up = False
        self.row = 0
        if self.untitled and self.screen in ("votes", "match"):
            self.endless = self._on_endless()
        self.games, self.untitled, self.nights_here = [], 0, False
        self.waits = self.waits if self.screen == "end" else None
        while self.clicks and self.clicks[-1] in vote:         # a vote that is turned down leads back to the same page, and
            self.clicks.pop()                                  # all but the vote is still picked there
        here = chosen(img) if self.screen == "votes" and (self.asked or not self.plays) else None
        night = self.asked and here
        game = {"game": self.hits["endless"]} if self.asked and self.hits.get("endless") else None
        if game:
            self.log(self.name, f"playing {name_of(game)}" if game["game"] == self.asked["game"] else
                     f"{name_of(game)} gets played, not Game {self.asked['game']}")
        if night:
            night["level"] = night["level"] or "Nightmare"
            if night["game"] > 9:                      # an event that it doesn't know: the number tells nothing then
                night["game"] = self.asked["game"]
            self.other_nights = 0 if night == self.asked else self.other_nights + 1
            self.log(self.name, f"playing {name_of(night)}" if night == self.asked else
                     f"{name_of(night)} gets played, not {name_of(self.asked)}")
            if self.other_nights > 1 and self.cfg.get("vote_steps"):       # better the clicks that you made
                self.gave_up, self.again_at = self.asked, math.inf
                self.log(self.name, f"that happened {self.other_nights} times in a row, so from now on it plays the one you picked last. Press Start "
                         "again to go back to the night chosen in the app")
        if here:
            self.plays = here["game"], here["night"]
        if night or game or self.screen != "votes":
            self.asked = None

    def picking(self):
        """Whether the click that was just noticed belongs to the night picker. The page can have changed since, because of
        that very click, so the last look counts. Unless it has done something here itself after that."""
        pages = ("choose", "loading", None) if self.who else ("choose",)       # the later ones look like nothing it knows
        if self.fresh and ("popup" in self.hits or self.screen in ("question", "error")):
            self.fresh = False                         # that one was for the box, and it may be gone for your next one
            return False
        return self.fresh and self.screen in pages or self.sees() in pages

    def is_beside(self, x, y):
        """Whether a click there was beside all there is to pick: then you only wanted the window. After one that wasn't, you are
        picking, and all of them count."""
        if self.screen != "choose" or self.who == "you" or self.picker is not None and self.picker.failed:
            return False
        looks = self.frame, system.grab(self.win)      # it may have picked something here itself since the last one
        return all(img is not None and is_beside(img, self._title(), self.games, x * img.shape[1], y * img.shape[0]) for img in looks)

    def sees(self):
        """The screen at this very moment, or "popup" if there is one in front: the last look can be a while ago."""
        img = system.grab(self.win)
        screen, hits = classify(img, self.T, self.games) if img is not None else (None, {})
        return "popup" if "popup" in hits else screen

    def _is_bare(self, img, screen, hits, wave):
        """Whether the match that was being played has lost its waves, its money and its cards, and is back at 1x speed.
        That is what an end screen looks like, also one it doesn't know."""
        known = self.bare_at is not None or self.match is not None and self.match.wave is not None
        if (not known or screen != "match" or hits["speed"][0] != "1x" or "popup" in hits or wave
                or self.money.read(img) or self.prices.read(img)):
            self.bare_at = None
        elif self.bare_at is None:
            self.bare_at = time.monotonic()
        return self.bare_at is not None

    def _now_on(self, screen, hits):
        self.hits = hits
        if screen != self.screen:
            self.trail.append((time.monotonic(), screen))
            self.page = self.screen if self.screen in ("end", "choose", "votes") else self.page
            self.screen, self.since = screen, time.monotonic()
            if screen == "end":
                self.next_at = 0.0                     # what has to wait there was for the match, and Play Again is gone after ten seconds
            self.said = {key for key in self.said if key.split()[0] not in ("error", "question", "pick", "stuck")}
            self.asks = self.peeks = 0

    page = None                                # the last end screen, or page for picking a night, that it has come from
    signs = None                               # since when there is a counter, or money and cards, while no match has begun

    def _see_wave(self, img, got):
        """Follows the wave counter. A match starts when the counter shows up, or when it goes back down. If something is over
        the counter it starts a little later: the money and the cards show that there is one."""
        m, before, now, late = self.match, self.counter, time.monotonic(), False
        self.counter, self.same = got, self.same + 1 if got == before else 1
        if m is None:
            signs = got or self.money.read(img) and self.prices.read(img)
            self.signs = max(self.signs or now, self.since) if signs else None
            late = now - self.signs > SIGNS_S if signs else now - self.since > NO_WAVE_S
        sure = got and self.same >= (2 if late else SURE)
        # On a slow computer the wave has moved on before it was seen so often. But when a later one comes next, it was right.
        if got and before and before[1] == got[1] and (m and m.wave or -1) < before[0] < got[0]:
            got, sure = before, True
        if late and not sure:
            self._start(img)
        elif sure:
            if m is None or (m.wave is not None and got[0] < m.wave):
                self._start(img)
            if got != (self.match.wave, self.match.total):
                self.match.wave_at = time.monotonic()
            self.match.wave, self.match.total = got

    def _see_shape(self, img):
        """You can change the size of the window in the middle of a match. As much can be seen from top to bottom as before, but
        more or less at the sides, so everything it remembers is somewhere else in the picture then."""
        m = self.match
        (h0, w0), (h, w) = m.shape or img.shape[:2], img.shape[:2]
        m.shape = h, w
        if (h0, w0) == (h, w):
            return
        nearer = w0 * h / (h0 * w)
        for u in m.units:
            u.fx = 0.5 + (u.fx - 0.5) * nearer
            u.aims, u.body = (tuple((x * nearer, y) for x, y in aims) for aims in (u.aims, u.body))
        for side in m.sides.values():
            side.bars, side.leaving, side.heat, side.bad, side.picture, side.astray = None, [], PathHeat(), set(), None, False
            for tries in side.tries.values():
                tries.spots.clear()
        m.chat = 0.0, 0.0
        m.sights, m.check_at = [], time.monotonic() + MAP_AGAIN_S              # those are for the other size

    def _see_health(self, img):
        """Notices when the base loses health. Before the first unit is down that is no surprise."""
        m, left = self.match, health(img)
        if left is not None and m.glance is not None and abs(left - m.glance) < 0.02:
            if m.health is not None and left < m.health - 0.01:
                now = time.monotonic()
                m.left = [t for t in m.left if now - t < GONE_S]
                seen = m.left.pop(0) if m.left else None
                if m.units and left:                   # with nothing left the night is over, and no look at the other sides helps
                    m.losses += 1 if seen is None else SAW
                m.hurt.append((now - m.started, left))
            m.health = left
        m.glance = left

    def _which_map(self):
        """Where the camera stands on the map of this night, if that is one it knows. The page with the votes says which night it is.
        Without that it is the chosen one most of the time, else maybe any other."""
        m = self.match
        this = self.christmas, *(self.plays or [(m.night or {}).get(part) for part in ("game", "night")])
        tilt = camera.tilt(sum(m.upright.values())) if m.upright else None
        first = [m.map] if m.map else [one for one in MAPS if this in one.nights]
        found = maps.find(self.frame, first, tilt, maps.SAID if self.plays else maps.SURE)
        if not found and not m.map and not self.plays:
            found = maps.find(self.frame, [one for one in MAPS if one not in first], tilt, maps.SURER)
        if not found:
            return None
        if not m.map:
            self.log(self.name, f"knows this map: {found[0].name}")
        m.map, view = found
        return view

    def _check_map(self):
        """Gives up the map if the enemies walk somewhere else."""
        m = self.match
        if m.proven or not m.view or m.map is endless or len(m.side.trail) < SEEN_ON_MAP:
            return
        right, ahead = np.array(list(m.side.trail)).T * CELL
        fine = np.hypot(right, ahead) <= TOO_FLAT * m.view.high
        if fine.sum() < SEEN_ON_MAP:
            return
        right, ahead = right[fine], ahead[fine]
        x, z = ahead * math.sin(m.view.turn) + right * math.cos(m.view.turn), right * math.sin(m.view.turn) - ahead * math.cos(m.view.turn)
        nearer = 1 + np.linspace(-TALLER, TALLER, 9) / m.view.high                  # or further away, on the line from the camera to there
        m.proven = float(np.median([min(m.map.away(m.view.x + k * a, m.view.z + k * b) for k in nearer) for a, b in zip(x, z)])) < OFF_MAP
        if not m.proven:
            self._not_this_map("the enemies walk somewhere else, so it goes by that")

    def _not_this_map(self, why):
        """It goes on like on a map that it doesn't know."""
        self.log(self.name, why)
        self.match.map, self.match.view, self.match.view_at = None, None, math.inf

    def _see_map(self, now):
        """On Endless, and on the maps of nights that it knows: where the camera stands. Whether it can go on: not while that changes,
        or while something is in front of the map. When it has changed, the units are somewhere else in the picture."""
        m = self.match
        if m.endless and m.map is not endless:
            m.map, m.view, m.view_at, m.missed = endless, None, 0.0, 0
        if self.looks == m.map_in or now < m.view_at:
            return m.view is None or m.still
        # Without the waves it could be Endless, unless the page with the votes said which night it is
        if m.map is None and (m.wave is None and not self.plays or m.units or m.missed >= MAP_TRIES):
            return True
        m.map_in = self.looks
        before, turned = m.view, True
        view = m.map.find(self.frame, before, m.still) if before or m.endless else self._which_map()
        if m.map and m.map is not endless:
            view, turned = self._surely(view, now)
        if view is None:
            m.still, m.missed = False, m.missed + 1
            m.view_at = now + (MAP_AGAIN_S * (1 if before else min(8, m.missed)) if m.map else MAP_SOON_S * m.missed)
            if before and now - m.seen_at > MAP_S:     # you have turned the camera somewhere else, or walked away
                m.view = None
            return m.view is None
        m.seen_at, m.missed, m.still = now, 0, view is before
        if view is not before:
            m.view = view
            self._set_eye(view.eye())
            for u in m.units:
                if not turned and u.under is before and u.side == m.at:       # the view was wrong then, and not where it has clicked
                    u.stands, u.under = tuple(map(float, view.on_map(u.fx, u.fy, self.frame.shape))), view
                elif u.stands:
                    u.fx, u.fy = (float(v) for v in view.on_screen(*u.stands, self.frame.shape)[:2])
                    if m.to_sell is None:                # it may have looked round while it couldn't see the map
                        u.side = m.at
        return m.still

    def _surely(self, view, now):
        """How the camera stands on the map of this night when this is the view that seems to fit, and whether it has turned. With enough in
        front of the path another direction can fit better than the right one, and go on doing so until the night is over. But what is
        beside the path shows whether the camera stands as it did at another time. Then it stood that way both times, as in the view that
        fitted better."""
        m, before = self.match, self.match.view
        better = [v for v, _ in m.sights if v is not before and (not before or v.fits > before.fits)]
        has_one = not before or any(v is before for v, _ in m.sights)
        if view is before and (now < m.check_at or not better and has_one):
            return view, False
        sight, seems, seen = self._sight(), view, maps.Seen(self.frame)
        fits = lambda v: 2 * v.fits + float(m.map.fits(seen, maps.CLOSE, v.turned())[0])              # now there can be more in front of it
        there = max((v for v, was in m.sights if was.stays(sight)), key=fits, default=None)
        if there and (not view or view.fits < (1 if view is before else maps.CLEARLY) * there.fits):
            view = there
        turned = not there
        if view is not before:
            if before and not turned:
                m.sights = [it for it in m.sights if it[0] is not before]
                m.strayed["taken back"] += 1
            m.check_at, m.check_s = now + MAP_AGAIN_S, 2 * MAP_AGAIN_S
        else:
            m.check_at, m.check_s = now + m.check_s, min(2 * m.check_s, MAP_CHECK_S)
            if seems is not before:                    # then there is only more in front of the path
                m.view_at = now + MAP_AGAIN_S
                m.strayed["kept out"] += 1
        if view and all(v is not view for v, _ in m.sights):
            m.sights = [*m.sights[1 - SIGHTS:], (view, sight)]
        return view, turned

    def _sight(self):
        """What the camera sees now, to compare it with other times. Roblox's chat and its list of players don't belong to that."""
        (x, y), size = self._chat(), camera.WIDE / self.frame.shape[1]
        players = camera.WIDE - PLAYERS / CHAT[0] * x * size
        return camera.Sight(camera.small(self.frame), ((0, 0, x * size, y * size), (players, 0, camera.WIDE, y * size)))

    def _see_floor(self, img):
        """How the camera looks down on the floor, and where the path is. When it has just come to a stop, the first looks at that come one
        after the other: at the beginning you fall down to the map, and until then the path is somewhere else."""
        side, now = self.match.side, time.monotonic()
        if not side.heat.still:
            side.hurry, side.agrees = len(WAVERS), 0
        elif side.hurry:
            side.hurry, side.floor_at = side.hurry - 1, 0.0
        if now >= side.floor_at:
            side.floor_at = now + FLOOR_S
            if side.agrees < AGREES:
                self._see_tilt(img)
            self._see_path(img)

    def _see_tilt(self, img):
        """How far the camera looks down. The game picks that anew for every match, and turning it doesn't change it."""
        m, side = self.match, self.match.side
        m.upright[round(m.facing)] = camera.upright(img)
        down = camera.tilt(sum(m.upright.values()))
        side.agrees = side.agrees + 1 if down and abs(down - m.eye.down) < 1 else 0
        if down and not side.agrees:
            self._set_eye(camera.Eye(down))

    def _set_eye(self, eye):
        """Keeps how the camera stands. If it went by something else until now, all it knew about the floor was somewhere else."""
        m, side = self.match, self.match.side
        if abs(eye.down - m.eye.down) >= 1:
            side.trail, side.leaving, side.drawn, side.middle, side.new = {}, [], set(), None, set()
            side.seen.clear()
        m.eye = eye

    def _see_path(self, img):
        """The path is drawn on the floor, so most of the time it can be seen before anybody walks on it. Enemies on it or a chequered
        floor can hide some of it or all, but not from a little lower and higher as well. So the last few looks count together."""
        m, side = self.match, self.match.side
        eye = camera.Eye(m.eye.down + WAVERS[side.glances % len(WAVERS)])
        side.glances += 1
        right, ahead, sure = (drawn_path if self.christmas else carpet)(img, eye)
        side.seen.append((*m.eye.ground(*eye.on_screen(right, ahead, img.shape), img.shape), sure))
        right, ahead, sure = map(np.concatenate, zip(*side.seen))
        if m.came is None or sure.any():
            side.drawn = set(zip(np.rint(right / CELL).astype(int).tolist(), np.rint(ahead / CELL).astype(int).tolist()))
            side.middle = (float(right[sure].mean()), float(ahead[sure].mean())) if sure.any() else None

    def _see_enemies(self, img):
        """Learns where the enemies walk. What stays where it is, isn't one."""
        m, side, bars, now, walking = self.match, self.match.side, enemies(img), time.monotonic(), []
        if side.bars is not None:
            others = [s - m.at for s in m.sides if s != m.at and m.walks(s)]
            for x, y, _ in bars:
                if any(abs(x - a) + abs(y - b) <= 0.003 for a, b, _ in side.bars):
                    continue
                right, ahead = m.eye.ground(x, y, img.shape)
                piece = round(float(right) / CELL), round(float(ahead) / CELL)
                side.trail.setdefault(piece, now)
                walking.append((x, y, piece))
                if not any(0.05 < (m.eye.from_side(x, y, img.shape, steps) or 0) < 0.95 for steps in others):
                    side.new.add(piece)
        if side.trail:
            when = [side.when(p) for p in side.trail]
            m.left += [now for a, b in side.leaving if all(abs(a - x) + abs(b - y) > CLOSE for x, y, _ in bars)]
            side.leaving = [(x, y) for x, y, p in walking if side.when(p) > max(when) - DOOR_S] if max(when) - min(when) > LONG_S else []
        side.looks, side.bars = side.looks + 1, bars

    def _start(self, img):
        last = self.match or self.last
        self.match, self.uncounted = Match(time.monotonic(), sig=map_signature(img), night=self.wanted(), partly=self.forgot), True
        self.forgot = False
        if last is not None:
            used = {u.side for u in last.units}
            self.match.known = [last.facing + s * camera.SIDE for s, side in last.sides.items()
                                if s and side.walked and (s in used or side.in_vain() < PATIENT)]
            if last.rounds and not self.match.known and last.night == self.match.night:
                self.match.rounds, self.match.look_at = last.rounds, time.monotonic() + AGAIN_S * 2 ** (last.rounds - 1)
        self.said.discard("lobby")
        self.left = self.chat_open = False
        self.misread = False                           # that may have been money that went away for another reason
        self.speed_left = max(self.speed_left, SPEED_AGAIN)
        self.speed_at = min(self.speed_at, time.monotonic() + SPEED_COOL_S)        # it may just have clicked there
        self.log(self.name, "match started, window %d x %d" % img.shape[1::-1])

    # ------------------------------------------------------------ deciding (still no input)
    def wants_hands(self, now) -> bool:
        """True when the next step needs the mouse. A window with nothing to do is never pulled to the front, unless that is the only way
        to see it. Nor does it do anything there because of an old picture: that only shows that it is worth another look, in front."""
        self.todo = None
        if now >= self.next_at:
            if not (self.old and self.decided):
                self.plan, self.decided = self._next(now), True
            m = self.match
            early = self.screen == "match" and (not m or not (m.endless or m.units) and now - m.started < EARLY_S)
            unseen = self.hurries(now) or self._is_under(now, HIDDEN_S if early else UNDER_S)
            unseen = unseen or self.plan and self.old and system.front() != self.win.hwnd
            self.todo = self._come_forward if unseen and not self.win.minimized() else self.plan
        return self.todo is not None

    def _next(self, now):
        """The next step, as a function that takes the hands and the time, or None."""
        s, todo = self.screen, None
        if s == "hidden":                              # or it was, and has given no picture since
            return self._open if self.win.minimized() and now >= self.open_at else None
        if self.frame is None:
            return None
        if s == "question":
            return None                                # it could be whether you want to buy something
        if self.hits.get("popup"):
            if self.closes >= CLOSES:
                self.say_once("popup", "one of Roblox's pop-ups doesn't close, have a look at this window")
            return self._close_popup if now >= self.close_at else None
        if s == "error":
            why, waited = self._stays_out(), now - self.reconnect_at
            if waited < FADES_S or why and now - self.since < FADES_S:
                return None
            if why:
                self.say_once(f"error {self.hits.get('number')}", why)         # the next one can come right after it
            elif not self.reconnects and waited >= RECONNECT_S:
                self.say_once("later", "couldn't reconnect, so from now on it tries again every 5 minutes")
            return self._reconnect if not why and waited >= (RECONNECT_S if self.reconnects else LATER_S) else None
        if s == "end" and self._needs_yes(self.frame, now):
            todo = self._end
        elif s == "choose" and self.picks_itself():
            todo = self._pick(now) if now >= self.vote_at else None
        elif ((s == "choose" and self._knows_page() or s == "loading" and self.who and not self.picks_itself()) and self._both()
                and now >= self.vote_at):
            todo = self._vote                          # a later page of the picker looks like nothing it knows
        elif s == "match" and self.match is not None:
            todo = self._next_in_match(now)
        if todo is None and now - self.touched >= KEEP_AWAKE_S:
            todo = self._stay_connected
        return todo

    def _next_in_match(self, now):
        m, speed = self.match, self.bare_at is None and self.hits.get("speed")
        if self.cfg.get("speed", True) and speed and speed[0] == "1x" and now >= self.speed_at and lit(self.frame, speed[1]):
            if self.speed_left:
                return self._speed_up
            self.say_once("speed", NO_SPEED)
        if m.side.astray:                              # you took the mouse meanwhile
            return lambda hands, now: self._find_back(hands, m.side, self.frame)
        if not self._see_map(now):
            return None
        if self._time_to_sell(now):
            return self._sell if m.to_sell else None
        money = self.money.read(self.frame)
        there = self.counter or now - m.started > BLIND_S                          # at first there is neither money nor waves
        m.blind = m.blind or now if money is None and there else None
        if money is not None:
            m.money, after = money, now - m.started
            if not m.cash or after - m.cash[-1][0] >= CASH_S:
                m.cash.append((after, money))
        if money is None and self.money.below:         # nothing can be bought, and nothing is in front of it
            m.blind, m.money = None, 0
            return None
        if money is None:
            may = m.blind and self.counter and not m.stuck and abs(m.aside) < ASIDES * ASIDE
            return self._aside if may and now >= max(m.blind + ASIDE_S, m.aside_at) else None
        m.aside = 0.0
        least = min((s.price or LIKELY for s in self._slots() if s.booster and not s.capped), default=0)
        if not m.bought or m.bought[1] != m.spent or money < least:
            m.bought = now, m.spent
        m.idle = now - m.bought[0]
        m.got.append((now, money + m.spent))
        while m.got[0][0] < now - INCOME_S:
            m.got.popleft()
        marked = [] if m.looked or m.turns or m.at else self._marked_spots()           # they are for the view it began with
        if not marked and not m.units:
            seeks = m.map is endless and not (m.view or m.stuck) and m.view_at < math.inf and m.sought < camera.SIDES
            angle = self._seek(now) if seeks else self._watch(now)
            if angle != 0:                             # watching where the enemies walk
                return angle and (lambda hands, now: self._turn(hands, angle, now, *[SEEKS] * seeks))
        self._read_prices(now)
        self._tell_too_dear()
        if not m.units and not (m.view and m.map is endless) and sum(s.refused + m.side.tries[k].vain for k, s in m.slots.items()
                                                                     if 0 < s.price <= money) >= NO_PLACE:
            if m.view:
                self._not_this_map("nothing fits where this map has room, so it must be another one")
            if m.turns < TURNS:
                return lambda hands, now: self._turn(hands, camera.SIDE, now, "found no place for a unit, so it turned the camera")
        to = self._where(money, now) if m.units and not m.stuck and not m.view else m.at
        if to is None:
            return None
        if to != m.at:
            return lambda hands, now: self._face(hands, to)
        slot = self._pick_slot(money, now)
        spots, good = self._spots(marked, slot) if slot else ([], 0)
        if slot and not spots:
            self.say_once("nospot", "no free spot left on screen")
            m.side.full += 1
            m.side.tries[slot.key].cool_until, slot = now + 20, None
        ups = self.cfg.get("upgrade", True)
        up = self._pick_upgrade(self._spare(money, now, {slot.key: good} if slot else {}), now) if ups else None
        self.seen.weighed(self, slot, spots, good, up)
        first = slot and not slot.price and not slot.refused and not m.side.tries[slot.key].vain         # to learn its price
        if slot and good and (not up or first or m.turn == "place"):
            return lambda hands, now: self._place(hands, slot, spots, money, now, good)
        if up:                                         # that is better than a poor place, also if there is enough for one soon
            return lambda hands, now: self._upgrade(hands, up, money, now)
        if slot and not (ups and self._pick_upgrade(self._soon(money, now), now)):
            return lambda hands, now: self._place(hands, slot, spots, money, now, good)
        return None

    def _seek(self, now):
        """The same as long as it doesn't know where on the map of Endless it is. That one is always the same, so it looks into every
        direction: by where the first enemies walk, all units would stand at the door these come in through."""
        m = self.match
        looked = now < m.view_at and (m.missed > 1 or m.sought)                # the first time you may still have been falling
        return camera.SIDE if looked and now - m.started >= LANDED_S and m.side.heat.still else None

    def _watch(self, now):
        """How many degrees to turn the camera (less than 0: to the left) so that it shows where the enemies walk. 0 when the
        first unit can go down, None to go on watching."""
        m, side, shape = self.match, self.match.side, self.frame.shape
        if m.view:
            there, which = m.map.places()[2], self._in_sight()[3]
            here = there[which]
            if m.turns >= TURNS or m.stuck or (2 * endless.good(here) >= endless.good(there) if m.map is endless else
                                               3 * endless.good(here) >= endless.good(there) and here.max(initial=0) >= BEST and
                                               m.map.shares()[:, which].max(axis=1).min() >= endless.GOOD):          # of every way
                return 0
            angle = m.view.to(*m.map.middle)
            return angle - math.copysign(math.degrees(math.atan((2 * TO - 1) * camera.HALF_HIGH * shape[1] / shape[0])), angle)
        beside = lambda x: not 0.2 < x < 0.8
        in_view = side.middle and not beside(m.eye.on_screen(*side.middle, shape)[0])
        if m.came is None:                             # nobody is out yet: time to find the path
            if now - m.started >= LONGEST_S:
                return 0
            if in_view or m.stuck or m.looked >= TURNS or not side.middle and not self.christmas:      # not every map has one
                return None                            # it goes on by where they walk, so that can't be a wall or a shadow
            if not m.looked and (now - m.started < LANDED_S or not side.heat.still):
                return None                            # on a slow computer it takes longer
            return m.eye.direction(*side.middle) if side.middle else camera.SIDE
        path, (x, y) = side.path() if side.trail else (), max(_grid(0.5, 0.5), key=lambda p: side.heat.score(*p))
        if len(path) >= TRAIL:
            x, y = m.eye.on_screen(*np.mean(list(path), axis=0) * CELL, shape)
        if len(path) >= TRAIL or self.christmas and side.heat.score(x, y) >= CLEAR:        # turns to them if they are close and
            angle = math.degrees(math.atan((2 * x - 1) * math.tan(math.radians(VIEW))))             # about to leave it
            return float(angle) if y > 0.5 and beside(x) and m.turns < TURNS else 0
        back = (180 - m.facing) % 360 - 180
        if m.looked and not m.turns and not m.stuck and not side.trail and side.middle is None and abs(back) > 5:
            return back                                # it hasn't found any path. Most likely it begins where the match does
        long = 3 if not self.christmas and not m.turns else 2 if side.middle else 1
        if now - m.came < NOTHING_S * long:            # they may still have to walk to where the path is in sight
            return None
        return camera.SIDE if m.turns < TURNS and not side.trail and not in_view else 0

    def _turn(self, hands, angle, now, why="turned the camera to see where the enemies walk"):
        """Turns the camera before the first unit is down."""
        m, after, done, seeks = self.match, self._turn_by(hands, angle), now + camera.hold(angle), why is SEEKS
        m.sought += seeks
        if m.came is None:
            m.looked += not seeks
        else:
            m.turns, m.came = m.turns + (not seeks), done
        m.facing += angle
        if after is not None and not has_turned(self.frame, after):            # it can't be turned here
            m.turns, m.stuck = TURNS, True
        elif (m.sought if seeks else m.looked + m.turns) == 1:
            self.log(self.name, why)
        m.sides = {0: Side(walked=True)}               # nothing was tried here yet
        for s in m.slots.values():
            s.refused, s.cool_until = 0, 0.0
        self.next_at = done + 0.3

    def _aside(self, hands, now):
        """Turns the camera a little, so that something else is behind the money. The units stay in sight."""
        m, side, why = self.match, self.match.side, "couldn't read the money there, so it turned the camera a little"
        here = sum(u.fx - 0.5 for u in m.units if u.side == m.at)
        angle = math.copysign(ASIDE, m.aside or here)
        if not m.units:
            self._turn(hands, angle, now, why)
        else:
            img = self._turn_by(hands, angle)
            if img is None:                            # it goes back first
                side.picture, side.astray = camera.small(self.frame), True
                return
            if has_turned(self.frame, img):
                m.turns += 1
                m.sides[m.at] = Side(side.walked, time.monotonic())                        # all of it is somewhere else now
                self._moved(camera.Change(camera.small(self.frame), camera.small(img)), m.at)
                if not m.aside:
                    self.log(self.name, why)
            elif len(m.sides) == 1:
                m.stuck = True
        m.aside, m.aside_at = m.aside + angle, time.monotonic() + ASIDE_AGAIN_S

    def _moved(self, change, at):
        """Where the units of that side are now. That is less exact than before, so where their cards are has to be seen anew."""
        self.match.fits.clear()
        for u in self.match.units:
            if u.side == at:
                was = self._stud(u)
                u.fx, u.fy = change.place(u.fx, u.fy)
                if u.aims != AIMS and was > 0:           # there it looks larger or smaller, and so is the way to its head
                    larger = self._stud(u) / was
                    u.aims, u.body = (tuple((right * larger, down * larger) for right, down in aims) for aims in (u.aims, u.body))
                if not _in_reach(u):                   # maybe the next time it comes here
                    u.again_at = max(u.again_at, time.monotonic() + AGAIN_S)

    def _turn_by(self, hands, angle):
        """Turns the camera, to the right if the angle is above 0. The picture after that, or None: the game can hang just then."""
        if self.match.view_at < math.inf:              # it looks for itself on the map right after that
            self.match.view_at = 0.0
        hands.key("RIGHT" if angle > 0 else "LEFT", camera.hold(angle))
        time.sleep(0.2)
        return self._shot()

    # ---- enemies that come from several sides
    def _where(self, money, now):
        """The side to look at now, or None to go on watching this one."""
        m, side = self.match, self.match.side
        if side.walked is None:
            here = (now - side.since) / (1 + bool(side.new))
            if len(side.new) < SEEN and (here < WATCH_S or side.looks < WATCH and here < ENOUGH_S):
                return None
            side.walked = len(side.new) >= SEEN
            if side.walked:
                self.log(self.name, "enemies come from another side as well, so units go there, too")
                m.round, m.losses, m.look_at = None if m.all_round else m.round, 0, now + PAST_S
        down, left = Counter(u.side for u in m.units), [s for s in self._left() if not s.booster]
        with_room = [s for s, it in m.sides.items() if it.walked and it.full < NO_PLACE]
        new = [s for s in with_room if not down[s] and m.sides[s].in_vain() < PATIENT] if left else []
        new = [s for s in new if self._pick_slot(money, now, s)] or new
        if new and (self._pick_slot(money, now, new[0]) or self._saves(min(s.price for s in left), money, now)):
            return m.at if m.at in new else new[0]     # the first unit there comes before anything else
        places, ups = [s for s in with_room if self._pick_slot(money, now, s)], self.cfg.get("upgrade", True)
        helps = len(m.units) < FEW and (places or ups and self._pick_upgrade(self._spare(money, now), now, everywhere=True))   # for sure
        if left and m.round is None:
            m.round = self._to_look_at(money, now)
        if m.round and not (helps and m.all_round and len(m.round) <= camera.SIDES - 1 - FIRST):
            return m.round[0]
        if m.round == []:
            m.round = None
            if m.all_round:
                self.log(self.name, "saw nobody there who can't be seen from where the units are")
                m.losses, m.rounds, m.look_at = 0, m.rounds + 1, now + AGAIN_S * 2 ** m.rounds
        if places:
            had = {s: down[s] or m.sides[s].in_vain() for s in places}         # so the others get units while nothing fits there
            best = min(places, key=lambda s: (had[s], s != m.at))
            return m.at if m.at in places and had[m.at] - had[best] < 2 else best
        spare = ups and self._spare(money, now)
        up = spare is not False and (self._pick_upgrade(spare, now) or
                                     now - side.since >= STAY_S and self._pick_upgrade(spare, now, everywhere=True))
        return up.side if up else m.at if down[m.at] else max(down, key=down.get)

    def _saves(self, price, money, now):
        """Whether it does nothing else until there is enough for the first unit on another side. Not if that takes too long."""
        m = self.match
        if m.purse and now - m.purse[0] >= SAVE_S + AGAIN_S:
            m.purse = None                             # there may be more coming in by now
        began, had = m.purse = m.purse or (now, money)
        gone = now - began
        return gone < HOPE_S or gone < SAVE_S and price - money <= (money - had) / gone * (SAVE_S - gone)

    def _to_look_at(self, money, now):
        """The other sides if it is time to look there, one after the other to the right, or None."""
        m = self.match
        others = [s % camera.SIDES for s in range(m.at + 1, m.at + camera.SIDES)]
        others = [s for s in others if not m.walks(s)]
        if m.known and m.came is not None and now - m.came > KNOWN_S:
            known, m.known, m.all_round = {round((a - m.facing) / camera.SIDE) % camera.SIDES for a in m.known}, [], False
            return [s for s in others if s in known]
        lost = m.losses >= LOSSES and (not m.map or m.map is endless)       # on a night it knows, it knows where they walk
        if now < m.look_at or not lost and (m.side.full < NO_PLACE or not m.hurt):
            return None                                # while nobody gets through, more units would only stand around
        if not lost and self._pick_upgrade(money, now + SOON_S):
            return None                                # that helps for sure
        self.log(self.name, ("the base loses health" if lost else "no room left for a unit here") + ", so it looks at the other sides")
        m.all_round = True
        return others

    def _face(self, hands, to):
        """Turns the camera to another side, the short way round."""
        m = self.match
        m.side.picture = camera.small(self.frame)
        steps = (to - m.at + camera.SIDES // 2) % camera.SIDES - camera.SIDES // 2
        img = self._turn_by(hands, steps * camera.SIDE)
        if len(m.sides) == 1 and img is not None and not has_turned(self.frame, img):              # the very first time
            m.stuck = True
            return
        m.at = to
        if m.round and to in m.round:
            m.round.remove(to)
        side = m.sides.setdefault(to, Side())
        if not side.walked:
            side.walked, side.looks, side.new = None, 0, set()
        side.since, side.heat.prev, side.bars = time.monotonic(), None, None
        if side.picture is not None:
            side.astray = True
            self._find_back(hands, side, img)

    def _find_back(self, hands, side, img):
        """It never comes back to exactly the same direction. Gets closer, and finds out where the units are now."""
        for angle in ASTRAY:
            img = self._turn_by(hands, angle) if angle else img
            if img is None or self._is_over(img):      # without a picture it goes on here the next time
                return
            change = camera.Change(side.picture, camera.small(img))
            if change.angle is not None:
                break
        for _ in range(2):
            if change.angle is None or abs(change.angle) < OFF:
                break
            img = self._turn_by(hands, -change.angle)
            if img is None:
                return
            change = camera.Change(side.picture, camera.small(img))
        self._moved(change, self.match.at)
        side.astray = False

    def _time_to_sell(self, now):
        """True once an Endless run has reached the wave you end it at. From then on nothing is placed any more. While the run
        goes on, it looks for units that are left again and again, but less and less often."""
        m, at = self.match, self.cfg.get("endless_end", 0)
        if not at or not m.endless or m.wave < at:
            return False
        if m.to_sell is None:
            self.log(self.name, f"Endless wave {m.wave}: selling every unit, so the run ends and a new one can start")
        if not m.to_sell and now >= m.sell_at:
            m.to_sell = self._sell_points()
        return True

    # ------------------------------------------------------------ doing (window in front)
    def act(self, hands, now):
        """Does the step wants_hands() came up with."""
        self.fresh, hands.tells = False, self._did
        if not hands.focus(self.win.hwnd):
            if self.came_up == "due":                  # that was only to see all of a page. Once is enough: it goes on with what it sees
                self.came_up = True
            if self.behind_at is None or now - self.behind > FRONT_S:          # else that one was an hour ago, and this is a new one
                self.behind_at = now
            self.behind, who = now, system.front_program()
            self.say_once("front", f"couldn't bring the window to the front: {who or 'the lock screen or a question from the system'} "
                                   "stays there, so it keeps trying")
            self.next_at = now + (1 if self.screen == "end" else 3)
            self.open_at = now + OPEN_COOL_S
            return
        self.said.discard("front")
        self.behind_at = None
        if self.todo != self._come_forward:            # that is no input
            self.touched, self.got = now, None         # from here on it no longer looks as it did
            self.peeks = 0 if self.asks < 2 else self.peeks          # an end screen that takes no YES is nothing new
        if self.cut_short:
            hands.key("Q")                             # a unit may still be in hand, or a card open
        self.cut_short = True
        self.todo(hands, now)
        self.cut_short = False

    def _shot(self):
        """A picture of its window in the middle of a step, or None. When the night is over in it, the step ends right there: Play Again is
        gone after ten seconds, and with a card open a slow computer was still busy with that one for nine of them."""
        img = system.grab(self.win)
        if img is not None and self.screen == "match" and is_over(img):
            raise HandsOff
        return img

    def _click(self, hands, x, y):
        cx, cy, _, _ = self.win.client_rect()
        hands.click(cx + x, cy + y)
        self.seen.click(self, x, y)

    def _move(self, hands, x, y):
        cx, cy, _, _ = self.win.client_rect()
        hands.move(cx + x, cy + y)

    def _hidden(self, hands, places):
        """For each of these places in the picture, whether a window of another program is on top of this one there."""
        cx, cy, _, _ = self.win.client_rect()
        return [hands.covered(cx + x, cy + y) for x, y in places]

    def _in_the_way(self, hands, x, y):
        """Whether something small of another program is on top of that place. It can stay there for hours, so what a click there is
        for has to wait, and the rest goes on. When all of the window is covered, everything waits."""
        h, w = self.frame.shape[:2]
        return self._hidden(hands, [(x, y)])[0] and not all(self._hidden(hands, [(int(a * w), int(b * h)) for a, b in _grid(0.5, 0.5)]))

    def _open(self, hands, now):
        """The window was minimized, and act() just brought it back."""
        self.log(self.name, "opened the minimized window again")
        self.open_at, self.came_at = now + OPEN_COOL_S, now          # the runner has a look at it right away, while it is in front
        hands.notices()

    def _come_forward(self, hands, now):
        """Others lay over the window, so there was no new picture of it. act() has just brought it to the front, and that is all."""
        self.came_at, self.peeks = now, self.peeks + 1
        hands.notices()

    def _stay_connected(self, hands, now):
        hands.key("Q")                                 # lets go of nothing: just a sign of life

    def _close_popup(self, hands, now):
        self._click(hands, *self.hits["popup"].center)
        if not self.closes:
            self.log(self.name, "closed one of Roblox's pop-ups")
        self.closes += 1
        self.next_at = now + 1.0
        self.close_at = now + LATER_S if self.closes >= CLOSES else 0.0

    def _stays_out(self):
        """Why it doesn't press Reconnect on Roblox's error message, or None."""
        number = self.hits.get("number")
        if number in ELSEWHERE:
            return "this account was opened somewhere else, so it stays out. To let it play again, press Reconnect yourself"
        if number in MOVING and self.hits.get("button") is None:
            return f"Roblox couldn't move this account to its next server (error {number}). That's no ban, just join again"
        if number in SHUT:
            return f"Roblox doesn't let this account back onto that server (error {number}). That's no ban, just join the game again"
        if number in OUT or self.hits.get("button") is None:
            return f"the game has thrown this account out (error {number}). Its window says why, and most often you can just join again"

    def _reconnect(self, hands, now):
        self._click(hands, *self.hits["button"].center)
        if self.reconnects:
            self.log(self.name, f"lost the connection (error {self.hits['number']}), pressed Reconnect")
        self.reconnects, self.reconnect_at = max(0, self.reconnects - 1), now

    def _needs_yes(self, img, now):
        state = yes_state(img)
        if self.last is not None:
            self.last.yes = state
        return now - self.yes_at >= YES_AGAIN_S[state]

    def cannot_wait(self):
        """Whether an end screen has come up since the last look, or its YES is still to be pressed. Or both can be, and it has to come to
        the front to see that."""
        img, now = self._newest(), time.monotonic()
        return self.hurries(now) or img is not None and classify(img, self.T)[0] == "end" and self._needs_yes(img, now)

    def _end(self, hands, now):
        if self.uncounted:                             # once per match, also when Play Again needs a second click
            self.uncounted = False
            if self.hits.get("strange"):
                self.log(self.name, "the match is over, but its end screen looks different: pressing where Play Again always is")
            elif not self.hits.get("you_lost") and self.last is not None and self.last.wave is None and not self.last.units:
                # on its way to another server the game can pass for a match that has begun, and this is still the end of the one before
                self.log(self.name, "an end screen, but it saw no wave of that match and placed no unit: that isn't counted as a win")
            else:
                self._count("losses" if self.hits.get("you_lost") else "wins")
        self._click(hands, *self.hits["yes"].center)
        self.yes_at, self.asks, self.waits = now, self.asks + 1, now
        if self.last is not None:
            self.last.late = self.last.late if self.last.asked else now - self.since
            self.last.asked += 1

    def _count(self, how):
        s, m = self.stats, self.last
        if m is not None and m.endless:                # a run always ends in a loss, so its wave is what counts
            s["runs"] += 1
            s["best_wave"] = max(s["best_wave"], m.wave)
            self.log(self.name, f"Endless ended at wave {m.wave}, playing again (run {s['runs']}). {self._went(m)}")
        else:
            s[how] += 1
            s["lost_in_a_row"] = s["lost_in_a_row"] + 1 if how == "losses" else 0
            self.log(self.name, f"{'lost' if how == 'losses' else 'won'}, playing again ({s['wins']} won, {s['losses']} lost)"
                     + (f". {self._went(m)}" if m is not None else ""))

    @staticmethod
    def _went(m):
        """How that match went, as far as it knows."""
        wave = m.total and m.wave is not None and f"Wave {m.wave} of {m.total}"
        units = f"{len(m.units)} unit" + "s" * (len(m.units) != 1)
        health = m.health is not None and f"{m.health:.0%} health"
        lost = [f"{much:.0f} s lost {why}" for why, much in m.waited.items() if much >= LOST_S]
        return ", ".join(part for part in (wave, units, health, m.money is not None and f"${m.money:,} left", *lost) if part)

    def _pick(self, now):
        """The next click towards the night it wants, or None while there is nothing to click."""
        night = self.wanted()
        if self.came_up == "due" and self.cfg.get("from_screen"):
            return self._come_up
        if self.picker is None or self.picker.want != night or self.picker.failed:
            self.picker = Picker(dict(night), self.picker or self.before)
        at = self.picker.next(self.frame, self._title(), now)
        self.games = self.picker.games or self.games
        if self.picker.page.nights and self._on_endless():         # it is the page for nights with a title in another language, so the
            self.nights_here = True                                # clicks you made for that one count here
        if self.picker.failed == NIGHTS_HERE:          # that page is yours, or goes by how you did it last
            self.nights_here, self.picker = True, None
            return None
        if self.picker.failed and not self.picker.voted:                   # without the ones that did nothing: you go on from there
            del self.clicks[max(0, len(self.clicks) - self.picker.tries):]
        if self.picker.failed and self.cfg.get("from_screen") and not self.came_up:
            # the app itself can be in front of the nights, and that is black in such a picture. Over all of them it can't read the
            # page, over some it misses a night. What this picker has read so far is kept for the next one
            self.came_up, self.before, self.picker = "due", self.picker, None
            return self._come_up
        if self.picker.failed:
            if "choose_game" not in self.hits and self.picker.failed == UNREAD:
                self.say_once("english", ENGLISH)
            start = not self.clicks or self.picker.failed == COLOUR          # then it has clicked the game and nothing after it
            if self._both() and (start or self._on_endless()):                 # those are for a page on which nothing is picked
                self.gave_up, self.again_at, self.clicks = dict(night), now + LATER_S, []       # yet, or for the one of Endless
                self.log(self.name, self.picker.failed.rstrip(".") + ", so it plays the one you picked last")
            else:
                self.vote_at = now + LATER_S
                self.say_once("pick", self.picker.failed + " Pick a night yourself: it remembers that one, difficulty too")
        return self._click_on_page if at else None

    def _come_up(self, hands, now):
        """act() has just brought the window to the front, and that is all: now it has another look at the page."""
        self.came_up = True

    def _title(self):
        """Where CHOOSE GAME stands on the page for nights. The one on the page of Endless isn't where it is there."""
        return None if self._on_endless() else self.hits.get("choose_game")

    def _click_on_page(self, hands, now):
        at, (h, w) = self.picker.next(self.frame, self._title(), now), self.frame.shape[:2]
        if at:
            self._click(hands, *at)
            self.picker.clicked(now)
            self.clicked_at, self.who = now, "it"
            if not self.picker.voted:
                self.clicks.append([round(at[0] / w, 4), round(at[1] / h, 4), 1.5])

    def _kept_as(self):
        """Under which names your clicks on this page are in the settings: it isn't the same page for nights and for Endless."""
        return ("endless_steps",) if self._on_endless() else ("vote_steps", "steps_before")

    def _both(self):
        return [steps for steps in map(self.cfg.get, self._kept_as()) if steps]

    def _ways(self):
        """How you picked your last night, and the one before that. The other way round if that was needed twice in a row."""
        ways = self._both()
        return ways[::-1] if ways == self.turned else ways

    def _steps(self):
        """The clicks to go by. The last ones may not pick a night at all: somebody else could have voted while you were at it,
        or you had begun before the app was there. So after two tries it is the turn of those from before that."""
        ways = self._ways()
        return ways[self.in_vain // 2 % len(ways)] if ways else []

    def _is_picked(self, step):
        """Whether that click is for a game or a night that is picked already. It would undo that: a quick double click of yours
        counted once, but here there is a pause between the two."""
        (h, w), page = self.frame.shape[:2], self._picks()
        return any(box.colour == "green" and box.has(step[0] * w, step[1] * h) for box in page.games + page.nights)

    def _picks(self):
        """What is on the page for picking now. Nothing on one that it doesn't know."""
        title = self._title()
        return read(self.frame, title, self.games) if title or self.games else Page()

    def _vote(self, hands, now):
        """The next of the clicks you picked your last night with, and as slowly: that is how long the pages take to come up.
        One at a time, because Play Again in another window can't wait for all of them. What is done on this page already is
        left out, when something came in between or the vote was turned down. If they weren't enough, it does the last one
        once more, and after that it starts over."""
        if now < self.vote_at:                         # you have clicked while it brought the window to the front
            return
        steps, (h, w) = self._steps(), self.frame.shape[:2]
        if self.clicks != steps[:len(self.clicks)]:
            if self.clicks[:len(steps)] == steps:
                self.in_vain += 1
                if self.in_vain == 2 * len(self._ways()):
                    self.again_at = min(self.again_at, now + LATER_S)          # the chosen one may be unlocked by then
                    self.say_once("pick", NO_NIGHT + ". Pick one yourself once more, from the game to VOTE")
                elif self.in_vain == 2:
                    self.log(self.name, NO_NIGHT + ", so it goes by those from before that")
            self.clicks, steps = [], self._steps()
        step, *left = steps[len(self.clicks):] or steps[-1:]
        while left and self._is_picked(step):
            self.clicks.append(step)
            step, *left = left
        self._click(hands, int(step[0] * w), int(step[1] * h))
        self.clicks.append(step)                       # what you click next is added to them
        self.clicked_at, self.who, self.row = time.monotonic(), "it", self.row + 1
        pause = min(3, max([0.9, *left[0][2:]])) if left else 20
        if left and left[0][2:] and left[0][2] <= TWICE_S and max(abs(a - b) for a, b in zip(step[:2], left[0])) < 0.02:
            pause = max(pause, TWICE_PAUSE_S)
        self.vote_at = max(self.vote_at, self.clicked_at + pause)      # later if you have just clicked there
        if not left:
            page = self._picks()
            none = page.nights and not page.vote and not {"green", "hidden"} & {box.colour for box in page.nights}
            self.log(self.name, "pressed VOTE, but no night is picked on this page. If that goes on, choose one in the app under "
                     "Night to play" if none else "pressed VOTE, that night was still picked" if self.row == 1 < len(steps) else
                     "picked the same night as you did last")
            self.row = 0

    # ---- the end of an Endless run
    def _sell_points(self):
        """What to click to find every unit: (side, unit, how far from its spot, how long to wait for its card). First the
        ones placed there, side by side and several times over. Then the floor for those put down by hand: all over it the first time,
        and after that on one side at a time, with half as many places."""
        m, points = self.match, []
        sides = [m.at] + [s for s in m.sides if s != m.at and any(u.side == s for u in m.units)]
        for ways in (0,), (1, 3, 4):
            for s, way, i in itertools.product(sides, ways, range(len(AIMS))):
                points += [(s, u, u.aimed(i, way, self._stud(u)), CARD_S) for u in m.units if u.side == s and way in u.ways]
        shifts = ((0.5, 0.5), (0.0, 0.0), (0.5, 0.0), (0.0, 0.5))
        if m.searches:
            sides, shifts = [m.at if m.stuck else (m.searches - 1) % camera.SIDES], shifts[m.searches % 2 * 2:][:2]
        for s in sides[::-1]:
            known, path = [u for u in m.units if u.side == s], m.sides[s].trail if s in m.sides else ()
            near = lambda p: min((math.hypot(p[0] - u.fx, p[1] - u.fy) for u in known), default=0)
            places = [p for shift in shifts for p in _grid(*shift) if self._piece(p) not in path]
            points += [(s, Unit(*p, ""), AIMS[0], QUICK_S) for p in sorted(places, key=lambda p: (self._by_the_chat(p), near(p), p[1] > LOW))]
        return points

    def _piece(self, p):
        """Which piece of the floor that place is on. No unit can stand where enemies walk."""
        right, ahead = self.match.eye.ground(*p, self.frame.shape)
        return round(float(right) / CELL), round(float(ahead) / CELL)

    def _sell(self, hands, now):
        """Clicks one place after the other for a moment, and sells the unit wherever a card opens, unless that is somebody else's."""
        m, began, quick = self.match, time.monotonic(), []
        h, w = self.frame.shape[:2]
        m.said_at = began if m.said_at is None else m.said_at
        if began - m.said_at >= m.say_s:                 # twice as long every time: an hour of these would leave no room in a report
            m.said_at, m.say_s = began, 2 * m.say_s
            self.log(self.name, f"still selling: {m.sold} sold, {len(m.units)} of those it has placed are left, {len(m.to_sell)} places to "
                                f"click. The last click: {m.saw}")
        while m.to_sell and time.monotonic() - began < HURRY_S:
            side, u, (right, down), seconds = m.to_sell[0]
            if side != m.at and not m.stuck:
                m.others = []
                return self._face(hands, side)
            at = int((u.fx + right) * w), int((u.fy + down) * h)
            if side != m.at or not _in_reach(u) or self._in_the_way(hands, *at):
                m.to_sell.pop(0)
                continue
            if not u.slot and m.told is None and (m.units or m.sold):       # those were all it has placed itself
                again = m.units and m.theirs + m.deaf  # what stood in front of the ones that are left may be gone by now
                self._tell_sold("Now it tries those once more" if again else "Now it looks for more all over the floor")
                if again:
                    m.to_sell = self._sell_points()
                    continue
            self._click(hands, *at)
            last = len(m.to_sell) == 1 or time.monotonic() - began >= HURRY_S - QUICK_S
            slow = self.aside or m.searches and not self.cards         # then the next click would close it before it was seen
            seconds = CARD_S if last or slow else seconds
            card, img = self._card(True, seconds)
            m.saw = f"at {at[0] / w:.2f} {at[1] / h:.2f}, " + ("no card" if card is None else "")
            if card is None:
                place = m.to_sell.pop(0)
                quick = [*quick, place][-3:] if seconds < CARD_S else []
                continue
            letters, sold = owner(img, card), m.sold
            mine, name = self._whose(letters, bool(m.searches)), name_in(letters)
            met = not mine and not card.aside and any(math.dist(_place(card), place) < SAME for place in m.others)
            # some of its own are left after all that. Maybe it is wrong about what it is called, so each other name gets one try
            doubt = mine is False and m.told is not None and m.units and name not in m.doubted
            m.saw += f"a card with {'its own name' if mine else 'another name' if mine is False else 'a name it could not read'}"
            if (mine is False or met) and not doubt:   # that costs one click, and no more
                m.theirs += not met
                self._leave(hands, card, met)
            elif quick:                                # it may have opened late, and belong to one of the places before
                m.to_sell[:1], quick = [(*point[:3], CARD_S) for point in (*quick, m.to_sell[0])], []
                hands.key("Q")
            else:
                self._sell_it(hands, card, img, mine or None, at)
                m.saw += ", sold" if m.sold > sold else ", not sold"
                self._learn(u, card, img, letters, at)
                if doubt and m.sold == sold:
                    m.doubted.add(name)
        if not m.to_sell:
            found, m.others = m.sold - m.had, []
            m.pause = SEARCH_S if found or not m.pause else min(SEARCH_MAX_S, 2 * m.pause)
            m.searches, m.had, m.sell_at = m.searches + 1, m.sold, now + m.pause
            m.sales.clear()
            if m.searches == 1 or m.sold != m.told:
                self._tell_sold("If it goes on, units of other players hold it, and it looks again later")
        self.next_at = now + 0.2

    def _tell_sold(self, then):
        m = self.match
        m.told = m.sold
        self.log(self.name, f"sold {m.sold} units in this run, {len(m.units)} of those it has placed are left. {m.theirs} cards belonged "
                            f"to other players, {m.deaf} didn't react. {then}")

    def _sell_it(self, hands, card, img, mine, at):
        """Sells the unit whose card is open. The card closes at once, also when the game then refuses, so that proves nothing: the unit
        is gone when a click there doesn't open the same card again. mine: whether it surely is its own. One that it has placed
        itself gets both ways once also where no name says so: X first, and then a click on Sell."""
        m, u, by = self.match, self.match.to_sell[0][1], []
        for tried in range(SELL_TRIES if mine else 2 if u.slot and card.sell else 1):
            closed = self._closes(hands, card, button=bool(card.sell) and (tried % 2 == 1) != m.button)
            if not closed:
                break
            by.append(closed)
            time.sleep(VANISH_S)
            again, gone = self._opens_again(hands, card, img, mine, at)
            if not again:
                m.button = closed == "Sell"            # what has worked comes first from now on
                name, here = self.mine or self.name, (m.at, at)
                m.sales[here] += 1
                often = m.sales[here] >= (SELL_TRIES if mine else SEEMS_SOLD)
                if gone:
                    self._is_own(owner(img, card))
                if gone or not card.aside:
                    self._sold(at)
                elif often:                            # it is still there, and only looks different every time
                    m.theirs += 1
                if (self.mine or self.name) != name:   # so what is left of its own may have seemed to be somebody else's
                    m.to_sell = self._sell_points()
                elif again is None or often:           # else the place is the next one again, because units stand behind each other
                    m.to_sell.pop(0)
                return
        m.theirs, m.deaf = m.theirs + (bool(closed) and not mine), m.deaf + (not closed or bool(mine))
        if not closed or mine:
            how = " and after ".join(dict.fromkeys("a click on Sell" if way == "Sell" else way for way in by))
            why = f"its card closed {len(by)} times, after {how}, and each time a click there opened the same one again" if closed else self.stays
            self._keep(card, img)
            self.say_once(f"unsold {bool(closed)} {m.started}", f"can't sell one of the {f'slot {u.slot} ' if u.slot else ''}units: {why}")
        self._leave(hands, card, mine)
        if mine:                                       # it isn't sold with a click somewhere else on it either
            m.to_sell = [point for point in m.to_sell if point[1] is not u]

    stays = ""                                 # what it did in vain to a card that didn't close, for the log

    def _closes(self, hands, card, button=False):
        """Asks the game to sell the unit with this card, which closes it: with X, and if the card is still open then, with a click
        on its Sell button. What closed it, "X" or "Sell", or None. button: the click comes first, because X has closed a card
        before and the unit was still there. Not on a button that something of another program lies on: that click would be
        refused every time."""
        did, but = [], ""
        for way in ("Sell", "X") if button else ("X", "Sell"):
            if way == "X":
                if not hands.sell(lambda: self._is_open(card)):
                    continue
                did.append(way)
                closed = self._card(False)[0] is None
            elif not card.sell:
                but = ", and its Sell button is out of the picture"
                continue
            elif not self._is_open(card):
                but = ", and then it was somewhere else"
                continue
            elif self._in_the_way(hands, *card.sell):
                but = ", and something of another program is on top of its Sell button"
                continue
            else:
                h, w = self.frame.shape[:2]
                did.append(f"a click on Sell at {card.sell[0] / w:.2f} {card.sell[1] / h:.2f}")
                self._click(hands, *card.sell)
                closed = self._card(False, SOLD_S)[0] is None
            if closed:
                return way
        self.stays = "its card stayed open after " + " and after ".join(did) + but if did else "its card wasn't at the same place any more"
        return None

    def _is_open(self, card):
        """Whether that card is still there."""
        img = self._shot()
        now = unit_card(img) if img is not None else None
        return now is not None and math.dist(_place(now), _place(card)) < SAME

    def _leave(self, hands, card, known):
        """Closes the card of a unit that can't be sold, and goes on with the next place. known: there is no need to remember that one."""
        m = self.match
        if not known and not card.aside:
            m.others.append(_place(card))
        m.to_sell.pop(0)
        hands.key("Q")
        if card.aside:
            self._card(False)                          # the next click has to reach the map

    def _opens_again(self, hands, card, img, mine, at):
        """Whether a click there opens that card once more: True, False if it is the one of another unit now, or None if there is none. If
        it may be somebody else's, it clicks twice, because units turn, and a click can go past one that is still there. And whether the
        unit is surely gone: another card proves that only if another name stands above it. The rest of it can change any time."""
        for _ in range(1 if mine else 2):
            self._click(hands, *at)
            other, now = self._card(True)
            if other is not None and not self._is_another(other, now, card, img, mine, at):
                return True, False
            if other is not None:
                hands.key("Q")
                self._card(False)
        if other is None:
            return None, True
        return False, bool(mine) or is_name(owner(now, other), name_in(owner(img, card))) is False

    def _is_another(self, card, img, was, before, mine, at):
        """Whether this card belongs to another unit than the one before it. Above a unit its place tells. At the side of the screen it is
        the same one for all of them, but there what stands on it does. Only two of its own that stand there can be alike in that, too."""
        if not card.aside or not was.aside:
            return math.dist(_place(card), _place(was)) >= SAME
        return not same_card(before, img, card) or mine and (len(self._there(at)) > 1 or self._whose(owner(img, card)) is False)

    def _stud(self, u):
        """How large a stud is where that unit stands, as a fraction of the picture's width."""
        h, w = self.frame.shape[:2]
        return float(self.match.eye.stud(u.fy)) * h / w

    def _there(self, at):
        """The units it has placed that a click there can open, the nearest one first."""
        h, w = self.frame.shape[:2]
        x, y = at[0] / w, at[1] / h
        stud = self.match.eye.stud(y)
        there = [u for u in self.match.units if u.side == self.match.at and abs(u.fx - x) * w / h < WIDE * stud and
                 -2 < (u.fy - y) / stud < TALL]
        return sorted(there, key=lambda u: math.hypot(u.fx - x, u.fy - y))

    def _sold(self, at):
        """The unit there is gone, so there is no need to look for it any more. If that was already so, this was another one that stood in
        front of it or behind it."""
        m, u = self.match, self.match.to_sell[0][1]
        m.sold, self.stats["sold"] = m.sold + 1, self.stats["sold"] + 1
        if any(u is other for other in m.units):
            m.to_sell[1:] = [point for point in m.to_sell[1:] if point[1] is not u]
        else:
            u = next(iter(self._there(at)), None)
        m.units = [other for other in m.units if other is not u]

    def _whose(self, letters, sure=True):
        """Whose unit a card belongs to, by what owner() has read there: True if it is its own, False if it is somebody else's, None if
        it can't tell. The name in Roblox's log might be wrong. So as long as nothing has proven it, it can't tell either if it has to be
        sure."""
        mine = is_name(letters, self.mine or self.name)
        return None if mine is False and sure and not self.mine else mine

    def _is_own(self, letters):
        """The money went down for E on a card with that name, or its unit is gone after X, so it is its own. Another name than the one in
        the log has to be there twice. When it isn't the one that seemed to be proven, one of them was read wrong, and it begins anew."""
        if self._whose(letters) is False:
            self.mine = None
            self.paid.clear()
            self.say_once("name", "one of its units seemed to belong to another player, so it learns again what stands on its cards")
        name = self.mine or self.name
        known, new = is_name(letters, name), name_in(letters)
        if known:
            self.mine = name
        elif new and (known is False or " " in name):  # it is still called Account 1, say
            self.paid[new] += 1
            if self.paid[new] > 1:
                self.mine = new

    def _read_card(self, img):
        """The open card of a unit, or None. What is written on it doesn't count any more once that was wrong."""
        card = unit_card(img) if img is not None else None
        return replace(card, most=False, price=0) if card is not None and self.misread else card

    def _is_in_front(self, card, u):
        """Whether that is the card of another one of its units, that stands in front of this one. A card at the side of the screen can't
        tell. And it only counts between kinds of units of which a card was where it has to be for the unit that was clicked, in this
        match: how far above a unit its card is can differ from one kind to the next, and with how the camera looks down."""
        if card is None or card.aside or not card.buttons:
            return False
        m, off = self.match, lambda o: self._off(card, o)
        if off(u) < 1:
            m.fits.add(u.slot)
        return u.slot in m.fits and any(o.side == u.side and o.slot in m.fits and off(o) < min(1, off(u) - 0.8)      # it is 0.5 off
                                        for o in m.units)                                                            # at most

    def _off(self, card, u):
        """How many studs away from that unit the place is that a card above a unit belongs to."""
        (h, w), (_, x, _, y, wide, high) = self.frame.shape[:2], card.buttons
        stud = wide / BUTTON_WIDE
        return math.dist((u.fx * w, u.fy * h), (x + wide / 2 + UNDER[0] * stud, y + high / 2 + UNDER[1] * stud)) / stud

    def _card(self, wanted, seconds=CARD_S):
        """Waits a moment for a unit's card to open (or to close). The card or None, and the last picture. At the side of the screen
        it may slide in, so there it has to be at the same place twice."""
        looks, more, before = max(1, round(seconds / 0.1)), SLIDES, None
        while looks:
            time.sleep(0.1)
            img = self._shot()
            card = self._read_card(img)
            if (card is not None) == wanted:
                if not wanted or not card.aside or before and before.sell == card.sell:
                    break
                looks, more = looks + (more > 0), more - 1
            looks, before = looks - 1, card
        if card is not None:
            self.cards, self.aside = True, card.aside
        self.seen.card(self, img, card)
        return card, img

    # ---- the match
    def _speed_up(self, hands, now):
        """One click counts for everybody in the match, so it looks once more: another window may have been faster."""
        self.next_at = now + 0.5
        img = system.grab(self.win)
        screen, hits = classify(img, self.T) if img is not None else (None, {})
        if screen != "match" or hits["speed"][0] != "1x":
            return
        if self._in_the_way(hands, *hits["speed"][1].center):
            self.speed_at = now + MISSED_COOL_S
            return
        self._click(hands, *hits["speed"][1].center)
        self.speed_left -= 1
        self.speed_at = now + SPEED_COOL_S * 2 ** (SPEED_TRIES - 1 - self.speed_left)

    def _slot(self, key):
        m = self.match
        if key not in m.slots:
            m.slots[key] = Slot(key)
        return m.slots[key]

    def _slots(self):
        """The ones it may place: Endless has its own choice."""
        return [self._slot(key) for key in self.cfg.get("endless_slots" if self.match.endless else "slots", [])]

    def _left(self, side=None):
        """Those that aren't at their limit yet. One that only makes others stronger waits until it is worth it, unless there are none
        to come any more, and on that side it is only left if most of those without one are there, not counting sides without room.
        One that costs as much as those do waits as well while the picture on its card isn't there yet, if there is another, or
        if your other accounts are in this match: they hold the line until then."""
        left = [s for s in self._slots() if not s.capped and not (self.match.cards and s.key not in self.match.cards)]
        tries, hitters = self.match.sides[self.match.at if side is None else side].tries, self._hitters()
        others = [s for s in left if not s.booster and self._comes(s, tries)]
        hitters = [u for u in hitters if self.match.sides[u.side].full < NO_PLACE] or hitters
        down = Counter(u.side for u in [u for u in hitters if not self._boosted(u)] or hitters)
        here = side is None or down[side] >= max(down.values(), default=0)
        alone = not others and self.match.looks >= LOOKS                    # before that, the other cards may still come up
        goes = lambda s: not self._ahead() if alone else bool(hitters) and (self._pays(s) or self._idle(s, others))
        may = [s for s in left if not s.booster or here and goes(s)]
        known = [s for s in may if s.booster is not None or s.key not in self.match.cards or s.price not in BOOSTERS_COST]
        return known if self.match.looks < (PICTURES if known or self._allies() else LOOKS) else may

    def _comes(self, slot, tries):
        """Whether more of them are likely to go down here. Not after one was held over every good spot in vain or wasn't placed: the
        game doesn't always say that a unit is at its limit, and then nothing may wait for it. Ten red spots aren't all of them."""
        down = sum(u.slot == slot.key for u in self.match.units)
        return not slot.refused and not tries[slot.key].refused and down < self.limits.get((slot.key, slot.price), math.inf)

    def _boosted(self, u):
        """Whether one that makes others stronger stands close enough to it."""
        seen = lambda it: self.match.eye.ground(it.fx, it.fy, self.frame.shape)
        far = lambda b: math.dist(u.stands, b.stands) if u.stands and b.stands else math.dist(seen(u), seen(b))     # on the map, or
        return any(self._slot(b.slot).booster and b.side == u.side and far(b) < BOOST[1] for b in self.match.units)   # in the picture

    def _pays(self, slot):
        """Whether one more unit that only makes others stronger is worth its price by now."""
        m = self.match
        have, few, price = sum(u.slot == slot.key for u in m.units), self._friends() < FRIENDS, slot.price or LIKELY
        return m.spent + sum(o.spent for o in self._allies()) + (m.money or 0) >= PAYS * price * (1 + have) * (3 if few else 1)

    def _idle(self, slot, others):
        """Whether the money for one would only lie there. others: the slots of which units are still to come. When there is enough for
        one of those soon, it is for that: the first few are what a night is won with."""
        m, money = self.match, self.match.money or 0
        soon = self._soon(money, m.got[-1][0] if m.got else 0.0)
        return m.idle >= IDLE_S and money >= (slot.price or LIKELY) and not any(money < s.price <= soon for s in others)

    def _hitters(self):
        """The units that hit somebody."""
        return [u for u in self.match.units if not self._slot(u.slot).booster]

    def _allies(self):
        """The matches of your other accounts that are this one as well. Nothing on the screen says so, but Roblox's log does: their
        windows are on the same server. Two that begin the same night at the same second, each for itself, are not. On a map it
        doesn't know there are none: nobody could tell where their units are."""
        m, found = self.match, [o.match for o in self.others() if self.server and o.server == self.server and o.screen in IN_MATCH]
        return [o for o in found if o and m.map and m.map is not endless and o.map is m.map]

    def _theirs(self):
        """The units of those: (unit, where on the map it stands, its slot)."""
        return [(u, u.stands, o.slots[u.slot]) for o in self._allies() for u in list(o.units) if u.stands and u.slot in o.slots]

    def _friends(self):
        """How many units that hit somebody are down, those of your other accounts too."""
        return len(self._hitters()) + sum(not slot.booster for *_, slot in self._theirs())

    def _ahead(self):
        """Whether your other accounts in this match still have to place the units that its boosters are for."""
        return time.monotonic() - self.match.started < AHEAD_S and self._friends() < FRIENDS and bool(self._allies())

    def _read_prices(self, now):
        """What the units cost stands on their cards. Looks until it knows all of them, and a few times whether an empty slot
        stays empty: the cards can come up one after the other, and what is on them even later."""
        m, slots = self.match, self._slots()
        knows = lambda s: s.key not in m.cards or s.price and (s.booster is not None or m.looks >= PICTURES)
        if now < m.cards_at or m.looks >= LOOKS and all(map(knows, slots)):
            return
        cards, m.cards_at = self.prices.read(self.frame), now + 1
        boosters = self.prices.boosters(self.frame) if cards else {}
        for s in slots:
            s.price = s.price or cards.get(s.key) or 0
            boosts = boosters.get(s.key, False)          # without an answer there is nothing to wait for
            if s.key in cards and boosts is not None and not s.booster:            # something can be in front of the picture
                s.booster = boosts
                if s.booster:
                    self._tell_booster(s)
        if set(cards) - m.cards:
            m.cards |= set(cards)
            self.log(self.name, "the units cost " + ", ".join(f"${p:,}" if p else "?" for p in cards.values()))
        m.looks += bool(cards)

    def _tell_too_dear(self):
        """Says why nothing happens while the first enemies walk by: there isn't enough money for any unit yet. Once for the same prices."""
        m, slots = self.match, [s for s in self._slots() if s.key in self.match.cards and not s.booster]
        if m.units or m.wave is None or m.wave > 1 or not slots or not all(s.price for s in slots):
            return
        least, start = min(s.price for s in slots), m.cash[0][1]
        if least > max(start, m.money):
            self.say_once(f"dear {least} {start}", f"the cheapest unit in your slots costs ${least:,}, and it starts with ${start:,}. So it has to "
                                                   "wait for more money first. A cheaper unit in one of the slots would help")

    def _tell_booster(self, s):
        self.log(self.name, f"slot {s.key} only makes others stronger, so it goes between them")

    def _is_surely_of(self, card, u, at):
        """Whether the card that a click there has opened is surely the one of a unit from this slot. Above a unit its place has to be
        the right one, too: somebody can have placed more units by hand."""
        (h, w), m, (beside, (least, most)) = self.frame.shape[:2], self.match, OPENS

        def opens(o):
            stud = float(m.eye.stud(o.fy)) * h
            return abs(o.fx * w - at[0]) < beside * stud and least < (o.fy * h - at[1]) / stud < most
        if not card.aside and not (card.buttons and self._off(card, u) < 1):
            return False
        return not any(o.side == m.at and o.slot != u.slot and opens(o) for o in m.units)

    def _learn(self, u, card, img, letters, at):
        """What a unit does stands on its open card, and that counts more than the picture of its slot. But only when it is surely its own:
        what it learns stays on the disk."""
        if card is None or not u.slot or self._whose(letters) is not True or not self._is_surely_of(card, u, at):
            return
        s = self._slot(u.slot)
        if s.says is None and not s.asked:
            self._recall(s)
        if s.says is False or s.kept or s.says is None and s.asked >= ASKS:
            return
        if s.says is None:
            s.asked += 1
            says = only_boosts(img, card)
            if says is False and s.booster and not self.prices.forget(self.frame, s.key):
                says = None                              # its picture came with the app, and that counts more than one card: the
            if says and not s.booster:                   # card of a unit that stands in front of it may have opened instead
                self._tell_booster(s)
            elif says is False and s.booster:
                self.log(self.name, f"slot {s.key} doesn't only make others stronger, says its card")
            s.says, s.booster = says, s.booster if says is None else says
            picture = self._picture(s)
            if picture is not None:
                self.told[s.key, s.price, self.frame.shape[:2]] = picture, s.says, s.asked
        if s.says:
            s.kept = self.prices.learn(self.frame, s.key)

    def _picture(self, s):
        """What is on the hotbar card of that slot, or None while that can't be seen."""
        return self.prices.plain(self.frame, s.key)

    def _recall(self, s):
        """What the cards of that slot said in a match before, or how often they couldn't be read: reading one takes a moment, and no other
        window has the mouse then. Only for the same unit at the same price, in a window of the same size. And that it hits somebody
        doesn't count when its picture says something else by now."""
        picture, (was, says, asked) = self._picture(s), self.told.get((s.key, s.price, self.frame.shape[:2]), (None, None, 0))
        if picture is None or was is None or float((picture * was).sum()) <= SAME_UNIT or says is False and s.booster:
            return
        if says and not s.booster:
            s.booster = True
            self._tell_booster(s)
        s.says, s.asked = says, asked

    def _pick_slot(self, money, now, side=None):
        """One whose price isn't known yet and might be covered (to learn it), else the dearest the money covers. But first come
        those that were tried in vain less often. In Endless there is soon money for everything, so there one that only makes others
        stronger comes after those it has money for: then it also knows where most of them are. Elsewhere one that isn't worth it yet
        comes after those that weren't tried in vain more often. For this side, or another one."""
        side = self.match.at if side is None else side
        slots, tries = [], self.match.sides[side].tries
        for s in self._left(side):
            rested = now >= max(s.cool_until, tries[s.key].cool_until)
            if s.price:
                if rested and s.price <= money:
                    slots.append(s)
            elif rested or money > s.floor * MORE_MONEY and now >= s.tried_at + SLOT_COOL_S:
                slots.append(s)
        last, early = lambda s: self.match.endless and bool(s.booster), lambda s: bool(s.booster) and not self._pays(s)
        return min(slots, key=lambda s: (last(s), tries[s.key].vain + s.refused, early(s), s.price > 0, -s.price), default=None)

    def _spare(self, money, now, good={}):
        """How much of the money is for upgrades: what is left after the next unit, if there is a good place for one, and at first
        after the first FEW of them. When it costs more than there is, nothing is left if there will be enough soon. With more than
        that they take turns: then it is the time that is short, and an upgrade is up to three levels at once. good: how many good
        places a slot has, if that is known."""
        m, tries, down = self.match, self.match.side.tries, Counter(u.slot for u in self.match.units)
        left = [s for s in self._left(m.at) if s.price and not s.refused and not tries[s.key].vain
                and down[s.key] < self.limits.get((s.key, s.price), math.inf)]
        if not left:
            return money
        slot = min(left, key=lambda s: (s.price > money, abs(s.price - money)))         # the dearest it can pay for, or the cheapest
        if slot.price > self._soon(money, now) or not (good[slot.key] if slot.key in good else self._spots((), slot)[1]):
            return money
        return max(0, money - slot.price * max(1, FEW - len(m.units)))

    def _soon(self, money, now):
        """How much money there will be soon if it goes on coming in like that."""
        m = self.match
        began, had = m.got[0] if m.got else (now, money + m.spent)
        return money + max(0, money + m.spent - had) / max(1.0, now - began) * NEARLY_S

    def _pick_upgrade(self, money, now, everywhere=False):
        """The unit that gets the next level: the one that was clicked everywhere in vain the least often, and of those the cheapest,
        so that the money is spent at once. With PLENTY of it the dearest: each takes as long to click, and that one's level does the
        most."""
        best, booster = None, lambda u: self._slot(u.slot).booster
        for u in self.match.units:
            if u.maxed or now < u.again_at or money < u.needs:
                continue
            if u.side == self.match.at and not _in_reach(u) or u.side != self.match.at and not everywhere:
                continue
            if u.next_cost > money:
                continue
            times, plenty = DEAR if booster(u) else 1, u.next_cost * PLENTY <= money
            cost = (u.most + u.misses) // len(AIMS), not plenty, -u.next_cost / times if plenty else u.next_cost * times
            if best is None or cost < best[0]:
                best = (cost, u)
        return best[1] if best else None

    def _chat(self):
        """How far Roblox's chat window can reach from the top left corner of this window, in pixels."""
        zoom = system.zoom(self.win)
        return CHAT[0] * zoom, CHAT[1] * zoom

    def _by_the_chat(self, p):
        """Whether a spot may be under the chat window, if that is open."""
        (x, y), (h, w) = self._chat(), self.frame.shape[:2]
        return p[0] * w < x and p[1] * h < y

    def _covered(self, p, chat=None):
        """Whether it is known to be, or so close below it that a click higher up on a unit there is."""
        if self.chat_open and self._by_the_chat((p[0], p[1] + AIMS[-1][1])):
            return True
        x, y = chat or self.match.chat
        return p[0] <= x and p[1] <= y - AIMS[-1][1]

    def _keys_back(self, hands):
        """A click at the top between the chat and the list of players, where nothing is: after it the keys go to the game again.
        Not in a window so narrow that the two leave no room there."""
        (h, w), zoom = self.frame.shape[:2], system.zoom(self.win)
        left, right = CHAT[0] * zoom, w - PLAYERS * zoom
        if left < right:
            self._click(hands, int(left + right) // 2, h // 10)

    def _typed(self, hands, before):
        """Whether the E for a unit went into Roblox's chat: that lies open over the unit, and the click was one on its box. From then
        on every key is a letter in there, and a click on its round button would send them to everybody. So it takes the keys back,
        and leaves alone what is under the chat for the rest of this match, or until you press Start again."""
        img = system.grab(self.win)
        if img is None or not typed_in_chat(before, img, system.zoom(self.win)):
            return False
        self.chat_open = True
        self._keys_back(hands)
        self.say_once("chat", "Roblox's chat is open over some units, and a click on one of them went into it. It leaves those alone "
                              "in this match. Close the chat and press Start again, then it upgrades them too")
        return True

    def _spots(self, marked, slot):
        """(places for a unit from that slot as fractions, the best first, how many of them are good ones it hasn't tried). After
        those come the ones a unit has to reach far from, and what was red before."""
        m, side = self.match, self.match.side
        tried, path = side.tries[slot.key].spots, side.path()
        if m.view:
            x, y, away, which = self._in_sight()
            best = m.map.places()[2] if m.map is endless else m.map.worth([(*u.stands, u.level) for u in self._hitters() if u.stands])
            near = [one for one in zip(x.tolist(), y.tolist(), away.tolist(), best[which].tolist()) if one[2] < m.within]
            most = max((best for *_, best in near), default=1)
            worth = {(x, y): (round(5 * best / most), -away, 0) for x, y, away, best in near}     # as good ones: the nearest first
            worth, path = {p: worth[p] for p in _free(worth)}, [None] * TRAIL
        else:
            worth = self._worth(_free(m.eye.on_floor(PLAY_AREA, self.frame.shape, APART, LEAST)), path)
        close = dict(zip(worth, self._close(list(worth))))
        between = slot.booster and self._between(worth)
        if between:                                      # there it can hardly help hiding one of them from a click a little
            worth, path = {p: (much - close[p], *rest) for p, (much, *rest) in between.items()}, [None] * TRAIL
            close = {p: 2 * (it == 2) for p, it in close.items()}
        worth.update({p: (math.inf, -i, 0) for i, p in enumerate(marked)})     # in the order you marked them, and only gone when
        close.update({p: 2 * self._taken(p) for p in marked})                  # a unit stands right there
        seen = lambda p: tried[p] + (p in side.bad)
        least = 5 if between else POOR if m.view and m.map is not endless else 1
        poor = lambda p: worth[p][0] < least and len(path) >= TRAIL        # it hardly reaches the path, or the others
        places = [p for p in worth if worth[p][2] <= FURTHEST and close[p] < 2 and not self._covered(p)]
        places.sort(key=lambda p: (seen(p), poor(p), close[p], -worth[p][0], poor(p) and worth[p][2], -worth[p][1],
                                   abs(p[0] - 0.5) + abs(p[1] - 0.4)))         # nothing known yet: centre out
        good = sum(not seen(p) and not poor(p) for p in places)
        return (places if not m.view or m.map is endless else self._spread(places[:good]) + places[good:]), good

    def _floor(self, x, y):
        """Where on the floor these places in the picture are, in studs."""
        return np.stack((self.match.view.on_map if self.match.view else self.match.eye.ground)(x, y, self.frame.shape), axis=-1)

    def _near(self, place):
        """How many of its units are close enough to that place on the floor to be made stronger from there."""
        return sum(math.dist(place, at) < BOOST[1] for _, at, slot in self._standing() if not slot.booster)

    def _standing(self):
        """Its units, where on the floor each of them stands, and their slots. Only those on this side, if it doesn't know the map, and
        else those of your other accounts as well."""
        m = self.match
        return [(u, u.stands if m.view else self._floor(u.fx, u.fy), self._slot(u.slot)) for u in m.units
                if (u.stands if m.view else u.side == m.at)] + (self._theirs() if m.view else [])

    def _between(self, worth):
        """The same places for a unit that only makes others stronger: how much of them it reaches from there, in tenths of the most.
        Out of as good ones it takes one in the middle of those, and leaves the best places to them. {} when there are none."""
        units = self._standing()
        others = [it for it in units if not it[2].booster]
        if not worth or not others:
            return {}
        reach = lambda a, b: np.clip((BOOST[1] - np.linalg.norm(a[:, None] - b[None], axis=2)) / (BOOST[1] - BOOST[0]), 0, 1)
        there, here = np.array([at for _, at, _ in others], float), self._floor(*np.array(list(worth), float).T)
        much = np.array([math.sqrt(max(1, slot.price)) * (1 + u.level) for u, _, slot in others])      # what they are good for
        if self.match.view and self.match.map is endless:
            much *= endless.reached(there)
        have = [at for _, at, slot in units if slot.booster]
        if have:
            much *= 1 - TWICE * reach(there, np.array(have, float)).max(axis=1)
        each = reach(here, there) * much
        reached, far = each.sum(axis=1), np.linalg.norm(here[:, None] - there[None], axis=2)
        middle = (each * far).sum(axis=1) / np.maximum(1e-9, reached)
        reached[[0 < away < BESIDE for *_, away in worth.values()]] *= 0.4                             # nothing can stand on the path
        most = max(1e-9, reached.max())
        return {p: (round(10 * r / most), -mean - old, 0) for (p, (old, *_)), r, mean in zip(worth.items(), reached.tolist(), middle.tolist())}

    def _spread(self, places):
        """The same places, but the first ones are further apart: what is in the way at one of them may be next to it as well."""
        if not places:
            return places
        at, first = np.stack(self.match.view.on_map(*np.array(places).T, self.frame.shape), axis=1), []
        for i in range(len(places)):
            if len(first) < SPOTS and all(np.hypot(*(at[i] - at[j])) >= SPREAD for j in first):
                first.append(i)
        return [places[i] for i in first] + [p for i, p in enumerate(places) if i not in set(first)]

    def _taken(self, p):
        """Whether a unit stands there already."""
        at = lambda x, y: np.array(self.match.eye.ground(x, y, self.frame.shape))
        return any(np.hypot(*at(*p) - at(u.fx, u.fy)) < APART_LEAST for u in self.match.units if u.side == self.match.at)

    def _close(self, places):
        """For each of these places: 2 if a unit is in the way there, 1 if one of the two would hide the other from a click, 0 if
        it is clear. All of them at once, because it is asked for hundreds at every look."""
        (h, w), (x, y), eye = self.frame.shape[:2], np.array(places, float).reshape(-1, 2).T, self.match.eye
        found, here, floor = np.zeros(len(x), int), eye.stud(y), np.stack(eye.ground(x, y, self.frame.shape))
        for u in self.match.units:
            if u.side != self.match.at:
                continue
            there, at = eye.stud(u.fy), eye.ground(u.fx, u.fy, self.frame.shape)
            off, behind = abs(x - u.fx), u.fy - y
            beside, (across, down) = off * w / h, (gap * min(1, far / at[1]) for gap, far in zip(GAP, SMALLER))
            hides = (off <= across) & (abs(behind) <= down) | (beside < WIDE * here) & (behind <= 0) & (-behind < TALL * here)
            stands = np.hypot(floor[0] - at[0], floor[1] - at[1]) < APART_LEAST
            stands |= (beside < WIDE * there) & (behind >= 0) & (behind < TALL * there)
            found = np.maximum(found, np.where(stands, 2, hides))
        return found.tolist()

    def _in_sight(self):
        """The places on the map where a unit can stand, those in the picture: x and y there, how far away each is, and which of all
        of them it is."""
        x, z, _ = self.match.map.places()
        x, y, away = self.match.view.on_screen(x, z, self.frame.shape)
        x0, y0, x1, y1 = PLAY_AREA
        fine = (away > 1) & (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
        return x[fine], y[fine], away[fine], np.flatnonzero(fine)

    def _worth(self, spots, path):
        """What each of these spots is good for: how much of the enemies' path a unit there would reach, in fifths of the most,
        how much moves around it, and how many studs away the path is."""
        side, reached, near = self.match.side, np.zeros(len(spots)), np.zeros(len(spots))
        if len(path) >= TRAIL and spots:
            began, late = min(side.trail.values(), default=0), (1 + LATER) / 2
            when = [(side.when(p) if p in side.trail else began + WALK_S) - began for p in path]       # what is only drawn is further on
            count = np.array([1 + LATER * t / WALK_S if t <= WALK_S else late for t in when])
            path = np.array(list(path)) * CELL
            there = np.stack(self.match.eye.ground(*np.array(spots).T, self.frame.shape), axis=1)
            far = np.linalg.norm(path[None] - there[:, None], axis=2)
            reached = (np.clip((REACH[1] - far) / (REACH[1] - REACH[0]), 0, 1) * count).sum(axis=1)
            near = far.min(axis=1)                     # nothing can stand on the path itself, and not every unit reaches far
            reached[(near < BESIDE) | (near > REACH[0])] *= 0.4
        most = max(1e-9, reached.max(initial=0))
        return {p: (round(5 * r / most), side.heat.score(*p), far) for p, r, far in zip(spots, reached.tolist(), near.tolist())}

    def _place(self, hands, slot, spots, money, now, good=0):
        """Takes a unit from the hotbar and holds it over one spot after the other until it finds a place. The first ones of them,
        as many as `good` says, are good and new."""
        m, side, img, began = self.match, self.match.side, self.frame, time.monotonic()
        tries = side.tries[slot.key]
        m.turn = "upgrade"
        h, w = img.shape[:2]
        s = ui_scale(img)
        px = lambda p: (int(p[0] * w), int(p[1] * h))
        hidden = self._hidden(hands, map(px, spots))
        if not all(hidden):                              # something small of another program can be on top of some
            spots, good = [p for p, no in zip(spots, hidden) if not no], good - sum(hidden[:good])
        self._move(hands, *px(spots[0]))
        time.sleep(0.12)
        before = system.grab(self.win)
        hands.key(slot.key)
        time.sleep(0.3)
        red, blind, green, full, chat = [], 0, False, False, None
        for p in itertools.islice((p for p in spots if not (chat and self._covered(p, chat))), SPOTS):
            if self._gives_way(began):
                return hands.key("Q")
            x, y = px(p)
            self._move(hands, x, y)
            colour, body, after = None, (), None
            for wait in 0.18, LATE_PREVIEW_S:
                time.sleep(wait)
                after = self._shot()
                if before is not None and after is not None:
                    colour, body = in_hand(before, after, x, y, s)
                if len(body) or not self.tints and colour:
                    break
            self.seen.hold(self, after, slot, p, colour)
            fresh = self.money.read(after) if after is not None else None
            if after is not None and (fresh is None or colour != "red") and self._is_over(after):
                return hands.key("Q")
            if colour is None and blind == BLIND_TRIES and not red:
                break                                    # there is none in your hand
            tries.spots[p] += 1
            if colour == "red":
                red.append(p)
                continue
            if colour is None:
                # no preview, or one too faint to see: a click costs nothing, and only a money drop counts as a
                # placement. Once previews are known to show, there simply is none
                blind += 1
                if self.tints:
                    chat = p if self._by_the_chat(p) else chat
                    continue
            green = colour == "green"
            money = money if fresh is None else fresh
            hands.click()
            self.seen.click(self, x, y)
            cost, down, full = self._placed(money, before, after, body)
            if down:
                slot.price = max(slot.price, cost)
                slot.refused = tries.refused = tries.vain = side.full = 0
                slot.cool_until = tries.cool_until = 0.0
                self.tints = self.tints or green
                side.bad.update(red)                     # it could be placed, only not there
                if chat:                                 # nor there: the chat is open, and swallowed the click
                    m.chat = max(m.chat[0], chat[0]), max(m.chat[1], chat[1])
                if not any(u.side == m.at for u in m.units):
                    m.purse = None                       # that was the one it has saved for
                stud = float(m.eye.stud(p[1])) * h
                m.units.append(Unit(p[0], p[1], slot.key, last_cost=slot.price, side=m.at,
                                    aims=_aims(body, x, y, w, h, stud), body=_on_body(body, x, y, w, h, stud),
                                    stands=m.view and tuple(map(float, m.view.on_map(*p, img.shape))), under=m.view))
                self.stats["placed"] += 1
                m.spent += cost or slot.price
                self.log(self.name, f"placed a unit from slot {slot.key}{f' for ${slot.price:,}' if slot.price else ''}, {len(m.units)} down now"
                         + (f". It is close to {self._near(self._floor(*p))} of the others" if slot.booster else ""))
                self.next_at = now + 0.4
                self._at_known_limit(slot)
                return
            if full or green and (chat or not self._by_the_chat(p)):
                break
            chat = p if green else chat                  # that may be why. Tries it somewhere else
        if chat:                                         # takes the keys back from it
            self._keys_back(hands)
        hands.key("Q")                                   # let go of the preview
        if green or slot.price and money >= slot.price:
            side.bad.update(red)
        now += time.monotonic() - began
        slot.floor, slot.tried_at = max(slot.floor, money), now
        self.next_at = now + 0.4
        if m.view and m.map is endless and not m.units:  # maybe that is too far away. Then it tries nearer places right away
            m.within = NEARER * min(m.view.away(*p, img.shape) for p in tries.spots if tries.spots[p])
            if m.within < TOO_NEAR:
                m.view, m.view_at = None, math.inf       # that isn't it either, so it goes on as on any other map
            return
        it = tries if red and not green else slot        # red is only about these spots, everything else about the unit
        if it is tries:
            tries.vain += 1
            if any(not tries.spots[p] for p in spots[:good]):
                tries.cool_until = now + min(SLOT_COOL_MAX_S, SPOTS_S * 2 ** max(0, tries.vain - PATIENT))         # the next ones
                return
            side.full += 1
        it.refused += 1
        it.cool_until = now + min(SLOT_COOL_MAX_S, SLOT_COOL_S * 2 ** (it.refused - 1))
        if full or green and slot.price and money >= slot.price and slot.refused >= FULL and any(u.slot == slot.key for u in m.units):
            slot.capped, self.limits[slot.key, slot.price] = True, sum(u.slot == slot.key for u in m.units)
            self.log(self.name, f"slot {slot.key} is at its limit for this match")
            if full:                                     # else it may have been something else
                self._know_limit(slot)

    def _same_game(self, slot):
        """What the limit of a slot can depend on: the night, the loadout, and how many of your accounts play it together."""
        m, together = self.match, sum(bool(self.server) and o.server == self.server for o in self.others())
        return slot.key, m.endless, m.total, self.plays, str(m.night), together, tuple(sorted((s.key, s.price) for s in m.slots.values()))

    def _know_limit(self, slot):
        """The game has just said that there can't be more of them. Not in a match of which it has forgotten units: then it would count
        too few."""
        if self.match.partly:
            return
        many, known = sum(u.slot == slot.key for u in self.match.units), self.known.get(self._same_game(slot))
        self.known[self._same_game(slot)] = [many, known[1] + 1 if known and known[0] == many else 1, 0]

    def _at_known_limit(self, slot):
        """Leaves a slot alone once it has as many units as the game let it have in the last matches: that saves a vain try."""
        known = self.known.get(self._same_game(slot))
        if known and known[1] >= KNOWN and known[2] < TRUSTED and sum(u.slot == slot.key for u in self.match.units) == known[0]:
            known[2] += 1
            slot.capped = True
            self.log(self.name, f"slot {slot.key} is at its limit, as in the matches before")

    def _placed(self, money, before, held, body):
        """What came of the click with a unit in hand: (what it cost, whether it is down, whether the game says that it can't be
        placed any more). Without its price to be seen it is down if something stands there from now on. `before` is the picture
        without it, and `held` the one with it in hand."""
        there, full = [], []

        def look(img):
            there.append(is_there(before, img, body))
            full.append(no_more(held, img))
            return full[-1]
        cost = self._paid(money, 0.8, look)
        full = any(full) and not cost
        return cost, bool(cost) or not full and len(there) >= 3 and all(there[-3:]), full

    def _is_over(self, img):
        """Whether the match has ended meanwhile, or something is in front of it. There are other buttons to hit then. A match
        it can't make out for a moment is "loading", and it goes on there."""
        screen, hits = classify(img, self.T)
        return screen not in ("match", "loading") or "popup" in hits

    def _gives_way(self, began):
        """Whether an end screen in another window can't wait for the rest of a step that began then. That takes a look at all of them."""
        if time.monotonic() - max(began, self.others_at) < HURRY_S:
            return False
        waits, self.others_at = self.hurry(), time.monotonic()
        return waits

    def _upgrade(self, hands, u, money, now):
        """Clicks a unit, so that its card opens, and presses E unless it says there that this is in vain. It goes on with the next
        level for as long as the card tells what that costs and there is enough for it."""
        self.match.turn = "place"
        h, w = self.frame.shape[:2]
        first = u.ways.index(2) if u.most >= len(AIMS) and 2 in u.ways else 0
        aimed = self._own_place(u, u.ways[(first + u.misses // len(AIMS)) % len(u.ways)])
        at = [int((at + more) * size) for at, more, size in zip((u.fx, u.fy), aimed, (w, h))]
        if self._in_the_way(hands, *at) or self.chat_open and self._by_the_chat((at[0] / w, at[1] / h)):
            u.again_at = now + MISSED_COOL_S             # the others don't wait for that, and it may lie there for the whole match
            u.aim, u.misses = (u.aim + 1) % len(AIMS), u.misses + 1
            return
        self._click(hands, *at)
        card, img = self._card(True)
        fresh = self.money.read(img) if img is not None else None
        money, cost, ups = money if fresh is None else fresh, 0, 0
        letters = owner(img, card) if card is not None else None
        opened = card, img, letters
        opens = card is not None
        theirs = self._whose(letters) is False           # E does nothing on those. But a name that was read wrong must not stop this unit
        front = self._is_in_front(card, u)               # then the levels aren't for that one, and it clicks somewhere else
        dear, most = card is not None and not card.most and card.price > money, round(u.last_cost * NEXT_PRICE)
        odd = dear and card.price > most                 # more than this unit can cost: read wrong, or another one's
        more = not (u.most if card is None else card.most and u.most or dear and not odd) and not (theirs and money < 2 * u.vain)
        more = more and not front
        self.match.fronts += front
        if card is not None and not card.most and not front and (odd or not card.price):
            self._note_odd(card, img)
        pressed = clicked = False
        while more:
            self._buy(hands, card)                       # at first also without a card: it may have come up late, or not be readable,
            cost, pressed = self._paid(money, 0.6), True                     # and once when it says MAX: that may be read wrong
            about = 0 if cost or theirs else self._by_its_card(u, card, money)
            cost = cost or about
            if cost and card is not None and card.most:
                self.misread = True
                self.log(self.name, "a unit's card said MAX, but it could go up, so from now on it doesn't go by the cards")
            elif cost and odd:
                self.misread = True
                self.log(self.name, f"a unit's card said ${card.price:,} or more, but its next level cost {'about ' * bool(about)}${cost:,}, "
                                    "so from now on it doesn't go by the cards")
            if cost:
                if not about:                            # else another player may have bought that one, for a unit of their own
                    self._is_own(letters)
                card, money = self._went_up(u, cost, about)
                front = self._is_in_front(card, u)
                letters, theirs, ups, odd = None, False, ups + 1, False
            elif theirs:
                u.vain = money
            more = (cost and card is not None and not front and card.price and money is not None
                    and u.next_cost <= self._spare(money, time.monotonic()) and not self._gives_way(now))
        plenty = (card is not None and money is not None and not card.most         # the money may be unreadable right after a level
                  and (money >= 10 * card.price > 0 or money >= most > 0))
        if pressed and not ups and plenty and not (theirs or front) and self.match.pushed < PUSHES and not self._gives_way(now):
            clicked = self._buy(hands, card, True)       # there was enough by far, so the key may not be the one for it here
            cost = self._paid(money, 0.6) if clicked else 0
            about = self._by_its_card(u, card, money) if clicked and not cost else 0
            cost = cost or about
            self.match.pushed += clicked and not cost
            if cost:                                     # E stays what it tries first: that one is known to work in the game
                self.say_once("button", "E bought no level for a unit, but a click on the button of its card did")
                if not about:
                    self._is_own(letters)
                card, money = self._went_up(u, cost, about)
                front, ups = self._is_in_front(card, u), ups + 1
        if pressed and not ups and card is None and self._by_the_chat((at[0] / w, at[1] / h)) and self._typed(hands, img):
            u.again_at, u.aim, u.misses = now + MISSED_COOL_S, (u.aim + 1) % len(AIMS), u.misses + 1
            self.next_at = now + 0.4
            return                                       # without Q: that would be the next letter
        hands.key("Q")
        if card is not None:
            self._card(False)                            # the next step may come right away, and has to see the map without it
        if not front:
            self._learn(u, *opened, at)
        self.next_at = now + 0.4
        self._note(u, aimed, ups, theirs, front, opened[0])
        if cost or ups and money >= 10 * card.price:     # a key that got lost: it opens this unit once more
            return
        if not ups:
            self._in_vain(opened, theirs, front, pressed, clicked, money >= most > 0)
        other = theirs or front or card is not None and not card.most and money >= most > 0             # its own can't be so dear
        if card is not None and money < 10 * card.price and not other:
            u.needs = min(10 * card.price, round(money * MORE_MONEY))
            if money < card.price:                       # but it never waits for a price that this unit can't have
                u.needs = card.price if card.price <= most else min(most or card.price, u.needs)
            u.most = 0
        elif not other and (u.most or card is not None and card.most):       # it, or one that stands in front of it
            if not u.most:
                u.ahead = frozenset(id(o) for o in self.match.units if o.level > u.level)
            u.aim, u.most = (u.aim + 1) % len(AIMS), u.most + 1
            if u.most == len(AIMS):
                u.misses = 0                             # now where units usually are, and from there on through the other ways
            if u.most == len(AIMS) * (1 if u.aims == AIMS else 2):       # the usual places, too
                self._levels_went_there(u, h / w)
        elif not (theirs or front) and money < u.last_cost * NEXT_PRICE and (card or not self.cards):
            u.needs = round(money * MORE_MONEY)          # may just be too dear yet
        else:                                            # there is enough or no card, so the click missed or opened another one
            u.aim, u.blind = (u.aim + 1) % len(AIMS), not opens
            u.misses += 1
            if u.misses % len(AIMS) == 0:                # with another one in front of it, it tries all the other places first
                rounds = u.misses // len(AIMS) - (len(u.ways) if theirs or front else 1)
                u.again_at = now + min(MISSED_COOL_MAX_S, MISSED_COOL_S * 2 ** min(9, max(0, rounds)))
                why = ", one of another player is in front of it" if theirs else ""
                self.say_once(f"missed {u.fx} {u.fy}", f"can't open one of the slot {u.slot} units{why}, trying it again later")

    def _own_place(self, u, way):
        """Where to click a unit next, as Unit.aimed tells it. A place beside it can be on another one of its units, and then that one
        gets the levels, and this one the credit for them. So where another one is nearer it clicks this one's own body instead."""
        stud, tries = self._stud(u), [(u, way), (replace(u, blind=True), 0), (replace(u, aims=AIMS, body=()), 0)]
        places = [one.aimed(0, how, stud) for one, how in tries]
        return next((place for place in places if not self._is_nearer(u, place)), places[-1])

    def _is_nearer(self, u, place):
        """Whether a click there is at the height of another one of its units, and in the picture closer to that one's middle than to its
        own. When they stand right behind each other it is as close to both: then its left and its right are all there is to click."""
        (h, w), (below, above) = self.frame.shape[:2], OPENS[1]
        x, y, beside = u.fx + place[0], u.fy + place[1], abs(place[0]) - 1 / w
        return any(o is not u and o.side == u.side and abs(x - o.fx) < beside and below <= (o.fy - y) * h / w / stud <= above
                   for o in self.match.units for stud in [max(1e-6, self._stud(o))])

    def _note_odd(self, card, img):
        """A price that it can't read, or that this unit can't have. It holds nothing up, but a report has to tell why."""
        m = self.match
        m.odd[card.digits] += 1
        if card.buttons and img is not None:
            x, _, _, y, w, h = map(round, card.buttons)
            part = img[max(0, y):y + h, max(0, x):x + w]
            m.odd_button = part.copy() if part.size else m.odd_button
        if card.aside and not self.misread:
            self.say_once("odd price", f"the price on a unit's card can't be right, it seems to have {card.digits} digits. "
                                       "It tries the upgrade all the same")

    def _note(self, u, aimed, ups, theirs, front, card):
        """What a click on a unit did, and how many studs beside its spot and above it that was."""
        stud = self._stud(u)
        if stud > 0:
            h, w = self.frame.shape[:2]
            did = ("bought a level" if ups else "no card" if card is None else "another player's" if theirs else "one in front" if front
                   else "MAX" if card.most else "card")
            u.tried = (*u.tried, f"{aimed[0] / stud:+.1f} {-aimed[1] * h / w / stud:.1f} {did}")[-2 * len(AIMS):]

    def _buy(self, hands, card, click=False):
        """Asks for the next level of the unit whose card is open: with E, or with a click on the card's green button, and then says
        whether it has clicked. Not on a button that isn't there any more or that something lies on."""
        if click and card is not None and card.buttons:
            x, _, _, y, w, h = card.buttons
            high, wide = self.frame.shape[:2]            # a card above a unit at the edge can be partly out of the picture
            if 0 < x + w // 2 < wide and 0 < y + h // 2 < high and self._is_open(card) and not self._in_the_way(hands, x + w // 2, y + h // 2):
                self._click(hands, x + w // 2, y + h // 2)
                return True
        if not click:
            hands.key("E")
        return False

    def _keep(self, card, img):
        """The buttons of a card that did nothing, for a report."""
        if card is not None and card.buttons and img is not None:
            x, _, last, y, w, h = map(round, card.buttons)
            self.match.row = img[max(0, y - h // 2):y + h + h // 2, max(0, x - w // 4):last + w + w // 4].copy()

    def _in_vain(self, opened, theirs, front, pressed, clicked, enough):
        """Notes for a report what it saw when it tried to upgrade a unit and nothing came of it, and keeps the card's buttons. When
        that goes on and no unit got better in this match, though there is enough money, the log says it, too."""
        card, img, _ = opened
        saw = ("no card" if card is None else "a card that said MAX" if card.most else
               f"a card that said ${card.price:,} or more" if card.price else "a card with a price it can't read")
        saw += " of another player" if theirs else " of a unit in front" if front else ""
        self.match.vain[saw + (", E and a click on its button took nothing" if clicked else ", E took nothing" if pressed
                               else ", E not pressed")] += 1
        self._keep(card, img)
        m = self.match
        m.failed += enough and not m.ups
        if m.failed == NO_UPGRADES and not m.ups:
            m.failed += 1                                # once in a match
            self.log(self.name, "no unit got better in this match so far, though there is enough money. The tries to upgrade one saw: "
                     + ", ".join(f"{n} x {what}" for what, n in m.vain.most_common()))

    def _levels_went_there(self, u, high):
        """A unit is at its highest level, and not by what was bought for it: somebody behind it was clicked, and this one opened.
        So the nearest one that seemed to have more by then is back at what this one seemed to have, and gets clicked somewhere else."""
        had, u.level, u.sure = u.level, MAX_LEVEL, True
        far = lambda o: math.hypot(o.fx - u.fx, (o.fy - u.fy) * high)
        o = min((o for o in self.match.units if o.side == u.side and o.level > had and id(o) in u.ahead and not o.sure), key=far, default=None)
        if o and far(o) < BEHIND:
            o.level, o.last_cost, o.needs, o.most, o.aim = had, u.last_cost, 0, 0, (o.aim + 1) % len(AIMS)

    def _by_its_card(self, u, card, money):
        """About what a level cost that only its card tells of: there is another price on it now. 0 if there isn't. Late in a night as much
        money can come in meanwhile as it cost, and then there is no less of it. There is PLENTY by then."""
        first = system.grab(self.win) if card is not None and not card.most and u.next_cost * PLENTY <= money else None
        if first is None or not says_else(card, first):
            return 0
        time.sleep(0.1)                                  # what only comes by in front of it is somewhere else then: an enemy's green bar
        again = system.grab(self.win)
        if again is None or not says_else(card, again) or says_else(unit_card(first), again) or says_else(unit_card(again), first):
            return 0
        return min(max(u.next_cost, card.price), round(u.last_cost * NEXT_PRICE))

    def _went_up(self, u, cost, about=False):
        """Notes the new level of a unit. What its card says now, and the money that is left. about: it only knows about what that cost."""
        u.last_cost, u.level, u.needs, u.misses, u.vain, u.most = cost, u.level + 1, 0, 0, 0, 0
        self.match.spent += cost
        self.match.ups += 1
        self.stats["upgrades"] += 1
        self.log(self.name, f"upgraded a slot {u.slot} unit to level {u.level} for {'about ' * bool(about)}${u.last_cost:,}")
        img = system.grab(self.win)
        card, money = self._read_card(img), self.money.read(img) if img is not None else None
        if card is not None and card.most:               # only if it says so twice: nothing clicks that unit after that
            again = self._read_card(system.grab(self.win))
            card = card if again is None else again
        if card is not None and card.price > cost * NEXT_PRICE:              # no upgrade costs that much, so it was read wrong
            card = replace(card, price=0)
        if card is not None and (card.most or card.price) and not self._is_in_front(card, u):        # it knows better
            u.level, u.needs = MAX_LEVEL if card.most else min(u.level, MAX_LEVEL - 1), card.price
        return card, money

    def _paid(self, before, seconds, look=None):
        """The money that went away within `seconds`, or 0. New money keeps coming in and would soon hide what a unit
        cost, so this looks often. Should the game count the money down bit by bit, it waits for the end of that. It stops
        when look(picture) says that there is no use in waiting."""
        most = 0
        for _ in range(round(seconds / 0.1)):
            time.sleep(0.1)
            img = self._shot()
            money = self.money.read(img) if img is not None else None
            if img is not None and look and not most and look(img):
                break
            if money is None:
                continue
            if before - money > max(5, most):
                most = before - money
            elif most:
                break
        return most

    def _marked_spots(self):
        """Spots you marked (F6) for the map that looks like this one."""
        m = self.match
        best, pts = MAP_MATCH, []
        for entry in self.cfg.get("maps", []):
            d = same_map(entry["sig"], m.sig)
            if d < best:
                best, pts = d, [tuple(p) for p in entry["spots"]]
        return pts


def typed_in_chat(before, img, zoom=1.0):
    """Whether Roblox's chat has just got a key: in the top left corner its round blue button for sending has come up, with a white
    arrow on it. That is only there while something stands in its box. before: the picture from before the key."""
    def buttons(picture):
        h, w = picture.shape[:2]
        corner = picture[:min(h, round(CHAT[1] * zoom)), :min(w, round(CHAT[0] * zoom))].astype(np.int16)
        (b, g, r), pale = (corner[..., i] for i in range(3)), corner.min(axis=2)
        blue = (b > 150) & (b - r > 90) & (b > 1.9 * g)        # the signs on the doors of Endless are of a lighter one
        count, _, boxes, _ = cv2.connectedComponentsWithStats(blue.astype(np.uint8))
        least, most = 0.7 * SEND * zoom, 1.35 * SEND * zoom
        return [(x, y, wide, high) for x, y, wide, high, area in boxes[1:count]
                if min(wide, high) >= max(least, 0.8 * max(wide, high)) and max(wide, high) <= most and area >= 0.4 * wide * high
                and x + wide < b.shape[1] and y + high < b.shape[0]        # all of it in the corner: not the end of something longer
                and pale[y + high // 4:y + high - high // 4, x + wide // 4:x + wide - wide // 4].max() > 110]

    old = buttons(before) if before is not None and before.shape == img.shape else []
    return any(all(abs(x - a) > wide / 2 or abs(y - c) > high / 2 for a, c, _, _ in old) for x, y, wide, high in buttons(img))


def has_turned(before, after):
    """Whether these are two directions. Where there is hardly anything to be seen, the pictures as a whole have to tell."""
    angle = camera.Change(camera.small(before), camera.small(after)).angle
    return bool(angle) if angle is not None else same_map(map_signature(before), map_signature(after)) >= 2


def same_card(before, after, card):
    """Whether the same stands on a card at the side of the screen as before: its unit, level, damage and range. That looks exactly the
    same every time, but it may have been a pixel away from its place yet."""
    upgrade, _, sell, y, w, h = card.buttons
    x0, y0, x1, y1 = max(1, round(upgrade)), max(1, round(y - 3.8 * h)), round(sell + w), round(y + h)
    now = after[y0:y1, x0:x1].astype(np.int16)
    was = (before[y0 + down:y1 + down, x0 + right:x1 + right] for down, right in itertools.product((0, -1, 1), repeat=2))
    return any(img.shape == now.shape and (np.abs(now - img).max(axis=2) > 60).mean() < 0.0002 for img in was)


def _place(card):
    """Where a card is. Its Sell button can be out of the picture."""
    return card.sell or card.buttons[:4:3]


def _aims(body, x, y, w, h, stud):
    """Where to click a unit that was placed at (x, y), as in AIMS, by where its body was in the picture. stud: how many pixels one is
    there."""
    if not len(body):
        return AIMS
    (middle, down), *_ = _on_body(body, x, y, w, h, stud)
    most = ASIDE_OF * max(stud, 0) / w                     # beside its spot, and not beside its body: that can be a stud or two further
    return tuple((min(max(middle + more, -most), most), down) for more in (0, -most, most))


def _on_body(body, x, y, w, h, stud):
    """The same three on that body itself, all of them above each other. In a single row a part of it can be missing, or a gun is
    there. And the game goes by where it was placed, so it is never far beside that."""
    if not len(body):
        return ()
    stud = max(stud, 0)
    right = min(max(float(np.median(body[:, 1])) - x, -LEANS * stud), LEANS * stud) / w
    return tuple((right, (max(row, y - UPMOST * stud) - y) / h) for row in np.quantile(body[:, 0], BODY).tolist())


def _in_reach(u):
    """Whether a unit is where a click hits it and nothing else. Coming back to a side can move one to the edge."""
    x0, y0, x1, y1 = PLAY_AREA
    more = 0.03 if u.fy < BUTTON else 0
    return x0 - more <= u.fx <= x1 + more and y0 <= u.fy <= y1


def _lost(img, T):
    """The title of an end screen if it says that the night is lost, else None. It is red then, and golden after a won night.
    In a game in another language there is another text, so then the colour has to do. It is the only bright thing there: what is
    behind an end screen is dark. That can be red as well, and the larger the window, the further up the title is."""
    title = T.find(img, "you_lost")
    if title:
        return title if _red(img, title) else None
    h, w = img.shape[:2]
    place = Hit(w // 4, round(0.08 * h), w // 2, round(0.24 * h), 0.0)
    b, g, r = cv2.split(img[place.y:place.y + place.h, place.x:place.x + place.w])
    return place if ((r > BRIGHT) & (g < r // 3) & (b < r // 3)).mean() > 0.004 else None


def _red(img, hit):
    """Whether what was found there is red: "You Lost!" is, and whatever stands there after a win won't be."""
    b, g, r = cv2.split(img[hit.y:hit.y + hit.h, hit.x:hit.x + hit.w])
    return r.max() > 2 * int(np.percentile(g[r > r.max() // 2], 50))


def is_dark(img):
    """Whether there is nothing but black and a word or two."""
    return (img[::4, ::4].max(axis=2) > 16).mean() < DARK


def lit(img, hit):
    """Whether what was found there is white. The speed button is grey until the night has started."""
    return img[hit.y:hit.y + hit.h, hit.x:hit.x + hit.w].min(axis=2).max() > 200


def classify(img, T, games=()):
    """(screen, hits): error / end / choose / votes / lobby / match / loading, plus the buttons found. The screens it sees
    the most of come first, so that a look at a match is a quick one. games: the boxes that are "games" in the hits of the
    look before."""
    hits, (kind, button, number) = {}, roblox_box(img) or (None, None, None)
    if kind == "question":
        return kind, {}
    if kind == "error":
        return kind, {"button": button, "number": number}
    if kind:
        hits[kind] = button
    yes = yes_button(img) or T.find(img, "yes") or T.find(img, "play_again") and yes_place(img)
    if yes:                                              # the speed button is there, too
        hits["yes"] = yes
        lost = _lost(img, T)
        if lost:
            hits["you_lost"] = lost
        return "end", hits
    a, b = T.find(img, "speed_1x"), T.find(img, "speed_15x")
    if a or b:
        hits["speed"] = ("1x", a) if a and (not b or a.score > b.score) else ("1.5x", b)
        return "match", hits
    for name, screen in (("choose_game", "choose"), ("votes", "votes"), ("lobby_swords", "lobby")):
        found, pair = T.find(img, name), ()
        if found and screen == "choose" and not 0.85 < found.scale / min(img.shape[1] / 1280, img.shape[0] / 612) < 1.15:
            pair = two_games(img, games)                 # the title of another size is the one on the page of Endless
        if found:
            return screen, {**hits, "games": pair} if pair else {**hits, name: found}
    pair = two_games(img, games)
    if pair:
        return "choose", {**hits, "games": pair}
    return "votes" if is_votes(img) else "loading", hits
