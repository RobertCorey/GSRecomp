"""Wide views: a backdrop (sky, sea, hills) ended before the picture did. Beside the ship's mast (The Broken Seal, room 110) and at
the top of a lighthouse (The Lost Age, room 33) stood black, bare brown, or a strip of another picture."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("480x320",)


def colours(g, x0, x1, y0, y1):
    """The colours of a part of the picture and how much of it each covers."""
    w, _, rgb = g.picture()
    seen = {}
    for y in range(y0, y1):
        for x in range(x0, x1):
            c = rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]
            seen[c] = seen.get(c, 0) + 1
    return {c: n / (x1 - x0) / (y1 - y0) for c, n in seen.items()}


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(skip_opening=True)
        if G is Game:
            g.warp(110, 1)
            g.run(300)
            # Clouds and sea at the console's height, 40 pixels at each side, against the same rows beside the mast.
            middle = colours(g, 140, 340, 90, 150)
            for name, x in (("left", 0), ("right", 440)):
                strange = sum(n for c, n in colours(g, x, x + 40, 90, 150).items() if c not in middle)
                if strange > 0.05:
                    wrong.append(f"{name} edge: {strange:.0%} of it has colours that sky and sea do not have")
        else:
            g.warp(33, 1)
            g.run(300)
            left, right = colours(g, 20, 60, 130, 200), colours(g, 415, 455, 130, 200)
            strange = sum(n for c, n in right.items() if c not in left)
            if strange > 0.05:
                wrong.append(f"right of the lighthouse {strange:.0%} of the jungle has colours that the jungle on its left does not have")
    return wrong
