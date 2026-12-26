"""The Broken Seal, Extra Wide: the ship under water at the dock (room 188) was cut to pieces outside the middle of the picture.
Its layer lies just above the map's first row, and that small negative position was read as a very large one."""
from game import Game

GAMES, VIEWS = (Game,), ("480x320",)


def ship(g, x0, x1, y0, y1):
    """Share of pale pixels, the ship's, in a part of the picture: the water round it is a deep blue."""
    w, _, rgb = g.picture()
    pale = sum(rgb[(y * w + x) * 3] > 110 for y in range(y0, y1, 2) for x in range(x0, x1, 2))
    return pale / len(range(y0, y1, 2)) / len(range(x0, x1, 2))


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(188, 1)
        g.run(300)
        # Its hull runs on below line 240 and right of column 360, where the console's own picture ends.
        inside, right = ship(g, 260, 355, 200, 235), ship(g, 365, 470, 200, 235)
        return [] if right > inside / 3 else [f"right of the console's picture {right:.0%} of the water shows the ship, inside it {inside:.0%}"]
