"""Both games: loading a savestate lost newer saves. Files 4 to 9 on the disk went back to the savestate's at once, the others with the next
save or autosave, and a save less than a second old never got there. Now the disk takes from the game only the file that is saved."""
import hashlib
import os
import shutil

from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)
AUTO = 9


def files(G, path):
    """{file: a hash of its newest save} on the disk; "half" when a part is missing or of another save."""
    size, halves, summed, twin = (0x1000, 2, 0xFE8, 0x110) if G is Game else (0x3000, 1, 0x2FF0, 0x1010)

    def whole(r):
        return r[:7] == b"CAMELOT" and sum(r[16:16 + summed]) & 0xFFFF == int.from_bytes(r[8:10], "little")

    def told(parts):
        if not any(parts):
            return None
        return hashlib.sha1(b"".join(p[16:] for p in parts)).hexdigest()[:8] if all(parts) and parts[0][0x20:0x24] == parts[-1][twin:twin + 4] else "half"

    def read(p):
        return open(p, "rb").read() if os.path.exists(p) else b""
    chip, more, out = read(path), read(path + "4-9"), {}
    places = [chip[i:i + size] for i in range(0, len(chip) - size + 1, size)]
    for f in range(3):
        parts = [max((r for r in places if whole(r) and r[7] == f + 3 * h), key=lambda r: int.from_bytes(r[10:12], "little"), default=None)
                 for h in range(halves)]
        out[f + 1] = told(parts)
    for f in range(6 if more else 0):
        at = 16 + f * size * halves
        parts = [more[at + h * size:at + (h + 1) * size] for h in range(halves)]
        out[f + 4] = told([r if whole(r) else None for r in parts])
    return {k: v for k, v in out.items() if v}


def choose(g, down):
    """The Save menu, so many rows below the first empty file, A: the save begins."""
    for key in ["ST", "A"] + ["D"] * down:
        g.tap(key, 70, 5)
    g.run(5, "A")


def save(g, down):
    choose(g, down)
    g.run(300)
    for key in "BBBBB":
        g.tap(key, 50, 5)


def elsewhere(g):
    """On foot out of a room, which saves the Autosave; warp's own way in does not."""
    g.warp(5 if g.which == "tbs" else 44, 1)
    g.run(300)
    room = g.room()
    for key in "DULR" * 2:
        g.until(lambda: g.room() not in (room, 0), 180, 10, key)
        if g.room() not in (room, 0):
            break
    g.run(400)


def check(G, view, mark):
    wrong, options = [], {"Autosave": 1}

    def expect(path, want, changed, what):
        """Only the files in `changed` differ from `want`, and they are whole. Returns what is there now."""
        have = files(G, path)
        off = sorted(f for f in set(want) | set(have) if f not in changed and have.get(f) != want.get(f))
        if off:
            wrong.append(f"{what}: also changed file {', '.join(map(str, off))}")
        missing = [f for f in changed if have.get(f) in (None, "half", want.get(f))]
        if missing:
            wrong.append(f"{what}: file {', '.join(map(str, missing))} is not on the disk")
        return have
    with G(view, options=options) as g:
        g.new_game(True)
        g.tap("SE", 60)
        g.tap("B", 60)
        path = g.save_path
        old, early = g.dir + "/old.state", g.dir + "/early.state"
        g.store(old)
        save(g, 0)
        g.store(early)                                      # as made within a second of a save, before it is on the disk
        g.run(30, "D")
        for down in (1, 2):                                 # counted from the file before: into files 2 and 4
            save(g, down)
        elsewhere(g)
    want = files(G, path)
    if len([f for f in want if f < 4]) < 2 or len([f for f in want if 3 < f < AUTO]) < 1 or AUTO not in want or "half" in want.values():
        return [f"the files to begin with are not there: {want}"]
    start = shutil.copy(path, g.dir + "/start.sav")
    shutil.copy(path + "4-9", start + "4-9")

    # Nothing saved after the load; the list looked through.
    for state, when in (old, "before the saves"), (early, "right after the first save"):
        with G(view, save=start, options=options) as h:
            h.run(60)
            h.load(state)
            h.run(60)
            for key in "ST A D D D D D U U U B B B".split():
                h.tap(key, 40, 5)
        expect(h.save_path, want, (), f"savestate from {when}, no save")

    # One save after another, each on top of the old savestate. Loading writes what is still to be written.
    with G(view, save=start, options=options) as h:
        h.run(60)
        have = want
        for down, file in (2, 3), (0, 1), (4, 5):
            h.load(old)
            h.run(20 + 10 * down, "D")
            save(h, down)
            h.load(old)                                     # at once
            have = expect(h.save_path, have, (file,), f"old savestate, then a save in file {file}")
        elsewhere(h)
        h.run(30, "D")
        h.load(old)
        have = expect(h.save_path, have, (AUTO,), "old savestate, then the Autosave")

        # Savestates made during a save, one after another until it is over; each goes on to its end.
        h.run(45, "D")
        choose(h, 1)
        states = []
        for i in range(8):
            states.append(f"{h.dir}/during-{i}.state")
            h.store(states[-1])
            h.run(9)
        h.load(old)
        before = files(G, h.save_path)
        ends = set()
        for i, state in enumerate(states):
            h.load(state)
            h.run(3)
            h.load(old)                                     # left in the middle
            now = files(G, h.save_path)
            if "half" in now.values() or {f: v for f, v in now.items() if f != 2} != {f: v for f, v in before.items() if f != 2}:
                wrong.append(f"savestate made {i * 9} frames into a save, left at once: {now}, before {before}")
            h.load(state)
            h.run(300)
            h.load(old)
            now = files(G, h.save_path)
            ends.add(now.get(2))
            if "half" in now.values() or {f: v for f, v in now.items() if f != 2} != {f: v for f, v in before.items() if f != 2}:
                wrong.append(f"savestate made {i * 9} frames into a save, played on: {now}, before {before}")
        if None in ends:
            wrong.append(f"the save that savestates were made of never came to its end: {ends}")
        wrong += h.complaints()
    with G(view, save=h.save_path) as k:                     # and the game itself takes the file
        if not k.resume():
            wrong.append("the game does not continue from the file")
    return wrong[:12]
