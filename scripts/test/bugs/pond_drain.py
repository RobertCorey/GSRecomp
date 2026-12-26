"""The Broken Seal, Kolima Forest (room 43): the floodgate's switch drains the pond line by line. In Extra Wide the camera stops
48 pixels higher than the console's, and the changing lines showed other pieces of the forest, only in the middle of the picture.
Every line has to be the pond as it was or as it will be."""
from game import Game

GAMES, VIEWS = (Game,), ("480x320",)
ACTORS, LEADER = 0x03001EBC, 0x02000434
POND, LAND = range(0, 180), range(186, 204)        # lines of the picture


def unlike(a, b, y, shift=0):
    """The share of line y, every third pixel, that is not the same in both pictures."""
    n = 0
    for x in range(42, 438, 3):
        i, k = (y * 480 + x) * 3, (y * 480 + x + shift) * 3
        n += max(abs(a[i] - b[k]), abs(a[i + 1] - b[k + 1]), abs(a[i + 2] - b[k + 2])) > 40
    return n / 132


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(43, 1)
        g.run(200)
        leader = g.u32(g.u32(ACTORS) + 0x14 + g.u32(LEADER) * 4)
        g.poke([(leader + 8, (296 << 16).to_bytes(4, "little")), (leader + 16, (456 << 16).to_bytes(4, "little"))])
        g.run(20)
        g.keys("R*2 .*6 A*4 .*40 A*4 .*30 A*4 .*66")
        seen = []
        for _ in range(26):
            seen.append(g.picture()[2])
            g.run(12)
    first, last = seen[0], seen[-1]
    # The camera goes back a few pixels at the end.
    shift = min(range(-16, 17), key=lambda s: sum(unlike(first, last, y, s) for y in LAND))
    during = [p for p in seen if sum(unlike(p, first, y) for y in LAND) < 0.05 * len(LAND)]
    if len(during) < 10 or not sum(unlike(first, last, y, shift) > 0.33 for y in POND) > 60:
        return ["the pond did not drain: the switch was not flipped"]
    worst = max(sum(unlike(p, first, y) > 0.42 and unlike(p, last, y, shift) > 0.42 for y in POND) for p in during)
    return [f"while the pond drains, {worst} of its {len(POND)} lines show something that belongs elsewhere"] if worst > 3 else []
