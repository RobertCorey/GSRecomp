"""Both games: a savestate made in the Save menu after scrolling down its nine files, loaded and left with B, kept the scrolled
rows as the window. The game's own file number is a row of that window, so it then named another file."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    """The Save menu opened again must look the same whether or not the state was loaded, also in a newly started game."""
    def rows(g):
        """The letters of the box's three rows, as white or not: the highlight pulses and the map's clouds move."""
        p = g.picture()[2]
        return [min(p[(y * 240 + x) * 3:(y * 240 + x) * 3 + 3]) > 200 for y in range(20, 68) for x in range(16, 208)]

    def leave_and_reopen(g, name):
        for key in ("B", "B", "B", "ST", "A"):
            g.tap(key, 70)
        g.shot(name)
        return rows(g)
    wrong = []
    with G(view) as g:
        g.new_game(True)
        g.run(60)
        menu = g.dir + "/menu.state"
        for key in ("ST", "A"):
            g.tap(key, 70)
        first = rows(g)
        for _ in range(5):
            g.tap("D", 30)
        if rows(g) == first:
            return ["the Save menu did not open or scroll"]
        g.store(menu)
        want = leave_and_reopen(g, "reopened")

        def compare(g, where):
            g.load(menu)
            g.run(30)
            have = leave_and_reopen(g, "reopened-" + where)
            if sum(a != b for a, b in zip(want, have)) > 40:
                wrong.append(f"state loaded in {where}: after B the Save menu opens on other files")
        compare(g, "the same game")
        with G(view) as fresh:
            fresh.run(60)
            compare(fresh, "a new game")
    return wrong
