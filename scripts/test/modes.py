"""The program's own modes and options, a few basic checks each: it starts, saves and loads, a fight can be fought, and it does what its
name says. That a mode which is off changes nothing is shown by all other scenes, which play with everything off, and by `original`."""
import struct

from game import WORLD, Game, LostAge

# Payload bytes the modes use in a save file, in both games: part of the work memory from 0x02000000 on.
CHALLENGE, RUN = 0x02000028, 0x02000030                    # Challenge Mode's four, then the random run and shuffled equipment, 16


def begin(g, difficulty=0, random=False, solo=False):
    """New Game with these answers, the opening skipped. `difficulty` counts down from Normal; random: everything there is to tick, and
    every question it leads to answered with its first row."""
    if not (difficulty or random or solo):                  # the same presses
        g.new_game(True)
        if g.which == "tbs":
            g.run(100)
        return
    g.run(700)
    names = "ST A D A" if g.which == "tbs" else "ST A D A R A A"
    ticks = "A D A D A D A D A D D A ST" if random else "ST"    # Weapons, Armor, Items, Coins, Psynergy, (Enemy Skills,) Djinn
    follow = "A A U A A" if random else ""                  # stats: Off, prices: Normal, Fair Play: Continue, Play this seed
    heroes = "D A A" if solo else "A"                       # Solo, the first hero; or the whole party
    last = "D A ST" if g.which == "tbs" else "A ST"         # skip the opening
    for k in " ".join((names, "D " * difficulty + "A", ticks, follow, heroes, last, "A")).split():
        g.tap(k, 60, 6)
    g.run(500)


def save_and_continue(g, view):
    """Saves by the game's menu, cuts the power, and continues in a new copy, which it returns."""
    for k, wait in (("ST", 90), ("A", 90), ("A", 100), *((("L", 60), ("A", 300)) if g.which == "tbs" else (("", 300),)),
                    ("B", 60), ("B", 60), ("B", 60)):
        g.tap(k, wait, 6)
    g.close()
    again = type(g)(view, save=g.save_path)
    again.marked = g.marked
    if not again.resume():
        again.shot("does not continue")
        raise RuntimeError("the game does not continue from its own save")
    return again


def meet(g):
    """Walks the world map until something attacks; its enemies' [HP, most]."""
    ways = "LR" if g.which == "tbs" else "UD"
    for i in range(160):
        before = g.hero()
        g.run(60, "DLDL"[i] if i < 4 and g.which == "tbs" else ways[i % 2])
        if g.battle():
            g.until(g.foes, 600)
            g.run(300)
            return g.foes()
        if i % 2 and i > 4 and before == g.hero():          # against a mountain
            ways = "UD" if ways == "LR" else "LR"
    raise RuntimeError(f"more than two minutes on the world map without a fight, now at {g.hero()} in room {g.room()}")


def fought(g, wrong, name):
    """Plain attacks until the fight they are in is over; experience must come. An enemy may run away, then the next one counts."""
    before = sum(u["exp"] for u in g.party())
    for _ in range(4):
        if g.fight() is None:
            g.shot(name)
            return wrong.append("the fight does not end")
        g.until(lambda: g.mode() == "free", 3000, 60, "B")
        if sum(u["exp"] for u in g.party()) > before:
            return
        meet(g)
    g.shot(name)
    wrong.append("four fights give no experience")


def hard(view, mark, G):
    """Hard Mode: after a save and Continue the same enemy has half as much HP again as on Normal."""
    met, wrong = [], []
    for difficulty in (0, 1):
        with G(view) as g:
            begin(g, difficulty)
            again = save_and_continue(g, view)
        with again as g:
            met.append(meet(g))
            if difficulty:
                fought(g, wrong, "hard-fight")
            wrong += g.complaints()
    if not met[0] or [[a * 3 // 2, b * 3 // 2] for a, b in met[0]] != met[1]:
        wrong.append(f"enemies had {met[0]} (HP, most) on Normal and have {met[1]} on Hard, not half as much again")
    return wrong


def randomizer(view, mark, G):
    """Everything random: the save notes every choice, the heroes know other Psynergy than usual, a fight can be won, and the run is
    the same one after a save and Continue. Without, the save holds nothing of it. The seed differs each time (so its memory is not compared); a failure names it.
    That chests, shops, coins and Djinn differ is not looked at."""
    def psynergy(g):
        return [g.read(g.UNITS + 332 * i + 0x58, 0x80) for i in g.members()]
    with G(view) as g:
        begin(g)
        if any(g.read(RUN, 16)):
            return [f"a game without anything random has a run: {g.read(RUN, 16).hex()}"]
        usual = psynergy(g)
    with G(view) as g:
        g.marked = False
        begin(g, random=True)
        run, party = g.read(RUN, 16), g.party()
        if run[4:5] != b"R" or g.room() != 2:
            g.shot("randomizer")
            return [f"the random run does not begin: room {g.room()}, run {run.hex()}"]
        g = save_and_continue(g, view)
        with g:
            # random_psynergy_format.h: everything but Bargains and Scaled, and Djinn; Fair Play's switches start on.
            wrong = [] if run[6] == 0xD7 and run[3] & 4 else [f"the save does not note every choice: {run.hex()}"]
            if psynergy(g) == usual:
                wrong.append("the heroes know the usual Psynergy")
            if g.read(RUN, 16) != run or [(u["name"], u["lv"], u["held"], u["set"]) for u in g.party()] != \
                    [(u["name"], u["lv"], u["held"], u["set"]) for u in party]:
                wrong.append("after Continue the run or the party is another")
            meet(g)
            fought(g, wrong, "randomizer-fight")
            wrong += g.complaints()
            return wrong + ([f"the run was {run.hex()}"] if wrong else [])


def challenge(view, mark, G):
    """Challenge Mode, Solo: only the chosen hero stands, also after a save, Continue and a fight."""
    def alone(g, when):
        hp = [u["hp"] for u in g.party()]
        return [] if hp[0] > 0 and not any(hp[1:]) and len(hp) > 1 else [f"{when} the party's HP are {hp}"]
    with G(view) as g:
        begin(g)
        if any(g.read(CHALLENGE, 4)) or not all(u["hp"] for u in g.party()):
            return ["a game without a challenge has one"]
    with G(view) as g:
        begin(g, solo=True)
        wrong = alone(g, "at the start")
        rule = g.read(CHALLENGE, 4)
        g = save_and_continue(g, view)
        with g:
            wrong += alone(g, "after Continue")
            if g.read(CHALLENGE, 4) != rule or rule[0] != 0xC1:
                wrong.append(f"the challenge was {rule.hex()}, is {g.read(CHALLENGE, 4).hex()}")
            # Alone at level 1 he can lose, and enemies run from him: one blow has to do.
            b = g.UNITS + 332 * g.members()[0]
            g.poke([(b + o, struct.pack("<H", v)) for o, v in ((16, 3000), (24, 600), (26, 600), (28, 600), (52, 3000), (56, 3000))])
            meet(g)
            fought(g, wrong, "challenge-fight")
            return wrong + alone(g, "after a fight") + g.complaints()


HALL = {"tbs": 190, "tla": 312}                             # the Battle Arena's hall, entered by the game's own scene code


def to_receptionist(g):
    g.new_game(True)
    g.run(100)
    g.warp(HALL[g.which], 0)
    g.run(300)
    for frames, key in (45, "D"), (64, "L"), (40, "U"):     # round the counter's corner
        g.run(frames, key)


def choose_one(g):
    """Battle a monster, choose, match the party's strength, the first of the list, no other, fight."""
    for k in "AAAAARAA":
        g.tap(k, 90, 6)
    g.run(100)


def custom_battle(view, mark, G):
    """Custom Battle: one opponent chosen with the receptionist, into the circle, and won. Switched off, she asks nothing more."""
    with G(view, options={"CustomBattle": 0}) as g:
        to_receptionist(g)
        for k in "AA":
            g.tap(k, 90, 6)
        g.run(100)
        if not g.flag(0x173) or "[custom-battle]" in g.log():
            return ["switched off, Yes to a monster does not arrange the game's own fight"]
    wrong = []
    with G(view, options={"CustomBattle": 1}) as g:
        to_receptionist(g)
        choose_one(g)
        if "1 opponents chosen" not in g.log():
            g.shot("custom-battle-choice")
            return ["no opponent was chosen"]
        for _ in range(3):
            g.tap("B", 120, 6)
        for frames, key in (14, "D"), (40, "R"), (20, "U"), (15, "R"), (40, "U"):
            g.run(frames, key)
            g.run(30)
        for _ in range(12):                                 # "Good luck!", and through the gate
            g.tap("A", 60, 6)
            g.run(30, "U")
            if g.battle():
                break
        g.run(400)
        if not g.battle() or len(g.foes()) != 1:
            g.shot("custom-battle")
            return [f"the fight with the one chosen opponent does not come: {g.foes() if g.battle() else 'no fight'}"]
        mark("fight", g)
        if g.fight() is None:
            wrong.append("the fight does not end")
        g.run(300)
        if g.room() != HALL[g.which]:
            wrong.append(f"after the fight the party is in room {g.room()}")
        return wrong + g.complaints()


def blows(g):
    """Plain attacks until the fight is over: every change of anybody's HP in order, and the frames it took."""
    out, frames = [], 0
    while g.battle() and frames < 20000:
        for held in ("A", "", "", ""):
            g.run(6, held)
            frames += 6
            if g.battle():
                now = [u["hp"] for u in g.party()], [f[0] for f in g.foes()]
                if not out or out[-1] != now:
                    out.append(now)
    return out, frames


def battle_speed(view, mark, G):
    """Battle Speed: the same fight at 1x, 2x and 4x takes less time each, and ends with the same HP, experience and coins."""
    ends, times = [], []
    for speed in (0, 1, 2):
        with G(view, options={"BattleSpeed": speed}) as g:
            begin(g)
            meet(g)
            _, frames = blows(g)
            g.until(lambda: g.mode() == "free", 3000, 60, "B")
            ends.append([(u["hp"], u["exp"]) for u in g.party()] + [g.coins()])
            times.append(frames)
    wrong = [] if ends[0] == ends[1] == ends[2] else [f"HP and experience, coins after the fight: {ends}"]
    return wrong + ([] if times[0] > times[1] > times[2] else [f"the fight took {times} frames"])


def rewards(view, mark, G):
    """The cheats for experience and coins: the same fight pays twice as much of both at 2x."""
    paid = []
    for options in (None, {"ExpMultiplier": 3, "CoinMultiplier": 3}):      # the steps of reward_cheats.h: 3 is 2x
        with G(view, options=options) as g:
            begin(g)
            had = [u["exp"] for u in g.party()] + [g.coins()]
            meet(g)
            g.fight()
            g.until(lambda: g.mode() == "free", 3000, 60, "B")
            paid.append([b - a for a, b in zip(had, [u["exp"] for u in g.party()] + [g.coins()])])
    return [] if all(a > 0 and 2 * a == b for a, b in zip(*paid)) else [f"experience and coins won: {paid[0]}, at 2x {paid[1]}"]


def walking_speed(view, mark, G):
    """Walking speed, set in Pause, Quality of Life: at 2x the hero gets twice as far."""
    far = []
    for right in (0, 2):                                    # Normal, 1.5x, 2x
        with G(view) as g:
            begin(g)
            g.keys("ST*4 .*60 D .*30 A .*60" + " R .*20" * right)
            g.shot(f"walking-speed-{g.which}-{right}")
            g.keys("B .*60 B .*60 B .*60")
            g.warp({"tbs": 5, "tla": 44}[g.which], 1)
            g.run(300)
            best = 0
            for k in "ULRU":                                # not down: there is the way out
                a = g.hero()
                g.run(24, k)
                b = g.hero()
                dots = abs(a[0] - b[0]) + abs(a[1] - b[1]) if a and b else 0
                best = max(best, dots if dots < 150 else 0)    # more is a door
                g.run(10)
            far.append(best)
    return [] if 0 < far[0] < 100 and 1.7 <= far[1] / far[0] <= 2.3 else [f"24 frames of walking: {far[0]} dots, at 2x {far[1]}"]


def autosave(view, mark, G):
    """Autosave: walking into another place saves by itself into the first file of the list, from where Continue goes on; the player's
    own file stays as it was. Off, that file is empty."""
    wrong, inside = [], {"tbs": 5, "tla": 46}[G.which]
    for on in (0, 1):
        with G(view, options={"Autosave": on}) as g:
            begin(g)                                        # its last question starts on the setting, and is only confirmed
            for k, wait in (("ST", 90), ("A", 90), ("A", 100), *((("L", 60), ("A", 300)) if g.which == "tbs" else (("", 300),)),
                            ("B", 60), ("B", 60), ("B", 60)):
                g.tap(k, wait, 6)
            coins = g.coins()
            g.poke([(g.COINS, struct.pack("<I", 1234))])    # so that the two saves can be told apart
            if G is LostAge:
                g.warp(44, 1)                               # in Madra, before a door; it counts as a loaded game and is not saved
            g.run(250)
            g.run(90, "U")
            g.run(250)
            if g.room() != inside:
                g.shot(f"autosave-{G.which}-way")
                return [f"walking up leads to room {g.room()}, not {inside}"]
        with G(view, save=g.save_path) as again:
            again.run(700)
            for k in ("ST", "ST", "A", "A") if G is LostAge else ("ST", "ST", "A"):
                again.tap(k, 150, 6)
            if not on:                                      # the list opens on the newest file
                again.keys("U .*60")
            again.shot(f"autosave-{G.which}-{on}")
            again.keys("A .*400")
            here = again.room(), again.coins()
            if on and here != (inside, 1234):
                wrong.append(f"the Autosave file continues in room {here[0]} with {here[1]} coins, not in {inside} with 1234")
            if not on and here[0] == inside:
                wrong.append("off, there is an Autosave")
        if on:                                              # the player's own file, below it
            with G(view, save=g.save_path) as again:
                again.run(700)
                for k in ("ST", "ST", "A", "A") if G is LostAge else ("ST", "ST", "A"):
                    again.tap(k, 150, 6)
                again.keys("D .*60")
                again.shot(f"autosave-{G.which}-own-file")
                again.keys("A .*400")
                if (again.room(), again.coins()) != (WORLD, coins):
                    wrong.append(f"the player's own file continues in room {again.room()} with {again.coins()} coins, not {coins}")
    return wrong


def enemy_hp_bar(view, mark, G):
    """The enemy's HP bar shows over the enemy to be attacked, and it and the trackers change nothing in the game's memory. The trackers'
    own windows need a real one, so they are not seen here."""
    seen = []
    for on in (0, 1):
        with G(view, options=dict(EnemyHpBar=on, DjinnTracker=on, TreasureTracker=on)) as g:
            begin(g)
            meet(g)
            for _ in range(4):                              # up to the choice of whom to attack
                g.tap("A", 60, 6)
            state = {k: v for k, v in g.state().items() if k != "picture"}
            seen.append((state, g.shot(f"hp-bar-{g.which}-{on}")))
    (off, (w, _, before)), (on, (_, _, after)) = seen
    wrong = [f"memory differs in {[k for k in off if off[k] != on[k]]}"] if off != on else []
    dots = [(i // 3 % w, i // 3 // w) for i in range(0, len(before), 3) if before[i:i + 3] != after[i:i + 3]]
    if not dots:
        return wrong + ["no HP bar"]
    wide, high = (max(d[i] for d in dots) - min(d[i] for d in dots) + 1 for i in (0, 1))
    return wrong + ([] if 30 <= wide <= 44 and 8 <= high <= 14 else [f"the pictures differ in {wide}x{high} dots, not in a bar of 40x12"])


def walk_through_walls(view, mark, G):
    """The cheat Walk through walls: in a room the hero gets past where he stood against a wall, and off again he does not. In a
    Challenge Mode game the cheat stays off."""
    def ways(cheat, solo):
        with G(view, options={"WalkThroughWalls": cheat}) as g:
            begin(g, solo=solo)
            g.warp({"tbs": 5, "tla": 44}[g.which], 1)
            g.run(300)
            room, start, far = g.room(), g.dir + "/start.st", []
            g.store(start)
            for k in "ULR":                                 # not down: there is the way out
                g.load(start)
                a = g.hero()
                best = 0
                for _ in range(20):                         # until a door or 200 frames; a jump is a door
                    g.run(10, k)
                    b = g.hero()
                    if g.room() != room or not b:
                        break
                    dots = abs(a[0] - b[0]) + abs(a[1] - b[1])
                    if dots > best + 60:
                        break
                    best = max(best, dots)
                far.append(best)
            g.shot(f"walls-{g.which}-{cheat}-{int(solo)}")
            return far, g.complaints()
    (off, wrong), (on, more), (solo_off, _), (solo_on, _) = ways(0, False), ways(1, False), ways(0, True), ways(1, True)
    wrong += more
    if not any(b > a + 24 for a, b in zip(off, on)):
        wrong.append(f"200 frames up, left and right: {off} dots, with the cheat {on}")
    if solo_off != solo_on:
        wrong.append(f"in a Challenge Mode game: {solo_off} dots, with the cheat {solo_on}")
    return wrong


def music_choice(view, mark, G):
    """Music picked for a place: another song is heard there. With the choices switched off it sounds and plays as if none were made, also
    where they were never switched on: up to 0.9.6 the game kept picks without that. (The
    memory is compared before the test's own way into the place, which loads a savestate: once a player has used the switch, a song
    starts anew after loading, on purpose; area_music.h, on_load.)"""
    picks = {f"AreaMusic_{i}_0": -5 for i in range(400)}    # every place another song, by one fixed shuffle
    heard = []
    for options in (None, dict(picks, AreaMusic=1), dict(picks, AreaMusic=0), picks):
        with G(view, options=options) as g:
            begin(g)
            before = g.state()
            g.warp({"tbs": 5, "tla": 44}[g.which], 1)
            g.run(400)
            heard.append((g.listen(120), before))
            if options and g.complaints():
                return g.complaints()
    (none, before), (picked, _), *silent = heard
    wrong = [] if any(none) and any(picked) else ["there is no music to hear"]
    if picked == none:
        wrong.append("the picked song is not heard")
    for how, (off, after) in zip(("switched off", "never switched on"), silent):
        if off != none or before != after:
            wrong.append(f"{how}, the picks still change something: sound {off != none}, {[k for k in before if before[k] != after[k]]}")
    return wrong


HERB = 180                                                 # item number and what it heals, in both games
HERB_HP = 50


def second_screen(view, mark, G):
    """Android's second screen, asked without its display (companion_bridge.h): it tells what the memory says; Cure and a Herb do what the
    game's own menu does, at the same cost, or nothing when nobody is hurt or nobody can walk; showing it alone changes nothing."""
    wrong, ends = [], []
    for on in (0, 1):                                       # the same minute with and without it
        with G(view) as g:
            begin(g)
            g.c(cmd="second_screen", on=on)
            for keys in ("D*40", "L*40", "ST .*60 B .*60", "U*40", ".*120"):
                g.keys(keys)
            ends.append({k: v for k, v in g.state().items() if k != "picture"})
            wrong += g.complaints()
    with G(view) as g:                                      # power-on to the title screen: the memory already holds a new game's party
        for i in range(70):
            g.run(10)
            shown = g.c(cmd="second_screen", on=1)["game"]
            if shown:
                wrong.append(f"no file is loaded, at frame {10 * i + 10} it shows {[h['n'] for h in shown['party']]}")
                break
    if ends[0] != ends[1]:
        wrong.append(f"showing it changes the memory: {[k for k in ends[0] if ends[0][k] != ends[1][k]]}")

    with G(view) as g:
        begin(g)
        g.keys("ST .*60 B .*60")                            # who has opened no menu yet does not count as walking
        who = g.members()[0]
        at = g.UNITS + 332 * who

        def told():
            """What the screen is told, after the game had time to tell it."""
            g.run(12)
            return g.c(cmd="second_screen", on=1)

        def tap(kind, arg):
            """The answer to a tap. A tap that waits 0.4 s is dropped, which a busy computer can bring about."""
            before = told()["report"]["n"]
            for _ in range(5):
                g.c(cmd="second_screen", on=1, tap=kind, arg=arg)
                g.run(2)
                now = told()["report"]
                if now["n"] != before:
                    return now["ok"], now["t"]
            return None, ""

        told()
        shown, party = told()["game"], g.party()
        if not shown:
            return wrong + ["it is told nothing"]
        if [(h["n"], h["lv"], h["hp"], h["mhp"], h["pp"], h["mpp"]) for h in shown["party"]] != \
                [(u["name"], u["lv"], u["hp"], u["hpmax"], u["pp"], u["ppmax"]) for u in party] or shown["coins"] != g.coins():
            wrong.append(f"told {shown['party']} and {shown['coins']} coins, in the memory {party} and {g.coins()}")
        if [(d["by"], d["e"], d["set"]) for d in sorted(shown["djinn"], key=lambda d: (d["by"], d["e"]))] != \
                [(i, e, bool(u["set"][e] >> n & 1)) for i, u in sorted(zip(g.members(), party)) for e in range(4) for n in range(32) if u["held"][e] >> n & 1]:
            wrong.append(f"told the Djinn {shown['djinn']}, in the memory {[(u['held'], u['set']) for u in party]}")
        cure = next((p for p in shown["psy"] if p["n"] == "Cure"), None)
        if not cure or not shown["field"]:
            return wrong + [f"no Cure to tap, or no control: {shown}"]

        items = g.read(at + 0xD8, 30)
        slot = next(i for i in range(15) if not items[2 * i] | items[2 * i + 1] << 8)
        g.poke([(at + 0x38, struct.pack("<h", 10)), (at + 0xD8 + 2 * slot, struct.pack("<H", HERB))])
        g.run(30)
        start = g.dir + "/start.st"
        g.store(start)
        pp = g.unit(who)["pp"]

        for _ in range(5):                                  # Menu, Psynergy, the first hero, Cure, on the same hero
            g.tap("A", 60)
        g.run(60)
        menu = g.unit(who)
        g.load(start)
        how = tap("heal", cure["id"] | who << 16)
        now = g.unit(who)
        # The amount has a little chance in it, a few points.
        if not how[0] or now["pp"] != pp - cure["pp"] or menu["pp"] != now["pp"] or not 10 < now["hp"] <= now["hpmax"] or abs(now["hp"] - menu["hp"]) > 8:
            wrong.append(f"Cure: {how}, 10 HP {now['hp']} and {pp} PP {now['pp']}; by the menu {menu['hp']} and {menu['pp']}")

        g.load(start)
        use = slot | who << 4 | who << 8 | HERB << 12
        how = tap("use", use)
        now, left = g.unit(who), g.u16(at + 0xD8 + 2 * slot)
        if not how[0] or now["hp"] != min(now["hpmax"], 10 + HERB_HP) or left or now["pp"] != pp:
            wrong.append(f"Herb: {how}, 10 HP {now['hp']}, its place in the bag holds {left}, {pp} PP {now['pp']}")
        how = tap("use", use)                               # it is gone now
        if how[0] is not False or g.unit(who) != now:
            wrong.append(f"a Herb that is gone: {how}, {now['hp']} HP {g.unit(who)['hp']}")

        g.load(start)
        g.poke([(at + 0x38, struct.pack("<h", now["hpmax"]))])
        g.run(30)
        for kind, arg in (("heal", cure["id"] | who << 16), ("use", use)):
            before = g.unit(who), g.read(at + 0xD8, 30)
            how = tap(kind, arg)
            if how[0] is not False or (g.unit(who), g.read(at + 0xD8, 30)) != before:
                wrong.append(f"{kind} with full HP: {how}, it cost something: {(g.unit(who), g.read(at + 0xD8, 30)) != before}")

        g.load(start)
        g.keys("ST .*60")                                   # the game's own menu is open
        before = g.unit(who)
        how = tap("heal", cure["id"] | who << 16)
        if how[0] is not False or g.unit(who) != before:
            wrong.append(f"Cure while the menu is open: {how}, {before['hp']} HP {g.unit(who)['hp']}")
        mark("second screen", g)
        wrong += g.complaints()
    return wrong


def cases(which):
    """[(name, scene, view)] for scenes.py."""
    G = {"tbs": Game, "tla": LostAge}[which]
    return [(("lost age " if which == "tla" else "") + "beta " + f.__name__.replace("_", " "),
             lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (hard, randomizer, challenge, custom_battle)] + \
        [(("lost age " if which == "tla" else "") + "option " + f.__name__.replace("_", " "),
          lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (battle_speed, rewards, walking_speed, walk_through_walls, music_choice, autosave, enemy_hp_bar, second_screen)]
