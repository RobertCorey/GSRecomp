"""Both games: each direction and each button by itself. With LEFT dead, twenty other checks still passed: walking the other way round or not
at all looked right to them. Here the game must notice exactly the button that is down, and do what that button is for."""
import game
from game import Game, LostAge
from hands import HELD

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(True)
        g.tap("SE", 60)
        g.tap("B", 120)
        field, menu, start = g.dir + "/field.state", g.dir + "/menu.state", g.hero()
        g.store(field)
        g.tap("ST", 70)
        g.store(menu)
        if g.mode() != "menu":
            wrong.append("START does not open the menu")

        def hold(state, key):
            """What the game notices, how far the hero has come (None: through a door) and the mode, with the key held for 40 pictures."""
            g.load(state)
            g.run(40, key)
            held, at, mode = g.u16(HELD[g.which]) & 0x3FF, g.hero(), g.mode()
            g.run(20)
            if held != (game.KEYS[key] if key else 0):
                wrong.append(f"{key or 'no button'} held: the game notices {held:#x}")
            if g.u16(HELD[g.which]) & 0x3FF:
                wrong.append(f"{key or 'no button'} let go: the game still notices it")
            return at and (at[0] - start[0], at[1] - start[1]), mode

        far = 12
        walks = dict(L=lambda x, y: x < -far, R=lambda x, y: x > far, U=lambda x, y: y < -far, D=lambda x, y: y > 0 and abs(x) < far)
        for key in ("", *game.KEYS):
            moved, mode = hold(field, key)
            if key in walks:
                # Up, The Broken Seal: straight into the village.
                good = walks[key](*moved) if moved else key == "U" and g.which == "tbs"
            else:                                           # L and R ask for the Psynergy they are set to
                good = moved == (0, 0) and mode == dict(A="menu", SE="menu", ST="menu", LB="busy", RB="busy").get(key, "free")
            if not good:
                wrong.append(f"{key or 'no button'} on the map: the hero moves by {moved}, then {mode}")
        for key in ("", *game.KEYS):                        # B and START close the menu, nothing else does
            _, mode = hold(menu, key)
            if mode != ("free" if key in ("B", "ST") else "menu"):
                wrong.append(f"{key or 'no button'} in the menu: then {mode}")
        looks = {}
        for key in ("", "U", "D", "A"):                     # the cursor goes up, goes down, chooses
            hold(menu, key)
            looks.setdefault(g.picture()[2], []).append(key or "no button")
        wrong += [f"in the menu the picture is the same after {' and '.join(k)}" for k in looks.values() if len(k) > 1]
        wrong += g.complaints()
    return wrong
