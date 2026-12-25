"""A few real scenes, from power-on, with nothing but the ROM: no saves are needed.

Every scene is a function of (view, mark) that returns what went wrong, best nothing. mark(label, game) notes the
game's whole memory at that moment, so that two builds or two computers can be compared (run.py compare).
A test asks the game's memory what is true and looks at the picture only for what can be judged by itself."""
import struct
from game import BATTLE, WORLD, Game


def wrong_picture(g, name):
    """A picture nobody should see: blank, or with parts the graphics card did not draw (they come out magenta)."""
    w, h, rgb = g.picture()
    if len({rgb[i:i + 3] for i in range(0, len(rgb), 3 * 37)}) < 8:
        g.shot(name)
        return [f"the picture is blank ({name})"]
    if sum(rgb[i:i + 3] == b"\xff\x00\xff" for i in range(0, len(rgb), 3)) > 200:
        g.shot(name)
        return [f"undrawn areas in the picture ({name})"]
    return []


def facts(g):
    return dict(room=g.room(), spot=g.hero(), coins=g.coins(), flags=g.read(0x020000A0, 0x120),
                party=[tuple(u.items()) for u in g.party()], bags=[g.read(0x020005D8 + 332 * i, 30) for i in g.members()])


def opening(view, mark):
    """New Game, the ordinary way: the prologue begins and its text runs on until Isaac can walk."""
    wrong = []
    with Game(view) as g:
        g.new_game(skip_opening=False)
        if g.room() != 8 or [u["name"] for u in g.party()] != ["Isaac"]:
            return [f"not in Isaac's house: room {g.room()}, party {g.party()}"]
        mark("in bed", g)
        for _ in range(150):                                # his mother's lines and the first scene
            g.tap("A", 40)
            if g.mode() == "free" and walks(g):
                break
        else:
            g.shot("opening")
            wrong.append("Isaac never gets to walk")
        wrong += wrong_picture(g, "opening") + g.complaints()
        mark("walking", g)
    return wrong


def walks(g):
    for k in "DLUR":
        a = g.hero()
        g.run(20, k)
        g.run(4)
        b = g.hero()
        if a and b and abs(a[0] - b[0]) + abs(a[1] - b[1]) > 6:
            return True
    return False


def travel(view, mark):
    """The world map, then into Vale on foot, a walk to the plaza, and the menu opened and closed."""
    wrong = []
    with Game(view) as g:
        g.new_game(skip_opening=True)
        if g.room() != WORLD or [u["name"] for u in g.party()] != ["Isaac", "Garet"] or g.coins() != 300:
            g.shot("travel-start")
            return [f"not on the world map with Garet and 300 coins: room {g.room()}, {g.coins()} coins"]
        wrong += wrong_picture(g, "travel-world")
        mark("world map", g)
        start = g.hero()
        g.run(40, "D")
        g.run(20)
        if g.hero()[1] <= start[1] + 10:
            wrong.append(f"holding down does not walk south: {start} to {g.hero()}")
        g.run(80, "U")
        g.run(200)
        if g.room() != 5:
            g.shot("travel-vale")
            return wrong + [f"walking up into Vale led to room {g.room()}, not 5"]
        wrong += wrong_picture(g, "travel-vale")
        mark("Vale", g)
        start = g.hero()
        g.run(60, "U")
        g.run(20)
        if g.hero()[1] >= start[1] - 20:
            wrong.append(f"holding up does not walk north: {start} to {g.hero()}")
        g.tap("SE", 60)
        if g.mode() != "menu":
            wrong.append("SELECT opens no menu")
        wrong += wrong_picture(g, "travel-menu")
        mark("menu", g)
        g.tap("B", 60)
        if g.mode() != "free":
            wrong.append(f"the menu does not close ({g.mode()})")
        wrong += g.complaints()
    return wrong


def fight(view, mark):
    """Walks the world map until something attacks, wins with plain attacks, then heals Isaac with Cure in the menu."""
    wrong = []
    with Game(view) as g:
        g.new_game(skip_opening=True)
        for i in range(120):                                # up is Vale: first walk away from it
            g.run(60, "DLDL"[i] if i < 4 else "UD"[i % 2])
            if g.room() == BATTLE:
                break
        else:
            return ["two minutes on the world map without a fight"]
        g.run(300)
        before, coins, foes = g.party(), g.coins(), g.foes()
        if not foes or any(hp != most for hp, most in foes):
            wrong.append(f"the enemies do not stand there unhurt: {foes}")
        wrong += wrong_picture(g, "fight")
        mark("fight", g)
        if g.fight(12000) is None:
            g.shot("fight-end")
            return wrong + ["the fight does not end"]
        g.run(200)
        after = g.party()
        if g.room() != WORLD:
            wrong.append(f"after the fight the party is in room {g.room()}, not on the world map")
        if g.coins() <= coins or any(b["exp"] <= a["exp"] for a, b in zip(before, after)):
            wrong.append(f"no reward: coins {coins} to {g.coins()}, experience {[u['exp'] for u in after]}")
        mark("won", g)
        # Menu, Psynergy, Isaac, Cure, Isaac. Somebody has to be hurt for it; the numbers are the game's own.
        g.poke([(0x02000500 + 0x38, struct.pack("<h", 10))])
        pp = after[0]["pp"]
        for _ in range(5):
            g.tap("A", 60)
        g.run(60)
        now = g.party()[0]
        if not 10 < now["hp"] <= now["hpmax"] or now["pp"] != pp - 3:
            g.shot("fight-cure")
            wrong.append(f"Cure made 10 HP {now['hp']} of {now['hpmax']} and {pp} PP {now['pp']}")
        wrong += g.complaints()
        mark("healed", g)
    return wrong


def save(view, mark):
    """Saves in the game's own menu, plays on, cuts the power, and continues in a new copy of the game."""
    wrong = []
    with Game(view) as g:
        g.new_game(skip_opening=True)
        g.run(40, "D")
        g.poke([(0x02000250, struct.pack("<I", 1234))])     # so that a save of the start cannot pass
        g.run(30)
        want = facts(g)
        g.tap("ST", 70, 6)
        for k, wait in (("A", 70), ("A", 70), ("L", 40), ("A", 200), ("B", 60), ("B", 60), ("B", 60)):
            g.tap(k, wait, 6)                               # Save your quest, first file, Yes
        g.shot("save")
        g.poke([(0x02000250, struct.pack("<I", 1))])
        g.run(60, "D")
        wrong += g.complaints()
        path = g.save_path
    with Game(view, save=path) as g:
        if not g.resume():
            g.shot("save-continue")
            return wrong + ["the game does not continue from its own save"]
        have = facts(g)
        for k in want:
            if k == "spot":
                if have[k] is None or max(abs(a - b) for a, b in zip(have[k], want[k])) > 8:
                    wrong.append(f"saved at {want[k]}, continued at {have[k]}")
            elif have[k] != want[k]:
                wrong.append(f"{k} differ after Continue: saved {str(want[k])[:80]}, now {str(have[k])[:80]}")
        wrong += g.complaints()
        mark("continued", g)
    return wrong


def savestate(view, mark):
    """From one savestate the same buttons give the same game twice, also in a copy that never saw the first run."""
    def play(g):
        for k, n in (("U", 60), ("", 60), ("R", 40), ("SE", 4), ("", 60), ("B", 4), ("", 60)):
            g.run(n, k)
        return {k: v for k, v in g.state().items() if k in ("iwram", "ewram", "vram", "oam")}, g.picture()[2]
    wrong = []
    with Game(view) as g:
        g.new_game(skip_opening=True)
        g.run(80, "U")
        g.run(200)
        path = g.save_path + ".st"
        g.store(path)
        first = play(g)
        g.load(path)
        second = play(g)
        wrong += g.complaints()
    with Game(view) as g:
        g.run(30)
        g.load(path)
        third = play(g)
        wrong += g.complaints()
        mark("played on", g)
    for who, got in (("the second time", second), ("in a new copy of the game", third)):
        off = [k for k in first[0] if first[0][k] != got[0][k]]
        if off:
            wrong.append(f"memory differs {who}: {', '.join(off)}")
        if first[1] != got[1]:
            wrong.append(f"the picture differs {who}")
    return wrong


def menu_state(view, mark):
    """A savestate made with a menu open looks the same in a newly started game, where the room behind was never drawn."""
    with Game(view) as g:
        g.new_game(skip_opening=True)
        g.tap("SE", 60)
        g.tap("A", 60)
        path = g.save_path + ".st"
        g.store(path)
        g.run(30)
        want = g.shot("menu-state-before")[2]
        wrong = g.complaints()
    with Game(view) as g:
        g.run(30)
        g.load(path)
        g.run(30)
        have = g.shot("menu-state-after")[2]
        wrong += g.complaints()
    off = sum(max(abs(a - b) for a, b in zip(want[i:i + 3], have[i:i + 3])) > 8 for i in range(0, len(want), 3))
    if off > len(want) // 60:
        wrong.append(f"{off} of {len(want) // 3} pixels differ after loading (menu-state-before.png, menu-state-after.png)")
    return wrong


def sound(view, mark):
    """The world map has music: it sounds, without gaps or clipping. Not whether it sounds right: only an ear can."""
    with Game(view) as g:
        g.new_game(skip_opening=True)
        g.listen(10)
        v = struct.unpack("<%dh" % ((n := g.listen(240)).__len__() // 2), n)
    if len(v) < 100000:
        return [f"only {len(v)} values of sound in four seconds"]
    blocks = [max(map(abs, v[i:i + 6000])) for i in range(0, len(v) - 6000, 6000)]
    wrong = []
    if max(blocks) < 500:
        wrong.append(f"silence: the loudest value is {max(blocks)}")
    elif sum(b < 20 for b in blocks) > len(blocks) // 4:
        wrong.append(f"{sum(b < 20 for b in blocks)} of {len(blocks)} stretches are silent")
    if sum(abs(x) >= 32767 for x in v) > len(v) // 1000:
        wrong.append("the sound clips")
    return wrong


NORMAL, WIDE = "240x160", ("360x240", "480x320")
SCENES = [(f.__name__, f, NORMAL) for f in (opening, travel, fight, save, savestate, sound)] + [
    (f"{f.__name__} {v}", f, v) for v in WIDE for f in (travel, fight)]
SCENES += [(f"menu_state {v}", menu_state, v) for v in (NORMAL, *WIDE)]

# Bugs that are known and not fixed yet: the check, and what it says because of the bug (any other complaint still
# fails). They run and are listed, but do not fail the run. Take the line out with the fix.
# menu_state: the room or map round an open menu is lost when a savestate is loaded in a new copy of the game.
KNOWN = {f"menu_state {v}": r"^\d+ of \d+ pixels differ after loading" for v in WIDE}
