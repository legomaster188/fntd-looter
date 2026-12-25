# FNTD Looter 2: handoff for a coding agent

You are helping someone improve a macro for **Five Nights TD Legacy** (Roblox, on Windows or a Mac). The base already works through nights and Endless on its own. Improve it; don't rewrite it.

**The code:** https://github.com/legomaster188/fntd-looter (public). If you can't open links, ask for the repository as a zip (on that page: Code > Download ZIP).

## Goal

Farm **Endless**: play to wave 150, sell every unit so the run ends, press Play Again, repeat. The base has all of these steps. What is missing is proof in the real game, and better choices about units.

## Rules

- Screen reading plus normal mouse and keyboard only. No memory reading, injection, or scripts running inside Roblox.
- Sell only to end an Endless run at the wave the user set. The base presses `X` for that while the unit's card is open, and clicks the red button on the card if that does nothing. `X` is not among the keys that `key()` can press, only the step that sells can: leave it that way.
- Never click Back To Lobby, Notify Me, or anything in a shop.
- Don't count an action as done because you clicked. Check it on screen, as the base does with the money.
- Say plainly what you tested and what you didn't.

## What the base does

| File | Job |
|---|---|
| `app.py` | the sidebar: accounts, settings, night guide, log; hotkeys (F1 start/stop, F6 mark, F7 clear) |
| `looter/ui.py` | the buttons and switches it is made of |
| `looter/runner.py` | main loop; finds the windows and gives the mouse to one at a time |
| `looter/bot.py` | decisions for one window: `classify`, `_next`, `_place`, `_upgrade`, `_sell`, `_end` |
| `looter/vision.py` | money and wave reader, button matching, sell button on a unit's card, green/red preview check, enemy path from motion |
| `looter/accounts.py` | reads which account a window belongs to from Roblox's own log file |
| `looter/config.py` | settings, general and per account |
| `looter/inputs.py` | clicks and key presses; waits when the user takes the mouse |
| `looter/windows.py`, `looter/mac.py` | the same functions for each system: find and screenshot Roblox, mouse, keys. `SCAN` / `KEYS` list the only keys allowed |
| `tools/build.py` | makes the exe, the installer and the Mac app |

It closes the Join Event pop-up, sets 1.5x speed, places units near the path, remembers where it put each one (`match.units`), upgrades them to level 4, reads the wave, ends an Endless run at the wave the user set, and presses Play Again. It plays several accounts at once, each with its own settings if the user wants. The user starts the first run; it can't walk to an elevator.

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
- Roblox closes a window that got no input for 20 minutes. The base presses `Q` every 10.

## Tasks, in order

### 1. Watch one real match first
Have the user run it with one window and report back. Get screenshots of: the green circle, the red circle, an open unit card, and the end of an Endless run (set "Endless until" to a low wave like 5 to see it soon). `preview_verdict` and `sell_button` have never been checked while playing. Fix them from those screenshots before building on them.

### 2. Let the user say which unit is in each slot
Right now the base tries unknown slots to learn their prices, which wastes early time. Add a unit name per slot (for each account, next to the slots) and use the table below for price, limit and upgrade costs. Keep the money check as proof.

### 3. Priorities
- Starters first: **Freddy, then Endo 02**. Endo 02 costs $600, so it can't be the first unit on $300. It's about 5x Freddy's damage.
- Place the first 6 units as soon as they're affordable. After that, alternate placing and upgrading.
- Upgrade whatever adds the most damage per second per dollar. The base currently picks the cheapest guess.
- Skip boosters and supports. They need careful placement. Careful: **`Endo` is a booster, `Endo 02` is a damage unit.**
- Endless needs better spots than nights. Spots the user marks with F6 are used first, so suggest marking good ones.

### 4. Known limits
- Saved unit positions are screen positions. If the camera moves, upgrades and selling miss. Detect that and warn.
- Other players' units can't be sold, so in a shared run they keep it going.

## Testing

`pip install -r requirements.txt pytest`, then `python -m pytest tests`.

The app runs on Windows and Macs. In a Linux sandbox only the tests of the screen reading work: `python -m pytest tests/test_vision.py`.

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
