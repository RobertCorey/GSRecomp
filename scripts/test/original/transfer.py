"""The hand-over from The Broken Seal to The Lost Age, beside the original's own: a finished game is sent over the cable from the original
Broken Seal to the original Lost Age (two emulators, one cable), and the same save goes into the recompiled Lost Age by Seamless Mode.
What arrives has to be the same, byte for byte: story flags, coins, the four heroes and what they carry. So has to be what a save
of The Lost Age holds when its story begins.

Left out is what the game rolls dice for at every new game: how strong Felix, Jenna, Sheba and Piers are."""
import os
import random
import struct
import types

import game
import seamless
from .emulator import Cable

ARRIVED, SIZE = 0x02013000, 0xF80                           # where the original's receiver puts it, and the importer reads it
KEPT = 0x02000000, 0x02001000
# On arrival also left out: two numbers of each hero that come from what he wears. The first game counts them anew as it loads the file to
# send (0x08077428 writes +0x44 and +0x45), the second as it takes the heroes in; so the file's own may be older. KEPT has them.
WORN = [(ARRIVED + 0x520 + 332 * i + 0x44, ARRIVED + 0x520 + 332 * i + 0x48) for i in range(4)]
PROLOGUE = 0x00080000                                       # room 0, entrance 8
DICE = [(0x02000520 + 332 * i + a, 0x02000520 + 332 * i + b) for i in range(4, 8) for a, b in ((0x10, 0x20), (0x34, 0x44))]
CABLE_ROM = "GSR_TEST_CABLE_ROM"                            # set by __init__.py: The Broken Seal's ROM, when it is there too
FINISHED = os.environ.get("GSR_TEST_FINISHED", "")          # "FILE:3": a save of a game really played to the end, and its file 1 to 3


def names():
    """1: only four heroes and coins; the others: also flags, items, Djinn and numbers by chance."""
    return ([1, 2, 3, 4] + (["finished"] if FINISHED else [])) if os.environ.get(CABLE_ROM) else []


def save_for(what, path):
    """The save to send, and which of its files."""
    if what == "finished":
        source, _, file = FINISHED.rpartition(":")
        with open(source, "rb") as f, open(path, "wb") as out:
            out.write(f.read())
        return int(file)
    chance = random.Random(what)

    def fill(first, second):
        for i in range(4):
            r = 0x500 + 332 * i
            for o in (0x10, 0x34, 0x38):                    # HP: at their base, at most, now; then PP
                struct.pack_into("<HH", first, r + o, 200 + i, 100 + i)
            struct.pack_into("<HH", first, r + 0x14, 0x4000, 0x4000)            # HP and PP as a share: full
            for o in (0x18, 0x1A, 0x1C, 0x3C, 0x3E, 0x40):
                struct.pack_into("<H", first, r + o, 50 + i)
            if what > 1:
                struct.pack_into("<4I", first, r + 0xF8, *(chance.getrandbits(7) for _ in range(4)))
                struct.pack_into("<15H", first, r + 0xD8, *(chance.randint(1, 0x10B) for _ in range(15)))
        first[0x20:0x28] = bytes([0xFF, 1, 1, 0]) + struct.pack("<I", 0x16520800)    # Clear Data, and which version of the game saved it
        first[0x40] = 0x0F                                  # flags 0 to 3: all four have joined
        first[0x438:0x43C] = bytes(range(4))
        if what > 1:
            first[0x48:0x170] = chance.randbytes(0x128)     # story flags
    seamless.made_up(path, seamless.HEROES, chance.randint(1, 999999), 2, fill)
    return 2


def begun(g, name):
    """What is kept as the prologue begins: its first scene has just been asked for."""
    if not g.until(lambda: g.u32(0x02000420) == PROLOGUE, 1500, 5):
        g.shot(name)
        raise RuntimeError(f"the prologue does not begin: room and entrance {g.u32(0x02000420):08X} ({name})")
    g.run(20)
    g.shot(name)
    return g.read(KEPT[0], KEPT[1] - KEPT[0])


def by_cable(path, file, name):
    """(all that stood where it arrives, what is kept as the story begins) in the original."""
    with Cable(path) as cable:
        left, right = cable.left, cable.right
        right.run(700)
        left.run(4, "ST")
        left.run(150, "RB+L")                               # R and Left held as the menu opens: it also offers to send
        left.run(60)
        for k in "ST A A".split():                          # Felix's name; Transfer data from Golden Sun? Yes
            right.tap(k, 120, 6)
        right.tap("R", 60, 6)                               # by cable
        right.tap("A", 60, 6)
        left.tap("R", 60, 6)                                # Send, the file, by cable
        left.tap("A", 150, 6)
        left.shot(name + "-send")                           # the list of files
        left.tap("A", 150, 6)
        left.tap("R", 60, 6)
        left.run(6, "A")
        # Everything that stands in that place until the screen with the heroes is up: it arrives in parts, the later ones are moved
        # to where they belong, and that screen counts the heroes' numbers anew.
        states = []
        for _ in range(900):
            block = right.read(ARRIVED, SIZE)
            if block != (states or [None])[-1]:
                states.append(block)
            right.run(1)
        if not any(states[-1][0x520:0x528]) or states[-1][0x520] == 0xDB:       # what the place is filled with before
            left.shot(name + "-stuck-sender")
            right.shot(name + "-stuck-receiver")
            raise RuntimeError("nothing arrives in the original")
        right.shot(name + "-arrived")
        for k, wait in ("ST", 150), ("A", 0):               # the heroes who arrived; Isaac's name
            right.tap(k, wait, 6)
        return states, begun(right, name + "-original")


def by_seamless(path, file, name):
    """The same in the recompiled game. It is closed by the caller."""
    g = seamless.lost_age("240x160", path, file)
    g.run(700)
    for k in "ST A D".split():                              # Felix's name; the others' names: No
        g.tap(k, 60, 6)
    g.run(6, "A")
    if not g.until(lambda: "Imported Clear Data" in g.log(), 900, 1):
        raise RuntimeError("no Clear Data was imported: " + g.log()[-300:])
    arrived = g.read(ARRIVED, SIZE)
    g.run(400)
    for k in "ST A A A D".split():                          # Isaac's name; Normal, whole party, nothing to skip
        g.tap(k, 60, 6)
    g.tap("A", 60, 6)
    g.tap("A", 0, 6)                                        # no Autosave
    return g, arrived, begun(g, name + "-ours")


def differences(at, ours, original, but=()):
    return [(at + i, at + i + 4, *struct.unpack_from("<I", ours, i), *struct.unpack_from("<I", original, i))
            for i in range(0, len(ours), 4) if ours[i:i + 4] != original[i:i + 4] and not any(a <= at + i < b for a, b in but)]


def play(what, broken, name):
    """Like jobs.play: an object with what was found."""
    game.ROM["tbs"] = os.environ[CABLE_ROM]
    path = os.path.join(game.WORK, "run", name + ".sav")
    file = save_for(what, path)
    states, kept = by_cable(path, file, name)
    if broken:                                              # one HP more or less for Isaac on arrival, and one story flag kept
        states = [b[:0x558] + bytes([b[0x558] ^ 1]) + b[0x559:] for b in states]
        kept = kept[:0x100] + bytes([kept[0x100] ^ 1]) + kept[0x101:]
    g, ours, ours_kept = by_seamless(path, file, name)
    out = types.SimpleNamespace(g=g, frames=1, late=[], after=[], unlike=[], slower=[], found=[])
    arrived = min((differences(ARRIVED, ours, b, WORN) for b in states), key=len)
    for d in arrived, differences(KEPT[0], ours_kept, kept, DICE):
        if d:
            out.found.append((0, g.room(), d))
    if broken and len(out.found) != 2:
        raise RuntimeError("only one of the two comparisons noticed")
    return out
