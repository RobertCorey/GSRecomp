"""Both games: a savestate loaded while the game was unpacking data could end the program, or have the old data unpacked over the loaded
game. The guard that watches the unpacker (shared_game/unpacker_guard.h) went on watching the unpack from before the load, and took the
loaded game's healthy code for a broken one."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
ROOM = {Game: 190, LostAge: 312}                            # any far room: going there unpacks for about 15 frames
FRAMES = range(14, 34)                                      # of the way there: before, in and after the unpacking
FORCED = {"GSR_UNPACKER_FORCE_FAULT": "1"}                  # breaks every unpack on purpose, for the guard to repair


def memory(g):
    return g.read(0x02000000, 0x40000) + g.read(0x03000000, 0x7E00)    # the rest is the stack


def said(g):
    return [l for l in g.log().splitlines() if l.startswith("[unpacker-guard]") and "test options" not in l]


def after(g, states, first, then):
    """The memory a while after `then` was loaded, `first` frames into the way there; -1: before anything is unpacked."""
    g.load(states[-1])
    g.run(first + 1)
    g.load(states[then])
    g.run(90)
    return memory(g)


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(True)
        g.run(100)
        g.warp(ROOM[G], 0)
        states, busy = {-1: g.dir + "/before.st"}, []       # -1: still in the old room, nothing being unpacked
        g.store(states[-1])
        for i in range(FRAMES[-1] + 1):
            g.run(1)
            if i in FRAMES:
                states[i] = g.dir + f"/{i}.st"
                g.store(states[i])
                r = g.c(cmd="registers")
                if r["r15"] >> 24 == 3 and r["r0"] >> 24 == 8:          # code in work RAM that reads the ROM
                    busy.append(i)
        if len(busy) < 5:
            return [f"only {len(busy)} frames ended while something was unpacked: the check checks nothing"]

        for _ in range(2):                                  # twice: code met for the first time takes another time to run
            right = {j: after(g, states, -1, j) for j in busy}
        for i in busy:
            for j in busy:
                old = len(said(g))
                try:
                    now = after(g, states, i, j)
                except Exception:
                    return wrong + [f"loading the state of frame {j} in frame {i} ended the program: {said(g)[-1:]}"]
                bad, new = sum(a != b for a, b in zip(now, right[j])), said(g)[old:]
                if bad or new:
                    wrong.append(f"loading the state of frame {j} in frame {i}: {bad} bytes of the memory are others {new[:1]}")
                    if len(wrong) > 3:
                        return wrong
    # Real damage after such a load must still be found and repaired.
    with G(view, env=FORCED) as g:
        for _ in range(2):
            right = {j: after(g, states, -1, j) for j in busy[:2]}
        for i, j in (busy[0], busy[1]), (busy[-1], busy[0]):
            old = len(said(g))
            same = after(g, states, i, j) == right[j]
            broken, mended = (sum(t in l for l in said(g)[old:]) for t in ("FORCED FAULT", "redo OK"))
            if not broken or broken != mended or not same:
                wrong.append(f"after a load, {mended} of {broken} broken unpacks were repaired" + ("" if same else ", and the memory is another"))
    return wrong
