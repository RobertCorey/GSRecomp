"""Every recorded checkpoint, as a save file, through the game's own title screen and Continue menu.

Right: the room, the spot, the party (level, HP, PP), the coins and every story flag are the recording's, and the
trackers list them; the hero then walks, the menu opens and closes, and the game reports no missing code and no picture it could not draw."""
import struct
import trackers
from game import Game, WORK
from .checkpoints import checkpoints, memory, save_from


# These were recorded in the middle of a scene, where the game itself lets nobody save; going in again starts the
# scene, which moves or heals the party. Only room, coins and flags are compared.
SCENES = ("030-world-barricade-to-kolima-exit", "126-ship-kraken-after", "151-colosso-exit", "152-babi-palace-entry-after-colosso")


def one(name, row, base, view):
    mem, wrong = memory(base), []
    g = Game(view, save=save_from(mem, f"{WORK}/run/{name}-{view}.sav"))
    if not g.resume():
        g.shot(f"saves-{name}-{view}")
        g.close()
        return ["did not load"]
    if g.room() != row["room"][0]:
        wrong.append(f"room {g.room()}, recorded {row['room'][0]}")
    h = g.hero()
    scene = name in SCENES
    if h is None or not scene and abs(h[0] - row["hero"][0]) + abs(h[1] - row["hero"][1]) > 2:
        wrong.append(f"hero at {h}, recorded {row['hero']}")
    got = [(u["lv"], u["hp"], u["pp"]) for u in g.party()]
    want = []
    for i in g.members():
        u = 0x500 + 332 * i
        want.append((mem[u + 15], *struct.unpack_from("<hh", mem, u + 0x38)))
    if mem[0x40] != g.u8(0x02000040):
        wrong.append("other people are in the party")
    if got != want and not scene:
        wrong.append(f"party {got}, recorded {want}")
    if g.coins() != row["coins"]:
        wrong.append(f"coins {g.coins()}, recorded {row['coins']}")
    now, then = g.read(0x02000040 + 0x60, 0x160), mem[0xA0:0x200]     # flags 0x300 on: Djinn, chests, story
    off = [hex(0x300 + 8 * i + b) for i in range(0x160) for b in range(8) if (now[i] ^ then[i]) >> b & 1]
    if off:
        wrong.append(f"flags differ: {off[:8]}")
    wrong += trackers.agree(g)
    w, h_, rgb = g.picture()
    if len(set(rgb[i:i + 3] for i in range(0, len(rgb), 3 * 97))) < 4:
        wrong.append("the picture is blank")
    if rgb.count(b"\xff\x00\xff") > 1000:
        wrong.append("undrawn areas in the picture")
    free = g.mode() == "free"
    if free:
        g.tap("A", 90)                                      # a line someone says on arrival, or a long scene (140)
        for i in range(900):
            g.tap("B", 40)
            if i > 1 and g.mode() == "free":
                break
        start = g.hero()
        moved = False
        for k in "DLUR":
            room = g.room()
            g.run(24, k)
            g.run(8)
            if g.room() != room or g.hero() is None or g.hero()[:2] != start[:2]:
                moved = True
                break
        if not moved:
            wrong.append("the hero does not walk")
        g.until(lambda: g.mode() == "free", 600)
        if g.mode() == "free":
            g.tap("SE", 40)
            if not g.until(lambda: g.mode() == "menu", 60):
                wrong.append("SELECT opens no menu")
            g.shot(f"saves-{name}-{view}-menu") if wrong else None
            g.tap("B", 40)
            g.tap("B", 40)
            if not g.until(lambda: g.mode() != "menu", 60):
                wrong.append("the menu does not close")
    if wrong:
        g.shot(f"saves-{name}-{view}")
    wrong += g.complaints()
    g.close()
    return wrong


def cases(views, quick):
    return [(f"{n} {v}", one, n, r, b, v) for v in views for n, r, b in checkpoints()[::8 if quick else 1]]
