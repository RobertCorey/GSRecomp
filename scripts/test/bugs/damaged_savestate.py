"""Both games: a damaged savestate must be refused and the game go on. One with impossible numbers in its sound part was loaded,
and the game stood still for good at the next sound. One with an impossible place on the screen was loaded too."""
import struct

from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
# Section, place in it, value: channel 2 on with a period of 0, a sample that lasts forever, a dot past the line's end.
DAMAGE = {"sound period": [("AUD0", 36, "<B", 1), ("AUD0", 44, "<H", 2048)], "sound rate": [("AUD0", 202, "<I", 0xFFFFFFFF)],
          "place on the screen": [("PPU0", 4, "<I", 400)]}


def sections(state):
    out, at = {}, 52
    for _ in range(struct.unpack_from("<I", state, 48)[0]):
        name, size = struct.unpack_from("<4sI", state, at)
        out[name.decode("latin-1")] = at + 8
        at += 8 + size
    return out


def memory(g):
    return {k: v for k, v in g.state().items() if k != "picture"}   # there is none until the next frame


def check(G, view, mark):
    wrong = []
    with G(view) as g:
        g.new_game(True)
        good, bad = g.dir + "/good.state", g.dir + "/bad.state"
        g.store(good)
        with open(good, "rb") as f:
            state = f.read()
        for name, changes in DAMAGE.items():
            blob = bytearray(state)
            for section, at, kind, value in changes:
                struct.pack_into(kind, blob, sections(state)[section] + at, value)
            with open(bad, "wb") as f:
                f.write(blob)
            before = memory(g)
            try:
                g.load(bad)
                wrong.append(f"{name}: the damaged state was loaded")
                g.load(good)
            except RuntimeError:
                if memory(g) != before:
                    wrong.append(f"{name}: refused, but the game is not as it was")
        g.run(60)
    return wrong
