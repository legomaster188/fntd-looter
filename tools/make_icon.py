"""Draws the app's icon: python tools/make_icon.py writes assets/icon.png, icon.ico (Windows) and icon.icns (Mac)."""
import struct
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter import ui  # noqa: E402


def icon(size):
    """Two eyes looking out of the dark."""
    k = 4 if size < 256 else 2
    n = size * k
    at = lambda share: max(1, round(n * share))
    colour = np.empty((n, n, 3), np.uint8)
    colour[:] = ui.bgr("#1677E6")
    for x in (0.32, 0.68):
        for r, c in ((0.155, "#FFFFFF"), (0.075, "#10233D")):
            cv2.circle(colour, (at(x), at(0.5)), at(r), ui.bgr(c).tolist(), -1, cv2.LINE_AA)
    alpha = (ui.cover(n, n, n * 0.23) * 255).astype(np.uint8)
    return cv2.resize(np.dstack([colour, alpha]), (size, size), interpolation=cv2.INTER_AREA)


def png(size):
    return cv2.imencode(".png", icon(size))[1].tobytes()


def ico(sizes):
    pics, at = [png(s) for s in sizes], 6 + 16 * len(sizes)
    head = struct.pack("<HHH", 0, 1, len(sizes))
    for s, p in zip(sizes, pics):
        head += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(p), at)
        at += len(p)
    return head + b"".join(pics)


def icns():
    body = b"".join(kind + struct.pack(">I", len(p) + 8) + p for kind, p in
                    ((b"ic07", png(128)), (b"ic08", png(256)), (b"ic09", png(512)), (b"ic10", png(1024))))
    return b"icns" + struct.pack(">I", len(body) + 8) + body


if __name__ == "__main__":
    (ROOT / "assets" / "icon.png").write_bytes(png(256))
    (ROOT / "assets" / "icon.ico").write_bytes(ico((16, 20, 24, 32, 40, 48, 64, 128, 256)))
    (ROOT / "assets" / "icon.icns").write_bytes(icns())
