"""Both games: when the game could not start, because a file it was told to play from is missing, it said so and then crashed as
well: it ended while its own threads were still running."""
import os
import subprocess
import tempfile

import game
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    folder = tempfile.mkdtemp(dir=os.path.join(game.WORK, "run"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
    env.update(GBARECOMP_INPUT_REPLAY="no such file", GBARECOMP_LOG_DIR=folder, GBARECOMP_CONTROLS_DIR=folder,
               GBARECOMP_HEAL_CACHE=os.path.join(folder, "heal"), SDL_AUDIODRIVER="dummy", SDL_MAC_BACKGROUND_APP="1")
    done = subprocess.run([game.EXE[G.which], "--no-window", "--frames", "5", "--rom", game.ROM[G.which], "--save-path",
                           os.path.join(folder, "game.sav")], cwd=folder, env=env, capture_output=True, text=True, errors="replace",
                          stdin=subprocess.DEVNULL, timeout=game.LIMIT)
    if "could not open input trace" not in done.stderr:
        return ["it did not say that the file is missing: " + done.stderr[-300:]]
    return [] if done.returncode == 1 else [f"it said that the file is missing, then crashed (exit {done.returncode})"]
