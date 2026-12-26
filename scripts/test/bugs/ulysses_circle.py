"""The Lost Age, the summon Ulysses: his magic circle stood a second time at the left of views wider than the console's, because the
game's layer starts over after 256 pixels. So did the great meteor of the summon Meteor."""
from game import LostAge

GAMES, VIEWS = (LostAge,), ("360x240", "480x320")
ULYSSES, DAEDALUS, CHARON = 20, 24, 27
DJINN = {ULYSSES: (0, 2, 2, 0), CHARON: (8, 0, 0, 2), DAEDALUS: (3, 0, 4, 0)}


def lit(rgb):
    return sum(max(rgb[i:i + 3]) > 60 for i in range(0, len(rgb), 3))


def summon(g, which):
    """A new game and a fight; Felix, faster than all others, knows every summon and has just the Djinn this one takes."""
    g.new_game(skip_opening=True)
    felix, djinn = g.UNITS + 332 * g.members()[0], DJINN[which]
    g.poke([(0x0200024C, b"\xff\xff\xff\x1f"),
            (felix + 0xF8, b"".join(((1 << n) - 1).to_bytes(4, "little") for n in djinn)), (felix + 0x108, bytes(16)),
            (felix + 0x118, bytes(djinn) + bytes(4)), (felix + 28, (600).to_bytes(2, "little")), (felix + 60, (999).to_bytes(2, "little") * 3)])
    for i in range(120):
        g.run(60, "UD"[i % 2])
        if g.battle():
            break
    else:
        return False
    g.run(400)
    for _ in range(12):                                     # what is said, until the menu's pictures are there
        w, h, rgb = g.picture()
        if lit(rgb[w * 3 * (h // 2 + 58):w * 3 * (h // 2 + 78)]) > 240 * 20 * .35:
            break
        g.tap("A", 60, 6)
    for keys in "A" "RRR" "AAA" "AAAA":                     # Fight; Summon, the first, at them; the others attack
        g.tap(keys, 60, 6)
    return True


def check(G, view, mark):
    with G(view) as g:
        if not summon(g, ULYSSES):
            return ["no fight in two minutes"]
        g.run(185)
        w, h, rgb = g.picture()
        left, rows = (w - 240) // 2, range((h - 160) // 2 + 16, (h - 160) // 2 + 136)
        middle = sum(lit(rgb[(y * w + left) * 3:(y * w + left + 240) * 3]) for y in rows)
        beside = sum(lit(rgb[y * w * 3:(y * w + left) * 3]) for y in rows)
        if middle < 1000:
            return ["no circle to look at"]
        return [f"{beside} pixels of a second circle at the left"] if beside > 50 else []
