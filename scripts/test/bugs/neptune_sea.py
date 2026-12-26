"""The Broken Seal, the summon Neptune: the sea along the bottom ended in the open, a little beside the console's picture."""
from bugs.torn_away import MERCURY, summon
from game import Game

GAMES, VIEWS = (Game,), ("360x240", "480x320")


def check(G, view, mark):
    with G(view) as g:
        if not summon(g, MERCURY, 3):
            return ["the fight does not start"]
        g.run(180)
        w, h, rgb = g.picture()
        y = (h - 160) // 2 + 130

        def blue(x):
            r, _, b = rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]
            return b > r + 60
        dry = [x for x in range(w) if not blue(x)]
        if len(dry) > w * 3 // 4:
            return ["no sea to look at"]
        return [f"{len(dry)} of {w} columns have no sea"] if len(dry) > 8 else []
