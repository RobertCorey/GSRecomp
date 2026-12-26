"""Level-ups, early, middle and late in the game.

The party's experience is set a hair below the next level (crafted), then an ordinary fight of the area is won. Right:
everyone standing goes up exactly one level, no maximum falls, and HP and PP stay inside them."""
import struct
from game import BATTLE, ROM, WORK, Game
from .checkpoints import checkpoints, memory, save_from

PLACES = [("early", "015-world-vault-to-goma-entry", 24), ("Bilibin", "024-world-bilibin-to-barricade-entry", 53),
          ("middle", "101-kalay-exit", 184), ("late", "169-lalivero-exit", 270)]


TABLE = 0x7a830                                          # experience by character and level, 99 levels each


def next_level(character, level):
    with open(ROM["tbs"], "rb") as f:
        f.seek(TABLE + 4 * (character * 99 + level))
        return struct.unpack("<I", f.read(4))[0]


def one(where, name, formation, view):
    base = {n: b for n, _, b in checkpoints()}[name]
    g, wrong = Game(view, save=save_from(memory(base), f"{WORK}/run/level-{where}-{view}.sav")), []
    if not g.resume():
        return ["did not load"]
    ids = g.members()
    before = g.party()
    need = [next_level(i, u["lv"]) for i, u in zip(ids, before)]
    g.poke([(0x02000500 + 332 * i + 0x124, struct.pack("<I", n - 1)) for i, n in zip(ids, need)])
    was = g.party()
    g.warp(BATTLE, formation)
    g.until(lambda: g.room() == BATTLE and g.foes(), 600)
    g.run(400)
    g.strengthen()
    g.fight()
    for _ in range(90):
        if g.mode() == "free":
            break
        g.tap("A", 40)
    now = g.party()
    for u, v in zip(was, now):
        if v["lv"] != u["lv"] + 1:
            wrong.append(f"{u['name']} level {u['lv']} to {v['lv']}")
        if not 0 < v["hp"] <= v["hpmax"] or not 0 <= v["pp"] <= v["ppmax"]:
            wrong.append(f"{u['name']} HP {v['hp']}/{v['hpmax']} PP {v['pp']}/{v['ppmax']}")
    if wrong:
        g.shot(f"level-{where}-{view}")
    wrong += g.complaints()
    g.close()
    return wrong


def cases(views, quick):
    return [(f"{w} {v}", one, w, n, f, v) for v in views for w, n, f in PLACES]
