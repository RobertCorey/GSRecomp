"""After a fight on the world map the view opens again from a line in the middle. In views wider than the console's it opened only as
wide as the console's picture, a small box in the black, and then jumped to its full size."""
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
        if g.fight() is None:
            return ["the fight did not end"]
        opening = worst = 0
        for _ in range(60):
            g.run(1)
            w, h, rgb = g.picture()
            left = (w - 240) // 2
            half = 0
            for y in range((h - 160) // 2, (h + 160) // 2, 4):
                row = rgb[y * w * 3:(y + 1) * w * 3]
                middle, sides = any(row[left * 3:(left + 240) * 3]), any(row[:left * 3]) and any(row[(left + 240) * 3:])
                half += middle and not sides
                opening += middle and not any(rgb[((h - 160) // 2) * w * 3:((h - 160) // 2 + 1) * w * 3])
            worst = max(worst, half * 4)
        if not opening:
            return ["never saw it open"]
        return [f"{worst} rows are open only as wide as the console's picture"] if worst else []
