"""While the player picks a target the camera is close, and the party stands behind the menu. In views higher than the console's
their legs showed again below it, cut off, in the black."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("360x240", "480x320")


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        for i in range(120):                                # up is Vale: first walk away from it
            g.run(60, "DLDL"[i] if i < 4 and G is Game else "UD"[i % 2])
            if g.battle():
                break
        else:
            return ["two minutes on the world map without a fight"]
        g.run(400)
        worst = 0
        for _ in range(8):                                  # the opening line, Fight, Attack, the target
            g.tap("A", 60)
            w, h, rgb = g.picture()
            below = rgb[w * 3 * ((h + 160) // 2):]
            worst = max(worst, sum(max(below[i:i + 3]) > 40 for i in range(0, len(below), 3)))
        return [f"{worst} pixels below the menu, where the console's picture has ended"] if worst else []
