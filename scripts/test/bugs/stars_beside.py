"""The Broken Seal, the summon Meteor (and Outer Space, the last boss's): a black curtain comes down over the fight and stars come out.
In views wider than the console's both were only in the middle."""
from bugs.torn_away import MARS, summon
from game import Game

GAMES, VIEWS = (Game,), ("360x240", "480x320")


def lit(g):
    """The share of lit pixels in the console's picture and beside it."""
    w, h, rgb = g.picture()
    left, top = (w - 240) // 2, (h - 160) // 2
    inside = beside = 0
    for y in range(top + 40, top + 130, 2):
        row = rgb[y * w * 3:(y + 1) * w * 3]
        for x in range(0, w, 2):
            if max(row[x * 3:x * 3 + 3]) > 40:
                if left <= x < left + 240:
                    inside += 1
                else:
                    beside += 1
    return inside / (45 * 120), beside / (45 * (w - 240) / 2)


def check(G, view, mark):
    with G(view) as g:
        if not summon(g, MARS, 4):
            return ["the fight does not start"]
        curtain = 0
        for _ in range(25):
            g.run(2)
            inside, beside = lit(g)
            curtain = max(curtain, beside - inside)
        g.run(40)
        inside, beside = lit(g)
        out = [f"behind the curtain {curtain:.0%} more is left to see beside the middle"] if curtain > .4 else []
        return out + ([f"stars: {inside:.1%} of the middle, {beside:.1%} beside it"] if beside < inside / 3 else [])
