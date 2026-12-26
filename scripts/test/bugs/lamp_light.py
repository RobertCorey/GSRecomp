"""The Broken Seal, Extra Wide: in the dark Altmiller Cave the light around Isaac, and Isaac in it, were gone when Isaac stood
outside the middle 240x160 of the picture. The check compares the place where Isaac stands with the console's own picture."""
from game import Game

GAMES, VIEWS = (Game,), ("480x320",)
ROOM, X, Y = 150, 456, 504   # Isaac's place in the room, in pixels, on arrival


def light(G, view, corner):
    """The 48x40 pixels around Isaac; `corner` is how far the picture's corner is from the camera's place."""
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(ROOM, 1)
        g.run(300)
        field = int.from_bytes(g.read(0x03001E70, 4), "little")
        at = g.read(field + 0xE4, 8)
        left = X - int.from_bytes(at[2:4], "little") + corner[0] - 24
        top = Y - int.from_bytes(at[6:8], "little") + corner[1] - 60
        w, h, rgb = g.picture()
        return [rgb[((top + y) * w + left) * 3:((top + y) * w + left + 48) * 3] for y in range(40)]


def check(G, view, mark):
    w, h = map(int, view.split("x"))
    want, got = light(G, "240x160", (0, 0)), light(G, view, ((w - 240) // 2, (h - 160) // 2))
    off = sum(abs(a - b) > 24 for p, q in zip(want, got) for a, b in zip(p, q))
    return [f"the light around Isaac differs from the console's in {off} of {48 * 40 * 3} colour values"] if off > 200 else []
