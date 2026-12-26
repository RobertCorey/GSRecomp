"""The Lost Age, Extra Wide: in a tower room with a light ray under each window (room 193), more rays hung in the black beside the
room. The rays were taken for light that covers the whole view, and their pattern was repeated."""
from game import LostAge

GAMES, VIEWS = (LostAge,), ("480x320",)


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(193, 1)
        g.run(300)
        w, h, rgb = g.picture()
        # The room stands in the middle, 190 pixels wide.
        lit = sum(max(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) > 8 for y in range(h) for x in (*range(0, 130), *range(350, w)))
        return [f"{lit} pixels are lit in the black beside the room"] if lit else []
