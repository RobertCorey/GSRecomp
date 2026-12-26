"""After a battle at a higher battle speed, loading a savestate from before it left the speed sign (">>") on the screen outside
battle, until the game had run as long as it had when the battle was fought."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        state = g.dir + "/before.st"
        g.store(state)
        g.run(30)
        before = g.picture()
        for i in range(120):                                # up is Vale: first walk away from it
            g.run(60, "DLDL"[i] if i < 4 and G is Game else "UD"[i % 2])
            if g.battle():
                break
        else:
            return ["two minutes on the world map without a fight"]
        g.run(300)
        g.tap("SE", 60)                                     # Battle Speed: Fast
        g.load(state)
        g.run(30)
        after = g.picture()
        n = sum(before[2][i:i + 3] != after[2][i:i + 3] for i in range(0, len(before[2]), 3))
        return [f"{n} pixels are not as they were 30 frames after the same savestate, before the battle"] if n else []
