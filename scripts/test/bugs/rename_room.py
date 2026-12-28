"""The Broken Seal: one of the people in room 200, a hidden test room, renames Isaac. The recompiled game took that for the
title screen's New Game and set the title's own halfword, which in this room is something else."""
from game import Game

GAMES, VIEWS = (Game,), ("240x160",)
AT = 0x020096B2                                             # Names in runner_cheats.cpp; the same in the English game only


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(200, 3)
        g.run(300)
        before = g.read(AT, 2)
        for _ in range(4):                                  # down to the one who asks for a name; B closes what others say
            g.run(8, "D")
            g.tap("A", 40, 4)
            g.tap("B", 30, 4)
        spot = g.hero()
        g.run(40, "D")
        if g.hero() != spot:
            return ["nobody asks for a name"]
        after = g.read(AT, 2)
        return [] if after == before else [f"the room's bytes at {AT:08X} went from {before.hex()} to {after.hex()}"]
