"""Where the game has its things in the picture, as parts of its width and height. On a phone they aren't where they are in a window on
a PC: Roblox keeps a bar free at the top that is a lot higher there, on both sides it stays clear of the camera's hole, and the buttons to
walk and jump are there as well. How high and how wide all that is depends on the phone, so the areas are as large as it takes for any."""
import sys
from dataclasses import dataclass, field, replace

if hasattr(sys, "getandroidapilevel"):
    from .android import others_on
else:
    others_on = lambda img: ()          # Windows and Mac give a picture of the game alone


@dataclass(frozen=True)
class Layout:
    waves: tuple            # between these heights the wave counter is looked for,
    slash: tuple            # and there the middle of its text can be
    health: tuple           # between these heights is the bar of the base,
    base: tuple             # and this wide it can be when it is full
    regions: dict           # where the pictures of assets/templates are looked for, if that isn't where templates.json says
    play: tuple             # where units may go (clear of the HUD and the hotbar): x0, y0, x1, y1
    hud: tuple              # but not here
    still: tuple            # what stays in its place when the camera turns: the buttons, waves and base and money, the hotbar, you
    others: tuple           # and where something moves that is no enemy
    front: tuple            # what is in front of the map: the buttons, waves and base and money, the units, you
    hides: tuple            # and what is in front of the card above a unit: the wave, the base's health and the money
    chat: tuple             # how far from the top left Roblox's chat window may reach. On a PC it is as many pixels in every window,
    players: float          # and so is the width of the list of players on the right
    #                         on a phone they are parts of it as well
    names: tuple = ()       # on a phone, where there can be names and the chat: what others say, whose card is open, the list of players
    votes: tuple = ()       # and on the page with the votes, whose those are
    touch: bool = False     # whether the game is played by touch, on a phone
    look_s: float = 0.1     # so far apart are the pictures it takes while it waits for something to show up,
    looks: int = 1          # and so many it takes at least
    rest: float = 3.0       # after a look it rests so many times as long as that took. With 3 it uses a quarter of a processor core
    first: dict = field(default_factory=dict)            # where it looks for some of those pictures before it looks in all of `regions`
    passes: tuple = ()      # the one of `hud` that is only a small button: what goes past behind it isn't out of sight
    bar: tuple = ()         # on a PC the hotbar is further up the narrower a window is: from here to there across, and it begins at so
    #                         much of the height, and so much further down for each time that the window is as wide as high

    def still_in(self, w, h):
        """What stays in its place when the camera turns, in a picture of this size."""
        if not self.bar:
            return self.still
        x0, x1, begins, more = self.bar
        return *self.still, (x0, begins + more * w / h, x1, 1)

    def chat_of(self, w, h):
        """That in pixels, for a picture of this size."""
        return (self.chat[0] * w, self.chat[1] * h) if self.touch else self.chat

    def looks_in(self, seconds):
        """How many pictures it takes in so many seconds."""
        return max(self.looks, round(seconds / self.look_s))


MANAGER, MANAGER_BY_TOUCH = (0.895, 0.41, 1, 0.72), (0.85, 0.48, 1, 0.67)          # around the round button of the Unit Manager

PC = Layout(waves=(0.04, 0.2), slash=(0.06, 0.16), health=(0.08, 0.27), base=(0.355, 0.395), regions={},
            play=(0.07, 0.19, 0.93, 0.805), hud=(MANAGER,), passes=(MANAGER,),
            still=((0, 0, 1, 0.08), (0.27, 0, 0.73, 0.27), (0, 0.73, 0.08, 1), (0.28, 0.79, 0.72, 1), (0.8, 0.88, 1, 1), (0.43, 0.3, 0.57, 0.8)),
            bar=(0.28, 0.72, 0.68, 0.0714),
            others=((0, 0, 1, 0.08), (0.29, 0, 0.71, 0.2), (0.42, 0.2, 0.58, 0.26), (0.29, 0.8, 0.71, 1), (0, 0.73, 0.07, 1),
                    (0.45, 0.42, 0.55, 0.72)),
            front=((0, 0, 1, 0.08), (0.29, 0, 0.71, 0.21), (0.42, 0.2, 0.58, 0.26), (0.29, 0.79, 0.71, 1), (0, 0.73, 0.07, 1), (0.85, 0.9, 1, 1),
                   (0.45, 0.33, 0.55, 0.72)),
            hides=((0.29, 0, 0.71, 0.22), (0.4, 0, 0.6, 0.27)),
            chat=(500, 350), players=200)

# from the pictures of a Galaxy A55, where the bar at the top is 0.15 of the height. On other phones that is 0.07 to 0.18
PHONE = Layout(waves=(0.06, 0.28), slash=(0.08, 0.26), health=(0.10, 0.33), base=(0.29, 0.395),
               regions={"votes": (0.12, 0.09, 0.88, 0.32), "lobby_swords": (0, 0.1, 1, 1), "naughty_or_nice": (0.1, 0.08, 0.9, 0.5)},
               first={"lobby_swords": (0.8, 0.45, 1, 0.85)},             # there it is on a PC and on every phone so far, and that is a tenth of the work
               play=(0.05, 0.16, 0.93, 0.805),
               #    Roblox's buttons, waves and money, FEEDBACK, this app's own bar, Sprint and jump, the speed button, the one of the Unit Manager
               hud=((0, 0, 0.29, 0.2), (0.29, 0, 0.71, 0.33), (0.76, 0, 1, 0.13), (0.89, 0, 1, 0.8), (0.72, 0.70, 1, 1), (0, 0.72, 0.13, 1),
                    MANAGER_BY_TOUCH), passes=(MANAGER_BY_TOUCH,),
               still=((0, 0, 0.26, 0.18), (0.27, 0, 0.73, 0.33), (0.76, 0, 1, 0.13), (0.89, 0, 1, 0.8), (0.72, 0.72, 1, 1), (0, 0.72, 0.3, 1),
                      (0.28, 0.79, 0.72, 1), (0.43, 0.33, 0.57, 0.8)),
               others=((0, 0, 0.26, 0.18), (0.29, 0, 0.71, 0.29), (0.42, 0.29, 0.58, 0.33), (0.76, 0, 1, 0.13), (0.89, 0, 1, 0.8),
                       (0.72, 0.72, 1, 1), (0, 0.72, 0.13, 1), (0.29, 0.79, 0.71, 1), (0.45, 0.42, 0.55, 0.72)),
               front=((0, 0, 0.26, 0.18), (0.42, 0.1, 0.58, 0.33), (0.29, 0.15, 0.71, 0.31), (0.76, 0, 1, 0.13), (0.89, 0, 1, 0.8),
                      (0.72, 0.72, 1, 1), (0, 0.72, 0.13, 1), (0.29, 0.79, 0.71, 1), (0.45, 0.33, 0.55, 0.72)),
               hides=((0.29, 0, 0.71, 0.29), (0.4, 0, 0.6, 0.33)),
               chat=(0.42, 0.65), players=0.25, names=((0, 0, 0.42, 0.65), (0.75, 0, 1, 0.55)), votes=((0, 0.29, 1, 0.44),), touch=True, look_s=0.35, looks=3, rest=1.0)

# on a tablet of 3 to 2 and on a folding phone that is open. In the game's bar everything goes by the width there, so that is small and begins higher up
NARROW = 1.55           # so many times as wide as high those are at most
OPEN = replace(PHONE, hud=PHONE.hud + ((0.28, 0.755, 0.72, 1),))

now = PHONE if hasattr(sys, "getandroidapilevel") else PC               # the one in use


def fit(img):
    """On a phone: which one it is for a picture of this shape."""
    global now
    if now is PHONE or now is OPEN:
        now = OPEN if img.shape[1] < NARROW * img.shape[0] else PHONE


def front_of(img):
    """What is in front of the map on this picture. On a phone that can be something of another app as well."""
    h, w = img.shape[:2]
    part = lambda at, long: min(max(at / long, 0), 1)
    return now.front + tuple((part(x0, w), part(y0, h), part(x1, w), part(y1, h)) for x0, y0, x1, y1 in others_on(img) or ())


def inside(x, y, areas):
    """Whether a place is in one of these areas."""
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in areas)
