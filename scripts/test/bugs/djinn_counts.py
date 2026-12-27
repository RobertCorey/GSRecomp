"""The Lost Age: a hero whose number of set Djinn disagrees with the Djinn that are set is put right (0.9.7 of the original project writes
this into the game's memory, also with every extra off). It may do so only then: a hero whose numbers agree is never touched."""
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
COUNT, SET = 0x11C, 0x108                                   # in a hero's record: four numbers of set Djinn; which, a word an element


def check(G, view, mark):
    with G(view) as g:
        g.new_game()
        g.run(120)
        hero = next((i for i in g.members() if any(g.unit(i)["set"])), None)
        if hero is None:
            return ["nobody has a Djinni set: nothing to look at"]
        at = g.UNITS + 332 * hero
        right, record = g.read(at + COUNT, 4), g.read(at, 332)
        wrong = []
        if list(right) != [bin(s).count("1") for s in g.unit(hero)["set"]]:
            wrong.append(f"a new game has the numbers {right.hex()} for {g.unit(hero)['set']}")
        if "[djinn-repair]" in g.log():
            wrong.append("a new game is repaired")
        g.poke([(at + COUNT, bytes(4))])
        g.run(30)
        if g.read(at + COUNT, 4) != right:
            wrong.append(f"numbers of set Djinn after the repair: {g.read(at + COUNT, 4).hex()}, not {right.hex()}")
        after = g.read(at, 332)
        other = [hex(o) for o in range(332) if after[o] != record[o]]
        if other:
            wrong.append(f"the repaired hero's record differs from before at {other}")
        if g.log().count("[djinn-repair]") != 1:
            wrong.append(f"{g.log().count('[djinn-repair]')} repairs instead of one")
        return wrong + g.complaints()
