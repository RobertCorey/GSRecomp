"""The Broken Seal: in Xian's wide view everybody stood in a cloud of dust instead of his shadow while the girl struck her tree (issue 74 of
the original project): so many people keep their pictures loaded that the console's sprite memory had no room for the dust."""
import struct

from game import Game

GAMES, VIEWS = (Game,), ("360x240", "480x320")
XIAN = 72


def play(G, view):
    """The girl strikes: a picture every fourth frame, and whether a savestate from the middle goes on in the same way."""
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.run(100)
        g.warp(XIAN, 11)
        g.run(200)
        hero = g.u32(g.u32(g.FIELD) + g.HERO)               # crafted: put beside her instead of walked there
        g.poke([(hero + 8, struct.pack("<i", 212 << 16)), (hero + 0x10, struct.pack("<i", 312 << 16))])
        g.run(60)
        g.run(16, "L")
        g.tap("A", 60, 6)
        for _ in range(3):
            g.tap("A", 10, 4)
        seen, state = [], g.dir + "/dust.st"
        for i in range(52):                                 # until she speaks: a text box may stand elsewhere
            g.run(4)
            seen.append(g.picture())
            if i == 25:
                g.store(state)
        wrong = g.complaints()
        g.load(state)
        g.run(4)
        if g.picture() != seen[26]:
            wrong.append(f"in {view} the picture after loading a savestate from the middle is another")
        return seen, wrong


def check(G, view, mark):
    from scenes import around
    small, wrong = play(G, "240x160")
    large, more = play(G, view)
    worst = max((around(a, b) or (240 * 160,))[0] for a, b in zip(small, large))
    if worst > 60:
        wrong.append(f"{worst} pixels of the console's picture are others in {view}, in the worst of {len(small)} frames")
    if small[0] == small[-1]:
        wrong.append("nothing happened: she did not strike")
    return wrong + more
