"""All sixteen summons, by a party that holds enough Djinn on standby, against the Fusion Dragon.

Crafted: the late recording's party with every Djinni put on standby, and the fight started by its number. Right: the
summon is offered and taken, the Djinn it costs go into recovery, the picture moves all through it, no part of it is
undrawn, the enemy loses HP, and the next round comes."""
from game import BATTLE, WORK, Game
from .checkpoints import checkpoints, memory, save_from
import struct

# as the game lists them, four to a page, the dearest first
NAMES = ("Thor", "Meteor", "Boreas", "Judgment", "Procne", "Tiamat", "Neptune", "Cybele",
         "Atalanta", "Kirin", "Nereid", "Ramses", "Jupiter", "Mars", "Mercury", "Venus")
PARTY = "193-lalivero-exit"


def one(k, view):
    base = {n: b for n, _, b in checkpoints()}[PARTY]
    g, wrong = Game(view, save=save_from(memory(base), f"{WORK}/run/summon-{k}-{view}.sav")), []
    tag = f"summon-{k:02d}-{view}"
    if not g.resume():
        return ["did not load"]
    writes = []
    for i in g.members():                         # nothing set: all on standby
        b = 0x02000500 + 332 * i
        writes += [(b + 0x108, bytes(16)), (b + 0x11C, bytes(4))]
    g.poke(writes)
    g.warp(BATTLE, 347)
    if not g.until(lambda: g.room() == BATTLE and g.foes(), 600):
        return ["the fight does not start"]
    g.run(500)
    cost, recovering = 4 - k // 4, bytes(g.read(0x02000254, 260))
    for keys in ("A", "A", "A"):                            # the opening line, Fight, the first member's commands
        g.tap(keys, 80, 6)
    for _ in range(3):                                      # Attack, Psynergy, Djinn, Summon
        g.tap("R", 24, 6)
    g.tap("A", 70, 6)
    for _ in range(k // 4):
        g.tap("R", 30, 6)
    for _ in range(k % 4):
        g.tap("D", 20, 6)
    g.shot(tag + "-list")
    hp = g.foes()[0][0]
    g.tap("A", 60, 6)                                       # this summon, on the enemy
    g.tap("A", 60, 6)
    for _ in range(3):                                      # the others defend: what the enemy loses, the summon took
        g.tap("L", 24, 6)
        g.shot(tag + "-defend")
        g.tap("A", 60, 6)
    pictures, undrawn, last, shots = 0, 0, None, 0
    for i in range(1500):
        g.run(2, "A" if i % 24 < 3 else "")
        rgb = g.picture()[2]
        undrawn = max(undrawn, rgb.count(b"\xff\x00\xff"))
        pictures += rgb != last
        last = rgb
        foes = g.foes()
        if i % 40 == 0 and shots < 12 and foes and foes[0][0] == hp:
            g.shot(f"{tag}-{shots:02d}")
            shots += 1
        if foes and foes[0][0] < hp:
            break
    lost = hp - (g.foes()[0][0] if g.foes() else 0)
    g.run(400)
    spent = recovery(g.read(0x02000254, 260)) - recovery(recovering)
    if lost < 30 * cost:
        wrong.append(f"the enemy lost {lost} HP")
    if spent != cost:
        wrong.append(f"{spent} Djinn went into recovery, {cost} expected")
    if undrawn > 1000:
        wrong.append(f"{undrawn} undrawn bytes in a picture")
    if pictures < 25:
        wrong.append(f"only {pictures} different pictures")
    if wrong:
        g.shot(tag + "-end")
    wrong += g.complaints()
    g.close()
    return wrong


def recovery(b):
    """How many Djinn the recovery list holds: four bytes each, ended by an empty row."""
    return sum(1 for i in range(0, 256, 4) if b[i:i + 4] != bytes(4) and b[i + 3] != 0xFF)


def cases(views, quick):
    return [(f"{NAMES[k]} {v}", one, k, v) for v in views for k in range(16)]
