"""The Lost Age: a savestate loaded while the list of Golden Sun saves was open left the list over the whole screen for good. And a
savestate made with the list open, loaded in a newly started game, showed the original's "Transfer Method" and no key did anything."""
import os

import game
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)


def check(G, view, mark):
    def covered(g):
        """How much of the picture is the plain blue of a window: the list covers nearly all of it."""
        w, h, p = g.picture()
        dots = [p[i:i + 3] for i in range(0, len(p), 3)]
        return dots.count(dots[10 * w + 12]) > w * h * 0.75
    wrong = []
    none = os.path.join(game.WORK, "no-clear-data.sav")
    with open(none, "wb") as f:
        f.write(bytes(65536))
    env = {"TLA_GS_SAVE_TEST_FILE": none}
    with G(view, env=env) as g:
        field, listed = g.dir + "/field.state", g.dir + "/list.state"
        g.new_game()
        g.store(field)
        with G(view, env=env) as other:
            other.run(700)
            for key in "ST A D A A".split():                # New Game, the name, others' names: No, "Load a Golden Sun save file?"
                other.tap(key, 90, 6)
            other.shot("list")
            if not covered(other):
                return ["the list of Golden Sun saves did not open"]
            other.store(listed)
            other.load(field)
            other.run(60)
            other.shot("field")
            if covered(other):
                wrong.append("a state from the field, loaded with the list open: the list stays over the game")
        with G(view, env=env) as fresh:
            fresh.run(60)
            fresh.load(listed)
            fresh.run(60)
            fresh.shot("list-again")
            before = fresh.picture()[2]
            for key in "BB":
                fresh.tap(key, 90, 6)
            fresh.shot("after-B")
            after = fresh.picture()[2]
            if sum(a != b for a, b in zip(before, after)) < 3000:
                wrong.append("a state made with the list open, loaded in a new game: B does nothing")
    return wrong
