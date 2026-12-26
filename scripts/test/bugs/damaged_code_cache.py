"""The Lost Age: a library in the cache of compiled code that was damaged, or half written when the power went, ended the program at
every start (Linux: any half-written one; macOS: one whose pages do not match its signature), and was never made again."""
import glob
import os
import shutil

import game
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)


def play(view, cache):
    """A little of the world map, whose code is partly compiled while playing."""
    with LostAge(view, env={"GBARECOMP_SELFHEAL_RAM": "1", "GBARECOMP_HEAL_CACHE": cache}) as g:
        g.new_game()
        g.run(300, "D")
        return g.room()


def libraries(cache):
    return [p for end in ("so", "dll") for p in glob.glob(cache + "/**/*." + end, recursive=True)]


def check(G, view, mark):
    """Half of them cut short, half with other bytes in them: the game must start, play, and replace those it needs."""
    cache = os.path.join(game.WORK, "code-cache")
    shutil.rmtree(cache, ignore_errors=True)
    room = play(view, cache)
    damaged = {}
    for i, path in enumerate(sorted(libraries(cache))):
        with open(path, "rb") as f:
            data = bytearray(f.read())
        if i % 2:
            data = data[:len(data) // 2]
        else:
            for at in range(len(data) // 4, len(data) * 3 // 4, 97):
                data[at] ^= 0x55
        game.remove(path)
        with open(path, "wb") as f:
            f.write(data)
        damaged[path] = bytes(data)
    if not damaged:
        return ["nothing was compiled while playing: this test shows nothing"]
    try:
        if play(view, cache) != room:
            return ["with damaged libraries the game does not reach the same room"]
    except RuntimeError as e:
        return ["with damaged libraries the game does not run: " + str(e)[:80]]
    again = 0
    for path, data in damaged.items():
        if os.path.exists(path):
            with open(path, "rb") as f:
                again += f.read() != data
    return [] if again else [f"none of {len(damaged)} damaged libraries was made again"]
