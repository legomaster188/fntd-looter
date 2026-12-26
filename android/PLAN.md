# FNTD Looter 2 for Android: the plan

Written 2026-12-24, after the first test on a real phone. The owner said yes the same day, with one change: it is built without the emulated phone.
How it gets built is in [BUILD-PLAN.md](BUILD-PLAN.md).

**Where it stands:** version 0.4, with the macro of 2.1.1, is out as a test version since 25 December 2026. Before that 0.3 has played 51 nights on four real phones
(Galaxy S24 Ultra, A55 and A17, TECNO LJ8k) and won 47 of them. Their 25 reports say what 0.4 and the version after it had to mend. That is step 6 below. After
11 of those nights the phone was back in the lobby, where nothing goes on until somebody walks into an elevator: that was the worst of it. The next version is 2.2: from
there on phones, Chromebooks, PCs and Macs have the same one, made from the same code.

## In short

An app that plays nights of Five Nights TD Legacy by itself, on the phone, the way the PC macro does. It is the PC macro's own
code with eyes and hands for a phone. It comes as an APK from one link, tells you when there is a newer version, and sends a
report when something goes wrong, if the player agreed to that.

The owner asked for: a macro for people on Android, a plain APK, an auto update, an automatic log sender.
Everything marked **(my call)** is a choice made here that nobody has agreed to yet.

## What the first version does, and what not

It does:
- pick the night you chose, vote for it, and press Play Again after each night
- place units, upgrade them, turn the camera to where the enemies come from, switch on 1.5x speed
- know the maps of all 22 nights and of both kinds of Endless since 2.2, the same ones as the PC: there it sees where the camera stands, and so where the whole
  path is, before anybody walks on it. Christmas Endless begins somewhere on a ring that looks much the same all the way round, so there it looks round first
- on normal nights, on the Christmas nights, and on Endless since 2.2: it votes for the game, places units near the exit, and sells everything at the wave you chose.
  Christmas Endless it plays until that is lost, because every tenth wave pays there
- roll for an enchant since 2.2, but only after you have pressed Start on the game's page for that, and only with the Souls you have

It doesn't, for now **(my call)**:
- use several accounts, or spots you mark yourself. Both are made for a mouse and several windows
- run on Android 8 or older, on 32-bit phones or on iPhones (apps can't tap in other apps there)

From the lobby it goes into an elevator by itself, as on the PC, but only from where you come in. Roblox has to stay in front with the screen on. It is made for phones held
sideways, whatever their shape. Tablets may work, but nobody has tried **(my call)**.

The Christmas event ends on 30 or 31 December 2026. It is in the first version because about 40 of the 155 pictures are from it. If testers can't try it
before it ends, it stays switched off until the next one **(my call)**.

It must never:
- buy anything. It only taps while the last picture shows a page or a match that it knows, with nothing in front of it. As long as a box
  of Roblox's is there (large and plain, in the middle, in one of the colours in `BOXES`, at the phone's scale) it taps nothing, says so in the bar
  and reports it with a picture. Three kinds are known: it closes the ones about an event and presses Reconnect, as on the PC, and in the one about too
  little memory, which only phones have, it presses Keep Playing. They are as large as on a PC, counted in Roblox's points
- press where a button should be. It only presses buttons it sees. On an end screen it doesn't know, the PC presses blind, the phone doesn't
- tap in another app, or send a picture that shows anything but the game
- make the PC macro worse. Its tests have to pass without being changed
- hide from Roblox that an app is tapping

## What the player sees

**The app's own page**
1. Set up, once: switch it on under Accessibility, let it run without battery limits, say yes or no to problem reports. Each step
   shows whether it is done, and has a button to the right page of the phone's settings. If the phone refuses the first one, it explains
   "Allow restricted settings", like the test app.
2. Night to play: game, night, difficulty. Until you choose, that is Game 1, Night 1 on Easy, as on the PC.
3. Units: slots 1 to 6 on or off (1 to 5 are on), upgrades on or off, 1.5x speed on or off.
4. Nights won and lost, the log, "Send a report now", the version and the update button.

**In the game**: a small bar at the right edge, between FEEDBACK and the jump button. It has START or STOP, and a line that says
what it is doing. You can move it up and down along that edge, but not into the parts the macro reads. It is there for as long as
Roblox is in front, and never goes away completely (see "The phone pausing the app").

When you touch the game while it plays, it waits for 5 seconds. At the end of a night it waits for 1, and never longer than 3, because Play Again is gone after 10. It can only tell when
a finger goes down, not how long it stays there, so whoever wants to go on alone presses STOP. That always works.
All texts are in English, as on the PC **(my call)**.

## What the test showed

Samsung Galaxy A55, Android 17, real Roblox, 2340 x 1080. 155 pictures and a log, and one screenshot of a lost night. The owner has them. They aren't in the
repo because they show a player's name and chat.

- All 28 taps and swipes went through. Tapping a unit in the bar, the floor and the game's green Confirm button places a unit. The app's bar was
  hidden during those. The tester's own touches worked while it was there, so taps of the app should, too.
- There are 3 pictures a second at most. Each one is there after about 25 ms.
- The PC code was tried on the pictures as it is:

| What it reads | Result |
|---|---|
| Money | right away in 139 of 139 |
| Prices of the units | all five in the three pictures that were kept in full size, also when those are made 720 high |
| "Choose game" page, a running match, 1x or 1.5x speed | recognised in every picture |
| Unit in hand: may it stand there? | green recognised in 3 of 3 pictures taken after a tap on the floor |
| Open unit card | found, with its Sell button. The price on it is read wrong |
| Wave | 139 of 139 once it looks lower: everything at the top is about a tenth of the height further down than on a PC |
| End of a lost night | recognised right away, with its YES button |
| Health bar, the boxes of the night picker, the page with the votes | there are pictures, but the code doesn't read them yet |
| End of a won night | no picture yet |
| Lost connection, Roblox's pop-ups, a window for buying something | no pictures from this game yet. Drawn into the others, as large as in Roblox's own pictures from phones, they are told apart |

Since 0.1 it reads the health bar, the boxes and the votes as well. What 2.0.9 has brought was tried on the same pictures:

| What it reads | Result |
|---|---|
| How far down the camera looks | read in 125 of 146, and the same from one picture to the next. From 12 to 44 degrees, because a finger that turns the camera tilts it, too |
| Which map it is, and where the camera stands on it | right in both matches that begin on one of the ten maps. None found by mistake in the pictures where the player has walked away |
| Where the path is, by its floor | on the path in all 8 that were looked at |
| Whose unit it is, above the card | the same name in 13 of 14, unsure in one |

- One look at a match (screen, wave, money, prices, card, enemies) takes about 70 ms on the owner's PC at 1560 x 720. A phone may need
  several times as long. That isn't measured yet.

## How it plays: PC and phone

| On the PC | On the phone |
|---|---|
| Keys 1 to 6 take a unit | tap on it in the bar at the bottom |
| Mouse moves to a spot | tap on the floor there: the unit in hand goes there |
| Click places it | tap on Confirm |
| Q puts it back | tap on it in the bar once more (a tester says so). Only while Confirm is on the screen, or that tap would take a unit |
| E upgrades | tap on the green price button of the open card |
| Q closes a card | tap on the X at its corner, only while a card is open |
| Q as a sign of life after 10 minutes | a tiny swipe |
| Arrow keys turn the camera | swipe over a free part of the screen. The first time it makes a small swipe, measures how far that turned the camera by what both pictures have in common, and keeps the result for this phone. On a map it knows, the map tells the same for every later turn, so a wrong result doesn't stay |
| On a map it knows, it turns the camera so that the best places are in the picture | it takes the direction in which the buttons hide the fewest of them, and turns once |
| Another window is in front | Roblox isn't in front, so it waits. Also while Roblox shows its own pages: those are upright, the game never is. If nobody has touched the phone when that came up, it keeps the screen on and opens the game again after 20 seconds, later after a minute, up to ten times, but never over a call, an alarm or an alert |
| Keys go to the game, not to its chat | the chat lies on top of the cards, so it closes that. A keyboard that nobody has used for a minute goes away, too |
| A window gives no picture: something may lie over it | Android gives none, although the game is in front. The bar says so after 20 seconds, and that gets reported |
| It goes on looking while it is stopped | it takes no pictures until START. For how long anything has been so counts from there |

It only presses Confirm on a spot where the unit is green.

## How it is built

**One brain, three bodies.** `looter/system.py` already picks `windows.py` or `mac.py` for everything that touches the computer. The
phone gets a third file, `looter/android.py`, with the same functions. `bot.py`, `runner.py`, `vision.py`, `picker.py`, `camera.py`
and `config.py` are shared, so a fix for the PC is one for the phone as well.

This changes in the shared code, without changing what the PC does:
1. The keys and clicks of a match move out of `bot.py` into one small place with two versions: mouse and keyboard, or touch.
2. `vision.py` and `picker.py` learn where things are on a phone.
3. Where the code counts looks ("8 looks, 0.1 s apart") the phone gets numbers of its own, because it has only 3 pictures a second. The PC keeps its numbers.
4. `inputs.py` notices the player by the mouse cursor. On a phone it goes by touches that aren't the app's own.
5. `config.py` keeps the settings in the app's own folder on a phone.

`updates.py` isn't used on the phone: the app's Java part does the updates (the checksum in there needs Python 3.11, too).

**The app** is a normal Android project in `android/app`, for Android 9 and newer, 64-bit ARM. Android 9 and 10 give an accessibility service no pictures, and 11 one a
second, so up to there `Film.java` records the screen, which the player allows at START. It takes the newest picture when one is wanted, and stops drawing when none is:
- Chaquopy 17.2 (MIT licence) runs Python inside the app. OpenCV exists for it only as 4.5.1 with Python 3.10, numpy as 1.26. The code
  already runs with OpenCV 4.6 on old Macs, and all of it is valid Python 3.10. The APK should get about 30 MB.
- An accessibility service takes the pictures, taps and swipes, knows which app is in front, and shows the bar. This is what the
  test app does already, so its code is the starting point.
- Pictures are made 720 high before they are read. That is the size the code was made for, and it saves time.
- While it plays, it keeps the screen on.

**The phone pausing the app.** In the test the whole app stood still at least 7 times, for up to 36 seconds, and only ever while its
bar was hidden. Most likely that is Samsung's freezer for apps that look idle. Against that, all at once: the bar never goes
away, the app runs as a foreground service with a notification (since Android 13 that can't be seen, because the app doesn't ask for the right to show any), and the
setup asks for unrestricted battery. A clock in the app
notices when it was paused all the same, writes that into the log and reports it. Whether this is enough can only be seen on a Samsung.

**Crashes.** Mistakes in the Java and the Python part, and Android's own reason why the app ended last time, go into the log. The next
start reports them, if that is allowed.

## Updates

- There is one release on GitHub with the tag `android`, marked as a pre-release. The newest APK replaces the old one there, so the link for
  players never changes. It must never count as the "latest" release: the PC version updates itself from that one.
- The app looks there when it opens and every hour. If there is something newer it shows "Update". One tap downloads it and compares the checksum,
  then Android's own window asks whether to install it. While it plays it warns first that this ends the night.
- Android only takes an update that is signed with the same key. The key stays on the owner's PC and out of the repo. If it is lost, nobody can
  update any more, so the owner needs a copy of it in a safe place.
- What nobody can promise: where Play Protect or Samsung's Auto Blocker stopped the first install, an update may be stopped as well. The app then
  says what to do. Play Protect stopping the first install is the normal case: in most countries it does that with every app from a browser, a
  messenger or a file manager that can be switched on under Accessibility, and that window has no button to go on.
- For the first install, testers get the steps together with the link. Whether the public page should tell players how to pause Play Protect is the owner's
  decision, once it gets that far.

## Reports

- They go to the same receiver as those of the PC version, with the same rules: the app asks once, at the setup, and sends nothing before that.
- When something goes wrong it sends the log, the settings, the versions, the phone's model and the last pictures of the game. During the test
  phase also once after the first night of each version, so that good nights are seen, too **(my call)**.
- The chat, the list of players, and the player's name over a unit card and on the page with the votes are made unreadable first.
  Another app on top of the game is black. While something comes up or goes away, and when it is as large as the game, the report goes without a picture, because
  nobody knows where it can be seen then. Android doesn't tell the app about the short messages at the bottom ("toasts"), so one of those can be on a picture.
- The app's texts have to say this. The test app said that it can't send anything by itself, and that isn't true here any more.

## How it is tested

1. On the PC, with the pictures from the A55. Names and chat are removed before any of them goes into the repo, which is public.
2. On the PC, with whole matches on the practice map that the PC tests use (`tests/practice.py`), played by touch and with 3 pictures a second.
3. The Java part on the PC, with stand-ins for Android's own classes. The emulated phone isn't used, so the first tester's phone is the first one that opens the
   app. That is why everything that can go wrong is written into the log, and why a report can go out even if Python doesn't start.
4. On a real phone: testers play whole nights, and the reports show what happened.

## What gets downloaded to the owner's PC

About half a GB in all, which is an estimate. It goes next to the Android tools that are there already:
- Gradle, 135 MB, from services.gradle.org
- Google's build plugin for Android and its parts, from Google's and Maven's servers. This is most of the rest
- Chaquopy with Python 3.10 for phones, from Maven, and OpenCV and numpy for it, from chaquo.com: about 25 MB
- Python 3.10 for the PC, through uv. Chaquopy needs the same version there as in the app, and the PC has 3.11 to 3.14

## In which order

1. The smallest app that has Python and the older OpenCV in it and reads one picture. That is the biggest unknown, so it comes first.
2. The reading learns the phone's layout. Only on the PC.
3. The app: pictures, taps, the bar, the settings.
4. Touch controls in the shared code. All tests of the PC version still pass. (0.1 was built with the macro of 2.0.8, because 2.0.9 wasn't ready. 0.2 has that.)
5. Reports, then updates.
6. The first version goes to testers. It writes down how long a look takes on their phone. If that is too slow, it reads what rarely changes, like prices,
   less often. What their reports show gets fixed.
7. Once it has won whole nights on two different phones, the link goes into the README for everybody **(my call)**.

All of it happens on the branch `wip/android`, brought up to `origin/main` first. It goes to `main` when the owner says so.

## Still open

- **What is new in 2.2** has only run on pretend phones: both kinds of Endless, the way back to an elevator, enchanting and **Turn off**. The first run and the first
  way of each kind are reported, so the reports will tell.
- **The game's Enchant page** looks different since 26 December 2026. Its new places are measured on a PC, on a page without a unit. Nobody has seen yet where it says
  what a roll has brought, the question it asks before a rare enchant goes, or the page on a phone. When it can't read the page it says so and presses nothing.
- **A finger that moves the camera in the middle of a match.** A finger never swipes level, so it tilts the camera as well. Since 0.3 it looks for the tilt, too: in whole
  matches on the ten maps it knows, with seven such moves each, it found its units again in 63 of 70 (0.2: 9 of 70, and in 35 it believed a wrong view). What is left:
  Game 2, Night 4, where many views fit about as well (3 of 7), and a tilt of ten degrees with a wide turn. On a map without a plan it turns back as far as it can measure
  that, and the floor tells where the units are then. On the tester's real pictures the floor had too little to go by in 11 of 13 pairs, so on a real phone a tilt there
  will mostly end with it saying that it can't tell, and leaving those units alone. Since 0.4 it also looks all the way round for the path after a finger and turns back
  to its units, with and without a plan. When you have walked away it goes on without the map and places new units where it sees enemies, until you are back.
- **The beginning of a night.** On most phones the camera looks 45 to 70 degrees further to the left than on a PC, and then little or nothing of the path is in sight. Of
  29 matches on Game 1, Night 1 seven went by without the map for that reason. The version after 0.4 looks round for a map that the votes have told. On a pretend phone it
  found the map in all of 50 beginnings that way (0.4: 40). How that goes on a real one the log says: how well the map fits, and in which direction.
- **Nights without a plan.** The bar at the top hides the path where it is far away. Since 0.3 it counts what moves on a carpet as enemies, and turns the camera when no
  place reaches the path. On the ten layouts played without their plans the first unit was down 12.2 s after the start (0.2: 13.4 s, a PC: 10.0 s). With nothing drawn on
  the floor and the enemies behind the bar, it still waits twelve seconds for one.
- **Oldest phones.** Android 9 to 11 has only been tried with stand-ins. Open there: how warm it makes a phone that everything is drawn twice, whether 4 GB of memory are enough
  for the game and this together, and how long a look takes. When Android has closed it, it can only go on by itself where the recording needs no new yes: on Android 9 with
  "Don't show again".
- **Newest phones.** Some can be switched to larger memory pages (16 KB). Android 16 and newer load this OpenCV there all the same, because the manifest asks for it. On
  older ones the app says that it can't run.
- **Roblox** can tell that taps come from an app. It took all of them in the test. Whether it minds in the long run is unknown.
- **From January 2027** Google's check of the makers spreads to all countries and to apps from the web, over some months. After that a phone neither
  installs nor updates an app whose maker isn't registered, also if it has the app already. There are three ways: the free account for few phones
  (at most 50, each one entered; no ID, but the real name and address, and it can become the full one later), the full one (25 dollars and an ID), or
  every player allows "Apps from unverified developers" in the developer options, with a restart and a day of waiting. The owner decides that before
  the first release.
