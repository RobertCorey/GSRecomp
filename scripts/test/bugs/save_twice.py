"""Both games: saving twice in one session. The routine that writes the save runs from work RAM and is compiled while playing; a loop in it,
half compiled, once ended The Lost Age at the second save (Linux)."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    with G(view, env={"GBARECOMP_SELFHEAL_RAM": "1"}) as g:
        g.new_game(True)
        g.run(60)
        for n in range(3):
            for key in ["ST", "A"] + ["D"] * n + ["A"]:       # into file 1, 2, 3
                g.tap(key, 90, 5)
            g.run(400)
            g.shot(f"saved {n}")
            for key in "A B B B B B".split():
                g.tap(key, 60, 5)
        if not g.hero():
            return ["after three saves the game does not go on"]
    return []
