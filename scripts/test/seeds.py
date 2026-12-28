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

building, made = threading.Lock(), set()


def tool(name):
    """One of the C++ tests that need a ROM (The Broken Seal/tests/cpp), built when needed."""
    if not os.path.exists(os.path.join(build.TOOLS, "CMakeCache.txt")):
        raise full.Skip("the seed tests are built with the games, and this run was given a program")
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
    except full.Skip as e:
        return [e]


def run_bytes(seed, treasure=1, coins=1, weapons=1, armour=1, bargains=0, psynergy=0, djinn=0, version=7):
    """A run as a save holds it (shared_game/random_psynergy_format.h), Fair Play on."""
    b = [seed & 255, seed >> 8 & 255, seed >> 16 & 255, seed >> 24 & 1 | djinn << 2, ord("R"), version | (2 | 4 | 8) << 4,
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
    """The treasures of the room: [(flag, presses for the game's own way to open it: writes)], mimics apart."""
    field, room, out, mimics = g.u32(g.FIELD), g.room(), {}, {}
    if g.which == "tbs":                                    # a trigger that is examined, with an item or coins
        for i in range(200):
            kind, subject, flag, value = struct.unpack("<IhhI", g.read(g.u32(field + 0x10) + 12 * i, 12))
            if kind == 0xFFFFFFFF:
                break
            if kind & 15 == 3 and value >> 20 in (1, 2) and flag != -1 and flag & 0xFFF not in out:
                out[flag & 0xFFF] = [(field + 0x17A, struct.pack("<H", subject & 0xFF))] + \
                    ([(g.u32(field + g.HERO) + 6, struct.pack("<H", kind & 0xF000))] if kind & 0x400 else [])      # only from this side
        return out, mimics
    at, h = 0x000F2204, lambda a: struct.unpack_from("<h", rom, a)[0]
    while h(at):
        here, flag = h(at) & 0x3FFF, h(at + 2)
        here, at, row = here == room and not (out or mimics) and (flag == -1 or not g.flag(flag)), at + 4, 0
        while h(at) and not h(at) & 0x4000:
            if here:
                actor = g.u32(field + 0x14 + 4 * (64 + row))
                sprite = g.u32(actor + 0x50) if actor else 0
                buried = [(sprite + 5, (0x3F, 0))] if sprite >> 24 in (2, 3) else []      # as Scoop leaves it
                (mimics if h(at) & 0xFFFF == 0x81 else out)[h(at + 4) & 0xFFF] = \
                    [(field + 0x160, struct.pack("<H", 0x4000 | 64 + row))] + buried
            at, row = at + 8, row + 1
    return out, mimics


PARTS = 4                                                   # of the game's rooms, each opened with another seed
ROOMS = {"tbs": range(3, 201), "tla": range(3, 325)}
OPENS_NOT = {"tbs": {0x8AD, 0x8AE, 0x8BD, 0xF6A, 0xF93, 0xF94, 0xF9E}, "tla": {0xF3A}}      # their rooms show them only later in the story
MIMICS = {0xE70 + i: hp for i, hp in enumerate((0, 431, 536, 676, 707, 879, 907, 936, 1008))}       # The Lost Age's, and their HP


def treasure(view, mark, G, part):
    """Goes to a quarter of the game's rooms, opens every treasure there as the game itself does, and compares what comes with what
    the run says. The seed is the part's own. Then a file without a run must have the usual shops and prices again."""
    with open(game.ROM[G.which], "rb") as f:
        rom = f.read()
    run, wrong = run_bytes(1000003 * (part + 1), bargains=part % 2), []
    try:
        want, usual = plan(G.which, run), plan(G.which, run_bytes(1, 0, 0, 0, 0))
    except full.Skip as e:
        return [e]
    mine = [r for i, r in enumerate(ROOMS[G.which]) if i % PARTS == part]
    opened = set()
    with G(view) as g:
        modes.begin(g)
        g.keys("SE*4 .*60 B*4 .*60")
        g.poke([(modes.RUN, run)])
        g.run(10)
        wrong += shops(g, want)
        start, there = g.dir + "/start.st", g.dir + "/there.st"
        g.store(start)
        for room in mine:
            g.load(start)
            g.run(5)
            g.warp(room, 0)
            g.run(200)
            if g.room() != room or not g.hero():
                continue                                    # a room that sends one on; OPENS_NOT tells whether it held anything
            here, mimics = treasures(g, rom)
            here = {flag: writes for flag, writes in here.items() if flag in want["field"]}
            if not here and not mimics:
                continue
            for _ in range(40):                             # a scene may have begun
                if g.mode() == "free":
                    break
                g.tap("A", 30)
            empty(g)
            g.store(there)
            for flag, writes in here.items():
                g.load(there)
                g.run(2)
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
                opened.add(flag)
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
                if flag != 0xE70 and [most for _, most in g.foes()] != [MIMICS[flag]]:
                    wrong.append(f"seed {run.hex()}, room {room}: the Mimic {flag:X} is a fight with {g.foes()} (HP, most)")
            if g.complaints():
                return wrong + g.complaints()
        g.load(start)
        g.poke([(modes.RUN, bytes(8))])
        g.run(10)
        wrong += ["without a run, " + w for w in shops(g, usual)]
        seen[G.which][part] = opened
        if len(seen[G.which]) == PARTS and not wrong:
            left = set(want["field"]) - OPENS_NOT[G.which] - set().union(*seen[G.which].values())
            if left:
                wrong.append(f"nobody opened {sorted(f'{f:X}' for f in left)}")
        return wrong[:8] + g.complaints()


seen = {"tbs": {}, "tla": {}}


def cases(which):
    """[(name, scene, view)] for scenes.py."""
    G, name = {"tbs": (game.Game, "beta randomizer "), "tla": (game.LostAge, "lost age beta randomizer ")}[which]
    return [(name + "rules", lambda view, mark: rules(view, mark, G), "240x160")] + \
        [(f"{name}treasure {i + 1}", lambda view, mark, i=i: treasure(view, mark, G, i), "240x160") for i in range(PARTS)]
