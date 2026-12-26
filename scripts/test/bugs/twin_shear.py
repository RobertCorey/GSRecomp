"""The Lost Age: the blades of Twin Shear, a monster's attack given to the hero here, were cut off straight at the console's edges."""
import struct

from game import LostAge

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")
TWIN_SHEAR = 664


def check(G, view, mark):
    seen = cut = 0
    with G(view) as g:
        g.new_game(skip_opening=True)
        for i in range(400):
            g.run(30, "UD"[i // 2 % 2])
            if g.battle():
                break
        for _ in range(12):
            g.tap("B", 60)
        hero, foes = G.UNITS + 332 * g.members()[0], g.u32(g.FOES)
        g.poke([(foes + 332 * k + o, struct.pack("<H", 9999)) for k in range(5)
                if 0 < g.u16(foes + 332 * k + 52) < 0x8000 for o in (16, 52)]
               + [(hero + 88, struct.pack("<H", TWIN_SHEAR) + bytes(126))])
        for key in "ARAA" + "A" * 20:
            g.run(6, key)
            for _ in range(15):
                g.run(4)
                w, h, rgb = g.picture()

                def white(x):
                    return sum(min(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) > 245
                               for y in range(h // 2 - 56, h // 2 + 50))
                if all(15 < white(w // 2 + k) < 70 for k in (108, 112, 116)):  # not the flash after it
                    seen += 1
                    cut += white(w // 2 + 126) < 15 or white(w - 5) < 15
    if seen < 3:
        return [f"saw the blades in {seen} pictures only"]
    # The first frame of an attack may show them in the console's picture only.
    return [f"the blades are cut off in {cut} of {seen} pictures"] if cut > 1 else []
