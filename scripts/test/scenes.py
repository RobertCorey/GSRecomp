"""A few real scenes, from power-on, with nothing but the ROM: no saves are needed.

Every scene is a function of (view, mark) that returns what went wrong, best nothing. mark(label, game) notes the
game's whole memory at that moment, so that two builds or two computers can be compared (run.py compare).
A test asks the game's memory what is true and looks at the picture only for what can be judged by itself."""
import json
import os
import struct

import game
import modes
import seamless as handover
import seeds
from full import Skip
from game import BATTLE, WORLD, Game, LostAge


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


def same_in_new_copy(G, view, name, go):
    """A savestate looks the same in a newly started game as where it was made. go(g) plays to the moment."""
    with G(view) as g:
        go(g)
        path = g.save_path + ".st"
        g.store(path)
        g.run(30)
        want = g.shot(f"{name} {view} made")[2]
        wrong = g.complaints()
    with G(view) as g:
        g.run(30)
        g.load(path)
        g.run(30)
        have = g.shot(f"{name} {view} loaded")[2]
        wrong += g.complaints()
    off = different(want, have)
    if off > len(want) // 3000:
        wrong.append(f"{off} of {len(want) // 3} pixels differ in a new copy of the game ({name}; see the pictures 'made' and 'loaded')")
    return wrong


def different(a, b):
    """How many pixels of two pictures differ by more than a rounding."""
    return sum(max(abs(x - y) for x, y in zip(a[i:i + 3], b[i:i + 3])) > 8 for i in range(0, len(a), 3)) if a != b else 0


def facts(g):
    return dict(room=g.room(), spot=g.hero(), coins=g.coins(), flags=g.read(g.FLAGS + 0x60, 0x120),
                party=[tuple(u.items()) for u in g.party()], bags=[g.read(g.UNITS + 0xD8 + 332 * i, 30) for i in g.members()])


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


def fight(view, mark, G=Game):
    """Walks the world map until something attacks, wins with plain attacks. Then (The Broken Seal) Cure from the menu."""
    wrong = []
    with G(view) as g:
        g.new_game(skip_opening=True)
        for i in range(120):                                # up is Vale: first walk away from it
            g.run(60, "DLDL"[i] if i < 4 and G is Game else "UD"[i % 2])
            if g.battle():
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
        if G is LostAge:                                    # nobody can heal this early
            return wrong + g.complaints()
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


def save(view, mark, G=Game):
    """Saves in the game's own menu, plays on, cuts the power, and continues in a new copy of the game."""
    wrong = []
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.run(40, "D")
        g.poke([(g.COINS, struct.pack("<I", 1234))])     # so that a save of the start cannot pass
        g.run(30)
        want = facts(g)
        g.tap("ST", 70, 6)
        # Save your quest, first empty file; The Broken Seal also asks: Yes.
        for k, wait in (("A", 70), ("A", 70), *((("L", 40), ("A", 200)) if G is Game else (("", 200),)), ("B", 60), ("B", 60), ("B", 60)):
            g.tap(k, wait, 6)
        g.shot("save")
        g.poke([(g.COINS, struct.pack("<I", 1))])
        g.run(60, "D")
        wrong += g.complaints()
        path = g.save_path
    with G(view, save=path) as g:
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


def savestate(view, mark, G=Game):
    """From one savestate the same buttons give the same game twice, also in a copy that never saw the first run."""
    def play(g):
        for k, n in (("U", 60), ("", 60), ("R", 40), ("SE", 4), ("", 60), ("B", 4), ("", 60)):
            g.run(n, k)
        return {k: v for k, v in g.state().items() if k in ("iwram", "ewram", "vram", "oam")}, g.picture()[2], g.c(cmd="registers"), g.read(0x03000000, 0x8000)

    def in_use(registers, iwram):
        """The console's own RAM without the free part of the stack, from 0x03007000 up to the stack pointer.
        Code that the game compiles while it plays is ready sooner on an idle computer than on a busy one. Until then it is
        interpreted, with the prepared code it calls, and takes an interrupt at the exact instruction; prepared code takes it at
        the end of a block (scripts/block_timing.py). So the routines that ran last, such as the sound's, were interrupted a
        moment sooner or later, and left other values below the stack pointer, where nothing reads them any more."""
        top = registers["r13"] if registers["cpsr"] & 31 in (16, 31) else 0     # in an interrupt it is another stack: leave out nothing
        return iwram[:0x7000] + iwram[top - 0x03000000:] if 0x03007000 <= top <= 0x03008000 else iwram
    wrong = []
    with G(view) as g:
        g.new_game(skip_opening=True)
        if G is Game:
            g.run(80, "U")                                  # into Vale
            g.run(200)
        else:
            g.warp(44, 1)                                   # Madra
            g.run(300)
        path = g.save_path + ".st"
        g.store(path)
        first = play(g)
        g.load(path)
        second = play(g)
        wrong += g.complaints()
    with G(view) as g:
        g.run(30)
        g.load(path)
        third = play(g)
        wrong += g.complaints()
        mark("played on", g)
    for who, got in (("the second time", second), ("in a new copy of the game", third)):
        off = [k for k in first[0] if first[0][k] != got[0][k]]
        if got is third:                                    # only here: the two may have been compiled at different moments
            if first[2] != got[2]:
                wrong.append(f"registers differ {who}")
            elif "iwram" in off and in_use(*first[2:]) == in_use(*got[2:]):
                off.remove("iwram")
        if off:
            wrong.append(f"memory differs {who}: {', '.join(off)}")
        if first[1] != got[1]:
            wrong.append(f"the picture differs {who}")
    return wrong


def sound(view, mark, G=Game):
    """The world map has music: it sounds, without gaps or clipping. Not whether it sounds right: only an ear can."""
    with G(view) as g:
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


def places(view, mark):
    """The Lost Age: walking on the world map, in a cave and in Madra, and the menu opened and closed. The rooms are
    entered by the game's own scene code, not on foot."""
    wrong = []
    with LostAge(view) as g:
        g.new_game()
        if g.room() != WORLD or [u["name"] for u in g.party()] != ["Felix", "Jenna", "Sheba"] or g.coins() != 200:
            g.shot("places-start")
            return [f"not on the world map with Jenna, Sheba and 200 coins: room {g.room()}, {g.coins()} coins"]
        for room in (WORLD, 20, 44):
            if room != WORLD:
                g.warp(room, 1)
                g.run(300)
            if g.room() != room or not walks(g):
                g.shot(f"places-{room}")
                wrong.append(f"Felix does not walk in room {room} (now in {g.room()})")
            wrong += wrong_picture(g, f"places-{room}")
            mark(f"room {room}", g)
        g.tap("SE", 60)
        if g.mode() != "menu":
            wrong.append("SELECT opens no menu")
        wrong += wrong_picture(g, "places-menu")
        mark("menu", g)
        g.tap("B", 60)
        if g.mode() != "free":
            wrong.append(f"the menu does not close ({g.mode()})")
        wrong += g.complaints()
    return wrong


def seamless(view, mark):
    """Seamless Mode in The Broken Seal: nothing is different before the end, and off the credits come. On, the ending's save goes into
    the file the player chooses, file 1 stays as it is, and the game ends with that file's number for the launcher; The Lost
    Age, where it is built too, then goes on with these heroes."""
    wrong, before = [], []
    for options in (None, handover.ON):
        with Game(view, options=options) as g:
            g.new_game(skip_opening=True)
            g.run(80, "U")
            g.run(200)
            before.append(g.state())
            if options is None:
                if handover.to_the_end(g):
                    wrong.append("off, the ending asks to save instead of showing the credits")
                code = handover.left(g, 600)
                if code is not None:
                    wrong.append(f"off, the game ended by itself with code {code}")
    if before[0] != before[1]:
        wrong.append(f"on, the game is another before its end: {[k for k in before[0] if before[0][k] != before[1][k]]}")
    # File 2 is on the cartridge; file 5 in the companion file beside the save.
    for file, down in ((2, 1), (5, 4)):
        with Game(view, options=handover.ON) as g:
            g.new_game(skip_opening=True)
            handover.save_by_menu(g)
            crowd = [(g.FLAGS, (0xFF, 0x0F)), (g.PARTY, bytes(range(4))), (g.COINS, struct.pack("<I", 54321))]
            for i in range(4):
                crowd += [(g.UNITS + 332 * i + 15, bytes([28 + i])), (g.UNITS + 332 * i + 0x124, struct.pack("<I", 60000 + i)),
                          (g.UNITS + 332 * i + 0xF8, struct.pack("<I", 1 << i))]
            g.poke(crowd + [(g.UNITS, b"Robin\0")])
            g.run(30)
            if not handover.to_the_end(g):
                g.shot("seamless-end")
                return wrong + ["the end of the game does not lead to its save screen"]
            want = [handover.known(g.read(g.UNITS + 332 * i, 332)) for i in range(4)]
            for k in ["A"] * 3 + ["D"] * down:
                g.tap(k, 100)
            g.shot(f"seamless-file-{file}")
            code = handover.left(g, 900, "A")
        if code != handover.LEAVES + file - 1:
            wrong.append(f"saved in file {file}: the game ended with code {code}, not {handover.LEAVES + file - 1}")
            continue
        saved = handover.files(g.save_path)
        if handover.times_saved(saved.get(1)) != 1 or handover.is_clear_data(saved[1]):
            wrong.append(f"saved in file {file}: file 1 is no longer as it was")
        chosen = saved.get(file) if file < 4 else handover.later_file(g.save_path, file)
        if not chosen or not handover.is_clear_data(chosen):
            wrong.append(f"file {file} is no Clear Data")
        if "tla" in game.EXE:
            with handover.lost_age(view, g.save_path, file) as t:
                late = handover.start_felix(t) or handover.carried(t, want, 54321) + t.complaints()
                wrong += [f"from file {file} into The Lost Age: {w}" for w in late]
    return wrong


def seamless_ending(view, mark):
    """Seamless Mode at the end of a game that was really played: from the last boss through the whole ending by recorded presses, to the
    ending's save screen instead of the credits, a save, and into The Lost Age. The recording holds game data and is not in the repository:
    GSR_TEST_ENDING names a folder with ending.st, a savestate in the last fight, and ending.json, the presses from there as
    [[frames, keys], ...]."""
    folder = os.environ.get("GSR_TEST_ENDING", "")
    if not folder:
        return [Skip("no recorded ending: GSR_TEST_ENDING")]
    with open(os.path.join(folder, "ending.json")) as f:
        presses = json.load(f)
    with Game(view, options=handover.ON) as g:
        g.run(60)
        g.load(os.path.join(folder, "ending.st"))
        if not g.battle():
            return ["the recording does not begin in a fight"]

        def there():
            return (g.room(), g.u16(g.GO + 2)) == handover.SAVE_SCREEN
        for n, keys in presses:
            while n > 0 and not there():
                g.c(cmd="run_frames", n=min(n, 60), keyinput=0x3FF & ~keys)
                n -= 60
            if there():
                break
        else:
            g.shot("ending-missed")
            return [f"the presses do not lead to the ending's save screen: room {g.room()}"]
        g.run(700)
        want, coins = [handover.known(g.read(g.UNITS + 332 * i, 332)) for i in range(4)], g.coins()
        for k in "AAA":                                     # Save your adventure? Yes; two texts; then the file the list opens on
            g.tap(k, 100)
        g.shot("ending-list")
        code = handover.left(g, 900, "A")
    file = (code or 0) - handover.LEAVES + 1
    saved = handover.files(g.save_path).get(file)
    if not saved or not handover.is_clear_data(saved):
        return [f"the game ended with code {code}, and there is no Clear Data for it"]
    wrong = [f"{h['name'].decode()} was saved as {handover.record(saved, i)}, not {h}" for i, h in enumerate(want) if handover.record(saved, i) != h]
    if "tla" in game.EXE:
        with handover.lost_age(view, g.save_path, file) as t:
            # What The Lost Age itself takes from a bag as the heroes arrive, the original takes too: `original tla transfer` compares it.
            late = handover.start_felix(t) or [w for w in handover.carried(t, want, coins) if ": bag was" not in w] + t.complaints()
            wrong += [f"into The Lost Age: {w}" for w in late]
    return wrong


def arrival(view, mark):
    """Seamless Mode in The Lost Age: started with The Broken Seal's Clear Data (made up here), it begins a new game with its heroes by
    itself, only asking for the names. Its own saves stay, and the heroes are still there after a save and Continue."""
    path = os.path.join(game.WORK, "run", "made-up-clear-data.sav")
    handover.made_up(path, handover.HEROES, 54321, 3)
    with open(path, "rb") as f:
        given = f.read()
    with LostAge(view) as g:                                # an adventure that is there already
        g.new_game()
        handover.save_by_menu(g)
    earlier = g.save_path
    wrong = []
    with handover.lost_age(view, path, 3, save=earlier) as g:
        wrong += handover.start_felix(g)
        if wrong:
            return wrong
        wrong += handover.carried(g, handover.HEROES, 54321) + g.complaints()
        if [u["name"] for u in g.party()] != ["Felix", "Jenna", "Sheba"]:
            wrong.append(f"the party is {[u['name'] for u in g.party()]}")
        mark("arrived", g)
        for k, wait in (("ST", 90), ("A", 90), ("A", 300), ("B", 60), ("B", 60), ("B", 60)):   # the list opens on the empty file 2
            g.tap(k, wait, 6)
        g.shot("arrival-saved")
    with open(path, "rb") as f:
        if f.read() != given:
            wrong.append("The Broken Seal's save was changed")
    with LostAge(view, save=g.save_path) as again:           # as from the launcher the next time: Continue, file 2
        again.run(700)
        for k in "ST ST A A".split():                       # the title, Continue, the list
            again.tap(k, 150, 6)
        again.shot("arrival-list")
        again.keys("D .*60 A .*400")
        again.shot("arrival-continued")
        if again.room() != WORLD:
            return wrong + [f"file 2 does not continue: room {again.room()}"]
        wrong += ["after Continue, " + w for w in handover.carried(again, handover.HEROES, 54321)]
    with LostAge(view, save=g.save_path) as again:           # the earlier adventure
        if not again.resume() or handover.known(again.read(again.UNITS, 332))["name"] != b"Isaac":
            again.shot("arrival-earlier")
            wrong.append("the adventure in file 1 is not what it was")
    return wrong


def around(small, large):
    """The console's picture in a wider one: (pixels that differ, x, y) at its best place; None when it is not in there at all.
    Not always the middle: near a room's edge a wider view stops earlier, and the console's part of it lies to the side."""
    (w, h, a), (W, H, b) = small, large
    best = None
    for y0 in (h // 2, h // 4, h * 3 // 4):                 # a piece of a line that is not all one colour, looked for in every line
        for x0 in range(0, w - 48, 24):
            piece = a[(y0 * w + x0) * 3:(y0 * w + x0 + 48) * 3]
            if len({piece[i:i + 3] for i in range(0, len(piece), 3)}) < 8:
                continue
            for y in range(y0, H - h + y0 + 1):
                line, at = b[y * W * 3:(y + 1) * W * 3], -1
                while (at := line.find(piece, at + 1)) >= 0:
                    x, top = at // 3 - x0, y - y0
                    if at % 3 or not 0 <= x <= W - w:
                        continue
                    cut = b"".join(b[((top + r) * W + x) * 3:((top + r) * W + x + w) * 3] for r in range(h))
                    n = different(a, cut)
                    if best is None or n < best[0]:
                        best = n, x, top
                    if n == 0:
                        return best
    return best


def same_picture(view, mark, G=Game):
    """What the console shows is all there in the wider view, and there is more beside it (RULES.md, "Wide views"). Places without
    text or menus: those stand elsewhere on purpose."""
    wrong, seen = [], []
    places = ((None, 0), (5, 1), (6, 1)) if G is Game else ((None, 0), (20, 1), (44, 1))
    for v in (NORMAL, view):
        with G(v) as g:
            g.new_game(skip_opening=True)
            for room, entrance in places:
                if room:
                    g.warp(room, entrance)
                    g.run(300)
                pictures = []
                for _ in range(24):
                    pictures.append(g.picture())
                    g.run(1)
                seen.append((g.room(), g.hero(), pictures))
                g.shot(f"{G.which} same picture {v} {room}")
            wrong += g.complaints()
    for (room, spot, small), (room2, spot2, large) in zip(seen, seen[len(places):]):
        # Entering a room with a wider view can cost the console one frame more, and the hero then blinks a frame later. So the same
        # pictures in the same order, all of them on time or all of them one frame off.
        known, runs = {}, []
        for late in (0, 1, -1):
            pairs = [(small[i], large[i + late]) for i in range(24) if 0 <= i + late < 24]
            for pair in pairs:
                if pair not in known:
                    known[pair] = around(*pair) or (240 * 160, 0, 0)
            runs.append(max(known[pair] for pair in pairs))
        found = min(runs)
        if (room, spot) != (room2, spot2):
            wrong.append(f"the console's view has {spot} in room {room}, {view} has {spot2} in room {room2}")
        elif found[0] > 60:
            wrong.append(f"room {room}: {found[0]} pixels of the console's picture are others in {view}, in the worst of 24 frames")
        elif large[0][2].count(b"\0\0\0") >= large[0][0] * large[0][1] - 240 * 160:
            wrong.append(f"room {room}: nothing is drawn beside the console's picture")
    return wrong


def same_play(view, mark, G=Game):
    """The size of the view changes no play: with the same presses the party walks to the same spot and a fight goes the same way, blow by
    blow. Memory as a whole is not compared: the camera and what is drawn beside the console's picture differ, as they must."""
    def play(v):
        out = []
        with G(v) as g:
            g.new_game(skip_opening=True)
            for keys, n in (("D", 40), ("", 20), ("U", 80), ("", 200), ("U", 60), ("L", 60), ("R", 40), ("", 30)):
                g.run(n, keys)
                out.append((f"after {keys or 'waiting'}", facts(g)))
            if G is Game:
                g.warp(BATTLE, 5)
            for i in range(400):
                g.run(16, "UD"[i // 4 % 2] if G is not Game else "")
                if g.battle():
                    break
            else:
                raise RuntimeError("no fight in two minutes")
            g.run(300)
            for i in range(500):
                if not g.battle():
                    break
                g.tap("A", 20)
                out.append((f"in the fight, press {i + 1}", (g.foes(), [(u["hp"], u["pp"]) for u in g.party()])))
            g.run(200)
            out.append(("after the fight", facts(g)))
            return out, g.complaints()
    (want, wrong), (have, more) = play(NORMAL), play(view)
    if len(want) < 20:
        wrong.append("the fight was over at once: nothing was compared")
    off = next((f"{label}: {str(a)[:150]} in the console's view, {str(b)[:150]} in {view}" for (label, a), (_, b) in zip(want, have) if a != b), None)
    if off or len(want) != len(have):
        wrong.append(off or f"the fight took {len(want)} steps in the console's view and {len(have)} in {view}")
    return wrong + more


def in_lost_age(scene):
    return lambda view, mark: scene(view, mark, LostAge)


NORMAL, WIDE = "240x160", ("360x240", "480x320")
# (name, scene, view) by game.
SCENES = {
    "tbs": [(f.__name__, f, NORMAL) for f in (opening, travel, fight, save, savestate, sound, seamless)] + [("seamless ending", seamless_ending, NORMAL)]
         + [(f"{f.__name__} {v}", f, v) for v in WIDE for f in (travel, fight)]
         + [(f"{n} {v}", f, v) for v in WIDE for n, f in (("same play", same_play), ("same picture", same_picture))]
         + modes.cases("tbs") + seeds.cases("tbs"),
    "tla": [("lost age places", places, NORMAL), ("lost age seamless", arrival, NORMAL)]
         + [("lost age " + f.__name__, in_lost_age(f), NORMAL) for f in (fight, save, savestate, sound)]
         + [(f"lost age {n} {v}", f, v) for v in WIDE for n, f in (("places", places), ("fight", in_lost_age(fight)),
                                                                   ("same play", in_lost_age(same_play)), ("same picture", in_lost_age(same_picture)))]
         + modes.cases("tla") + seeds.cases("tla")}
