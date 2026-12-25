"""Builds the two fonts the macro reads. assets/glyphs.json comes from labelled money crops
(tests/money/<value>_<anything>.png, cut from 1280x720 frames), half of them; run tests to check the rest.
assets/wave.png has the letters of the wave counter side by side, cut from the saved frames (tests/frames/waves.json
says what stands there). assets/boosters has what is on the cards of the units that only make others stronger.

  python tools/build_glyphs.py [--all]
"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter.vision import ASSETS, PriceReader, WaveReader, _glyph_boxes, _lines, _norm, green_text  # noqa: E402

TOP, HIGH, WIDE = 75, 27, 24            # where the letters of the wave counter are in a 1280x720 frame, with their edge
BOOSTERS = {"endo": ("match_night_15x.jpg", "2")}        # the picture to cut its card from, and in which slot it is there


def cut(path):
    """(label, mask, line boxes) of one crop, or None when the line doesn't fit the label."""
    label = "$" + path.stem.split("_")[0]
    img = cv2.imread(str(path))
    mask = green_text(img)
    lines = [ln for ln in _lines(_glyph_boxes(mask, 1.0)) if len(ln) >= 2]
    if not lines:
        return None
    line = max(lines, key=len)
    return (label, mask, line) if len(line) == len(label) else None


def letters(answers):
    """The letters of the wave counter, each at its darkest, so that hardly anything of what is behind them is left."""
    seen = defaultdict(list)
    for name, answer in answers.items():
        img, text = cv2.imread(str(ROOT / "tests" / "frames" / f"match_{name}.png")), "Wave " + answer
        if img.shape[1] != 1280:
            continue
        left = math.ceil(640 - len(text) * WaveReader.STEP / 2) - WaveReader.EDGE
        for i, c in enumerate(text):
            x = left + round(i * WaveReader.STEP)
            seen[c].append(img[TOP:TOP + HIGH, x:x + WIDE].min(axis=2))
    out = []
    for c in WaveReader.LETTERS:
        letter = np.min(seen[c], axis=0)
        _, parts, stats, _ = cv2.connectedComponentsWithStats((letter > 90).astype(np.uint8), connectivity=8)
        own = (parts == 1 + stats[1:, cv2.CC_STAT_AREA].argmax()).astype(np.uint8)
        out.append(np.where(cv2.dilate(own, np.ones((3, 3), np.uint8)) > 0, letter, 0))
    return np.hstack(out).astype(np.uint8)


def card(screen, slot):
    low, row = PriceReader().cards(cv2.imread(str(ROOT / "tests" / "screens" / screen)))
    return PriceReader.picture(low, row[slot]).round().astype(np.uint8)


def main():
    (ASSETS / "boosters").mkdir(exist_ok=True)
    for name, (screen, slot) in BOOSTERS.items():
        (ASSETS / "boosters" / f"{name}.png").write_bytes(cv2.imencode(".png", card(screen, slot))[1])
    crops = sorted((ROOT / "tests" / "money").glob("*.png"))
    use = crops if "--all" in sys.argv else crops[::2]
    money = {p.name: cut(p) for p in use}
    cuts = [c for c in money.values() if c]
    out = [{"c": c, "a": round(box[2] / box[3], 3), "v": [round(float(x), 3) for x in _norm(mask, box)]}
           for label, mask, line in cuts for c, box in zip(label, line)]
    (ASSETS / "glyphs.json").write_text(json.dumps(out))
    print(f"glyphs.json: {len(out)} glyphs from {len(cuts)} pictures; chars", "".join(sorted({d["c"] for d in out})))
    skipped = [n for n, got in money.items() if not got]
    if skipped:
        print("skipped (line didn't match its label):", ", ".join(skipped))
    answers = json.loads((ROOT / "tests" / "frames" / "waves.json").read_text(encoding="utf-8"))
    (ASSETS / "wave.png").write_bytes(cv2.imencode(".png", letters(answers))[1])


if __name__ == "__main__":
    main()
