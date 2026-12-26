"""Both games: in Windows they crashed as they closed. With a new MSYS2 compiler every global object of the engine was made twice, and
freed twice at the end."""
from game import Game, LostAge

GAMES, VIEWS = (Game, LostAge), ("240x160",)


def check(G, view, mark):
    with G(view) as g:
        g.run(60)
        g.s.sendall(b'{"cmd":"quit"}\n')
        code = g.p.wait(60)
        return [] if code == 0 else [f"it ended with {code:#x}: " + g.log()[-300:]]
