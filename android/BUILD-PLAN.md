# FNTD Looter 2 for Android: how it gets built

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An APK that plays the Nights and the Christmas nights of Five Nights TD Legacy by itself on a phone, with the PC macro's own code.

**Architecture:** The package `looter/` runs inside the app through Chaquopy. `looter/android.py` is its third platform file, `looter/touch.py` its hands,
`looter/layout.py` says where the game has its things on a phone. A thin Java part takes the pictures, taps, shows the bar and the page, updates.

**Tech Stack:** Java 17 language level on JDK 21, plain Android views, Gradle 8.14.3, Android build plugin 8.13.2, Chaquopy 17.2.0, Python 3.10,
numpy 1.26.2, opencv-python-headless 4.5.1.48, pytest.

**Spec:** [android/PLAN.md](PLAN.md)

## Global Constraints

- The emulated phone is not used at all ("Build without emulator"). The first tester's phone is the first real run, so nothing may fail without a trace:
  every part writes what goes wrong into the log, and the log can be sent and shared even if Python never started.
- The tests of the PC version pass without being changed. On a PC nothing behaves differently.
- Android 9 (API 28) and newer, target 36, `arm64-v8a` only, landscape, one Roblox window. Packages `com.roblox.client` and `com.roblox.client.vnggames`.
- Never buys, never taps blind, never taps in another app, never sends a picture of anything but the game. No several accounts, no marked spots.
- With one of Roblox's boxes in front it taps nothing, says so in the bar and reports it.
- Pictures are read 720 high. At most 3 a second.
- The player touches the game: waits 5 s, on an end screen 1 s. STOP always works.
- Night until one is chosen: Game 1, Night 1, Easy. Slots 1 to 6, of which 1 to 5 are on. Upgrades on, 1.5x speed on.
- Texts are English. No names of players and no chat in the public repo.
- Reports go to `https://fntd-looter-reports.legomaster188.workers.dev/`, nothing before the player said yes.
- Updates come from the release with the tag `android`, never from "latest". The signing key stays out of the repo.
- Downloads only what the spec lists. Work runs at low priority. Commits stay on `wip/android`, nothing is pushed.

## What turned out differently

The tasks below say what was planned. This is different now:

- Gradle is 8.14.9.
- What depends on the platform stands in `layout.now`: `touch`, `look_s`, `looks`, `rest`, `looks_in(seconds)` instead of `system.TOUCH`, `LOOK_S` and `LOOKS`, and `names` and `votes`
  instead of `private`.
- The bridge also has `covered(x, y)`, `over()` and `log()`. A picture says how old it is (`age`, in ms) and where other apps are on top of the game (`over`), instead of `taken`.
- `looter/phone.py` has `play(on)` instead of `toggle()`, and `wrong(what)` instead of `ended` and `stood_still`.
- The bar doesn't move away when the macro has to tap below it. It lets that tap through. While something else is in front only a dot of it is left.
- When the app crashes while Python is loading, it leaves Python out the next time, so that the page opens and a report can go out.
- The Java part is checked by `tests/test_phone_java.py`, with the stand-ins in `tests/java/android.txt`. It needs a JDK 17 or newer, and the app has to be built once.
- Other shapes of screens are tested with the drawn phone of `tests/phone.py`, not by cutting pictures.
- On a phone a turn of the camera is measured without MAGSAC, because in OpenCV 4.5.1 that can crash when two pictures don't show the same place. While the player stands still, the
  camera can only go around them. So it tries every such turn up to 80 degrees and takes the one that most things agree on: at least 10 of them, and a third of all. Only if that
  finds nothing, it asks RANSAC. The first turn is only 12 degrees, so that phones on which a swipe goes further can measure it, too.

Version 0.2 has the macro of 2.0.9. This is different there on a phone:

- OpenCV 4.5.1 can't find straight edges: `createLineSegmentDetector` only says that it was taken out. `camera._edges` does that on a phone. On 199 pictures it read the same
  tilt as OpenCV's to within a degree wherever both did.
- The tilt can be anything from 10.5 to 44.5 degrees (`camera.TILTED`), because a finger that turns the camera tilts it, too. A PC only believes what the game picks.
- `layout.now` also has `front`, what is in front of the map, and `hides`, what is in front of the line over a card that says whose unit it is.
- A map has to fit better before it counts (`maps.SURER`), because the player may have walked away already.
- On a map it knows, the camera turns to where the buttons hide the fewest good places (`bot._clearest`). The PC's way put them behind the phone's top bar on some maps.
  One turn is enough, also when the swipe goes 5 % too far or not far enough.
- The map also tells how far a swipe has turned the camera (`TouchHands.went`). Two pictures of a dark map often have too little in common for that.
- When a finger has turned the camera, it doesn't watch the enemies until it knows where the camera stands now, and it forgets where it saw them before. It looks for the map at
  other tilts as well then (`Map._tilted`).
- A turn is measured with the tilt that was read, if there is one (`Match.read_eye`). On 717 drawn pairs of pictures that told 484 turns, 3 of them wrong. The way before told 435, 96 of
  them wrong.
- Windows of other apps on top of the game are left out where it looks for the map and the tilt (`layout.front_of`).
- The base's bar hides the far end of the path and the enemies there. So on a map it doesn't know it waits only 2 seconds for somebody on the path that it sees on the floor
  (`HIDDEN_S`), and up to 12 seconds for a good place to come in sight (`OUT_S`).
- It doesn't turn to enemies that come nearer to the middle by themselves: a phone is so wide that it sees them while they are still beside the player.
- There is no log of Roblox's to take the player's name from. It learns that from the cards of its own units, also where a letter isn't quite clear.
- As long as it can read the money, a unit only counts as down when that went down (`_placed`). A phone takes so long for it that an enemy may have stood there before.
- On Endless a unit is sold with a tap on Sell on its card, and only there: `TouchHands.sell` looks first whether that card is still open. There is no X key by touch.
- After a finger the map of Endless is looked for in every direction and tilt around the place where you begin (`endless._round`). That is always the same one: on nine
  real pictures it was 2.4 studs off at most. Of six pictures of real matches the right view fitted 0.73 to 0.91, and no wrong one came near that. So from there 0.6 is enough.

Version 0.3 is about what a phone has and a PC doesn't: a finger on the game, and the bar at the top. All of it is behind `layout.now.touch`, so a PC plays as before.

- **A finger tilts the camera.** After one has been on the game, `maps.Map.find` also looks for the tilt (`_tilted`, asked for with `tilts`): every turn and every tilt,
  as far from your head as it was. Such a view may fit less than a turned one (`TILTS`), because units and enemies stand on the path by then, but it has to fit 1.5 times
  as well as any view that stands somewhere else (`ALONE`). Else it was only turned, as its own swipes do, if that fits nearly as well (`SAME`). Of 295 drawn moves that
  found 238 again, 8 a little beside where it is, 2 wrong, and 44 not at all (looking for turns alone: 115).
- **Only after a finger, and not after a mere tap.** That search takes ten times as long as the one for a turn, and on some maps units and enemies hide the path in two
  looks of three. So `Match.fingered` asks for it, and `HIDDEN` tells a tap from a move: after a real move the old view fitted 0.39 of what it did before at most, with
  the path only hidden never less than 0.4.
- **The runner tells the window that you touch the game** (`Bot.touched_by_you`). A view that doesn't fit any more isn't kept then. And whether the enemies walk on the
  map is checked after the camera (`_check_map` from `_see_map`): one look through the old view was enough to give up a map that was right.
- **Without a map** it keeps the last pictures (`Bot.lately`), takes one from before your touch, measures the turn and turns back (`_find_back`, without looking around).
  A tilt looks like a small turn to `camera.Change`, but only to a part of the picture: after a finger a turn counts if 0.55 of what has moved fits it (`TURNED`; tilts
  came to 0.48 at most, 13 real turns by the tester's finger to 0.59 at least). Where a place on the floor is after a tilt, the floor itself tells (`_on_the_floor`, a
  homography of what moved in the lower part of the picture, if most of that lies on one plane). On the drawn floor that is right to within a hundredth of the picture's
  height. On the tester's real pictures the floor had enough to go by in only 2 of 13 pairs, so on a real phone a tilt will mostly end in `_lost_sight`: it says so
  once and never taps those units again. Then it reads the tilt again.
- **The bar at the top hides the path where it is far away.** The bars of the enemies are behind it, so `_moves_on` counts what moves on a seen carpet as enemies
  (`WALKED`). And when no place reaches the path (`_out_of_reach`), `_beside_the_buttons` turns the camera to where more of it is clear of the buttons. Turning before
  anybody is out, or whenever more could be seen, cost time and lives on the real layouts, so it doesn't.
- `tests/test_phone_finger.py` has a test for each of these.

The code has the macro of 2.1 since version 0.4, and that of 2.1.2 for the version after it. This is different there on a phone:

- The card of a unit is at the side of the screen, so it can't tell that a unit in front of the one it wanted has opened (`_is_in_front`). The taps for an upgrade go to a
  unit's head and to both sides of it as on a PC, but never behind a button (`layout.now.hud`).
- `Bot._unseen` is only so when Android gives no pictures although the game is in front. The bar says "Can't see the game" then, the log what to do, and it is reported,
  because such a phone can't play at all. A black picture isn't that: with one it is stuck on a page it doesn't know.
- Roblox's own pages are upright (`android.upright`). They count as if another app was in front, and the bar says "Open the game".
- It doesn't look while it is stopped or another app is in front. So a page, a wave, or money it couldn't read before that say nothing about now (`phone.play`,
  `Bot.problem`), and when you have left a match meanwhile, it doesn't report that it is back in the lobby (`Player._check`).
- It presses Reconnect and OK, and closes the pop-ups about events, as on a PC. In the box about too little memory, which only phones have, the white button leaves the
  game: there it presses the other one, Keep Playing. Watching how you pick a night is only for a PC. Every other box of Roblox's is "Roblox asks something".
- Your finger can turn the camera anywhere, and 60 degrees are a centimetre. So afterwards it looks all the way round for the path or the floor, and turns back to where
  its units are (`DRAGGED`, `Match.home`, `Map.again`). The same if your finger was there before it found the map, when the votes tell which one it is (`_is_away`).
- The camera begins up to 70 degrees further to the left than on a PC, with nothing of the path in sight. If the votes have told a night whose map it knows and it can't see
  that after two looks, it turns a fifth of the way round and looks twice more, up to five times (`BESIDE_IT`, `_is_away`, `_look_around`). When it was nowhere, the game may
  have changed the map, and it doesn't look round for that one again (`Bot.nowhere`). After a turn of its own it also looks for the map anew: the view before was a little
  off, and after a turn that is more.
- When it sees the path nowhere all the way round, you have walked. It goes on without the map then, until it sees that again (`_walked_away`). Units it can't find any
  more count for nothing, and new ones wait until it sees where the enemies walk: it looks all round for them, twice at most (`_lost_sight`). They went down wherever it
  looked before, up to 128 studs beside the path.
- A picture takes a phone a third of a second, and on a PC next to nothing. So the last one does for the next step if nothing was touched since (`Bot._now`, `android.now`), and
  it learns how the game behaves on this phone: whether the money for a unit goes at once, and where a card comes to rest. With plenty of money six units with all of their
  levels take 44 seconds instead of 65. In a match with a usual income the money is what it waits for, and there it makes no difference that could be measured.
- Confirm is found by its black inside (`vision.confirm_button`). The green ring around a unit's range can run behind its frame, and then the frame was no button any more.
- Roblox's thumbstick can lie on Confirm. The first touch on the floor takes it away, so it does that when it can't see Confirm.
- The game's chat lies on the X of a unit's card. So it closes the chat before it taps a unit (`vision.open_chat`).
- The end screen fades in and out, and it is only there for about ten seconds. Whether a night was won says the height of the title: since 25 December 2026 the game has a red
  line of its own at the top, and by its red every night was lost (`TITLE_BY_TOUCH`). An end screen that goes dark is no trouble that anybody has to hear of (`_goes_dark`).
- A unit's card can still show behind the end screen, where nothing reacts to a touch. 0.3 tried to close it before each tap on YES until the ten seconds were over
  (`TouchHands.over`).
- A tap opens the unit in front, up to four studs beside it and seven above its feet, and a card at the side of the screen doesn't tell whose it is. So each unit is tapped
  where none of its units in front of it opens (`_past_others`), and one that is hidden completely waits until those have their levels (`_waits`). When it has opened one
  of another player there, it tries every place: where those stand it doesn't know (`Unit.theirs`). How far a tap reaches was measured on PCs, so after one that opened
  nobody the next comes closer (`CLOSER`).
- Trying a place for a unit costs a phone about a second, a PC a quarter of that. A night on an unknown map was lost that way: the first enemies came out more than 100
  studs away, ten places there were red, nothing came of Confirm, and then the slot rested. So until the first unit stands, places more than 90 studs away come last
  (`FAR`), it tries fewer of them in a row (`FEW_SPOTS`), and no slot rests longer than a second. At Christmas the floor shows the path however far away it is, so the
  part in sight counts although the enemies are still somewhere else. On other nights the track nearby can be one that nobody takes.
- A map can have a second track on which nobody comes for a long time, or ever. 0.4 took everything drawn on the floor for the enemies' path when no good place was left
  where they walked, so units stood where nobody came. Now only the track next to where they walked counts (`Side.track`). And on Christmas 1-3 the first two waves only
  take one of the two ways (`Map.since`), so the first units stand there. On PCs they still go to both from the start: five of five nights were lost there, on Easy.
- A card that doesn't close is like something of another app in front of the game: what is behind it waits, and the rest goes on (`TouchHands.stays`).
- YES gets its tap as on a PC: a second after your last touch, or after three at the latest (`Runner._anyway`). A finger that is still on the screen can cancel it, so then it
  tries again.
- Whether the camera stands as it did before keeps a wrong view of the map out (`camera.Sight`, `Bot._surely`). It leaves out where a phone has the chat and the list of players.
  In 97 of 99 pairs of real phone pictures in which the camera had stood still it said so.
- When a tap on Upgrade took no money, it looks at the card's price, twice, because a new one means a level, too (`_by_its_card`). That is two more pictures, so it only does
  that with plenty of money, when as much can come in as a level costs.
- In the lobby nothing goes on until somebody walks into an elevator. So it only looks every 2.5 seconds there (`Player.pause`).
- On tablets and on open folding phones the units' bar goes by the width of the screen, so it is small and higher up (`layout.fit`).
- One lost tap says nothing about a unit's limit, an open chat or a place, and neither does the time in which it couldn't look.
- The Enchant page (`looter/enchant.py`) is the same on a PC and on a phone. Right beside ENCHANT Souls are sold for Robux, so it taps nothing there but ENCHANT, and YES when
  the game asks before a rare enchant goes. The Souls and the new enchant come one after the other, and the button ignores a second after each press: it never presses again
  before it knows what the last press has brought, and what it can't read ends it. It rolls only on a page that was open when you pressed START.
- From the lobby it goes back into an elevator by itself (`looter/lobby.py`), on a PC and on a phone. Nothing on the screen says where you stand there, and the colours of the
  walls look different on each phone, so it reads the floor: how its black and white squares lie tells to a fifth of a stud where the camera is. They all look the same, so
  it begins only where everybody comes in, on a round carpet whose edges tell which square that is, and after each stretch of at most 17.5 studs it looks again. It never
  taps there: a finger on the left walks, a swipe turns, and the floor tells how far that swipe has turned the camera. What isn't where it should be ends it, and then the bar
  says "Walk into an elevator". Which elevator it is, it knows from the last match (`Bot.plays_in`, `played` in the settings). The places were measured on pictures of the
  lobby of December 2026: when the game changes that, `WAYS` has to change, too. The tests walk through a drawn lobby (`tests/hall.py`). **Nobody has seen it walk in the real
  game yet**: the first time it gets into an elevator of each kind on a phone is reported once for each version, and each time it doesn't as well.
- A finger on the way to an elevator could press something: even a short swipe on a button does. So it looks at the floor before every step, and there has to be some of it in the
  middle, where the game's own pages are (`_middle`). It waits up to ten seconds for that. When you have touched the game meanwhile, it compares what the place looked like
  before and after (`Way.yours`). If that isn't the same, it finds out anew where you stand, because the squares look the same every few steps.
- To the elevators for Christmas nights a door in the lobby leads into another place, with snow on the ground. There it goes by the planks that lie on the snow: they are all
  different, so they also tell at which of the two spots you came out (`on_snow`). The elevator for one player is 36 studs to the side, and leaves 5 seconds after somebody is
  in it. When the event is over, the door stays shut: after three tries it leaves it to you. Roblox's own camera for touch ("Follow") turns with you when you walk more than 17
  degrees to the side, but not for two seconds after a swipe. So a tiny one to and fro comes before each walk to the side (`AHEAD`).
- **Turn off** (`LooterService.turn`) leaves the app switched on under Accessibility, because many players don't find that again. It only takes the bar away, stops looking and
  tapping, and stays like that until somebody presses Turn on, also after the phone was started anew. Off and on under Accessibility counts as Turn on.
- When something else comes to the front and nobody has touched the phone, it opens the game again (`LooterService`). When Android has closed the app in the middle of a night,
  it goes on by itself, unless that took more than five minutes (`App.LATE_MS`).

## Review Focus

1. Another window comes to the front in the middle of a step (a call, the notification shade, the keyboard, Roblox closed): not one more tap, and it goes
   on when the game is back. (Task 3)
2. The app stood still between a picture and the tap (36 s in the test): the tap isn't done on what the old picture showed. (Task 3)
3. A phone of another shape, size or density: 16:9 to 21:9, 1080 or 1440 high, other pixels per point. Buttons are found and swipes turn as far. (Tasks 2 and 4)
4. The player touches the screen while the app is tapping: Android cancels that tap. It counts as the player's, and no unit stays in hand. (Tasks 3 and 5)
5. Python or OpenCV doesn't start on a phone: the page and the bar say so, and a report goes out all the same. (Task 5 and 6)

## Files

| File | What it is for |
|---|---|
| `looter/layout.py` (new) | Where the game has its things, as parts of the picture: `PC`, `PHONE`, and `now`, the one in use |
| `looter/android.py` (new) | The same functions as `windows.py`, over the `Bridge` object of the app |
| `looter/touch.py` (new) | `TouchHands`: the methods of `inputs.Hands`, done with taps and swipes |
| `looter/phone.py` (new) | What the app calls: begin, toggle, settings, report. Has the loop for one phone |
| `looter/enchant.py` (new) | Reads the game's Enchant page, and rolls there |
| `looter/lobby.py` (new) | Finds the way from where you come into the lobby to an elevator |
| `looter/vision.py`, `picker.py`, `camera.py`, `bot.py`, `config.py`, `system.py`, `reports.py` | Learn the phone, see the tasks |
| `android/settings.gradle`, `build.gradle`, `gradle.properties`, `gradlew*`, `gradle/wrapper/` | The Gradle project |
| `android/app/build.gradle`, `src/main/AndroidManifest.xml`, `res/` | The app |
| `android/app/src/main/java/fntd/looter/` | `App`, `LooterService`, `Eyes`, `Fingers`, `Bar`, `Brain`, `Bridge`, `Notes`, `Sender`, `Updater`, and the pages: `Page`, `MainActivity`, `SettingsPage`, `EnchantPage` |
| `android/release.py` | Builds, signs and checks the APK, writes `version.json` |
| `tests/phone.py`, `tests/test_phone_*.py`, `tests/phone/` | A simulated phone, the tests, and pictures without names |
| `android/README.md` | How to build it, and the steps for a tester |

## Tasks

### Task 1: An APK with Python, numpy and OpenCV in it

**Files:** the Gradle project, `android/app` with an empty activity, `.gitignore`.

**Produces:** `./gradlew :app:assembleRelease` puts `looter/*.py` and `assets/` into the APK, so that `looter.vision.ASSETS` is right there. `buildPython` and the SDK
path come from `android/local.properties`, which isn't in the repo.

- [x] Python 3.10 for the PC (`uv python install 3.10`) and an environment of its own with numpy 1.26.2 and an OpenCV as old as the phone's (4.5.x)
- [x] Run the PC tests in it: `python -m pytest -q`. Expected: the same passes as with Python 3.13. What fails because of an older OpenCV gets fixed in `looter/`, without
  changing what newer ones do
- [x] Gradle project with a wrapper pinned by its checksum. A `Sync` task copies `looter/*.py`, `assets/` (without the icons) and `data/nights.json` into `build/python`, which is the source folder for Chaquopy
- [x] Build it. Expected in the APK: `libpython3.10.so`, the wheels of cv2 and numpy for arm64, `looter`, `assets/glyphs.json`. Under 45 MB
- [x] Check in the wheel itself that `cv2` has every function that `looter/` calls (names in the binary), above all `SIFT_create`, `findEssentialMat` with `USAC_MAGSAC`, `imencode`
- [x] Commit

### Task 2: The reading learns the phone's layout

**Files:** `looter/layout.py`, `vision.py`, `picker.py`, `camera.py`, `bot.py` (play area and chat), `tests/phone/*.png`, `tests/test_phone_vision.py`.

**Produces:**
- `layout.Layout` (frozen dataclass) with `wave`, `slash`, `health`, `base`, `still` (what never moves when the camera turns), `noise` (what moves but is no enemy), `play`, `hud` (no
  unit goes there), `chat`, `players`, `private`. `layout.PC` has today's numbers. `layout.now` is the one in use
- `vision.confirm_button(img) -> Hit | None`, `vision.card_close(img, card) -> Hit | None`, `Card.upgrade: tuple | None` (not part of `==`), `PriceReader.places(img) -> {"1": (x, y), ...}`
- `vision.phone_box(img) -> bool`: something large and plain in one of the colours of `BOXES` is in the middle

- [x] Cut the test pictures out of the A55's: a whole picture of each kind, 720 high, name and chat painted over. Look at every one before it is added
- [x] Tests on them, all with `layout.now = PHONE`: `test_reads_wave_money_health`, `test_night_page` (games, five nights, difficulty, arrows, vote), `test_votes_page` (Night 1, Christmas or not),
  `test_card` (price has 4 digits for $1200 and 3 for $800, Sell, upgrade button, X), `test_confirm_only_with_a_unit_in_hand`, `test_slots`, `test_end_screen_lost`, `test_enemies`,
  `test_no_box_of_robloxs_in_any_picture`, `test_a_box_of_robloxs` (drawn at the phone's scale in each colour)
- [x] Each also at 16:9, 20:9 and 21:9, made by cutting or widening the middle, where that is possible
- [x] Run: fails. Implement. Run: passes, and all PC tests as well
- [x] Run it over all 155 pictures (not in the repo): wave and money 139 of 139, health in all of them with the bar in sight, no wrong screen
- [x] Commit

### Task 3: Touch instead of mouse and keys

**Files:** `looter/android.py`, `touch.py`, `system.py`, `bot.py`, `config.py`, `inputs.py`, `tests/phone.py`, `tests/test_phone_touch.py`.

**Consumes:** what Task 2 produces.

**Produces:**
- The bridge, as `android.py` uses it. `Bridge.java` has the same methods (Task 5), a test compares the two:
  `picture() -> object with pixels (byte[], RGBA), wide, high, row, left, top, taken` or `None`, `front() -> bool`, `touched() -> int` (ms since the player's last touch),
  `tap(x, y, ms) -> bool`, `swipe(x0, y0, x1, y1, ms) -> bool` (both wait for the end, `False` if it was cancelled), `density() -> float`, `show(text, playing)`, `awake(on)`, `note(text)`
- `system.TOUCH` (False on a PC), `system.LOOK_S` (0.1 / 0.35) and `system.LOOKS` (1 / 3): how far apart pictures are, and the least of them to wait for something
- `TouchHands(go)` with `begin, waits, yours, user_active, focus, covered, move, click, key, has_clicked, PAUSE_S, why, window, clicking`. `key("1".."6")` taps the slot and
  remembers that a unit is in hand; `move` taps the floor only then; `click()` taps Confirm; `key("Q")` taps the slot again only while Confirm is there, and X only while a card is open;
  `key("E")` taps the price; `key("LEFT"/"RIGHT", hold)` swipes `(hold - camera.LATE_S) * camera.DEGREES_S` degrees
- `android.fresh(seconds)`: the last picture if it was taken after the last touch and isn't older than that

- [x] Tests with a scripted bridge: `test_a_unit_goes_down_by_slot_floor_confirm` (order and places of the taps), `test_never_confirms_what_isnt_green`, `test_puts_a_unit_back_only_while_confirm_is_there`,
  `test_closes_only_an_open_card`, `test_upgrade_taps_the_price`, `test_swipe_length_goes_by_density`, `test_measures_the_first_turn` (a phone that turns 1.3 times as far ends up right, and the number
  is in the settings), `test_swipe_begins_beside_units`, `test_no_tap_when_another_window_is_in_front`, `test_no_tap_on_an_old_picture`, `test_cancelled_tap_is_the_players`, `test_waits_5_s_and_1_s`,
  `test_nothing_blind` (strange end screen, YES only by its text, box of Roblox's, lost connection: no tap at all), `test_picture_is_the_games_window` (cut out, 720 high, positions go back to the screen)
- [x] Run: fails. Implement. Run: passes, and all PC tests as well
- [x] Commit

### Task 4: Whole matches by touch

**Files:** `tests/phone.py`, `tests/test_phone_practice.py`.

**Consumes:** `Practice` from `tests/practice.py`, the bridge of Task 3.

**Produces:** `PhoneMap(Practice)`: the practice map with a phone's screen over it (bar with the units, Confirm, card with its buttons, X, speed button, waves, money and health where a phone has them), which
only knows touches, gives 3 pictures a second and has a clock of its own.

- [x] `test_a_night_by_touch`: units and upgrades go down, nothing gets through any more, no tap outside of the game's buttons and the floor
- [x] `test_enemies_from_two_sides`: finds the other side by swiping and comes back to within 2 degrees
- [x] `test_christmas`: turns to the drawn path before the first unit
- [x] `test_other_phones`: 1280x720, 1600x720 and 1680x720, density 2.0 to 3.5
- [x] `test_a_slow_phone`: a look takes 1 s, and still 6 units are down before wave 4
- [x] `test_from_the_night_page_to_play_again`: picks, votes, plays, presses YES, on real page pictures
- [x] What these show gets fixed in the shared code or in `touch.py`. Commit

### Task 5: The app

**Files:** all of `android/app/src/main` but `Updater` and `Sender`, `looter/phone.py`, `tests/test_phone_app.py`.

**Consumes:** the bridge of Task 3.

**Produces:** `phone.begin(bridge, about)`, `toggle() -> bool`, `running() -> bool`, `state() -> str` (JSON: running, text, wins, losses, night), `settings() -> str` (JSON), `change(name, value)` (JSON value),
`report(what) -> bool`, `ended(text)`, `stood_still(seconds)`.

- [x] `phone.py` with its tests: settings stay after a restart, a wrong value changes nothing, `begin` twice is once, no pictures while it doesn't play, only the night's settings that a phone has
- [x] `App`: catches every mistake into a file. `Notes`: the log, one file of at most 1 MB, and sharing it as text
- [x] `LooterService`: which window is in front, foreground service with a notification, a clock that notices when the app stood still for more than 3 s, clean end
- [x] `Eyes`, `Fingers`: from the test app. A touch that isn't its own counts as the player's, a cancelled one of its own as well
- [x] `Bar`: START / STOP and one line of text, at the right edge, moves up and down between 12 % and 74 % of the height, there as long as Roblox is in front
- [x] `Brain`: starts Python on a thread of its own. If that fails, the bar and the page say "This phone can't run it yet", with the reason in the log
- [x] `MainActivity`: how to set it up as long as something of that is missing, the night, wins and losses, report, version. `SettingsPage`: all else that can be changed, what to know, the log
- [x] `test_bridge_has_what_python_calls` and `test_java_calls_what_phone_has`: compare names and numbers of arguments in both languages
- [x] The Java part runs on the PC with stand-ins for Android's classes: on, off, bar, tap, cancelled tap, no picture, Python missing
- [x] Commit

### Task 6: Reports

**Files:** `looter/reports.py`, `phone.py`, `Sender.java`, `tests/test_phone_reports.py`.

**Consumes:** `layout.now.private`. **Produces:** `Sender.send(what, about, log) -> boolean`, for when Python isn't there.

- [x] Tests: nothing goes out before a yes; the name over a card, the votes, the chat and the list of players can't be read in what is sent (checked on the A55's pictures); no picture when Roblox wasn't in
  front; the last crash and a pause are reported at the next start; the first night of each version is reported once; the phone's model, Android's version and the time a look takes are in it
- [x] Implement, all PC tests as well, commit

### Task 7: Updates

**Files:** `Updater.java`, `MainActivity`, `android/release.py`, manifest.

**Produces:** `version.json` (`code`, `name`, `sha256`, `size`, `news`) beside `FNTD-Looter-2.apk` in the release `android`.

- [x] Looks when the page opens and every hour, also while it plays. Newer `code`: the page and the bar say so
- [x] One tap downloads, compares size and checksum, and opens Android's own window. Every way it can go wrong has a sentence for the player: no internet, wrong checksum, not enough room, stopped by Android,
  other signature
- [x] On the PC with stand-ins: newer, same, older, broken download, no internet
- [x] Commit

### Task 8: The APK

- [x] Own signing key and its password, both outside the repo
- [x] `release.py`: tests, build, `apksigner verify`, `aapt2 dump badging`, Android's own check for mistakes (lint), what is in it, `version.json`
- [x] A fresh reviewer reads the whole branch. What is real gets fixed
- [x] `android/README.md` with the steps for a tester, PLAN.md says what is built, commit
- [ ] Hand the APK over and ask about pushing it
