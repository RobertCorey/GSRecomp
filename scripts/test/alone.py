"""A game that nobody holds by the hand: its own main loop, as when a player plays, only without a window. The debug connection of
game.py runs another loop, which writes the save only at the end. Here the presses come from a list made beforehand."""
import os
import subprocess
import threading
import time

import build
import game


def presses(steps, start):
    """The input list for the steps a Game has noted (its .steps), whose first comes at picture number `start`."""
    n, last, out = start, None, ["0,0x3ff"]
    for step in steps:
        if step[0] != "run":
            raise ValueError(f"only presses can be played again, not {step[0]}")
        if step[2] != last:
            last = step[2]
            out.append(f"{n},0x{0x3FF & ~last:03x}")
        n += step[1]
    return "\n".join(out) + "\n", n


class Alone:
    """The game, from a savestate. .text is what it has said so far."""
    def __init__(self, which, folder, save, state, keys, frames, limit=None, args=(), env=None):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "keys.txt"), "w") as f:
            f.write(keys)
        e = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
        e.update(GBARECOMP_INPUT_REPLAY=os.path.join(folder, "keys.txt"), GBARECOMP_LOG_DIR=folder, GBARECOMP_CONTROLS_DIR=folder,
                 GBARECOMP_STATE_BASE=os.path.join(folder, "state"), GBARECOMP_HEAL_CACHE=os.path.join(folder, "heal"),
                 GBARECOMP_HANG_WATCHDOG="0", SDL_AUDIODRIVER="dummy", SDL_MAC_BACKGROUND_APP="1")
        e.update(env or {})
        if limit and build.ON == "android":
            e["GSR_TEST_FILE_LIMIT"], limit = str(limit), None     # there, not for the program here that stands for the game

        def small_disk():                                   # no file may grow beyond this: a write fails in the middle, as on a full disk
            import resource
            import signal
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
        exe = game.EXE[which]
        self.p = subprocess.Popen([os.path.join(folder, os.path.basename(exe)), "--no-window", "--frames", str(frames), "--rom", game.ROM[which],
                                   "--save-path", save, "--load-state", state, *args], executable=exe, cwd=folder, env=e, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", restore_signals=not limit,
                                  **(dict(preexec_fn=small_disk) if limit else {}))
        game.running.add(self.p)
        self.text = ""
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.p.stdout:
            self.text += line

    def until(self, test, seconds=None):
        """Waits until test() is true or the game has ended. What it prints can come late: ask the disk where that is possible."""
        end = time.time() + (seconds or game.LIMIT)
        while not test():
            if self.p.poll() is not None or time.time() > end:
                self.reader.join(5)
                return test()
            time.sleep(0.05)
        return True

    def end(self):
        """Its exit code when it has played all its pictures."""
        try:
            return self.p.wait(game.LIMIT)
        finally:
            self.stop()

    def stop(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        self.reader.join(5)
        game.running.discard(self.p)
