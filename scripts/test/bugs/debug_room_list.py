"""The Broken Seal: leaving the Psynergy list of the Debug room's right-hand man with B froze the game. The original
game closes a window there that it never made."""
from game import Game
from scenes import different, walks

GAMES, VIEWS = (Game,), ("240x160",)
KNOWN = dict(says=r"^Isaac cannot walk after", fix="https://github.com/Shmargus/GSRecomp/pull/69")


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(199, 1)
        g.run(300)
        g.run(20, "R")                                      # to him
        before = g.picture()[2]
        g.tap("A", 60, 6)
        if different(before, g.picture()[2]) < 5000:
            return ["he shows no list"]
        g.tap("B", 60, 6)
        return [] if walks(g) else ["Isaac cannot walk after leaving the list"]
