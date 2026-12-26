"""The Lost Age: the empty Autosave row of the save list read "No autosaved d)ata" or the like, whenever the runner stopped the game's text routine just before the letter it replaces."""
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
TRIES = 14


def row(g):
    """The Autosave row's letters: which pixels are white."""
    w, h, rgb = g.picture()
    return tuple(min(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) > 200
                 for y in range(18, 36) for x in range(8, 150))


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.run(60)
        start = g.dir + "/start.st"
        g.store(start)
        seen = []
        for wait in range(TRIES):
            g.load(start)
            g.run(5)
            for key, frames in (("ST", 40), ("A", 45), ("A", 20)):  # Save, on the first file
                g.tap(key, frames)
            g.run(60)
            for key in "ABBBB":
                g.tap(key, 30)
            g.tap("ST", 40 + wait)
            g.run(3, "A")
            g.run(40)
            seen.append(row(g))
    if not any(seen[0]):
        return ["the save list did not open"]
    usual = max(set(seen), key=seen.count)
    odd = [n for n, r in enumerate(seen) if r != usual]
    return [f"the Autosave row reads differently in {len(odd)} of {TRIES} tries"] if odd else []
