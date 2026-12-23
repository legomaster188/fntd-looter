"""The game's screens in windows of other shapes. There are only pictures of 1280x720 windows, so these are put together
again the way Roblox lays them out: boxes stretch with the window, a text keeps its proportions and is as big as its box
allows, outlines are 3 pixels thick at any size. The places of the YES button are known from windows of five sizes."""
from pathlib import Path

import cv2
import numpy as np

SCREENS = Path(__file__).parent / "screens"
W, H = 1280, 720
YES = (470, 585, 618, 625)                      # its outline: x0, y0, x1, y1
LOBBY = (662, 585, 810, 625)

# what windows people really have: Roblox's normal window, maximized on small and big screens, half of a screen, ...
WINDOWS = [(816, 638), (800, 599), (784, 561), (1024, 768), (1000, 700), (1280, 720), (1280, 984), (1366, 705), (1366, 768),
           (1536, 793), (1600, 837), (1920, 1017), (1920, 1080), (960, 1017), (683, 705), (2560, 1377), (2560, 1440),
           (3440, 1377), (3440, 1440), (3840, 2097)]


def _bigger(im, s):
    return cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)


def _put(out, piece, cx, cy):
    """Pastes a piece with its middle at a place given as fractions."""
    h, w = out.shape[:2]
    ph, pw = piece.shape[:2]
    x, y = int(round(cx * w - pw / 2)), int(round(cy * h - ph / 2))
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w, x + pw), min(h, y + ph)
    out[y0:y1, x0:x1] = piece[y0 - y:y1 - y, x0 - x:x1 - x]


def _text(out, src, box, size):
    """Copies a text over at `size` times its size, to the same fractions of the window."""
    x0, y0, x1, y1 = box
    _put(out, _bigger(src[y0:y1, x0:x1], size), (x0 + x1) / 2 / W, (y0 + y1) / 2 / H)


def _outlined(out, box, color, thick=3):
    h, w = out.shape[:2]
    x0, y0, x1, y1 = (int(round(v)) for v in (box[0] / W * w, box[1] / H * h, box[2] / W * w, box[3] / H * h))
    out[y0:y1, x0:x1] = color
    out[y0 + thick:y1 - thick, x0 + thick:x1 - thick] = 0


def _icons(out, src, size):
    """Speed and settings: round in every window, and as big as its width allows."""
    for y in (575, 666):
        _put(out, _bigger(src[y - 33:y + 33, 12:80], size), 46 / W, y / H)


def _sizes(w, h, how):
    """How big a text may turn out: held back by the window's width, or by its height."""
    sx, sy = w / W, h / H
    return {"width": min(sx, 1.6 * sy), "height": min(sy, 1.6 * sx)}[how]


def end(w, h, how="height", won=False, shown=("title", "again", "yes")):
    """The end screen in a w x h window. `how`: what holds the size of its texts back."""
    src = cv2.imread(str(SCREENS / "end_lost_1.jpg"))
    s, sx, sy = _sizes(w, h, how), w / W, h / H
    bare = src.copy()
    for x0, y0, x1, y1 in ((430, 140, 850, 236), (525, 500, 752, 535), (465, 580, 815, 630), (548, 650, 732, 672), (5, 540, 85, 702)):
        bare[y0:y1, x0:x1] = np.median(bare[y0:y1, x0:x1].reshape(-1, 3), axis=0)
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    _icons(out, src, sx)
    if "title" in shown:
        title = src[143:195, 432:848].copy()
        if won:                                                     # the same letters in another order and colour
            title = np.hstack([title[:, 200:], title[:, :200]])[:, :, [2, 2, 0]]
        _put(out, _bigger(title, s), 0.5, 169 / H)
        _text(out, src, (600, 214, 690, 234), s)
    if "again" in shown:
        _text(out, src, (527, 505, 750, 533), s)
    if "yes" in shown:
        _outlined(out, YES, (0, 250, 0))
        _text(out, src, (521, 595, 568, 616), min(sy, sx * 117 / 44))           # its own box holds it back: 117 x 25
        _outlined(out, LOBBY, (20, 20, 120))
        _text(out, src, (677, 598, 794, 613), min(sx, sy * 25 / 15))
    _text(out, src, (550, 652, 730, 670), s)
    return out


def choose(w, h, how="height"):
    """The first page of the night picker."""
    src = cv2.imread(str(SCREENS / "choose_1.jpg"))
    bare = src.copy()
    bare[170:320, 415:860] = 0
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    _text(out, src, (500, 182, 780, 214), _sizes(w, h, how))
    _text(out, src, (558, 240, 706, 313), _sizes(w, h, how))
    return out


def votes(w, h, how="height"):
    """What everyone picked, before the night starts."""
    src = cv2.imread(str(SCREENS / "votes_1.jpg"))
    bare = src.copy()
    bare[95:135, 410:865] = 0
    bare[655:685, 400:880] = 0
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    _text(out, src, (412, 96, 866, 134), _sizes(w, h, how))
    _text(out, src, (404, 658, 876, 682), _sizes(w, h, how))
    return out


def match(img, w, h, counter, money=None):
    """A picture of a match, or any other. `counter` and `money`: where the waves and the money stand in it. In a real
    800x599 window the first are as high as the window allows, the second is in between."""
    bare = img.copy()
    bare[540:702, 5:85] = np.median(img[540:702, 5:85].reshape(-1, 3), axis=0)
    out = cv2.resize(bare, (w, h), interpolation=cv2.INTER_AREA if w < W else cv2.INTER_LINEAR)
    _icons(out, img, w / W)
    for place, size in ((counter, _sizes(w, h, "height")), (money, (w / W + h / H) / 2)):
        if place:
            ys, xs = place
            _text(out, img, (xs.start, ys.start, xs.stop, ys.stop), size)
    return out


def popup(img, size=1.0):
    """Roblox's own Join Event pop-up on top of a picture: 400 x 426 pixels in a window of any size, in the middle of what is
    below Roblox's own buttons."""
    out, h = img.copy(), img.shape[0]
    piece = _bigger(cv2.imread(str(SCREENS / "match_popup_over_end.jpg"))[176:602, 438:842], size)
    _put(out, piece, 0.5, max((h + 58) / 2, piece.shape[0] / 2) / h)
    return out
