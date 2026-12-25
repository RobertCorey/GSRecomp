"""Savestates, at moments of every kind: a town, a dungeon, the world map, in text, in a fight.

Right: from one savestate the same buttons give the same game twice, memory and picture, also in a second copy of the
game that never saw the first run."""
import hashlib
import struct
from game import BATTLE, WORK, Game
from .checkpoints import checkpoints, memory, save_from

WHEN = [("town", "021-bilibin-entry", None), ("house", "043a-imil-mia-scene", None), ("dungeon", "050-lighthouse-psynergy-armor", None),
        ("world map", "101-kalay-exit", None), ("desert", "098-lamakan-mint", None), ("fight", "024-world-bilibin-to-barricade-entry", 53),
        ("boss", "190-venus-lighthouse-aerie-before-bosses", 347), ("ship", "120-ship-before-sailing", None)]
BUTTONS = "D:30 R:40 :20 A:4 :60 A:4 :60 B:4 :60 L:30 U:30 :90"


def play(g):
    for step in BUTTONS.split():
        k, n = step.split(":")
        g.run(int(n), k)
    ram = g.read(0x02000000, 0x40000) + g.read(0x03000000, 0x7F00)
    return hashlib.sha1(ram).hexdigest(), hashlib.sha1(g.picture()[2]).hexdigest()


def one(kind, name, formation, view):
    base = {n: b for n, _, b in checkpoints()}[name]
    save, wrong = save_from(memory(base), f"{WORK}/run/state-{kind.replace(' ', '')}-{view}.sav"), []
    g = Game(view, save=save)
    if not g.resume():
        return ["did not load"]
    if formation:
        g.warp(BATTLE, formation)
        g.until(lambda: g.room() == BATTLE and g.foes(), 600)
        g.run(500)
    path = f"{WORK}/run/state-{kind.replace(' ', '')}-{view}.st"
    g.store(path)
    first = play(g)
    g.load(path)
    second = play(g)
    if first[0] != second[0]:
        wrong.append("the game's memory differs the second time")
    if first[1] != second[1]:
        wrong.append("the picture differs the second time")
    wrong += g.complaints()
    g.close()
    g = Game(view, save=save)
    g.run(30)
    g.load(path)
    third = play(g)
    if third[0] != first[0]:
        wrong.append("the game's memory differs in a new copy of the game")
    if third[1] != first[1]:
        wrong.append("the picture differs in a new copy of the game")
        g.shot(f"state-{kind}-{view}")
    wrong += g.complaints()
    g.close()
    return wrong


def cases(views, quick):
    return [(f"{k} {v}", one, k, n, f, v) for v in views for k, n, f in WHEN]
