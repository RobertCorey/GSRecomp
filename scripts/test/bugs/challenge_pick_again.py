"""Both games, New Game: after the heroes of a Challenge run were picked, B on the last choices went back to the picks with the list still
full. A on the hero did nothing, and A on another one made a Solo run of two, from which A never led on (The Lost Age, where eight can be
picked, wrote past the end of the list)."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    """Solo, the second hero, B, then the third hero instead: the game must begin with the third alone."""
    questions = "ST A D A A ST D A D A" if G is Game else "ST A D A R A A A ST D A D A"
    last = "D A ST A" if G is Game else "A ST A"            # skip the opening, Continue, no autosave
    with G(view) as g:
        g.run(700)
        for key in questions.split():
            g.tap(key, 60, 6)
        g.shot("last choices")
        for key in ("B", "D", "A"):
            g.tap(key, 60, 6)
        g.shot("picked again")
        for key in last.split():
            g.tap(key, 60, 6)
        g.run(500)
        g.shot("begun")
        if g.room() != 2:                                   # the world map
            return ["after going back to the picks the new game does not begin"]
        alive = [i for i in g.members() if g.unit(i)["hp"] > 0]
        third = 2 if G is Game else 6                       # Ivan; Sheba
        return [] if alive == [third] else [f"picked hero {third} alone, but heroes {alive} are up"]
