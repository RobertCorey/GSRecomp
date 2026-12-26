"""The Broken Seal, Extra Wide: while the ground shakes in Sol Sanctum's crystal room, a line of another part of the map
flickered below the room. The room's lower edge followed the camera a frame ahead of the picture."""
from game import Game

GAMES, VIEWS = (Game,), ("480x320",)


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(13, 1)
        g.run(250)
        w, h, _ = g.picture()
        bad = 0
        for _ in range(60):
            g.run(1)
            rgb = g.picture()[2]
            # The room's floor ends near line 180; below it is nothing but falling dust, a few pixels on a line.
            bad += any(sum(max(rgb[i:i + 3]) > 8 for i in range(y * w * 3, (y + 1) * w * 3, 3)) > 60 for y in range(220, h))
        return [f"a line of stray pixels below the room in {bad} of 60 frames"] if bad else []
