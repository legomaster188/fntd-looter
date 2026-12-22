# FNTD Looter 2: handoff for a coding agent

You are helping someone finish a macro for **Five Nights TD Legacy** (Roblox, Windows). The base already exists. Improve it; don't rewrite it.

**Attach with this file:** `FNTD-Looter-2-source.zip` (4.2 MB). It has the code, the button images, the money font and test screenshots. If you only have `FNTD-Looter-2-code.txt`, you can read the code but can't run it or its tests: ask for the zip.

## Goal

Farm **Endless**: play to wave 150, sell every unit so the run ends, press Play Again, repeat.

## Rules

- Screen reading plus normal mouse and keyboard only. No memory reading, injection, or scripts running inside Roblox.
- Never press `X` (sell) except in the end-of-run step below.
- Never click Back To Lobby, Notify Me, or anything in a shop.
- Don't count an action as done because you clicked. Check it on screen, as the base does with the money.
- Say plainly what you tested and what you didn't.

## What the base does

| File | Job |
|---|---|
| `app.py` | window, settings, night guide, hotkeys (F1 start/stop, F6 mark, F7 clear) |
| `looter/runner.py` | main loop; gives the mouse to one window at a time |
| `looter/bot.py` | decisions: `classify`, `_play`, `_place`, `_upgrade`, `_end` |
| `looter/vision.py` | money reader, button matching, green/red preview check, enemy path from motion |
| `looter/inputs.py` | mouse and keys; `SCAN` lists the only keys allowed |
| `looter/capture.py` | finds Roblox windows and screenshots them |

It already closes the Join Event pop-up, sets 1.5x speed, places units near the path, **remembers where it put each unit** (`match.units`), upgrades them, and presses Play Again. The user starts the first run; it can't walk to an elevator.

**It has never played a real match.** It was tested on real screenshots and a simulated match only.

## Game facts

- `1`-`6` picks a hotbar unit. A range circle follows the mouse: green = can place, red = can't. Left click places it.
- Click a placed unit to open its card. `E` upgrades, `Q` closes the card or cancels placing, `X` sells.
- The card floats beside the unit: name and level on top, then a green button (upgrade, `MAX` when finished), a blue one (targeting) and a red one (sell). Two test frames show it: `match_17609d4.png` and `match_2dd06fa.png`.
- Every unit has 4 levels. Selling returns half of what it cost.
- Endless map 1 starts with $300.
- The top of the screen shows `Wave 133/∞` in Endless and `Wave 3/15` on a night. White text, black outline.
- Endless rewards: wave 60 Random Present, 80 Exclusive Present, 100 Endo Present, 150 Exclusive Present. Nothing limited after 150. The author's runs reach 150 in about 34 minutes at 1.5x.
- A run pays out when it ends. Losing is a normal way to end it.

## Tasks, in order

### 1. Watch one real match first
Have the user run the base with one window and report back. Get screenshots of: the green circle, the red circle, an open unit card, and what happens after pressing `X` on a cheap unit. `preview_verdict` has never been checked against the real circle. Fix it from those screenshots before building on it.

### 2. Read the wave number
Add a reader for the wave text next to `MoneyReader`. The money reader looks for green text, so this needs a white-text mask and its own characters. Return `(wave, total)`, with `total = None` for `∞`. Answers for the bundled frames:

| `tests/frames/` | Wave | Money |
|---|---|---|
| `match_2dd06fa.png` (800x599) | 29/∞ | 50 |
| `match_17609d4.png` | 133/∞ | 403396 |
| `match_eb05c0.png` | 20/∞ | 2347 |
| `match_5f0708.png` | 3/15 | 750 |

The digits 4, 6, 7 and 8 never appear in these wave numbers, so ask the user for more screenshots.

### 3. End the run at wave 150
Add a setting `endless_end_wave` (default 150, 0 = off). Start only when all of these are true:
- the total is `∞`, never on a night
- the wave read 150 or more three times in a row
- the user is playing solo (other players' units would keep the run going)

Then stop placing and upgrading. For each unit in `match.units`: click it, check that its card opened, press `X`, check that it's gone, about 1.5 s apart. Retry misses. When the base falls, the existing end screen code presses Play Again.

`X` isn't in `SCAN` on purpose. Its scan code is `0x2D`. Allow it only through a separate `sell()` method that this step calls, and update the tests that ban it. If the macro was started mid-match it won't know about units placed earlier, so tell the user when units are left.

### 4. Let the user say which unit is in each slot
Right now the base tries unknown slots to learn their prices, which wastes early time. Add a unit name per slot and use the table below for price, limit and upgrade costs. Keep the money check as proof.

### 5. Priorities
- Starters first: **Freddy, then Endo 02**. Endo 02 costs $600, so it can't be the first unit on $300. It's about 5x Freddy's damage.
- Place the first 6 units as soon as they're affordable. After that, alternate placing and upgrading.
- Upgrade whatever adds the most damage per second per dollar. The base currently picks the cheapest guess.
- Skip boosters and supports. They need careful placement. Careful: **`Endo` is a booster, `Endo 02` is a damage unit.**
- Endless needs better spots than nights. Spots the user marks with F6 are used first, so suggest marking good ones.

### 6. Known problems
- `_end` adds a win or loss on every click, so a slow end screen counts twice. Endless always ends as a loss, so track the wave reached instead.
- The map picture used for F6 spots is taken on the first match frame. A pop-up or loading screen there can stop the spots from matching. Take it once the screen is clear.
- Saved unit positions are screen positions. If the camera moves, upgrades and selling miss. Detect that and warn.
- `_pick_upgrade` guesses when a unit is maxed. Use level 4.

## Testing

`pip install -r requirements.txt pytest`, then `python -m pytest tests` (45 tests in the zip).

The app only runs on Windows. In a Linux sandbox `test_vision.py` works, but `test_bot.py` needs this in `tests/conftest.py`:

```python
import ctypes
from unittest.mock import MagicMock
if not hasattr(ctypes, "windll"):
    ctypes.windll = MagicMock()
```

Add tests for the wave reader, for never selling on a night, for never selling before 150, and for one bad wave read not starting a sale.

## Ask the user first

1. Which unit is in each hotbar slot, in order?
2. Do they play Endless solo, and on which map?
3. What size is their Roblox window? The button images come from 1280x720, so that size is safest.

## Units

From the game in December 2026; updates can change them. DPS is damage divided by cooldown against one target, so AOE and explosion units do more than shown. Limit is how many you can place.

| Unit | Price | Limit | Type | DPS lvl 1 | DPS lvl 4 | Upgrades 2/3/4 |
|---|---|---|---|---|---|---|
| Freddy | 300 | 8 | Single | 20 | 40 | 500/750/1250 |
| Dark Frostbear | 400 | 3 | Cone + Slow | 50 | 115 | 500/600/800 |
| Freddy Frostbear | 400 | 3 | Pierce + Slow | 33 | 70 | 500/600/800 |
| Chica | 500 | 3 | Explosion | 12 | 20 | 800/1200/1500 |
| Pirate Withered Foxy | 500 | 3 | Single | 50 | 167 | 800/1400/2000 |
| Rockin Bonnie | 500 | 5 | AOE | 7 | 19 | 800/1200/1600 |
| Endo 02 | 600 | 4 | Single | 100 | 200 | 1200/1600/2200 |
| Foxy | 600 | 5 | Melee | 30 | 67 | 800/1200/2000 |
| Rockstar Freddy | 600 | 3 | Explosion | 10 | 43 | 800/1200/1600 |
| Present Boy | 750 | 3 | Explosion | 22 | 53 | 1000/1250/1400 |
| Baker Toy Chica | 800 | 3 | Explosion | 30 | 94 | 1400/2000/2500 |
| Toy Freddy | 800 | 3 | Single | 20 | 67 | 1000/1500/2000 |
| Withered Chica | 800 | 2 | Single | 50 | 139 | 1200/1500/2500 |
| Endo | 1000 | 2 | Single | 0 | 0 | 1700/2200/2500 |
| Toy Bonnie | 1000 | 3 | Dual | 40 | 100 | 1600/2000/3000 |
| Withered Foxy | 1200 | 3 | Dual | 50 | 200 | 1800/3000/5000 |
| Toy Chica | 1250 | 2 | Explosion | 33 | 100 | 2500/4000/6000 |
| Nutcracker Chica | 1500 | 3 | Single | 70 | 150 | 1500/2000/2500 |
| Frost Queen Ballora | 2000 | 2 | Support + Slow | 0 | 0 | 2400/2800/3600 |
| Rockstar Chica | 3000 | 3 | Explosion | 37 | 133 | 4000/6000/8000 |
| Withered Golden Freddy | 3000 | 4 | Single | 133 | 550 | 4000/6000/9000 |
| Golden Freddy | 4000 | 2 | Single | 83 | 250 | 7000/10000/15000 |
| Balloon Boy | 5000 | 3 | Explosion | 50 | 117 | 10000/15000/25000 |
| Marionette's Puppeteer | 5000 | 2 | AOE | 150 | 533 | 7000/10000/15000 |
| Withered Freddy | 5000 | 3 | Continuous | 280 | 600 | 10000/15000/25000 |
| Bonnie | 7500 | 3 | Continuous | 200 | 500 | 15000/25000/35000 |
| ITS ME | 7500 | 1 | Cone + Slow | 240 | 480 | 15000/20000/25000 |
| Rockstar Bonnie | 8000 | 3 | Cone | 75 | 193 | 10000/12000/14000 |
| Icetrap | 9500 | 2 | Cone + Slow | 318 | 722 | 12000/15000/20000 |
| Puppet | 10000 | 2 | Single | 75 | 214 | 15000/20000/25000 |
| Old Man Consequences | 11340 | 1 | AOE + Reel | 280 | 500 | 22222/33333/44444 |
| Mangle | 12500 | 2 | Explosion | 67 | 333 | 30000/40000/50000 |
| Reindeer Withered Bonnie | 14500 | 3 | Continuous | 360 | 760 | 20000/30000/40000 |
| Rockstar Foxy | 15000 | 2 | AOE + Range Boost | 80 | 180 | 20000/25000/30000 |
| Shadow Freddy | 15000 | 2 | AOE | 200 | 360 | 25000/30000/50000 |
| Blighted Endo Freddy | 20000 | 2 | AOE | 300 | 800 | 30000/40000/50000 |
| Withered Bonnie | 20000 | 3 | Single | 500 | 1000 | 35000/50000/70000 |
| Jolly Shadow Bonnie | 22000 | 2 | AOE + Slow | 400 | 760 | 25000/30000/35000 |
| Plane Boy | 25000 | 2 | Continuous | 700 | 1300 | 40000/70000/100000 |
| Black Ice Freddy | 30000 | 2 | Cone + Slow | 450 | 1200 | 40000/45000/50000 |
| Shadow Bonnie | 30000 | 2 | AOE | 500 | 1000 | 45000/60000/75000 |

## One warning to pass on

Not reading memory makes this safer, not allowed. Macros can still break Roblox's or the game's rules. It's the user's account and their risk.
