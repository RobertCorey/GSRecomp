"""Both games: given a folder in place of the ROM, the game in Linux crashed instead of saying that it cannot read it. Linux opens a
folder like a file and says it is 2^63 bytes long, and the game asked for that much memory. On a Mac it always passed."""
import os
import subprocess
import tempfile

import build
import game
from full import Skip
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    if build.WINDOWS:                                       # asset_picker.cpp: there it goes on to the ROM it played last, or asks for one
        return [Skip("in Windows the game looks for another ROM by itself, so nothing is refused")]
    folder = tempfile.mkdtemp(dir=os.path.join(game.WORK, "run"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
    env.update(GBARECOMP_LOG_DIR=folder, GBARECOMP_CONTROLS_DIR=folder, GBARECOMP_HEAL_CACHE=os.path.join(folder, "heal"),
               SDL_AUDIODRIVER="dummy", SDL_MAC_BACKGROUND_APP="1")
    done = subprocess.run([game.EXE[G.which], "--no-window", "--frames", "5", "--rom", folder, "--save-path",
                           os.path.join(folder, "game.sav")], cwd=folder, env=env, capture_output=True, text=True, errors="replace",
                          stdin=subprocess.DEVNULL, timeout=game.LIMIT)
    return [] if done.returncode == 1 else [f"a folder as the ROM: exit {done.returncode} " + done.stderr[-300:]]
