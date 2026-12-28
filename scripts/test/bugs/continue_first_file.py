"""Both games: after a save into file 4 or later, Continue in a newly started game began at the file at the top of the list as it was
scrolled last (file 2 after file 4). The original begins at the first file. A new game's first Save began there too, on a file in use."""
import struct

from bugs.savestate_keeps_files import files, save
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    current = 0x02002004 if G is Game else 0x020036D0       # the file that is played, -1 for none
    wrong = []
    with G(view) as g:
        g.new_game(True)
        for file in range(1, 5):
            g.poke([(g.COINS, struct.pack("<I", 1000 + file))])     # so that the files can be told apart
            save(g, file > 1)                               # the list opens on the file of the last save
        g.poke([(current, b"\xff\xff")])                    # as in a new game
        save(g, 0)
    have = sorted(files(G, g.save_path))                    # after the end, when all of it is on the disk
    if have != [1, 2, 3, 4, 5]:
        wrong.append(f"a new game's first Save, with files 1 to 4 in use: files {have} on the disk, should be 1 to 5")
    with G(view, save=g.save_path) as again:
        came = again.resume()
        file = again.coins() - 1000 if came else "none"
        again.shot("continued")
    if file != 1:
        wrong.append(f"saved last into file {have[-1]}: Continue begins at file {file}, should be 1")
    return wrong
