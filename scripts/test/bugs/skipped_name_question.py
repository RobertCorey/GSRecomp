"""The Lost Age: New Game could go past "Name the other characters?", or open their naming screens after the answer No. Once the code that
calls the naming routine was compiled while playing and the jump between the two was not, the routine ran without the port's part of it."""
import glob
import os
import shutil
import time

import game
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
CALLER = "02008482"                 # in the title's code: calls the naming routine through a jump at 0200A2F8
OTHERS = 0x0200A4F8                 # the title's "name the others too", set by the port when Felix's screen opens


def compiled(cache):
    return [p for p in glob.glob(cache + "/**/*", recursive=True) if os.path.isfile(p)]


def has_caller(files):
    """Its checksum is written last; the source alone is not enough."""
    return any(os.path.basename(p).startswith(CALLER) and p.endswith(".sum") for p in files)


def start(view, cache, shot=None, wait=0):
    """To the answer to Felix's name; whether the others are to be named. Then at most `wait` seconds for the caller to be compiled: that
    goes on beside the game, however long this computer takes for it."""
    with LostAge(view, env={"GBARECOMP_SELFHEAL_RAM": "1", "GBARECOMP_HEAL_CACHE": cache}) as g:
        g.run(700)
        for key in ("ST", "A"):
            g.tap(key, 60, 6)
        if shot:
            g.shot(shot)
        asked = g.read(OTHERS, 1)[0]
        for key in ("D", "A"):
            g.tap(key, 60, 6)
        g.run(300)
        end = time.monotonic() + wait
        while time.monotonic() < end and not has_caller(compiled(cache)):
            g.run(10)
            time.sleep(0.2)
    return asked


def check(G, view, mark):
    """Started with nothing but the caller compiled."""
    cache = os.path.join(game.WORK, "name-question-cache")
    shutil.rmtree(cache, ignore_errors=True)
    for _ in range(6):
        if not start(view, cache, wait=30):
            return ["the question is not asked, with an empty cache"]
        files = compiled(cache)
        if has_caller(files):
            break
    else:
        return ["the caller was not compiled while playing: this test shows nothing"]
    for path in files:
        if not os.path.basename(path).startswith(CALLER):
            game.remove(path)
    return [] if start(view, cache, "after Felix") else ["the question about the other names is not asked"]
