"""What the comparison plays. Every job is a name and a list of what to call; the presses are drawn from the job's name, so the
same job is the same play every time.

  rooms     enters a room by number and walks, talks, opens menus and doors for a while
  people    walks up to everybody in a room and answers whatever they say: shops, inns, healers, talks
  events    enters a room by another door with many story flags set, no real game's mixture, so that its scenes play
  menus     opens the menu with a whole party that has many levels, items, Psynergy and Djinn, and uses what it finds
  battles   fights a group of enemies with such a party
  saves     saves a whole party three times in the menu of each, and continues each from either's file
  ship      The Lost Age's ship from one of the world map's places: sails, flies, lands, and meets monsters at sea
  sound     listens to both in a room or, from 1000 on, in a fight with that group of enemies
  story     The Broken Seal's recorded playthrough (--checkpoints), a stretch from each checkpoint
  recorded  a playthrough of The Lost Age from New Game on, in parts: first the sound for a few seconds, then every frame
  transfer  a finished save goes from the original Broken Seal to the original Lost Age over a cable, and into the recompiled one by
            Seamless Mode (transfer.py)"""
import array
import cmath
import math
import operator
import os
import random
import struct

import game

from . import transfer
from .emulator import Original, OriginalLostAge
from .lockstep import KEPT, ORIGINAL_WAY, Pair

ROOMS = {"tbs": range(3, 201), "tla": range(3, 325)}
OWN = {"tla": {312}, "tbs": {190}}                         # the battle arenas: the link cable, and the recompiled game's own questions
GROUPS = {"tbs": range(1, 378), "tla": range(1, 660)}      # of enemies
FRAMES = {"rooms": 2000, "people": 400, "events": 2400, "menus": 2500, "battles": 1500, "saves": 0, "sound": 300, "ship": 2500, "story": 2000, "recorded": 0, "djinn": 4000}
# A few of each, for a run of a few minutes: towns with shops, a cave, a ship, small and large groups, a boss.
SHORT = {"tbs": [("rooms", 5), ("rooms", 32), ("people", 6), ("menus", 6), ("battles", 40), ("battles", 189), ("saves", 6), ("sound", 2), ("sound", 81), ("sound", 1040)],
         "tla": [("rooms", 14), ("rooms", 102), ("people", 46), ("menus", 44), ("battles", 69), ("battles", 400), ("saves", 44), ("ship", 9), ("transfer", 2), ("sound", 2), ("sound", 1069)]}


def stretch(rng, choices, frames):
    """Draws from [(share, function giving one frame's keys each)] until there are enough."""
    out = []
    while len(out) < frames:
        r = rng.random()
        for share, make in choices:
            r -= share
            if r < 0:
                break
        out += make()
    return out[:frames]


def tap(rng, keys, low, high):
    return lambda: [rng.choice(keys)] * 4 + [""] * rng.randint(low, high)


def exploring(rng, frames):
    return stretch(rng, [(.55, lambda: [rng.choice(["L", "R", "U", "D", "U+B", "L+B", "R+B", "D+B"])] * rng.randint(8, 70)),
                         (.25, tap(rng, ["A"], 4, 40)), (.08, tap(rng, ["B"], 4, 20)), (.05, tap(rng, ["SE", "ST"], 20, 60)),
                         (.02, tap(rng, ["LB", "RB"], 20, 20)), (.05, lambda: [""] * rng.randint(20, 120))], frames)


def talking(rng, frames):
    return stretch(rng, [(.62, tap(rng, ["A"], 6, 30)), (.10, tap(rng, ["B"], 6, 30)), (.28, tap(rng, list("DDULR"), 6, 30))], frames)


def fighting(rng, frames):
    return stretch(rng, [(1, tap(rng, ["A"] * 9 + list("BUDLRLRDU"), 4, 24))], frames)


def rooms(pair, room, rng, frames):
    pair.new_game(skip_opening=True)
    pair.g.warp(room, 1)
    pair.g.run(150)
    if pair.together():
        pair.play(exploring(rng, frames))


def people(pair, room, rng, frames):
    g = pair.g
    pair.new_game(skip_opening=True)
    g.poke([(g.COINS, struct.pack("<I", 30000))])
    g.warp(room, 1)
    g.run(150)
    if g.battle() or not g.hero():
        return
    field = g.u32(g.FIELD)
    hero, start = g.u32(field + g.HERO), g.dir + "/start.st"
    g.store(start)
    for actor in struct.unpack("<60I", g.read(field + 0x34, 240)):
        if not 0x02000000 <= actor < 0x0203FF00:
            continue
        x, z, y = struct.unpack("<iii", g.read(actor + 8, 12))
        if not (8 < x >> 16 < 1500 and y >> 16 > 8):
            continue
        for away in (16, 32):                               # in front of them, or on the other side of a counter
            g.load(start)
            g.poke([(hero + 8, struct.pack("<iii", x, z, y + (away << 16))), (hero + 6, b"\0\xc0")])
            if not pair.together():
                continue
            pair.level = False
            pair.play(["U"] * 3 + [""] * 3 + ["A"] * 4 + [""] * 50)
            if g.mode() in ("busy", "menu"):
                pair.play(talking(rng, frames))
                break


def events(pair, room, rng, frames):
    g = pair.g
    pair.new_game(skip_opening=True)
    share = rng.choice([.15, .5, .85])
    flags = bytes(sum((rng.random() < share) << bit for bit in range(8)) for _ in range(0x180))
    g.poke([(g.FLAGS + 0x80, flags)])                       # from 0x400 on; below are who has joined, Djinn and how the game runs
    g.warp(room, rng.randrange(1, 9))
    if not pair.together():
        return
    pair.play(talking(rng, frames // 3) + exploring(rng, frames - frames // 3))


def party(g, rng):
    """What to write for a whole party of many levels, each with random items, Psynergy and Djinn."""
    tbs, put, out = g.which == "tbs", struct.pack, []
    many = 4 if tbs else 8
    order = list(range(many))
    rng.shuffle(order)
    djinn = [(e, b) for e in range(4) for b in range(7 if tbs else 18)]
    rng.shuffle(djinn)                                      # each has one owner, and nobody more than the game allows
    for i in range(many):
        at = g.UNITS + 332 * i
        out.append((at + 15, bytes([rng.choice([5, 20, 40, 60])])))
        out += [(at + o, put("<h", rng.choice([400, 1500, 1900]))) for o in (0x10, 0x34, 0x38)]            # HP
        out += [(at + o, put("<h", 900)) for o in (0x12, 0x36, 0x3A)]                                      # PP
        out += [(at + o, put("<H", rng.choice([40, 200, 500]))) for o in (0x18, 0x1A, 0x1C, 0x3C, 0x3E, 0x40)]
        out.append((at + 0x58, b"".join(put("<I", rng.randrange(3, 390 if tbs else 700)) for _ in range(32))))     # Psynergy
        items = [rng.randrange(1, 60 if tbs else 100) | 0x200] + [rng.randrange(1, 268 if tbs else 460) for _ in range(14)]
        out.append((at + 0xD8, put("<15H", *items)))
        own = [sum(1 << b for e, b in djinn[i::many] if e == element) for element in range(4)]
        out += [(at + 0xF8, put("<8I", *own, *own)), (at + 0x118, bytes([bin(d).count("1") for d in own] * 2))]
    return [(g.FLAGS, bytes([(1 << many) - 1])), (g.PARTY, bytes(order))], out


def menus(pair, room, rng, frames):
    """Items, equipment, Djinn, Psynergy and trades of a whole party, by the field menu; what is chosen is also used."""
    g = pair.g
    pair.new_game(skip_opening=True)
    joined, members = party(g, rng)
    g.poke(joined + members)
    g.run(5)
    g.warp(room, 1)
    g.run(150)
    if not pair.together():
        return
    keys = ["SE"] * 4 + [""] * 60
    while len(keys) < frames:
        keys += stretch(rng, [(.50, tap(rng, ["A"], 6, 30)), (.36, tap(rng, list("DDUULRLR"), 4, 16)), (.08, tap(rng, ["LB", "RB"], 8, 20)),
                              (.06, tap(rng, ["B"], 6, 30))], rng.randint(200, 500)) + (["B"] * 4 + [""] * 20) * 4 + ["SE"] * 4 + [""] * 60
    pair.play(keys[:frames])


def battles(pair, group, rng, frames):
    g = pair.g
    pair.new_game(skip_opening=True)
    joined, members = party(g, rng)
    g.poke(joined + members)
    g.run(5)
    g.warp(game.BATTLE, group)
    if not g.until(g.battle, 400):
        return
    g.run(rng.choice([200, 300, 400]))
    g.poke(members)                                         # the battle's start has worked the numbers out anew
    g.run(5)
    if not pair.together():
        return
    keys = fighting(rng, frames)
    if pair.broken:                                         # --broken: one HP less in the original, half way: an enemy's, or a hero's when the fight is over
        pair.play(keys[:frames // 2])
        hp = (g.u32(g.FOES) if g.battle() else g.UNITS) + 0x38
        pair.o.poke([(hp, struct.pack("<h", pair.o.u32(hp) % 65536 - 1))])
        pair.level, keys = False, keys[frames // 2:]
    pair.play(keys)


ABOARD = 0x020004B6                                        # The Lost Age: who is steered is the ship
PLAY_TIME = 0x02000244                                     # the list of files takes them a different time


def ship(pair, place, rng, frames):
    """The game's own scene code puts the ship where the party would come out, which can be on land: it takes off with B held."""
    g = pair.g
    pair.new_game(skip_opening=True)
    joined, members = party(g, rng)
    hover = [(g.UNITS + 332 * i + 0x58, struct.pack("<I", 153)) for i in range(8)]
    ready = joined + members + hover + [(g.FLAGS + 0x11B, bytes([g.u8(g.FLAGS + 0x11B) | 0xC0])), (ABOARD, b"\1\0")]
    g.poke(ready)                                           # flags 0x8DE and 0x8DF: there is a ship, and it has wings
    g.warp(2, place)
    g.run(200)
    if not pair.together():
        return
    ways = ["L", "R", "U", "D", "U+L", "U+R", "D+L", "D+R"]
    pair.play([""] * 60 + ["B"] * 60 + stretch(rng, [(.45, lambda: ["B+" + rng.choice(ways)] * rng.randint(30, 200)),
                                                     (.20, lambda: ["A+B+" + rng.choice(ways)] * rng.randint(30, 160)),
                                                     (.25, lambda: [rng.choice(ways)] * rng.randint(20, 160)),
                                                     (.07, tap(rng, ["A"], 10, 40)), (.03, tap(rng, ["B"], 10, 40))], frames))


CLOCK = slice(PLAY_TIME - 0x02000000, PLAY_TIME - 0x02000000 + 4)     # in a part


def save_parts(path, size):
    """{number: what it holds} of the newest copy of each part of a save file. The Broken Seal keeps a file in two parts of one
    sector, The Lost Age in one of three."""
    out = {}
    with open(path, "rb") as f:
        b = f.read()
    for at in range(0, len(b), 4096):
        count = struct.unpack_from("<H", b, at + 10)[0] if b[at:at + 7] == b"CAMELOT" else 0
        if count > out.get(b[at + 7], (0,))[0] and b[at + 7] < 16:
            out[b[at + 7]] = count, b[at + 16:at + size]
    return {part: held for part, (_, held) in out.items()}


def saves(pair, room, rng, frames):
    """The save files must hold the same, and each game must continue from the other's. The first is made at the same moment in
    both and must be the same to the last byte, where the people stand included. The recompiled game's longer list of files makes
    the next ones a few frames later."""
    g, o, tbs = pair.g, pair.o, pair.which == "tbs"
    pair.new_game(skip_opening=True)
    joined, members = party(g, rng)
    g.poke(joined + members)
    g.run(5)
    g.warp(room, 1)
    g.run(150)
    if not pair.together():
        return
    at, used = 0, {}                                        # file: the coins in it
    for file in sorted(rng.choices(range(3), k=3)):         # downwards only: the recompiled game's list has six more below
        coins = struct.pack("<I", rng.randrange(1, 999999))
        for x in (g, o):
            x.poke([(g.COINS, coins if x is g or not pair.broken else b"\1\0\0\0")])
            # Save your quest and the file; The Broken Seal always asks for a Yes, The Lost Age only when it is in use.
            for k, wait in [("ST", 70), ("A", 70)] + [("D", 20)] * (file - at) + [("A", 70)] + \
                    [("L", 40), ("A", 1)] * (tbs or file in used) + [("", 400)] + [("B", 60)] * 3:
                x.tap(k, wait, 6)
        at = file
        used[file] = coins
        pair.frames += 1000
    files = []
    for x in (g, o):
        x.close()
        try:
            with open(x.save_path, "rb") as f:
                files.append(b"CAMELOT" in f.read())
        except FileNotFoundError:
            files.append(False)
    if not any(files):                                      # a scene that gives no menu
        pair.frames = 0
        return
    if not all(files):
        raise RuntimeError("only one of them has saved")
    here, there = (save_parts(x.save_path, 4096 if tbs else 3 * 4096) for x in (g, o))
    first = min(there)
    if here.get(first, b"")[CLOCK] == there[first][CLOCK]:  # else it was written over by a later one, or a slow frame came before
        for part in (first, first + 3) if tbs else (first,):
            a, b = here[part], there[part]
            d = [(i, i, *struct.unpack_from("<I", a, i), *struct.unpack_from("<I", b, i)) for i in range(0, len(b), 4) if a[i:i + 4] != b[i:i + 4]]
            if d:
                pair.found.append((pair.frames, f"{room}, part {part} of the first save", d))
    # The yardstick is the original with its own file. What a place counts by itself goes on while a game continues: the words that
    # move in the original. What moves in the recompiled game alone is a difference.
    size, read = KEPT[1] - KEPT[0], {}
    for program in (Original if tbs else OriginalLostAge, type(g)):
        for x in (o, g):
            with program(save=x.save_path) as again:
                if not again.resume():
                    raise RuntimeError(f"{program.__name__} does not continue from the file of {type(x).__name__}")
                have = again.read(KEPT[0], size)
                again.run(10)
                later = again.read(KEPT[0], size)
            read[program, x] = have, {i for i in range(0, size, 4) if have[i:i + 4] != later[i:i + 4]} | {PLAY_TIME - KEPT[0]}
    want = next(iter(read.values()))[0]
    counts = set().union(*(moving for (program, _), (_, moving) in read.items() if program is not type(g)))
    coins = want[g.COINS - KEPT[0]:g.COINS - KEPT[0] + 4]
    if coins not in used.values() and not pair.broken:
        raise RuntimeError("the original's file has none of the coins that were saved")
    for (program, x), (have, _) in read.items():
        d = [(KEPT[0] + i, KEPT[0] + i, *struct.unpack("<I", have[i:i + 4]), *struct.unpack("<I", want[i:i + 4]))
             for i in range(0, size, 4) if have[i:i + 4] != want[i:i + 4] and i not in counts]
        if d:
            pair.found.append((pair.frames, f"{room}, {program.__name__} from the file of {type(x).__name__}", d))


def alike(a, b, most=48):
    """How alike two stretches of sound are, 1 for the same, wherever within `most` samples the second one lies; and how
    many times as loud the first is."""
    best, n = -1.0, len(a) - 2 * most
    x = a[most:most + n]
    mx = sum(x) / n
    vx = sum(v * v for v in x) / n - mx * mx
    for lag in range(2 * most + 1):
        y = b[lag:lag + n]
        my = sum(y) / n
        vy = sum(v * v for v in y) / n - my * my
        if vx < 100 and vy < 100:                           # silence in both
            return 1.0, 1.0
        best = max(best, (sum(map(operator.mul, x, y)) / n - mx * my) / max(1.0, vx * vy) ** .5)
    return best, (vx / max(1.0, vy)) ** .5


def pitches(v):
    """How much of the sound lies in each third of an octave, from 32 Hz on, whatever its loudness and its waves' beginnings."""
    def spectrum(x):
        if len(x) == 1:
            return x
        a, b = spectrum(x[::2]), spectrum(x[1::2])
        b = [cmath.exp(-2j * math.pi * k / len(x)) * z for k, z in enumerate(b)]
        return [p + q for p, q in zip(a, b)] + [p - q for p, q in zip(a, b)]
    n, middle, bands = len(v), sum(v) / len(v), [0] * 30
    for k, z in enumerate(spectrum([(x - middle) * (.5 - .5 * math.cos(2 * math.pi * i / n)) for i, x in enumerate(v)])[4:n // 2], 4):
        bands[int(3 * math.log2(k / 4))] += abs(z) ** 2
    return [(x / max(1, sum(bands))) ** .5 for x in bands]


def same_pitches(a, b):
    """1 for the same share in every band. Measured: .93 and more for the same moment, .54 to .93 for another one of the same music."""
    return sum(map(operator.mul, pitches(a), pitches(b)))


def sound(pair, what, rng, frames):
    """What the player hears: as many samples as the original gives, and the same sound. Both go there by themselves: a note
    that sounds already is not among what the original takes over from the recompiled game."""
    g, o = pair.g, pair.o
    pair.new_game(skip_opening=True)
    fight = what >= 1000
    if fight:
        joined, members = party(g, rng)
        g.poke(joined + members)
        g.run(5)
    if not pair.together():
        return
    for x in (g, o):
        x.warp(*((game.BATTLE, what - 1000) if fight else (what, 1)))
        if fight and not x.until(x.battle, 400):
            return
        x.run(300)
    if pair.together():
        listen(pair, what, [""] * 60 + (fighting(rng, frames) if fight else [""] * frames))


def listen(pair, what, keys):
    """Compares the sound while these keys are played, from 60 frames on: the emulator needs a moment to have every channel going."""
    g, o = pair.g, pair.o
    heard = array.array("h"), array.array("h")
    for i, k in enumerate(keys):
        both = g.listen(1, k), o.listen(1, k)
        pair.frames += 1
        if pair.differences(pair.ram(g), pair.ram(o)):      # a frame longer in one: the rest cannot be compared
            break
        if i >= 60:
            for h, new in zip(heard, both):
                h.frombytes(new)
    a, b = (h[::2] for h in heard)                          # the left side
    if len(a) < 30000:
        pair.frames = 0
        return
    if abs(len(a) - len(b)) > 8:
        pair.found.append((pair.frames, f"{what}, samples of sound", [(1, 1, len(a), len(b))]))
    if pair.broken:                                         # --broken: each of these must be noticed
        missed = [name for name, change in FAULTS.items() if not unlike(change(a), b)]
        if missed:
            raise RuntimeError("did not notice a sound that is " + ", ".join(missed))
        a = FAULTS["louder"](a)
    for at, like, loud in unlike(a, b):
        pair.found.append((pair.frames, f"{what}, sound {at / 65536:.1f} s in, thousandths alike and loud",
                           [(1, 1, round(1000 * like), 1000), (2, 2, round(1000 * loud), 1000)]))


def unlike(a, b):
    """[(sample, how alike, how loud)] where a does not sound like b, looked at twice a second.
    The waves are mostly .99 alike and more. A beep of the square channels makes it less: the wave starts at another point of its
    period. So does noise, one long pattern that the recompiled game has upside down and 14 steps on. Neither can be heard, and the
    pitches tell. They are coarse, so the waves must be alike at some moment at least: they never are in a sound a semitone too high.
    The loudness counts always."""
    rows = [(at, *alike(a[at:at + 8192], b[at:at + 8192])) for at in range(0, min(len(a), len(b)) - 8192, 32768)]
    waves = any(like >= .6 for _, like, _ in rows)
    return [(at, like, loud) for at, like, loud in rows if not .85 < loud < 1.18
            or like < .6 and not (waves and same_pitches(a[at:at + 8192], b[at:at + 8192]) > .9)]


def faster(v, by):
    return array.array("h", (v[int(i * by) % len(v)] for i in range(len(v))))


FAULTS = {"louder": lambda v: array.array("h", (max(-32768, min(32767, int(x * 1.3))) for x in v)),
          "quieter": lambda v: array.array("h", (int(x * .75) for x in v)),
          "silent": lambda v: array.array("h", bytes(2 * len(v))),
          "a semitone too high": lambda v: faster(v, 2 ** (1 / 12)),
          "at half speed": lambda v: faster(v, .5)}


def story(pair, name, rng, frames):
    from full import checkpoints
    row = next(r for n, r, _ in checkpoints.checkpoints() if n == name)
    masks, _ = checkpoints.film(row, frames)
    if not pair.g.resume():
        raise RuntimeError("Continue did not lead into the game")
    if pair.together():
        pair.play(["+".join(k for k, bit in game.KEYS.items() if m & bit) for m in masks] or exploring(rng, frames))


PART = 3000                                                 # frames of the recording in one job
RECORDING = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tla-opening.txt")


def recording():
    """([keys of each frame], {frame: room}) of the recorded playthrough. The file has presses only: "6:A 60" holds A for 6
    frames and waits 60; "@8" says that the party was in room 8 then."""
    keys, rooms = [], {}
    with open(RECORDING) as f:
        for word in f.read().split():
            n, _, k = word.partition(":")
            if word[0] == "@":
                rooms[len(keys)] = int(word[1:])
            else:
                keys += [k] * int(n)
    return keys, rooms


def replay(folder):
    """Plays the whole recording in the recompiled game alone and keeps a state where each part begins. Returns where the
    presses no longer led to the same room, "" when they always did: a change of the game's timing can do that. The parts
    are compared all the same, they only show other places."""
    keys, rooms = recording()
    away, at = "", 0
    with game.LostAge(options=ORIGINAL_WAY) as g:
        while at < len(keys):
            if at % PART == 0 and at:
                g.store(f"{folder}/part-{at // PART}.st")
            if at in rooms and not away and g.room() != rooms[at]:
                away = f"frame {at}: room {g.room()}, not {rooms[at]}"
            n = 1
            while at + n < len(keys) and keys[at + n] == keys[at] and (at + n) % PART and at + n not in rooms:
                n += 1
            g.run(n, keys[at])
            at += n
    return away


def recorded(pair, part, rng, frames):
    path, keys = f"{game.WORK}/part-{part}.st", recording()[0][part * PART:]
    pair.g.load(path)
    if not pair.together():
        raise RuntimeError("the original could not go on from there")
    listen(pair, f"part {part}", keys[:360])
    pair.g.load(path)
    if not pair.together():
        raise RuntimeError("the original could not go on from there")
    keys = keys[:frames or PART + 60]
    if pair.broken:                                         # --broken: a coin more or less in the original
        pair.follow(keys[:300])
        pair.o.poke([(pair.g.COINS, struct.pack("<I", pair.o.u32(pair.g.COINS) ^ 1))])
        pair.level, keys = False, keys[300:]
    pair.follow(keys)


def djinn(pair, group, rng, frames):
    """Djinn unleashed and summoned with in a fight, which is then won; on foot they come back one by one, and the menu sets some."""
    g = pair.g
    pair.new_game(skip_opening=True)
    joined, members = party(g, rng)
    g.poke(joined + members)
    g.run(5)
    g.warp(game.BATTLE, group)
    if not g.until(g.battle, 400):
        return
    g.run(300)
    g.poke(members)
    g.run(5)
    if not pair.together():
        return
    press = lambda *keys: [k for key in keys for k in [key] * 4 + [""] * rng.randint(20, 28)]
    skip = lambda n: (["B"] * 4 + [""] * 12) * (n // 16)    # moves messages on and chooses nothing
    pair.play(skip(320))
    for turn in range(3):                                   # Djinn, Djinn or a summon, summons
        pair.play(press("A") + [k for _ in range(4) for k in press(*("RRAAA" if rng.random() > turn / 3 else "RRRAAA"))] + skip(1100))
    for _ in range(8):                                      # the fight is won with the next blows
        foes = g.u32(g.FOES)
        if not g.battle() or not 0x02000000 <= foes < 0x0203F000:
            break
        g.poke([(foes + 332 * i + 0x38, b"\1\0") for i in range(5) if 0 < g.u32(foes + 332 * i + 0x38) % 65536 < 0x8000])
        if not pair.together():
            return
        pair.play(press(*"AAAAAAAAA") + skip(900))
    if g.battle() or not g.hero():
        return
    g.warp(2, 1)
    g.run(150)
    if not pair.together():
        return
    pair.play(exploring(rng, frames // 2) + press("B", "B", "B", "B"))
    pair.play(["SE"] * 4 + [""] * 60 + press("R", "A") + stretch(rng, [       # the Djinn page: set or put on standby, trade, all by R
        (.3, lambda: press("A", "A", "A")), (.2, lambda: press("A", "R", "A", "A")), (.4, lambda: press(rng.choice("DDUR"))),
        (.1, lambda: press("RB"))], 1500) + press("B", "B", "B", "B", "B") + exploring(rng, frames // 2))


KINDS = {f.__name__: f for f in (rooms, people, events, menus, battles, djinn, saves, ship, sound, story, recorded)}
KINDS["transfer"] = None                                    # two originals and no Pair: transfer.py


def names(which, kinds):
    """[(kind, number or name)] of all there is."""
    out = [(k, r) for k in ("rooms", "people", "events", "menus", "saves") for r in ROOMS[which] if r not in OWN[which]] + [("battles", r) for r in GROUPS[which]] + \
        [("sound", r) for r in (*ROOMS[which], *(1000 + g for g in GROUPS[which])) if r not in OWN[which]]
    if which == "tbs" and "story" in kinds:
        from full import checkpoints
        out += [("story", n) for n, _, _ in checkpoints.checkpoints()]
    out += [("djinn", r) for r in GROUPS[which]]
    if which == "tla":
        out += [("ship", n) for n in range(64)]
        out += [("transfer", n) for n in transfer.names()]
    if which == "tla" and "recorded" in kinds:
        out += [("recorded", n) for n in range(1, (len(recording()[0]) - 400) // PART + 1)]     # the first is the title
    return [j for j in out if j[0] in kinds]


def play(which, kind, what, frames, pictures, broken, title, card=False):
    """Plays one job and returns its Pair; both games are still open."""
    if kind == "transfer":
        return transfer.play(what, broken, title)
    rng, more = random.Random(f"{which} {kind} {what}" + os.environ.get("GSR_TEST_SEED", "")), {}
    if kind == "story":
        from full import checkpoints
        base = next(b for n, _, b in checkpoints.checkpoints() if n == what)
        more["save"] = checkpoints.save_from(checkpoints.memory(base), os.path.join(game.WORK, "run", what + ".sav"))
    pair = Pair(which, pictures=pictures, name=title, card=card, **more)
    pair.broken = broken
    KINDS[kind](pair, what, rng, frames or FRAMES[kind])
    return pair
