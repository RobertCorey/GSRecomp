"""The Lost Age, three attacks of monsters. Searing Beam: the beam broke off beside the console's picture.
Dire Inferno: beside the console's picture the flames were laid on twice, with a hard seam where the brighter part began
(the same in every attack whose sparks add up). Cruel Ruin, the last boss's: a grey bar stood in the sky."""
import struct

from game import LostAge

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")
BEAM, INFERNO, RUIN = 47, 50, 377


def attacks(G, view, foe, frames, every=4):
    """the pictures of a fight whose foes attack like that monster"""
    with G(view) as g:
        g.new_game(skip_opening=True)
        for i in range(400):
            g.run(30, "UD"[i // 2 % 2])
            if g.battle():
                break
        g.run(700)
        for i in range(frames):
            if i % 20 == 0:
                foes = g.u32(g.FOES)
                units = [foes + 332 * k for k in range(5) if 0 < g.u16(foes + 332 * k + 52) < 0x8000]
                g.poke([(u + 0x14A, struct.pack("<H", foe)) for u in units]
                       + [(u + o, struct.pack("<H", v)) for u in units
                          for o, v in ((16, 9999), (18, 999), (52, 9999), (54, 999), (56, 9999), (58, 999))]
                       + [(G.UNITS + 332 * u + 56, struct.pack("<H", 900)) for u in g.members()])
            for _ in range(0, 4, every):
                g.run(every, "A" if i % 6 == 0 else "")
                yield g.picture()


def check(G, view, mark):
    out = []
    beams = whole = 0
    for w, h, rgb in attacks(G, view, BEAM, 700):
        def bar(x):  # the rows of the beam, white or yellow, in this column
            return [y for y in range(h // 2 - 10, h // 2 + 50)
                    if rgb[(y * w + x) * 3] > 235 and rgb[(y * w + x) * 3 + 1] > 170]
        rows = bar(w // 2 + 140)
        if 10 <= len(rows) < 36 and all(
                len(set(rows) ^ set(bar(x))) <= 4 for x in range(w // 2 + 146, w // 2 + 170, 6)):
            beams += 1
            whole += len(bar(w - 4)) >= len(rows) - 5
    if beams < 5:
        out.append(f"saw the beam in {beams} frames only")
    elif whole < beams:
        out.append(f"the beam reaches the edge of the picture in {whole} of {beams} frames")
    flames = seams = 0
    for w, h, rgb in attacks(G, view, INFERNO, 700):
        def step(x):  # how much brighter the flames are right of this column's left side
            d = [0]
            for y in range(h // 2 - 40, h // 2 + 40):
                a, b = (rgb[(y * w + k) * 3:(y * w + k) * 3 + 3] for k in (x - 1, x))
                if a[0] > 150 and b[0] > 150 and a[0] > a[2] + 40:
                    d.append(sum(b) - sum(a))
            return (sum(d) / len(d), len(d))
        edge, n = step(w // 2 + 120)
        if n > 25:
            flames += 1
            seams += edge > 60 and edge > 3 * max(abs(step(w // 2 + 120 + k)[0]) for k in (-3, -2, 2, 3))
    if flames < 3:
        out.append(f"saw flames at the console's edge in {flames} frames only")
    elif seams:
        out.append(f"a seam in the flames in {seams} of {flames} frames")
    skies = bars = 0
    for w, h, rgb in attacks(G, view, RUIN, 300, 1):
        def shades(x):
            return len({rgb[(y * w + x) * 3:(y * w + x) * 3 + 3] for y in range(h // 2 - 56, h // 2 + 40)})
        if all(shades(w // 2 + k) > 15 for k in (-100, -50, 0, 50, 100)) and not any(
                rgb[((h // 2 + 30) * w + k) * 3 + 1] > rgb[((h // 2 + 30) * w + k) * 3] for k in range(0, w, 20)):
            skies += 1  # no green in sight: the battlefield has given way
            bars += shades(w // 2 + 128) == 1
    if skies < 3:
        out.append(f"saw Cruel Ruin's sky in {skies} frames only")
    elif bars:
        out.append(f"a bar in Cruel Ruin's sky in {bars} of {skies} frames")
    return out
