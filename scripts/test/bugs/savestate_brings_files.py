"""Both games: with the save files gone, or without a save in them, a savestate still held every file, and the game showed them. The next save
put only its own file on the disk, so the others were lost when the game closed. Now a disk without any save takes them all with that save."""
import os

from bugs.savestate_keeps_files import AUTO, GAMES, VIEWS, elsewhere, files

__all__ = ["GAMES", "VIEWS", "check"]


def save(g, *rows):
    """The Save menu, from the row it opens at; five times B leaves it."""
    for key in ("ST", "A", *rows):
        g.tap(key, 70, 5)
    g.run(305, "A")
    for key in "BBBBB":
        g.tap(key, 50, 5)


def check(G, view, mark):
    wrong, options = [], {"Autosave": 1}
    with G(view, options=options) as g:
        g.new_game(True)
        g.tap("SE", 60)
        g.tap("B", 60)
        for rows in "", "D", "DD":                          # files 1, 2 and 4, each counted from the one before
            save(g, *rows)
        elsewhere(g)                                        # and the Autosave
        g.run(120)
        state = g.dir + "/all.state"
        g.store(state)
    want = files(G, g.save_path)
    if set(want) != {1, 2, 4, AUTO} or "half" in want.values():
        return [f"the files to begin with are not there: {want}"]

    def play(what, then, file, start=None):
        with G(view, save=start, options=options) as h:
            h.run(60)
            h.load(state)
            h.run(60)
            then(h)
            h.run(120)
            wrong.extend(h.complaints())
        have = files(G, h.save_path)
        lost = [f for f in want if f != file and have.get(f) != want[f]]
        if lost:
            wrong.append(f"{what}: file {', '.join(map(str, lost))} of the savestate is not on the disk")
        if have.get(file) in (None, "half", want.get(file)):
            wrong.append(f"{what}: file {file} was not saved")
        return h.save_path

    play("no save files, then a save in file 3", lambda h: save(h, "U"), 3)
    end = play("no save files, then the Autosave", elsewhere, AUTO)
    with G(view, save=end) as k:                            # and the game itself takes them
        if not k.resume():
            wrong.append("the game does not continue from the files")

    # A first visit without a save, which may leave files that hold none; a savestate only looked at brings nothing to the disk.
    with G(view, options=options) as h:
        h.run(700)
        h.load(state)
        h.run(60)
    if files(G, h.save_path):
        wrong.append(f"a savestate only loaded put files on the disk: {files(G, h.save_path)}")
    if os.path.exists(h.save_path):
        play("save files without a save, then a save in file 3", lambda h: save(h, "U"), 3, h.save_path)
    return wrong
