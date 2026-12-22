"""Builds assets/glyphs.json from labelled money crops (tests/money/<value>_<anything>.png,
cut from 1280x720 frames). Half the crops build the glyphs; run tests to check the rest.

  python tools/build_glyphs.py [--all]
"""
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from looter.vision import ASSETS, _glyph_boxes, _lines, _norm, green_text  # noqa: E402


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


def main():
    crops = sorted((ROOT / "tests" / "money").glob("*.png"))
    use = crops if "--all" in sys.argv else crops[::2]
    out, skipped = [], []
    for p in use:
        got = cut(p)
        if not got:
            skipped.append(p.name)
            continue
        label, mask, line = got
        for c, box in zip(label, line):
            out.append({"c": c, "a": round(box[2] / box[3], 3), "v": [round(float(x), 3) for x in _norm(mask, box)]})
    (ASSETS / "glyphs.json").write_text(json.dumps(out))
    print(f"{len(out)} glyphs from {len(use) - len(skipped)} crops; chars {''.join(sorted(set(d['c'] for d in out)))}")
    if skipped:
        print("skipped (line didn't match its label):", ", ".join(skipped))


if __name__ == "__main__":
    main()
