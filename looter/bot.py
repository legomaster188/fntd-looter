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
  - after a night without lost health units go nearer to where the enemies come in, on maps it knows: that makes nights shorter
  - a spot is only clicked when the unit's range preview there turns green; a placement or an
    upgrade only counts when the money on the HUD drops
  - the top left corner comes last: Roblox's chat window is there, and a click on it opens the chat
  - every unit is upgraded until it is maxed
  - 1.5x speed on, "Play Again? YES" at the end, Roblox's pop-ups closed, Reconnect when the connection was lost
  - then the night chosen in the app (picker.py), or the clicks you picked your last one with
  - Endless pays nothing special after wave 150 and only ends by losing (Christmas Endless goes on paying): at that wave (you can change it)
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

from . import camera, config, enchant, endless, layout, lobby, maps, ring, system
from .config import night_of
from .inputs import YOURS, HandsOff, Unseen
from .picker import BARE, CLICKS, COLOUR, NIGHTS_HERE, UNREAD, Page, Picker, chosen, endless_game, is_beside, is_christmas, is_votes, name_of, read, two_games
from .plans import LESS_SEEN, MAPS
from .seen import Seen
from .vision import SAME as SAME_UNIT
from .vision import (LIST, LIST_X, LOW_MEMORY, REF_H, SAME_CARD, Hit, MoneyReader, PathHeat, PriceReader, Templates, WaveReader, aims_in_the_middle,
                     again_count, carpet, confirm_button, drawn_path, evened, enemies, has_lobby_button, has_next, health, in_hand, in_the_game, is_name,
                     is_over, is_same_count, is_there, list_open, manager, manager_place, name_in, no_more, only_boosts, owner, panel_light, phone_box,
                     roblox_box, says_else, ui_scale, unit_card, yes_button, yes_place, yes_places, yes_state)

BUTTON = 0.7                            # the round one for the speed is to the left of where spots may go, and further down than this
GRID = (14, 9)                          # so many places across x, y to look at or to click
APART, LEAST = 4.0, 0.02                # candidate spots are so many studs apart, and at least this fraction of the picture
LOW, YOU = 0.60, (0.40, 0.60)           # further down than that, the middle isn't free: you stand there, over the hotbar
GAP, SMALLER = (0.055, 0.088), (25, 45) # fractions of the width and the height kept between units, less for those further from the
#                                         camera than so many studs: they look smaller, but none may hide behind another one
# For the same money another unit does two to three times as much as an upgrade, so the units come first.
NEARLY_S, INCOME_S = 30.0, 15.0         # no upgrades while there will be enough for one this soon, going by what came in within so long
THROUGH_S = 30.0                        # and not that long while the base has lost health within the last so many seconds. For the same money a
LEVEL, DEARER = 0.25, 0.45              # level does so much of what another unit of that price does, and a dearer one (price / price) ** so much less
AS_GOOD = 0.8                           # when it is more than that of what that one does, it doesn't save for it at all: the level helps right now
FEW = 6                                 # and with fewer units than that, none unless there is enough for all that are missing
CHEAP = 0.34                            # but with as many, a level that costs up to so much of what it saves for comes first, if that keeps the unit
#                                         waiting for no longer than NEARLY_S: until then it has done as much as the unit would have
LONGEST_S = 30.0                        # the first unit goes down after so long at the latest, even if nobody has come out
CLEAR = 400                             # so much has moved around the best spot: that is where they walk, on the maps of Christmas. On
#                                         the others there are lamps and screens that flicker
# On the Christmas maps the path is often out of sight, but it is drawn on the floor.
LANDED_S = 1.0                          # after a match has begun it takes at least so long until the camera stands still: you fall from
#                                         above, and see no path until then
ASKS_S = 5.0                            # and so long until Christmas Endless has asked whether you are naughty or nice. When that has been
VOTE_S, VOTES, AGAIN_VOTES_S = 2.5, 3, 3.0        # there for so long it votes. Until then the game may still put you somewhere else. A click
#                                         can get lost, so it does that as often, and so long after each other, as long as the question is there.
CARDS = (0.15, 1.32), (2.51, 1.32)      # The middles of the cards for naughty and nice, from the corner of the word NAUGHTY above them, in its widths
SEEKS, SEEKS_S = "looks round to find out where on the map it is", 8.0      # and when the enemies walk after so long, it takes the likeliest place
NOTHING_S, TURNS = 4.0, camera.SIDES    # how long without anybody before it turns the camera, and how often: once round
VIEW = 51.0                             # degrees from the middle of the picture to its edge
# On Endless it knows the map, and those of some nights.
TO = 0.74                               # there it wants the best places in the picture, if most of them are beside it.
#                                         Not in the middle, where the money is in front of it
EVERY, OFTEN, MISSES = 6, 3, 0.05       # on a phone it takes the best of all directions, every so many degrees, and turns so often at most.
#                                         A swipe can go so much too far or not far enough, as a part of it: that has to be good as well
FAIR = 2                                # and for that way of the enemies that has the fewest good places in sight each of them counts so often more
ROUND, GAIN = 66, (1.3, 3)              # without a map, when no place reaches the path, it looks so far to both sides for a direction that
#                                         shows more of it beside the buttons, and turns if that is so many times as much, and so many pieces more
WALKED = 20                             # so much has moved on a carpet when enemies walk there whose bars are behind the bar at the top
ONWARD = 90                             # and once it knows that, but has turned the camera to where no path is, it turns on by so many degrees
MAP_S, MAP_AGAIN_S = 10.0, 2.0          # so long it waits for the map to be in sight again, and between tries to find it
MAP_CHECK_S, SIGHTS = 32.0, 4           # and so often it checks whether the camera stands as it did before, at least, with so many pictures
NEARER, TOO_NEAR = 0.75, 25.0           # as long as nothing can be placed it tries places that are so much nearer, in studs at least
OTHERS = 4                              # so often it looks for the map of the night that the votes have named, before it tries the others, too
MAP_SOON_S, MAP_TRIES = 0.4, 8          # after a night has begun it looks so soon which map that is, and so often if it is none it
#                                         knows, each time so much later
AWAITED_S = 12.0                        # when the votes have named a night whose map it knows, that has to be there: maybe it only loads slowly. So it
#                                         doesn't look somewhere else before so long after the match has begun, and doesn't stop looking for it
FINE = 0.55                             # if it fits less than that, how far down the camera looks may have been read wrong
DOUBTS = 2                              # and if it has turned the camera by such a view and can't see the map there so often, it turns back
BESIDE_IT = 3, 2                        # on a phone it turns the camera after so many looks if it can't see the map that the votes have told,
#                                         and on after so many more
FIRST_ONES = 2                          # so many units of a night stand where they reach most, before any goes nearer to the entrance
NEW, LONGEST = (0, 0, 1), 10 ** 4       # what it knows about a night it hasn't played yet, see Bot.nears
BEST, POOR = 0.9, 2                     # some places that are worth so much have to be in sight, and those worth less than so many
#                                         fifths of the best one are poor,
TAKE_UP, MOSTLY = 60, 0.9               # places that the units of a night take up. When you want them at the entrance or the exit, the best of those in
#                                         sight have to be worth so much of the best of all,
HIDES = 1.5                             # on a map that it knows one where a unit hides another is as good as a clear one that is worth so many fifths less,
LEAVES, BURIES = 0.5, 1.9               # when no click opens a unit with more than that chance, for all that stand in front of it, it can't get its levels.
#                                         Such a place is a poor one, and that counts for so much as if one only hides some of another one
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
BEFORE_S = 1.0                          # on a phone: a picture that is so much older than your touch shows the camera where it stood
DRAGGED = (0, 40, -80, 120, -160, 200, -240, 280, -320, 160)        # the same after your finger, on a phone: that can turn it anywhere. 60 degrees are a centimetre
ROUNDS = 2                              # so often it looks all round for enemies if it can't tell where anything is
WRONG_BY = 15                           # a turn is wrong by so manyth of it at most
LITTLE = 10.0                           # so many degrees make no difference on a map that it knows. On the others so many things on the floor
SAME_FLOOR = 60                         # have to say where that is now, if the camera was tilted as well
NEARLY = 0.03                           # so much of the picture a unit may be beside where it seems to be before it has turned there
STEPS, WALKS = 1.5, 1.1                 # it can be so many studs beside where you stand. Up to twice as many are only steps that you have walked if it
#                                         fits so much better from there
ASTRAY = (0, 24, -48, 72, -96, 48)      # and when it can't tell how far it is off, it looks around for the way back. In the end
#                                         it is where it was
SAVE_S, HOPE_S = 120.0, 10.0            # it saves up to so long for the first unit on another side: upgrades elsewhere don't help
#                                         there. After the second time it can tell whether that will be enough
HIT_BY, BELONGS = 1 / 3, 16.0           # unless so many of its units hit those enemies elsewhere on their way. Pieces of the path that are so
#                                         close to each other, in studs, belong to one way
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
FAR, FEW_SPOTS = 90.0, 4                # studs: only 1 in 45 units has ever found a place that far away. On a phone every try takes a moment, so
#                                         for its first unit it tries only so many in a row there
AT_DOOR, GOES_ON = 4, 6                 # pieces: the drawn path begins that close to where the enemies come out, and up to twice so
#                                         many of it count beyond the places where some have been
BARRED_S, OUT_S = 2.0, 12.0             # on a phone the base's bar hides some of it, and the enemies there. So it waits no longer than that
#                                         for somebody on a path that it sees on the floor. After so long they have come out from there
SPOTS = 10                              # so many spots it tries with a unit, before it does something else,
SPOTS_S, PATIENT = 1.0, 5               # and goes on so much later, as long as there are good ones it hasn't tried. When that was in
#                                         vain more often than this, it waits twice as long each time
LATE_PREVIEW_S = 0.18                   # a slow computer shows the unit in hand so much later
SEND = 27                               # pixels across the round blue button of the chat that sends what was typed. That is for a screen at 100%, as
#                                         layout.chat is: where Windows is set to more, Roblox makes them that much larger
SLOT_COOL_S = 6.0                       # a slot that placed nothing is left alone this long, then twice as long each time
SLOT_COOL_MAX_S = 300.0
COVERED_S = 20.0                        # on a phone something can lie on the card of a unit, and be gone at any moment. So often it looks again
MORE_MONEY = 1.15                       # a slot whose price isn't known is also tried again with this much more money
BLIND_TRIES = 3                         # clicks on spots whose preview tint could not be read
SILENT = 3                              # by touch: after so many in a row that showed nothing there, Roblox's chat is open and it can't see that
HURRY_S = 2.0                           # how often it looks at the other windows during a step that takes long
FULL = 2                                # times in a row nothing comes of a click on a green spot, before the unit counts as being at
#                                         its limit. Most of the time the game says so right away
KNOWN, TRUSTED = 2, 5                   # so many matches in a row the game has to say the same limit before it goes by that without a vain try,
#                                         and after so many more it tries again
LOST = 3                                # by touch: a swipe can get lost. So many in a row, and the camera can't be turned
LOADS_S = 40.0                          # by touch: a turn while the game hangs doesn't count so soon after a match has begun
HANGS = 4                               # by touch: before any of the others is down, one that only makes others stronger waits until each of
#                                         those was tried in vain so often. A phone can hang for half a minute when a match begins
NO_PLACE = 3                            # so often in a row nothing found a place at all, before it looks somewhere else
BLIND_S = 20.0                          # money that can't be read for this long is a problem
UNSEEN_S = 20.0                         # and so is a window without a picture
DARK_S = 60.0                           # after so long without one a phone reports it
AWAY_S = 20.0                           # on a phone nobody looks while it is stopped. After so long it can be another match,
SHORT_S = 11.0                          # in which every wave has taken at least so long.
ABOUT_S, LONGER = 16.0, 1.2             # In the same one they take about so long at 1.5x, or a bit longer than the longest one so far
THINGS = 40                             # so many of the last things it did and saw are in a report
KEPT_S = 3.0                            # one that others lie over is only asked for a picture now and then, so its last one is good for so long
UNDER_S, HIDDEN_S = 4.0, 1.0            # and after that long without a new one it comes to the front, or already after that long when its
WAVE_S = 8.0                            # night may be over by now. No wave is shorter than this. Or when it has just begun, and nothing stands
EARLY_S = 60.0                          # there yet: every second counts then
RARELY_S = 60.0                         # for a window with nothing to do in it these waits get longer and longer, up to this
STILL_S = 300.0                         # and so is a wave that takes this long: none does. Nor a match in which nothing moves for so long
CASH_S = 15.0                           # so often it takes down the money, for a report
LOST_S = 20.0                           # and this much time in which nothing could be done is worth a word in the log
ASIDE_S, ASIDE, ASIDES = 3.0, 15.0, 6   # but after this long the camera turns by so many degrees, up to so often
ASIDE_AGAIN_S = 1.0                     # and that long after a turn that didn't help
MAX_LEVEL = 4                           # every unit in the game has three upgrades
PUSHES = 3                              # clicks in vain in a row on the green button of a card after E bought nothing
NO_UNIT, RED, FULL_UP = 3, "most of it was red", "the game says there can't be more"           # so often no unit gets into the game by touch, for
#                                         other reasons than these two, until the log and the bar say so
NO_UPGRADES = 6                         # tries in vain, with enough money and before the first upgrade, until the log says what they saw
MOST_PNG = 20_000                       # bytes of the picture of a button in a report
MONEY = 0.15, 0.29, 0.43, 0.57          # between which heights and widths of the window the money stands, for a report. The chat doesn't get that far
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
YES_AGAIN_S = {"waiting": 1.5, "dim": 6.0, "pressed": 30.0, "counted": 60.0}     # between clicks on Play Again, by how that looks
HDR, SAME_LIGHT = 1.4, 1.15             # from so many times the usual light on, a picture is from a screen in HDR mode. It is as much as before if it isn't
#                                         further off than that
BRIGHTER, DARKER = 2, 4                 # so many looks in a row have to say that it has got brighter, and that it has got darker
LIGHT_EVERY = 4                         # once it is brighter than usual, it looks for that only so often: these looks take twice as long
DOT_LOOKS = 3                           # at so many in a row the dot of a controller is there, before it says so
SPEED_COOL_S = 5.0                      # after a click on the speed button that did nothing, then twice as long each time
SPEED_TRIES, SPEED_AGAIN = 6, 2         # so many of them, before it leaves it alone for this match, and in the next one
NO_SPEED = "1.5x speed isn't unlocked on this account: that takes a won night and joining the game's group on Roblox"
TWICE_S, TWICE_PAUSE_S = 0.6, 2.5       # a click of yours so soon after the one before it, at the same place, was a double click. Before
#                                         it does the second one, it waits so long for the first to show, and then that is left out
ENGLISH = ("it doesn't know the words on this page. If Roblox isn't in English, set its language to English (Roblox settings, "
           "Language) and join the game again" + ("" if layout.now.touch else
                                                  ". If you gave Roblox another font (Bloxstrap can do that), take that out, too"))
NO_NIGHT = "the clicks you picked your last night with don't pick one here"
OPEN_COOL_S, OPENS_SOON = 30.0, 2       # between tries to open a minimized window, but not so often at the end of a night
SURE = 3                                # looks in a row that must show the same wave
NO_WAVE_S = 15.0                        # a match whose wave can't be read starts after this long
SIGNS_S = 4.0                           # but after this long if its money and cards are there and only the counter is hidden, or
#                                         if a slow computer sees another wave at every look
THEIRS_S, COUNTED_S = 5.0, 12.0         # an account that can't see the wave goes by another one in its match: from so long after it has begun, because
#                                         Roblox's log tells a little late which server that is, and by what that one has read since then
NO_COUNTER_S = 45.0                     # and when none of them sees it, it says so after this long
GONE_FOR_S = 30.0                       # how long something has been the same only counts anew after it hasn't seen it for so long
BRIGHT, DIMMED = 100, 80                # red of the title on an end screen, also while it fades in. What is behind it has less than that
TITLE, TITLE_BY_TOUCH = (0.08, 0.32), (0.13, 0.34)      # between these heights it is. On a phone the game's line UPDATING IN ... is right above
#                                         that, down to 0.093, and red as well: with that every won night counted as lost
DARKENS_S = 20.0                        # an end screen is there for ten seconds and then goes dark, YES first
DARK = 0.1                              # of the picture is brighter than black at least, in a match and on an end screen. On the page that
#                                         only says "Teleporting." it is 0.03, and in a match it was 0.36 and more
BARE_S = 2.0                            # a match without waves, money and cards for this long is over
LOOKS, PICTURES = 3, 30                 # at the cards of the units, a second apart, before a slot counts as empty, and before it stops
#                                         waiting for the pictures on them
BOOST, TWICE = (12.0, 15.0), 0.9        # studs: a unit that only makes others stronger does so with all that are this close, and with none
#                                         further away than that. To those that have one like it already it is worth so much less
BOOSTS = {1500: (18.0, 25.0), 2000: (18.0, 20.0), 15000: (16.0, 22.0)}     # those for other prices reach further, the more so the more levels they have
FARTHER, STRONGER = (1500, 15000), 0.2  # these let them reach further, the others let them hit harder. Both can count for the same unit, and
#                                         each makes it so much better
FRIENDS, PAYS = 3, 10                   # what it adds is a few percent of what they do. For the same money another unit or level does more
#                                         until there are so many of them, and there has been so many times as much money as it costs
AHEAD_S = 60.0                          # an account that has nothing to place but boosters waits so long for the first units of your
#                                         other accounts in its match
IN_MATCH = "match", "loading", "hidden"                    # what the window of one of those shows while its match goes on: also one
#                                                            look that it can't make out, or the window minimized for a moment
DEAR = 3                                # and its next level counts as so many times as dear
PLENTY = 3                              # with so many times as much money as a level costs, it is the time that is short, not the money
IDLE_S = 20.0                           # but it comes when there has been money for it for so long without anything being bought
NIGHTS_TITLE = 0.86                     # CHOOSE GAME over the nights is so large at least, compared with the boxes of the games below it
BOOSTERS_COST = 1000, 1500, 2000, 15000                    # what those there are in the game cost,
LIKELY = 1000                           # and what one costs whose price can't be read
ASKS = 3                                # so often it reads on an open card what a slot's units do. In a small window the letters are too
#                                         small for that, and reading them takes a moment that every upgrade would wait for
KEEP_AWAKE_S = 600.0                    # Roblox closes a window that got no input for 20 minutes
BY_TOUCH_S = 120.0                      # and a Samsung can lock a game that nobody touches, after 3 minutes unless you change that
BUTTON_WIDE, UNDER = 2.85, (-0.7, 5.4)  # studs: a button on a card above a unit, and how far to the right of the middle one and below it
#                                         the unit's spot is. So a card tells how large it is there, and whose it is
CARD_STUD = 0.89                        # the size of a stud that a card tells this way, compared with one on the floor under it
FAR_BACK = 12.0, 20.0                   # studs: so far behind you the camera is at least and at most
OPENS = 4.0, (-2.0, 7.5)                # studs: a click opens a unit up to so far beside it, and so far above its feet
AROUND, FADES, TALL_ONE = 1.85, 0.25, 6.5                  # because the game takes the first one whose box the line of sight goes through.
#                                         Those are so many studs high, oblong, and turn with the units. So half of the lines that pass one's
#                                         middle this close meet it, and more than 9 of 10 that are 0.6 closer
FRONT = 2.1                             # but one that is in front of another counts as a little wider, to be on the safe side
SPARE, AS_TALL = 0.35, (1, 1.07, 0.93)  # how high the camera is it knows to 5%, and by so much they seem to be taller or lower than that. So a click
#                                         keeps so far below the head of one, and above those in front of it. After one that was no good it
#                                         takes all of them for so many times as tall
DOTS = [part.ravel() for part in np.meshgrid(np.arange(-1.8, 1.9, 0.45), np.linspace(0.5, TALL_ONE - SPARE, 6))]       # beside its middle, above its feet
CLOSER, WIDER = 0.4, 0.8                # after a click that opened nobody it takes them for so much smaller, and for larger after one that has
#                                         opened another one
BLAMED = 0.1, 0.001                     # a click got the levels for another unit if it was more likely than that to open it. By touch no card tells whose
#                                         it is, and it only taps where that seems unlikely, so there it takes the second one
BACKS = 13.5, 16.0, 18.5                # by touch nothing tells how far away the camera is on a map it doesn't know, so there it may be any of these
BEHIND, MOVED = 0.08, 0.02              # so near in the picture one can stand whose click opened another one before the camera turned. And it
#                                         has turned when one stands so far away from where it was
GONE = 0.8                              # when so much of its price has gone away, a unit is paid. More money may have come in meanwhile
RISES, ALIKE = 1.03, 0.88               # each level of a unit costs at least so many times what the one before did, as far as the money shows it, and
#                                         the same level of another one from its slot at least so much of that
SETTLES_S = 0.2                         # so long after a touch everything on a phone shows what came of it
CARD_S = 0.5                            # how long a clicked unit's card may take to open
STAYS_S = 1.0                           # one that no money has gone for has to stay there for so much longer: somebody who walks by doesn't
ANSWERS_S = 2.0                         # on a phone: and so much longer a unit may take to stand there and cost money when Confirm is gone
QUICK_S = 0.1                           # and how long it waits for one where it doesn't know of a unit
SOLD_S = 1.0                            # how long the card of a sold unit may take to close
VANISH_S = 0.4                          # it closes at once, also when the game then refuses. A sold unit is gone so much later
SLIDES = 8                              # so many pictures more for a card that is still on its way to the side of the screen
STILL_SELLS_S = 30.0                    # so often it says how far it has got with that
SELL_TRIES = 3                          # on one unit of its own that won't sell
SEEMS_SOLD = 2                          # so often one may seem to be sold at the same place, if nobody knows whose they are
SEARCH_S, SEARCH_MAX_S = 60.0, 480.0    # until it looks for units that weren't sold again, then twice as long each time
OUT_OF_SIGHT = 0.04, 0.13               # a unit that is so much beside or below what hides cards can have its own behind that,
BRINGS, RUSH_S = 0.35, 1.5              # and is sold when so much of what it has cost comes back at once (the game gives half of it), and more than
#                                         comes in anyway in so many seconds
STUCK_S = 180.0
LATER_S = 300.0                         # before it tries again what didn't work: picking the chosen night, reconnecting, closing a pop-up
RECONNECTS = 3                          # times it presses Reconnect in a row, before it only does so every LATER_S
RECONNECT_S = 20.0                      # between them
FADES_S = 2.0                           # so long the message can be on its way in or, after that click, out: without its button
CLOSES = 4                              # clicks on the X of a pop-up in a row
LISTED = 3                              # looks without Roblox's list of players until it is surely closed. It takes two with it to close it
SHUTS, SHUT_S = 2, 3.0                  # clicks on the X of that list and the seconds between them, before it only tries again every LATER_S,
REOPENS_S = 30.0                        # or once it is open again, so long after it was closed: in the next match
ASKED_S = 60.0                          # a question of Roblox's that nobody answers for so long is a problem
LEFT = "votes", "match", "lobby", "enchant", "end", "error"        # on these, the page for picking a night is gone
RECALLS_S = 600.0                       # Android may close the app at any time: so long after the votes it still goes by those
GOES = 3                                # times it goes to an elevator by itself before there has to be a match again
ELSEWHERE_S = 3.0                       # when it was somewhere else for so long, it comes into the lobby anew. That is where everybody does
FRONT_S = 60.0                          # and so is a window that can't be brought to the front for so long
SHUT = 523, 524                         # error numbers: Roblox doesn't let the account onto that server, most often after Reconnect,
ELSEWHERE, OUT = (264, 273), (267, 268)  # you opened it on another device, the game threw it out,
MOVING = range(769, 774)                # it couldn't get from one of the game's servers to the next one,
OLD = 280                               # and Roblox has an update: new servers of the game take only that
MAP_MATCH = 22.0                        # mean grey difference under which two maps count as the same


def _grid(di, dj):
    """Evenly spread places in the play area, as fractions; di and dj shift them within their cells."""
    x0, y0, x1, y1 = layout.now.play
    return _free([(x0 + (x1 - x0) * (i + di) / GRID[0], y0 + (y1 - y0) * (j + dj) / GRID[1])
                  for i in range(GRID[0]) for j in range(GRID[1])])


def _reaches(booster, there, at):
    """How surely a unit of that slot at that place makes those at these places stronger, from 0 to 1. All of it on the floor."""
    near, far = BOOSTS.get(booster.price, BOOST)
    return np.clip((far - np.hypot(*(np.asarray(there, float) - at).T)) / (far - near), 0, 1)


def _free(places):
    """Those that you don't stand in front of, and no button."""
    return [(x, y) for x, y in places if (y < LOW or not YOU[0] < x < YOU[1]) and not layout.inside(x, y, layout.now.hud)]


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
    covered: bool = False      # whether something was in the way of the last one
    tried: tuple = ()          # what the last clicks on it did, for a report
    aim: int = 0               # and which of these is next
    misses: int = 0            # times in a row no card opened
    vain: int = 0              # so much money there was when E did nothing on a card with the name of another player
    most: int = 0              # tries since a card there said MAX, without finding one that doesn't
    ahead: frozenset = frozenset()                      # and which ones had more levels than this one when it first did (their id)
    hit: tuple = None          # so far from its spot was the last click that bought it a level,
    hit_at: tuple = None       # and there it stood in the picture then
    paid: tuple = ()           # what the levels bought by clicks for it have cost. Some of them may have gone to another one
    theirs: bool = False                                # a tap for it has opened one of another player. That stands somewhere in front of it
    sure: bool = False         # nothing else can be opened there
    unsure: int = 0            # no money has gone for it, so it may have been somebody who walked by. After so many clicks that open nothing
    #                            it is forgotten, unless its card opens before
    again_at: float = 0.0
    costs: dict = field(default_factory=dict, compare=False, repr=False)       # what the levels cost, see Match.costs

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
        right, (x0, y0, x1, y1) = -right if way == 1 else right, layout.now.play
        y = min(max(self.fy + down, min(self.fy, y0)), max(self.fy, y1))
        x = min(max(self.fx + right, min(self.fx, x0) if y < BUTTON else x0), max(self.fx, x1))
        return x - self.fx, y - self.fy

    @property
    def next_cost(self):
        """What its next level most likely costs at least."""
        return max(self.needs, self.costs.get((self.slot, self.level), (False, 0))[1] or int(self.last_cost * 1.4))


@dataclass
class Slot:
    key: str
    price: int = 0             # read off its card, or learned from the money drop when it was placed
    booster: bool = None       # whether it hits nobody, and only makes those around it stronger. None while that isn't known
    says: bool = None          # the same, as an open card of one of its units says it,
    kept: bool = False         # and whether its picture is known by now
    shows: bool = False        # whether the unit itself was ever seen in your hand, and not only the green all around it
    asked: int = 0             # how often such a card was read for that
    empty: int = 0             # how many times in a row its card wasn't there, but others were
    floor: int = 0             # money it was too little at
    tried_at: float = -100.0
    refused: int = 0           # times in a row it wasn't placed although it wasn't red there
    had: int = None            # the money there was when nothing came of Confirm the last time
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
    finger: bool = False       # and that is because your finger has moved the camera, on a phone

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

    def track(self):
        """All of the drawn path that is closest to where they have walked. Not the others: there can be tracks that nobody ever takes."""
        gap = lambda p, q: max(abs(p[0] - q[0]), abs(p[1] - q[1]))
        path, rest = set(), set(self.drawn)
        more = {min(rest, key=lambda q: min(gap(p, q) for p in self.trail))} if rest and self.trail else rest
        while more:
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
    instead: object = None     # the view that is right after all, when it was wrong about how the camera stands from the beginning,
    anew_at: float = 0.0       # when it looks for one like that again,
    anew_s: float = MAP_AGAIN_S                            # and how long after that once more,
    began: float = 0.0         # how far the camera had turned when it found the map, how often in a row that wasn't where it should be after
    doubts: int = 0            # it had turned by a view that hardly fits,
    wary: bool = False         # and whether it goes on looking for one that fits better
    seen_at: float = 0.0       # when it was sure about it last,
    map_in: int = 0            # the look it looked for that in,
    used: bool = False         # on a PC: you have used the mouse while its window was in front, since it last knew that
    fingered: bool = False     # on a phone: your finger was on the game since it last knew that, so the camera may be tilted now,
    around: int = 0            # how often it has turned since then to find out where that is,
    home: object = None        # and how it stood before, while it looks somewhere else.
    heads: tuple = None        # by touch and on Christmas Endless: where it should look after its own turns since then, and up to so many
    #                            degrees beside that.
    before: object = None      # What could be seen before that, in a small picture,
    walked: object = None      # what it has seen since then of the map of Christmas Endless: you may have walked on as well
    nearly: list = field(default_factory=list)             # and since then: a view that wasn't sure, what it saw there, and how far it had turned
    still: bool = False        # whether the camera stood still there,
    missed: int = 0            # how often in a row it didn't find it,
    within: float = 999.0      # and how far away from there units can be placed
    ring: object = None        # what it has seen so far of the map of Christmas Endless, until it knows where on it you are,
    vote_at: float = 0.0       # and when the game last asked what only that one asks,
    vote_from: float = 0.0     # from when on it answers that,
    votes: int = 0             # and how often it has done so
    at: int = 0                # the side it looks at. They are counted from where it looked when the first unit was placed
    sides: dict = field(default_factory=lambda: {0: Side(walked=True)})
    stuck: bool = False        # the camera can't be turned here,
    unmoved: int = 0           # and so many turns in a row have come to nothing
    health: float = None       # what the base has left, 0 to 1
    glance: float = None       # the same at the last look: only when two agree, it counts
    losses: float = 0          # how often it has lost some since it last looked round
    hurt: list = field(default_factory=list)               # when that was, in seconds, and what was left
    round: list = None         # the sides it still has to look at
    all_round: bool = False    # those are all the others, and not only the ones it knows from the match before
    rounds: int = 0            # how often that was in vain
    look_at: float = 0.0       # when it may do so again
    known: list = field(default_factory=list)              # directions in which enemies walked in the match before, in degrees
    chat: tuple = (0.0, 0.0)   # up to here from the top left it is known to be covered by the chat, as fractions,
    silent: list = field(default_factory=list)             # and by touch these spots there, one after the other, have shown nothing
    yes: str = None            # what its end screen showed last, see vision.yes_state,
    asked: int = 0             # how often it has clicked YES there,
    late: float = 0.0          # for how many seconds that had been there at the first click,
    held: str = ""             # and what kept it from doing so
    gap: float = 0.0           # the longest time between two looks in which it saw something, in seconds
    waited: Counter = field(default_factory=Counter)       # for how many seconds nothing could be done here, and why
    unplaced: Counter = field(default_factory=Counter)     # and how often a unit wasn't placed on a phone, and why,
    tried: object = None       # with the last picture of that
    fits: set = field(default_factory=set)                 # the slots of which a card was where it has to be for the unit it clicked,
    backs: list = field(default_factory=list)              # so many studs behind you the camera was, by how large those cards were,
    fronts: int = 0            # and how often the card of another one of its units opened instead,
    recounts: int = 0          # or told that it is at another level
    vain: Counter = field(default_factory=Counter)         # what it saw when it tried to upgrade a unit and nothing came of it
    pushed: int = 0            # how often a click on the button of a card bought nothing either,
    ups: int = 0               # how many upgrades it has bought, and how often there was enough for one, but it got none
    failed: int = 0
    odd: Counter = field(default_factory=Counter)          # how many digits the prices had that can't be right, and the green button
    odd_button: object = None  # of the last such card
    row: object = None         # the buttons of the last card that did nothing, as they were in the window
    costs: dict = field(default_factory=dict)              # what a level costs, by its slot and the level before: (its card says so, that),
    on_cards: dict = field(default_factory=dict)           # and what the cards of its units have said there in this match: {id of the unit: that}
    spent: int = 0             # what it has paid,
    bought: tuple = None       # when it saw that change last, and to what, or when there was too little for a booster,
    idle: float = 0.0          # and how many seconds ago that was
    got: deque = field(default_factory=deque)              # and that with the money there was, at the last looks: (when, how much)
    purse: tuple = None        # when it began to save for the first unit on another side, and the money it had then
    money: int = None          # what there was at the last look, and now and then: (how many seconds after the start, how much)
    cash: deque = field(default_factory=lambda: deque(maxlen=40))
    units: list = field(default_factory=list)
    asks: int = 0              # how often it has opened a card only to read what that one does
    slots: dict = field(default_factory=dict)
    cards: set = field(default_factory=set)              # the slots with a unit in them; empty while that isn't known
    cards_at: float = 0.0      # when it may look at them again,
    looks: int = 0             # and how often it has seen some
    turn: str = "place"
    wave: int = None           # None until it could be read
    wave_at: float = 0.0       # when that one began,
    longest: float = 0.0       # and how long the longest one has taken so far
    total: int = None          # waves this night has; None on Endless
    joined: bool = False       # it was going on already, so units of yours can stand here that it doesn't know
    rests: int = 3             # on a phone: Roblox's thumbstick may still be in its corner, where Confirm comes up. So often it moves that away
    to_sell: list = None       # where to click to end an Endless run, once it is time
    sold: int = 0              # units, in this run
    searches: int = 0          # how often it has looked for all of them,
    had: int = 0               # how many were sold before the last time,
    sell_at: float = 0.0       # and when it does so again,
    pause: float = 0.0         # that long after the last time
    others: list = field(default_factory=list)             # where the cards are that belong to somebody else, or do nothing
    fixed: tuple = None        # where something on this side only looks like a card, for unit_card. None: it hasn't looked for that yet
    theirs: int = 0            # so many cards belonged to other players,
    deaf: int = 0              # and so many units of its own didn't sell
    blindly: int = 0           # so often it pressed X where a card would be out of sight,
    brought: int = 0           # and so often enough money came in for that
    earns: float = 0.0         # what came in every second before it began to sell
    button: bool = False       # a click on Sell has sold a unit that X didn't, so that comes first for the next ones
    told: int = None           # how many were sold when it last said so
    said_at: float = None      # when it last said how far it has got, after how many seconds it says so again,
    say_s: float = STILL_SELLS_S
    saw: str = "nothing yet"   # and what came of the last click
    doubted: set = field(default_factory=set)              # what stood on cards of others that it has tried to sell all the same, and where
    sales: Counter = field(default_factory=Counter)        # how often another card opened at a place where it had just sold one
    blind: float = None        # since when its money can't be read
    aside: float = 0.0         # how far it has turned because of that,
    aside_at: float = 0.0      # and when it may do so again
    freed: int = 0             # how often it has turned to get at a unit that was behind the game's buttons
    dear: int = 0              # what the cheapest unit costs, as long as none is down in the first wave

    def no_unit(self):
        """Whether it has tried a few times on a phone, and no unit is down. Red only says something about those places, so that takes more of them."""

        def often(*but):
            return sum(n for (_, why), n in self.unplaced.items() if why not in but)
        return not (self.units or self.joined) and (often(RED, FULL_UP) >= NO_UNIT or often(FULL_UP) >= 2 * NO_UNIT)

    def why_none(self):
        return "; ".join(f"slot {slot} wasn't placed {n} times: {why}" for (slot, why), n in self.unplaced.most_common(2))

    @property
    def endless(self):
        return self.wave is not None and self.total is None

    @property
    def side(self):
        return self.sides[self.at]

    def read_eye(self):
        """How the camera stands, or None as long as nothing has told how far down it looks."""
        return self.eye if self.eye is not Match.eye else None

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
        self.raw = None                                                # its last picture as it came
        self.light, self.lights = 1.0, deque(maxlen=DARKER)            # how many times as strong as usual all light in its pictures is, and
        #                                            what the last ones said that it is by now
        self.money, self.waves, self.prices = MoneyReader(), WaveReader(), PriceReader(config.FILE.parent / "boosters")
        self.tints, self.cards = layout.now.touch, False           # a green preview, or a unit's card, was seen here before: so they
        #                                            can be. By touch nothing is placed without one
        self.aside = False                         # and the cards are at the side of the screen, where they may slide in
        self.rests = None                          # where such a one has come to a stop. On a phone that is always the same place
        self.shown = None                          # the slot and the level of the unit whose card was open last
        self.at_once = False                       # all of a unit's price was gone on the first picture that showed less money
        self.misread = False                       # one of them said MAX, and there was another level all the same
        self.told = {}                             # what the open cards said that a slot's units do: (its picture, that, how often read)
        self.limits = {}                           # how many units of a slot, at that price, the game has let it place,
        self.level_costs = {}                      # and what their levels cost: {the level before: that}
        self.known = {}                            # and for the same night and loadout: [that number, how many matches in a row the game
        #                                            itself has said so, and how many have gone by it since]
        self.forgot = False                        # it has dropped what it knew of a match that still goes on: the next one is that one
        self.cut_short = False                     # the last step didn't get to its end
        self.screen, self.since, self.frame, self.hits = "none", time.monotonic(), None, {}
        self.lately = deque(maxlen=6)              # on a phone: when the last pictures were taken, of which side, and those pictures
        self.match = self.last = None              # the match being played, and the one before
        self.counter, self.same = None, 0          # what the wave counter said, and for how many looks
        self.took = deque(maxlen=40)               # how many seconds the last looks took
        self.grabs = deque(maxlen=40)              # and on a computer the last pictures alone
        self.dark = None                           # since when the window has given no new picture
        self.got, self.got_at = None, time.monotonic()       # the last one, until something is done there, and when that was
        self.old = self.decided = False            # whether there was no new one at the last look, and whether it knows what the last one is for:
        self.plan = None                           # the step that it leads to
        self.uncounted = True                      # this match isn't in the stats yet
        self.left = False                          # you have left the game yourself while it was stopped here
        self.odd_font = False                      # this Roblox has another font, and it hasn't read anything there yet
        self.dot_seen, self.controller = 0, False  # at how many of the last looks the game aimed with a controller, and whether it does
        self.christmas = False                     # the night that was voted for is one of the event
        self.nowhere = None                        # on a phone: the night whose map it has looked for all round, in vain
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
        self.moved_at = self.looked_at                 # and when that last was something else than at the look before
        self.fresh = False                         # nothing was done here since the last look
        self.next_at = 0.0
        self.hurry = lambda: False                 # whether there is an end screen in another window that can't wait,
        self.others_at = 0.0                       # and when a step last asked for that
        self.others = lambda: ()                   # those of your other accounts
        self.server = ""                           # which of the game's servers this window is on, if Roblox's log says so
        self.counted, self.counted_at = None, -math.inf      # the wave as it has last read it in its own window, and when
        self.theirs_at = -math.inf                     # and when it last went by the one that another account has read
        self.said = set()
        self.touched = time.monotonic()            # the last time this window got any input
        self.came_at = -100.0                      # and when it last came to the front only so that it could be seen, and how often in
        self.peeks = 0                             # a row there was nothing to do then
        self.trail = deque(maxlen=THINGS)          # what it did and what it saw last, and when
        self.speed_at = self.vote_at = self.open_at = 0.0
        self.opened = 0                            # how often it has opened a minimized window at the end of a night
        self.yes_at, self.asks = -100.0, 0         # the last click on YES, and how many there were on this end screen
        self.count = None                          # how many had chosen Play Again there before the first one, see vision.again_count
        self.reconnects, self.reconnect_at = RECONNECTS, -LATER_S
        self.pressed = None                        # the number of the message on which it pressed Reconnect last
        self.closes, self.close_at = 0, 0.0        # clicks on the X of the pop-up that is there, and when the next one may come
        self.listed, self.shuts, self.shut_at = 0, 0, 0.0        # the same for Roblox's list of players, and in how many looks it has just been open
        self.managed, self.manages, self.manage_at = None, 0, 0.0         # and for the Unit Manager: where its SELL ALL is, None while it is closed
        self.picker = self.asked = None            # the one that is picking a night, and which it has voted for
        self.plays = None                          # (game, night) that gets played, by the page with the votes,
        self.level = None                          # and how hard it is
        self.voted = None                          # both, for the settings of a phone
        self.nears = {}                            # (map, how hard): how near to the entrance units go there, how many nights in a row have
        #                                            gone well like that, and after how many they go nearer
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
        self.way, self.goes = None, GOES           # the one that goes from the lobby to an elevator, and how often it may still begin that
        self.gone_at = None                        # since when it isn't in the lobby any more

    def _in_lobby(self):
        """What to do there, and after a night also why it wasn't played again."""
        m, goes = self.last, self.on_its_way()
        if m is None or self.page != "end" or m.yes not in ("waiting", "pressed") and not (m.asked or m.held):
            return "in the lobby: " + ("once it is started, it goes to an elevator by itself" if goes else
                                       "walk into an elevator, it takes over from there")
        why = ("Play Again was pressed, but the game went back anyway" if m.yes == "pressed" else
               f"Play Again didn't react to {m.asked} click" + "s" * (m.asked != 1) if m.asked and m.yes == "waiting" else
               f"Play Again was clicked {m.asked} time" + "s" * (m.asked != 1) + ", but the game went back anyway" if m.asked else
               ("you touched the game" if layout.now.touch else "you used the mouse") + " while Play Again was there" if m.held == YOURS else
               ("something else" if layout.now.touch else "another window") + " was in front of Play Again" if m.held else
               "it was too late for Play Again")
        return f"back in the lobby: {why}" + ("" if goes else ". Walk into an elevator")

    # ---- from the lobby into an elevator, see lobby.py
    def elevator(self):
        """Which one it goes to by itself, or None. There is one for nights, one for Endless and, as long as the event is on, one for Christmas nights."""
        lift = self.cfg.get("lift")
        kind = lift if lift in lobby.WAYS else self.own.get("played") or self.cfg.get("played") or "night"
        return kind if self.cfg.get("elevator") and kind in lobby.WAYS else None

    def on_its_way(self):
        """Whether it goes on from the lobby by itself. If not, that is up to you."""
        if self.screen != "lobby" or not self.elevator():
            return False
        return self.goes > 0 if self.way is None else not self.way.failed and not self.way.knows_not

    def plays_in(self):
        """What it plays right now: "night", "endless", "christmas endless", or "christmas" for the nights of the event. None as long as that isn't
        known: it can begin in the middle of a match."""
        m = self.match
        if self.screen != "match" or m is None or m.wave is None:
            return None
        before = self.own.get("played") or self.cfg.get("played")
        if m.endless:
            return "christmas endless" if m.vote_at or m.map and m.map is not endless else "endless" if m.view or before != "christmas endless" else None
        if self.plays is None and not self.christmas and before == "christmas":
            return None                                # nothing there says whether that is one of the event
        return "christmas" if self.christmas else "night"

    def _to_elevator(self, now):
        kind = self.elevator()
        if not kind:
            self.way = None
            return None
        if self.way is not None and self.way.kind != kind and (self.way.spot is None or not self.way.turns_to(kind) and self.way.failed):
            self.way = None                            # you have chosen another one, and it hasn't begun or can't go on
        if self.way is None:
            if self.goes <= 0:
                self.say_once("goes", f"it was sent back to the lobby {GOES} times without a match, so walk into an elevator yourself")
                return None
            self.way = lobby.Way(kind, lambda text: self.log(self.name, text), now, layout.now.touch)
        way = self.way                                 # Stop can take that away meanwhile
        way.see(self.frame, now)
        return self._walk if way.wants(now) else None

    def _walk(self, hands, now):
        img, way = self._now(self.frame), self.way     # the last one can be from before it stood still
        if img is not None and way:
            way.step(hands, img, now)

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
        if self._is_frozen():
            return "Roblox is frozen"
        if self.screen == "match" and m is not None:
            if m.to_sell is not None:
                return "Selling units"
            if m.wave is None:
                return "In a match"
            return f"Endless, wave {m.wave}" if m.endless else f"Wave {m.wave} of {m.total}"
        if self.screen == "choose" and self._knows_page() and (
                self.picker is not None and self.picker.failed if self.picks_itself() else self.in_vain >= 2 * len(self._ways())):
            return "Roblox needs a restart" if self.picker is not None and self.picker.failed == BARE else "Pick a night"
        if self.screen == "choose" and self.who == "you" and time.monotonic() < self.vote_at:
            return "Waits while you pick"
        if self.screen == "loading" and time.monotonic() - self.since > STUCK_S:
            return "Stuck? Have a look"
        if self.screen == "enchant":
            return "On the Enchant page"
        if self.screen == "lobby" and self.way:
            return self.way.state()
        if self.screen == "error":
            return ("Roblox has an update" if self.hits.get("number") == OLD else
                    "Reconnecting" if self._stays_out() is None else "Disconnected")
        return {"hidden": "Minimized", "lobby": "In the lobby", "choose": "Picking a night", "votes": "About to start",
                "end": "Match over", "none": "Looking"}.get(self.screen, "Loading")

    def story(self):
        """What it knew about this match, or the one before, for a report. And what the sides it isn't looking at look like."""
        m, now = self.match or self.last, time.monotonic()
        first = [*self._picking_story(), *(self.way.story() if self.way else [])]
        if self.trail:
            first.append("the last things: " + " | ".join(f"{now - when:.1f} s {what}" for when, what in self.trail))
        names = [o.name for o in (self, *self.others())]
        if len(names) > 1:                               # the game throws an account out when it is opened once more
            first.append(f"{len(names)} Roblox windows are open"
                         + (f", {names.count(self.name)} of them with this account" if names.count(self.name) > 1 else ""))
        if m is None:
            return "\n".join(first), []
        many = Counter(u.side for u in m.units)
        lines = [f"side {s}: {'enemies' if it.walked else 'nobody'}, {len(it.trail)} pieces of their path, {many[s]} units"
                 + (", no room left" if it.full >= NO_PLACE else "") for s, it in sorted(m.sides.items())]
        lines += [f"slot {u.slot}, level {u.level}, side {u.side}, at {u.fx:.2f} {u.fy:.2f}" + self._how_far(m, u)
                  + (f", missed {u.misses}" if u.misses else "") + (f", clicks: {'; '.join(u.tried)}" if u.tried else "")
                  + (", given up since you moved the camera" if u.again_at == math.inf else "") for u in m.units]
        if m.map:
            lines.append(f"knows the map: {'Endless' if m.map is endless else m.map.name}"
                         + (f", fits {m.view.fits:.2f}" if m.view else ", but can't see it")
                         + (f", turned {m.sought} times to find it" if m.sought else "")
                         + (f". On the ring: {m.ring.knows()}" if m.ring and m.ring.view and not m.view else "")
                         + (f". Wrong directions: {', '.join(f'{n} {what}' for what, n in m.strayed.items())}" if m.strayed else "")
                         + (", you stand at {:.0f} {:.0f}, it looks {:.0f} degrees round".format(*m.view.you(), math.degrees(m.view.turn))
                            if m.view and m.map is endless else ""))
        lines += [f"units nearer to the entrance on {name}, {level}: step {step}, {good} good nights in a row, the next step after {needs}"
                  for (name, level), (step, good, needs) in self.nears.items()]
        if m.upright or m.seen_at:
            sure = m.seen_at or camera.tilt(sum(m.upright.values()))
            lines.append(f"the camera looks down {m.eye.down:.3g} degrees" + ("" if sure else ", but that is a guess"))
        lines.append("cards of units: " + ("none seen" if not self.cards else "at the side of the screen" if self.aside else "above the unit")
                     + (", one said MAX by mistake" if self.misread else "")
                     + (f", {m.fronts} times the one of a unit in front opened" if m.fronts else "")
                     + (f", {m.recounts} times one told another level than it had counted" if m.recounts else ""))
        if m.vain:
            lines.append("upgrades in vain: " + ", ".join(f"{n} x {what}" for what, n in m.vain.most_common()))
        if m.odd:
            lines.append("prices that can't be right: " + ", ".join(f"{n} x {digits} digits" for digits, n in m.odd.most_common()))
        if m.odd_button is not None:                     # as it was, dot by dot: what is wrong with it can't be seen in a JPEG
            png = cv2.imencode(".png", m.odd_button)[1].tobytes()
            lines.append(f"the button of the last one, a PNG in hex: {png.hex()}" if len(png) < MOST_PNG else "its button is too large to send")
        level = {at: ("" if exact else "about ") + f"${price:,}" + (" in a match before" if exact and at not in m.on_cards else "")
                 for at, (exact, price) in m.costs.items()}
        levels = {s: ", ".join(level.get((s, n), "?") for n in range(1, MAX_LEVEL)) for s in {slot for slot, _ in level}}
        lines += [f"slot {s.key}: ${s.price:,}" + (", at its limit" if s.capped else f", refused {s.refused}" if s.refused else "")
                  + (f", its levels: {levels[s.key]}" if s.key in levels else "") for s in m.slots.values()]
        if m.wave is not None:
            lines.append(f"the last wave it saw: {m.wave}" + (f", {time.monotonic() - m.wave_at:.0f} s ago" if m.wave_at else ""))
        if m.started - self.counted_at > 1 and self.played is not None:                  # not once in its own window
            lines.append("it couldn't read the wave: " + self.waves.nearest(self.played))
        if m.to_sell is not None:
            lines.append(f"selling: {m.sold} sold, {m.theirs} cards of other players, {m.deaf} didn't react, "
                         + (f"X pressed {m.blindly} times without a card, {m.brought} of them brought money, " if m.blindly else "") +
                         f"its own name is {'known' if self.mine else 'not known yet'}")
        lines.append("money " + (", ".join(f"${much:,} after {after:.0f} s" for after, much in m.cash) or "never seen"))
        lines.append("health " + (", ".join(f"{left:.2f} after {after:.0f} s" for after, left in m.hurt[-20:]) or "never lost"))
        lines += [f"{much:.0f} s lost {why}" for why, much in m.waited.items()]
        lines += [f"slot {slot} wasn't placed {often} times: {why}" for (slot, why), often in m.unplaced.most_common()]
        if layout.now.touch:
            lines.append(f"the camera has turned by {m.facing:.0f} degrees" + (", but a swipe didn't turn it" if m.stuck else ""))
            if m.view:
                lines.append(f"on that map it stands at {m.view.x:.0f} {m.view.z:.0f} and looks to {math.degrees(m.view.turn):.0f} degrees")
        if self.light > 1:
            lines.append(f"all of the game is {self.light:.2f} times as bright as usual in its pictures, as on a screen with HDR on")
        if self.took:
            alone = f", {np.median(self.grabs):.2f} of that for the picture" if self.grabs else ""
            lines.append(f"a look takes {np.median(self.took):.2f} s{alone}, the longest time between two was {m.gap:.0f} s")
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
        """The buttons of the last card that did nothing, for a report: what they say is too small in its other pictures. While it can't read the
        money, that: in a narrow window the blurred corner with the chat covers it there."""
        m = self.match or self.last
        if m is not None and m.blind is not None and self.frame is not None and not layout.now.touch:
            (h, w), (top, low, left, right) = self.frame.shape[:2], MONEY
            return self.frame[round(top * h):round(low * h), round(left * w):round(right * w)]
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
        # A phone doesn't look while it is stopped or something else is in front, so what was before that says nothing about now
        looks = (now if self.screen == "hidden" else self.since) if layout.now.touch else 0
        if layout.now.touch and self.dark is not None and now - self.dark > DARK_S:       # on a PC that is something of yours: another window, or a setting
            return "Android gives no pictures of the game"
        if self.screen == "question" and now - self.since > ASKED_S:
            return "Roblox asks something in front of the game"
        if self.closes >= CLOSES and now >= self.next_at:
            return "one of Roblox's pop-ups doesn't close"
        if self.behind_at is not None and self.behind - self.behind_at > FRONT_S > now - self.behind:
            return "can't bring the window to the front"
        if self.screen == "lobby" and self.way and self.way.failed:
            return f"couldn't get into an elevator: {self.way.failed}"
        if self.screen == "lobby" and self.last is not None and not self.left:
            return "couldn't tell where it stands in the lobby" if self.way and self.way.knows_not else "back in the lobby after a match"
        if self.screen == "error" and self.hits.get("number") not in ELSEWHERE:
            return f"lost the connection, error {self.hits.get('number')}"
        if self.screen == "choose" and self.picker is not None and self.picker.failed:
            return f"couldn't pick the night: {self.picker.failed}"
        if self.screen == "votes" and self.other_nights:
            return "another night gets played than the chosen one"
        if self.screen == "end":
            if self.hits.get("strange") and "covered" not in self.hits and not self._goes_dark():
                return "an end screen it doesn't know"
            if self.asks >= 3 and self.frame is not None and yes_state(self.frame) == "waiting":
                return "the game doesn't react to clicks"
            if self.hits.get("you_lost") and self.last is not None and not self.last.endless and (self.last.units or self.cfg.get("slots")):
                return "lost the night" + ("" if self.last.units else " without placing a unit")
        if self._is_frozen():
            return "the game is frozen"
        if self.match is not None and self.match.blind is not None and now - max(looks, self.match.blind) > BLIND_S:
            return "can't read the money"
        if self.match is not None and self.match.told == 0 == self.match.sold and self.match.units:
            return "can't sell its units"
        if self.screen == "match" and self.match is not None and self.match.wave_at and now - max(looks, self.match.wave_at) > STILL_S and (
                self.theirs_at <= self.counted_at):    # else that one may only have left the match
            return "the wave hasn't changed for 5 minutes"
        if self.waits is not None and now - self.waits > STUCK_S and self.screen in ("choose", "loading") and (
                self.endless or self._on_endless()):
            return "stuck after Play Again on Endless"
        if now - self.since > STUCK_S:
            return {"loading": None if self.odd_font else "stuck on a screen it doesn't know",
                    "choose": "picking the night doesn't work" if self._both() else None}.get(self.screen)

    # ------------------------------------------------------------ looking (no input)
    def _is_frozen(self):
        """Whether not a single point of a match has changed for minutes. Somebody always moves there."""
        return self.screen == "match" and self.looked_at - self.moved_at > STILL_S

    def _unseen(self):
        """Whether the window has had no picture for a while, although it is open. Then it plays blind: it can't press Play Again
        either, and the game sends the account to the lobby."""
        return self.dark is not None and time.monotonic() - self.dark > UNSEEN_S

    unseen = 0.0                               # for so many seconds it had none before that, and since then it doesn't know which match it is

    def _looks_again(self, after):
        """On a phone it has seen nothing for so many seconds: you had stopped it, or something else was in front. What has lasted until then
        isn't what lasts now, and it can be another match, see _is_other_match."""
        now, m = time.monotonic(), self.match
        self.unseen, self.since, self.waits = after, now, self.waits and now
        if m is not None:
            m.blind, m.wave_at = None, m.wave_at and now

    def _knows_nothing(self):
        """It hasn't seen how the match before ended, nor who has done that, nor which night was picked after it."""
        self.match = self.last = self.plays = self.level = None
        self.christmas, self.unseen = False, 0.0

    def _now(self, seen=None, after=0.05):
        """What can be seen now. On a PC a new picture is there at once. On a phone it takes a third of a second, so there the last one does if
        nothing was touched since. seen: one that it has looked at already."""
        return system.now(seen, after) if layout.now.touch else self._grab()

    def _grab(self):
        """A new picture of its window. One from a screen in HDR mode is made as it would be on others."""
        began = time.monotonic()
        self.raw = system.grab(self.win)
        self.grabs.append(time.monotonic() - began)
        return self.raw if self.raw is None or self.light == 1 else evened(self.raw, self.light)

    def _is_brighter(self, img, screen, hits):
        """Whether its pictures come from a screen in HDR mode, and this one is as bright as that. From the next ones on it is taken back out of
        them. How much that is can only be seen: Windows would tell how the screen is set, but not what it does to the picture of a window."""
        known, seen, light = self.light > 1, screen, None
        if layout.now.touch or known and (self.looks % LIGHT_EVERY or self.raw is None):
            return False
        if known:                                      # evened out by a wrong number there may be nothing left to see. So it takes the one as it came
            if screen == "error" or "popup" in hits or screen == "question" and not is_over(self.raw):
                self.lights.clear()                    # a box of Roblox's own in just the right colours. Most of those darken the game
                return False
            if screen == "match" and self._reads_better(self.raw, img):
                return self._evens_out(1.0)
            img = self.raw
            screen, hits = classify(img, self.T, self.games)
            if screen == "error" or "popup" in hits or screen == "question" and not is_over(img):
                if seen in ("votes", "choose"):        # half as bright again, that with the votes has the colour of one
                    return False
                light = 1.0                            # and this one can only be seen without that
        light = light or self._light_of(img, screen, hits)
        if light is None:
            return False
        if known and seen == "question" and light < self.light:    # in a big window the end screen can be seen around it, but darkened
            self.lights.clear()
            return False
        if light < (HDR / SAME_LIGHT if known else HDR):
            light = 1.0
        if 1 / SAME_LIGHT < light / self.light < SAME_LIGHT or screen == "match" and self._reads_better(img, evened(img, light)):
            self.lights.clear()
            return False
        self.lights.append(light)
        looks = BRIGHTER if light > self.light else DARKER
        last = list(self.lights)[-looks:]
        if len(last) < looks or max(last) > SAME_LIGHT * min(last):
            return not known and len(self.lights) <= BRIGHTER      # what it says on such a picture may be wrong
        return self._evens_out(float(np.median(last)))

    def _light_of(self, img, screen, hits):
        """How many times as strong as usual all light in this picture is, or None if there is nothing to tell that by."""
        speed, swords = hits.get("speed"), hits.get("lobby_swords")
        if screen in ("question", "end"):
            return panel_light(img) if is_over(img) else None
        if "popup" in hits or not speed and not swords or speed and not speed[1]:
            return None
        return self.T.light(img, *(("speed_" + speed[0].replace(".", ""), speed[1]) if speed else ("lobby_swords", swords)))

    def _reads_better(self, img, other):
        """Whether the money can be read in this picture and not in the other one. So the other is evened out by a wrong number: HDR has been
        switched off, or it never was that, but something that only makes the dark parts brighter, such as a filter of the graphics card."""
        return self.money.read(other) is None and self.money.read(img) is not None

    def _evens_out(self, light):
        self.light = light
        self.lights.clear()
        self.say_once(f"light {light:.0f}", "the game isn't brighter than usual any more in its pictures" if light == 1 else
                      f"all of the game is {light:.1f} times as bright as usual in its pictures, as on a screen with HDR on: it evens that out")
        return True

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
        img, now = self._now(self.frame), time.monotonic()
        if img is not None:
            self.got, self.got_at = img, now
        self.old = img is None
        since = now if layout.now.touch else self.got_at                       # nobody has looked while it was stopped there
        self.dark = (self.dark or since) if self.old else None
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
                self.say_once("unseen", "can't see the game: Android gives no pictures of it. If that goes on, restart the phone"
                              if layout.now.touch else "can't see this window" + (
                    ', another one lies over it. With "Stop white flashes" on it can only play in front, and it goes there once you leave '
                    "the mouse alone" if system.under(self.win.hwnd) else ": it gives no picture"))
            return
        if same:                                       # it knows that one
            return
        if not self.peeks:                             # else that one is from the front, and it is under the others again right after
            self.said.discard("unseen")
        self.looks, now = self.looks + 1, time.monotonic()
        if layout.now.touch:
            layout.fit(img)
            if self.looks > 1 and now - self.looked_at > AWAY_S:
                self._looks_again(now - self.looked_at)
        if self.match is not None:
            self.match.gap = max(self.match.gap, now - self.looked_at)
        if before is None or now - self.looked_at > GONE_FOR_S or not np.array_equal(before[::8, ::8], img[::8, ::8]):
            self.moved_at = now
            self.said.discard("frozen")
        self.looked_at = now
        screen, hits = classify(img, self.T, self.games)
        if screen == "match" and is_dark(img):         # on its way to the next server. The speed button is still there
            screen, hits = "loading", {k: v for k, v in hits.items() if k == "popup"}
        if self._is_brighter(img, screen, hits):
            return
        hidden = layout.now.touch and screen == "loading" and bool(layout.others_on(img))         # maybe the button by which it knows a match
        wave = self.waves.read(img) if screen == "match" or hidden else None
        if wave:
            self.counted, self.counted_at = wave, now
        elif screen == "match":
            wave = self._their_wave(now)
            self.theirs_at = now if wave else self.theirs_at
        if hidden and wave:
            screen, hits["speed"] = "match", ("no", None)
        if self._is_bare(img, screen, hits, wave) and time.monotonic() - self.bare_at >= BARE_S:
            screen, hits = "end", {"strange": True} if layout.now.touch else {"yes": yes_place(img), "strange": True}
        self._now_on(screen, hits)
        self.odd_font = self.odd_font and screen != "match"          # else it has read the speed, so it can read that one
        if self.odd_font:
            self.say_once("font", "Bloxstrap has put another font into this Roblox, and the app can't read the game with that. Take it out "
                                  "there under Mods > Use custom font, then start Roblox again")
        elif screen == "loading" and time.monotonic() - self.since > STUCK_S:
            self.say_once("stuck", f"there has been nothing it knows {'on the screen' if layout.now.touch else 'in this window'} for 3 minutes, "
                                   "so it can't go on by itself. Have a look at it. It reads the game's words and numbers, so Roblox has to be "
                                   "in English" + ("" if layout.now.touch else " and have its own font (Bloxstrap can change that one)"))
        elif self._is_frozen():
            self.say_once("frozen", "the game's picture hasn't moved for 5 minutes, so Roblox is frozen here. Close Roblox and join again")
        self.fresh = True
        if screen not in ("error", "loading", "question") and time.monotonic() - self.reconnect_at >= RECONNECT_S:
            self.reconnects = RECONNECTS               # sooner it could be the old picture, before the message comes back
            self.said.discard("later")
        if "popup" not in hits:
            self.closes, self.close_at = 0, 0.0
            self.said.discard("popup")
        if screen == "question" and time.monotonic() - self.since > 2:         # sooner it could be an error that is just opening
            self.say_once("question", "Roblox asks something" + ("" if layout.now.touch else " in this window")
                          + ", so it waits until you have answered")
        if screen in ("end", "choose", "votes", "lobby", "enchant"):
            if self.unseen:
                self._knows_nothing()
            self.last, self.match = self.match or self.last, None
        elif screen == "match":
            if self.match is not None and self.match.wave_at and now - self.match_at > GONE_FOR_S:
                self.match.wave_at = now               # else a wave has been standing still for as long as there was no connection
            self.match_at = now
            if wave or self.played is None or self.match is not None and self.match.wave is None:
                self.played = img                      # not the black ones after it, on which only the speed button is left
            if hits["speed"][0] == "1.5x" and self.speed_left < SPEED_TRIES:
                self.speed_left, self.speed_at = SPEED_TRIES, 0.0
                self.log(self.name, "speed set to 1.5x")
            self._see_wave(img, wave)
            if not layout.now.touch and self.match is not None and self.match.wave is None and now - self.match.started > NO_COUNTER_S:
                self.say_once("counter", "can't see the wave in this window, so it doesn't know whether this is Endless. If Roblox's list of players is "
                                         "open there, the Tab key closes it")
            if not layout.now.touch:
                self.dot_seen = min(self.dot_seen + 1, DOT_LOOKS) if aims_in_the_middle(img) else max(self.dot_seen - 1, 0)
                self.controller = self.dot_seen == DOT_LOOKS or self.controller and self.dot_seen > 0
                if self.controller:
                    self.say_once("controller", "a controller is connected, or a program that acts as one. The game then aims at the white dot in the "
                                                "middle and not at the mouse, so units go there. Unplug it. If the dot stays, start Roblox again")
            if self.match is not None:
                self._see_shape(img)
                if self.match.came is None and self.match.wave != 0:       # what has moved before was something else
                    self.match.came, self.match.side.heat = time.monotonic(), PathHeat()
                self.match.side.heat.add(img)
                self._see_health(img)
                if layout.now.touch and self._knows_where():
                    self.lately.append((time.monotonic(), self.match.at, img))                         # in case your finger turns the camera
                if not self.match.units and not self.match.view and self.match.to_sell is None:
                    self._see_floor(img)
                # on a phone your finger can turn the camera, and it only finds out how that stands now when you are done, or even later
                lost = layout.now.touch and (self.match.side.astray or self.match.view and (self.match.map_in < self.looks - 1 or self.match.missed))
                if not lost and (self.match.side.walked is None or self._left()):
                    self._see_enemies(img)
                    if not layout.now.touch:           # there it first makes sure that your finger hasn't moved the camera, in _see_map
                        self._check_map()
        if screen == "votes":
            still = self.christmas and not (layout.now.touch and chosen(img))          # there the last thing that this page says counts
            self.christmas = still or is_christmas(img)
        elif screen in ("choose", "lobby", "enchant"):
            self.christmas, self.plays, self.level = False, None, None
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
            self.before, self.clicks, self.in_vain, self.vote_at, self.colourless = None, [], 0, 0.0, False
        self.came_up = False
        self.row = 0
        if self.untitled and self.screen in ("votes", "match"):
            self.endless = self._on_endless()
        self.games, self.untitled, self.nights_here = [], 0, False
        self.waits = self.waits if self.screen == "end" else None
        while self.clicks and self.clicks[-1] in vote:         # a vote that is turned down leads back to the same page, and
            self.clicks.pop()                                  # all but the vote is still picked there
        here = chosen(img) if self.screen == "votes" else None
        if here and self.asked and not self.colourless and here["level"] is None and self.asked["level"] != "Nightmare":
            self.colourless = True                     # Nightmare has no colour, but neither has a page that is only coming up. So it looks twice
            return
        night = self.asked and here
        if here and not night and self.plays and not layout.now.touch:
            here = self._changed(here)
        game = {"game": self.hits["endless"]} if self.asked and self.hits.get("endless") else None
        if game:
            self.log(self.name, f"playing {name_of(game)}" if game["game"] == self.asked["game"] else
                     f"{name_of(game)} gets played, not Game {self.asked['game']}")
        if night:
            night["level"] = night["level"] or "Nightmare"
            if night["game"] > 9:                      # an event that it doesn't know: the number tells nothing then
                night["game"] = self.asked["game"]
            theirs = next((o.name for o in self.others() if self.server and o.server == self.server and o.wanted() == night), None)
            self.other_nights = 0 if night == self.asked or theirs else self.other_nights + 1
            self.log(self.name, f"playing {name_of(night)}" if night == self.asked else
                     f"{name_of(night)} gets played, not {name_of(self.asked)}"
                     + (f": {theirs} is in the same match and wants that one. Choose the same night for both, or go into different elevators"
                        if theirs else ""))
            if self.other_nights > 1 and self.cfg.get("vote_steps"):       # better the clicks that you made
                self.gave_up, self.again_at = self.asked, math.inf
                self.log(self.name, f"that happened {self.other_nights} times in a row, so from now on it plays the one you picked last. Press Start "
                         "again to go back to the night chosen in the app")
        if here:
            self.plays, self.level = (here["game"], here["night"]), here["level"]
            self.voted, self.recalled = [self.christmas, *self.plays, self.level], False
        if night or game or self.screen != "votes":
            self.asked = None

    def _changed(self, here):
        """The night on the page with the votes, if that is another one now than at first: somebody else in the elevator has picked it after all.
        It could have been misread, so the page has to say so twice."""
        same = here["night"] == self.plays[1] and here["game"] in (self.plays[0], *range(10, 1000))         # an event that it doesn't know
        now = {**here, "level": here["level"] or (self.level if same else "Nightmare")}
        now, was = {**now, "game": self.plays[0]} if same else now, self.votes_say
        self.votes_say = now
        if same and now["level"] == self.level or now != was:
            return None
        self.log(self.name, f"{name_of(now)} gets played now, somebody has changed it")
        return now

    votes_say = None                           # what that page has said at the last look
    colourless = False                         # whether its first look at that page saw no difficulty there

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
        looks = self.frame, self._grab()               # it may have picked something here itself since the last one
        return all(img is not None and is_beside(img, self._title(), self.games, x * img.shape[1], y * img.shape[0]) for img in looks)

    def sees(self):
        """The screen at this very moment, or "popup" if there is one in front: the last look can be a while ago."""
        img = self._grab()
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
        if screen == "lobby":
            if self.gone_at and time.monotonic() - self.gone_at > ELSEWHERE_S:
                self.goes, self.way = self.goes - bool(self.way and self.way.spot), None          # not one that never began
            self.gone_at = None
        elif screen not in ("hidden", "question"):     # behind these you still stand where you did
            self.gone_at = self.gone_at or time.monotonic()
        if screen != self.screen:
            self.trail.append((time.monotonic(), screen))
            if layout.now.touch and self.screen == "end" and self.uncounted and self.ended is not None:
                self.uncounted = False                 # it is over all the same: you have tapped YES yourself, or something was in front of that
                self._counts(self.ended, False)
            self.page = self.screen if self.screen in ("end", "choose", "votes") else self.page
            self.screen, self.since = screen, time.monotonic()
            if screen == "end":
                self.next_at = 0.0                     # what has to wait there was for the match, and Play Again is gone after ten seconds
            self.said = {key for key in self.said if key.split()[0] not in ("error", "question", "pick", "stuck", "strange")}
            self.asks, self.peeks, self.had_yes, self.ended = 0, 0, False, None
        self.had_yes = self.had_yes or "yes" in hits and "strange" not in hits      # that one is only where it always is
        if "yes" in hits or "covered" in hits:
            self.ended = bool(self.ended or hits.get("you_lost"))

    def _goes_dark(self):
        """Whether an end screen without its YES is one that had it until now. That is what it looks like while the game leaves it for the
        next night or the lobby, and there is nothing to press any more."""
        return self.had_yes and time.monotonic() - self.since < DARKENS_S

    had_yes = False                            # YES was there since this screen is
    ended = None                               # and whether that night was lost. It can't read that any more once it all goes dark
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
            if m is None or m.wave is not None and (got[0] < m.wave or self.unseen and self._is_other_match(*got)):
                self._start(img)
            self.unseen, m = 0.0, self.match
            m.joined |= m.wave is None and got[0] > 1
            if got != (m.wave, m.total):
                if m.wave_at and got[0] - 1 == m.wave:
                    m.longest = max(m.longest, now - m.wave_at)
                m.wave_at = time.monotonic()
            m.wave, m.total = got

    match_at = -math.inf                       # when it has last seen a match in its window

    def _their_wave(self, now):
        """The wave of this match as another one of your accounts reads it, or None. For a window in which something lies over the counter all the
        time, like Roblox's list of players. A lower one than the last isn't taken: that account can be in the next match already."""
        m = self.match
        if m is None or not self.server or now - m.started < THEIRS_S:
            return None
        found = [o.counted for o in self.others() if o.server == self.server and o.screen == "match" and now - o.counted_at < COUNTED_S]
        return max((one for one in found if m.wave is None or one[0] >= m.wave and one[1] == m.total), key=lambda one: one[0], default=None)

    def _is_other_match(self, wave, total):
        """Whether this is another match than the one it knew before it saw nothing for a while. The waves tell: the same one would have
        come further by now, and another one could have come so far."""
        m = self.match
        return total != m.total or self.unseen > AWAY_S + max(SHORT_S * (wave - 1), LONGER * max(ABOUT_S, m.longest) * (wave - m.wave + 1))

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
        self.lately.clear()                            # with those it can't tell any more what your finger does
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

    def _recalls(self):
        """Which night this is, when Android has closed the app since the votes. If it has seen any other page after that, it is another one."""
        voted, seen = self.cfg.get("voted"), {what for _, what in self.trail}
        if voted and self.last is None and not seen & {"choose", *LEFT} - {"match"} and 0 <= time.time() - voted[-1] < RECALLS_S:
            self.christmas, self.plays, self.level, self.recalled = voted[0], tuple(voted[1:3]), voted[3], True

    recalled = False                           # it only remembers those votes, and you can have picked another night while it was closed

    def _told(self):
        """The maps of the night that the page with the votes has named: one or none."""
        night = self.christmas, *(self.plays or ())
        return [one for one in MAPS + LESS_SEEN if night in one.nights]

    def _map_comes(self, late=False):
        """Whether the map of this night can't be seen yet, but has to come up any moment. On a phone it looks round for it instead. late: after
        that, too."""
        m = self.match
        looks = layout.now.touch and not (late and (self.christmas, *(self.plays or ())) == self.nowhere)
        return bool(not looks and self.plays and not m.map and not m.endless and m.view_at < math.inf and self._told())

    def _which_map(self):
        """Where the camera stands on the map of this night, if that is one it knows. The page with the votes says which night it is.
        Without that it is the chosen one most of the time, else maybe any other."""
        m = self.match
        this = self.christmas, *(self.plays or [(m.night or {}).get(part) for part in ("game", "night")])
        moved = layout.now.touch and (m.units or m.fingered or m.view)             # a finger can have tilted it since it has read that
        tilt = camera.tilt(camera.upright(self.frame) if moved else sum(m.upright.values())) if m.upright else None
        first = [m.map] if m.map else [one for one in MAPS if this in one.nights] or self._told()
        sure = maps.SAID if self.plays else maps.SURE
        if layout.now.touch and (moved or not tilt or not self.plays) or m.units or m.wary:   # you may have walked, or units hide much of it
            sure = maps.SURER
        found = maps.find(self.frame, first, tilt, sure)
        if tilt and not layout.now.touch and (not found or found[1].fits < FINE):
            found = max(filter(None, (found, maps.find(self.frame, first, None, maps.SURER))), key=lambda one: one[1].fits, default=None)
        if not found and not m.map and (not self.plays or self.recalled or first and m.missed >= OTHERS):
            found = maps.find(self.frame, [one for one in MAPS if one not in first], tilt, maps.SURER, LESS_SEEN)
            if found and self.plays:                   # so it is another one than those votes have named
                self.christmas, *plays = found[0].nights[0]
                self.plays, self.level = None if self.recalled else tuple(plays), None
        if not found:
            return None
        if not m.map:
            m.began, late = m.facing, time.monotonic() - m.started
            self.log(self.name, f"knows this map: {found[0].name}" + (
                self._fits(found[1]) if layout.now.touch else f", but it only saw that after {late:.0f} seconds" if late > 4 else ""))
        m.map, view = found
        self.nowhere = None
        return view

    def _by_the_tree(self, now):
        """Where the camera stands on the map of Christmas Endless, once that is sure, or else when it has looked into every direction."""
        m, tilt = self.match, camera.tilt(camera.upright(self.frame))
        ahead = 0 if m.stuck or m.units else ring.LIKELY if m.wave and now - m.started >= SEEKS_S else ring.TELLS
        view = m.ring.look(self.frame, tilt, m.facing, not m.wave, ahead)
        if not view:
            return None
        m.map, view = ring.here(view)
        x, z, *_ = m.map.tree
        self.log(self.name, f"knows this map: {m.map.name}, {math.hypot(x, z):.0f} studs from the tree{self._fits(view)}")
        return view

    @staticmethod
    def _fits(view):
        """For the log: how well that view fits, and where the camera looks."""
        return f" (fits {view.fits:.2f} at {math.degrees(view.turn) % 360:.0f} degrees)"

    def _check_map(self):
        """Gives up the map if the enemies walk somewhere else."""
        m = self.match
        if m.proven or not m.view or m.endless or len(m.side.trail) < SEEN_ON_MAP:
            return
        right, ahead = np.array(list(m.side.trail)).T * CELL
        fine = np.hypot(right, ahead) <= TOO_FLAT * m.view.high
        if fine.sum() < SEEN_ON_MAP:
            return
        right, ahead = right[fine], ahead[fine]
        x, z = ahead * math.sin(m.view.turn) + right * math.cos(m.view.turn), right * math.sin(m.view.turn) - ahead * math.cos(m.view.turn)
        up = max(map(max, m.map.ups), default=0.0)     # as far above the floor as they walk, they seem to be further away
        nearer = 1 + np.linspace(-TALLER - up, TALLER, 9) / m.view.high             # or further away, on the line from the camera to there
        m.proven = float(np.median([min(m.map.away(m.view.x + k * a, m.view.z + k * b) for k in nearer) for a, b in zip(x, z)])) < OFF_MAP
        if not m.proven:
            self._not_this_map("the enemies walk somewhere else", "it goes by that")

    def _not_this_map(self, why, so):
        """It goes on like on a map that it doesn't know. But when the votes have named the night, it can only have been wrong about how the
        camera stands, as long as some other view of that map fits. Whether to go on: not before that one is there."""
        m = self.match
        found = not layout.now.touch and self._told() and maps.find(self.frame, [m.map], None, maps.SURER)
        if found and not self._alike(found[1], m.view):
            m.instead, m.view_at = found[1], 0.0
            for s in m.slots.values():                 # what it thought there says nothing about the right places
                s.refused = 0
            m.side.tries.clear()
            return False
        self.log(self.name, f"{why}, so {so}")
        m.map, m.view, m.view_at = None, None, math.inf
        return True

    @staticmethod
    def _alike(a, b):
        """Whether these views are about the same."""
        return math.dist((a.x, a.z, a.high), (b.x, b.z, b.high)) < 2.5 and abs(a.turn_to(b)) < 4

    def _better(self, view, now):
        """The view, or the right one if that was wrong from the beginning: the map had only loaded half, or how far down the camera looks was
        read wrong. It fits less than any real one then, and the right one better than it ever did."""
        m = self.match
        instead, m.instead = m.instead, None
        if instead or view is not m.view or now < m.anew_at:
            return instead or view
        there = m.map.fits(maps.Seen(self.frame), maps.CLOSE, view.turned())[0] >= maps.KEEPS * view.fits
        if view.fits >= FINE and there:
            m.anew_at, m.anew_s = now + MAP_AGAIN_S, MAP_AGAIN_S
            return view
        m.anew_at, m.anew_s = now + m.anew_s, min(2 * m.anew_s, MAP_CHECK_S)
        found = maps.find(self.frame, [m.map], None, max(maps.SURER, view.fits))
        if found and not self._alike(found[1], view):
            return found[1]
        by_it = abs(m.facing - m.began) >= LITTLE and not m.units and not m.proven and not m.stuck and self._told()
        m.doubts = m.doubts + 1 if by_it and view.fits < FINE and not there else 0
        if m.doubts < DOUBTS:
            return view
        self.log(self.name, "was wrong about where the camera looks on this map, so it turns back and looks for it again")
        m.map, m.view, m.wary, m.doubts, m.missed, m.view_at, m.sights = None, None, True, 0, 0, now, []
        return None

    def _see_map(self, now):
        """On Endless, and on the maps of nights that it knows: where the camera stands. Whether it can go on: not while that changes,
        or while something is in front of the map. When it has changed, the units are somewhere else in the picture."""
        m = self.match
        if m.endless and not m.ring:                   # it is one of the two, and there is something to be seen of both in every direction
            m.map, m.view, m.view_at, m.missed, m.ring = endless, None, 0.0, 0, ring.Ring()
        if self.looks == m.map_in or now < m.view_at:
            return m.view is None and not self._is_away() or m.still
        # Without the waves it could be Endless, unless the page with the votes said which night it is
        comes = self._map_comes(late=True)
        if m.map is None and not comes and (m.wave is None and not self.plays or m.units or m.missed >= MAP_TRIES):
            return True
        m.map_in = self.looks
        if m.used:                                     # on a PC. Most of the time the camera stands as it did
            m.used, was = False, [one for v, one in m.sights if v is m.view]
            if was and not was[0].stays(self._sight()):
                m.still, m.fingered, m.missed, m.around, m.before, m.nearly = False, True, 0, 0, None, []
        before, turned, one = m.view, True, m.map
        if before and (m.fingered or m.home):
            there, beside = self._has_to_look(before)
            nearly, at = [], sum(DRAGGED[:m.around + 1])
            view = before if there is before else m.map.find(self.frame, before, m.still, True, there, beside,
                                                             camera.tilt(camera.upright(self.frame)), nearly)
            if m.fingered:
                for other, was, then in m.nearly if view and view is not before else ():
                    view = m.map.by_both(self.frame, view, was, other, at - then, 2 + abs(at - then) / WRONG_BY)
                m.nearly += [(*one, at) for one in nearly]
            if m.ring and m.map is not endless and m.fingered and (view is None or view is not there):
                view = self._walked_on(view, None if m.around else before, at) or view
            if view is None and m.fingered:            # nothing of the path is in sight there, but it can turn back
                view = there
            m.check_at = now                           # and then it has to know what this one looks like
        else:
            finger = (True,) if layout.now.touch and m.map is endless else ()        # maybe before it has seen the map for the first time
            there = m.heads if before and m.ring else None                           # another side of the ring can look just like that one
            if there:                                  # with units in front of it nothing may fit any more, and then it looks where it should
                view = m.map.anywhere(self.frame, *there) or (there[0] if m.units and m.still else None)
            else:
                view = m.map.find(self.frame, before, m.still, *finger) if before or m.map is endless else self._which_map()
                if not view and not before and m.walked and m.map is not endless:
                    view = self._walked_on(None, None, m.at * camera.SIDE)
            if not view and not before and m.map is endless:
                if now < self._stays_from():
                    m.view_at = min(now + MAP_AGAIN_S, self._stays_from())             # that look says nothing about Christmas Endless
                    return not self._is_away()
                view = self._by_the_tree(now)
            better = before and m.map is not endless and not layout.now.touch and self._better(view, now)
            if before and not m.view:
                return False                           # that wasn't right
            wrong, view = bool(better) and better is not view, better or view
            if wrong:                                  # and so were all the other views, that it had by turning from this one
                self.log(self.name, "was wrong about where the camera looks on this map, and has found that out now")
                m.sights, m.proven, m.looked = [], False, 0            # and what it has turned so far was to no purpose
            if before and layout.now.touch and m.map is not endless and (view is None or view is not before and not m.units and not m.ring):
                anew = self._which_map()               # the one before was a little off, and after a turn that is more
                view = max((one for one in (view, anew) if one), key=lambda one: one.fits, default=None)
                view = view or m.heads and m.map.swiped(self.frame, *m.heads)
            if m.map and m.map is not endless:
                view, turned = self._surely(view, now)
                turned = turned and not wrong          # the units are where it has clicked, and not where it thought
            elif view and view is not before and not layout.now.touch:
                m.sights = [(view, self._sight())]     # so that it can tell whether you have turned the camera
        if view is None:
            m.still, m.missed = False, m.missed + 1
            m.view_at = now + (MAP_AGAIN_S * (1 if before else min(8, m.missed)) if m.map else
                               min(MAP_SOON_S * m.missed, MAP_AGAIN_S * (1 + min(3, m.missed // 10))) if comes else MAP_SOON_S * m.missed)
            late = now - m.seen_at > MAP_S
            if m.around == len(DRAGGED) - 1 if m.fingered else late and m.home:
                self._walked_away(now)
            elif before and late and not m.fingered:   # you have turned the camera somewhere else, or walked away
                m.view = None
            return m.view is None and not self._is_away()
        moved = layout.now.touch and before is not None and turned or m.fingered               # by your finger. It can be on the map any time
        if m.fingered:
            m.fingered, m.around, m.before, m.nearly = False, 0, None, []
            if before and view is not before and m.units:
                m.home = self._gets_at_most(view, m.home or before, m.map is one)
        if m.home and abs(view.turn_to(m.home)) < LITTLE:
            view, m.home = m.map.again(self.frame, m.home, view), None
        m.seen_at, m.missed, m.still, m.heads = now, 0, view is before, None
        if view is not before:
            m.view = view
            self._set_eye(view.eye(m.map.begin), moved)
            if comes:                                  # those that are down already
                for u in m.units:
                    u.stands = tuple(map(float, view.after((u.side - m.at) * camera.SIDE).on_map(u.fx, u.fy, self.frame.shape)))
                    u.under = view
            for u in m.units:
                if not turned and u.under is before and u.side == m.at:       # the view was wrong then, and not where it has clicked
                    u.stands, u.under = tuple(map(float, view.on_map(u.fx, u.fy, self.frame.shape))), view
                elif u.stands:
                    u.fx, u.fy = (float(v) for v in view.on_screen(*u.stands, self.frame.shape)[:2])
                    if u.again_at == math.inf:           # it had lost sight of it
                        u.again_at = 0.0
                    if m.to_sell is None:                # it may have looked round while it couldn't see the map
                        u.side = m.at
        elif layout.now.touch:                         # the camera stands as it did, so the enemies were seen where it thought
            self._check_map()
        return m.still

    def _walked_on(self, view, before, facing):
        """On Christmas Endless, after your finger or your mouse has been on the game: the view from where you stand now, if you have walked on.
        Then its units are somewhere else in the picture, even if the camera looks where it did. view: the one that fits if you have only turned
        it. before: how it stood until then, at the first look. facing: how far it has looked round since."""
        m = self.match
        if before:
            m.walked = ring.Ring(ring.on_ring(before, m.map).you())
        if not m.walked:
            return None
        new, was = m.walked.look(self.frame, camera.tilt(camera.upright(self.frame)), facing), m.map.tree
        far = math.dist(new.you(), ring.on_ring(view, m.map).you()) if new and view else math.inf
        if not new or far < STEPS or far < 2 * STEPS and new.fits < WALKS * view.fits:
            return None
        m.map, new = ring.here(new)
        x, z = m.map.tree[0] - was[0], m.map.tree[1] - was[1]
        for u in m.units:                              # each map has its middle where you stand, and the tree is where it was
            if u.stands:
                u.stands = u.stands[0] + x, u.stands[1] + z
            elif u.again_at < math.inf:                # it has placed that one since then, while it couldn't see the map
                u.stands = tuple(map(float, new.after((u.side - m.at) * camera.SIDE).on_map(u.fx, u.fy, self.frame.shape)))
        home = m.home or m.view
        m.home, m.sights, m.heads, m.walked = home and new.after(new.turn_to(home)), [], None, None
        self.log(self.name, f"you have walked on, and now it knows where its units are, seen from there{self._fits(new)}")
        return new

    def _has_to_look(self, before):
        """After your finger has been on the game: (how the camera has to stand now, up to so many degrees beside that). None if nothing says so."""
        m = self.match
        if not m.fingered:                             # it has just turned it back
            return m.home.looking(m.home.turn, before.down), 2 + abs(before.turn_to(m.home)) / WRONG_BY
        if m.before is None:
            return None, 0.0
        change = camera.Change(m.before, camera.small(self.frame), m.read_eye(), True)
        if change.angle == 0.0:                        # you have only tapped
            return before, 0.0
        return (before.after(change.angle), 2 * OFF) if change.angle is not None and change.share >= camera.TURNED else (None, 0.0)

    def _gets_at_most(self, view, home, stays):
        """Where the camera has to look now that your finger has turned it: as near to where it did before as it goes, but so that it gets at the
        most of its units. After it was tilted as well some of them can be behind the game's buttons there. stays: you stand where you did."""
        def many(angle):
            there = view.after(view.turn_to(home) + angle)
            places = [there.on_screen(*u.stands, self.frame.shape)[:2] for u in self.match.units if u.stands]
            return sum(_in_reach(replace(self.match.units[0], fx=x + off, fy=y)) for x, y in places for off in (-NEARLY, NEARLY)) / 2
        here = stays and many(0) > 0                   # then it isn't worth it for only one more
        return home.after(max(sorted(range(-90, 91, 15), key=abs), key=lambda angle: many(angle) + (here and not angle)))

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
        """What the camera sees now, to compare it with other times. Roblox's chat, its list of players and other apps don't belong to that."""
        (x, y), wide = self._chat(), self.frame.shape[1]
        size, players = camera.WIDE / wide, layout.now.players * (wide if layout.now.touch else system.zoom(self.win))
        over = (0, 0, x, y), (wide - players, 0, wide, y), *(layout.others_on(self.frame) or ())
        over, small = np.maximum(np.multiply(over, size), 0), camera.small(self.frame)
        return camera.Sight(small, over[1:], over[0, 2:]) if layout.now.touch else camera.Sight(small, over)         # there it is mostly closed, and
        #                                                                         where it can be is a quarter of the screen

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
        begin = max((one.begin for one in self._told()), default=0.0)                   # in some nights you begin on something
        head = m.eye.head if m.read_eye() else camera.HEAD + begin
        side.agrees = side.agrees + 1 if down and abs(down - m.eye.down) < 1 and head == m.eye.head else 0
        if down and not side.agrees:
            self._set_eye(camera.Eye(down, head=head))

    def _set_eye(self, eye, turned=False):
        """Keeps how the camera stands. If it went by something else until now, all it knew about the floor was somewhere else. So it was if
        the camera has turned."""
        m, side = self.match, self.match.side
        if turned or abs(eye.down - m.eye.down) >= 1 or eye.head != m.eye.head:
            side.trail, side.leaving, side.drawn, side.middle, side.new = {}, [], set(), None, set()
            side.seen.clear()
        m.eye = eye

    def _see_path(self, img):
        """The path is drawn on the floor, so most of the time it can be seen before anybody walks on it. Enemies on it or a chequered
        floor can hide some of it or all, but not from a little lower and higher as well. So the last few looks count together."""
        m, side = self.match, self.match.side
        eye = camera.Eye(m.eye.down + WAVERS[side.glances % len(WAVERS)], head=m.eye.head)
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
                if not any(_is_shown(m.eye.from_side(x, y, img.shape, steps)) for steps in others):
                    side.new.add(piece)
        if side.trail:
            when = [side.when(p) for p in side.trail]
            m.left += [now for a, b in side.leaving if all(abs(a - x) + abs(b - y) > CLOSE for x, y, _ in bars)]
            side.leaving = [(x, y) for x, y, p in walking if side.when(p) > max(when) - DOOR_S] if max(when) - min(when) > LONG_S else []
        side.looks, side.bars = side.looks + 1, bars

    def _start(self, img):
        if self.unseen:
            self._knows_nothing()
        last = self.match or self.last
        if layout.now.touch and self.plays is None:
            self._recalls()
        self.match, self.uncounted = Match(time.monotonic(), sig=map_signature(img), night=self.wanted(), partly=self.forgot), True
        self.forgot = False
        if last is not None:
            used = {u.side for u in last.units}
            self.match.known = [last.facing + s * camera.SIDE for s, side in last.sides.items()
                                if s and side.walked and (s in used or side.in_vain() < PATIENT)]
            if last.rounds and not self.match.known and last.night == self.match.night:
                self.match.rounds, self.match.look_at = last.rounds, time.monotonic() + AGAIN_S * 2 ** (last.rounds - 1)
        self.said -= {"lobby", "goes"}
        self.way, self.goes = None, GOES
        if layout.now.touch:                           # there the app stays open for weeks, and each night that goes badly has to say why
            self.said &= {"speed", "english", "name", "button"}
        self.left = self.chat_open = False
        self.misread = False                           # that may have been money that went away for another reason
        self.speed_left = max(self.speed_left, SPEED_AGAIN)
        self.speed_at = min(self.speed_at, time.monotonic() + SPEED_COOL_S)        # it may just have clicked there
        self.lately.clear()                            # the camera may have looked somewhere else in the match before
        self.opened = 0
        self.log(self.name, "match started, window %d x %d" % img.shape[1::-1])

    # ------------------------------------------------------------ deciding (still no input)
    def wants_hands(self, now) -> bool:
        """True when the next step needs the mouse. A window with nothing to do is never pulled to the front, unless that is the only way
        to see it. Nor does it do anything there because of an old picture: that only shows that it is worth another look, in front."""
        self.todo = None
        if now >= self.next_at:
            if not (self.old and self.decided):
                self.plan, self.decided = self._next(now), True
            soon = self.screen == "none" or self.is_early(now)                     # it hasn't seen it at all yet, or no unit is down
            unseen = self.hurries(now) or self._is_under(now, HIDDEN_S if soon else UNDER_S)
            unseen = unseen or self.plan and self.old and system.front() != self.win.hwnd
            self.todo = self._come_forward if unseen and not self.win.minimized() else self.plan
        return self.todo is not None

    def is_early(self, now, seconds=EARLY_S):
        """Whether a night has begun not longer ago than that, and no unit is down yet."""
        m = self.match
        began = m.started if m else self.since
        return self.screen == "match" and now - began < seconds and not (m and (m.endless or m.units))

    def _next(self, now):
        """The next step, as a function that takes the hands and the time, or None."""
        s, todo = self.screen, None
        if s == "hidden":                              # or it was, and has given no picture since. On a phone you have opened something else
            return self._open if self.win.minimized() and now >= self.open_at and not layout.now.touch else None
        if self.frame is None:
            return None
        if s == "question":
            return None                                # it could be whether you want to buy something
        if self.hits.get("popup"):
            if self.closes >= CLOSES:
                self.say_once("popup", f"one of Roblox's pop-ups doesn't close, have a look at {'it' if layout.now.touch else 'this window'}")
            return self._close_popup if now >= self.close_at else None
        if s == "error":
            why, waited = self._stays_out(), now - self.reconnect_at
            if waited < FADES_S or why and now - self.since < FADES_S:
                return None
            if why:
                self.say_once(f"error {self.hits.get('number')}", why)         # the next one can come right after it
            elif not self.reconnects and waited >= RECONNECT_S:
                self.say_once("later", "couldn't reconnect, so from now on it tries again every 5 minutes")
            return self._reconnect if not why and self.hits.get("button") and waited >= (RECONNECT_S if self.reconnects else LATER_S) else None
        if self._list_in_front(s, now):
            return self._shut_list
        if self._manager_in_front(s, now):
            return self._shut_manager
        if s == "end" and not self.hits.get("yes"):
            if self.hits.get("covered"):
                self.say_once("strange window", "another app is in front of Play Again, so it waits until that is gone")
            elif not self._goes_dark() and now - self.since >= FADES_S * layout.now.touch:       # a phone tells a moment later what is in front
                self.say_once("strange", "the match is over, but it can't see Play Again on this screen, so press it yourself")
        elif s == "end" and self._needs_yes(self.frame, now):
            todo = self._end
        elif s == "choose" and self.picks_itself():
            if now < self.vote_at and self._came_late():
                self.vote_at = 0.0
            todo = self._pick(now) if now >= self.vote_at else None
        elif ((s == "choose" and self._knows_page() or s == "loading" and self.who and not self.picks_itself()) and self._both()
                and now >= self.vote_at):
            todo = self._vote                          # a later page of the picker looks like nothing it knows
        elif s == "match" and self.match is not None:
            todo = self._next_in_match(now)
        elif s == "lobby":
            todo = self._to_elevator(now)
        if todo is None and now - self.touched >= (BY_TOUCH_S if layout.now.touch else KEEP_AWAKE_S):
            if not layout.now.touch or s == "match" and self.match is not None and now >= self._stays_from():
                todo = self._stay_connected            # with a finger that is only safe there: elsewhere a shop could be open, and when a match
        return todo                                    # begins that swipe can be a vote

    def _next_in_match(self, now):
        m, speed = self.match, self.bare_at is None and self.hits.get("speed")
        if self.unseen and self.counter:
            return None                                # in a moment it knows whether that is another match
        if (m.wave or m.units) and not self.counter and self.same >= SURE and self.T.find(self.frame, "naughty_or_nice"):
            self._start(self.frame)                    # only the first moments of a match have that question. So it hasn't seen the last one end
            m = self.match
        if self.cfg.get("speed", True) and speed and speed[0] == "1x" and now >= self.speed_at and lit(self.frame, speed[1]):
            if self.speed_left:
                return self._speed_up
            self.say_once("speed", NO_SPEED)
        if m.side.astray:                              # you took the mouse meanwhile
            return lambda hands, now: self._find_back(hands, m.side, self.frame)
        if not m.wave and not m.units and self.T.find(self.frame, "naughty_or_nice"):       # any other click there can be a vote, too
            m.vote_from = m.vote_from or now + VOTE_S
            m.vote_at, m.ring, m.sought = now, None, 0             # and you stand somewhere else now
            return self._naughty_or_nice if m.votes < VOTES and now >= m.vote_from else None
        if not self._see_map(now):
            if m.ring and m.view and m.heads and m.missed and not (m.units or m.stuck or m.fingered or layout.now.touch):
                return lambda hands, now: self._turn(hands, ONWARD, now, SEEKS)        # it has turned to where nothing of the path is in sight
            return self._look_around if self._is_away() and (m.fingered or m.missed >= BESIDE_IT[1]) else None
        if m.home and m.view:
            return self._turn_back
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
        away = layout.now.touch and m.got and now - m.got[-1][0] > INCOME_S           # you had something else open, or played yourself. So
        #                                                                               that wasn't because there was nothing to buy
        least = min((s.price or LIKELY for s in self._slots() if s.booster and not s.capped), default=0)
        if not m.bought or m.bought[1] != m.spent or money < least or away:
            m.bought = now, m.spent
        m.idle = now - m.bought[0]
        m.got.append((now, money + m.spent))
        while m.got[0][0] < now - INCOME_S:
            m.got.popleft()
        marked = [] if m.looked or m.turns or m.at else self._marked_spots()           # they are for the view it began with
        if not marked and not m.units:
            seeks = m.map is endless and not (m.view or m.stuck) and m.view_at < math.inf and m.sought < m.ring.looks()
            angle = self._seek(now) if seeks else self._watch(now)
            if angle != 0:                             # watching where the enemies walk
                return angle and (lambda hands, now: self._turn(hands, angle, now, *[SEEKS] * seeks))
        self._read_prices(now)
        self._tell_too_dear()
        # by touch it can happen that no unit gets into its hand for a while. Only what was red tells something about the place then
        if not m.units and not (m.view and m.map is endless) and sum(s.refused * (not layout.now.touch) + m.side.tries[k].vain
                                                                     for k, s in m.slots.items() if 0 < s.price <= money) >= NO_PLACE:
            if m.view and not self._not_this_map("nothing fits where this map has room", "it must be another one"):
                return None
            if m.turns < TURNS:
                return lambda hands, now: self._turn(hands, camera.SIDE, now, "found no place for a unit, so it turned the camera")
        to = self._where(money, now) if m.units and not m.stuck and not m.view else m.at
        if to is None:
            return None
        if to != m.at:
            return lambda hands, now: self._face(hands, to)
        slot = self._pick_slot(money, now)
        spots, good = self._spots(marked, slot) if slot else ([], 0)
        if layout.now.touch and slot and not marked and not m.units and not m.view and self._out_of_reach(spots[:1] if good else []):
            angle = self._beside_the_buttons(m.side.path())    # on a phone the path can be behind the bar at the top. No place reaches it then
            if angle:
                return lambda hands, now: self._turn(hands, angle, now)
        if slot and not good and self._hides_some(now):
            slot = None                                # there will be good ones soon
        if slot and not spots:
            self.say_once("nospot", "no free spot left on screen")
            m.side.full += 1
            m.side.tries[slot.key].cool_until, slot = now + 20, None
        ups = self.cfg.get("upgrade", True)
        spare = self._spare(money, now, {slot.key: good} if slot else {}) if ups else 0
        up = self._pick_upgrade(spare, now) if ups else None
        self.seen.weighed(self, slot, spots, good, up)
        first = slot and not slot.price and not slot.refused and not m.side.tries[slot.key].vain         # to learn its price
        # by touch each try with one that may well be at its top or hidden takes long. With money for it and for the dearest unit that is still
        # missing it is the time that is short, so they take turns then, also when only a poor place is left
        doubt = (layout.now.touch and slot and up and up.most + up.misses > 0
                 and money - up.next_cost >= slot.price == max(s.price for s in self._left()))
        if slot and (good or doubt) and (not up or first or m.turn == "place"):
            return lambda hands, now: self._place(hands, slot, spots, money, now, good)
        if up:                                         # that is better than a poor place, also if there is enough for one soon
            return lambda hands, now: self._upgrade(hands, up, money, now)
        soon = ups and (slot or layout.now.touch) and self._pick_upgrade(self._soon(money, now), now)
        if slot and not soon:
            return lambda hands, now: self._place(hands, slot, spots, money, now, good)
        angle = self._to_the_hidden(spare) if layout.now.touch and ups and not (slot or soon or m.stuck) else 0
        if angle:
            return lambda hands, now: self._aside(hands, now, angle)
        unread = self._unread(now) if ups else None
        return unread and (lambda hands, now: self._read(hands, unread, money, now))

    def _unread(self, now):
        """The first unit, if it may be one that only makes others stronger and nobody has read on its card yet whether it is. It has to know that before
        the next match begins, and in this one there may never be money for its next level."""
        m, new = self.match, lambda s: s.price in BOOSTERS_COST and not s.booster and s.says is None and s.asked < ASKS
        if m.asks >= ASKS or any(u.tried and not u.tried[-1].endswith("no card") for u in m.units):
            return None
        slots = {u.slot: self._slot(u.slot) for u in m.units}.values()
        if not all(map(new, slots)):
            return None
        for s in slots:
            if not s.asked:
                self._recall(s)
        return next((u for u in m.units if now >= u.again_at and u.side == m.at and _in_reach(u)), None) if all(map(new, slots)) else None

    def _read(self, hands, u, money, now):
        """Opens the card of that unit, without the money for its next level."""
        self.match.asks += 1
        self._upgrade(hands, u, money, now)

    def _hides_some(self, now):
        """Whether the base's bar may still be in front of the first enemies, on a phone. On a map that it knows that is all the same."""
        m = self.match
        return layout.now.touch and not m.view and m.came is not None and now - m.came < OUT_S

    def _naughty_or_nice(self, hands, now):
        """Says which of the two you are. Without that the game waits for 20 seconds, and then you are nice."""
        m, img, naughty = self.match, self._now(self.frame), bool(self.cfg.get("naughty"))
        word = img is not None and self.T.find(img, "naughty_or_nice")
        if word:
            x, y = CARDS[not naughty]
            at = round(word.x + x * word.w), round(word.y + y * word.w)
            if self._by_the_list(*at):
                return
            self._click(hands, *at)
            self.say_once("naughty", f"votes for {'naughty' if naughty else 'nice'}")
        m.votes, m.vote_from = m.votes + 1, time.monotonic() + AGAIN_VOTES_S

    def _seek(self, now):
        """The same as long as it doesn't know where on the map of Endless it is. That one is always the same, so it looks into every
        direction: by where the first enemies walk, all units would stand at the door these come in through."""
        m = self.match
        return m.ring.turns(m.facing) if m.ring.seen and self._stays_from() <= now < m.view_at else None

    def _stays_from(self):
        """From when on you stay where you are. Christmas Endless puts you somewhere else on its map when it asks its question."""
        m = self.match
        return m.vote_at + LANDED_S if m.vote_at else m.started + (LANDED_S if m.wave or m.units else ASKS_S)

    def _can_ask(self):
        """Whether Christmas Endless may be asking that question, or can still do so. A slow phone shows it later than the rest."""
        m = self.match
        return bool(m and m.endless and not (m.wave or m.units or m.map is endless and m.view))          # with that view it is the other one

    def _watch(self, now):
        """How many degrees to turn the camera (less than 0: to the left) so that it shows where the enemies walk. 0 when the
        first unit can go down, None to go on watching."""
        m, side, shape = self.match, self.match.side, self.frame.shape
        if m.view:
            turned = m.turns + (m.looked if m.view.fits >= FINE else 0) - m.around             # not those to find it. Else the view can be
            if turned >= TURNS or m.stuck or self._shows(m.view)[0]:       # wrong, and only with some of the path in sight it finds that out
                return 0
            if layout.now.touch:
                return self._clearest()
            angle = m.view.to(*m.map.middle)
            angle -= math.copysign(math.degrees(math.atan((2 * TO - 1) * camera.HALF_HIGH * shape[1] / shape[0])), angle)
            enough = self._shows(m.view.after(angle))[0]
            if not enough:                             # some way of the enemies is out of sight there
                shown = {a: self._shows(m.view.after(a)) for a in range(-180, 180, EVERY)}
                angle = max(shown, key=lambda a: (*shown[a], -abs(a)))
                enough = shown[angle][0]
            return angle if enough or abs(angle) >= LITTLE else 0
        if m.wary and not m.stuck and self._map_comes() and abs(m.began - m.facing) >= LITTLE:
            return m.began - m.facing
        first = self._told()[0].first if self._map_comes() else 0
        if first and not (m.looked or m.turns or m.stuck):                         # the map can't come up before that
            return first if now - m.started >= LANDED_S and side.heat.still else None
        beside = lambda x: not 0.2 < x < 0.8
        in_view = side.middle and not beside(m.eye.on_screen(*side.middle, shape)[0])
        if m.came is None:                             # nobody is out yet: time to find the path
            if now - m.started >= LONGEST_S:
                return 0
            if in_view or m.stuck or m.looked >= TURNS or not side.middle and not self.christmas:      # not every map has one
                return None                            # it goes on by where they walk, so that can't be a wall or a shadow
            if not m.looked and (now - m.started < LANDED_S or not side.heat.still) or not side.middle and self._awaits_map(now):
                return None                            # on a slow computer it takes longer
            return m.eye.direction(*side.middle) if side.middle else camera.SIDE
        path, (x, y) = side.path() if side.trail else (), max(_grid(0.5, 0.5), key=lambda p: side.heat.score(*p))
        if layout.now.touch and not self.christmas and not side.trail and side.middle and self._moves_on(side.drawn) >= WALKED:
            path = side.path()                         # on a phone their bars are behind the bar at the top, but they walk on the carpet
        if len(path) >= TRAIL:
            x, y = m.eye.on_screen(*np.mean(list(path), axis=0) * CELL, shape)
        clear = CLEAR / 4 if layout.now.touch and side.middle else CLEAR       # there the base's bar hides those that are far away
        if len(path) >= TRAIL or self.christmas and side.heat.score(x, y) >= clear:        # turns to them if they are close and
            angle = math.degrees(math.atan((2 * x - 1) * math.tan(math.radians(VIEW))))             # about to leave it
            return float(angle) if y > 0.5 and beside(x) and m.turns < TURNS and not self._come_in() else 0
        back = (180 - m.facing) % 360 - 180
        if m.looked and not m.turns and not m.stuck and not side.trail and side.middle is None and abs(back) > 5:
            return back                                # it hasn't found any path. Most likely it begins where the match does
        long = NOTHING_S * (3 if not self.christmas and not m.turns else 2 if side.middle else 1)
        if now - m.came < (BARRED_S if layout.now.touch and in_view else long) or self._awaits_map(now):
            return None                                # they may still have to walk to where it is in sight
        return camera.SIDE if m.turns < TURNS and not side.trail and not in_view else 0

    def _awaits_map(self, now):
        """Whether it goes on looking the way the match began, because the map of this night should come up there."""
        return now - self.match.started < AWAITED_S and self._map_comes()

    def _come_in(self):
        """Whether the enemies come nearer to the middle. A phone is so wide that it sees them while they are still beside you."""
        m, trail = self.match, self.match.side.trail
        if not layout.now.touch or len(trail) < TRAIL:
            return False
        first, last = (abs(m.eye.on_screen(*(np.array(find(trail, key=trail.get)) * CELL), self.frame.shape)[0] - 0.5) for find in (min, max))
        return last < first

    def _shows(self, view):
        """(whether enough of the good places are in sight from there, how many are). When you want the units at the entrance or the exit it goes by
        how good the best ones are, in percent: many others can be in sight where those are not."""
        m, which = self.match, self._in_sight(view)[3]
        wish = self._at_an_end()
        there = m.map.worth([], m.wave, wish) if wish else m.map.places()[2]
        here, many = there[which], endless.good(there[which])
        if m.map is endless:
            return 2 * many >= endless.good(there), many
        enough = 3 * many >= endless.good(there)
        if wish:
            many, most = (round(100 * float(np.sort(worth)[-TAKE_UP:].sum()) / TAKE_UP) for worth in (here, there))
            enough = many >= MOSTLY * most
        return bool(enough and here.max(initial=0) >= BEST
                    and m.map.shares(wish)[:, which].max(axis=1, initial=0).min() >= endless.GOOD), many                  # of every way

    def _at_an_end(self):
        """What _nearer() says when you want the units at the entrance or the exit, else 0."""
        return self._nearer() if self.match.map is not endless and self.cfg.get("place") in ("start", "end") else 0

    def _beside_the_buttons(self, path):
        """On a phone the bar at the top hides the middle of what is far away: no enemy can be seen there, and no unit can stand there. How
        many degrees to turn the camera so that more of these pieces of the path are in the picture beside the buttons. 0 if it is as good
        as it gets, or not worth a turn."""
        m, shape = self.match, self.frame.shape
        if m.looked + m.turns >= OFTEN or len(path) < TRAIL:
            return 0
        right, ahead = np.array(list(path), float).T * CELL
        ahead, (x0, y0, x1, y1) = ahead - m.eye.behind, layout.now.play

        def shown(angle):
            a = math.radians(angle)
            far = right * math.sin(a) + ahead * math.cos(a) + m.eye.behind
            x, y = m.eye.on_screen(right * math.cos(a) - ahead * math.sin(a), np.maximum(1.0, far), shape)
            fine = (far > 1) & (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
            for a0, b0, a1, b1 in layout.now.hud:
                fine &= (x < a0) | (x > a1) | (y < b0) | (y > b1)
            return int(fine.sum())
        here, best = shown(0), max(range(-ROUND, ROUND + 1, EVERY), key=lambda angle: (shown(angle), -abs(angle)))
        return best if shown(best) >= max(GAIN[0] * here, here + GAIN[1]) else 0

    def _out_of_reach(self, spots):
        """Whether the path is known, and none of these places is near enough to it for a unit that doesn't reach far."""
        path = self.match.side.path()
        if len(path) < TRAIL or not spots:
            return len(path) >= TRAIL
        there = np.stack(self.match.eye.ground(*np.array(spots, float).T, self.frame.shape), axis=1)
        return float(np.linalg.norm(np.array(list(path), float) * CELL - there[:, None], axis=2).min()) > REACH[0]

    def _moves_on(self, pieces):
        """How much has moved on these pieces of the floor, and right above them, since the enemies came out."""
        m, heat = self.match, self.match.side.heat.heat
        if heat is None or not pieces:
            return 0.0
        (h, w), on = heat.shape, np.zeros(heat.shape, np.uint8)
        x, y = m.eye.on_screen(*(np.array(list(pieces), float).T * CELL), self.frame.shape)
        fine = (x >= 0) & (x < 1) & (y >= 0) & (y < 1)
        on[(y[fine] * h).astype(int), (x[fine] * w).astype(int)] = 1
        return float(heat[cv2.dilate(on, np.ones((7, 5), np.uint8)) > 0].sum())

    def _clearest(self):
        """On a phone the buttons hide more of the map. How many degrees to turn the camera there, so that most of the good places are clear
        of them, and many for every way the enemies walk. 0 if it is as good as it gets."""
        m = self.match
        if m.looked + m.turns - m.around >= OFTEN:
            return 0
        shown = {angle: self._shows(m.view.after(angle)) for angle in range(-180, 180, EVERY)}
        bad = [angle for angle, (enough, _) in shown.items() if not enough]
        shares = None if m.endless or self._at_an_end() else m.map.shares() >= endless.GOOD      # there they all go round and come by the same places

        def good(angle):
            enough, many = shown[angle]
            if enough and shares is not None:          # many directions show about as many, but then most of them can be for one way
                many += FAIR * int(shares[:, self._in_sight(m.view.after(angle))[3]].sum(axis=1).min())
            room = min((abs((angle - one + 180) % 360 - 180) for one in bad), default=180) - EVERY
            return enough, enough and min(1.0, room / max(1.0, MISSES * abs(angle))), many, -abs(angle)
        best = max(shown, key=good)
        return best if shown[best] > shown[0] else 0

    def _turn(self, hands, angle, now, why="turned the camera to see where the enemies walk"):
        """Turns the camera before the first unit is down."""
        m, was = self.match, self.match.heads
        after, done, seeks = self._turn_by(hands, angle), now + camera.hold(angle), why is SEEKS
        had, m.sought = (m.looked, m.turns, m.came), m.sought + seeks
        m.still = m.still and not layout.now.touch     # else it takes the old view for the right one if it doesn't find the new one, and turns on
        if m.came is None:
            m.looked += not seeks
        else:
            m.turns, m.came = m.turns + (not seeks), done
        m.facing += angle
        if after is not None and not has_turned(self.frame, after, m.read_eye()):
            m.heads = was
            if layout.now.touch and (m.came is None or not why):               # the game can hang while it still loads the map
                m.facing -= angle
                hangs = now - m.started < LOADS_S and self.frame.shape == after.shape and cv2.absdiff(self.frame, after).mean() < 1
                m.unmoved += not hangs                 # else nothing moves at all, and it needs all of its turns after that
                if hangs or m.unmoved < LOST:
                    m.looked, m.turns, _ = had
            elif self._is_stuck(m):                    # it can't be turned here
                m.turns = TURNS
            else:                                      # that swipe got lost, so it does the same once more
                m.facing -= angle
                m.looked, m.turns, m.came = had
        else:
            m.unmoved = 0
            if why and (m.sought if seeks else m.looked + m.turns) == 1:
                self.log(self.name, why)
        if m.map is None and m.view_at < math.inf and not layout.now.touch:
            m.missed, m.view_at = 0, 0.0               # there may be more of the map to be seen now
        m.sides = {0: Side(walked=True)}               # nothing was tried here yet
        self.lately.clear()
        for s in m.slots.values():
            s.refused, s.cool_until = 0, 0.0
        self.next_at = done + 0.3

    def _is_stuck(self, m):
        """A turn has come to nothing. Whether the camera can't be turned here."""
        m.unmoved += 1
        m.stuck = not layout.now.touch or m.unmoved >= LOST
        if layout.now.touch and m.stuck:               # on a PC it is known why: you hold the camera's button, or lock it with Shift
            self.log(self.name, "a swipe didn't turn the camera, so it stays as it is")
        return m.stuck

    def _to_the_hidden(self, money):
        """How many degrees to turn the camera on a phone, so that a unit that is behind the game's buttons comes out beside them, or 0. A tilt by
        your finger can bring one there, and then no tap gets at it. That is only worth a turn when nobody else needs this money."""
        m, shape = self.match, self.frame.shape
        hidden = [u for u in m.units if u.side == m.at and not (u.maxed or u.misses or _in_reach(u)) and max(u.needs, u.next_cost) <= money
                  and u.again_at < math.inf]
        if not hidden or m.freed >= OFTEN:
            return 0

        def gets_at(u, angle):
            x, y = m.eye.after(u.fx, u.fy, shape, angle)
            return _in_reach(replace(u, fx=float(x), fy=float(y)))

        def many(angle):
            """How many of them it gets at, also if that swipe goes a little wrong."""
            off = OFF + MISSES * abs(angle)
            return sum(all(gets_at(u, angle + more) for more in (-off, 0, off)) for u in hidden)
        best = max((angle for angle in range(-ROUND, ROUND + 1, EVERY) if abs(angle) >= LITTLE), key=lambda angle: (many(angle), -abs(angle)))
        return best if many(best) else 0              # a shorter swipe would be hardly more than a tap

    def _aside(self, hands, now, to=0):
        """Turns the camera a little, so that something else is behind the money, or `to` so many degrees, where it gets at a unit that was behind
        the buttons. The units stay in sight."""
        m, side, why = self.match, self.match.side, "couldn't read the money there, so it turned the camera a little"
        units, m.freed = [u for u in m.units if u.side == m.at], m.freed + bool(to)
        if to:
            why = "a unit was behind the game's buttons, so it turned the camera a little"
        angle = to or math.copysign(ASIDE, m.aside or sum(u.fx - 0.5 for u in units))
        if layout.now.touch and not (m.aside or to):   # there the other way can be the better one: the base's bar hides a lot of the map

            def left(angle):
                return sum(_in_reach(replace(u, fx=x, fy=y)) for u in units for x, y in [m.eye.after(u.fx, u.fy, self.frame.shape, angle)])
            angle = max((angle, -angle), key=left)
        if not m.units:
            self._turn(hands, angle, now, why)
        else:
            img = self._turn_by(hands, angle)
            if img is None:                            # it goes back first
                side.picture, side.astray = camera.small(self.frame), True
                return
            if has_turned(self.frame, img, m.read_eye()):
                m.turns, m.unmoved = m.turns + 1, 0
                m.sides[m.at] = Side(side.walked, time.monotonic())                        # all of it is somewhere else now
                if layout.now.touch and m.view:        # units and enemies can hide so much of the path that it doesn't find that turn by itself
                    m.view = m.view.after(angle)
                self._moved(camera.Change(camera.small(self.frame), camera.small(img), m.read_eye()), m.at, layout.now.touch and m.view)
                self.lately.clear()                    # else it takes this turn for one by your finger
                if to or not m.aside:
                    self.log(self.name, why)
                for u in units:
                    if to and not u.misses and u.again_at < math.inf and _in_reach(u):
                        u.again_at = 0.0
            elif len(m.sides) == 1:
                self._is_stuck(m)
        if not to:
            m.aside, m.aside_at = m.aside + angle, time.monotonic() + ASIDE_AGAIN_S

    def _moved(self, change, at, view=None):
        """Where the units of that side are now. That is less exact than before, so where their cards are has to be seen anew. view: how the
        camera stands on the map now, if it knows that. By that it is more exact."""
        self.match.fits.clear()
        for u in self.match.units:
            if u.side == at:
                was = self._stud(u)
                u.fx, u.fy = map(float, view.on_screen(*u.stands, self.frame.shape)[:2]) if view and u.stands else change.place(u.fx, u.fy)
                if u.aims != AIMS and was > 0:           # there it looks larger or smaller, and so is the way to its head
                    larger = self._stud(u) / was
                    u.aims, u.body = (tuple((right * larger, down * larger) for right, down in aims) for aims in (u.aims, u.body))
                if not _in_reach(u):                   # maybe the next time it comes here
                    u.again_at = max(u.again_at, time.monotonic() + AGAIN_S)

    def _turn_by(self, hands, angle):
        """Turns the camera, to the right if the angle is above 0. The picture after that, or None: the game can hang just then."""
        if layout.now.touch and self.match is not None and self.frame is not None:         # a swipe that begins on a unit opens its card
            h, w = self.frame.shape[:2]
            hands.units = [(u.fx * w, u.fy * h) for u in self.match.units if u.side == self.match.at]
            hands.eye = self.match.read_eye()
        if self.match is not None and self.match.view_at < math.inf:              # it looks for itself on the map right after that
            self.match.view_at = 0.0
        if self.match is not None:
            m = self.match
            there, beside = m.heads or (m.view, 2)
            m.heads = (there.after(angle), beside + abs(angle) / WRONG_BY) if m.view and m.map is not endless and (m.ring or layout.now.touch) else None
        hands.key("RIGHT" if angle > 0 else "LEFT", camera.hold(angle))
        time.sleep(0.5 if layout.now.touch else 0.2)   # a slow phone shows the end of a swipe later
        img = self._shot()
        if layout.now.touch and img is not None and self.frame is not None and not has_turned(self.frame, img, hands.eye):
            time.sleep(0.5)                            # or later still
            img = self._shot()
        if layout.now.touch and img is not None and unit_card(img):            # there was one that it doesn't know of
            hands.key("Q")
            time.sleep(0.2)
            img = self._shot()
        if layout.now.touch and img is not None and self.match is not None and self.match.view and not self.match.fingered:
            before = self.match.view
            view = self.match.map.find(img, before.after(angle), False)
            if view and view.fits >= maps.SURER:
                hands.went(math.degrees(view.turn - before.turn))
        return img

    # ---- enemies that come from several sides
    def _where(self, money, now):
        """The side to look at now, or None to go on watching this one."""
        m, side = self.match, self.match.side
        if side.walked is None:
            here = (now - side.since) / (1 + bool(side.new))
            if len(side.new) < SEEN and (here < WATCH_S or side.looks < WATCH and here < ENOUGH_S):
                return None
            lost = self._is_lost()
            side.walked = len(side.new) >= SEEN
            if side.walked:
                self.log(self.name, "sees enemies again, so the next units go there" if lost else
                         "enemies come from another side as well, so units go there, too")
                m.round, m.losses, m.look_at = None if m.all_round else m.round, 0, now + PAST_S
        down, left = Counter(u.side for u in m.units), [s for s in self._left() if not s.booster]
        with_room = [s for s, it in m.sides.items() if it.walked and it.full < NO_PLACE]
        new = [s for s in with_room if not down[s] and m.sides[s].in_vain() < PATIENT] if left else []
        new = [s for s in new if self._pick_slot(money, now, s)] or new
        if new and (self._pick_slot(money, now, new[0]) or self._saves(new, min(left, key=lambda s: s.price), money, now)):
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

    def _saves(self, new, slot, money, now):
        """Whether it does nothing else until there is enough for the first unit on one of these other sides. Not if that takes too long. When its
        units hit the enemies there as well, a level helps, too: then it saves no longer than for one more beside them, and doesn't turn there
        only to wait."""
        m = self.match
        if self.cfg.get("upgrade", True) and self._pick_upgrade(math.inf, now, everywhere=True) and all(self._are_hit(s) for s in new):
            m.purse = None
            return m.at in new and slot.price <= self._soon(money, now, self._saves_for(slot, now))
        if m.purse and now - m.purse[0] >= SAVE_S + AGAIN_S:
            m.purse = None                             # there may be more coming in by now
        began, had = m.purse = m.purse or (now, money)
        gone = now - began
        return gone < HOPE_S or gone < SAVE_S and slot.price - money <= (money - had) / gone * (SAVE_S - gone)

    def _are_hit(self, s):
        """Whether enough of its units hit the enemies that only this side shows, somewhere on their way."""
        m, shape = self.match, self.frame.shape
        units = [m.eye.turned(*m.eye.ground(u.fx, u.fy, shape), (s - u.side) * camera.SIDE) for u in self._hitters()]
        path = [m.eye.turned(x * CELL, y * CELL, (s - at) * camera.SIDE) for at, side in m.sides.items() for x, y in side.trail]
        theirs = np.array([at == s and piece in side.new for at, side in m.sides.items() for piece in side.trail], bool)
        if not units or not theirs.any():
            return False
        path = np.array(path, float)
        close, more = np.linalg.norm(path[:, None] - path[None], axis=2) <= BELONGS, theirs
        while more.any():
            more = close[more].any(axis=0) & ~theirs
            theirs = theirs | more
        away = np.linalg.norm(np.array(units, float)[:, None] - path[None, theirs], axis=2).min(axis=1)
        return bool((away < REACH[0]).mean() >= HIT_BY)

    def _to_look_at(self, money, now):
        """The other sides if it is time to look there, one after the other to the right, or None."""
        m = self.match
        others = [s % camera.SIDES for s in range(m.at + 1, m.at + camera.SIDES)]
        others = [s for s in others if not m.walks(s)]
        if m.rounds < ROUNDS and self._is_lost():
            m.all_round = True
            return others
        if m.known and m.came is not None and now - m.came > KNOWN_S:
            known, m.known, m.all_round = {round((a - m.facing) / camera.SIDE) % camera.SIDES for a in m.known}, [], False
            return [s for s in others if s in known]
        lost = m.losses >= LOSSES and (layout.now.touch or not m.map or m.endless)      # on a night it knows, it knows where they walk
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
        looks = layout.now.touch or len(m.sides) == 1  # on a PC only at the very first turn. By touch any swipe can get lost
        if img is not None and looks and not has_turned(self.frame, img, m.read_eye()) and (not layout.now.touch or self._stands(img)):
            self._is_stuck(m)
            return
        m.at, m.unmoved = to, 0
        if m.round and to in m.round:
            m.round.remove(to)
        side = m.sides.setdefault(to, Side())
        if not side.walked:
            side.walked, side.looks, side.new = None, 0, set()
        side.since, side.heat.prev, side.bars = time.monotonic(), None, None
        if side.picture is not None:
            side.astray = True
            self._find_back(hands, side, img)

    def _stands(self, img):
        """Whether the camera stands there as it does on the last picture. In the dark two directions can look alike, and with much open at its edges."""
        before, was, self.frame = self._sight(), self.frame, img
        now, self.frame = self._sight(), was
        return now.stays(before)

    def touched_by_you(self, since):
        """On a phone: your finger is on the game since then. It may have turned the camera, so afterwards it looks where its units are
        now. On a map it knows, the map tells."""
        m = self.match
        if not layout.now.touch:                       # only its window was in front. The next look finds out whether the camera has moved
            if m is not None and m.view and m.units:
                m.used, m.view_at = True, 0.0
            return
        if m is not None:
            m.joined = True                            # and you may have placed units yourself that it doesn't know
        if m is not None and (m.map or self.plays) and m.view_at < math.inf:       # so a view that doesn't fit any more isn't kept
            if m.view and not m.fingered:
                old = [picture for when, _, picture in self.lately if when < since - BEFORE_S]
                m.before = camera.small(old[-1]) if old else None
                self.lately.clear()
            if m.around and not m.map:                 # it was looking round for the map, and hasn't seen where they walk by that
                m.looked = m.turns = 0
            m.still, m.fingered, m.missed, m.around, m.view_at, m.nearly = False, True, 0, 0, 0.0, []
        if m is None or self.screen not in ("match", "none") or m.view or not self._knows_where():                 # none: you press START just now
            return
        old = [(when, picture) for when, at, picture in self.lately if when < since and at == m.at]
        if old:                                        # right after a turn of its own none is that old, and then the oldest has to do
            old = [one for one in old if one[0] < since - BEFORE_S] or old[:1]
            m.side.picture, m.side.astray, m.side.finger = camera.small(old[-1][1]), True, True
            m.side.trail = {piece: when for piece, when in m.side.trail.items() if when < since}       # the others were seen somewhere else
        self.lately.clear()

    def _knows_where(self):
        """On a phone: whether it knows how the camera stands, and where its units or the enemies are then."""
        m = self.match
        return m.still and not m.fingered and not m.home if m.view else bool(m.units or m.side.trail) and not m.side.astray

    def _find_back(self, hands, side, img):
        """It never comes back to exactly the same direction. Gets closer, and finds out where the units are now. After your finger has
        moved the camera, on a phone, it looks all the way round: that can turn it anywhere. And a tilt alone is no turn, although some of
        the picture moves as if it were one."""
        finger, eye = side.finger, self.match.read_eye()

        def since(img):
            change = camera.Change(side.picture, camera.small(img), eye, finger)
            if finger and change.angle and change.share < camera.TURNED:
                change.angle = None
            return change
        for angle in DRAGGED if finger else ASTRAY:
            img = self._turn_by(hands, angle) if angle else img
            if img is None or self._is_over(img):      # without a picture it goes on here the next time
                return
            change = since(img)
            if change.angle is not None or finger and self._same_floor(change):
                break
        for _ in range(2):
            if change.angle is None or abs(change.angle) < OFF:
                break
            img = self._turn_by(hands, -change.angle)
            if img is None:
                return
            change = since(img)
        if finger and change.angle is None and change.floor is None:
            self._lost_sight()
        else:
            self._moved(change, self.match.at)
        if finger:                                     # a finger tilts the camera as well. And where it couldn't turn back, all it knew
            down = camera.tilt(camera.upright(img))    # about the floor is somewhere else now
            eye = self.match.eye
            self._set_eye(replace(eye, down=down) if down else eye, turned=change.angle is None)
        side.astray = side.finger = False

    def _same_floor(self, change):
        """Whether the floor tells where its units are now, or where the enemies walk if it has none, and most of that is in the picture."""
        m = self.match
        there = [change.place(u.fx, u.fy) for u in m.units if u.side == m.at] if m.units else [
            change.place(*map(float, m.eye.on_screen(x * CELL, y * CELL, self.frame.shape))) for x, y in m.side.trail]
        return change.floor is not None and len(change.at) >= SAME_FLOOR and 2 * sum(0.05 < x < 0.95 and 0.1 < y < 0.95 for x, y in there) >= len(there)

    def _is_away(self):
        """On a phone: whether the path of a map that it knows may only be out of sight, because your finger has turned the camera. If it hasn't
        seen that map yet, the votes tell which one it is. But where it sees some path or enemies, it goes by those then: you may have walked.
        At the beginning of a match the camera can look beside the path as well, on phones up to 70 degrees further than on a PC."""
        m, night = self.match, (self.christmas, *(self.plays or ()))
        told = not m.map and self._told()
        if not m.fingered:
            begins = m.missed >= BESIDE_IT[0] and m.side.heat.still and night != self.nowhere
            return bool(layout.now.touch and told and (m.around or begins) and m.around < camera.SIDES
                        and not (m.units or m.side.trail or m.stuck))
        sees = m.units or m.turns or m.looked or m.side.middle or m.side.trail
        return m.around < len(DRAGGED) - 1 and bool(m.view or told and not sees)

    def _look_around(self, hands, now):
        """Nothing of the path is in sight. Turns the camera on, so that the next look can find that."""
        m = self.match
        m.around += 1
        if not m.fingered:
            if m.facing > camera.SIDE:                 # it has turned all round, or nearly. The game may have changed the map
                self.nowhere = self.christmas, *self.plays
            one = self._told()[0]
            _, view, _ = maps.nearest(self.frame, [one], camera.tilt(sum(m.upright.values())) if m.upright else None)[0]
            self.log(self.name, f"can't see the path of {one.name}, so it turns the camera{self._fits(view)}")
            had = m.looked + m.turns
            self._turn(hands, camera.SIDE, now, None)
            m.around -= m.looked + m.turns == had
            m.missed, m.view_at = 0, 0.0
            return
        self._turn_by(hands, DRAGGED[m.around])
        m.view_at = 0.0
        if not m.view:                                 # what it has seen of the floor was somewhere else
            m.sides, m.missed = {0: Side(walked=True)}, 0

    def _walked_away(self, now):
        """Nowhere is the path where the map has it, seen from here. So it goes on like on a map that it doesn't know, on a phone."""
        m, down = self.match, camera.tilt(camera.upright(self.frame))
        m.view, m.view_at, m.home, m.around = None, m.view_at if m.map else math.inf, None, m.around + 1
        m.sides[m.at] = Side(True, now)                # all of it is somewhere else now
        self._set_eye(camera.Eye(down or m.eye.down, m.eye.back) if down or m.read_eye() else m.eye)     # you stand on the floor there
        if m.units:
            self._lost_sight()

    def _turn_back(self, hands, now):
        """To where the camera looked before your finger turned it: its units are there."""
        m = self.match
        self.say_once("dragged", "you have turned the camera, so it turned it back to its units")
        self._turn_by(hands, m.view.turn_to(m.home))
        m.around += 1
        if m.around > 2:                               # it doesn't get there
            m.home = None
        m.still, m.view_at = False, 0.0

    def _lost_sight(self):
        """It can't tell where the camera looks now, so it can't find the units it has placed so far. It leaves them alone, and goes on. More
        units only go to where it sees enemies: first it watches this side, then the others."""
        m = self.match
        if m.units:
            self.say_once("turned", "you moved the camera and it can't tell how, so it can't upgrade the units it has placed so far")
        for u in m.units:
            u.again_at = math.inf
        m.sides, m.round, m.rounds = {s: Side(since=time.monotonic()) for s in m.sides}, None, 0

    def _is_lost(self):
        """Whether it hasn't seen any enemies since then."""
        return not any(side.walked for side in self.match.sides.values())

    def _time_to_sell(self, now):
        """True once an Endless run has reached the wave you end it at. From then on nothing is placed any more. While the run
        goes on, it looks for units that are left again and again, but less and less often."""
        m, at = self.match, self.cfg.get("endless_end", 0)
        if not at or not m.endless or m.wave < at:
            return False
        if m.to_sell is None:
            self.log(self.name, f"Endless wave {m.wave}: selling every unit, so the run ends and a new one can start")
            cash = [*m.cash][-6:]
            m.earns = max(((then - had) / (t - s) for (s, had), (t, then) in zip(cash, cash[1:]) if t > s), default=0)
        if not m.to_sell and now >= m.sell_at:
            m.to_sell = self._sell_points()
        return True

    # ------------------------------------------------------------ doing (window in front)
    def act(self, hands, now):
        """Does the step wants_hands() came up with."""
        self.fresh, hands.tells = False, self._did
        # nothing behind those reacts, and in the lobby there are neither units nor cards
        hands.over = over = layout.now.touch and (self.screen in ("end", "error", "lobby") or "popup" in self.hits)
        if not hands.focus(self.win.hwnd):
            if self.came_up == "due":                  # that was only to see all of a page. Once is enough: it goes on with what it sees
                self.came_up = True
            if self.behind_at is None or now - self.behind > FRONT_S:          # else that one was an hour ago, and this is a new one
                self.behind_at = now
            self.behind, who = now, system.front_program()
            self.say_once("front", f"couldn't bring the window to the front: {who or 'the lock screen or a question from the system'} "
                                   "stays there, so it keeps trying")
            if self.screen == "end" and self.last is not None:
                self.last.held = f"{who or 'The lock screen or a question from the system'} is in front of this one, and Windows doesn't let it come back"
            self.next_at = now + (1 if self.screen == "end" else 3)
            self._opens_later(now)
            return
        self.said.discard("front")
        self.behind_at = None
        since = self.touched
        if self.todo != self._come_forward:            # that is no input
            self.touched, self.got = now, None         # from here on it no longer looks as it did
            self.peeks = 0 if self.asks < 2 else self.peeks          # an end screen that takes no YES is nothing new
        if self.cut_short and not over:
            hands.key("Q")                             # a unit may still be in hand, or a card open
        self.cut_short, left = True, over and self.cut_short       # behind a box of Roblox's that is still there when the box is gone
        hands.asked = self._can_ask()
        self.todo(hands, now)
        self.cut_short = left
        if layout.now.touch and not (hands.diary and hands.diary[-1][0] >= now):
            self.touched = since                       # nothing was tapped: a unit only waits for the one in front of it
        if layout.now.touch and hands.stays:
            (_, _, w, h), (x0, y0, x1, y1) = self.win.client_rect(), hands.stays                  # maybe it only looks like one
            self.say_once("stays", "the card of a unit doesn't close, so it goes on beside that. "
                                   f"It is from {x0 / w:.2f} {y0 / h:.2f} to {x1 / w:.2f} {y1 / h:.2f}")

    def _shot(self):
        """A picture of its window in the middle of a step, or None. When the night is over in it, the step ends right there: Play Again is
        gone after ten seconds, and with a card open a slow computer was still busy with that one for nine of them. It also ends when the picture has
        another shape than the one it goes by: the window was made larger or smaller, or the phone was turned."""
        img = self._grab()
        if img is not None and (img.shape != self.frame.shape or self.screen == "match" and is_over(img)):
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
        """Whether something small of another program is on top of that place, or Roblox's list of players, or the Unit Manager. It can stay there for
        hours, so what a click there is for has to wait, and the rest goes on. When all of the window is covered, everything waits."""
        h, w = self.frame.shape[:2]
        return self._by_the_list(x, y) or self._by_the_manager(x, y) or self._hidden(hands, [(x, y)])[0] and not all(self._hidden(hands, [(int(a * w), int(b * h)) for a, b in _grid(0.5, 0.5)]))

    def _open(self, hands, now):
        """The window was minimized, and act() just brought it back."""
        self.log(self.name, "opened the minimized window again")
        self._opens_later(now)
        self.came_at = now                             # the runner has a look at it right away, while it is in front
        hands.notices()

    def _opens_later(self, now):
        """When it may open a minimized window again. Play Again doesn't wait for that long. But if you minimize it once more, you want that."""
        soon = self.opened < OPENS_SOON and self._may_be_over(now)
        self.open_at, self.opened = now + (UNDER_S if soon else OPEN_COOL_S), self.opened + soon

    def _come_forward(self, hands, now):
        """Others lay over the window, so there was no new picture of it. act() has just brought it to the front, and that is all."""
        self.came_at, self.peeks = now, self.peeks + 1
        hands.notices()

    def _stay_connected(self, hands, now):
        hands.key("SIGN" if layout.now.touch else "Q")               # lets go of nothing: just a sign of life

    def _close_popup(self, hands, now):
        self._click(hands, *self.hits["popup"].center)
        if not self.closes:
            self.log(self.name, "closed one of Roblox's pop-ups")
        self.closes += 1
        self.next_at = now + 1.0
        self.close_at = now + LATER_S if self.closes >= CLOSES else 0.0

    def _list_in_front(self, screen, now):
        """Whether it closes Roblox's list of players now. That can lie over units and nights, and a click on a name there opens the page of that
        player: the game is behind it then, and one of its buttons buys things. In the lobby it can be so long that the way isn't found."""
        if layout.now.touch or screen not in ("match", "choose", "lobby"):
            return False
        self.listed = min(self.listed + 1, LISTED) if list_open(self.frame, system.zoom(self.win)) else max(self.listed - 1, 0)
        if now >= self.shut_at + (LATER_S if self.listed else REOPENS_S):
            self.shuts = 0
        if self.shuts >= SHUTS and self.listed == LISTED and now >= self.shut_at:
            self.say_once("list stays", "Roblox's list of players stays open at the top right, so it leaves alone what is behind it. The Tab key "
                                        "closes it")
        acts = (self.match is not None if screen == "match" else self.on_its_way() if screen == "lobby" else
                self.picks_itself() or self._knows_page() and self._both())
        return bool(acts) and self.listed > 1 and self.shuts < SHUTS and now >= self.shut_at

    def _shut_list(self, hands, now):
        at = tuple(round(v * system.zoom(self.win)) for v in LIST_X)
        at = self.frame.shape[1] - at[0], at[1]
        if not self._hidden(hands, [at])[0]:
            self._click(hands, *at)
            self.say_once("list", "closes Roblox's list of players when it is open, so that no click can go to a name in it")
        self.shuts, self.shut_at, self.next_at = self.shuts + 1, now + SHUT_S, now + 0.4

    def _manager_in_front(self, screen, now):
        """Whether it closes the Unit Manager now. That covers a third of the map, and a click meant for a unit could sell all of them there."""
        self.managed = manager(self.frame) if screen == "match" and self.match is not None else None
        if now >= self.manage_at + (LATER_S if self.managed else REOPENS_S):
            self.manages = 0
        if not self.managed or layout.now.touch or now < self.manage_at:
            return False
        if self.manages >= SHUTS:
            self.say_once("manager stays", "the Unit Manager stays open at the right, so it leaves alone what is behind it. The F key closes it")
        return self.manages < SHUTS

    def _shut_manager(self, hands, now):
        hands.key("F")
        self.say_once("manager", "closes the Unit Manager when it is open: it covers a part of the map, and a click could hit Sell All there")
        self.manages, self.manage_at, self.next_at = self.manages + 1, now + SHUT_S, now + 0.4

    def _by_the_manager(self, x, y):
        """Whether a click there would hit the Unit Manager."""
        if not self.managed:
            return False
        x0, y0, x1, y1 = manager_place(self.managed, self.frame.shape)
        return x0 <= x <= x1 and y0 <= y <= y1

    def _by_the_list(self, x, y):
        """Whether a click there can hit a name in Roblox's list of players."""
        if not self.listed:
            return False
        wide, high = (v * system.zoom(self.win) for v in LIST)
        return x >= self.frame.shape[1] - wide and y < high

    def _stays_out(self):
        """Why it doesn't press Reconnect on Roblox's error message, or None."""
        number = self.hits.get("number")
        if number in ELSEWHERE:
            return "this account was opened somewhere else, so it stays out. To let it play again, press Reconnect yourself"
        if number == OLD:
            return ("Roblox has an update, and the game only lets the new version in (error 280). " +
                    ("Update it in the Play Store, then join the game again" if layout.now.touch else
                     "Close this window and join the game again, Roblox updates itself then"))
        if (not self.hits.get("button") and time.monotonic() - self.reconnect_at < ASKED_S
                and (number == self.pressed or layout.now.touch and number not in (*OUT, MOVING[0]))):      # by touch, that one only has an OK
            return None                                # Roblox is at it. Until that is over its box stays there, with a grey button
        if number in MOVING and self.hits.get("button") is None:
            return f"Roblox couldn't move this account to its next server (error {number}). That's no ban, just join again"
        if number in SHUT:
            return f"Roblox doesn't let this account back onto that server (error {number}). That's no ban, just join the game again"
        if number in OUT or self.hits.get("button") is None:
            return (f"the game has thrown this account out (error {number}). {'It' if layout.now.touch else 'Its window'} says why, and most "
                    "often you can just join again")
        if not self.cfg.get("reconnect", True) and not (layout.now.touch and number == LOW_MEMORY):
            return f"lost the connection (error {number}). Reconnect is switched off in Settings, so it stays out"

    def _reconnect(self, hands, now):
        self._click(hands, *self.hits["button"].center)
        if self.reconnects:
            low = layout.now.touch and self.hits["number"] == LOW_MEMORY         # only there it presses the other button then
            self.log(self.name, "Roblox says that this phone is low on memory, pressed Keep Playing" if low else
                     f"lost the connection (error {self.hits['number']}), pressed Reconnect")
        self.reconnects, self.reconnect_at, self.pressed = max(0, self.reconnects - 1), now, self.hits["number"]

    def _needs_yes(self, img, now):
        count = again_count(img) if self.asks and self.count is not None else None
        # one more than before: the game waits for the others now, and a second click could take it back
        state = "counted" if count is not None and not is_same_count(count, self.count) else yes_state(img)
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
            else:
                self._counts(self.hits.get("you_lost") or layout.now.touch and self.ended)
        self.count = self.count if self.asks else again_count(self.frame)
        self._click(hands, *self.hits["yes"].center)
        self.yes_at, self.asks, self.waits = now, self.asks + 1, now
        if self.last is not None:
            self.last.late = self.last.late if self.last.asked else now - self.since
            self.last.asked += 1

    def _counts(self, lost, again=True):
        if not lost and self.last is not None and self.last.wave is None and not self.last.units:
            # on its way to another server the game can pass for a match that has begun, and this is still the end of the one before
            self.log(self.name, "an end screen, but it saw no wave of that match and placed no unit: that isn't counted as a win")
        else:
            self._count("losses" if lost else "wins", again)

    def _count(self, how, again=True):
        s, m = self.stats, self.last
        if m is not None and m.endless:                # a run always ends in a loss, so its wave is what counts
            s["runs"] += 1
            s["best_wave"] = max(s["best_wave"], m.wave)
            self.log(self.name, f"Endless ended at wave {m.wave}{', playing again' * again} (run {s['runs']}). {self._went(m)}")
        else:
            s[how] += 1
            s["lost_in_a_row"] = s["lost_in_a_row"] + 1 if how == "losses" else 0
            self.log(self.name, f"{'lost' if how == 'losses' else 'won'}{', playing again' * again} ({s['wins']} won, {s['losses']} lost)"
                     + (f". {self._went(m)}" if m is not None else "")
                     + (', and "Upgrade units" is off in Settings' if how == "losses" and not self.cfg.get("upgrade", True) else ""))
            if m is not None:
                self._comes_nearer(m, how == "wins")

    @staticmethod
    def _went(m):
        """How that match went, as far as it knows."""
        wave = m.total and m.wave is not None and f"Wave {m.wave} of {m.total}"
        units = f"{len(m.units)} unit" + "s" * (len(m.units) != 1)
        health = m.health is not None and f"{m.health:.0%} health"
        lost = [f"{much:.0f} s lost {why}" for why, much in m.waited.items() if much >= LOST_S]
        return ", ".join(part for part in (wave, units, health, m.money is not None and f"${m.money:,} left", *lost, not m.units and m.why_none()) if part)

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
        given_up = sum(self.picker.clicks.values()) >= CLICKS            # it was going back and forth, and no window is to blame for that
        if self.picker.failed and not self.picker.tries and not given_up and self._is_covered((0.25, 0.2, 0.9, 0.9)):
            self.say_once("pick", "another app is in front of the nights, so it waits until that is gone")
            self.before, self.picker = self.picker, None                   # by touch only: it has clicked nothing, and goes on right after that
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
                other = self.picker.step and self.picker.step[0] in ("game", "level", "night", "missing")          # else another one doesn't help
                self.say_once("pick", self.picker.failed + (
                    " Close Roblox and open it again" if self.picker.failed == BARE else
                    " Pick a night yourself: it remembers that one, difficulty too" if not layout.now.touch else
                    " Choose another night in the app" if other else " Pick it in the game yourself, then it goes on. It tries again in 5 minutes, too"))
        return self._click_on_page if at and not self._by_the_list(*at) else None

    def _came_late(self):
        """Whether the page it couldn't read has its games now. They can come up long after the title, or something was in front of them. Not
        when you have clicked there meanwhile."""
        p = self.picker
        return bool(p and p.failed in (UNREAD, BARE) and not p.page.games and not p.clicks and self.who != "you"
                    and read(self.frame, self._title(), p.games).games)

    def _is_covered(self, part, least=0.02):
        """On a phone: whether a window of another app lies over that part of the picture (as fractions). Not a small bubble."""
        (h, w), (x0, y0, x1, y1) = self.frame.shape[:2], part
        over = [(min(c, x1 * w) - max(a, x0 * w), min(d, y1 * h) - max(b, y0 * h)) for a, b, c, d in layout.others_on(self.frame) or ()]
        return sum(wide * high for wide, high in over if wide > 0 and high > 0) >= least * w * h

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
        at = int(step[0] * w), int(step[1] * h)
        if self._by_the_list(*at):
            self.next_at = now + 1
            return
        self._click(hands, *at)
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
        """What to click to find every unit: (side, unit, how far from its spot, how long to wait for its card). First the ones placed there:
        each where it can be seen best then (None), beginning with those in front, because they hide others, and after that side by side and several
        times over. Then the floor for those put down by hand: all over it the first time, and after that on one side at a time, with half as many
        places."""
        m = self.match
        sides = [m.at] + [s for s in m.sides if s != m.at and any(u.side == s for u in m.units)]
        points = [(s, u, None, CARD_S) for s in sides for u in sorted(m.units, key=lambda u: -u.fy) if u.side == s]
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
        if m.fixed is None:
            m.fixed = self._fixed(hands)
        while m.to_sell and time.monotonic() - began < HURRY_S:
            side, u, place, seconds = m.to_sell[0]
            if side != m.at and not m.stuck:
                m.others, m.fixed = [], None
                return self._face(hands, side)
            if place is None:
                place = u.aimed(0, 0, self._stud(u))
                place = self._past_others(u, *place) or place
                m.to_sell[0] = side, u, place, seconds   # who stands there is in front of nobody else: so a second click has to go there, too
            right, down = place
            at = int((u.fx + right) * w), int((u.fy + down) * h)
            if side != m.at or not _in_reach(u) or self._in_the_way(hands, *at):
                m.to_sell.pop(0)
                continue
            if not u.slot and m.told is None and (m.units or m.sold):       # those were all it has placed itself
                again = m.units and m.theirs + m.deaf  # what stood in front of the ones that are left may be gone by now
                self._tell_sold("Now it tries those once more" if again else "Now it looks for more all over the floor")
                if again:
                    m.to_sell = self._sell_points()
                    m.doubted.clear()
                    continue
            self._click(hands, *at)
            last = len(m.to_sell) == 1 or time.monotonic() - began >= HURRY_S - QUICK_S
            slow = self.aside or m.searches and not self.cards         # then the next click would close it before it was seen
            seconds = CARD_S if last or slow else seconds
            card, img = self._card(True, seconds)
            came = self._sells_unseen(hands, u, at, img) if card is None else ""
            if came == "a card":                       # it has only opened late
                card, img = self._card(True, CARD_S)
            m.saw = f"at {at[0] / w:.2f} {at[1] / h:.2f}, " + ("no card" if card is None else "")
            if card is None:
                if came == "money":
                    m.saw += ", sold with X all the same"
                    if self._there(at):                # one that stood in front of that one, or stands behind it
                        continue
                place = m.to_sell.pop(0)
                quick = [*quick, place][-3:] if seconds < CARD_S else []
                continue
            letters, sold = owner(img, card), m.sold
            mine, name = self._whose(letters, bool(m.searches)), name_in(letters, False)
            met = not mine and not card.aside and any(math.dist(_place(card), place) < SAME_CARD for place in m.others)
            tries = name if self.mine or not u.slot else (name, id(u))
            doubt = mine is False and tries not in m.doubted and self._may_be_its(letters, u)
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
                    m.doubted.add(tries)
        if not m.to_sell:
            found, m.others, m.fixed = m.sold - m.had, [], None
            m.pause = SEARCH_S if found or not m.pause else min(SEARCH_MAX_S, 2 * m.pause)
            m.searches, m.had, m.sell_at = m.searches + 1, m.sold, now + m.pause
            m.sales.clear()
            m.doubted.clear()
            if m.searches == 1 or m.sold != m.told:
                self._tell_sold("If it goes on, units of other players hold it, and it looks again later")
        self.next_at = now + 0.2

    def _sells_unseen(self, hands, u, at, img):
        """X without a card. The one above a unit that stands far back opens behind the wave and what the base has left, so nothing shows whether the
        click has opened it. X sells that unit all the same, and does nothing where none is open or where it belongs to somebody else. By touch there
        is no such key. Returns "money" when that came in for a unit, "a card" when one is there by now, or "" when nothing tells anything."""
        m, (h, w) = self.match, self.frame.shape[:2]
        spot, place = (u.fx, u.fy) if u.slot else (at[0] / w, at[1] / h), (at[0] / w, at[1] / h)
        beside, below = OUT_OF_SIGHT
        hides = [(x0 - beside, 0, x1 + beside, y1 + below) for x0, _, x1, y1 in layout.now.hides]
        if layout.now.touch or self.aside or not layout.inside(*spot, hides) or self.chat_open and self._by_the_chat(place):
            return ""
        had, last = self.money.read(img) if img is not None else None, [None]

        def nothing():
            last[0] = self._shot()
            return last[0] is not None and self._read_card(last[0]) is None
        if not hands.sell(nothing):
            return "a card" if last[0] is not None else ""
        m.blindly += 1
        if self._by_the_chat(place) and self._typed(hands, last[0]):
            return ""
        came = self._comes_of_it(had, self._brings(u, at), CARD_S if u.slot else QUICK_S)
        if came == "money":
            m.brought += 1
            self._sold(at)
        return came

    def _brings(self, u, at, sure=False):
        """How much has to come in at once, so that a unit there was surely sold, or 0 if it can't know that. sure: also 0 when the half that the
        game gives back for that unit is less than this."""
        prices = [s.price for s in self.match.slots.values() if s.price]
        costs = [self._slot(o.slot).price + sum(o.paid) for o in (u, *self._there(at)) if o.slot] or [min(prices, default=0)]
        cost, rush = min(costs), RUSH_S * self.match.earns
        return max(BRINGS * cost, rush) if cost and not (sure and rush >= cost / 2) else 0

    def _comes_of_it(self, had, least, seconds):
        """Whether there is so much more money than before within that time ("money"), or a card ("a card"), or neither ("")."""
        knows = had is not None and least > 0
        for _ in range(layout.now.looks_in(seconds if knows else QUICK_S)):
            time.sleep(0.1)
            img = self._shot()
            money = self.money.read(img) if knows and img is not None else None
            if money is not None and money - had >= least:
                return "money"
            if self._read_card(img) is not None:
                return "a card"
        return ""

    def _fixed(self, hands):
        """Where something looks like a card above a unit while none is open. With that in the picture no card would ever seem to close."""
        if self._read_card(self._shot()) is None:
            return ()
        hands.key("Q")
        card = self._card(False, SOLD_S)[0]
        return () if card is None or card.aside else (card.buttons[1:4:2],)

    def _may_be_its(self, letters, u):
        """Whether a unit is worth a try although another name stands on its card. What it is called can be wrong in the log, or read wrong. So as
        long as nothing has proven that, it tries once where it has placed each of its units: not only one of them, because when one is gone that
        had the same kind behind it, it seems to be still there. And when some of its own are left after all, that may have been proven wrong."""
        if self.match.told is not None:
            return bool(self.match.units)
        return bool(u.slot) and not self.mine and not any(is_name(letters, o.mine or o.name) for o in self.others())

    def _tell_sold(self, then):
        m = self.match
        m.told = m.sold
        self.log(self.name, f"sold {m.sold} units in this run, {len(m.units)} of those it has placed are left. {m.theirs} cards belonged "
                            f"to other players, {m.deaf} didn't react. {then}")

    def _sell_it(self, hands, card, img, mine, at):
        """Sells the unit whose card is open. The card closes at once, also when the game then refuses, so that proves nothing: the unit
        is gone when the money for it comes back, or else when a click there doesn't open the same card again. mine: whether it surely is
        its own. One that it has placed itself gets both ways once also where no name says so: X first, and then a click on Sell."""
        m, u, by = self.match, self.match.to_sell[0][1], []
        for tried in range(SELL_TRIES if mine else 2 if u.slot and card.sell else 1):
            had = self.money.read(img) if img is not None and not tried else None
            closed = self._closes(hands, card, button=bool(card.sell) and (tried % 2 == 1) != m.button)
            if not closed:
                break
            by.append(closed)
            brings = self._brings(u, at, sure=True) if had is not None else 0
            paid = brings and self._comes_of_it(had, brings, VANISH_S) == "money"
            if not brings:
                time.sleep(VANISH_S)
            again, gone = (None, True) if paid else self._opens_again(hands, card, img, mine, at)
            if not again:
                m.button = closed == "Sell"            # what has worked comes first from now on
                name, here = self.mine or self.name, (m.at, at)
                m.sales[here] += 1
                often = m.sales[here] >= (SELL_TRIES if mine or paid else SEEMS_SOLD)
                if gone and (not paid or self._whose(owner(img, card), False)):      # a wave can pay at the same moment, so that teaches no new name
                    self._is_own(owner(img, card))
                if gone or not card.aside:
                    self._sold(at)
                elif often:                            # it is still there, and only looks different every time
                    m.theirs += 1
                if (self.mine or self.name) != name:   # so what is left of its own may have seemed to be somebody else's
                    m.to_sell = self._sell_points()
                elif often or again is None and not (paid and (self._there(at) or not u.slot)):
                    m.to_sell.pop(0)                   # else the place is the next one again, because units stand behind each other
                return
        m.theirs, m.deaf = m.theirs + (bool(closed) and not mine), m.deaf + (not closed or bool(mine))
        if not closed or mine:
            how = " and after ".join(dict.fromkeys(f"a {'tap' if layout.now.touch else 'click'} on Sell" if way == "Sell" else way for way in by))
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
        if layout.now.touch:
            return self._taps_sell(hands, card)
        did, but = [], ""
        for way in ("Sell", "X") if button else ("X", "Sell"):
            closed = None
            if way == "X":
                if hands.sell(lambda: self._is_open(card)):
                    did.append(way)
                    closed = self._card(False)[0] is None
            elif not card.sell:
                but = ", and its Sell button is out of the picture"
            elif not self._is_open(card):
                but = ", and then it was somewhere else"
            elif self._in_the_way(hands, *card.sell):
                but = ", and something of another program is on top of its Sell button"
            else:
                h, w = self.frame.shape[:2]
                did.append(f"a click on Sell at {card.sell[0] / w:.2f} {card.sell[1] / h:.2f}")
                self._click(hands, *card.sell)
                closed = self._card(False, SOLD_S)[0] is None
            if closed:
                return way
            if closed is None and did and self._card(False)[0] is None:
                return "X" if way == "Sell" else "Sell"          # the other one has closed it, that only took longer
        self.stays = "its card stayed open after " + " and after ".join(did) + but if did else "its card wasn't at the same place any more"
        return None

    def _taps_sell(self, hands, card):
        """The same by touch: there is no key for it, only the button."""
        if not card.sell:
            self.stays = "its Sell button is out of the picture"
        elif not hands.sell(lambda: self._is_open(card)):
            self.stays = "its card wasn't at the same place any more, or something was on top of its Sell button"
        elif self._card(False, SOLD_S)[0] is not None:
            self.stays = "its card stayed open after a tap on Sell"
        else:
            return "Sell"
        return None

    def _is_open(self, card):
        """Whether that card is still there."""
        now = self._read_card(self._shot())
        return now is not None and math.dist(_place(now), _place(card)) < SAME_CARD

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
            return math.dist(_place(card), _place(was)) >= SAME_CARD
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
        known, new = is_name(letters, name), name_in(letters, not layout.now.touch)      # there no log tells it
        if known:
            self.mine = name
        elif new and (known is False or " " in name):  # it is still called Account 1, say
            self.paid[new] += 1
            if self.paid[new] > 1:
                self.mine = new

    def _read_card(self, img):
        """The open card of a unit, or None. What is written on it doesn't count any more once that was wrong."""
        card = unit_card(img, self.match and self.match.fixed or ()) if img is not None else None
        return replace(card, most=False, price=0) if card is not None and self.misread and not card.exact else card

    def _is_in_front(self, card, u):
        """Whether that is the card of another one of its units, that stands in front of this one. A card at the side of the screen can't
        tell. And it only counts between kinds of units of which a card was where it has to be for the unit that was clicked, in this
        match: how far above a unit its card is can differ from one kind to the next, and with how the camera looks down."""
        if card is None or card.aside or not card.buttons:
            return False
        m, off = self.match, lambda o: self._off(card, o)
        if off(u) < 1:                                   # it is 0.5 off at most
            m.fits.add(u.slot)
            self._note_back(card, u)

        def its(o):                                      # no kind has it to the left or the right of a unit
            return {u.slot, o.slot} <= m.fits or u.slot in m.fits and off(u) > 2 or self._off(card, u, 0) > 1 and off(o) < 0.5
        return any(o.side == u.side and off(o) < min(1, off(u) - 0.8) and its(o) for o in m.units)

    def _off(self, card, u, up=1):
        """How many studs away from that unit the place is that a card above a unit belongs to. up: 0 is only how far to the left or right."""
        (h, w), (_, x, _, y, wide, high) = self.frame.shape[:2], card.buttons
        stud = wide / BUTTON_WIDE
        return math.hypot(u.fx * w - x - wide / 2 - UNDER[0] * stud, up * (u.fy * h - y - high / 2 - UNDER[1] * stud)) / stud

    def _note_back(self, card, u):
        """How far behind you the camera is can't be seen on a map that it doesn't know. But a card is as large as things are where its unit stands."""
        eye, (h, _), stud = self.match.eye, self.frame.shape[:2], card.buttons[4] / BUTTON_WIDE / CARD_STUD
        high = float(eye.stud(u.fy)) * h / stud * eye.high
        self.match.backs.append(min(max((high - camera.HEAD) / eye.sin, FAR_BACK[0]), FAR_BACK[1]))

    def _is_above(self, card, u):
        """Whether that card is where one of this unit has to be, and none of another one of its units."""
        return not card.aside and bool(card.buttons) and self._off(card, u) < 1 and not any(
            o is not u and o.side == u.side and self._off(card, o) < 1.5 for o in self.match.units)

    def _card(self, wanted, seconds=CARD_S):
        """Waits a moment for a unit's card to open (or to close). The card or None, and the last picture. At the side of the screen
        it may slide in, so there it has to be at the same place twice."""
        looks, more, before = layout.now.looks_in(seconds), SLIDES, None
        while looks:
            time.sleep(0.1)
            img = self._shot()
            card = self._read_card(img)
            if (card is not None) == wanted:
                still = wanted and before is not None and _place(before) == _place(card)      # its Sell button may still be outside
                if not wanted or not card.aside or still or layout.now.touch and card.sell == self.rests:
                    self.rests = card.sell if still else self.rests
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
        img = self._now()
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
        if your other accounts are in this match or a slot is at its limit: there are units then that hold the line until it is."""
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
        waits = known or self._allies() or any(s.capped for s in self._slots())
        return known if self.match.looks < (PICTURES if waits else LOOKS) else may

    def _comes(self, slot, tries):
        """Whether more of them are likely to go down here. Not after one was held over every good spot in vain or wasn't placed: the
        game doesn't always say that a unit is at its limit, and then nothing may wait for it. Ten red spots aren't all of them. By touch
        a tap can get lost, or something lies on the card. So once tells nothing there, and it takes more while it knows of none that hits."""
        down, most = sum(u.slot == slot.key for u in self.match.units), (FULL if self._hitters() else HANGS) if layout.now.touch else 1
        return slot.refused < most and not tries[slot.key].refused and down < self.limits.get((slot.key, slot.price), math.inf)

    def _boosted(self, u):
        """Whether one that makes others stronger stands close enough to it."""
        seen = lambda it: self.match.eye.ground(it.fx, it.fy, self.frame.shape)
        far = lambda b: math.dist(u.stands, b.stands) if u.stands and b.stands else math.dist(seen(u), seen(b))     # on the map, or
        return any(s.booster and b.side == u.side and far(b) < BOOSTS.get(s.price, BOOST)[1]                          # in the picture
                   for b in self.match.units for s in [self._slot(b.slot)])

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
        """The units that hit somebody, if it hasn't lost sight of them."""
        return [u for u in self.match.units if u.again_at < math.inf and not self._slot(u.slot).booster]

    def _allies(self):
        """The matches of your other accounts that are this one as well. Nothing on the screen says so, but Roblox's log does: their
        windows are on the same server. Two that begin the same night at the same second, each for itself, are not. On a map it
        doesn't know there are none: nobody could tell where their units are."""
        m, found = self.match, [o.match for o in self.others() if self.server and o.server == self.server and o.screen in IN_MATCH]
        return [o for o in found if o and m.map and (o.map is m.map or m.ring and o.ring and o.map and m.map is not endless is not o.map)]

    def _theirs(self):
        """The units of those: (unit, where on the map it stands, its slot). On Christmas Endless each account has a map of its own, with the
        middle where that one stands. The tree is the same for all of them."""
        m, theirs = self.match, []
        for o in self._allies():
            one = o.map
            x, z = (0.0, 0.0) if one is m.map or not one else (a - b for a, b in zip(m.map.tree[:2], one.tree[:2]))
            theirs += [(u, (u.stands[0] + x, u.stands[1] + z), o.slots[u.slot]) for u in list(o.units) if u.stands and u.slot in o.slots]
        return theirs

    def _theirs_here(self):
        """The same units where this window shows them, like its own ones."""
        m, theirs = self.match, self._theirs() if self.match.view else []
        if not theirs:
            return []
        x, y, away = m.view.on_screen(*np.array([there for _, there, _ in theirs]).T, self.frame.shape)
        return [replace(u, fx=float(a), fy=float(b), side=m.at) for (u, *_), a, b, far in zip(theirs, x, y, away) if far > 1]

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
        done = m.looks >= LOOKS and all(map(knows, slots))
        if done:
            slots = [s for s in slots if layout.now.touch and s.key not in m.cards]
        if now < m.cards_at or done and not slots:
            return
        cards, m.cards_at = self.prices.read(self.frame), now + (COVERED_S if done else 1)
        if done and not any(s.key in cards for s in slots):
            return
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
        for s in slots if cards else ():
            s.empty = 0 if s.key in cards else s.empty + 1
            if s.empty == LOOKS and not s.price:         # something was in front of an empty one then
                m.cards.discard(s.key)
        m.looks += bool(cards)

    def _tell_too_dear(self):
        """Says why nothing happens while the first enemies walk by: there isn't enough money for any unit yet. Once for the same prices."""
        m, slots = self.match, [s for s in self._slots() if s.key in self.match.cards and not s.booster]
        if m.units or m.wave is None or m.wave > 1 or not slots or not all(s.price for s in slots):
            return
        m.dear, start = min(s.price for s in slots), m.cash[0][1]
        least = m.dear
        if least > max(start, m.money):
            self.say_once(f"dear {least} {start}", f"the cheapest unit in your slots costs ${least:,}, and it starts with ${start:,}. So it has to "
                                                   "wait for more money first. A cheaper unit in one of the slots would help")

    def _tell_booster(self, s):
        self.log(self.name, f"slot {s.key} only makes others stronger, so it goes between them")

    def _is_surely_of(self, card, u, at, boosters=False):
        """Whether the card that a click there has opened is surely the one of a unit from this slot. Above a unit its place has to be
        the right one, too: somebody can have placed more units by hand. boosters: whether it is surely none of those that make others
        stronger."""
        (h, w), m = self.frame.shape[:2], self.match

        def opens(o):                                    # the widest ones are half as wide again as most. What it learns stays, so there that counts
            return self._meets(at[0] / w, at[1] / h, o.fx, o.fy, AROUND if boosters else OPENS[0])[0] > 0.02
        if layout.now.touch and m.joined:                # it can be the one of a unit that it doesn't know: from before, or placed by you
            return False
        if not card.aside and not (card.buttons and self._off(card, u) < 1):
            return False
        return not any(o.side == m.at and o.slot != u.slot and opens(o) and (self._slot(o.slot).booster or not boosters) for o in m.units)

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
        """One whose price isn't known yet and might be covered (to learn it), else the dearest the money covers. But the first two units
        are of those that it knows it can pay for: a try in vain takes a while, and nothing would stand there when the enemies come. And first
        come those that were tried in vain less often. In Endless there is soon money for everything, so there one that only makes others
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
        few = len(self.match.units) < FIRST_ONES
        return min(slots, key=lambda s: (last(s), tries[s.key].vain + s.refused, early(s), bool(s.price) != few, -s.price), default=None)

    def _spare(self, money, now, good={}):
        """How much of the money is for upgrades: what is left after the next unit, if there is a good place for one, and at first
        after the first FEW of them. When it costs more than there is, nothing is left if there will be enough soon. With more than
        that they take turns: then it is the time that is short, and an upgrade is up to three levels at once. good: how many good
        places a slot has, if that is known."""
        m, tries, down = self.match, self.match.side.tries, Counter(u.slot for u in self.match.units)
        left = [s for s in self._left(m.at) if s.price and s.refused < (FULL if layout.now.touch else 1) and not tries[s.key].vain
                and down[s.key] < self.limits.get((s.key, s.price), math.inf)]         # by touch a tap can get lost: once tells nothing
        if not left:
            return money
        slot = min(left, key=lambda s: (s.price > money, abs(s.price - money)))         # the dearest it can pay for, or the cheapest
        soon = self._soon(money, now, self._saves_for(slot, now))
        if slot.price > soon or not (good[slot.key] if slot.key in good else self._spots((), slot)[1]):
            return money
        if len(m.units) >= FEW and money < slot.price:
            return max(0, min(money, CHEAP * slot.price, soon - slot.price))
        return max(0, money - slot.price * max(1, FEW - len(m.units)))

    def _soon(self, money, now, seconds=NEARLY_S):
        """How much money there will be soon if it goes on coming in like that."""
        m = self.match
        began, had = m.got[0] if m.got else (now, money + m.spent)
        return money + max(0, money + m.spent - had) / max(1.0, now - began) * seconds

    def _saves_for(self, slot, now):
        """For how many seconds it may save for a unit from there. While enemies get through, a level for one that is down helps right now, and
        a dear unit doesn't do much more for its money. So then no longer than until both would have done as much in NEARLY_S. And a boss is
        through before anybody has seen that: so it never saves for one that does hardly more than a level."""
        m = self.match
        cheap = min((self._slot(u.slot).price or slot.price for u in self._hitters() if not u.maxed), default=0)
        level = LEVEL * (slot.price / cheap) ** DEARER if cheap else 0.0          # compared with the unit it could save for
        if level > AS_GOOD:
            return 0.0
        if not level or not m.hurt or now - m.started - m.hurt[-1][0] > THROUGH_S:
            return NEARLY_S
        return NEARLY_S * (1 - level) / (1 - level / 2)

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
        (x, y), zoom = layout.now.chat_of(*self.frame.shape[1::-1]), system.zoom(self.win)
        return x * zoom, y * zoom

    def _by_the_chat(self, p):
        """Whether a spot may be under the chat window, if that is open."""
        (x, y), (h, w) = self._chat(), self.frame.shape[:2]
        return p[0] * w < x and p[1] * h < y

    def _covered(self, p, chat=None):
        """Whether it is known to be, or so close below it that a click higher up on a unit there is."""
        (h, w), above = self.frame.shape[:2], p[1] + AIMS[-1][1]
        if self.chat_open and self._by_the_chat((p[0], above)) or self._by_the_list(p[0] * w, above * h):
            return True
        x, y = chat or self.match.chat
        if len(self.match.silent) >= SILENT:
            x, y = (max(at) for at in zip((x, y), *self.match.silent))
        return p[0] <= x and p[1] <= y - AIMS[-1][1]

    def _keys_back(self, hands):
        """A click at the top between the chat and the list of players, where nothing is: after it the keys go to the game again.
        Not in a window so narrow that the two leave no room there."""
        (h, w), zoom = self.frame.shape[:2], system.zoom(self.win)
        left, right = layout.now.chat[0] * zoom, w - (LIST[0] if self.listed else layout.now.players) * zoom
        if left < right:
            self._click(hands, int(left + right) // 2, h // 10)

    def _typed(self, hands, before):
        """Whether the E for a unit went into Roblox's chat: that lies open over the unit, and the click was one on its box. From then
        on every key is a letter in there, and a click on its round button would send them to everybody. So it takes the keys back,
        and leaves alone what is under the chat for the rest of this match, or until you press Start again."""
        img = self._grab()
        if img is None or not typed_in_chat(before, img, system.zoom(self.win)):
            return False
        self.chat_open = True
        self._keys_back(hands)
        self.say_once("chat", "Roblox's chat is open over some units, and a click on one of them went into it. It leaves those alone "
                              "in this match. Close the chat and press Start again, then it upgrades them too")
        return True

    def _spots(self, marked, slot, path=None):
        """(places for a unit from that slot as fractions, the best first, how many of them are good ones it hasn't tried). After
        those come the ones a unit has to reach far from, and what was red before. path: if that isn't the one it knows."""
        m, side = self.match, self.match.side
        tried, path, far = side.tries[slot.key].spots, path or side.path(), ()
        if m.view:
            (x, y, away, which), wish = self._in_sight(), 0 if m.map is endless else self._nearer()
            best = m.map.places()[2] if m.map is endless else m.map.worth([(*u.stands, u.level) for u in self._hitters() if u.stands],
                                                                          m.wave, wish)
            if not slot.booster:
                best = best * self._stronger(np.stack(m.map.places()[:2], axis=1))
            # As good ones: the nearest first. But on a night those come before that meet the enemies sooner
            late = 0 if m.map is endless or m.map.tree or wish == maps.EXIT else m.map.begins[which]
            fine = away < m.within
            near = list(zip(x[fine].tolist(), y[fine].tolist(), (away + late)[fine].tolist(), best[which][fine].tolist()))
            most = max((best for *_, best in near), default=1)
            worth = {(x, y): (round(5 * best / most), -late, 0) for x, y, late, best in near}
            worth, path = {p: worth[p] for p in _free(worth)}, [None] * TRAIL
        else:
            worth = self._worth(_free(m.eye.on_floor(layout.now.play, self.frame.shape, APART, LEAST)), path, not slot.booster)
            if layout.now.touch and (self.christmas or not m.units):
                far = {p for p in worth if math.hypot(*m.eye.ground(*p, self.frame.shape)) > FAR}
        close = dict(zip(worth, self._close(list(worth))))
        buries = {p for p, it in close.items() if it == BURIES}
        between = slot.booster and self._between(worth, slot)
        if between:                                      # there it can hardly help hiding one of them from a click a little
            worth, path = {p: (much - (close[p] > 0), *rest) for p, (much, *rest) in between.items()}, [None] * TRAIL
            close = {p: 2 * (it == 2) for p, it in close.items()}
        worth.update({p: (math.inf, -i, 0) for i, p in enumerate(marked)})     # in the order you marked them, and only gone when
        close.update({p: 2 * self._taken(p) for p in marked})                  # a unit stands right there
        seen = lambda p: tried[p] + (p in side.bad)
        least = 5 if between else POOR if m.view else 1
        # It hardly reaches the path, or the others. Or it is very far away, on a floor that shows all of the path however far that is. Or a
        # unit would lose its next levels: those come first then, and after them it may be a good one
        poor = lambda p: p in buries or (worth[p][0] < least or p in far and self.christmas) and len(path) >= TRAIL
        places = [p for p in worth if worth[p][2] <= FURTHEST and close[p] < 2 and not self._covered(p)]
        cost = HIDES if m.view else 11                 # more than any place is worth, so the clear ones come first
        places.sort(key=lambda p: (seen(p), poor(p), p in far, cost * close[p] - worth[p][0], close[p], poor(p) and worth[p][2],
                                   -worth[p][1], abs(p[0] - 0.5) + abs(p[1] - 0.4)))         # nothing known yet: centre out
        good = sum(not seen(p) and not poor(p) for p in places)
        if good:                                       # else it would go on to those when the good ones are red
            places = [p for p in places if p not in buries]
        first = (layout.now.touch and self.christmas and not m.view and not m.units
                 and all(seen(p) or p in far or not worth[p][0] for p in places))        # they are still far away
        if side.middle and not between and (first or not good and (self.christmas or not m.units) and self._hides_some(time.monotonic())):
            track = side.track()                         # it doesn't see how the two belong together
            if not track <= path:
                return self._spots(marked, slot, path | track)
        return (places if not m.view or m.map is endless else self._spread(places[:good]) + places[good:]), good

    def _nearer(self):
        """How near to where the enemies come in the next unit goes: the step of maps.NEARER, or maps.EXIT or MIDDLE. The first ones stand where they
        reach most, unless you prefer another place, and so do all others once the base has lost health in this night."""
        m, wish = self.match, self.cfg.get("place")
        if wish == "end":
            return maps.EXIT
        if wish == "middle":
            return maps.MIDDLE
        if m.hurt or wish != "start" and len(m.units) < FIRST_ONES:
            return 0
        return m.map.nearer if wish == "start" else self._known(m)[0]

    def _known(self, m):
        """What it knows about this night, see Bot.nears. An easy one is won anyway, so there it begins with the last step."""
        return self.nears.get((m.map.name, self.level), (m.map.nearer, 0, 1) if self.level == "Easy" else NEW)

    def _comes_nearer(self, m, won):
        """What this night says about the next one like it. Only a map that it knows has places that are nearer."""
        if not m.map or m.map is endless or m.joined or won and m.health is None or self.cfg.get("place") in ("start", "end"):
            return
        night, went_well = (m.map.name, self.level), won and not m.hurt
        before, good, needs = self._known(m)
        step, good = before, (good + 1) * went_well
        if not went_well:
            step, needs = max(0, before - 1), min(LONGEST, needs * maps.PATIENCE)
        elif good >= needs and before < m.map.nearer:
            step, good = before + 1, 0
        self.nears[night] = [step, good, needs]
        if step != before and not self.cfg.get("place"):
            self.log(self.name, "the base lost no health, so in the next night like this units go nearer to where the enemies come in" if went_well
                     else "in the next night like this units go further away from where the enemies come in again")

    def _floor(self, x, y):
        """Where on the floor these places in the picture are, in studs."""
        return np.stack((self.match.view.on_map if self.match.view else self.match.eye.ground)(x, y, self.frame.shape), axis=-1)

    def _near(self, place, booster):
        """How many of its units are close enough to that place on the floor to be made stronger from there by a unit of that slot."""
        return sum(math.dist(place, at) < BOOSTS.get(booster.price, BOOST)[1] for _, at, slot in self._standing() if not slot.booster)

    def _stronger(self, there):
        """How much better a unit does at each of these places on the floor because of those that stand there to make it stronger."""
        out = np.ones(len(there))
        for wider in (True, False):
            near = [_reaches(slot, there, at) for _, at, slot in self._standing() if slot.booster and (slot.price in FARTHER) == wider]
            out += STRONGER * np.max(near, axis=0, initial=0) if near else 0
        return out

    def _standing(self):
        """Its units, where on the floor each of them stands, and their slots. Only those on this side, if it doesn't know the map, and
        else those of your other accounts as well."""
        m = self.match
        return [(u, u.stands if m.view else self._floor(u.fx, u.fy), self._slot(u.slot)) for u in m.units
                if (u.stands if m.view else u.side == m.at) and u.again_at < math.inf] + (self._theirs() if m.view else [])

    def _between(self, worth, booster):
        """The same places for a unit that only makes others stronger: how much of them it reaches from there, in tenths of the most.
        Out of as good ones it takes one in the middle of those, and leaves the best places to them. {} when there are none."""
        units = self._standing()
        others = [it for it in units if not it[2].booster]
        if not worth or not others:
            return {}
        there, here = np.array([at for _, at, _ in others], float), self._floor(*np.array(list(worth), float).T)
        much = np.array([math.sqrt(max(1, slot.price)) * (1 + u.level) for u, _, slot in others])      # what they are good for
        new = np.ones(len(others))                       # and how much of them no other one like it makes stronger yet
        if self.match.view and self.match.map is endless:
            much *= endless.reached(there)
        for _, at, slot in units:
            if slot.booster and (slot.price in FARTHER) == (booster.price in FARTHER):
                new = np.minimum(new, 1 - TWICE * _reaches(slot, there, at))
        each = np.stack([_reaches(booster, here, at) for at in there], axis=1) * much * new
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
        """For each of these places: 2 if a unit is in the way there, 1 if one of the two would hide the other from a click, or BURIES if nearly
        no click would open one that still needs levels, 0 if it is clear. All of them at once, because it is asked for hundreds at every look."""
        (h, w), (x, y), eye = self.frame.shape[:2], np.array(places, float).reshape(-1, 2).T, self.match.eye
        found, here, floor = np.zeros(len(x)), eye.stud(y), np.stack(eye.ground(x, y, self.frame.shape))
        units = [u for u in self.match.units if u.side == self.match.at] + self._theirs_here()
        for u in units:
            there, at = eye.stud(u.fy), eye.ground(u.fx, u.fy, self.frame.shape)
            off, behind = abs(x - u.fx), u.fy - y
            beside, (across, down) = off * w / h, (gap * min(1, far / at[1]) for gap, far in zip(GAP, SMALLER))
            hides = (off <= across) & (abs(behind) <= down) | (beside < WIDE * here) & (behind <= 0) & (-behind < TALL * here)
            stands = np.hypot(floor[0] - at[0], floor[1] - at[1]) < APART_LEAST
            stands |= (beside < WIDE * there) & (behind >= 0) & (behind < TALL * there)
            found = np.maximum(found, np.where(stands, 2, hides))
        return np.maximum(found, BURIES * self._buried(x, y, units)).tolist()

    def _buried(self, x, y, units):
        """Which of these places would leave nearly no click that opens one of its units: the new one, or one that still needs levels.
        Two in front of it can hide all of it together, though each leaves enough."""
        eye, (beside, up), (h, w) = self.match.eye, DOTS, self.frame.shape[:2]
        fx, fy = np.array([(u.fx, u.fy) for u in units], float).reshape(-1, 2).T
        places, there = (np.stack(eye.ground(*at, self.frame.shape), axis=1) for at in ((x, y), (fx, fy)))

        def opens(x, y):
            """How likely a click on each dot of a unit there opens it, with nobody in front of it. On a phone a button can lie over some."""
            x, y, stud = x[:, None], y[:, None], eye.stud(y)[:, None]
            return _fades(abs(beside) - AROUND) * _clickable(x + beside * stud * h / w, y - up * stud, x, y)

        def hidden(those, others):
            """(which of those another one may hide some of, by which one, and how likely each dot of it stays in sight for all that)."""
            far, away = np.hypot(*those.T)[:, None], np.hypot(*others.T)
            right, ahead = (those / far).T[..., None]
            i, j = np.nonzero((abs(right * others[:, 1] - ahead * others[:, 0]) < FRONT * (1 + away / far) + 1) & (away < far + 1)
                              & (np.hypot(*(those[:, None] - others).T).T > 0.1))
            dots = those[i, :1] + beside * ahead[i], those[i, 1:] - beside * right[i], up
            close, before = eye.stops(dots, others[j].T[..., None], TALL_ONE + SPARE)
            return i, j, 1 - _fades(close - FRONT) * _fades(-before)

        def in_sight(those, left):
            i, _, stays = hidden(those, there)
            np.multiply.at(left, i, stays)
            return left

        buried = in_sight(places, opens(x, y)).max(axis=1) < LEAVES
        needs = [not u.maxed for u in units]
        left = in_sight(there[needs], opens(fx[needs], fy[needs]))
        i, j, stays = hidden(there[needs], places)
        buried[j[((left[i] * stays).max(axis=1) < LEAVES) & (left[i].max(axis=1) >= LEAVES)]] = True
        return buried

    def _in_sight(self, view=None):
        """The places on the map where a unit can stand, those in the picture: x and y there, how far away each is, and which of all
        of them it is. view: how the camera stands, if that isn't how it does now."""
        there = self.match.map.places()[:2]
        x, y, away = (view or self.match.view).on_screen(*there, self.frame.shape)
        x0, y0, x1, y1 = layout.now.play
        fine = (away > 1) & (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
        for x0, y0, x1, y1 in layout.now.hud:
            fine &= (x < x0) | (x > x1) | (y < y0) | (y > y1)
        if self.match.map is not endless and self.match.map.tree:
            fine &= ~self.match.map.hidden(there, [(view or self.match.view).numbers()])[0]
        return x[fine], y[fine], away[fine], np.flatnonzero(fine)

    def _worth(self, spots, path, hits=True):
        """What each of these spots is good for: how much of the enemies' path a unit there would reach, in fifths of the most,
        how much moves around it, and how many studs away the path is. hits: whether it is for one that others can make stronger."""
        side, reached, near = self.match.side, np.zeros(len(spots)), np.zeros(len(spots))
        if len(path) >= TRAIL and spots:
            began, late = min(side.trail.values(), default=0), (1 + LATER) / 2
            when = [(side.when(p) if p in side.trail else began + WALK_S) - began for p in path]       # what is only drawn is further on
            count = np.array([1 + LATER * t / WALK_S if t <= WALK_S else late for t in when])
            if side.trail and self.cfg.get("place") == "start" and not self.match.hurt:
                count = 1 + LATER * np.clip(1 - np.array(when) / min(WALK_S, max([1, *(t for t in when if t < WALK_S)])), 0, 1)
            path = np.array(list(path)) * CELL
            there = np.stack(self.match.eye.ground(*np.array(spots).T, self.frame.shape), axis=1)
            far = np.linalg.norm(path[None] - there[:, None], axis=2)
            reached = (np.clip((REACH[1] - far) / (REACH[1] - REACH[0]), 0, 1) * count).sum(axis=1)
            near = far.min(axis=1)                     # nothing can stand on the path itself, and not every unit reaches far
            reached[(near < BESIDE) | (near > REACH[0])] *= 0.4
            if hits:
                reached *= self._stronger(there)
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
        many = 3 * SPOTS if layout.now.touch else len(spots)         # a phone takes a moment for each, and no tap goes to another app anyway
        hidden = self._hidden(hands, map(px, spots[:many]))
        if not all(hidden):                              # something small of another program can be on top of some
            spots, good = [p for p, no in zip(spots, hidden) if not no] + spots[many:], good - sum(hidden[:good])
        self._move(hands, *px(spots[0]))
        if not layout.now.touch:                         # there is no mouse on a phone that has to get there
            time.sleep(0.12)
        before = self._now()
        try:
            hands.key(slot.key)
        except Unseen as why:                            # maybe for hours, so it goes on with the others
            img = self._now()
            if img is not None and self._is_over(img):   # or it is the end screen that hides it
                return
            self.say_once(str(why), str(why))
            self._not_placed(slot, str(why).partition(", so ")[0])
            slot.floor, slot.tried_at, self.next_at = max(slot.floor, money), now, now + 0.4
            slot.refused = min(slot.refused, HANGS)
            _refused(slot, now)
            slot.cool_until = min(slot.cool_until, now + COVERED_S)
            return
        time.sleep(0.3)
        red, blind, green, full, chat, sure = [], 0, False, False, None, None
        few = layout.now.touch and not m.view and not m.units and math.hypot(*m.eye.ground(*spots[0], img.shape)) > FAR       # they come closer
        for p in itertools.islice((p for p in spots if not self._covered(p, chat)), FEW_SPOTS if few else SPOTS):
            if self._gives_way(began):
                return hands.key("Q")
            x, y = px(p)
            self._move(hands, x, y)
            colour, body, after, astray = None, (), None, False
            for late in False, True:                     # so soon after a tap a slow phone still shows it at the spot before
                time.sleep(0.4 if layout.now.touch and (not late or astray) else LATE_PREVIEW_S if late else 0.18)
                after = self._shot()
                if before is not None and after is not None:
                    colour, body = in_hand(before, after, x, y, s)
                astray = layout.now.touch and colour == "green" and not len(body)      # its range is green nearly all over a phone's screen, but the
                if len(body) or not self.tints and colour and not astray:              # unit itself isn't there
                    break
                if astray and not late:
                    self._move(hands, x, y)              # so that tap got lost
            if colour == "green" and len(body):
                slot.shows = True
            elif astray and slot.shows:
                colour = None
            self.seen.hold(self, after, slot, p, colour)
            fresh = self.money.read(after) if after is not None else None
            if after is not None and (fresh is None or colour != "red") and self._is_over(after):
                return hands.key("Q")
            # A card can look like red, too, or like green. And a unit in its hand can look like a card, beside a blue path and another unit
            opens = layout.now.touch and after is not None and unit_card(after) and confirm_button(after) is None
            if opens and not hands.stays or colour is None and not red and (
                    blind == BLIND_TRIES or layout.now.touch and after is not None and (opens or blind and confirm_button(after) is None)):
                break                                    # there is none in your hand: only then does a card open, and Confirm goes away
            tries.spots[p] += 1
            if layout.now.touch and self._by_the_chat(p) == bool(colour):
                m.silent.clear()                         # it isn't the chat: that one was seen there, or not even this one elsewhere
            elif layout.now.touch and not colour:
                m.silent.append(p)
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
            sure = hands.click()
            if sure is False and green and m.rests:      # by touch: something lies on Confirm
                sure = hands.uncover(x, y)
                m.rests = 0 if sure else m.rests - 1     # a touch can get lost
            self.seen.click(self, x, y)
            cost, down, full = self._placed(money, before, after, body, slot.price)
            down = down and (sure is not False or cost > 0)          # without a tap on Confirm it is still in its hand, and only looks as if it stood there
            if layout.now.touch and sure and not (down or full) and hands.click():         # Confirm is still there, so that tap got lost
                cost, down, full = self._placed(money, before, after, body, slot.price)
            if down:
                slot.price = max(slot.price, cost)
                slot.refused = tries.refused = tries.vain = side.full = 0
                slot.had, slot.cool_until, tries.cool_until = None, 0.0, 0.0
                self.tints = self.tints or green
                side.bad.update(red)                     # it could be placed, only not there
                # nor there: the chat is open, and swallowed the click. A phone closes it before, and one touch can get lost
                if chat and not layout.now.touch or len(m.silent) >= SILENT:
                    m.chat = tuple(max(at) for at in zip(m.chat, *m.silent, *([] if layout.now.touch else [chat])))
                if not any(u.side == m.at for u in m.units):
                    m.purse = None                       # that was the one it has saved for
                stud, unsure = float(m.eye.stud(p[1])) * h, not cost and fresh is not None
                m.units.append(Unit(p[0], p[1], slot.key, last_cost=slot.price, side=m.at, costs=self._costs_before(slot), unsure=len(AIMS) * unsure,
                                    aims=_aims(body, x, y, w, h, stud), body=_on_body(body, x, y, w, h, stud),
                                    stands=m.view and tuple(map(float, m.view.on_map(*p, img.shape))), under=m.view))
                self.stats["placed"] += 1
                m.spent += cost or slot.price * (not unsure)
                self.log(self.name, f"placed a unit from slot {slot.key}{f' for ${slot.price:,}' if slot.price else ''}, {len(m.units)} down now"
                         + (f". It is close to {self._near(self._floor(*p), slot)} of the others" if slot.booster else ""))
                self.next_at = now + 0.4
                self._at_known_limit(slot)
                return
            if full or green and (chat or layout.now.touch or not self._by_the_chat(p)):       # by touch there is none in its hand any more
                break
            chat = p if green else chat                  # that may be why. Tries it somewhere else
        if chat and not layout.now.touch:                # takes the keys back from it
            self._keys_back(hands)
        held = self._now() if layout.now.touch and green else None
        lost = held is not None and confirm_button(held) is not None       # it is in its hand yet, so the game hasn't refused it
        hands.key("Q")                                   # let go of the preview
        if layout.now.touch:                             # nobody has seen most kinds of phones play, so a report has to tell this
            why = (FULL_UP if full else "no money went after Confirm" if sure else "it didn't see Confirm" if sure is False
                   else RED if len(red) > blind else "there was none in hand after the tap on its slot")         # who walks by looks red, too
            self._not_placed(slot, why)
            m.tried = after
        if green or slot.price and money >= slot.price:
            side.bad.update(red)
        now += time.monotonic() - began
        slot.floor, slot.tried_at = max(slot.floor, money), now
        self.next_at = now + 0.4
        others, vain = [s for s in self._left() if s is not slot and s.price <= money], lambda s: s.refused + side.tries[s.key].vain
        tried = [p for p in tries.spots if tries.spots[p]]             # none, if a tap opened somebody's card instead
        if tried and m.view and m.endless and not (m.units or full) and (slot.price or all(vain(s) > vain(slot) for s in others)):
            # maybe that is too far away. Then it tries nearer places right away. But one whose price isn't known may only have been too dear,
            # so before that the others have a try as well
            m.within = NEARER * min(m.view.away(*p, img.shape) for p in tried)
            if m.within < TOO_NEAR:
                m.view, m.view_at = None, math.inf       # that isn't it either, so it goes on as on any other map
            slot.refused += not slot.price
            for s in others:
                s.cool_until = 0.0
            return
        it = tries if red and not green else slot        # red is only about these spots, everything else about the unit
        if it is tries:
            tries.vain += 1
            if any(not tries.spots[p] for p in spots[:good]):
                tries.cool_until = now + min(SLOT_COOL_MAX_S, SPOTS_S * 2 ** max(0, tries.vain - PATIENT))         # the next ones
                return
            side.full += 1
        vain, had = green and sure is not False and not lost and slot.price and money >= slot.price, slot.had
        img = self._now() if layout.now.touch and vain else None                   # it can have moved once more before the connection went
        slot.had = img is not None and self.money.read(img) or money if vain else had
        if layout.now.touch and vain and had in (None, money):           # that alone doesn't tell. If the money stands still as well, the connection
            vain, slot.refused = False, slot.refused - (had == money)    # may be gone, and then it soon tries again
        _refused(it, now)
        if layout.now.touch and not m.units:             # there is nothing better to do, and it sees more of the path with every second
            it.cool_until = now + SPOTS_S
        if full or vain and slot.refused >= FULL and any(u.slot == slot.key for u in m.units):
            slot.capped = True
            if not (layout.now.touch and m.joined):      # else that would be too few, and in the next match it would save nothing for the others
                self.limits[slot.key, slot.price] = sum(u.slot == slot.key for u in m.units)
            self.log(self.name, f"slot {slot.key} is at its limit for this match")
            if full:                                     # else it may have been something else
                self._know_limit(slot)

    def _not_placed(self, slot, why):
        """By touch that can go on for a whole night, on a kind of phone that nobody has seen play."""
        m = self.match
        before = m.no_unit()
        m.unplaced[slot.key, why] += 1
        if m.no_unit() and not before:
            self.log(self.name, f"no unit could be placed in this match so far. {m.why_none()}")

    def _same_game(self, slot):
        """What the limit of a slot can depend on: the night, the loadout, and how many of your accounts play it together."""
        m, together = self.match, sum(bool(self.server) and o.server == self.server for o in self.others())
        return slot.key, m.endless, m.total, self.plays, str(m.night), together, tuple(sorted((s.key, s.price) for s in m.slots.values()))

    def _know_limit(self, slot):
        """The game has just said that there can't be more of them. Not in a match of which it has forgotten units: then it would count
        too few."""
        if self.match.partly or layout.now.touch and self.match.joined:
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

    def _placed(self, money, before, held, body, price=0):
        """What came of the click with a unit in hand: (what it cost, whether it is down, whether the game says that it can't be
        placed any more). When it can't read the money, it is down if something stands there from now on. `before` is the picture
        without it, and `held` the one with it in hand. That can also be an enemy, above all on a phone, which takes so long for this, or when
        there is no unit in that slot. So there, or without its price, the money has to go down if it can be read. When Confirm is gone the tap
        was right, and over a slow connection the game answers late."""
        there, full, went, had, shots, pays = [], [], [False], [], [], layout.now.touch or not price

        def look(img, left):
            went.append(layout.now.touch and confirm_button(img) is None)
            bought = went[-1] and 0 < price <= money     # the end of a wave can bring as much money in that moment as a cheap unit costs
            had.append(left)
            there.append(is_there(before, img, body) and (bought or not (pays and left is not None)))
            full.append(no_more(held, img))
            return full[-1] or went[-1] and len(there) > 3 and stands()

        def stays(img, left):
            shots.append(img)
            had.append(left)
            full.append(no_more(held, img))
            return full[-1] or not is_there(before, img, body)

        def stands():
            return len(there) >= 3 and all(there[-3:])
        cost = self._paid(money, 0.8, look, price)
        if went[-1] and not cost and not any(full) and not stands():
            cost = self._paid(money, ANSWERS_S, look, price)
        down = bool(cost) or not any(full) and stands()
        if down and not cost and price and None not in had:          # it hasn't cost anything. So it may be somebody who walks by: a unit stays
            cost = self._paid(money, STAYS_S, stays, price)
            came = any(left is not None and left > money for left in had)        # only that can hide what it has cost
            down = bool(cost) or not shots or came and not any(full) and is_there(before, shots[-1], body) and not is_there(shots[0], shots[-1], body)
        return cost, down, any(full) and not cost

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
        if layout.now.touch and not u.blind and self._waits(u, aimed, money):          # after a tap that opened nobody none is in front of it
            u.again_at = now + MISSED_COOL_S
            return
        u.covered = self._in_the_way(hands, *at) or self.chat_open and self._by_the_chat((at[0] / w, at[1] / h))
        if u.covered:
            u.again_at = now + MISSED_COOL_S             # the others don't wait for that, and it may lie there for the whole match
            u.aim, u.misses = (u.aim + 1) % len(AIMS), u.misses + 1
            return
        self._click(hands, *at)
        card, img = self._opened(hands, u)
        fresh = self.money.read(img) if img is not None else None
        money, cost, ups = money if fresh is None else fresh, 0, 0
        letters = owner(img, card) if card is not None else None
        opened = card, img, letters
        opens = card is not None
        theirs = self._whose(letters) is False           # E does nothing on those. But a name that was read wrong must not stop this unit
        u.theirs |= theirs
        hidden = card is not None and card.most and self._opens_a_maxed(u, at)
        front = self._is_in_front(card, u)               # then the levels aren't for that one, and it clicks somewhere else
        if layout.now.touch and card is not None and not self._slot(u.slot).booster:       # there its place doesn't tell. But what it says
            front = not self._is_surely_of(card, u, at, True) and bool(only_boosts(img, card))       # does, if it only makes others stronger
        dear, most = card is not None and not card.most and card.price > money, round(u.last_cost * NEXT_PRICE)
        odd = dear and card.price > most and not card.exact             # more than this unit can cost: read wrong, or another one's
        more = not (u.most if card is None else card.most and u.most or dear and not odd) and not (theirs and money < 2 * u.vain)
        more = more and not front and (card is not None or not layout.now.touch)          # by touch E is a button on the card
        self.match.fronts += front
        if card is not None and not card.most and not front and (odd or not card.price):
            self._note_odd(card, img)
        its = u if theirs or front else self._by_its_price(u, card, at)
        if card is not None and card.exact and not (theirs or front):
            self._costs(its, card.price)
        more = more and (its is u or its.next_cost <= self._spare(money, now))           # that one wasn't chosen, and the rest is for a new unit
        pressed, clicked = False, False
        while more:
            self._buy(hands, card)                       # at first also without a card: it may have come up late, or not be readable,
            cost, pressed = self._paid(money, 0.6), True                     # and once when it says MAX: that may be read wrong
            about = 0 if cost or theirs else self._by_its_card(its, card, money)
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
                    its = its if ups or its is not u else self._by_its_cost(u, cost, card, at)
                card, money = self._went_up(its, cost, about)
                front = self._is_in_front(card, u)
                letters, theirs, ups, odd = None, False, ups + 1, False
            elif theirs:
                u.vain = money
            more = (cost and card is not None and not front and card.price and money is not None
                    and its.next_cost <= self._spare(money, time.monotonic()) and not self._gives_way(now))
        plenty = (card is not None and money is not None and not card.most         # the money may be unreadable right after a level
                  and (card.pays(money) or money >= most > 0))
        if pressed and not ups and plenty and not (theirs or front) and self.match.pushed < PUSHES and not self._gives_way(now):
            clicked = self._buy(hands, card, True)       # there was enough by far, so the key may not be the one for it here
            cost = self._paid(money, 0.6) if clicked else 0
            about = self._by_its_card(its, card, money) if clicked and not cost else 0
            cost = cost or about
            self.match.pushed += clicked and not cost
            if cost:                                     # E stays what it tries first: that one is known to work in the game
                self.match.pushed = 0
                self.say_once("button", "the first tap on Upgrade did nothing, but the second one did" if layout.now.touch else
                                        "E bought no level for a unit, but a click on the button of its card did")
                if not about:
                    self._is_own(letters)
                    its = its if its is not u else self._by_its_cost(u, cost, card, at)
                card, money = self._went_up(its, cost, about)
                front, ups = self._is_in_front(card, u), ups + 1
        if pressed and not ups and card is None and not layout.now.touch and self._by_the_chat((at[0] / w, at[1] / h)) and self._typed(hands, img):
            u.again_at, u.aim, u.misses = now + MISSED_COOL_S, (u.aim + 1) % len(AIMS), u.misses + 1
            self.next_at = now + 0.4
            return                                       # without Q: that would be the next letter
        if ups:
            its.hit, its.hit_at = (at[0] / w - its.fx, at[1] / h - its.fy), (its.fx, its.fy)
        hands.key("Q")
        if card is not None:
            self._card(False)                            # the next step may come right away, and has to see the map without it
            self.shown = its.slot, its.level
        if (opens or ups) and not (theirs or front):
            its.unsure = 0
        front = front or its is not u
        if not front:
            self._learn(u, *opened, at)
        self.next_at = now + 0.4
        self._note(u, aimed, ups if its is u else 0, theirs, front, opened[0])
        if ups and its is not u:
            u.aim = (u.aim + 1) % len(AIMS)              # its own card opens somewhere else
            return
        if cost or ups and (card.pays(money) or not card.price):         # a key that got lost: it opens this unit once more
            return
        if not ups:
            self._in_vain(opened, theirs, front, pressed, clicked, money >= most > 0)
        other = theirs or front or hidden or card is not None and not card.most and (card.price if card.exact else money) >= most > 0
        if card is not None and money < card.limit and not other:                 # its own one can't be so dear
            u.needs = min(card.limit, round(money * MORE_MONEY))
            if money < card.price:                       # but it never waits for a price that this unit can't have
                u.needs = card.price if card.price <= most else min(most or card.price, u.needs)
            u.most = 0
        elif not other and (u.most or card is not None and card.most):       # it, or one that stands in front of it
            if not u.most:
                u.ahead = frozenset(id(o) for o in self.match.units if o.level > u.level)
            u.aim, u.most = (u.aim + 1) % len(AIMS), u.most + 1
            if u.most == len(AIMS):
                u.misses = 0                             # now where units usually are, and from there on through the other ways
            if (u.most == len(AIMS) * (1 if u.aims == AIMS else 2)       # the usual places, too
                    or u.most > 1 and card is not None and card.most and self._is_above(card, u)):                   # or it is surely its own
                if not self._levels_went_there(u, [o for o in self.match.units if id(o) in u.ahead]):
                    self._levels_went_there(u, self.match.units)         # the first MAX was on another one's card then, and it got its levels later
                u.sure = True
        elif not other and money < u.last_cost * NEXT_PRICE and (card or not self.cards):
            u.needs = round(money * MORE_MONEY)          # may just be too dear yet
        else:                                            # there is enough or no card, so the click missed or opened another one
            u.aim, u.blind = (u.aim + 1) % len(AIMS), not opens
            u.misses += 1
            if u.unsure and not opens:
                u.unsure -= 1
                if not u.unsure:
                    self.match.units = [other for other in self.match.units if other is not u]
                    self.log(self.name, f"there is no unit where it had counted one from slot {u.slot}: that was somebody who walked by")
                    return
            if u.misses % len(AIMS) == 0:                # with another one in front of it, it tries all the other places first
                rounds = u.misses // len(AIMS) - (len(u.ways) if theirs or front else 2 if hidden else 1)
                u.again_at = now + min(MISSED_COOL_MAX_S, MISSED_COOL_S * 2 ** min(9, max(0, rounds)))
                why = ", one of another player is in front of it" if theirs else ""
                self.say_once(f"missed {u.fx} {u.fy}", f"can't open one of the slot {u.slot} units{why}, trying it again later")

    def _costs(self, u, price, exact=True):
        """Notes what the next level of a unit costs, for all units from its slot: they cost the same. exact: its card says so. Otherwise that
        much money was gone, and it can have been more, because some came in meanwhile. A price that this level can't have is the one of another
        unit, that has opened instead."""
        if price > (u.last_cost if u.paid else 0) and (price <= u.last_cost * NEXT_PRICE or not u.last_cost):
            level, costs = (u.slot, u.level), self.match.costs
            sure, known = costs.get(level, (False, 0))
            if exact:                                    # one of these cards can have been another one's. So it goes by what most of them say
                on_cards = self.match.on_cards.setdefault(level, {})
                on_cards[id(u)] = price
                many = Counter(on_cards.values())
                costs[level] = True, min(many, key=lambda price: (-many[price], price))
                self.level_costs.setdefault((u.slot, self._slot(u.slot).price), {})[u.level] = costs[level][1]
            elif not sure and price > known:
                costs[level] = False, price

    def _costs_before(self, slot):
        """Match.costs, with what the levels of a unit from that slot cost in the matches before, if it was as dear there."""
        for level, price in self.level_costs.get((slot.key, slot.price), {}).items():
            self.match.costs.setdefault((slot.key, level), (True, price))
        return self.match.costs

    def _by_its_price(self, u, card, at):
        """Whose card a click for that unit has opened, as far as the price on it tells. A level costs the same for all units from one slot. So when
        that is known for this one to the dollar, and the card says something else, it is the one of another unit that stands in front of it. Or
        fewer or more levels were counted for this one than it has."""
        if card is None or card.most or not card.price or self._is_above(card, u):
            return u
        m, (h, w), low, top = self.match, self.frame.shape[:2], card.price, card.price if card.exact else card.limit - 1    # or so many digits
        x, y = at[0] / w, at[1] / h

        def says(slot, level):
            exact, price = m.costs.get((slot, level), (False, 0))
            return price if exact else 0

        def can(o):
            """None if its next level can't cost that, else whether it is known to."""
            if known := says(o.slot, o.level):
                return True if low <= known <= top else None
            return False if (o.last_cost if o.paid else 0) < top and low <= (o.last_cost or low) * NEXT_PRICE else None

        def near(o):
            return -math.hypot(o.fx - x, (o.fy - y) * h / w)
        own, others = says(u.slot, u.level), [o for o in m.units if o is not u and o.side == u.side]
        if low <= own <= top:
            return u
        fits = [(can(o), float(self._meets(x, y, o.fx, o.fy)[0]), i) for i, o in enumerate(others) if not o.maxed and can(o) is not None]
        sure, likely, i = max((one for one in fits if one[1] >= MISSES), default=(False, 0.0, None))
        if card.exact and not sure:
            levels = {slot: level for (slot, level), (exact, price) in m.costs.items() if exact and price == card.price}
            if u.slot in levels:
                return self._recount(u, levels[u.slot])
            if own and levels:                           # it can't be this one's. So it stands somewhere else than it seems to
                right = [others[i] for sure, _, i in fits if sure]
                o = max(right or [o for o in others if o.slot in levels], key=near, default=u)
                return o if right or o is u else self._recount(o, levels[o.slot])
            if own and (u.slot, u.level) not in m.on_cards and likely < 0.5:           # that was in another match, and maybe with another unit
                return u
        return others[i] if i is not None and (own or card.exact and sure) else u

    def _recount(self, u, level):
        """A card tells what the next level of that unit costs, and so which one that is. Clicks for it have bought levels of others, or the
        other way round."""
        exact, price = self.match.costs.get((u.slot, level - 1), (False, 0))
        u.level, u.paid, u.last_cost = level, u.paid[:level - 1], price or self._slot(u.slot).price or u.last_cost
        u.needs = u.most = 0
        self.match.recounts += 1
        return u

    def _by_its_cost(self, u, cost, card, at):
        """Which of its units got the level that a click there has bought. Only a card right above it tells. But each level costs more than the one
        before, and the same for all units from one slot, so what it has cost tells whose it can't be."""
        if card is not None and self._is_above(card, u):
            return u
        (h, w), units = self.frame.shape[:2], self.match.units

        def can(o):
            costs = [one.paid[o.level - 1] for one in units if one is not o and one.slot == o.slot and o.level <= len(one.paid) == one.level - 1]
            if o.maxed or o.paid and cost < RISES * o.last_cost:
                return False
            return any(ALIKE <= cost / other <= 1 / ALIKE for other in costs) if costs else not o.last_cost or cost <= o.last_cost * NEXT_PRICE
        others = [(self._meets(at[0] / w, at[1] / h, o.fx, o.fy)[0], i) for i, o in enumerate(units) if o is not u and o.side == u.side and can(o)]
        likely, i = max(others, default=(0, 0))
        return u if can(u) or likely < MISSES else units[i]

    def _opened(self, hands, u):
        """The card that a click on that unit has opened, or None, and the last picture. By touch one can be there that doesn't close: if that still
        looks as before, the tap on this unit got lost. But the cards of two units from the same slot with the same level look the same."""
        for _ in range(layout.now.looks_in(CARD_S)):
            card, img = self._card(True)
            if card is None or not (layout.now.touch and hands.stays) or (u.slot, u.level) == self.shown or not same_card(self.frame, img, card):
                return card, img
        return None, img

    def _beside_buttons(self, u, right, down):
        """By touch: where to tap a unit, so far from its spot, or as close to there as it goes further down or nearer to its middle, where no
        button is. Its feet come last, because a tap there opens whoever stands in front of it."""
        parts = 24
        for i, j in sorted(itertools.product(range(parts + 1), repeat=2), key=sum):
            more = right * (1 - i / parts), down * (1 - j / parts)
            if not layout.inside(u.fx + more[0], u.fy + more[1], layout.now.hud):
                return more

    def _own_place(self, u, way):
        """Where to click a unit next, as Unit.aimed tells it. A place beside it can be on another one of its units, and then that one
        gets the levels, and this one the credit for them. So where another one is nearer it clicks this one's own body instead."""
        stud, tries = self._stud(u), [(u, way), (replace(u, blind=True), 0), (replace(u, aims=AIMS, body=()), 0)]
        places = [one.aimed(0, how, stud) for one, how in tries]
        if layout.now.touch:
            places = [self._beside_buttons(u, *place) for place in places]
        # Where those of other players stand it doesn't know, so then it tries everything. In every second round it does so anyway: it may
        # stand somewhere else than it thinks. And where something covers one of these places the next one has to be further away from it
        strange = u.theirs and not self._theirs_here()
        alone = None if strange or u.covered or (u.most + u.misses) // len(AIMS) % 2 else self._past_others(u, *places[0])
        return alone or next((place for place in places if not self._is_nearer(u, place)), places[-1])

    def _meets(self, x, y, fx, fy, around=AROUND, tall=TALL_ONE, back=None):
        """How likely a click at (x, y) in the picture would open a unit that stands at (fx, fy) and has nobody in front of it, and how far away
        from the camera that would be."""
        m = self.match
        eye = replace(m.eye, back=back) if back else camera.Eye(m.eye.down, float(np.median(m.backs))) if m.backs and not m.view else m.eye
        close, far = eye.passes(x, y, fx, fy, self.frame.shape, tall)
        return _fades(close - around), far

    def _past_others(self, u, right, down):
        """Where to click a unit: so far from its spot as is given, or close to there where it is more likely that the game opens this one and none
        of its units in front of it. A card at the side doesn't tell whose it is. None if they hide all of it."""
        (h, w), eye = self.frame.shape[:2], self.match.eye
        stud, tried = float(eye.stud(u.fy)), (u.most + u.misses) % len(AIMS)
        own = AROUND - CLOSER * tried if u.blind else AROUND                     # the ones in front aren't wider than this one either
        others = own if u.blind else FRONT + WIDER * tried
        across, up = np.meshgrid(np.arange(-4.4, 4.5, 0.2), np.arange(-0.6, 7.1, 0.2))
        x, y = np.append(u.fx + right, u.fx + across * stud * h / w), np.append(u.fy + down, u.fy - up * stud)
        free = _clickable(x, y, u.fx, u.fy)
        places = [(o.fx, o.fy) if o.side == u.side else eye.from_side(o.fx, o.fy, self.frame.shape, u.side - o.side)
                  for o in [*self.match.units, *self._theirs_here()] if o is not u]          # a wide picture shows those of the next side as well
        for spare in SPARE, 0:
            chance, far = self._meets(x, y, u.fx, u.fy, own, TALL_ONE * AS_TALL[tried] - spare)
            chance = chance * free
            for place in filter(None, places):
                meets, there = self._meets(x, y, *place, others, TALL_ONE * AS_TALL[tried] + spare)
                chance = chance * (1 - meets * _fades(there - far))              # and is it met first?
            i = int((chance - 0.01 * np.hypot((x - x[0]) * w / h, y - y[0]) / stud).argmax())
            if chance[i] > LEAVES or not spare:
                return (float(x[i]) - u.fx, float(y[i]) - u.fy) if chance[i] > 0.1 else None

    def _is_nearer(self, u, place):
        """Whether a click there is at the height of another one of its units, and in the picture closer to that one's middle than to its
        own. When they stand right behind each other it is as close to both: then its left and its right are all there is to click."""
        (h, w), (below, above) = self.frame.shape[:2], OPENS[1]
        x, y, beside = u.fx + place[0], u.fy + place[1], abs(place[0]) - 1 / w
        return any(o is not u and o.side == u.side and abs(x - o.fx) < beside and below <= (o.fy - y) * h / w / stud <= above
                   for o in self.match.units for stud in [max(1e-6, self._stud(o))])

    def _waits(self, u, place, money):
        """By touch: whether a tap there would buy a level for one that stands in front of this one, and this one would get the credit: the card doesn't
        tell whose it is. That one gets its levels by itself, so this one waits. But not while there is less money than its last one cost: maybe the
        tap opens this one after all. And the card of a booster tells."""
        def takes(o):
            return o.fy > u.fy and self._meets(u.fx + place[0], u.fy + place[1], o.fx, o.fy)[0] > 0.3
        return any(o.side == u.side and not o.maxed and o.last_cost <= money and o.misses < len(AIMS) and o.again_at < math.inf
                   and _in_reach(o) and not self._slot(o.slot).booster and takes(o) for o in self.match.units)

    def _note_odd(self, card, img):
        """A price that it can't read, or that this unit can't have. It holds nothing up, but a report has to tell why."""
        m = self.match
        m.odd[card.digits] += 1
        if card.buttons and img is not None and not layout.now.touch:           # there something of another app can lie over it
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
        if click and layout.now.touch:                   # the first way was a tap on that button, if it was there. Taps can get lost
            hands.key("E")
            return True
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
            up, side = (0, 0) if layout.now.touch else (h // 2, w // 4)          # beside them there can be names, and the chat
            self.match.row = img[max(0, y - up):y + h + up, max(0, x - side):last + w + side].copy()

    def _in_vain(self, opened, theirs, front, pressed, clicked, enough):
        """Notes for a report what it saw when it tried to upgrade a unit and nothing came of it, and keeps the card's buttons. When
        that goes on and no unit got better in this match, though there is enough money, the log says it, too."""
        card, img, _ = opened
        saw = ("no card" if card is None else "a card that said MAX" if card.most else
               f"a card that said ${card.price:,}{'' if card.exact else ' or more'}" if card.price else "a card with a price it can't read")
        saw += " of another player" if theirs else " of a unit in front" if front else ""
        key, more = ("Upgrade", "a second tap on it") if layout.now.touch else ("E", "a click on its button")
        self.match.vain[saw + (f", {key} and {more} took nothing" if clicked else f", {key} took nothing" if pressed
                               else f", {key} not pressed")] += 1
        self._keep(card, img)
        m = self.match
        m.failed += enough and not m.ups
        if m.failed == NO_UPGRADES and not m.ups:
            m.failed += 1                                # once in a match
            self.log(self.name, "no unit got better in this match so far, though there is enough money. The tries to upgrade one saw: "
                     + ", ".join(f"{n} x {what}" for what, n in m.vain.most_common()))

    def _opens_a_maxed(self, u, at):
        """Whether a click there most likely opens one in front of this unit that has all its levels. When the card says MAX, that tells nothing
        about this one then."""
        (h, w), rest = self.frame.shape[:2], 1.0
        _, far = self._meets(at[0] / w, at[1] / h, u.fx, u.fy)
        for o in self.match.units:
            if o is not u and o.side == u.side and o.maxed:
                meets, there = self._meets(at[0] / w, at[1] / h, o.fx, o.fy)
                rest *= 1 - float(meets * _fades(there - far))
        return rest < 0.5

    def _levels_went_there(self, u, them):
        """A unit is at its highest level, and that is more than was bought for it: others were clicked, and this one opened. Those are the ones
        whose clicks were the most likely to meet this one instead, or the nearest one if the camera has turned since. They don't have what
        this one has too much, and get clicked somewhere else. Returns whether there is one."""
        (h, w), u.level, found = self.frame.shape[:2], MAX_LEVEL, False
        backs, least = BACKS if layout.now.touch and not (self.match.view or self.match.backs) else (None,), BLAMED[layout.now.touch]
        size = (FRONT, TALL_ONE + SPARE) if layout.now.touch else ()             # as large as it was at most when it aimed past it

        def likely(o):
            if not o.hit or math.dist(o.hit_at or (o.fx, o.fy), (o.fx, o.fy)) > MOVED:
                return least + BEHIND - math.hypot(o.fx - u.fx, (o.fy - u.fy) * h / w)
            place = o.fx + o.hit[0], o.fy + o.hit[1]
            chance = 0.0
            for back in backs:
                (meets, near), (_, far) = self._meets(*place, u.fx, u.fy, *size, back=back), self._meets(*place, o.fx, o.fy, back=back)
                chance += float(meets * _fades(near - far)) / len(backs)
            return chance
        for o in sorted((o for o in them if o is not u and o.side == u.side and o.paid and not o.sure), key=likely, reverse=True):
            many = min(MAX_LEVEL - 1 - len(u.paid), len(o.paid))
            if many < 1 or likely(o) <= least:
                break
            u.paid, o.paid, found = u.paid + o.paid[-many:], o.paid[:-many], True
            o.level, o.last_cost = 1 + len(o.paid), (self._slot(o.slot).price or o.last_cost, *o.paid)[-1]
            o.needs, o.most, o.misses, o.aim = 0, 0, max(1, o.misses), (o.aim + 1) % len(AIMS)
        return found

    def _by_its_card(self, u, card, money):
        """About what a level cost that only its card tells of: there is another price on it now. 0 if there isn't. Late in a night as much
        money can come in meanwhile as it cost, and then there is no less of it. There is PLENTY by then."""
        first = self._grab() if card is not None and not card.most and u.next_cost * PLENTY <= money else None
        if first is None or not says_else(card, first):
            return 0
        time.sleep(0.1)                                  # what only comes by in front of it is somewhere else then: an enemy's green bar
        again = self._grab()
        if again is None or not says_else(card, again) or says_else(unit_card(first), again) or says_else(unit_card(again), first):
            return 0
        return min(max(u.next_cost, card.price), round(u.last_cost * NEXT_PRICE))

    def _went_up(self, u, cost, about=False):
        """Notes the new level of a unit. What its card says now, and the money that is left. about: it only knows about what that cost."""
        if not about:
            self._costs(u, cost, False)
        was, u.last_cost, u.level, u.needs, u.misses, u.vain, u.most = u.last_cost, cost, u.level + 1, 0, 0, 0, 0
        u.paid += cost,
        self.match.spent += cost
        self.match.ups += 1
        self.stats["upgrades"] += 1
        self.log(self.name, f"upgraded a slot {u.slot} unit to level {u.level} for {'about ' * bool(about)}${u.last_cost:,}")
        for n in range(layout.now.looks if layout.now.touch else 1):
            img = self._grab() if n else self._now(after=SETTLES_S)
            card, money = self._read_card(img), self.money.read(img) if img is not None else None
            if u.level < MAX_LEVEL or card is None or card.most or not card.price:
                break                                    # at the top its card says so, but maybe a moment after the money is gone
        if card is not None and card.most and not (layout.now.touch and u.level >= MAX_LEVEL):
            again = self._read_card(self._grab())           # only if it says so twice: nothing clicks that unit after that
            card = card if again is None else again
        if card is not None and card.price > cost * NEXT_PRICE:              # no upgrade costs that much, so it was read wrong
            if layout.now.touch and card.price <= was * NEXT_PRICE:          # or a wave has ended meanwhile, and brought some of it back
                u.last_cost = min(was, card.price)
            else:
                card = replace(card, price=0)
        if card is not None and (card.most or card.price) and not self._is_in_front(card, u):        # it knows better
            u.level, u.needs = MAX_LEVEL if card.most else min(u.level, MAX_LEVEL - 1), card.price
            if card.exact:
                self._costs(u, card.price)
            if card.most:
                self._levels_went_there(u, self.match.units)
        return card, money

    def _paid(self, before, seconds, look=None, price=0):
        """The money that went away within `seconds`, or 0. New money keeps coming in and would soon hide what a unit
        cost, so this looks often. Should the game count the money down bit by bit, it waits for the end of that. It stops
        when look(picture, the money there) says that there is no use in waiting."""
        most = 0
        for _ in range(layout.now.looks_in(seconds)):
            time.sleep(0.1)
            img = self._shot()
            money = self.money.read(img) if img is not None else None
            if img is not None and look and not most and look(img, money):
                break
            if money is None:
                continue
            if before - money > max(5, most):
                if price and not most:                   # what a unit costs is known, what an upgrade does isn't. So that tells how the game does it
                    self.at_once = before - money >= GONE * price
                most = before - money
                if layout.now.touch and self.at_once:    # another picture would take a third of a second and show the same
                    return max(most, price)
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
        corner = picture[:min(h, round(layout.now.chat[1] * zoom)), :min(w, round(layout.now.chat[0] * zoom))].astype(np.int16)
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


def _is_shown(at):
    """Whether a place is to be seen there. On a phone some of the map is behind the buttons and the base's bar."""
    return at is not None and 0.05 < at[0] < 0.95 and not layout.inside(*at, [area for area in layout.now.hud if area not in layout.now.passes])


def has_turned(before, after, eye=None):
    """Whether these are two directions. Where there is hardly anything to be seen, the pictures as a whole have to tell."""
    angle = camera.Change(camera.small(before), camera.small(after), eye).angle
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


def _clickable(x, y, fx, fy):
    """Which of these places in the picture are on the map, or no further out than the spot of the unit they are for, and under no button."""
    x0, y0, x1, y1 = layout.now.play
    out = (x >= np.minimum(fx, x0)) & (x <= np.maximum(fx, x1)) & (y >= np.minimum(fy, y0)) & (y <= np.maximum(fy, y1))
    for a, b, c, d in layout.now.hud:
        out &= (x < a) | (x > c) | (y < b) | (y > d)
    return out


def _fades(studs):
    """1 far below none, 0 far above it, and a half at none: how large a unit is there turns with it."""
    return 1 / (1 + np.exp(np.clip(studs / FADES, -50, 50)))


def _in_reach(u):
    """Whether a unit is where a click hits it and nothing else. Coming back to a side can move one to the edge."""
    x0, y0, x1, y1 = layout.now.play
    more = 0.03 if u.fy < BUTTON else 0
    return x0 - more <= u.fx <= x1 + more and y0 <= u.fy <= y1 and not layout.inside(u.fx, u.fy, layout.now.hud)


def _refused(it, now):
    """A slot, or the spots for it: nothing came of that, so it rests, each time longer."""
    it.refused += 1
    it.cool_until = now + min(SLOT_COOL_MAX_S, SLOT_COOL_S * 2 ** (it.refused - 1))


def _lost(img, T):
    """The title of an end screen if it says that the night is lost, else None. It is red then, and golden after a won night.
    In a game in another language there is another text, so then the colour has to do. It is the only bright thing there: what is
    behind an end screen is dark. That can be red as well, and the larger the window, the further up the title is."""
    title = T.find(img, "you_lost")
    if title:
        return title if _red(img, title) else None
    place, (b, g, r) = _title(img)
    return place if ((r > BRIGHT) & (g < r // 3) & (b < r // 3)).mean() > 0.004 else None


def _has_title(img):
    """Whether that title is there for sure, red or golden: it is right in the middle, and all behind it is dark."""
    b, g, r = _title(img)[1]
    if (np.maximum(np.maximum(b, g), r) < DIMMED).mean() < 0.9:
        return False
    for colour in (g < r // 3, g > r // 2):
        lit = (r > BRIGHT) & (b < r // 3) & colour
        if lit.mean() > 0.004:
            left, right = np.percentile(np.nonzero(lit)[1], (2, 98)) / lit.shape[1]
            if abs(left + right - 1) < 0.08 and 0.2 < right - left < 0.84:       # it takes 0.19 to 0.29 of the picture
                return True
    return False


def _title(img):
    """Where that is, and the three colours there. What another app shows in front of it can be red as well, so that is black."""
    (h, w), (top, low) = img.shape[:2], TITLE_BY_TOUCH if layout.now.touch else TITLE
    place = Hit(w // 4, round(top * h), w // 2, round((low - top) * h), 0.0)
    part, over = img[place.y:place.y + place.h, place.x:place.x + place.w], layout.now.touch and layout.others_on(img) or ()
    if over:
        part = part.copy()
        for x0, y0, x1, y1 in over:
            part[max(0, round(y0) - place.y):max(0, round(y1) - place.y), max(0, round(x0) - place.x):max(0, round(x1) - place.x)] = 0
    return place, cv2.split(part)


def _is_under_another(img, hit):
    """On a phone: whether a window of another app lies over a part of that."""
    return any(x0 < hit.x + hit.w and hit.x < x1 and y0 < hit.y + hit.h and hit.y < y1 for x0, y0, x1, y1 in layout.others_on(img) or ())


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


def _lobby_button(img):
    """Where the button of the lobby can be in a window that isn't as wide as usual: how far down it is goes by the width. None for all others."""
    top = 0.28 * img.shape[1] / img.shape[0]
    return (0.8, top, 1, 0.85) if top < 0.45 and not layout.now.touch else None


def classify(img, T, games=()):
    """(screen, hits): error / end / choose / votes / lobby / match / loading, plus the buttons found. The screens it sees
    the most of come first, so that a look at a match is a quick one. games: the boxes that are "games" in the hits of the
    look before."""
    hits, (kind, button, number) = {}, roblox_box(img) or (None, None, None)
    if kind == "question":
        return kind if not layout.now.touch or in_the_game(img) else "loading", {}
    if kind == "error":
        return kind, {"button": button, "number": number}
    if kind:
        hits[kind] = button
    yes = yes_button(img) or T.find(img, "yes")
    again = not yes and (has_next(img) or has_lobby_button(img) and _has_title(img) or T.find(img, "play_again"))
    if again and not layout.now.touch:                   # there it only taps what it sees
        yes = yes_place(img)
    if yes:                                              # the speed button is there, too
        hits["yes"] = yes
        lost = _lost(img, T)
        if lost:
            hits["you_lost"] = lost
        return "end", hits
    if layout.now.touch and not kind and any(_is_under_another(img, at) for at in ([yes_place(img)] if has_next(img) else yes_places(img))):
        lost = _lost(img, T)                             # it is the end screen all the same, with something of another app over YES
        if has_lobby_button(img) or _has_title(img):
            return "end", {"strange": True, "covered": True, **({"you_lost": lost} if lost else {})}
    if again:
        return "end", {"strange": True}
    if layout.now.touch and not kind and phone_box(img):         # one it doesn't know is left to you
        return "question" if in_the_game(img) else "loading", {}
    a, b = T.find(img, "speed_1x"), T.find(img, "speed_15x")
    if a or b:
        hits["speed"] = ("1x", a) if a and (not b or a.score > b.score) else ("1.5x", b)
        return "match", hits
    if enchant.is_open(img):                             # beside it there is still the button of the lobby, and from there it would walk off
        return "enchant", hits
    for name, screen in (("choose_game", "choose"), ("votes", "votes"), ("lobby_swords", "lobby")):
        found, pair = T.find(img, name, region=_lobby_button(img) if screen == "lobby" else None), ()
        if found and screen == "choose" and not 0.85 < found.scale / min(img.shape[1] / 1280, img.shape[0] / 612) < 1.15:
            pair = two_games(img, games)                 # the title of another size is the one on the page of Endless
            if pair and layout.now.touch and found.scale > NIGHTS_TITLE * pair[0].w / 67:
                pair = ()                                # on a phone it's the size of its letters that differs, by whole points
        if found:
            return screen, {**hits, "games": pair} if pair else {**hits, name: found}
    pair = two_games(img, games)
    if pair:
        return "choose", {**hits, "games": pair}
    return "votes" if is_votes(img) else "loading", hits
