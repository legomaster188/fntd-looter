**FNTD Legacy macro: instructions for ChatGPT**
Improve the Python code at https://github.com/legomaster188/fntd-looter (or the attached zip), don't rewrite it. Screen reading + normal mouse/keys only, no memory reading or injection.

**Goal:** Endless to wave 150, sell all units, Play Again, repeat.

**Already there:** reads money and wave, sets 1.5x, places units, upgrades them to level 4, sells everything at the wave I set, Play Again, several accounts with their own settings. Never tested in a real match, only on screenshots.

**Keys:** 1-6 pick unit, click = place (green circle ok, red not), click unit = open card, E upgrade, Q close. It sells with the red button on the card, never with X.

**Do in order:**
1. Get me to run one real match and send screenshots of the green circle, red circle, a unit card, and an Endless run ending (set "Endless until" to 5). Fix `preview_verdict` and `sell_button` if they're wrong.
2. Let me set which unit is in each slot so it knows prices.
3. Priority: Freddy ($300, max 8) then Endo 02 ($600, max 4). Start cash is $300. First 6 units ASAP, then alternate placing and upgrading by most damage per $. Skip boosters ("Endo" is a booster, "Endo 02" is not).
4. Warn if the camera moves: saved unit spots are screen positions.

**Testing:** `python -m pytest tests` on Windows or a Mac. On Linux only `tests/test_vision.py` runs. It must never sell on a night or before the wave I set. Tell me what you did and didn't test.

**Ask me first:** my units in slot order, solo or not, my Roblox window size (1280x720 is best).
Macros can still break the rules, so it's at my own risk.
