"""Both games: a savestate made with Custom Battle's list of opponents open could not be played on. The list was gone when the state
was loaded, and the Yes/No menu under it stayed blind to every button."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
OPTIONS = {"CustomBattle": 1}
ROOM = {Game: 190, LostAge: 312}                      # the Battle Arena's hall


def panel(g):
    """The list's part of the 240x160 picture."""
    w, h, rgb = g.picture()
    return b"".join(rgb[(y * w + 14) * 3:(y * w + 134) * 3] for y in range(62, 130))


def check(G, view, mark):
    """After the load, No must end the talk, and Yes must bring the list of opponents back."""
    with G(view, options=OPTIONS) as g:
        g.new_game(True)
        g.run(100)
        g.warp(ROOM[G], 0)
        g.run(300)
        for frames, key in (45, "D"), (64, "L"), (40, "U"):          # round the counter's corner to the receptionist
            g.run(frames, key)
        for _ in range(4):
            g.tap("A", 90, 6)
        g.shot("list open")
        listed = panel(g)
        state = g.dir + "/list.state"
        g.store(state)
    wrong = []
    with G(view, options=OPTIONS) as g:
        g.run(100)
        g.load(state)
        g.run(60)
        g.shot("loaded")
        for key in "RA":                                             # No
            g.tap(key, 90, 6)
        g.shot("after No")
        for _ in range(3):
            g.tap("B", 90, 6)
        before = g.hero()
        g.run(30, "D")
        if g.hero() == before:                                       # he can walk away
            wrong.append("No does not end the talk with the receptionist")
        g.load(state)
        g.run(60)
        for _ in range(3):
            g.tap("A", 90, 6)
        g.shot("list again")
        if panel(g) != listed:
            wrong.append("Yes does not lead back to the list of opponents")
    return wrong
