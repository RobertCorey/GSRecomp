"""The Lost Age, wide: a savestate made near a room's edge, loaded in a newly started game, showed the room shifted with the
area past its edge, until another room was entered."""
from game import LostAge
from scenes import same_in_new_copy

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")


def check(G, view, mark):
    wrong = []
    for room in (12, 20, 80):
        def enter(g):
            g.new_game()
            g.warp(room, 1)
            g.run(300)
        wrong += same_in_new_copy(G, view, f"room {room}", enter)
    return wrong
