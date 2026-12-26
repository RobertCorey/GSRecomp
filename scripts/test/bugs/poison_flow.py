"""The Lost Age: the stream of Poison Flow ended in a straight cut beside the console's picture. The game draws it 250
pixels long, more than its own screen can show and less than the widest view."""
import struct

from game import LostAge

GAMES, VIEWS = (LostAge,), ("480x320",)
POISON_FLOW = 635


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
               + [(hero + 88, struct.pack("<H", POISON_FLOW) + bytes(126))]
               + [(hero + o, struct.pack("<H", 999)) for o in (28, 58, 64)])  # fast, and PP enough
        for key in "ARAA" + "A" * 16:
            g.run(6, key)
            for _ in range(27):
                g.run(2)
                w, h, rgb = g.picture()

                def stream(x):  # its rows, red to yellow, in this column
                    out = []
                    for y in range(h // 2 - 60, h // 2 + 54):
                        r, green, b = rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]
                        if r > 150 and r - min(green, b) > 60:
                            out.append(y)
                    return len(out)
                # At the console's own edge, where the game draws all of it.
                if stream(w // 2 - 118) > 14 and stream(w // 2 - 160) > 14:
                    rows = [stream(x) for x in range(0, w // 2 - 160)]
                    seen += 1
                    # Nothing at the edge of the view, and then all of it at once.
                    start = next(x for x, n in enumerate(rows) if n > 2)
                    cut += start > 2 and max(rows[start:start + 6]) > 11
    if seen < 8:
        return [f"saw the stream in {seen} pictures only"]
    return [f"the stream is cut off straight in {cut} of {seen} pictures"] if cut > 1 else []
