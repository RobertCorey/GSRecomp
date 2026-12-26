"""When a hit's sparks were gone, the arena went black to the left and right of the console's picture for a moment. In every fight."""
from game import BATTLE, Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("360x240", "480x320")


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.strengthen()
        if g.which == "tbs":
            g.warp(BATTLE, 5)
        for i in range(400):
            g.run(16, "UD"[i // 4 % 2] if g.which == "tla" else "")
            if g.battle():
                break
        g.run(400)
        seen = black = 0
        for i in range(1100):
            g.run(1, "A" if i % 40 < 5 else "")
            w, h, rgb = g.picture()
            top = (h - 160) // 2 + 24
            lit = [[max(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) >= 8 for x in (4, 20, w // 2 - 20, w // 2, w // 2 + 20)]
                   for y in range(top, top + 100, 4)]
            middle = sum(any(row[2:]) for row in lit) > 20
            seen += middle
            black += middle and not any(row[0] or row[1] for row in lit)
        if seen < 300:
            return [f"saw the arena in {seen} frames only"]
        return [f"{black} frames with the arena black beside the console's picture"] if black else []
