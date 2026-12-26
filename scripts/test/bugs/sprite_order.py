"""Air's Rock, flames in front of a statue: the console goes through the sprites in their order, and a transparent part of one hands its
priority to what is already there. The statue so stays in front of later flames there; a piece of flame was drawn instead."""
import struct

from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
SIZES = {0: (8, 16, 32, 64), 1: (16, 32, 32, 64), 2: (8, 8, 16, 32)}, {0: (8, 16, 32, 64), 1: (8, 8, 16, 32), 2: (16, 32, 32, 64)}


def sprites(oam, vram):
    """Every sprite as its priority and its opaque and transparent pixels, {(x, y): colour number or 0}; turned ones are left to
    their mirror image, the only turn this room has."""
    out = []
    for i in range(128):
        a, b, c = struct.unpack("<HHH", oam[i * 8:i * 8 + 6])
        if (a >> 8) & 3 == 2 or a >> 10 & 3 or a >> 14 == 3:
            continue
        w, h = SIZES[0][a >> 14][b >> 14], SIZES[1][a >> 14][b >> 14]
        x0, y0 = (b & 511) - 512 * (b >> 8 & 1), (a & 255) - 256 * ((a & 255) >= 160)
        across, down = b >> 12 & 1, b >> 13 & 1
        if a >> 8 & 1:
            m = [struct.unpack("<h", oam[(b >> 9 & 31) * 32 + 6 + 8 * k:][:2])[0] for k in range(4)]
            if m not in ([256, 0, 0, 256], [-256, 0, 0, 256]):
                continue
            across, down = m[0] < 0, 0
        px = {}
        for y in range(max(0, -y0), min(h, 160 - y0)):
            for x in range(max(0, -x0), min(w, 240 - x0)):
                u, v = (w - x if a >> 8 & 1 else w - 1 - x) if across else x, h - 1 - y if down else y
                if not 0 <= u < w:
                    continue
                at = 0x10000 + (c & 1023) * 32 + (v // 8 * (w // 8) + u // 8) * (64 if a >> 13 & 1 else 32)
                n = vram[at + v % 8 * 8 + u % 8] if a >> 13 & 1 else vram[at + v % 8 * 4 + u % 8 // 2] >> 4 * (u & 1) & 15
                px[x0 + x, y0 + y] = n and (n if a >> 13 & 1 else n + (c >> 12) * 16)
        out.append((c >> 10 & 3, px))
    return out


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(224, 5)
        g.run(250)
        seen = wrong = 0
        for _ in range(260):
            oam, vram, pal = g.read(0x07000000, 0x400), g.read(0x06000000, 0x18000), g.read(0x05000200, 0x200)
            g.run(1)
            if g.read(0x06000000, 0x18000) != vram:         # new flames, written while the picture was drawn
                continue
            w, h, rgb = g.picture()
            held, hidden = {}, {}
            for p, px in sprites(oam, vram):
                for at, n in px.items():
                    q, m, lifted = held.get(at, (4, 0, False))
                    if p < q and (n or m):
                        held[at] = (p, n or m, not n)
                    elif n and p == q and lifted:           # what must not be seen
                        hidden.setdefault(at, n)
            colour = lambda n: [(pal[2 * n] | pal[2 * n + 1] << 8) >> s & 31 for s in (0, 5, 10)]
            for (x, y), n in hidden.items():
                i = ((y + (h - 160) // 2) * w + x + (w - 240) // 2) * 3
                got = [v >> 3 for v in rgb[i:i + 3]]
                if colour(n) != colour(held[x, y][1]):
                    seen += 1
                    wrong += got == colour(n)
        if seen < 50:
            return ["no flame was in front of the statue"]
        return [f"{wrong} of {seen} pixels show the flame behind"] if wrong > seen / 20 else []
