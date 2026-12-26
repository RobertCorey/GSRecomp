"""A house in The Broken Seal with somebody behind a turned sprite: its transparent pixels hand their priority to that person, as on
the console. The graphics card's renderer left this out for turned sprites; the plain one draws it right, so they are compared."""
from game import Game

GAMES, VIEWS = (Game,), ("240x160",)
PLAIN = dict(GSR_GPU_FIELD="0", GSR_GPU_FIELD_ONLY="0", GSR_GPU_FIELD_WIDE="0", GSR_HOST_EFFECTS="0")


def unlike(cards, plains):
    """The pixels that differ, for each pair of pictures that do."""
    pairs = [[i // 3 for i in range(0, len(a), 3) if max(abs(a[i + k] - b[i + k]) for k in range(3)) > 12] for a, b in zip(cards, plains)]
    return [p for p in pairs if p]


def check(G, view, mark):
    with G(view) as card, G(view, env=PLAIN) as plain:
        for g in (card, plain):
            g.new_game(skip_opening=True)
            g.warp(21, 1)
            g.run(150)
            g.run(4, "A")
            g.run(37)
            g.run(52, "L")
        cards, plains = [], []
        for _ in range(12):
            w, _, a = card.picture()
            cards.append(a)
            plains.append(plain.picture()[2])
            for g in (card, plain):
                g.run(1, "L")
        # The card's picture comes a frame behind the plain one, but on OpenGL ES (Android) at once.
        wrong = min((unlike(cards[late:], plains) for late in (1, 0)), key=len)
        if len(wrong) > 6:
            return [f"{len(wrong)} of 12 pictures differ, the last in {len(wrong[-1])} pixels from {wrong[-1][0] % w, wrong[-1][0] // w}"]
        return []
