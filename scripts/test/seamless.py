"""Seamless Mode's two halves, for scenes.py and bugs/: The Broken Seal's end up to its save screen, the save it leaves behind, and The
Lost Age started with it as the launcher does (launcher/session_linux.cpp, engine/src/runtime/seamless.h).

The end is reached by a shortcut: the game's own scene code is told to go on to the credits, as the last scene of the ship does. The party
is not one that has played the game."""
import struct

from game import LostAge

LEAVES = 75                                                 # exit code for file 1; file 2 is 76, and so on
CREDITS = (0, 9)                                            # room, entrance
SAVE_SCREEN = (1, 2)
ON = {"Seamless": 1}


def save_by_menu(g):
    """In the field: into the file the list opens on, back to the field."""
    for k, wait in (("ST", 90), ("A", 90), ("A", 100), ("L", 60), ("A", 300), ("B", 60), ("B", 60), ("B", 60)):
        g.tap(k, wait, 6)


def to_the_end(g):
    """From the field to "Save your adventure?" at the end of the game. True when it is there."""
    g.warp(*CREDITS)
    g.run(700)
    return (g.room(), g.u16(g.GO + 2)) == SAVE_SCREEN


def title_and_continue(g):
    """The last scene after a refused save, the title and Continue, by A alone, until the hero stands on the world map."""
    title = False
    for _ in range(250):
        g.tap("A", 40)
        title = title or (g.room(), g.u16(g.GO + 2)) == (1, 1)
        if title and g.room() == 2 and g.hero():
            g.run(200)
            return True
    return False


def left(g, frames=600, keys=""):
    """Runs on; the exit code when the game ends by itself, else None."""
    try:
        for _ in range(0, frames, 60):
            g.tap(keys, 56) if keys else g.run(60)
    except RuntimeError:
        g.close()                                           # it runs no more frames: let it end
        return g.p.returncode
    return None


def files(path):
    """{file: (first block, second block)} of the files 1 to 3 in a save, the newest copy of each. The game writes it when it is closed."""
    with open(path, "rb") as f:
        b = f.read()
    newest = {}
    for at in range(0, len(b), 0x1000):
        r = b[at:at + 0x1000]
        if r[:7] == b"CAMELOT" and (r[7] not in newest or r[10:12][::-1] > newest[r[7]][10:12][::-1]):
            newest[r[7]] = r
    return {n + 1: (newest[n], newest[n + 3]) for n in range(3) if n in newest and n + 3 in newest}


def later_file(path, file):
    """The same for one of the files 4 to 9, in the companion file beside the save (shared_game/save_files.h), or None."""
    with open(path + "4-9", "rb") as f:
        b = f.read()[16 + (file - 4) * 0x2000:][:0x2000]
    return (b[:0x1000], b[0x1000:]) if b[:7] == b[0x1000:0x1007] == b"CAMELOT" else None


def times_saved(blocks):
    return struct.unpack_from("<H", blocks[0], 10)[0] if blocks else 0


def is_clear_data(blocks):
    return blocks[0][0x31] != 0


def record(blocks, hero):
    """One of the four heroes as The Broken Seal saved them: name, level, experience, Djinn held and set, the bag."""
    return known(blocks[0][0x10 + 0x500 + 332 * hero:][:332])


def known(r):
    return dict(name=r[:15].split(b"\0")[0], level=r[15], experience=struct.unpack_from("<I", r, 0x124)[0],
                djinn=struct.unpack_from("<4I", r, 0xF8), bag=struct.unpack_from("<15H", r, 0xD8))


def lost_age(view, clear_data, file, **more):
    """The Lost Age as the launcher starts it after the exit code of `file`."""
    return LostAge(view, env={"GSR_SEAMLESS_GS_SAVE": clear_data, "GSR_SEAMLESS_GS_SLOT": str(file)}, **more)


KEPT_COINS = 0x020004CC                                     # The Lost Age keeps The Broken Seal's coins here until the two parties meet


def made_up(path, heroes, coins, file=1, fill=None):
    """Clear Data nobody has played for: a save with nothing in it but four heroes, in the layout that gs_save.cpp reads."""
    first, second = bytearray(0xFF0), bytearray(0xFF0)
    first[0:5], first[0xC], first[0x21] = b"Maker", heroes[0]["level"], 1    # the file's name, its level, "is Clear Data"
    struct.pack_into("<I", first, 0x250, coins)
    for i, h in enumerate(heroes):
        r = bytearray(332)
        r[:len(h["name"])], r[15] = h["name"], h["level"]
        struct.pack_into("<I", r, 0x124, h["experience"])
        struct.pack_into("<4I", r, 0xF8, *h["djinn"])
        struct.pack_into("<15H", r, 0xD8, *h["bag"])
        first[0x500 + 332 * i:0x500 + 332 * i + 332] = r
    if fill:                                                # more into its two blocks, whose first byte is that of 0x02000000 and 0x02001000
        fill(first, second)
    out = bytearray(b"\xff" * 0x10000)
    for at, number, body in ((0, file - 1, first), (0x1000, file + 2, second)):
        out[at:at + 0x1000] = struct.pack("<7sBHH4x", b"CAMELOT", number, sum(body[:0xFE8]) & 0xFFFF, 1) + body
    with open(path, "wb") as f:
        f.write(out)


HEROES = [dict(name=n, level=28 + i, experience=60000 + i, djinn=(1 << i, 2 << i, 0, 4 << i), bag=(180, 181 + i) + (0,) * 13)
          for i, n in enumerate((b"Robin", b"Gerald", b"Iwan", b"Mia"))]


def start_felix(t, answers="A A A"):
    """The Lost Age after the hand-over, by the buttons a player presses, to the world map with the opening skipped. What went wrong.
    answers: to Difficulty, the party, and the opening, which is the first row of each."""
    t.run(700)
    if not 1 <= t.log().count("[seamless]") <= 3:
        return ["The Lost Age does not take the save by itself: " + t.log()[-300:]]
    # END, others' names: No, (the import, by itself), Isaac's name: END, the answers, Continue, no Autosave.
    for k in "ST A D A".split():
        t.tap(k, 60, 6)
    t.run(500)
    if "Imported Clear Data" not in t.log():
        t.shot("not imported")
        return ["no Clear Data was imported"]
    for k in f"ST A {answers} ST A".split():
        t.tap(k, 60, 6)
    t.run(500)
    if t.room() != 2:
        t.shot("no start")
        return [f"The Lost Age does not begin after the import: room {t.room()}"]
    return []


def carried(t, want, coins):
    """What of these four heroes and their coins is not in The Lost Age's memory as it was in The Broken Seal's save."""
    out = [] if t.u32(KEPT_COINS) == coins else [f"coins were {coins}, are {t.u32(KEPT_COINS)}"]
    for i, h in enumerate(want):
        have = known(t.read(t.UNITS + 332 * i, 332))
        out += [f"{h['name'].decode()}: {k} was {h[k]}, is {have[k]}" for k in h if have[k] != h[k]]
    return out
