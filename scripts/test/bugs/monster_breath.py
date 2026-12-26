"""The Broken Seal, two attacks of monsters. Storm Blessing: the beam ended in a straight cut beside the console's picture.
Dark Blessing: black streaks ran from the smoke to the edge of the picture (never released, a fix for Neptune brought them)."""
import struct

from game import BATTLE, Game

GAMES, VIEWS = (Game,), ("360x240", "480x320")
THUNDER_LIZARD, KRAKEN = 88, 121


def attacks(G, view, foe, frames):
    """the pictures of a fight whose foes attack like that monster"""
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.strengthen()
        g.warp(BATTLE, 5)
        g.until(g.battle, 4000)
        g.run(700)
        for i in range(frames):
            if i % 20 == 0:
                foes = g.u32(g.FOES)
                units = [foes + 332 * k for k in range(5) if 0 < g.u16(foes + 332 * k + 52) < 0x8000]
                g.poke([(u + 0x128, bytes([foe])) for u in units]
                       + [(u + o, struct.pack("<H", 9999)) for u in units for o in (52, 56)]
                       + [(G.UNITS + 332 * u + 56, struct.pack("<H", 900)) for u in g.members()])
            g.run(3, "A" if i % 6 == 0 else "")
            yield g.picture()


def check(G, view, mark):
    beams = whole = 0
    for w, h, rgb in attacks(G, view, THUNDER_LIZARD, 800):
        def violet(x):
            rows = [rgb[(y * w + x) * 3:(y * w + x) * 3 + 3] for y in range(h // 2, h // 2 + 56, 2)]
            return sum(r > 180 and b > 180 and b >= g for r, g, b in rows) > 3
        if violet(w // 2 + 100) and violet(w // 2 + 112):
            beams += 1
            whole += violet(w - 4)
    out = []
    if beams < 20:
        out.append(f"saw the beam in {beams} frames only")
    elif whole < beams * 3 // 4:
        out.append(f"the beam reaches the edge of the picture in {whole} of {beams} frames")
    smoke = streaks = 0
    for w, h, rgb in attacks(G, view, KRAKEN, 1700):
        def grey(x, y):
            r, g, b = rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]
            return abs(r - g) < 9 and abs(g - b) < 9 and 60 < r < 160
        if sum(grey(x, y) for x in range(w // 2 - 60, w // 2 + 20, 8) for y in range(h // 2, h // 2 + 40, 8)) > 30:
            smoke += 1
            streaks += any(not any(rgb[(y * w + w - 24) * 3:(y * w + w) * 3]) for y in range(h // 2 - 40, h // 2 + 50))
    if smoke < 10:
        out.append(f"saw the smoke in {smoke} frames only")
    elif streaks:
        out.append(f"black streaks beside the smoke in {streaks} of {smoke} frames")
    return out
