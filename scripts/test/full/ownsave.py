"""Saving the way a player does: START, Save your quest, over the file, Yes. Then the power is cut, and a new copy of
the game continues from the file. Right: place, party, coins, flags and items are what they were at the save, though
things moved on after it."""
from game import WORK, Game
from .checkpoints import checkpoints, memory, save_from

PLACES = ["021-bilibin-entry", "050-lighthouse-psynergy-armor", "101-kalay-exit", "157-suhalla-entry", "193-lalivero-exit"]


def facts(g):
    return dict(room=g.room(), spot=g.hero(), coins=g.coins(), flags=g.read(0x02000040 + 0x60, 0x140 - 0x60 + 0x40),
                units=[(u["name"], u["lv"], u["hp"], u["pp"], u["exp"], u["held"], u["set"]) for u in g.party()],
                bags=[g.read(0x02000500 + 332 * i + 0xD8, 30) for i in g.members()])


def one(name, view):
    base = {n: b for n, _, b in checkpoints()}[name]
    g, wrong = Game(view, save=save_from(memory(base), f"{WORK}/run/own-{name}-{view}.sav")), []
    if not g.resume():
        return ["did not load"]
    for k in "ABBB":
        g.tap(k, 60)
    # change something first, so that an unwritten save cannot pass
    g.poke([(0x02000250, (g.coins() + 7).to_bytes(4, "little"))])
    start = g.hero()
    for k in "DURL":
        g.run(30, k)
        g.run(20)
        if g.hero() != start:
            break
    g.until(lambda: g.mode() == "free", 600)                # the step may have led through a door
    g.run(150)
    before = open(g.save_path, "rb").read()
    want = facts(g)
    g.tap("ST", 70, 6)
    g.tap("A", 70, 6)                                       # Save your quest
    g.shot(f"own-{name}-{view}-list")
    g.tap("A", 70, 6)                                       # over the only file
    g.tap("L", 40, 6)                                       # Yes
    g.tap("A", 200, 6)
    for k in "BBB":
        g.tap(k, 60)
    if g.mode() != "free":
        g.shot(f"own-{name}-{view}")
        wrong.append(f"not back in the game after saving ({g.mode()})")
    for k in "UDLR":                                        # and life goes on, unsaved
        g.run(40, k)
    g.poke([(0x02000250, (1).to_bytes(4, "little"))])
    g.run(60)
    wrong += g.complaints()
    g.close()
    if open(g.save_path, "rb").read() == before:
        return wrong + ["the save file did not change"]
    g = Game(view, save=g.save_path)
    if not g.resume():
        g.shot(f"own-{name}-{view}")
        return wrong + ["the game's own save does not load"]
    have = facts(g)
    for k in want:
        if k == "spot":
            if have[k] is None or max(abs(a - b) for a, b in zip(have[k], want[k])) > 8:
                wrong.append(f"spot {want[k]} became {have[k]}")
        elif have[k] != want[k]:
            wrong.append(f"{k} differs" + (f": {want[k]} became {have[k]}" if k in ("room", "coins") else ""))
    wrong += g.complaints()
    g.close()
    return wrong


def cases(views, quick):
    return [(f"{n} {v}", one, n, v) for v in views for n in (PLACES[2:3] if quick else PLACES)]
