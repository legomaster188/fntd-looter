# FNTD Looter 2

A screen-reading macro for **Five Nights TD Legacy** (Roblox). It plays by looking at the Roblox window
and using the mouse and keyboard like a player: no memory reading, no injected scripts.

<img src="docs/sidebar.png" alt="The sidebar with three accounts, the page where a night is chosen, and the settings" width="800">

## Download

Click on the one for your computer or phone, and open the file once it is there.

| | |
|---|---|
| **Windows** (10 or 11) | [Installer](https://github.com/legomaster188/fntd-looter/releases/latest/download/FNTD-Looter-2-Setup.exe) |
| **Mac** (macOS 12 or newer) | [Apple chip](https://github.com/legomaster188/fntd-looter/releases/download/v2.3/FNTD-Looter-2-Mac-Apple-chip.zip) (M1 or newer) or [Intel](https://github.com/legomaster188/fntd-looter/releases/download/v2.3/FNTD-Looter-2-Mac-Intel.zip) |
| **Older Mac** (macOS 10.15 or 11) | [Intel](https://github.com/legomaster188/fntd-looter/releases/download/older-macs-2.3/FNTD-Looter-2-Older-Mac-Intel.zip). A test version: nobody could try it on a Mac that old yet |
| **Android** (9 or newer) | [App](https://github.com/legomaster188/fntd-looter/releases/download/android/FNTD-Looter-2.apk). A test version. [How to set it up](android/README.md#set-it-up) |
| **Chromebook** (with Android 9 or newer) | [App](https://github.com/legomaster188/fntd-looter/releases/download/android/FNTD-Looter-2-Chromebook.apk). A test version: nobody could try it on a Chromebook yet. [How to install it](android/README.md#on-a-chromebook) |

**About This Mac** in the Apple menu tells you the chip and the macOS you have. Every Mac with an Apple chip can get macOS 12.

It isn't signed, so your computer doesn't know it and asks once before it runs:

- **Windows** says "Windows protected your PC". Click **More info**, then **Run anyway**. Later you find it in the Start menu.
  A few virus scanners may call it suspicious: they guess by how a program looks, and small ones that aren't signed often get
  that. All of its code is here, and [the page of each version](https://github.com/legomaster188/fntd-looter/releases) shows
  the checksums of its files.
- **Mac**: unzip it, move the app to Applications and open it. macOS refuses the first time: go to System Settings >
  Privacy & Security, scroll down and click **Open Anyway**. The app then asks for **Screen Recording** and
  **Accessibility** in the same place. Switch it on under both, quit it and open it again. On macOS 12 and older that place
  is called System Preferences > Security & Privacy, with **Open Anyway** under General and the other two under Privacy.
  A Mac asks for both again after every update. If one of them is on already and the app still can't see the game, take the app
  off that list with **−** and open it again.

## Use

1. Open the app and the game. The app is a bar at the right edge of the screen, and each Roblox window shows up in it with
   the name of its account.
2. Click **Night to play** and choose a game, a night and a difficulty.
3. Press **Start** or **F1** (hold **fn** on a Mac).
4. Walk into an elevator in the game. From there it takes over and does everything, again and again.

The elevator decides what it plays:
- **Nights**: the night you chose. Until you choose one, that is Game 1, Night 1 on Easy
- **Endless**: the game you chose. The night and the difficulty don't matter there
- **Christmas** event: the night you chose, too. For Christmas 1-1 choose Game 1, Night 1
- **Christmas Endless**: there is nothing to choose. When the game asks whether you are naughty or nice, it votes Nice: every boss pays 25%
  more Cookies. **Vote Naughty** in Settings changes that: the waves are harder then, but every boss can drop a present

There is nothing to record or to set up. If you would rather pick the night in the game, switch off **Pick it for me**: then
it remembers what you click there and picks the same after Play Again.

You don't need certain units: it plays with the ones in all five slots of the bar at the bottom of the game and reads what they
cost. If it shouldn't place one of them, or if you have a sixth slot, switch off **All unit slots** in Settings and choose there.

It reads the words and numbers of the game, so Roblox should be in English and has to have its own font. Bloxstrap is fine, but
a custom font from there is not: with that one it doesn't even see that a match is running. On Windows it tells you when it
finds one.

The game doesn't have to be full screen, a normal window will do. But the screen has to stay on and the computer unlocked,
or it can't see or click anything. On Windows it keeps them awake while it plays, on a Mac you have to set that yourself.

In every match it then:
- closes Roblox's pop-ups and turns on 1.5x speed, if your account has unlocked that
- reads from the picture how far down the camera looks, because that is different in every match
- knows the maps of all nights of both games and of the Christmas event, and of both kinds of Endless: there it sees how the camera
  stands, and so where the whole path is, before anybody walks on it. If there are several paths, it covers all
- on a map that is new it finds the path by its floor and watches where the enemies walk on it
- places units on the free spots next to the path from which they reach most of it. It only clicks where the unit's range
  preview turns green. The end of the path counts more than the entrance, which the first enemies have already passed by
  then. On Endless it places them near the exit, because every enemy comes by there
- makes the nights shorter once your units are strong enough: after a night without lost health on a map that it knows, it
  places units closer to where the enemies come in, because a wave is over when its last enemy is down. When the base gets
  hurt, it goes back again. An easy night begins like that right away. **Preferred placement** in Settings changes it: units
  can always go close to the entrance, to the middle, where they reach most of the path, or close to the exit. On Christmas
  Endless the middle is inside the ring, beside the tree
- turns the camera towards the path at the beginning, and later only when enemies get through: to look at the other sides
  if the base keeps losing health or no more units fit on this one. Where it finds enemies it places units as well, and in the
  next match it looks there early on. If it finds none on the two nearest sides, it first spends its money and then looks at
  the others
- buys units first and upgrades them with what is left over: for the same money another unit does more than twice as much.
  With enough for both it takes turns, until the game allows no more units and all of them are at level 4. The cheapest
  upgrade comes first while money is short, and the dearest one when there is plenty. Once six units are down, an upgrade
  that costs little next to the unit it saves for comes before that one
- reads on a unit's card what its next level costs, and waits until there is enough for it. The others from the same slot
  cost the same, so it doesn't have to open theirs to find out
- puts units that only make others stronger, such as Endo, between your other units: once the first of those are down and
  it pays off, at the spot from which it reaches most of them. A second one goes to those that have none yet. It knows Endo
  by the picture on its card. Another one it learns the first time it opens that unit's card, if the window is big enough
  to read what the card says. With several accounts in one match the units of the others count as well
- clicks a unit near its head to upgrade it, because a click opens whoever stands in front at that place. If the card of
  another one of its units opens, it presses nothing and clicks beside the head next
- closes Roblox's own list of players when that is open: it lies over a part of the map, and a click on a name in it opens the
  page of that player
- presses **Play Again? YES** at the end, wins or losses
- presses **Reconnect** when the connection was lost, unless you opened the account somewhere else or the game threw it out.
  If that doesn't help, it tries again every 5 minutes. **Reconnect** in Settings switches that off
- waits when Roblox itself asks something, such as whether you want to buy an item, until you have answered

When a night ends in the lobby, you walk into an elevator again. With **Walk to the elevator** in Settings it does that by itself, also right after
Start, and you choose there which elevator it takes. That is new and switched off until you want it. Nothing on the screen says where you are in the
lobby, so it goes by the squares of the floor: it begins where everybody comes in, and has another look after every few steps. When something isn't as
it should be, it stops, says so, and leaves it to you. For Christmas nights it goes through the door to the snow and into an elevator for one player
there, and for Christmas Endless on through a second door, to the elevators for that. When the door to the snow stays shut, the event is over.

**Endless** ends only by losing, and the last present comes at wave 150. So at wave 150 (**Endless until** in Settings
changes that) it sells every unit, the run ends and the next one starts: after Play Again it picks the same game and votes,
also with **Pick it for me** switched off. Each account sells its own units and leaves those of others alone. If others play
with you, the run goes on until their units are gone, too. It never sells at any other time, and never presses Back To Lobby
or Notify Me. On **Christmas Endless** every tenth wave pays, the later ones more: set a higher wave there, or switch **Endless until** off to
play on until the run is lost.

It plays with your mouse and brings Roblox to the front for that. Your mouse wins: move it, and the macro waits until you have
left it alone for 5 seconds. Only **Play Again?** can't wait, because that is gone after 10. So it presses YES as soon as you rest
for a second, or else after about 3, and right after that your mouse and your window are back where you had them.
It only clicks and types while Roblox is in front, never into another window. **F1** stops it.

On some Windows computers Roblox flashes white whenever a picture is taken of it. The app notices that and copies the picture
from your screen instead (**Stop white flashes** in Settings). Then it can only see a window that nothing lies over. If yours
overlap, they come to the front in turn, so it plays best with your Roblox windows side by side.

## Several accounts

- Roblox allows one window at a time. The app lifts that by itself while it is open, so you can open the game once for each
  account (the switch is **Several Roblox windows** in Settings). If a second window still won't open, close every Roblox
  window and its icon near the clock, then open them again. Roblox doesn't support this, so it is at your own risk.
- Switch on the accounts that should play, then press **Start** once for all of them.
- Each account can play its own night: click its name, switch on **Own settings** and choose the night there. Slots,
  upgrades, speed and the Endless wave can be its own, too. It remembers them, and whether the account plays.
- With **Pick it for me** switched off, every account goes on with the night you picked in its own window.
- The names come from the log file Roblox keeps for each window, and so does which of the game's servers a window is on:
  that is how the app knows that two of your accounts play the same match. Both stay on your computer. Roblox writes the name
  there when an account goes into its first match, and until then it is called Account 1, 2 and so on. After that the app
  remembers it. **Show its window**, when you click on an account, brings that window to the front.
- The accounts share one mouse, which goes from one to the next. Their windows may cover each other, but don't minimize
  them. With **Stop white flashes** on, side by side is faster.

## Keys

On a Mac and on some laptops, hold fn with these.

| key | does |
|---|---|
| F1 | start / stop |
| F6 | in a match: mark the spot under the cursor for this map (used before the automatic ones). The camera starts a bit differently each time, so a unit can end up slightly beside it |
| F7 | forget the marked spots of this map, or while picking a night, the one you picked last |

## If something goes wrong

Under the name of an account the sidebar says in amber what is wrong with it, for example that it can't see the money, and
below the accounts what you can do about it. **Log** says what the app did and why, and how each match went. **Send this log**
at the bottom sends it to the maker of this, with your settings and pictures of the game. The end of the log from the last
time is still there when you open the app again.

**What it sees**, at the end of Settings, opens a window with the game as the app reads it: the path, the places it weighs for a unit and the one it
chose, its units, its last click, and one line that says what it is about to do. With several accounts it follows the one
that is playing. **Save picture** puts that picture into the folder "FNTD Looter 2" in your pictures, to show somebody what
went wrong.

## Good to know

- The screen reading is tested on real pictures of the game, the whole app only against a small program that stands in for
  Roblox. So far people use it in the real game on Windows. On a Mac one tester has played with 2.0.5: it won nights there, but
  couldn't pick them again. That should work since 2.2.
- If it can't find its way on the page where a night is picked, it says so, and you pick the night yourself.
- **Night guide** at the end of Settings shows what each night pays and, where that is known, how long a win takes, the tokens per hour
  and the units that won it most often. You don't need those units.
- On Windows it updates itself. It looks for a newer version when you open it and every hour, but not while it plays. A small
  window tells you when there is one: **Update now** puts it in, with **Later** that happens the next time you open the app.
  The switch is in Settings. On a Mac you have to download it yourself, from the table above, and the app also tells you
  about versions that are only for Windows.
- The **Discord bot** can write to you how it goes: every match with its result and a picture, or only lost nights and when an account
  may need you. Choose that under **Discord bot** in Settings, press **Link**, and type the code on Discord with `/link`, in a server that
  has the bot or in a message to it. There `/status` shows how every account is doing, and `/unlink` ends it. The bot only tells: nobody
  can start, stop or change anything on your computer with it. It doesn't get the names of your accounts, only Account 1, 2 and so on, and
  it keeps no pictures. In those the corners with the chat and the list of players are blurred.
- It asks once whether it may report problems by itself. A report has the end of the log, your settings, one or
  two pictures of the game, the other sides the camera has looked at, the versions of the app and of your system, how much
  memory your computer has, and a random number that tells your copy from others. A lost night counts as a problem, too.
  When a window can't come to the front, the log names the program that is in front of it.
  The names of your accounts are taken out of the log, and in the pictures the corners with the chat and the list of players
  are blurred. A name over somebody's head can still be seen there. A page the app doesn't know, such as Roblox's own with your
  friends on it, is made so small that nobody can read it. Reports are deleted after 30 days, and only the maker of this can
  read them. Without your yes nothing is sent, unless you press **Send this log**. **Report problems** in Settings switches it
  off again.
- Settings are in `%LOCALAPPDATA%\FNTD Looter 2` on Windows and `~/Library/Application Support/FNTD Looter 2` on a Mac.
- Using macros can break a game's rules; use it on your own account at your own risk.

## From source

Windows: `pip install -r requirements.txt`, then `python app.py`, with Python 3.13. Mac: paste this line into Terminal. It puts
everything in one folder, `FNTD Looter 2`, in your home folder. That is 2.2, too.

```
curl -fsSL https://raw.githubusercontent.com/legomaster188/fntd-looter/main/mac.sh | sh
```

`python app.py --selftest` writes what it sees to `selftest.txt`, and a picture of each Roblox window, into the folder with the
settings. `python -m pytest tests` runs the tests, many of them on real pictures of the game. `python tools/build.py` makes the
downloads. On Windows it needs Inno Setup 6.7 and Microsoft's C++ build tools.
Nearly everything that talks to the system is in `looter/windows.py` and `looter/mac.py`. `python tools/mac_check.py` runs the
whole app on a Mac against a stand-in for Roblox. `reports/` is the Cloudflare Worker that keeps the problem reports, and `bot/` the one
that is the Discord bot.
