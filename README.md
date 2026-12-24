# FNTD Looter 2

A screen-reading macro for **Five Nights TD Legacy** (Roblox). It only looks at the Roblox window
and uses the mouse and keyboard like a player: no memory reading, no injected scripts.

<img src="docs/sidebar.png" alt="The sidebar with three accounts, the settings of one of them, and the page where a night is chosen" width="800">

## Download

| | |
|---|---|
| **Windows** | [Installer](https://github.com/legomaster188/fntd-looter/releases/latest/download/FNTD-Looter-2-Setup.exe) |
| **Mac** (macOS 12 or newer) | [Apple chip](https://github.com/legomaster188/fntd-looter/releases/download/v2.0.5/FNTD-Looter-2-Mac-Apple-chip.zip) (M1 or newer) or [Intel](https://github.com/legomaster188/fntd-looter/releases/download/v2.0.5/FNTD-Looter-2-Mac-Intel.zip). On a Mac 2.0.5 is still the newest |

It isn't signed, so your computer asks once before it runs:

- **Windows** says "Windows protected your PC". Click **More info**, then **Run anyway**. Single virus scanners may call it
  suspicious, too: some guess by how a program looks, and small ones that aren't signed often get that. All of its code is here,
  and the page of each version shows the checksums of its files.
- **Mac**: unzip it, move the app to Applications and open it. macOS refuses the first time: go to System Settings >
  Privacy & Security, scroll down and click **Open Anyway**. The app then asks for **Screen Recording** and
  **Accessibility** in the same place. Switch it on under both, quit it and open it again.

## Use

1. Open the game. Each Roblox window shows up in the sidebar with the name of its account.
2. Choose the night under **Night to play**, and press **Start** or **F1** (hold **fn** on a Mac). With several accounts,
   switch on the ones that should play.
3. Walk into an elevator, for the nights or for Endless. From there it does everything by itself.

There is nothing to record or to set up. Until you choose another night it plays Game 1, Night 1 on Easy. The **Christmas**
nights work the same way: for Christmas 1-1 choose Game 1, Night 1 and walk into the event's elevator. If you would rather
pick the night in the game, switch off **Pick it for me**: then it remembers what you click there and picks the same after
Play Again.

It then, every match:
- closes Roblox's pop-ups and turns on 1.5x speed
- watches where enemies walk, then places units on the free spots from which they reach most of the path, only clicking
  where the unit's range preview turns green. What the enemies have yet to walk counts more than the entrance. On Endless it
  knows the map: there the units go near the exit, because every enemy comes by there, and the camera stands still
- turns the camera when the base keeps losing health, sooner if it can't see to whom, or when no unit fits there any more.
  Where it finds enemies it places units as well, and in the next match it looks there early on
- reads what each unit costs, so you can leave all of them switched on
- buys units first and upgrades them with what is left over: for the same money another unit does more than twice as much.
  With enough for both it takes turns, until every unit is at level 4
- keeps the computer and the screen awake, on Windows
- presses **Play Again? YES** at the end, wins or losses
- presses **Reconnect** when the connection was lost, unless you opened the account somewhere else. If that doesn't help,
  it tries again every 5 minutes
- waits when Roblox itself asks something, such as whether you want to buy an item, until you have answered

**Endless** ends only by losing, and the last present comes at wave 150. So at wave 150 (you can change it) it sells
every unit, the run ends and the next one starts: after Play Again it picks the same game and votes, also with
**Pick it for me** switched off. It never sells at any other time, and never presses Back To Lobby or Notify Me.

It plays with your mouse and brings Roblox to the front for that. Your mouse wins: move it and the macro waits 5 seconds.
While **Play Again?** is on the screen it only waits 1, because that is gone after 10.
It only clicks and types while Roblox is in front, never into another window. **F1** stops it.

On some computers Roblox flashes white whenever a picture is taken of it. The app notices that and copies the picture from
your screen instead. **Stop white flashes** in Settings is on then, and you can switch it on yourself, too.

## Several accounts

- Roblox allows one window at a time. The app lifts that (the switch **Several Roblox windows** in Settings), so you
  can open one for each account. If a second window still won't open, close every Roblox window and its icon near the
  clock, then open them again. Roblox doesn't support this, so it is at your own risk.
- Click an account's name to give it settings of its own: the night to play, which slots for nights and for Endless,
  upgrades, speed and the Endless wave. It remembers them, and whether the account plays.
- With **Pick it for me** switched off, every account goes on with the night you picked in its own window.
- The names come from the log file Roblox keeps for each window. They stay on your computer. A window without such a file
  is called Account 1, 2 and so on.
- The accounts share one mouse, which goes from one to the next. Their windows may cover each other, but don't minimize
  them.

## Keys

On a Mac and on some laptops, hold fn with these.

| key | does |
|---|---|
| F1 | start / stop |
| F6 | in a match: mark the spot under the cursor for this map (used before the automatic ones) |
| F7 | forget the marked spots of this map, or while picking a night, the one you picked last |

## Good to know

- The screen reading is tested on real pictures of the game, and both apps play whole nights on clean Windows and Mac
  computers, but there only against a stand-in for Roblox. In the real game a few people use it on Windows so far, and
  nobody on a Mac.
- If it can't find its way on the page where a night is picked, it says so, and you pick the night yourself.
- In the lobby it does nothing: walking to an elevator is up to you.
- Nights in the sidebar shows each night's win time, tokens per hour and the units that won it.
- On Windows it updates itself: a newer version is downloaded from this page and tried out. A small window tells you about it:
  **Update now** puts it in, with **Later** that happens the next time you open the app. On a Mac you have to download it
  yourself. That window doesn't take the keyboard from the game, and doesn't come while the macro plays. The switch is in
  Settings.
- It asks once whether it may report problems by itself. A report has the log since you opened the app, your settings, one or
  two pictures of the game, the other sides the camera has looked at, the versions of the app and of your system, and a
  random number that tells your copy from others.
  A lost night counts as a problem, too. The names of your accounts are taken out, and the corners with the chat and the
  list of players are blurred. Reports are deleted after 30 days, and only the maker of this can read them.
  Nothing is sent without your yes, and **Report problems** in Settings switches it off again. **Send this log**, under Log,
  sends one at once.
- Settings are in `%LOCALAPPDATA%\FNTD Looter 2` on Windows and `~/Library/Application Support/FNTD Looter 2` on a Mac.
- Using macros can break a game's rules; use it on your own account at your own risk.

If something is off, run it with `--selftest`: it writes what it sees to `selftest.txt` and a picture into that folder.

## From source

Windows: `pip install -r requirements.txt`, then `python app.py`. Mac: paste this line into Terminal. It puts everything
in one folder, `FNTD Looter 2`, in your home folder.

```
curl -fsSL https://raw.githubusercontent.com/legomaster188/fntd-looter/main/mac.sh | sh
```

`python -m pytest tests` runs the tests, most of them on real game frames. `python tools/build.py` makes the downloads. On
Windows it needs Inno Setup 6.7 and Microsoft's C++ build tools.
`looter/windows.py` and `looter/mac.py` are the only files that talk to the system. `python tools/mac_check.py` runs the
whole app on a Mac against a stand-in for Roblox. `reports/` is the Cloudflare Worker that keeps the problem reports.
