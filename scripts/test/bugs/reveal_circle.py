"""Reveal in a wide view, near a room's edge: the circle was cut off at the console's old screen edge, and the hero stood in the dark."""
import struct

from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("360x240", "480x320")
ROOM, REVEAL = {"tbs": (64, 2), "tla": (29, 1)}, 144


def lit(G, view):
    """how many pixels of the picture are not black, a while into Reveal"""
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.keys("SE*4 .*60 B*4 .*60")
        g.warp(*ROOM[g.which])
        g.run(300)
        hero = G.UNITS + 332 * g.members()[0]
        g.poke([(hero + 88, struct.pack("<H", REVEAL) + bytes(126)), (hero + 52, struct.pack("<4H", 900, 900, 900, 900))])
        g.run(10)
        for key in ("SE", "A", "A", "A"):
            g.tap(key, 40, 6)
        g.run(200)
        rgb = g.picture()[2]
        return sum(max(rgb[i:i + 3]) > 8 for i in range(0, len(rgb), 3))


def check(G, view, mark):
    want, got = lit(G, "240x160"), lit(G, view)
    if not 3000 < want < 20000:
        return [f"Reveal did not open: {want} pixels are lit in the console's view"]
    return [f"{got} pixels of the circle are lit, {want} in the console's view"] if abs(got - want) > want // 20 else []
