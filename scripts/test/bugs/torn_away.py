"""The Broken Seal, the summon Neptune: a wipe tears the fight away line by line, and then its sky comes in the same way. In views
wider than the console's the parts beside its picture kept showing the fight, and then the sky before it had come."""
from game import BATTLE, Game

GAMES, VIEWS = (Game,), ("360x240", "480x320")
ISAAC, BANDITS = 0x02000500, 29
MERCURY, MARS = 1, 2


def summon(g, element, djinn):
    """A new game, a fight with bandits, and Isaac with so many Djinn of one element on standby summons the strongest they give."""
    g.new_game(skip_opening=True)
    g.poke([(ISAAC + 0xF8, bytes(32)), (ISAAC + 0xF8 + 4 * element, bytes([(1 << djinn) - 1])),
            (ISAAC + 0x118, bytes(8)), (ISAAC + 0x118 + element, bytes([djinn]))])
    g.warp(BATTLE, BANDITS)
    if not g.until(lambda: g.battle() and g.foes(), 600):
        return False
    g.run(500)
    for keys in "AAAAA" "RRR" "AAA" "AA":                   # what is said, Fight; Summon; the first, at them; Garet: Attack
        g.tap(keys, 60, 6)
    return True


def strips(g):
    """How many of the fight's lines are black all through the console's picture but not beside it."""
    w, h, rgb = g.picture()
    left, top, n = (w - 240) // 2, (h - 160) // 2, 0
    for y in range(top + 30, top + 130, 3):
        lit = [max(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) > 16 for x in range(0, w, 4)]
        inside = lit[left // 4:(left + 240) // 4]
        n += not any(inside) and sum(lit) > 5
    return n


def check(G, view, mark):
    with G(view) as g:
        if not summon(g, MERCURY, 3):
            return ["the fight does not start"]
        worst = 0
        for _ in range(100):
            g.run(1)
            worst = max(worst, strips(g))
        return [f"{worst} of 34 lines are torn away in the middle and not beside it"] if worst > 8 else []
