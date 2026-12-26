"""Both games: whoever chose fewer than six opponents for a Custom Battle was told "The link was disconnected." The receptionist's own
No, which answers our question "Add another opponent?", means waiting for a second player on a cable, and the game missed him."""
import modes
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
LOST = 0x205                                                # the game's flag: say that the link was disconnected


def check(G, view, mark):
    with G(view, options={"CustomBattle": 1}) as g:
        modes.to_receptionist(g)
        modes.choose_one(g)
        wrong = []
        if "1 opponents chosen" not in g.log() or not g.flag(0x173):
            wrong.append("no opponent was chosen: this test shows nothing")
        if g.flag(LOST):
            g.tap("A", 200)
            g.shot("link")
            wrong.append("after one opponent was chosen, the receptionist says that the link was disconnected")
        return wrong
