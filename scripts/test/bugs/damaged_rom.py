"""Both games: a ROM that is not whole, or not this game's, is refused in words before anything of it runs, and no save file is made."""
import os
import shutil
import subprocess
import tempfile

import build
import game
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    with open(game.ROM[G.which], "rb") as f:
        good = f.read()
    at = len(good) // 2
    roms = {"one byte short": good[:-1], "half of it": good[:at], "only its first bytes": good[:192], "empty": b"", "longer": good + bytes(4096),
            "one byte wrong": good[:at] + bytes([good[at] ^ 1]) + good[at + 1:], "only zeros": bytes(len(good)), "the other game's":
            good[:0xAC] + (b"AGF" if G.which == "tbs" else b"AGS") + good[0xAF:]}
    if build.WINDOWS:
        del roms["empty"]                                   # asset_picker.cpp: there it opens a window that asks for the ROM, and waits
    wrong = []
    for what, data in roms.items():
        folder = tempfile.mkdtemp(dir=os.path.join(game.WORK, "run"))
        rom, save = os.path.join(folder, "rom.gba"), os.path.join(folder, "game.sav")
        with open(rom, "wb") as f:
            f.write(data)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
        env.update(GBARECOMP_LOG_DIR=folder, GBARECOMP_CONTROLS_DIR=folder, GBARECOMP_HEAL_CACHE=os.path.join(folder, "heal"), SDL_AUDIODRIVER="dummy",
                   SDL_MAC_BACKGROUND_APP="1")
        done = subprocess.run([game.EXE[G.which], "--no-window", "--frames", "5", "--rom", rom, "--save-path", save], cwd=folder, env=env,
                              capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=game.LIMIT)
        if done.returncode != 1 or "ROM" not in done.stderr:
            wrong.append(f"{what}: exit {done.returncode} " + done.stderr[-200:])
        if os.path.exists(save):
            wrong.append(f"{what}: a save file is made")
        shutil.rmtree(folder, ignore_errors=True)
    return wrong
