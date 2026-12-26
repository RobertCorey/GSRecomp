"""The original ROM on an emulator (mGBA), played like the recompiled game: Original answers what Game answers.

adopt() lets it go on from a savestate of the recompiled game, so the two can be compared from any moment on."""
import os
import shutil
import subprocess
import tempfile
import threading

import game

PROGRAM = ""                                               # set by use() in __init__.py


class Console:
    """What is different from game.Game: how it starts, and adopt()."""
    def __init__(self, save=None):
        self.view, self.save, self.steps, self.last, self.timed_out = "240x160", save, [], None, False
        self.dir = tempfile.mkdtemp(dir=os.path.join(game.WORK, "run"))
        self.save_path, self.log_path = os.path.join(self.dir, "game.sav"), os.path.join(self.dir, "log.txt")
        if save:
            shutil.copy(save, self.save_path)
        self.timer = None
        for _ in range(3):
            self.port = game.free_port()
            with open(self.log_path, "w") as log:
                self.p = subprocess.Popen([PROGRAM, str(self.port), game.ROM[self.which], self.save_path], stdout=log, stderr=log)
            game.running.add(self.p)
            if self.connect():
                break
        else:
            raise RuntimeError("the emulator did not start: " + self.log()[-600:])
        self.f = self.s.makefile("r")
        self.timer = threading.Timer(game.LIMIT, self.stop_late)
        self.timer.daemon = True
        self.timer.start()

    def adopt(self, path):
        """Goes on from a savestate of the recompiled game."""
        self.c(cmd="adopt", path=path)


class Original(Console, game.Game):
    pass


class OriginalLostAge(Console, game.LostAge):
    pass
