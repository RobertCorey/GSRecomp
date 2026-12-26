"""The Lost Age, the summon Daedalus: in views wider than the console's his forest ended in the open, and later his rockets and their
smoke stood still at the left until he was gone."""
from bugs.ulysses_circle import DAEDALUS, summon
from game import LostAge

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")


def check(G, view, mark):
    with G(view) as g:
        if not summon(g, DAEDALUS):
            return ["no fight in two minutes"]
        g.run(250)
        w, h, rgb = g.picture()
        left, top = (w - 240) // 2, (h - 160) // 2

        def pixels(xs, rows, wanted):
            return [sum(wanted(*rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) for y in rows) for x in xs]
        green = pixels(range(w), range(top + 116, top + 134), lambda r, g, b: g > r and g > b)
        bare = sum(n < 6 for n in green)
        if bare > w * .8:
            return ["no forest to look at"]
        g.run(260)
        w, h, rgb = g.picture()
        smoke = sum(pixels(range(left), range(top + 20, top + 96), lambda r, g, b: min(r, g, b) > 200))
        return ([f"no forest in {bare} of {w} columns"] if bare > 2 else []) + \
            ([f"{smoke} pixels of smoke stand still at the left"] if smoke > 100 else [])
