"""The game's Enchant page. The app leaves it alone, and only has to know that it is open: beside it there is still the button of the lobby, and by
that it would walk off to an elevator while you are at it."""
import functools

import cv2
import numpy as np

from .vision import DOTS, LETTERS, Hit

TITLED = 139, 39                        # the white box with ENCHANTS in it, in pixels of a window of 1024 x 576
TITLES = 14.9                           # how wide the letters in it are at most: the game rounds that down, and on a phone in steps of
SIZES = np.geomspace(1.05, 0.85, 14)    # several pixels

FINE = 2                                # a dot of a letter is compared at so many points across and down
SLACK = 2                               # a line can be so many dots beside its place
DARK = 60                               # letters are brighter than that
LIKE, EACH = 0.68, 0.45                 # so much a line looks like a text that it is, all of it and each letter
FONT = dict(zip(LETTERS, DOTS))


@functools.lru_cache(2000)
def _shape(text, soft=0.0, beside=8):
    """What a text looks like, with so many free dots on both sides of it, and a free row of them above and below. soft: how blurred it is."""
    dots = np.pad(np.hstack([FONT[letter] for letter in text]), ((1, 1), (beside, beside)))
    dots = np.kron(dots, np.ones((FINE, FINE), np.float32))
    return cv2.GaussianBlur(dots, (0, 0), soft * FINE) if soft else dots


def _soft(size):
    """Letters that are only so many pixels wide have no sharp edges."""
    return round(0.35 * 8 / size, 1) if size < 16 else 0.0


def _strip(light, x, y, size, many):
    """That line of the picture, with `many` letters of so many pixels: its middle is at (x, y). Each dot of them becomes FINE points."""
    step, wide, high = size / 8 / FINE, FINE * (8 * many + 2 * SLACK), FINE * (10 + 2 * SLACK)
    x0, y0 = x - wide / 2 * step, y - high / 2 * step
    left, top, several = max(0, int(x0) - 3), max(0, int(y0) - 3), max(1, round(step))
    part = light[top:max(top, int(y0 + high * step) + 4), left:max(left, int(x0 + wide * step) + 4)]
    if min(part.shape) < 4:
        return np.zeros((high, wide), np.float32)
    way = np.array([[step, 0, x0 - left + step / 2 - 0.5], [0, step, y0 - top + step / 2 - 0.5]])
    return cv2.warpAffine(cv2.blur(part, (several, several)) if several > 1 else part, way, (wide, high),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)


def _even(strip):
    """What is bright there becomes 1, whatever its colour: the names go from one colour to another."""
    return strip / np.maximum(cv2.dilate(strip, np.ones((2 * len(strip) + 1, 12 * FINE + 1), np.uint8)), DARK)


def _alike(a, b):
    """How much each of these pictures is like the one next to it in the other row, -1 to 1."""
    a, b = (one.reshape(len(one), -1) - one.reshape(len(one), -1).mean(axis=1, keepdims=True) for one in (a, b))
    return (a * b).sum(axis=1) / np.maximum(1e-3, np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))


def _likes(strip, text, size):
    """(how much the middle of that strip looks like a text, how much each of its letters does)"""
    like, none = _shape(text, _soft(size)), np.zeros(1)
    beside = (strip.shape[1] - like.shape[1]) // 2 - FINE * SLACK
    part = strip[:, beside:strip.shape[1] - beside] if beside > 0 else strip
    if part.shape[1] < like.shape[1] or part.std() < 0.05:
        return 0.0, none
    _, much, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(part, like, cv2.TM_CCOEFF_NORMED))
    if much < LIKE - 0.1:
        return much, none
    wide, letters = 8 * FINE, range(1, len(text) + 1)
    there = part[y:y + like.shape[0], x:x + like.shape[1]]
    return much, _alike(*(np.stack([one[:, i * wide:(i + 1) * wide] for i in letters]) for one in (there, like)))


def _says(light, text, x, y, size):
    """Whether that text stands there."""
    much, each = max((_likes(_even(_strip(light, x, y, one, len(text) + 2)), text, one) for one in size * SIZES), key=lambda one: one[0])
    return much >= LIKE - 0.1 and not (each < EACH).any()


def _title(img):
    """The white box with ENCHANTS in it, or None."""
    h, w = img.shape[:2]
    left, top = int(0.3 * w), int(0.1 * h)
    part = img[top:int(0.6 * h), left:int(0.7 * w)]
    white = cv2.inRange(part, (150, 150, 150), (255, 255, 255))
    for x, y, wide, high, much in cv2.connectedComponentsWithStats(white, connectivity=8)[2][1:].tolist():
        if wide < 60 or not 0.75 < wide / high / (TITLED[0] / TITLED[1]) < 1.35 or much > 0.5 * wide * high:
            continue
        s = min(wide / TITLED[0], high / TITLED[1])
        if _says(part[y:y + high, x:x + wide].max(axis=2), "ENCHANTS", wide / 2, high / 2 + 2 * s, TITLES * s):
            return Hit(left + x, top + y, wide, high, 1.0)
    return None


def is_open(img):
    """Whether that page is there."""
    return _title(img) is not None
