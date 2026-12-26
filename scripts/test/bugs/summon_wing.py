"""The Lost Age: in views wider than the console's, a rule against smoke that stood still beside the console's picture also hid the
wing of Eclipse's dragon there and a piece out of the neck of Azul."""
from bugs.ulysses_circle import DJINN, summon
from game import LostAge

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")
ECLIPSE = 22
DJINN[ECLIPSE] = (0, 2, 0, 3)


def check(G, view, mark):
    seen = cut = 0
    with G(view) as g:
        if not summon(g, ECLIPSE):
            return ["no fight in two minutes"]
        g.run(160)
        for _ in range(40):                                 # until the dragon has breathed in
            g.run(2)
            w, h, rgb = g.picture()

            def gold(x):
                n = 0
                for y in range(h // 2 - 50, h // 2 + 50):
                    r, green, b = rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]
                    n += r > 130 and r > b + 50 and r > green
                return n
            if gold(w // 2) > 15 and gold(w // 2 + 119) > 20:
                seen += 1
                cut += gold(w // 2 + 131) < 45
    if seen < 20:
        return [f"saw the wing in {seen} pictures only"]
    return [f"the dragon's wing is cut off in {cut} of {seen} pictures"] if cut else []
