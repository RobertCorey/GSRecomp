"""The randomizer over many seeds. `rules`: two C++ tests plan a few thousand runs without a game. The rest plays: every treasure of
the game is opened for some seed, and what comes must be what the run says."""
import os
import struct
import subprocess
import threading

import build
import full
import game
import modes
from trackers import SUMMONS, TABLET, agree, contents, lists, ticked

building, made = threading.Lock(), set()


class Unbuilt(Exception):
    """There are no C++ tests to ask."""


def tool(name):
    """One of the C++ tests that need a ROM (The Broken Seal/tests/cpp), built when needed."""
    if not os.path.exists(os.path.join(build.TOOLS, "CMakeCache.txt")):
        raise Unbuilt("the seed tests are built with the games, and this run was given a program")
    with building:                                          # once a run
        if name not in made:
            build.tools(name, name)
            made.add(name)
    return os.path.join(build.TOOLS, name + build.EXE)


def rules(view, mark, G):
    """Every rule in mode_seeds_test.cpp (treasure, shops, prices) and mode_plans_test.cpp (Psynergy and Djinn), over many seeds."""
    try:
        out = []
        for name, seeds in (("gsr_mode_seeds_test", 200), ("gsr_mode_plans_test", 60)):
            r = subprocess.run([tool(name), G.which, game.ROM[G.which], str(seeds)], capture_output=True, text=True, errors="replace")
            if r.returncode:
                out += [f"{name}: {l}" for l in (r.stdout + r.stderr).splitlines()[-6:]] or [f"{name} ended with {r.returncode}"]
        return out
    except Unbuilt as e:
        return [full.Skip(e)]


def run_bytes(seed, treasure=1, coins=1, weapons=1, armour=1, bargains=0, psynergy=0, djinn=0, version=7, by_class=0):
    """A run as a save holds it (shared_game/random_psynergy_format.h), Fair Play on."""
    b = [seed & 255, seed >> 8 & 255, seed >> 16 & 255, seed >> 24 & 1 | by_class << 1 | djinn << 2, ord("R"), version | (2 | 4 | 8) << 4,
         psynergy * 3 | treasure << 2 | bargains << 3 | coins << 4 | weapons << 6 | armour << 7]
    check = 0x5A
    for x in b:
        check ^= x
    return bytes([*b, check])


def plan(which, run):
    """What a run puts where: {flag: (kind, value)}, {scene: {usual item: item}}, and by number shops, artifacts and prices."""
    out = dict(field={}, gift={}, shop={}, artifact={}, price={})
    lines = subprocess.run([tool("gsr_mode_seeds_test"), which, game.ROM[which], "show", run.hex()], capture_output=True, text=True, check=True).stdout
    for kind, *v in map(str.split, lines.splitlines()):
        if kind == "field":
            out[kind][int(v[0])] = v[1], int(v[2])
        elif kind == "gift":
            out[kind].setdefault(int(v[0]), {})[int(v[1])] = int(v[2])
        else:
            out[kind][int(v[0])] = list(map(int, v[1:]))
    return out


ITEMS, SHOPS = {"tbs": 0x0807B6A8, "tla": 0x080B2364}, {"tbs": 0x080B41AC, "tla": 0x0810C3F4}     # 44 bytes each, 66 bytes each


def shops(g, want):
    """Do the running game's shops and prices say what the run says?"""
    wrong, items = [], g.read(ITEMS[g.which], 44 * len(want["price"]))
    for i, (price,) in want["price"].items():
        now, = struct.unpack_from("<H", items, 44 * i)
        if now != price:
            wrong.append(f"item {i} costs {now}, not {price}")
    for i, goods in want["shop"].items():
        words = struct.unpack("<33H", g.read(SHOPS[g.which] + 66 * i, 66))
        for name, now, then in (("sells", words[:16], goods), ("has the artifacts", words[16:32], want["artifact"][i])):
            if [w for w in now if w] != then:
                wrong.append(f"shop {i} {name} {[w for w in now if w]}, not {then}")
    return wrong[:6]


def bags(g):
    """{item: how many} in the party's bags."""
    out = {}
    for i in g.members():
        for w in struct.unpack("<15H", g.read(g.UNITS + 332 * i + 0xD8, 30)):
            if w:
                out[w & 0x1FF] = out.get(w & 0x1FF, 0) + (w >> 11) + 1
    return out


def empty(g):
    """Room for whatever is found, and no coins."""
    g.poke([(g.UNITS + 332 * i + 0xD8, bytes(30)) for i in g.members()] + [(g.COINS, bytes(4))])


def treasures(g, rom):
    """The treasures of the room: [(flag, presses for the game's own way to open it: writes)], mimics apart, and which of them really
    are there: rooms share their lists, and a few in the lists are nowhere."""
    field, room, out, mimics, there = g.u32(g.FIELD), g.room(), {}, {}, set()
    if g.which == "tbs":                                    # a trigger that is examined, with an item or coins
        cells = g.read(0x02010000, 0x10000)[2::4]           # what each cell of the map answers to
        for i in range(200):
            kind, subject, flag, value = struct.unpack("<IhhI", g.read(g.u32(field + 0x10) + 12 * i, 12))
            if kind == 0xFFFFFFFF:
                break
            if kind & 15 == 3 and value >> 20 in (1, 2) and flag != -1 and flag & 0xFFF not in out:
                out[flag & 0xFFF] = [(field + 0x17A, struct.pack("<H", subject & 0xFF))] + \
                    ([(g.u32(field + g.HERO) + 6, struct.pack("<H", kind & 0xF000))] if kind & 0x400 else [])      # only from this side
                if subject & 0xFF in cells:
                    there.add(flag & 0xFFF)
        return out, mimics, there
    at, h = 0x000F2204, lambda a: struct.unpack_from("<h", rom, a)[0]
    while h(at):
        here, flag = h(at) & 0x3FFF, h(at + 2)
        here, at, row = here == room and not (out or mimics) and (flag == -1 or not g.flag(flag)), at + 4, 0
        while h(at) and not h(at) & 0x4000:
            if here:
                actor = g.u32(field + 0x14 + 4 * (64 + row))
                sprite = g.u32(actor + 0x50) if actor else 0
                if actor:
                    there.add(h(at + 4) & 0xFFF)
                buried = [(sprite + 5, (0x3F, 0))] if sprite >> 24 in (2, 3) else []      # as Scoop leaves it
                (mimics if h(at) & 0xFFFF == 0x81 else out)[h(at + 4) & 0xFFF] = \
                    [(field + 0x160, struct.pack("<H", 0x4000 | 64 + row))] + buried
            at, row = at + 8, row + 1
    return out, mimics, there


PARTS = 4                                                   # of the game's rooms, each opened with another seed
ROOMS = {"tbs": range(3, 201), "tla": range(3, 325)}
ENTERS_NOT = {"tbs": {139}, "tla": {311}}                   # rooms that send one on at once; they hold nothing
# Treasures that are there only later in the story, or by another door: (room, entrance, story flags): which.
LATER = {"tbs": {(8, 1, (0x87A,)): {0x8AD, 0x8AE}, (8, 19, ()): {0xF9E}, (136, 1, (0x950,)): {0x8BD}, (61, 3, (0x895,)): {0xF6A},
                 (111, 1, ()): {0xF93}, (111, 5, ()): {0xF94}}, "tla": {}}
HOLDS = {"tbs": (58, 63, 47, 47), "tla": (76, 51, 60, 79)}          # how many treasures each part opens
# In a room that several places share, the door by which one is in the place of this treasure.
DOORS = {"tbs": {0xF28: 5, 0xF69: 4, **{f: 2 for f in range(0xF8C, 0xF92)}}, "tla": {0xF12: 7, 0xF92: 5}}
MIMICS = {0xE70 + i: hp for i, hp in enumerate((0, 431, 536, 676, 707, 879, 907, 936, 1008))}       # The Lost Age's, and their HP


def tell(g, flags):
    """Crafted: this has happened in the story."""
    for f in flags:
        g.poke([(g.FLAGS + (f >> 3), bytes([g.u8(g.FLAGS + (f >> 3)) | 1 << (f & 7)]))])


def settle(g):
    """A scene may begin on arrival: talks it through."""
    for _ in range(60):
        if g.mode() == "free":
            break
        g.tap("A", 30)


# In the game's lists, but in no room: a jar with 2 coins in Vale, four spots in Lemuria's ground, a chest in Magma Rock.
NOWHERE = {"tbs": {0xF44}, "tla": {0xFB6, 0xFB7, 0xFB8, 0xFBE, 0xFF3}}


def differs(g, want):
    """Does the Treasure Tracker list all the field's treasures, with these contents?"""
    says = contents(lists(g))
    return [f"the Treasure Tracker says {says.get(f)} for treasure {f:X}, which holds {want[f]}" for f in sorted(set(want) - NOWHERE[g.which])
            if says.get(f) != want[f]][:4] + [f"the Treasure Tracker lists {f:X}, which is nowhere" for f in NOWHERE[g.which] & set(says)]


def treasure(view, mark, G, part):
    """Goes to a quarter of the game's rooms, opens every treasure there as the game itself does, and compares what comes with what
    the run says. The Treasure Tracker must list each with what came, tick that one and no other, and name the place one is in. The seed
    is the part's own. Then a file without a run must have the usual shops, prices and list again."""
    with open(game.ROM[G.which], "rb") as f:
        rom = f.read()
    run, wrong = run_bytes(1000003 * (part + 1), bargains=part % 2), []
    try:
        want, usual = plan(G.which, run), plan(G.which, run_bytes(1, 0, 0, 0, 0))
    except Unbuilt as e:
        return [full.Skip(e)]
    mine = [r for i, r in enumerate(ROOMS[G.which]) if i % PARTS == part]
    visits = [(room, 0, (), None) for room in mine] + [(*k, v) for k, v in LATER[G.which].items() if k[0] in mine]
    opened, exists = set(), set()
    with G(view) as g:
        modes.begin(g)
        g.keys("SE*4 .*60 B*4 .*60")
        g.poke([(modes.RUN, run)])
        g.run(10)
        wrong += shops(g, want) + differs(g, want["field"])
        start, there = g.dir + "/start.st", g.dir + "/there.st"
        g.store(start)
        for room, entrance, story, late in visits:
            g.load(start)
            g.run(5)
            tell(g, story)
            g.warp(room, entrance)
            g.run(200)
            if g.room() != room or not g.hero():
                if room not in ENTERS_NOT[G.which]:
                    wrong.append(f"room {room} cannot be entered: the party is in room {g.room()}")
                continue
            tablets = {(t["flag"], t["sub"]) for t in lists(g)["treasures"]}
            here, mimics, real = treasures(g, rom)
            others = {} if late else {flag: writes for flag, writes in here.items() if flag not in want["field"] and flag in real}
            here = {flag: writes for flag, writes in here.items() if flag in (late or want["field"])}
            if late:
                mimics = {}
                if set(here) != late:
                    wrong.append(f"room {room} by entrance {entrance} has {sorted(here)}, not {sorted(late)}")
            if not here and not mimics and not others:
                continue
            settle(g)
            empty(g)
            g.store(there)
            for flag, writes in here.items():
                g.load(there)
                g.run(2)
                before = ticked(lists(g))
                g.poke(writes)
                g.run(30)
                for _ in range(40):
                    if g.battle() or g.mode() == "free" and g.flag(flag):
                        break
                    g.tap("A", 20)
                kind, value = want["field"][flag]
                got = bags(g), g.coins()
                if got != (({}, value) if kind == "coins" else ({value: 1}, 0)) or not g.flag(flag):
                    if not wrong:
                        g.shot(f"treasure-{G.which}-{part}")
                    wrong.append(f"seed {run.hex()}, room {room}, treasure {flag:X}: {kind} {value} by the run, but bags and coins hold {got}")
                if flag in DOORS[G.which]:
                    g.poke([(g.GO + 2, struct.pack("<H", DOORS[G.which][flag]))])
                    g.run(5)
                now = lists(g)
                places = {now["places"][t["place"]] for t in now["treasures"] if t["flag"] == flag}
                at = now["places"][now["here"]] if now["here"] >= 0 else None
                if {f for f, _ in ticked(now) ^ before} != ({flag} if places else set()) or flag in real and places != {at}:
                    wrong.append(f"room {room}, treasure {flag:X}: the Treasure Tracker changes {sorted(ticked(now) ^ before)}, has it under "
                                 f"{sorted(places)}, and says one is in {at}")
                opened.add(flag)
                exists |= real & {flag}
            for flag, writes in others.items():             # tablets, and what no run changes
                g.load(there)
                g.run(2)
                before = ticked(lists(g))
                g.poke(writes)
                g.run(30)
                for _ in range(40):
                    if g.battle() or g.mode() == "free" and g.flag(flag):
                        break
                    g.tap("A", 20)
                tick = ticked(lists(g)) ^ before
                if not g.flag(flag) or tick != ({(flag, TABLET)} if (flag, TABLET) in tablets else set()):
                    wrong.append(f"room {room}, {flag:X}: the Treasure Tracker changes {sorted(tick)}")
                if (flag, TABLET) in tablets and not g.u8(SUMMONS + (flag >> 3)) >> (flag & 7) & 1:
                    wrong.append(f"the tablet {flag:X} gives no summon of that number")
            for flag, writes in mimics.items():
                g.load(there)
                g.run(2)
                g.poke(writes)
                for _ in range(60):
                    if g.battle():
                        break
                    g.tap("A", 20)
                g.until(g.foes, 600, 30)
                g.run(60)
                # 0xE70 has the fight number 0, which no treasure number can overwrite: that it is a fight is enough.
                if flag != 0xE70 and [most for _, most in g.foes()] != [MIMICS[flag]]:
                    wrong.append(f"seed {run.hex()}, room {room}: the Mimic {flag:X} is a fight with {g.foes()} (HP, most)")
            if g.complaints():
                return wrong + g.complaints()
        g.load(start)
        g.poke([(modes.RUN, bytes(8))])
        g.run(10)
        wrong += ["without a run, " + w for w in shops(g, usual) + differs(g, usual["field"])]
        if len(opened) != HOLDS[G.which][part]:
            wrong.append(f"{len(opened)} treasures were opened here, not {HOLDS[G.which][part]}")
        if exists & NOWHERE[G.which]:
            wrong.append(f"these treasures exist after all: {sorted(f'{f:X}' for f in exists & NOWHERE[G.which])}")
        found[G.which][part] = exists
        seen[G.which][part] = opened
        if len(seen[G.which]) == PARTS and not wrong:
            left = set(want["field"]) - set().union(*seen[G.which].values())
            if left:
                wrong.append(f"nobody opened {sorted(f'{f:X}' for f in left)}")
            left = set().union(*seen[G.which].values()) - set().union(*found[G.which].values()) - NOWHERE[G.which] - {0xF5D}      # lies there as a person does
            if left:
                wrong.append(f"in no room, but in the Treasure Tracker's list: {sorted(f'{f:X}' for f in left)}")
        return wrong[:8] + g.complaints()


seen = {"tbs": {}, "tla": {}}
found = {"tbs": {}, "tla": {}}

# The Djinn that stand in a room, by the flag of their place: room and actor. The others: MET.
DJINN = {"tbs": {49: (36, 27), 50: (69, 18), 52: (23, 21), 53: (107, 14), 69: (55, 12), 70: (72, 22), 71: (83, 14), 73: (161, 26),
                 74: (170, 13), 88: (27, 12), 89: (52, 8), 91: (156, 12), 92: (135, 31), 93: (165, 15), 94: (178, 23), 108: (32, 9),
                 109: (46, 8), 110: (63, 11), 111: (90, 13), 113: (149, 13), 114: (175, 8)},
         "tla": {59: (146, 8), 60: (136, 15), 63: (235, 14), 65: (81, 17), 75: (20, 11), 80: (161, 10), 81: (201, 12), 82: (219, 10),
                 83: (240, 17), 84: (282, 17), 85: (137, 9), 95: (39, 16), 96: (55, 18), 97: (102, 21), 100: (209, 8), 102: (216, 11),
                 104: (228, 15), 105: (280, 11), 116: (69, 19), 118: (107, 18), 119: (155, 10), 121: (243, 18), 123: (250, 8),
                 124: (266, 19)}}
DJINN_PARTS = 2
ENEMIES = {"tbs": (0x08080EC8, 0xFA * 0x54), "tla": (0x080B9E7C, 0x17B * 0x4C)}      # one record each: level, HP, strength, skills, coins, experience
# The others are met on the world map, or only when something has happened. The game lists what every room answers to (12 bytes each:
# kind, subject, condition, what to do). To meet one of these, its own line is put first and made to answer to a talk with an actor.
# Place: (room, entrance, story flags, the line's kind and subject, who is talked to).
MET = {"tbs": {48: (2, 1, (), 2, 90, 8), 51: (2, 1, (), 2, 92, 8), 72: (2, 1, (), 2, 93, 10), 90: (2, 1, (), 2, 91, 9),      # the world map
               54: (120, 0, (), 7, 15, 15), 112: (94, 0, (), 7, 8, 8),                      # caught with Halt
               68: (54, 0, (), 0x8C15, 8, 8)},                                              # comes with Mia, once the statue is moved
       "tla": {56: (2, 1, (), 2, 92, 10), 61: (2, 1, (), 2, 96, 14), 76: (2, 1, (), 2, 93, 11), 79: (2, 1, (), 2, 94, 12),
               101: (2, 1, (), 2, 97, 15), 120: (2, 1, (), 2, 95, 13),
               57: (117, 0, (), 0, 33, 33), 58: (127, 0, (), 0xC400, 8, 8), 122: (260, 0, (), 0xC400, 21, 21), 125: (301, 0, (), 0x400, 23, 23),
               62: (236, 0, (), 6, 200, 16), 64: (271, 0, (), 6, 200, 20),                  # dug out with Scoop
               98: (45, 1, (0x8FF,), 0x1C014, 10, 10), 99: (170, 7, (0x927,), 0x1C314, 15, 15),     # for the mushroom, for the doll
               103: (236, 0, (0x9E7,), 0, 17, 17), 115: (27, 1, (), 0, 14, 14), 117: (63, 6, (0x91B, 0x91E), 2, 31, 12)}}
STEPS = {"tbs": 0x02000478, "tla": 0x02000498}              # the way walked since the last fight
PIERS = {"tbs": (), "tla": (55, 77, 78)}                    # given on arrival on the world map: Echo, and Piers's two
FLINT, STATUE, ECHO, BREATH = 48, 68, 55, 115


def owned(g):
    """The Djinn the heroes have, each as the flag of the place where the usual game has it."""
    return {0x30 + 20 * element + i for i in range(8) for element, held in enumerate(struct.unpack("<4I", g.read(g.UNITS + 332 * i + 0xF8, 16)))
            for i in range(20) if held >> i & 1}


def enemies(g):
    """The table of all enemies as the game reads it now, and as the ROM file has it."""
    at, size = ENEMIES[g.which]
    with open(game.ROM[g.which], "rb") as f:
        f.seek(at - 0x08000000)
        return g.read(at, size), f.read(size)


def fight(g, flag, fought):
    """Notes how strong the Djinni is; the first whose numbers were changed for the fight is kept in a savestate."""
    if flag in fought:
        return
    fought[flag] = [most for _, most in g.foes()]
    now, file = enemies(g)
    if now != file and "changed" not in fought:
        fought["changed"] = now
        g.store(g.dir + "/fight.st")


def djinni(g, start, flag, fought):
    """Goes to a Djinni and talks to it, wins if it wants a fight. Which Djinn that brought; None if the place is not free to enter."""
    room, actor = DJINN[g.which][flag]
    g.load(start)
    g.run(5)
    g.warp(room, 0)
    g.run(200)
    for _ in range(40):
        if g.mode() == "free":
            break
        g.tap("A", 30)
    if g.room() != room or g.mode() != "free":
        return None
    g.strengthen()
    before = owned(g)
    g.poke([(g.u32(g.FIELD) + {"tbs": 0x178, "tla": 0x160}[g.which], struct.pack("<H", actor))])
    for _ in range(400):
        g.tap("A", 20)
        if g.battle() and g.foes():
            fight(g, flag, fought)
        if g.mode() == "menu" or g.mode() == "free" and g.flag(flag):       # a menu: it did not answer
            break
    return owned(g) - before


def bare(g, flag):
    """The skipped opening has given the first Djinni (Flint, Echo) already: takes it back, so that it can be met."""
    g.poke([(g.UNITS + 332 * i + 0xF8, bytes(0x24)) for i in g.members()] + [(g.FLAGS + (flag >> 3), bytes([g.u8(g.FLAGS + (flag >> 3)) & ~(1 << (flag & 7))]))])


def arrive(g, start, *flags):
    """Djinn that are given on arrival on the world map in The Lost Age: Echo, and the two that Piers brings."""
    g.load(start)
    g.run(5)
    before = owned(g)
    g.warp(2, 2 if ECHO in flags else 70)
    g.run(300)
    for _ in range(400):
        if g.mode() != "busy" and all(map(g.flag, flags)):
            break
        g.tap("A", 20)
    return owned(g) - before


def meet(g, start, flag, fought):
    """The same for one of MET."""
    room, entrance, story, kind, subject, who = MET[g.which][flag]
    g.load(start)
    g.run(5)
    tell(g, story)
    g.warp(room, entrance)
    g.run(300)
    settle(g)
    if g.room() != room or g.mode() != "free":
        return None
    g.strengthen()
    before, field = owned(g), g.u32(g.FIELD)
    lines = g.u32(field + 0x10)
    for i in range(250):
        k, s, _, does = struct.unpack("<IhhI", g.read(lines + 12 * i, 12))
        if k == 0xFFFFFFFF:
            return None
        if (k, s) == (kind, subject):
            break
    else:
        return None
    actor = g.u32(field + 0x14 + 4 * who)
    if g.which == "tbs" and flag == STATUE:
        g.poke([(actor + 8, struct.pack("<I", 48 * 16 + 8 << 16))])
    if g.which == "tla" and flag == BREATH:
        g.poke([(actor + 0x62, b"\x04")])                   # it runs in circles, and is caught at this point
    for _ in range(900):
        if g.battle():
            g.strengthen()
            if g.foes():
                fight(g, flag, fought)
        if g.mode() == "free":
            if g.flag(flag):
                break
            if room == 2 and flag != FLINT:                 # on the world map it comes only after some walking, and then by chance
                g.poke([(STEPS[g.which], struct.pack("<I", 0xFFFFFF))])
            field = g.u32(g.FIELD)                          # after a fight the room has its own lines again
            g.poke([(g.u32(field + 0x10), struct.pack("<IhhI", 0, who, -1, does)), (field + ASK[g.which]["talk"], struct.pack("<H", who))])
            g.run(30)
        else:
            g.tap("A", 20)
        if g.mode() == "menu":
            g.tap("B", 30)
    return owned(g) - before


def djinn(view, mark, G, part):
    """In a run with Djinn ticked, every Djinni gives one Djinni, never the same twice, and its place is empty then; without a run it gives
    its own. One that is fought has the same HP in both, what was changed in the ROM for it is put back, and a savestate from the middle of
    the fight brings the change to a program just started. The Djinn Tracker shows each as it comes. The last part meets those of MET, Echo, and
    Piers with his two."""
    wrong, given, foes, last = [], {}, [], part == DJINN_PARTS
    with G(view) as g:
        modes.begin(g)
        g.keys("SE*4 .*60 B*4 .*60")
        start = g.dir + "/start.st"
        places = sorted(MET[g.which]) if last else sorted(DJINN[g.which])[part::DJINN_PARTS]
        for run, those in ((bytes(8), places), (run_bytes(4242 + part, djinn=1), places)):
            g.load(start) if given else None
            g.poke([(modes.RUN, run)])
            bare(g, FLINT if g.which == "tbs" else ECHO)    # else the place that gives Flint or Echo gives what their own place does
            g.run(10)
            g.store(start)
            given = {}
            foes.append({})
            for flag in those:
                got = (meet if last else djinni)(g, start, flag, foes[-1])
                g.run(5)
                if len(set(enemies(g))) > 1:
                    wrong.append(f"after the Djinni of place {flag} the enemies in the ROM are not as they were")
                if not got or len(got) != 1 or not g.flag(flag):
                    wrong.append(f"the Djinni of place {flag} gives {got}, its place is {'empty' if g.flag(flag) else 'not empty'}, the game is in {g.mode()}")
                else:
                    given[flag], = got
                    wrong += [f"after the Djinni of place {flag} " + w for w in agree(g, run)]
                    row, = [d for d in lists(g)["djinn"] if d["flag"] == flag]
                    if row["shows"] != given[flag]:
                        wrong.append(f"the Djinn Tracker shows {row['shows']} at place {flag}, which gave {given[flag]}")
            for flags in ((ECHO,), (77, 78)) if last and g.which == "tla" else ():
                got = sorted(arrive(g, start, *flags))
                if len(got) != len(flags) or not all(map(g.flag, flags)):
                    wrong.append(f"on arrival, for the places {flags}, come {got}")
                else:
                    given.update(zip(flags, got))
            if not any(run) and any(k != v for k, v in given.items()):
                wrong.append(f"without a run they give {given}")
        if len(set(given.values())) != len(given) or all(k == v for k, v in given.items()):
            wrong.append(f"in the run they give {given}")
        # A Djinni that is fought is as strong as the place's own.
        changed = foes[1].pop("changed", None)
        if "changed" in foes[0] or not foes[0] or not changed:
            wrong.append(f"fights of the usual game: {foes[0]}; numbers changed for a fight in the run: {bool(changed)}")
        wrong += [f"the Djinni of place {f} has {foes[1].get(f)} HP in the run, {hp} without" for f, hp in foes[0].items() if foes[1].get(f) != hp]
        if changed:
            with G(view) as again:
                again.load(g.dir + "/fight.st")
                again.run(60)                               # the game's next wait for a frame sees to it, within half a second
                if enemies(again)[0] != changed:
                    wrong.append("a savestate from the middle of a fight, loaded in a new program, has other enemies")
        wrong += g.complaints()
    return wrong[:8]


# Items that people hand over or that lie in a scene, which a new game already answers: room, talk or look, actor or spot, usual item.
# The Broken Seal's first and The Lost Age's last two may change with the seed; the others belong to the story and must not.
GIFTS = {"tbs": [(7, "talk", 20, 180), (24, "talk", 18, 231), (64, "look", 30, 230), (161, "talk", 8, 234)],
         "tla": [(22, "look", 16, 198), (232, "look", 31, 460), (182, "talk", 31, 415), (240, "talk", 22, 400)]}
TICKS = {"tbs": {7: 0x81B, 64: 0xF13}, "tla": {22: 0x84A}}     # their flags in the Treasure Tracker, which leaves out the story's
SCENES = {"tbs": 0x9F1A8, "tla": 0xF17A8}                   # each room's scene, 8 bytes a room
ASK = {"tbs": {"talk": 0x178, "look": 0x17A}, "tla": {"talk": 0x160, "look": 0x162}}


def gifts(view, mark, G):
    """Takes what people give, without a run and with three seeds: the usual item, then what the run says; the Treasure Tracker too."""
    with open(game.ROM[G.which], "rb") as f:
        rom = f.read()
    wrong, changed = [], 0
    try:
        runs = [(bytes(8), {})] + [(run, plan(G.which, run)["gift"]) for run in map(run_bytes, (777, 31337, 20000001))]
    except Unbuilt as e:
        return [full.Skip(e)]
    with G(view) as g:
        modes.begin(g)
        g.keys("SE*4 .*60 B*4 .*60")
        g.store(g.dir + "/start.st")
        for run, want in runs:
            for room, way, who, usual in GIFTS[G.which]:
                g.load(g.dir + "/start.st")
                g.poke([(modes.RUN, run)])
                g.run(10)
                g.warp(room, 0)
                g.run(240)
                for _ in range(30):
                    if g.mode() == "free":
                        break
                    g.tap("A", 30)
                empty(g)
                g.poke([(g.u32(g.FIELD) + ASK[G.which][way], struct.pack("<H", who))])
                g.run(20)
                for _ in range(45):
                    if bags(g):
                        break
                    g.tap("A", 16)
                item = want.get(struct.unpack_from("<H", rom, SCENES[G.which] + 8 * room)[0], {}).get(usual, usual)
                changed += item != usual
                for _ in range(150):                        # the flag may come only as the scene ends
                    if g.mode() == "free":
                        break
                    g.tap("A", 30)
                got, now = {}, lists(g)
                for t in now["treasures"]:
                    if t["line"].startswith("x "):
                        got[t["flag"]] = t["reward"]
                if got != ({TICKS[G.which][room]: item} if room in TICKS[G.which] else {}):
                    wrong.append(f"run {run.hex()}, room {room}: after the gift of {item} the Treasure Tracker has {got} (flag: item)")
                if bags(g) != {item: 1}:
                    wrong.append(f"run {run.hex()}, room {room}: item {item} was to come, the bags hold {bags(g)}")
        if not changed:
            wrong.append("no seed changed any of these items")
        return wrong[:8] + g.complaints()


def kept(view, mark, G):
    """The same seed and presses give the same game, to the last byte. The run is still there, with its Psynergy, shops and prices, after
    a save and Continue, and when a savestate is loaded in a program that was just started; and it is gone when a file without one is."""
    run, wrong, ends = run_bytes(777, bargains=1, psynergy=1, djinn=1), [], []
    try:
        want, usual = plan(G.which, run), plan(G.which, run_bytes(1, 0, 0, 0, 0))
    except Unbuilt as e:
        return [full.Skip(e)]

    def psynergy(g):
        return [g.read(g.UNITS + 332 * i + 0x58, 0x80) for i in g.members()]
    for _ in range(2):
        g = G(view)
        modes.begin(g)
        g.keys("SE*4 .*60 B*4 .*60")
        if len(ends) == 0:
            plain, before = g.dir + "/plain.st", psynergy(g)
            g.store(plain)
        g.poke([(modes.RUN, run)] + [(g.UNITS + 332 * i + 0x124, struct.pack("<I", 80000)) for i in g.members()])   # many levels in the next fight
        g.run(60)
        modes.meet(g)
        modes.fought(g, wrong, f"kept-{G.which}")
        g.run(60)
        ends.append({k: v for k, v in g.state().items() if k != "picture"})
        if len(ends) == 1:
            first = g
    if ends[0] != ends[1]:
        wrong.append(f"the same seed and presses end differently in {[k for k in ends[0] if ends[0][k] != ends[1][k]]}")
    levels, spells = [u["lv"] for u in g.party()], psynergy(g)
    if spells == before or max(levels) < 5:
        wrong.append(f"the heroes learned nothing new at levels {levels}")
    state = first.dir + "/kept.st"
    g.store(state)

    def look(g, when):
        if g.read(modes.RUN, 8) != run or psynergy(g) != spells:
            wrong.append(f"{when} the run or the Psynergy is another")
        wrong.extend(f"{when} {w}" for w in shops(g, want))
    look(g, "after the fight")
    with modes.save_and_continue(g, view) as g:
        look(g, "after Continue")
        g.load(plain)
        g.run(10)
        if any(g.read(modes.RUN, 8)) or psynergy(g) != before:
            wrong.append("a savestate from before the run does not bring its own Psynergy")
        wrong.extend("a savestate from before the run: " + w for w in shops(g, usual))
        g.load(state)
        g.run(10)
        look(g, "back in the run")
        wrong += g.complaints()
    with G(view) as g:
        g.load(state)
        g.run(10)
        look(g, "in a program just started")
        wrong += g.complaints()
    first.close()
    return wrong[:8]


def cases(which):
    """[(name, scene, view)] for scenes.py."""
    G, name = {"tbs": (game.Game, "beta randomizer "), "tla": (game.LostAge, "lost age beta randomizer ")}[which]
    return [(name + "rules", lambda view, mark: rules(view, mark, G), "240x160"), (name + "kept", lambda view, mark: kept(view, mark, G), "240x160"),
            (name + "gifts", lambda view, mark: gifts(view, mark, G), "240x160")] + \
        [(f"{name}treasure {i + 1}", lambda view, mark, i=i: treasure(view, mark, G, i), "240x160") for i in range(PARTS)] + \
        [(f"{name}djinn {i + 1}", lambda view, mark, i=i: djinn(view, mark, G, i), "240x160") for i in range(DJINN_PARTS + 1)]
