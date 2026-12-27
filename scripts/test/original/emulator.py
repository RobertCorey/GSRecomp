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


class Cable:
    """Two originals with a cable between them: .left has The Broken Seal, .right The Lost Age. Frames always run on both; what one of
    them is told to press, the other does without."""
    def __init__(self, left_save, right_save=None):
        self.left = OnCable(left_save)
        self.right = OnCableLostAge(right_save)
        for side, who in (self.left, 0), (self.right, 1):
            side.cable, side.who = self, who
        for _ in range(3):
            port = game.free_port()
            with open(self.left.log_path, "w") as log:
                p = subprocess.Popen([PROGRAM, str(port), game.ROM["tbs"], self.left.save_path, game.ROM["tla"], self.right.save_path], stdout=log, stderr=log)
            game.running.add(p)
            self.left.p = self.right.p = p
            self.left.port = port
            if self.left.connect():
                break
        else:
            raise RuntimeError("the emulator did not start: " + self.left.log()[-600:])
        self.right.s = self.left.s
        self.left.f = self.right.f = self.left.s.makefile("r")
        self.left.timer = threading.Timer(game.LIMIT, self.left.stop_late)
        self.left.timer.daemon = True
        self.left.timer.start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.left.kill()


class PluggedIn(Console):
    def __init__(self, save=None):
        self.view, self.save, self.steps, self.last, self.timed_out, self.timer = "240x160", save, [], None, False, None
        self.dir = tempfile.mkdtemp(dir=os.path.join(game.WORK, "run"))
        self.save_path, self.log_path = os.path.join(self.dir, "game.sav"), os.path.join(self.dir, "log.txt")
        if save:
            shutil.copy(save, self.save_path)

    def c(self, **k):
        if k["cmd"] == "run_frames" and self.who:
            k["keyinput2"], k["keyinput"] = k["keyinput"], 0x3FF
        return super().c(**k, who=self.who)


class OnCable(PluggedIn, game.Game):
    pass


class OnCableLostAge(PluggedIn, game.LostAge):
    pass


class Original(Console, game.Game):
    pass


class OriginalLostAge(Console, game.LostAge):
    pass
