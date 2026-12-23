"""Builds the two fonts the macro reads. assets/glyphs.json comes from labelled money crops
(tests/money/<value>_<anything>.png, cut from 1280x720 frames), assets/wave_glyphs.json from the wave counters
of the saved frames (tests/frames/waves.json has the answers). Half of each builds the font; run tests to check
the rest.

  python tools/build_glyphs.py [--all]
"""
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter.vision import (ASSETS, WaveReader, _glyph_boxes, _lines, _norm, green_text,  # noqa: E402
                           ui_scale, white_text)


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


def cut_counter(path, answer):
    """(label, mask, line boxes) of one frame's wave counter, or None."""
    label = "Wave" + answer
    img = cv2.imread(str(path))
    h, w = img.shape[:2]
    mask = white_text(img[:int(0.25 * h), int(0.3 * w):int(0.7 * w)])
    line = next((ln for ln in WaveReader.lines(mask, ui_scale(img)) if len(ln) >= len(label)), None)
    return (label, mask, line[:len(label)]) if line else None


def save(name, cuts):
    out = [{"c": c, "a": round(box[2] / box[3], 3), "v": [round(float(x), 3) for x in _norm(mask, box)]}
           for label, mask, line in cuts for c, box in zip(label, line)]
    (ASSETS / name).write_text(json.dumps(out))
    print(f"{name}: {len(out)} glyphs from {len(cuts)} pictures; chars", ascii("".join(sorted({d["c"] for d in out}))))


def main():
    crops = sorted((ROOT / "tests" / "money").glob("*.png"))
    use = crops if "--all" in sys.argv else crops[::2]
    money = {p.name: cut(p) for p in use}
    save("glyphs.json", [c for c in money.values() if c])
    frames = ROOT / "tests" / "frames"
    answers = json.loads((frames / "waves.json").read_text(encoding="utf-8"))
    names = sorted(answers) if "--all" in sys.argv else sorted(answers)[::2]
    waves = {n: cut_counter(frames / f"match_{n}.png", answers[n]) for n in names}
    save("wave_glyphs.json", [c for c in waves.values() if c])
    skipped = [n for n, got in {**money, **waves}.items() if not got]
    if skipped:
        print("skipped (line didn't match its label):", ", ".join(skipped))


if __name__ == "__main__":
    main()
