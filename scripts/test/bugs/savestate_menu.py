"""A savestate made with a menu open, loaded in a newly started game: the room or map round the menu was lost, because
the menu had drawn over the console's own copy of it."""
from game import Game, LostAge
from scenes import same_in_new_copy

GAMES, VIEWS = (Game, LostAge), ("360x240", "480x320")


def check(G, view, mark):
    def psynergy_menu(g):
        g.new_game(skip_opening=True)
        g.tap("SE", 60)
        g.tap("A", 60)
    return same_in_new_copy(G, view, "world map", psynergy_menu)
