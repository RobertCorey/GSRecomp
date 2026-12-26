"""Both games: a savestate loaded while the Save menu was open on the Autosave's row, where A does nothing, left A dead in the
field too. One made in that menu and loaded in a newly started game let A save over the Autosave, and showed no scrollbar."""
import struct

from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    keys = 0x03001150 if G is LostAge else 0x03001AE8       # the buttons as the game has them

    def a_works(g):
        g.run(4, "A")
        return bool(struct.unpack("<I", g.read(keys, 4))[0] & 1)
    wrong = []
    with G(view) as g:
        g.new_game(True)
        g.run(60)
        field, menu = g.dir + "/field.state", g.dir + "/menu.state"
        g.store(field)
        for key in ("ST", "A", "U"):                        # Save your quest; from the first empty file up to the Autosave
            g.tap(key, 70)
        g.store(menu)
        before = g.picture()[2]
        g.shot("menu")
        if a_works(g):
            return ["A works on the Autosave's row, or the Save menu did not open"]
        g.run(10)
        g.load(field)
        g.run(10)
        if not a_works(g):
            wrong.append("loaded in the field from the Save menu: A does nothing")
    with G(view) as g:                                      # as after starting the game again
        g.run(60)
        g.load(menu)
        g.run(1)

        def box(rgb):                                       # the rows below, and the scrollbar; the sign and the chosen row move
            return [rgb[(y * 240 + x) * 3:(y * 240 + x) * 3 + 3] for y in range(20, 70) for x in range(12, 230) if y > 38 or x > 224]
        g.shot("menu-loaded")
        if sum(a != b for a, b in zip(box(before), box(g.picture()[2]))) > 20:
            wrong.append("loaded in the Save menu: the box does not look as it did")
        g.run(4)
        if a_works(g):
            wrong.append("loaded in the Save menu: A works on the Autosave's row")
    return wrong
