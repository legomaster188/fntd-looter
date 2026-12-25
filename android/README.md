# FNTD Looter 2 for Android

Plays nights of Five Nights TD Legacy by itself, on the phone. It is the macro for PCs with eyes and hands for a phone: it takes pictures of the game,
reads them and taps. This is a **test version**: it has played whole nights only on a pretend phone so far.

You need Android 12 or newer. Hold the phone sideways, whatever its size. Tablets may work, but nobody has tried.

## Set it up

1. If you have the old "Looter phone test", delete it.
2. Download **FNTD-Looter-2.apk** on the phone and open it. The phone asks whether your browser may install apps: allow that.
3. Open **FNTD Looter 2** and go down its page: switch it on under Accessibility, let it run without battery limits, and say yes or no to problem reports. If the
   phone says "Restricted setting", the page tells you what to do.
4. Choose the night.

Your phone warns you because an app that can see the screen and tap could also do harm. This one does both only while Roblox is in front, and taps only from START to
STOP. All of its code is here.

## Play

1. Open the game. At the right edge there is a small bar now. You can move it up and down. Close small windows and chat bubbles of other apps: it can't tap through them.
2. Press **START** and walk into an elevator. From there on it does everything: it picks the night, places and upgrades units, turns the camera, and presses Play
   Again.
3. Leave the phone on the charger with the game in front. When you touch the game yourself, it waits for 5 seconds. If you want to go on yourself, press **STOP**.

It plays the nights and the Christmas nights. It can't play Endless yet, and it doesn't close pop-ups or reconnect: then it waits for you.

It knows the maps of Game 1, Nights 1 to 3, Game 2, Nights 1, 2 and 4, and Christmas 1-1, 1-3, 1-5 and 2-3. There its first units are down next to the path before the
first enemy comes. For that you have to stay where the night begins, so don't walk around on the map.

Better don't drag on the game while it plays: that turns the camera. On the ten nights it knows, it finds its units again most of the time, least of all on
Game 2, Night 4. On the other nights it turns the camera back, but if you have tilted it as well, it can't tell where its units are now. Then it says so, leaves the
units it has placed alone, and goes on with new ones.

## Updates and reports

The app looks for a newer version every hour and says so on its page and on the bar. One tap downloads it, and your phone asks once more.

If you said yes to reports, it sends one when something goes wrong, and one after your first night with each version: the log, your settings, the kind of phone and
pictures of the game. The chat, the list of players and the names over units can't be read on them, and other apps on top of the game are black. A name above a
player can be read. Nobody but the maker of this app sees them, and after 30 days they are deleted. **Send a report** on the page sends one right away.

## For whoever builds it

`python android/release.py "what is new in it"` runs the tests, builds the APK, signs and checks it. The top of that file says what it needs. The version stands in
`app/build.gradle`: both numbers have to go up each time.

Phones only take an update that is signed with the same key as the version they have. **Without that key and its password nobody can update any more**, so keep a copy of
both somewhere safe, and never put them into the repo.

[PLAN.md](PLAN.md) says why it is the way it is, [BUILD-PLAN.md](BUILD-PLAN.md) how it was built.
