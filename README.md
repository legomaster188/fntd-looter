# FNTD Looter 2

A screen-reading macro for **Five Nights TD Legacy** (Roblox). It only looks at the Roblox window
and uses the mouse and keyboard like a player: no memory reading, no injected scripts.

## Use

1. `pip install -r requirements.txt`, then `python app.py` (Windows). `python tools/build_exe.py` makes an exe.
2. In Roblox, walk into an elevator and pick a night yourself.
3. Tick your Roblox window in the list (one window is ticked for you) and press **F1**.

It then, every match:
- closes Roblox's "Join Event" pop-up and turns on 1.5x speed
- watches where enemies walk, then places units (keys 1-6) on the free spots nearest that path,
  only clicking where the unit's range preview turns green
- after 6 units, takes turns placing and upgrading (click the unit, E, Q)
- presses **Play Again? YES** at the end, wins or losses

Your mouse wins: move it and the macro waits 5 seconds. It never sells (X), never presses
Back To Lobby or Notify Me.

## Keys

| key | does |
|---|---|
| F1 | start / stop |
| F6 | in a match: mark the spot under the cursor for this map (used before the automatic ones) |
| F6 | on the night-pick screens: record your clicks once (game tile, night, difficulty, play). After a Play Again it repeats them; without them the vote screen waits for you or its own timer |
| F7 | clear what F6 recorded on that screen |

## Notes

- Status: the screen reading is tested on real game frames, but it has not played a full live match yet.
- Several Roblox windows work: tick them all; it watches them in the background and takes the mouse
  for one window at a time.
- In the lobby it does nothing (walking to an elevator is up to you).
- The night guide shows each night's measured win time, tokens per hour and the unit setups that
  won it.
- Using macros can break a game's rules; use it on your own account at your own risk.

## For developers

`python -m pytest tests` (81 checks on real game frames), `python tools/build_glyphs.py` (money
font), `python tools/build_exe.py` (the exe).
