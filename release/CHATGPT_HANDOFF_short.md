**FNTD Legacy macro: instructions for ChatGPT**
Improve the attached Python base (FNTD-Looter-2-source.zip), don't rewrite it. Screen reading + normal mouse/keys only, no memory reading or injection.

**Goal:** Endless to wave 150, sell all units, Play Again, repeat.

**Already works:** finds screens, reads money, 1.5x, places units, remembers where they are, upgrades with E, Play Again. Never tested in a real match, only on screenshots.

**Keys:** 1-6 pick unit, click = place (green circle ok, red not), click unit = open card, E upgrade, Q close, X sell.

**Do in order:**
1. Get me to run one real match and send screenshots of the green circle, red circle and a unit card. Fix `preview_verdict` if it's wrong.
2. Read the wave (white text at top, `Wave 133/∞`; nights show `3/15`).
3. At wave 150, only if total is ∞, solo, and read 3 times in a row: stop placing, then click each unit in `match.units`, check its card opened, press X (scan code 0x2D), check it's gone. X must never be used anywhere else.
4. Let me set which unit is in each slot so it knows prices.
5. Priority: Freddy ($300, max 8) then Endo 02 ($600, max 4). Start cash is $300. First 6 units ASAP, then alternate placing and upgrading by most damage per $. Max level is 4. Skip boosters ("Endo" is a booster, "Endo 02" is not).
6. Fix: `_end` counts one result twice on a slow end screen; the F6 map picture can be taken behind a pop-up; warn if the camera moves.

**Testing:** Windows only. On Linux add `tests/conftest.py` that sets `ctypes.windll = MagicMock()`. Test that it never sells on a night, before 150, or from one bad wave read. Tell me what you did and didn't test.

**Ask me first:** my units in slot order, solo or not, my Roblox window size (1280x720 is best).
Macros can still break the rules, so it's at my own risk.
