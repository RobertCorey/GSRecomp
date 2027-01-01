"""The Lost Age, Mars Lighthouse after the dragons: "Felix got the Mars Star!", and nobody had it. The star goes to Felix by name, and with
15 things in his bag it was lost, unless the empty bag that the game takes back for it was his. The original does the same: another hero gets
the empty bag when he stands before Felix as the beacon of Jupiter Lighthouse is lit. Without the star the story cannot go on.
It goes to somebody with room now, in that one case; in the others it is Felix's, as in the original."""
import struct

from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
STAR, EMPTY, ITEMS, FELIX, JENNA = 0xDE, 0xE0, 0xD8, 4, 5


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(skip_opening=True)
        bag = lambda i: [n & 0x1FF for n in struct.unpack("<15H", g.read(g.UNITS + 332 * i + ITEMS, 30))]
        flags = {}
        for f in (0x6C2, 0x6C3, 0xA3B, 0xA4A, 0xA4B):       # the dragons are beaten, and two lie there with the star
            flags[f >> 3] = flags.get(f >> 3, 0) | 1 << (f & 7)
        g.poke([(g.FLAGS + at, bytes([g.read(g.FLAGS + at, 1)[0] | bits])) for at, bits in flags.items()])
        g.warp(286, 20)
        g.run(300)
        g.store(g.dir + "/before.st")
        for name, felix, jenna, gets in (("Felix has no room and Jenna the empty bag", [*range(1, 16)], [21, EMPTY], JENNA),
                                         ("Felix has no room but the empty bag", [*range(1, 15), EMPTY], [21, 22], FELIX),
                                         ("Felix has room and Jenna the empty bag", [*range(1, 15)], [21, EMPTY], FELIX)):
            g.load(g.dir + "/before.st")
            g.poke([(g.UNITS + 332 * i + ITEMS, struct.pack("<15H", *things, *[0] * (15 - len(things)))) for i, things in ((FELIX, felix), (JENNA, jenna))])
            g.run(16, "R")
            g.run(20, "U")
            for _ in range(60):
                g.tap("A", 40)
                if EMPTY not in bag(FELIX) + bag(JENNA):
                    break
            else:
                g.shot("mars-star")
                return wrong + [f"{name}: nobody hands the star over"]
            g.run(120)
            mark(name, g)
            who = [i for i in g.members() if STAR in bag(i)]
            if who != [gets]:
                wrong.append(f"{name}: the star is with {who}, not {[gets]}")
            for i, things in (FELIX, felix), (JENNA, jenna):
                kept = [n for n in things if n != EMPTY]
                if [n for n in bag(i) if n not in (0, STAR)] != kept:
                    wrong.append(f"{name}: hero {i} has {bag(i)}, before {things}")
        return wrong + g.complaints()
