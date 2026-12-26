"""The Lost Age, the summon Charon (and Iris): the landscape it brings started over beside the console's picture with a hard seam,
and his flash ended 16 pixels beside it."""
from bugs.ulysses_circle import CHARON, summon
from game import LostAge

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")


def check(G, view, mark):
    with G(view) as g:
        if not summon(g, CHARON):
            return ["no fight in two minutes"]
        def apart(x):
            """How far apart the colours of column x and the one before it are."""
            return sum(abs(rgb[(y * w + x) * 3 + c] - rgb[(y * w + x - 1) * 3 + c]) for y in range(top + 20, top + 130) for c in range(3)) / 330
        bad = []
        for frames, what, seam in (198, "flash", -16), (12, "landscape", 0):
            g.run(frames)
            w, h, rgb = g.picture()
            left, top = (w - 240) // 2, (h - 160) // 2
            near = sum(apart(left + d) for d in (-4, -3, -2, 2, 3, 4)) / 6
            if near < 2 and not seam:
                return ["no landscape to look at"]
            if (here := apart(left + seam)) > 1.5 * near + 8:
                bad.append(f"{what}: colours change by {here:.0f} {-seam} pixels left of the picture, by {near:.0f} around its edge")
        return bad
