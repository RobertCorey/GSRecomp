"""Both games: the saves folder is missing, goes away during play, comes back during play, cannot be written for a while, or the disk is
full. The game goes on and says so; the old save stays whole; the new one is on the disk as soon as it can be."""
import filecmp
import os
import shutil
import signal
import tarfile

import alone
import android
import android_game
import build
import game
from bugs.savestate_brings_files import save as save_at
from bugs.savestate_keeps_files import files, save
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
KEPT = ("game.sav", "game.sav4-9")
REST = 1000000                                              # pictures: until it is stopped


class Disk:
    """The folder with the save of a running game: on this computer, or on the device where the game runs."""
    def __init__(self, a, path):
        self.path, self.folder = path, os.path.dirname(path)
        self.there = android_game.run_folder(self.folder, a.p.pid) if a and build.ON == "android" else None

    def files(self, G):
        try:
            if self.there:
                copy = self.folder + "-copy"
                shutil.rmtree(copy, ignore_errors=True)
                android_game.bring(self.there, copy, "tar cf - $(ls | grep '^game.sav' | grep -v tmp)")
                return files(G, copy + "/game.sav")
            return files(G, self.path)
        except (OSError, tarfile.TarError, build.Failed):   # just being replaced, or not there
            return {}

    def delete(self):
        android.shell(f"rm -rf {self.there}") if self.there else shutil.rmtree(self.folder)

    def block(self):
        """For any user, on every system: a file stands where the folder was."""
        if self.there:
            android.shell(f"mv {self.there} {self.there}-away && touch {self.there}")
        else:
            os.rename(self.folder, self.folder + " away")
            with open(self.folder, "w"):
                pass

    def unblock(self, a):
        """The game stands still meanwhile, where that can be done: it could make the folder anew between the two."""
        if self.there:
            android.shell(f"rm {self.there} && mv {self.there}-away {self.there}")
            return
        if os.name != "nt":
            a.p.send_signal(signal.SIGSTOP)
        try:
            os.remove(self.folder)
            os.rename(self.folder + " away", self.folder)
        finally:
            if os.name != "nt":
                a.p.send_signal(signal.SIGCONT)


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
        more = g.dir + "/more.state"                        # with files 1, 2 and 5
        g.store(more)
        g.load(more)
        more_start = g.run(1)["frame"]
        g.steps = []
        save_at(g, "U", "U")                                # into file 3
        third = [["run", 12000, 0]] + g.steps
    once, n = alone.presses(first, start)
    later_once, _ = alone.presses([["run", 12000, 0]] + first, start)   # time to block the folder first
    twice, m = alone.presses(second, start)
    into_3, _ = alone.presses(third, more_start)
    before = files(G, old)
    if list(before) != [1]:
        return [f"the save to begin with is not there: {before}"]

    def begin(name, keys, frames, there=True, state=state, **more):
        saves = os.path.join(folder, name, "Saves")
        if there is not None:                               # else it is made already
            os.makedirs(saves if there else os.path.dirname(saves))
        if there:
            shutil.copy(old, saves + "/game.sav")
        return saves + "/game.sav", alone.Alone(G.which, os.path.join(folder, name), saves + "/game.sav", state, keys, frames, **more)

    def expect(disk, numbers, what):
        have = disk.files(G)
        if sorted(have) != numbers or "half" in have.values() or have.get(1, before[1]) != before[1]:
            wrong.append(f"{what}: files on the disk {have}, should be {numbers} with file 1 as before ({before[1]})")

    # The folder is not there at the start, and is deleted after the first save.
    path, a = begin("missing", twice, REST, there=False)
    disk = Disk(a, path)
    if disk.there:                                          # a game on a device is started in this folder
        a.until(lambda: "input_replay=" in a.text)
        disk.delete()
    if not a.until(lambda: 2 in disk.files(G)):
        wrong.append("missing folder: no save comes to the disk: " + a.text[-300:])
    else:
        expect(disk, [1, 2], "missing folder")          # file 1 came with the savestate
        disk.delete()
        if not a.until(lambda: 5 in disk.files(G)):
            wrong.append("folder deleted during play: the next save does not come to the disk: " + a.text[-300:])
        else:
            a.until(lambda: 2 in disk.files(G))             # written again: file 5 never lies there alone
            expect(disk, [1, 2, 5], "folder deleted during play")
    a.stop()

    # The folder with the save is not there at the start, like one on a drive that is not connected, and comes back during play. The game
    # knows nothing of that save, so it is kept beside the new one, both of its files. A game on a device is started in this folder, so
    # there it cannot be missing.
    if build.ON != "android":
        path = os.path.join(folder, "later", "Saves", "game.sav")
        os.makedirs(os.path.dirname(path))
        disk = Disk(None, path)
        for name in KEPT:                                   # any content does
            shutil.copy(old, os.path.join(disk.folder, name))
        disk.block()
        _, a = begin("later", twice, REST, there=None)
        if not a.until(lambda: a.text.count("could not create directory") > 2):
            wrong.append("folder comes back: it does not say that it cannot save: " + a.text[-300:])
        disk.unblock(a)
        if not a.until(lambda: {2, 5} <= set(disk.files(G))):
            wrong.append("folder comes back: the saves do not come to the disk: " + a.text[-300:])
        a.stop()
        for name in KEPT:
            kept = [n for n in os.listdir(disk.folder) if n.startswith(name + ".found")]
            if len(kept) != 1 or not filecmp.cmp(os.path.join(disk.folder, kept[0]), old, shallow=False):
                wrong.append(f"folder comes back: the {name} that was in it is not kept once: {kept}")

        # The same with a savestate that has files of its own: they do not replace the companion file that came back.
        path = os.path.join(folder, "older", "Saves", "game.sav")
        os.makedirs(os.path.dirname(path))
        disk = Disk(None, path)
        for name in KEPT:
            shutil.copy(old, os.path.join(disk.folder, name))
        disk.block()
        _, a = begin("older", into_3, REST, there=None, state=more)
        a.until(lambda: "input_replay=" in a.text)
        disk.unblock(a)
        if not a.until(lambda: 3 in disk.files(G)):
            wrong.append("folder comes back, savestate with files: the save does not come to the disk: " + a.text[-300:])
        a.stop()
        if not filecmp.cmp(path + "4-9", old, shallow=False):
            wrong.append("folder comes back: the savestate's files replaced files 4 to 9 that nobody saved")

    # The one that came back cannot be read, so it is neither copied nor replaced. The companion file is written all the same.
    if build.ON != "android" and os.name != "nt" and os.geteuid():
        path = os.path.join(folder, "locked", "Saves", "game.sav")
        os.makedirs(os.path.dirname(path))
        disk = Disk(None, path)
        shutil.copy(old, path)
        os.chmod(path, 0)
        disk.block()
        _, a = begin("locked", twice, REST, there=None)
        a.until(lambda: a.text.count("could not create directory") > 2)
        disk.unblock(a)
        if not a.until(lambda: os.path.exists(path + "4-9")):
            wrong.append("a save that cannot be copied holds up the other file: " + a.text[-300:])
        os.chmod(path, 0o600)
        if not filecmp.cmp(path, old, shallow=False) and not os.path.exists(path + ".found.bak"):
            wrong.append("a save that cannot be copied is replaced")
        if not a.until(lambda: {2, 5} <= set(disk.files(G))):
            wrong.append("a save that can be copied again: the new one does not come to the disk: " + a.text[-300:])
        a.stop()

    # Nothing can be written for a while.
    path, a = begin("blocked", later_once, REST)
    disk = Disk(a, path)
    if not a.until(lambda: "save_loaded" in a.text):        # else it starts without file 1
        wrong.append("blocked: it does not read the save: " + a.text[-300:])
    disk.block()
    if not a.until(lambda: a.text.count("could not create directory") > 2):
        wrong.append("blocked: it does not say that it cannot save: " + a.text[-300:])
    disk.unblock(a)
    expect(disk, [1], "blocked")
    if not a.until(lambda: 2 in disk.files(G)):
        wrong.append("blocked, then free again: the save does not come to the disk: " + a.text[-300:])
    expect(disk, [1, 2], "blocked, then free again")
    a.stop()

    # A full disk: the new file breaks off in the middle.
    if os.name != "nt":
        path, a = begin("full", once, n - start + 200, limit=40000)
        code = a.end()
        if "could not write" not in a.text or code != 1:
            wrong.append(f"full disk: it ends with {code} and says: " + a.text[-300:])
        expect(Disk(None, path), [1], "full disk")          # it has ended: what there was is here
        if [f for f in os.listdir(os.path.dirname(path)) if f.endswith(".tmp")]:
            wrong.append("full disk: half a file is left behind")
    return wrong
