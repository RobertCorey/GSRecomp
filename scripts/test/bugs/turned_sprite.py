"""A house in The Broken Seal with somebody behind a turned sprite: its transparent pixels hand their priority to that person, as on
the console. The graphics card's renderer left this out for turned sprites; the plain one draws it right, so they are compared."""
from game import Game

GAMES, VIEWS = (Game,), ("240x160",)
PLAIN = dict(GSR_GPU_FIELD="0", GSR_GPU_FIELD_ONLY="0", GSR_GPU_FIELD_WIDE="0", GSR_HOST_EFFECTS="0")


def check(G, view, mark):
    with G(view) as card, G(view, env=PLAIN) as plain:
        for g in (card, plain):
            g.new_game(skip_opening=True)
            g.warp(21, 1)
            g.run(150)
            g.run(4, "A")
            g.run(37)
            g.run(52, "L")
        wrong, last = [], None
        for _ in range(12):
            w, _, a = card.picture()                        # one frame behind the plain one
            off = [i // 3 for i in range(0, len(a), 3) if max(abs(a[i + k] - last[i + k]) for k in range(3)) > 12] if last else []
            wrong += [off] if off else []
            last = plain.picture()[2]
            for g in (card, plain):
                g.run(1, "L")
        if len(wrong) > 6:
            return [f"{len(wrong)} of 11 pictures differ, the last in {len(wrong[-1])} pixels from {wrong[-1][0] % w, wrong[-1][0] // w}"]
        return []
