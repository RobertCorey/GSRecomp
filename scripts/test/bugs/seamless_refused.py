"""The Broken Seal: Seamless Mode took No to "OK to save over this file?" at the end of the game for a finished save and went on to The
Lost Age, which then found no Clear Data or an older one. And once the ending's save was refused, the next ordinary save, hours later
or in another file, ended the game in the same way."""
import seamless
from game import Game

GAMES, VIEWS = (Game,), ("240x160",)
# The answers from "Save your adventure?" on. The list opens on file 1, which holds a save; the question about it opens on No.
REFUSED = {"No to \"OK to save over this file?\"": "A A A A A", "No to \"Save your adventure?\"": "D A"}


def check(G, view, mark):
    wrong = []
    for how, keys in REFUSED.items():
        with G(view, options=seamless.ON) as g:
            g.new_game(True)
            g.run(60)
            seamless.save_by_menu(g)
            if not seamless.to_the_end(g):
                g.shot("no end")
                return ["the end of the game did not lead to its save screen"]
            for k in keys.split()[:-1]:
                g.tap(k, 100)
            g.shot(how)
            code = seamless.left(g, 60, keys.split()[-1])
            code = seamless.left(g, 600) if code is None else code
            if code is None:
                if not seamless.title_and_continue(g):
                    g.shot("not continued")
                    wrong.append(f"{how}: the game does not come to its title and Continue")
                    continue
                g.shot("continued")
                try:
                    seamless.save_by_menu(g)
                    g.run(300)
                except RuntimeError:
                    g.close()
                    wrong.append(f"{how}: the next ordinary save ended the game with code {g.p.returncode} for The Lost Age")
                    continue
        saved = seamless.files(g.save_path).get(1)         # written when the game was closed
        if code is not None:
            wrong.append(f"{how}: the game ended with code {code} for The Lost Age, and file 1 is "
                         + ("Clear Data" if saved and seamless.is_clear_data(saved) else "no Clear Data"))
        elif seamless.times_saved(saved) != 2 or seamless.is_clear_data(saved):
            wrong.append(f"{how}: file 1 was saved {seamless.times_saved(saved)} times, not before the end and once after it")
    return wrong
