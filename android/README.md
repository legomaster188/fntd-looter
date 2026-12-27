# FNTD Looter 2 for Android

Plays nights of Five Nights TD Legacy by itself, on the phone. It is the macro for PCs with eyes and hands for a phone: it takes pictures of the game,
reads them and taps. This is a **test version**. The ones before it have played more than 300 nights on real phones, one phone won 230 of its 239, and this one fixes most of what
went wrong there.
What is new in it has only run on pretend phones so far: Endless, the way back to an elevator, auto enchant and **Turn off**. If something goes wrong there, **Send a report**
on the app's page helps to mend it.

You need Android 9 or newer. Hold the phone sideways, whatever its size. Tablets may work, but nobody has tried. Some cheap phones have a 32-bit Android, the Galaxy A13
for example. There the phone says that the app isn't compatible or wasn't installed.

**Nobody has tried Android 9, 10 and 11 yet.** They give an app no pictures of the screen, or one a second at most. So it records the screen there, and your phone asks at
**START** whether it may do that. Tick **Don't show again** if that is there (Android 9), and press **Start now**. It keeps no film, and pictures only leave your phone with a
report. While you record something yourself with another app, it can't play.

## Set it up

1. If you have the old "Looter phone test", delete it.
2. Download [**FNTD-Looter-2.apk**](https://github.com/legomaster188/fntd-looter/releases/download/android/FNTD-Looter-2.apk) on the phone and open it. The phone asks whether the app that you open it with, your browser for example, may install apps: allow that.
3. Open **FNTD Looter 2** and go down its page: switch it on under Accessibility, let it run without battery limits, and say yes or no to problem reports. On
   Android 13 and newer it is grey under Accessibility at first, and the page tells you how to allow it.
4. Choose the night.

Your phone warns you because an app that can see the screen and tap could also do harm. This one does both only while Roblox is in front, and taps only from START to
STOP. All of its code is here.

### If the phone doesn't install it

- **"App blocked to protect your device"** is Google's Play Protect. In most countries it stops every app from outside the Play Store that can be switched on under
  Accessibility, whatever that app does, and there is no button to go on. Ask where you got the link what you can do then.
- **"Harmful app blocked"** is Play Protect as well. It says that of apps from outside the Play Store that can install their own updates, like this one. If you trust the
  place where you got it from, press **Install anyway** there. On some phones that is under **More details**.
- **"Unknown app blocked"** on a Samsung is its **Auto Blocker**, which is on from the start on newer phones. Switch it off in the settings, under **Security and
  privacy**, open the APK again, and switch it back on.
- **The switch under Accessibility goes off again at once**, and App info has no "Allow restricted settings": some OnePlus, OPPO and realme phones with Android 15 are
  like that. Install the app once more, with an installer app such as SAI or App Manager, or by opening the downloaded file in the phone's own file manager. With a PC
  and USB debugging `adb shell cmd appops set fntd.looter ACCESS_RESTRICTED_SETTINGS allow` does it, too.
- **Advanced Protection** (Android 16 and newer) doesn't allow such apps at all. With **Family Link** a parent has to allow "Apps from unknown sources".

### On a Chromebook

**Nobody has tried this yet.** It installs there, but whether a Chromebook lets the app see and tap Roblox isn't known. It needs a Chromebook of your own with Android 9 or
newer: one from school or work doesn't allow it. The number stands in the Chromebook's Android settings under About device.

Leave developer mode off: turning it on erases everything on the Chromebook. This way does without it, but **switching ADB debugging off again later erases everything, too**.

1. In the Chromebook's settings, under **Developers**, set up the **Linux development environment**.
2. Open **Develop Android apps** there and switch on **ADB debugging**. The Chromebook restarts.
3. Download [**FNTD-Looter-2-Chromebook.apk**](https://github.com/legomaster188/fntd-looter/releases/download/android/FNTD-Looter-2-Chromebook.apk) and move it into **Linux files** in the Files app.
4. Open the Terminal and enter these one after the other. When a window asks whether to allow debugging, allow it.

       sudo apt install adb
       adb connect arc
       adb install FNTD-Looter-2-Chromebook.apk

   If the last one says `INSTALL_FAILED_NO_MATCHING_ABIS`, that Chromebook has a 32-bit Android, and the app doesn't run there.
5. Go on with step 3 of **Set it up**. For an update do the same with `adb install -r`: a Chromebook doesn't let the app do that itself.
6. Open the game and make it full screen: that is the key with the frame, in the top row of the keyboard. Up to Android 11 the Chromebook asks at **START** which screen the
   app may see. Choose the one with the game there and press **Share**. Leave the mouse pointer beside the game's words and numbers then, because it is on the pictures.

## Play

1. Open the game. At the right edge there is a small bar now. You can move it up and down. Close small windows and chat bubbles of other apps: it can't tap through them.
2. Press **START** and walk into an elevator. From there on it does everything: it picks the night, places and upgrades units, turns the camera, and presses Play Again.
3. Leave the phone on the charger with the game in front. When you touch the game yourself, it waits for 5 seconds. If you want to go on yourself, press **STOP**.
   If something else comes up while nobody touches the phone, it opens the game again soon, but never over a call or an alarm. For a whole night set the phone's
   **screen timeout** to 10 minutes: if Android closes this app, it is back within a minute and plays on, but only if the screen hasn't gone dark meanwhile.

It plays the nights, the Christmas nights, Endless and Christmas Endless. On Endless it votes for the game you chose, places units near the exit, and at wave 150 it sells
everything, so that the run ends and the next one begins. The wave can be changed under **Settings** on the app's page.

**Walk to the elevator**, under **Settings**, is off at first. With it on, it goes to an elevator by itself from where you come into the lobby, also when a night ends there or the
connection was lost: to the one you choose below that, or else the one you played in last. The bar says **Going to an elevator** then. For Christmas nights it goes through the
door to the snow and into an elevator for one player there, and for Christmas Endless on through a second door, to the one for that. When it can't tell where you stand, or
something is in the way, the bar says **Walk into an elevator**.

It places the units of all five slots. If you don't want that, switch **All unit slots** off under **Settings** and choose them, for nights and for Endless. There you can also
add a sixth one, if you have it.

On **Christmas Endless** the game asks whether you are naughty or nice. It votes Nice: every boss pays 25% more Cookies. **Vote Naughty** under **Settings** changes that: the waves
are harder then, but every boss can drop a present. Then it looks round until it knows where on the ring it stands, and places units where all ways come by. Every tenth wave pays there, so it plays until the run is lost.

It closes Roblox's pop-ups about events and presses Reconnect when the connection was lost, as on a PC. **Reconnect** under **Settings** switches that off. It closes the game's chat if you have left it open, because that lies on
top of the units' cards. When Roblox asks anything else, it waits for you.

On a Samsung, **Touch protection** in Game Booster can lock the game while nobody touches it. Set that to Never.

The bar says what it is doing, or what it needs from you. If that is **Can't see the game**, Android gives it no pictures: restart the phone if it stays like that.

It knows the maps of all 22 nights, those of the Christmas event too, and of both kinds of Endless. There its first units are down next to the path before the first enemy comes. For Game 1, Nights 4 to 6,
Game 2, Nights 3, 5 and 6, and Christmas 1-2, 1-4, 2-1, 2-2, 2-4 and 2-5 it has to have seen the page with the votes, so press **START** before that. On many phones
a night begins with the camera looking away from the path: then it turns it until it knows the map, up to five times. You have to
stay where the night begins, so don't walk around on the map. In Roblox's own settings **Movement Mode** has to be Default: with
Tap to Move you walk to every place that it taps.

Units that only make others stronger, such as Endo, go between your other units once the first of those are down.

**Faster nights**: after a night without lost health on a map that it knows, it places units closer to where the enemies come in, because a wave is over when its last enemy
is down. When the base gets hurt, it goes back again. There is a switch for that under **Settings**, too.

**Auto enchant**: press that on the app's page, and choose the enchants you want and how many Souls that may cost. It says how many to expect. Then open the Enchant page in
the game, choose a unit there and press **START**, or **STOP** and **START** if it is started already. It presses ENCHANT until the unit has one of them, or a rarer one. When it
can't read what the unit has, it stops, so that nothing good gets rolled away. It never buys Souls. For this the game has to be in English. The game has an **AUTO ENCHANT** of
its own now, which rolls until something comes that you haven't crossed out there. Use only one of them at a time.

Better don't drag on the game while it plays: that turns the camera. It turns it back to its units then, and that can take up to half a minute. If it can't find them
any more, the log says so. It leaves the units it has placed alone then, and goes on with new ones.

### Turn it off

Closing the app doesn't take the bar away. **Turn off** does, on the bar while it doesn't play, or at the top of the app's page. Then no bar comes up in Roblox, and the app neither
looks nor taps. **Turn on** on the app's page brings it back, and nothing has to be set up again.

Version 0.4 and older don't have that button. There, switch **FNTD Looter 2** off in the phone's settings, under **Accessibility**, in **Installed apps** or **Downloaded
apps**. The same switch brings it back.

## Updates and reports

The app looks for a newer version every hour and says so on its page and on the bar. One tap downloads it, and your phone asks once more. The app
closes then: open it again afterwards. Use that button, also if you have a link: after an update from a link Android 14 has it switched off under Accessibility.

**Version 0.3 doesn't look while it plays**, and it still plays when you have only closed the game. If its page says nothing about a newer version, open the game, press
**STOP** on the bar, and open the page again. Restarting the phone does it, too.

If you said yes to reports, it sends one when something goes wrong, and with each version one after your first night, your first run on Endless and your first way to
each kind of elevator: the log, your settings, the kind of phone and pictures of the game. The chat, the list of players and the names over units can't be read on them, and other apps on top of the game are black. A name above a
player can be read. With each report goes a random number of this copy of the app, so that several from one phone can be told apart. Nobody but the maker of this app
sees them, and after 30 days they are deleted. **Send a report** on the page sends one right away.

## For whoever builds it

`python android/release.py "what is new in it"` runs the tests, builds the APK, signs and checks it. The top of that file says what it needs. The version is that of
the PC app, from `looter/__init__.py`, so that all systems have the same one. It has to go up each time.

Phones only take an update that is signed with the same key as the version they have. **Without that key and its password nobody can update any more**, so keep a copy of
both somewhere safe, and never put them into the repo.

[PLAN.md](PLAN.md) says why it is the way it is, [BUILD-PLAN.md](BUILD-PLAN.md) how it was built.
