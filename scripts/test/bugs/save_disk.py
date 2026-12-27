"""Both games: the saves folder is missing, goes away during play, comes back during play, cannot be written for a while, or the disk is
full. The game goes on and says so; the old save stays whole; the new one is on the disk as soon as it can be."""
import os
import shutil

import alone
import game
from bugs.savestate_keeps_files import files, save
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
REST = 1000000                                              # pictures: until it is stopped


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(True)
        g.tap("SE", 60)
        g.tap("B", 60)
        state, old = g.dir + "/start.state", g.dir + "/old.sav"
        save(g, 0)
        g.store(state)
        g.load(state)                                       # which writes the save first: file 1
        shutil.copy(g.save_path, old)
        start = g.run(1)["frame"]
        g.steps = []
        save(g, 1)                                          # into file 2
        first = g.steps
        g.steps = []
        g.run(60)
        save(g, 3)                                          # file 5, in the companion file
        second = first + [["run", 12000, 0]] + g.steps      # time to delete the folder in between
        folder = g.dir
    once, n = alone.presses(first, start)
    twice, m = alone.presses(second, start)
    before = files(G, old)
    if list(before) != [1]:
        return [f"the save to begin with is not there: {before}"]

    def away(saves):                                        # for any user, on every system: a file stands in its place
        os.rename(saves, saves + " away")
        with open(saves, "w"):
            pass

    def back(saves):
        os.remove(saves)
        os.rename(saves + " away", saves)

    def begin(name, keys, frames, there=True, **more):
        saves = os.path.join(folder, name, "Saves")
        os.makedirs(saves if there else os.path.dirname(saves))
        if there:
            shutil.copy(old, saves + "/game.sav")
        if there == "later":
            away(saves)
        return saves + "/game.sav", alone.Alone(G.which, os.path.join(folder, name), saves + "/game.sav", state, keys, frames, **more)

    def on_disk(path):
        try:
            return files(G, path)
        except OSError:                                     # just being replaced
            return {}

    def expect(path, numbers, what):
        have = on_disk(path)
        if sorted(have) != numbers or "half" in have.values() or have.get(1, before[1]) != before[1]:
            wrong.append(f"{what}: files on the disk {have}, should be {numbers} with file 1 as before ({before[1]})")

    # The folder is not there at the start, and is deleted after the first save.
    path, a = begin("missing", twice, REST, there=False)
    if not a.until(lambda: 2 in on_disk(path)):
        wrong.append("missing folder: no save comes to the disk: " + a.text[-300:])
    else:
        expect(path, [2], "missing folder")
        shutil.rmtree(os.path.dirname(path))
        if not a.until(lambda: 5 in on_disk(path)):
            wrong.append("folder deleted during play: the next save does not come to the disk: " + a.text[-300:])
        else:
            expect(path, [5], "folder deleted during play")
    a.stop()

    # The folder with the save is not there at the start, like one on a drive that is not connected, and comes back during play. The game
    # knows nothing of that save, so it is kept beside the new one, both of its files.
    path, a = begin("later", twice, REST, there="later")
    shutil.copy(old, os.path.dirname(path) + " away/game.sav4-9")   # any content does
    if not a.until(lambda: a.text.count("could not create directory") > 2):
        wrong.append("folder comes back: it does not say that it cannot save: " + a.text[-300:])
    back(os.path.dirname(path))
    if not a.until(lambda: 2 in on_disk(path) and 5 in on_disk(path)):
        wrong.append("folder comes back: the saves do not come to the disk: " + a.text[-300:])
    a.stop()
    with open(old, "rb") as f:
        first_save = f.read()
    for name in ("game.sav", "game.sav4-9"):
        kept = [n for n in os.listdir(os.path.dirname(path)) if n.startswith(name + ".found")]
        if len(kept) != 1 or open(os.path.join(os.path.dirname(path), kept[0]), "rb").read() != first_save:
            wrong.append(f"folder comes back: the {name} that was in it is not kept once: {kept}")

    # Nothing can be written for a while.
    path, a = begin("blocked", once, REST)
    saves = os.path.dirname(path)
    if not a.until(lambda: "save_loaded" in a.text):        # else it starts without file 1
        wrong.append("blocked: it does not read the save: " + a.text[-300:])
    away(saves)
    if not a.until(lambda: a.text.count("could not create directory") > 2):
        wrong.append("blocked: it does not say that it cannot save: " + a.text[-300:])
    back(saves)
    expect(path, [1], "blocked")
    if not a.until(lambda: 2 in on_disk(path)):
        wrong.append("blocked, then free again: the save does not come to the disk: " + a.text[-300:])
    expect(path, [1, 2], "blocked, then free again")
    a.stop()

    # A full disk: the new file breaks off in the middle.
    if os.name != "nt":
        path, a = begin("full", once, n - start + 200, limit=40000)
        code = a.end()
        if "could not write" not in a.text or code != 1:
            wrong.append(f"full disk: it ends with {code} and says: " + a.text[-300:])
        expect(path, [1], "full disk")
        if [f for f in os.listdir(os.path.dirname(path)) if f.endswith(".tmp")]:
            wrong.append("full disk: half a file is left behind")
    return wrong
