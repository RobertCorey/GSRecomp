"""The Lost Age: a hero whose number of set Djinn disagrees with the Djinn that are set is put right (0.9.7 of the original project writes
this into the game's memory, also with every extra off). It may do so only then: a hero whose numbers agree is never touched. And only
while the player walks about: never in a fight, a save or between two rooms, where the game itself is at work on the same numbers."""
import modes
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
# In a hero's record, by element: which Djinn are held and which of them set, a word each; how many of both, a byte each.
HELD, SET, HOLDS, COUNT = 0xF8, 0x108, 0x118, 0x11C
SAYS = "[djinn-repair]"


def check(G, view, mark):
    with G(view) as g:
        g.new_game()
        g.run(120)
        at, wrong = g.UNITS + 332 * g.members()[0], []
        # A new game has no Djinni yet: two of Venus and one of Mars, all set, with the right numbers.
        g.poke([(at + HELD, bytes([3])), (at + SET, bytes([3])), (at + HOLDS, bytes([2])), (at + COUNT, bytes([2])),
                (at + HELD + 8, bytes([1])), (at + SET + 8, bytes([1])), (at + HOLDS + 2, bytes([1])), (at + COUNT + 2, bytes([1]))])
        right = bytes([2, 0, 1, 0])
        g.run(60)
        if SAYS in g.log() or g.read(at + COUNT, 4) != right:
            wrong.append("a hero whose numbers agree is repaired")
        records = []
        for n in (1, 2):                                    # the first repair also works out his class; the second finds it done
            g.poke([(at + COUNT, bytes(4))])
            g.run(30)
            records.append(g.read(at, 332))
            if g.read(at + COUNT, 4) != right:
                wrong.append(f"numbers of set Djinn after repair {n}: {g.read(at + COUNT, 4).hex()}, not {right.hex()}")
            if g.log().count(SAYS) != n:
                wrong.append(f"{g.log().count(SAYS)} repairs instead of {n}")
        other = [hex(o) for o in range(332) if records[0][o] != records[1][o]]
        if other:
            wrong.append(f"two repairs do not leave the same hero: {other}")

        def broken(where, frames, ready=lambda: False):
            """Numbers made wrong here stay so for that long, or until ready()."""
            g.poke([(at + COUNT, bytes(4))])
            had = g.log().count(SAYS)
            for n in range(frames):
                if ready():
                    return
                g.run(1)
                if g.log().count(SAYS) != had and g.mode() != "free":
                    return wrong.append(f"a repair {where}, {n + 1} frames in, the game being {g.mode()}, in room {g.room()} at {g.hero()}")

        def walk_and_look(where):
            g.until(lambda: g.mode() == "free", 3000, 60, "B")
            g.run(30, "L")
            if g.read(at + COUNT, 4) != right:
                wrong.append(f"not repaired after {where}")
        for key in ("ST", "A"):                             # the list of saves
            g.tap(key, 90, 6)
        g.run(5, "A")
        broken("while it saves", 300)
        for _ in range(3):
            g.tap("B", 60, 6)
        walk_and_look("the save")
        modes.meet(g)
        broken("in a fight", 300)
        g.strengthen()
        g.fight()
        walk_and_look("the fight")
        g.warp(44, 1)
        if not g.until(lambda: not g.hero(), 300, 1):
            wrong.append("the moment between two rooms was not met")
        broken("between two rooms", 200, lambda: g.mode() == "free")
        walk_and_look("the door")
        return wrong + [c for c in g.complaints() if SAYS not in c]
