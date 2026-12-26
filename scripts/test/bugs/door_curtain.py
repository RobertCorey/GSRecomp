"""Views higher than the console's: going through a door, two curtains close, one on the even lines of the picture and one on the odd
lines. Above and below the console's own lines one of them was solid black and the other was missing."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("360x240", "480x320")


def check(G, view, mark):
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.warp(54 if G is Game else 255, 1)
        g.run(300)
        g.run(20, "D")                                      # through the door below; the curtains are half closed now
        w, h, rgb = g.picture()
        far = (h - 160) // 2
        wrong = []

        def lit(rows, columns):
            seen = [any(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3]) for y in rows for x in columns]
            return sum(seen) / len(seen)

        for place, top in (("above", 2), ("below", h - far + 2)):
            for side, columns in (("left", range(60, w // 2 - 30)), ("right", range(w // 2 + 30, w - 60))):
                even, odd = (lit(range(top + k, top + far - 4, 2), columns) for k in (0, 1))
                if max(even, odd) > 0.2 and min(even, odd) > max(even, odd) / 4:
                    wrong.append(f"{place} the console's lines the {side} curtain is missing: {even:.0%} of the even lines and "
                                 f"{odd:.0%} of the odd ones show the room")
        return wrong
