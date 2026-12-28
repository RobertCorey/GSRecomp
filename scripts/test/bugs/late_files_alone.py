"""Both games: who had only saved in files 4 to 9 had a .sav4-9 and no .sav. The Lost Age looks for a .sav when it searches for a Broken Seal
save to import, and so does the launcher, so that save was not offered. Now a .sav is always beside it, also for an old .sav4-9."""
import os

from bugs.savestate_keeps_files import files, save
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(True)
        g.tap("SE", 60)
        g.tap("B", 60)
        save(g, 3)                                          # file 4
        g.run(200)
        path = g.save_path
    first = files(G, path)
    if list(first) != [4]:
        return [f"the save is not in file 4 alone, so this shows nothing: {first}"]
    if not os.path.exists(path):
        wrong.append("a save in file 4 makes no .sav")
    else:
        os.remove(path)
    with G(view, save=path) as g:                           # as an earlier version left it
        g.run(400)
        path = g.save_path
    if not os.path.exists(path) or os.path.getsize(path) != 0x10000:
        wrong.append("a .sav4-9 alone, from an earlier version: the game makes no .sav")
    if files(G, path) != first:
        wrong.append(f"a .sav4-9 alone: the files were {first} and are {files(G, path)}")
    return wrong
