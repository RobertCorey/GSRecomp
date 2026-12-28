"""Room 200 of The Broken Seal and room 324 of The Lost Age, both hidden test rooms, rename the heroes. The recompiled game took
that for the title screen's New Game: it set the title's own halfword, which is something else there (in The Lost Age the room's
code), and The Lost Age left out the heroes that New Game's answer "No" leaves out."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
AT = {"tbs": 0x020096B2, "tla": 0x0200A4F8}                 # of the English games; see Names in the two sources


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        at = AT[g.which]
        if g.which == "tbs":
            g.warp(200, 3)
            g.run(300)
            before = g.read(at, 2)
            for _ in range(4):                              # down to the one who asks for a name; B closes what others say
                g.run(8, "D")
                g.tap("A", 40, 4)
                g.tap("B", 30, 4)
        else:
            g.warp(324, 2)
            g.run(300)
            before = g.read(at, 2)
            g.until(lambda: g.hero()[0] >= 696, 200, 2, "R")
            g.run(8, "U")                                   # the upper sign
            g.tap("A", 60, 4)
        spot = g.hero()
        g.run(40, "D")
        if g.hero() != spot:
            return ["nobody asks for a name"]
        if g.which == "tla":
            g.run(40, "U")
            for name in range(4):                           # Isaac, Garet, Ivan and Mia; then it is Felix's turn
                g.tap("ST", 20, 4)
                g.tap("A", 90, 4)
                if g.hero() is None or not asks(g):
                    return [f"only {name + 1} of its eight names can be changed"]
        after = g.read(at, 2)
        return [] if after == before else [f"the room's bytes at {at:08X} went from {before.hex()} to {after.hex()}"]


def asks(g):
    spot = g.hero()
    g.run(12, "L")
    g.run(12, "R")
    return g.hero() == spot
