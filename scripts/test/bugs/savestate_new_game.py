"""Both games: a savestate made while one of the New Game questions was open (the names, Difficulty, Randomize, Challenge, the last
choices) stood still on the title picture when it was loaded, whatever was pressed: nothing said where the game went on."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    """Each state, loaded in a newly started game, must ask again and lead to the same new game."""
    if G is Game:
        # Presses up to the state, and those that answer the rest after it is loaded: names No, Normal, nothing random, whole party,
        # skip the prologue.
        rest = "D A A ST A D A ST A".split()
        points = {"names": (["ST", "A"], rest), "difficulty": ("ST A D A".split(), rest[2:]), "last choices": ("ST A D A A ST A D".split(), rest[2:])}
    else:
        rest = "D A R A A A ST A A ST A".split()
        points = {"names": (["ST", "A"], rest), "difficulty": ("ST A D A R A A".split(), rest[5:]), "last choices": ("ST A D A R A A A ST A".split(), rest[5:])}
    wrong = []
    with G(view) as g:
        for name, (before, after) in points.items():
            with G(view) as made:
                made.run(700)
                for key in before:
                    made.tap(key, 60, 6)
                state = made.dir + "/question.state"
                made.store(state)
                made.shot("asked " + name)
                g.load(state)
            g.run(30)
            g.shot("loaded " + name)
            for key in after:
                g.tap(key, 60, 6)
            g.run(500)
            if g.room() != 2:                                  # the world map
                wrong.append(f"state made at the question about the {name}: the new game does not begin")
    return wrong
