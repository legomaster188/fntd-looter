"""The map of Christmas Endless: finding where on it you are, which way round it is, and what it does with that."""
import math
import re
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from looter import bot, camera, endless, maps, ring  # noqa: E402
from practice import Christmas, Endless  # noqa: E402
from test_sides import go_on, play, turned, you_turn  # noqa: E402

SLOTS = {"endless_slots": ["1", "2"]}
PLACES = {"between two houses": ((45, -27), 238), "beside the tree": ((15.5, 10.3), 356), "at the other houses": ((45.4, 22.7), 327),
          "inside": ((33, 19), 284), "at the way out": ((-46, 25), 60)}
TESTERS = (-25.6, -28.9), 193
LOOKS = 228, 328, 30, 58, 110, 138, 60, 83, 262             # where the camera looks when a match begins at each of ring.STARTS
ANYWHERE = pytest.mark.parametrize("you, looks", PLACES.values(), ids=PLACES)


def beside(view, world):
    """How far off the real place that is where it thinks you stand, and how many degrees the camera."""
    x, z = (a - b for a, b in zip(view.you(), (-world.one.tree[0], -world.one.tree[1])))
    return math.hypot(x, z), abs((math.degrees(view.turn) - world.yaw + 180) % 360 - 180)


def looks_round(world, most=9, begins=False):
    """What it says after so many looks, each after one more turn, and how many it took."""
    one, began = ring.Ring(), world.yaw
    for n in range(1, most + 1):
        img = world.frame()
        view = one.look(img, camera.tilt(camera.upright(img)), world.yaw - began, begins)
        if view:
            return view, n
        if n > one.looks():
            break
        world.yaw += one.turns(world.yaw - began)
    return None, n


def ways_by(world, unit):
    """How many of the six ways a unit there reaches well."""
    return sum(replace(world.one, ways=(way,)).away(unit["x"], -unit["z"]) < 13 for way in world.one.ways)


@ANYWHERE
@pytest.mark.parametrize("light", ["dark", "fog", "bright", "glow"])
def test_finds_you_anywhere_and_which_way_round_it_is(you, looks, light):
    world = Christmas(you, looks, light)
    view, n = looks_round(world)
    assert view and n <= 6, n
    off, turned = beside(view, world)
    assert off < 2.6 and turned < 2.0, (n, off, turned, view)


@ANYWHERE
def test_sees_no_wrong_dots_when_they_glow(you, looks):
    """On all but the lowest graphics they shine onto their doors and onto all that is beside them."""
    world = Christmas(you, looks, "glow")
    view = looks_round(world)[0]
    glows, world.glows = world.frame(), False
    plain = world.frame()
    without, with_it = (ring._sees(img, ring._shining(img), view)[:2] for img in (plain, glows))
    assert without.sum() >= 2 and with_it.sum() >= 1 and not with_it[without == 0].any(), (without, with_it)


@pytest.mark.parametrize("light", ["dark", "fog"])
@pytest.mark.parametrize("n", range(len(ring.STARTS)))
def test_knows_the_places_where_a_match_begins(n, light):
    (x, z), rng = ring.STARTS[n], np.random.default_rng(n)
    world = Christmas((x + rng.uniform(-1, 1), z + rng.uniform(-1, 1)), LOOKS[n], light)
    view, looks = looks_round(world, begins=True)
    assert view and looks <= 4 and beside(view, world)[0] < 2 and beside(view, world)[1] < 2, (looks, view and beside(view, world))


@pytest.mark.parametrize("n", range(len(ring.STARTS)))
def test_looks_for_you_where_a_match_begins_before_it_does_so_anywhere(monkeypatch, n):
    """To go through all places of the map takes a slow computer some seconds, and it did so after every turn of the camera. With four accounts
    there the waves were at the exit before the last one had placed anything."""
    world, tried, stands = Christmas(ring.STARTS[n], LOOKS[n], "dark", glows=True), [], ring._stand
    monkeypatch.setattr(ring, "_stand", lambda many: tried.append(len(many)) or stands(many))
    view, looks = looks_round(world, begins=True)
    assert view and beside(view, world)[0] < 1.5 and sum(tried) < 12000 * looks, (looks, sum(tried))


def test_looks_for_you_anywhere_else_only_when_you_can_have_walked(monkeypatch):
    """That takes a slow phone some seconds, and right after the game has put you there it can't find anything better."""
    world, places, views = Christmas(ring.STARTS[3], LOOKS[3], "dark"), [], ring._views
    img = world.frame()
    tilt = camera.tilt(camera.upright(img))
    monkeypatch.setattr(ring, "_views", lambda img, seen, tilt, spots: places.append(len(spots)) or views(img, seen, tilt, spots))
    one = ring.Ring()
    view = one.look(img, tilt, 0.0, True)
    assert view and beside(view, world)[0] < 2 and ring.CERTAIN <= one.worth < ring.SURE and len(places) == 1, (one.worth, places)
    ring.Ring().look(img, tilt, 0.0)
    assert len(places) == 3 and places[2] > 10 * places[1], places


@pytest.mark.parametrize("down", [21, 24])
def test_turns_to_where_nothing_of_the_game_hides_the_doors(down):
    """There the bar of the base is in front of those that it looks for, after the first turn."""
    world = Christmas(ring.STARTS[8], LOOKS[8], "dark", glows=True, down=down, back=14)
    view, looks = looks_round(world, begins=True)
    assert view and beside(view, world)[0] < 1.5 and looks == 2, looks


@pytest.mark.parametrize("light", ["dark", "bright"])
@pytest.mark.parametrize("you, looks", [TESTERS, *PLACES.values()], ids=["where a tester stood", *PLACES])
def test_sees_the_dots_in_the_light_of_better_graphics(you, looks, light):
    """On a tester's phone it never saw a single dot, and looked into all nine directions while the first waves came."""
    world = Christmas(you, looks, light, glows=True, size=(1624, 720))
    view, n = looks_round(world)
    assert view and n <= 3 and max(beside(view, world)) < 1, (n, view and beside(view, world))


@pytest.mark.parametrize("size", [(801, 599), (958, 599), (1920, 1009)])
def test_in_a_window_of_any_size(size):
    world = Christmas(*PLACES["between two houses"], size=size, down=20, back=14)
    view, n = looks_round(world)
    assert view and n <= 5 and max(beside(view, world)) < 2.6, (n, view and beside(view, world))


def test_never_takes_one_of_the_two_endless_maps_for_the_other():
    for world in Endless(-42), Endless(20), Endless(140):
        assert looks_round(world)[0] is None
    for you, looks in PLACES.values():
        assert endless.find(Christmas(you, looks).frame()) is None


def test_says_nothing_as_long_as_too_few_dots_are_in_sight():
    world = Christmas((15.5, 10.3), 356)
    world._flat = lambda *_: []
    one = ring.Ring()
    assert one.look(world.frame()) is None and one.looks() > camera.SIDES
    assert one.look(world.frame(), ahead=0)             # but it knows where on the ring you are


def test_a_report_says_what_it_has_seen_of_the_doors(monkeypatch):
    """As long as it doesn't know which of them is the way out."""
    monkeypatch.setattr(ring.Ring, "_which", lambda *_, **__: None)
    world = Christmas(*PLACES["beside the tree"], "fog", begins=30, down=21, back=14)
    play(monkeypatch, world, 14, **SLOTS)
    line = next(line for line in world.bot.story()[0].split("\n") if line.startswith("knows the map: "))
    assert re.search(r"to find it\. On the ring: \d\.\d\d sure, blue dots( \d+){6}, red dots( \d+){6}, doors without( \d+){6}$", line), line


@pytest.mark.parametrize("n", range(len(ring.STARTS)))
def test_puts_the_units_where_all_enemies_come_by(monkeypatch, n):
    world = Christmas(ring.STARTS[n], LOOKS[n], "fog", money=2000, income=40, caps=(6, 3), begins=27, asks=20, down=21, back=14,
                      first=(ring.STARTS[n - 4], LOOKS[n - 2]))
    play(monkeypatch, world, 75, **SLOTS)
    assert world.votes == [1] and any("votes for nice" in text for _, text in world.said)
    assert any("knows this map: Christmas Endless" in text for _, text in world.said), world.said
    come_by = [ways_by(world, u) for u in world.units]
    assert min(come_by[:5]) >= 4, (come_by, world.said)                # all that go down first stand well
    assert world.bot.plays_in() == "christmas endless"


def test_does_not_take_every_picture_for_the_view_that_only_a_door_has_told(monkeypatch):
    """Of the path nothing is in sight there. So nothing could speak against that view any more, however far the camera had turned."""
    world = Christmas(*TESTERS, "dark", glows=True, money=2000, income=40, caps=(4, 2), begins=0, down=21, back=14)
    play(monkeypatch, world, 30, **SLOTS)
    come_by = [ways_by(world, u) for u in world.units]
    assert len(come_by) >= 3 and min(come_by) >= 4, (come_by, world.said)


@pytest.mark.parametrize("you, looks", [TESTERS, PLACES["beside the tree"], PLACES["at the way out"]], ids=["where a tester stood", "beside the tree", "at the way out"])
def test_stands_at_the_path_when_nothing_tells_which_side_it_is(monkeypatch, you, looks):
    """It can only guess then, and looks the same from all six."""
    world = Christmas(you, looks, money=2000, income=40, caps=(4, 2), begins=8, down=21, back=14)
    world._flat = lambda *_: []                         # no doors at all
    play(monkeypatch, world, 40, **SLOTS)
    assert len(world.units) >= 3 and max(map(world.away, world.units)) < 10, ([world.away(u) for u in world.units], world.said)


@pytest.mark.parametrize("size", [(1280, 720), (816, 638), (1561, 720)], ids="{0[0]}x{0[1]}".format)
@pytest.mark.parametrize("naughty", [False, True], ids=["nice", "naughty"])
def test_votes_as_it_is_set(monkeypatch, naughty, size):
    """Without an answer the game waits for 20 seconds. It first puts you somewhere else, and only then this has an answer for it."""
    world = Christmas(ring.STARTS[0], LOOKS[0], "fog", asks=21.5, begins=30, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14, size=size)
    play(monkeypatch, world, 20, until=lambda: world.votes, naughty=naughty, **SLOTS)
    assert world.votes == [0 if naughty else 1] and world.MOVES < world.now < 8, (world.votes, world.now)
    go_on(world, 14)
    assert len(world.votes) == 1 and world.bot.match.view and world.units, world.said


def test_votes_again_when_a_click_got_lost(monkeypatch):
    world = Christmas(ring.STARTS[0], LOOKS[0], asks=21.5, begins=30, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14, deaf=1)
    play(monkeypatch, world, 14, **SLOTS)
    assert world.votes == [1]


@pytest.mark.parametrize("asks", [0, 21.5], ids=["the others have voted", "it votes"])
def test_looks_for_you_as_soon_as_you_stay_where_you_are(monkeypatch, asks):
    """Until then the game may still put you somewhere else. It had taken that for looks in which nothing was to be found: so it turned the camera away
    before it had searched the first picture, or waited for two more seconds."""
    world = Christmas(ring.STARTS[0], LOOKS[0], "dark", glows=True, asks=asks, begins=30 if asks else 8, down=21, back=14,
                      first=(ring.STARTS[4], LOOKS[4]) if asks else None)
    play(monkeypatch, world, 14, until=lambda: world.bot.match and world.bot.match.view, **SLOTS)
    stays = world.asks + bot.LANDED_S if asks else world.bot.match.started + bot.ASKS_S
    assert world.bot.match.view and not turned(world) and world.now - stays < 0.5, (world.now, stays, world.said)


@pytest.mark.parametrize("naughty", [False, True], ids=["nice", "naughty"])
def test_votes_in_a_match_that_began_unseen(monkeypatch, naughty):
    """A tester's account stood in front of that question with the units of its last match still in mind: the connection had been lost, the app hadn't
    seen the lobby, and Roblox's list of players lay over the counter. It took no notice of the question, so a click for a unit could be the vote."""
    world = Christmas(ring.STARTS[0], LOOKS[0], asks=21.5, begins=30, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14)
    play(monkeypatch, world, 0, naughty=naughty, **SLOTS)
    world.bot.waves.read = lambda img: (world.wave, None) if world.wave else None
    world.bot.observe(), world.bot._start(world.bot.frame)
    world.bot.match.wave, world.bot.match.units = 102, [bot.Unit(x, 0.5, "1") for x in (0.3, 0.4)]
    world.advance(world.OPENS)
    go_on(world, 14)
    assert world.votes == [0 if naughty else 1] and "votes for" in str(world.said) and all(0.3 != u.fx for u in world.bot.match.units), world.said
    go_on(world, 25)
    assert world.bot.match.view and world.units, world.said


def test_waits_for_friends_who_take_their_time(monkeypatch):
    """The question stays until everybody has an answer. No unit can go down before that, and no other click may change your vote."""
    world = Christmas(ring.STARTS[0], LOOKS[0], asks=18, begins=25, first=(ring.STARTS[4], LOOKS[4]), down=21, back=14, friends=True)
    play(monkeypatch, world, 18, **SLOTS)
    assert set(world.votes) == {1} and len(world.votes) <= 3 and not world.units and not world.bot.match.view, (world.votes, world.said)
    go_on(world, 12)
    assert world.bot.match.view and world.units, world.said


def test_still_knows_the_map_after_the_next_match_has_begun(monkeypatch):
    world = Christmas(*PLACES["inside"], money=2000, income=40, begins=8, down=21, back=14)
    play(monkeypatch, world, 40, **SLOTS)
    go_on(world, 20)
    assert world.bot.match.view and world.bot.match.map.name == "Christmas Endless"


@pytest.mark.parametrize("played, says", [("christmas endless", None), ("endless", "endless"), ("", "endless")])
def test_a_start_in_the_middle_does_not_say_yet_which_endless_it_is(monkeypatch, played, says):
    """Each has an elevator of its own. Until it has seen the map, it stays with the one that it was in the last time."""
    world = Christmas(*PLACES["inside"], money=2000, income=40, begins=0, down=21, back=14)
    play(monkeypatch, world, 0.5, played=played, **SLOTS)
    assert world.bot.match.wave and not world.bot.match.view and world.bot.plays_in() == says
    go_on(world, 40)
    assert world.bot.plays_in() == "christmas endless", world.said


@pytest.mark.parametrize("n", range(3))
def test_sells_its_units_there_at_the_wave_you_chose(monkeypatch, n):
    """Every tenth wave pays there, so it went on until the run was lost. But whoever chooses a wave wants the next run to begin then, and it said
    nothing about that in the settings: players took it for a mistake."""
    world = Christmas(ring.STARTS[n], LOOKS[n], money=2000, income=40, caps=(4, 2), begins=20, asks=8, down=21, back=14)
    play(monkeypatch, world, 45, endless_end=0, **SLOTS)
    assert world.bot.match.wave >= 1 and len(world.units) >= 5 and world.bot.plays_in() == "christmas endless", world.said
    world.bot.cfg["endless_end"] = 1
    go_on(world, 60, until=lambda: not world.units)
    assert world.units == [], (len(world.units), world.said[-5:])


@pytest.mark.parametrize("by, tilt", [(25, 0), (110, 0), (180, 4), (-110, -3)])
def test_turns_back_when_you_have_turned_the_camera_with_the_mouse(monkeypatch, by, tilt):
    """Else it buys no more levels in that run: its units aren't in the picture any more."""
    world = play(monkeypatch, Christmas(ring.STARTS[2], LOOKS[2], "dark", money=1050, income=60, caps=(4, 2)), 40, **SLOTS)
    before, yaw = sum(u["level"] for u in world.units), world.yaw
    you_turn(world, by, tilt)
    world.income = 200
    go_on(world, 60)
    assert sum(u["level"] for u in world.units) >= 20, (before, world.said)
    assert abs((world.yaw - yaw + 180) % 360 - 180) <= 5


@pytest.mark.parametrize("x, z, by", [(4, 3, 0), (-14, 10, 60), (22, 20, 150)])
def test_finds_itself_again_when_you_have_walked_on(monkeypatch, x, z, by):
    """It was lost for the rest of the run then, and bought no more levels."""
    world = play(monkeypatch, Christmas(ring.STARTS[2], LOOKS[2], "dark", money=1050, income=60, caps=(4, 2)), 40, **SLOTS)
    there, world.income = list(world.units), 200
    world.walk(x, z)
    you_turn(world, by)
    go_on(world, 60)
    assert len(there) >= 4 and max(world.off(world.bot.match.units)) < 20, (world.off(world.bot.match.units), world.said)
    assert min(u["level"] for u in there) >= 2, (there, world.said)


def test_knows_the_units_as_well_that_it_has_placed_while_it_was_lost(monkeypatch):
    """Something was in front of the map for a while, when you had walked on."""
    world = play(monkeypatch, Christmas(ring.STARTS[2], LOOKS[2], "dark", money=1050, income=60, caps=(5, 4)), 30, **SLOTS)
    look, began, many = ring.Ring.look, world.now, len(world.units)
    monkeypatch.setattr(ring.Ring, "look", lambda self, *how: None if self.was and world.now < began + 70 else look(self, *how))
    world.income = 200
    world.walk(-14, 10)
    you_turn(world, 60)
    go_on(world, 69)
    assert len(world.units) > many and not world.bot.match.view, (many, len(world.units), world.said)
    go_on(world, 40)
    you_turn(world, 90)
    go_on(world, 30)
    assert max(world.off(world.bot.match.units)) < 20 and min(u["level"] for u in world.units) >= 2, (world.off(world.bot.match.units), world.units, world.said)


def test_the_camera_stays_when_you_have_only_used_the_mouse(monkeypatch):
    world = play(monkeypatch, Christmas(ring.STARTS[2], LOOKS[2], "dark", money=1050, income=60, caps=(4, 2)), 40, **SLOTS)
    yaw = world.yaw
    for _ in range(6):
        you_turn(world)
        go_on(world, 4)
    assert world.yaw == yaw


@pytest.mark.parametrize("size", [(1280, 720), (1196, 900), (958, 1048), (858, 1000), (1080, 1857)], ids="{0[0]}x{0[1]}".format)
def test_the_hotbar_does_not_look_like_a_still_camera(monkeypatch, size):
    """In a window that is higher than wide it is further up. There the names of the units counted as a part of the map, that stayed where it was."""
    world, sights = play(monkeypatch, Christmas(ring.STARTS[2], LOOKS[2], "dark", down=21, back=14, size=size), 1), {}
    for angle in 0, 360, 20, 45, 110, 180:
        world.yaw = LOOKS[2] + angle
        world.bot.frame = world.frame()
        sights[angle] = world.bot._sight()
    assert [angle for angle, one in sights.items() if sights[0].stays(one)] == [0, 360]


@pytest.mark.parametrize("n", [2, 3, 5, 7])
def test_turns_no_more_than_it_has_to_in_a_window_that_is_higher_than_wide(monkeypatch, n):
    """As with two of them side by side. After a turn the hotbar was where it had been, so it thought that the camera was, too, and turned by the same
    again, up to five times. Its first unit came when the match was all but lost."""
    world = Christmas(ring.STARTS[n], LOOKS[n], "dark", money=2000, income=20, caps=(4, 3), begins=20, asks=0, down=21, back=14, size=(958, 1048))
    play(monkeypatch, world, 30, until=lambda: world.units, **SLOTS)
    assert world.units and len(turned(world)) <= 2 and world.now < 14, (turned(world), world.said)


class Late(Christmas):
    """The first time that it turns the camera, the key comes up late: on a busy computer that happens, and then the camera looks anywhere."""
    over = 0

    def on_key(self, k):
        was = self.yaw
        super().on_key(k)
        if self.yaw != was:
            self.yaw, self.over = (self.yaw + self.over * (1 if k == "RIGHT" else -1)) % 360, 0


@pytest.mark.parametrize("n, over", [(3, 130), (5, 90), (5, 130), (7, 90), (7, 130)])
def test_finds_out_where_the_camera_looks_when_it_has_turned_too_far(monkeypatch, n, over):
    """It took the direction that it should look into for the right one, or waited for ten seconds and then went on without the map. Either way its first
    units stood where nobody comes along. In a window like this, as with two of them side by side, it sees less of the path."""
    world = Late(ring.STARTS[n], LOOKS[n], money=2000, income=20, caps=(4, 3), begins=20, asks=0, down=21, back=14, size=(858, 995))
    world.over = over
    play(monkeypatch, world, 30, **SLOTS)
    put = [t for t, s in world.said if "placed a unit" in s]
    assert not world.over and len(put) >= 4 and put[0] <= 17, (put, world.said)
    assert min(ways_by(world, u) for u in world.units[:4]) >= 3, [ways_by(world, u) for u in world.units]


@pytest.mark.parametrize("n, other", [(4, 5), (0, 4), (3, 0)])
def test_knows_where_the_units_of_your_other_accounts_stand(monkeypatch, n, other):
    """Each account has a map of its own there, with the middle where that one stands. So two in one match didn't know of each other's units, and both
    wanted the same places."""
    more = dict(money=2000, income=20, caps=(4, 3), begins=20, asks=0, down=21, back=14)
    first = play(monkeypatch, Christmas(ring.STARTS[other], LOOKS[other], **more), 30, **SLOTS)
    first.bot.server, first.bot.screen = "one", "match"
    world = Christmas(ring.STARTS[n], LOOKS[n], **more)
    (x0, z0), (x1, z1) = first.one.tree[:2], world.one.tree[:2]
    world.units = [{**u, "x": u["x"] - x0 + x1, "z": u["z"] + z0 - z1, "slot": "their"} for u in first.units]
    theirs = [(u["x"], -u["z"]) for u in world.units]
    world.others, world.server = (first.bot,), "one"
    play(monkeypatch, world, 30, **SLOTS)
    known = [there for _, there, _ in world.bot._theirs()]
    assert len(known) == len(theirs) >= 4
    assert all(min(math.dist(a, b) for b in theirs) < 1.5 for a in known), (known, theirs)


@pytest.mark.parametrize("n", [3, 0], ids=["seen from the way out", "seen from the other side"])
def test_in_the_middle_units_stand_beside_the_tree(monkeypatch, n):
    """A tester chose Middle, and their units stood at the way out. That is where they reach most of the path, but nobody would call it the middle
    of this map. Inside the ring they reach as much of it. Once some stand there, more would hide them from a click."""
    inside = {}
    for wish in "middle", "":
        world = Christmas(ring.STARTS[n], LOOKS[n], money=3000, income=80, caps=(8, 4), begins=8, down=21, back=14)
        play(monkeypatch, world, 60, place=wish, **SLOTS)
        away = [math.dist((u["x"], -u["z"]), world.one.tree[:2]) for u in world.units]
        inside[wish] = [one < 25 for one in away]
    assert len(inside["middle"]) >= 8 and all(inside["middle"][:6]) and np.mean(inside["middle"]) > 0.6 and np.mean(inside[""]) < 0.4, inside


def test_places_in_the_middle_reach_as_much_of_every_way():
    """With as far as units in the game reach, which is 19 studs and more."""
    x, z, _ = ring.MAP.places()
    stand = {}
    for near in maps.MIDDLE, 0:
        units = []
        for _ in range(12):
            worth = ring.MAP.worth(units, 40, near)
            for a, b, _ in units:
                worth = np.where(np.hypot(x - a, z - b) < 3.4, 0, worth)
            units.append((float(x[worth.argmax()]), float(z[worth.argmax()]), 2))
        stand[near] = units
    assert all(math.hypot(a, b) < 25 for a, b, _ in stand[maps.MIDDLE]), stand
    for far, every, all_of_them in (23, 0.95, 1.05), (27, 1, 1.08):
        much = {near: np.array([sum((np.hypot(a - u, b - v) < far).sum() for u, v, _ in units) for a, b, *_ in ring.MAP._steps]) for near, units in stand.items()}
        assert much[maps.MIDDLE].min() >= every * much[0].min() and much[maps.MIDDLE].sum() >= all_of_them * much[0].sum(), (far, much)
