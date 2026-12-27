"""The program's own modes and options, a few basic checks each: it starts, saves and loads, a fight can be fought, and it does what its
name says. That a mode which is off changes nothing is shown by all other scenes, which play with everything off, and by `original`."""
import random
import struct

from game import WORLD, Game, LostAge

# Payload bytes the modes use in a save file, in both games: part of the work memory from 0x02000000 on.
CHALLENGE, RUN = 0x02000028, 0x02000030                    # Challenge Mode's four, then the random run and shuffled equipment, 16


def begin(g, difficulty=0, everything_random=False, heroes=0):
    """New Game with these answers, the opening skipped. `difficulty` counts down from Normal; everything_random: all
    there is to tick, and every question it leads to answered with its first row; heroes: a challenge with the first so many of the list."""
    g.run(700)
    names = "ST A D A" if g.which == "tbs" else "ST A D A R A A"
    ticks = "A D A D A D A D A D D A ST" if everything_random else "ST"    # Weapons, Armor, Items, Coins, Psynergy, (Enemy Skills,) Djinn
    follow = "A A U A A" if everything_random else ""                  # stats: Off, prices: Normal, Fair Play: Continue, Play this seed
    # Solo, Duo or Triple, then the heroes from the top of the list; or the whole party.
    chosen = "D " * heroes + "A " + "A D " * heroes if heroes else "A"
    chosen = chosen.strip().removesuffix(" D")
    last = "D A ST" if g.which == "tbs" else "A ST"         # skip the opening
    for k in " ".join((names, "D " * difficulty + "A", ticks, follow, chosen, last, "A")).split():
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
        begin(g, everything_random=True)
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
    """Challenge Mode with one, two and three heroes: only those chosen stand, also after a save, Continue and a fight."""
    with G(view) as g:
        begin(g)
        if any(g.read(CHALLENGE, 4)) or not all(u["hp"] for u in g.party()):
            return ["a game without a challenge has one"]
    wrong = []
    for size in (1, 2, 3):
        def standing(g, when):
            """The heroes who have joined and are among those chosen, and nobody else."""
            up, chosen = [i for i in g.members() if g.unit(i)["hp"]], [i for i in g.members() if i in picks]
            return [] if up == chosen and up else [f"{size} chosen: {when} heroes {up} stand of {g.members()}, not {chosen}"]
        with G(view) as g:
            begin(g, heroes=size)
            rule = g.read(CHALLENGE, 4)
            picks = [rule[1] >> 4, rule[1] & 15, rule[2] >> 4][:size]           # challenge_format.h
            if rule[0] != 0xC0 | size or len({p for p in picks if p < 8}) != size:
                g.shot(f"challenge-{size}")
                wrong.append(f"{size} chosen: the save says {rule.hex()}")
                continue
            wrong += standing(g, "at the start")
            g = save_and_continue(g, view)
            with g:
                wrong += standing(g, "after Continue")
                if g.read(CHALLENGE, 4) != rule:
                    wrong.append(f"the challenge was {rule.hex()}, is {g.read(CHALLENGE, 4).hex()}")
                # Alone at level 1 he can lose, and enemies run from him: one blow has to do.
                b = g.UNITS + 332 * next(i for i in g.members() if i in picks)
                g.poke([(b + o, struct.pack("<H", v)) for o, v in ((16, 3000), (24, 600), (26, 600), (28, 600), (52, 3000), (56, 3000))])
                meet(g)
                fought(g, wrong, f"challenge-{size}-fight")
                wrong += standing(g, "after a fight") + g.complaints()
    return wrong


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


def long_fight(g):
    """The fight they are in, made long: everybody can take many blows. The game counts the numbers it fights with from these."""
    hp, foes = struct.pack("<H", 900), struct.pack("<H", 240)
    at = g.u32(g.FOES)
    g.poke([(g.UNITS + 332 * i + o, hp) for i in g.members() for o in (0x10, 0x34, 0x38)]
           + [(at + 332 * i + o, foes) for i in range(len(g.foes())) for o in (0x10, 0x34, 0x38)])


def blows(g):
    """Plain attacks until the fight is over: every change of anybody's HP in order, looked at after each picture, and the pictures it
    took. At 4x a picture is four frames of the fight; two blows are much further apart."""
    out, pictures = [], 0
    while g.battle() and pictures < 30000:
        g.run(1, "A" if pictures % 12 < 3 else "")
        pictures += 1
        if g.battle():
            now = [u["hp"] for u in g.party()], [f[0] for f in g.foes()]
            if not out or out[-1] != now:
                out.append(now)
    return out, pictures


def battle_speed(view, mark, G):
    """Battle Speed: at 2x and 4x the same fight goes the same way as at 1x, blow by blow, takes less time, and pays the same."""
    seen = []
    for speed in (0, 1, 2):
        with G(view, options={"BattleSpeed": speed}) as g:
            begin(g)
            meet(g)
            long_fight(g)
            went, pictures = blows(g)
            # Before the first blow the game counts everybody's numbers anew, one after another or in one picture.
            while len(went) > 1 and went[0][1] == went[1][1]:
                del went[0]
            g.until(lambda: g.mode() == "free", 3000, 60, "B")
            seen.append((went, [(u["hp"], u["exp"]) for u in g.party()] + [g.coins()], pictures))
    wrong = []
    if len(seen[0][0]) < 15:
        wrong.append(f"only {len(seen[0][0])} blows: this shows little")
    for name, (went, end, _) in zip(("2x", "4x"), seen[1:]):
        if went != seen[0][0]:
            n = next((i for i, (a, b) in enumerate(zip(went, seen[0][0])) if a != b), min(len(went), len(seen[0][0])))
            wrong.append(f"at {name} blow {n} of {len(seen[0][0])} is another: HP {went[n:n + 2]}, at 1x {seen[0][0][n:n + 2]}")
        if end != seen[0][1]:
            wrong.append(f"at {name} HP, experience and coins afterwards are {end}, at 1x {seen[0][1]}")
    times = [s[2] for s in seen]
    return wrong + ([] if times[0] > times[1] > times[2] else [f"the fight took {times} pictures"])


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


def set_walking_speed(g, right):
    """Pause, Quality of Life, its first row: 1 is 1.5x, 2 is 2x, 3 is 3x."""
    g.keys("ST*4 .*60 D .*30 A .*60" + " R .*20" * right + " B .*60 B .*60 B .*60")


def trail(g, keys, n, every):
    """Where the hero is while the keys are held: [(room, (x, y, height, layer))]."""
    out = []
    for _ in range(0, n, every):
        g.run(every, keys)
        out.append((g.room(), g.hero()))
    return out


def beside(a, b):
    return a[0] == b[0] and a[1] and b[1] and max(abs(a[1][0] - b[1][0]), abs(a[1][1] - b[1][1])) <= 8 and abs(a[1][2] - b[1][2]) <= 8


def walking_speed(view, mark, G):
    """Walking speed: at 1.5x, 2x and 3x the hero gets clearly farther, never more than so much, and nowhere he does not get on Normal. Two games stand at the same
    spot, one holds a button at the higher speed, the other holds it longer; every spot of the first must be on the way of the second, and
    whoever leaves the room must come to the same one. Rooms and ways are chosen by chance, always the same."""
    wrong, rooms = [], {"tbs": ((5, 1), (6, 1), (30, 1), (60, 1), (2, 1)), "tla": ((44, 1), (45, 2), (20, 1), (14, 1), (102, 1))}[G.which]
    for right, factor in (1, 1.5), (2, 2), (3, 3):
        chance, farther, tried, ratios = random.Random(right), 0, 0, []
        with G(view) as slow, G(view) as fast:
            begin(slow)
            begin(fast)
            set_walking_speed(fast, right)
            here, home = fast.dir + "/here.st", fast.dir + "/home.st"
            for room, entrance in rooms:
                fast.warp(room, entrance)
                fast.run(300)
                if fast.room() != room or not fast.hero():
                    wrong.append(f"room {room} is not there")
                    fast.load(home)
                    continue
                fast.store(home)
                for _ in range(12):
                    keys, n = chance.choice("UDLR") + chance.choice(("", "", "+B")), chance.choice((12, 24, 48))
                    fast.store(here)
                    start = fast.hero()
                    ran = trail(fast, keys, n, 4) + trail(fast, "", 12, 12)
                    slow.load(here)
                    went = trail(slow, keys, int(n * factor) + 40, 2)
                    away = [p[0] for p in ran + went if p[0] != room]
                    if fast.battle() or slow.battle() or away or not fast.hero():
                        if ran[-1][0] != room and not fast.battle() and not slow.battle():
                            slow.run(200)
                            fast.run(200)
                            if slow.room() != fast.room():
                                wrong.append(f"{factor}x: {keys} for {n} frames from {start} in room {room} leads to room {fast.room()}, on Normal to {slow.room()}")
                        fast.load(home)
                        fast.run(chance.randint(1, 40))
                        continue
                    off = [p for p in ran if not any(beside(p, q) for q in went)]
                    if off:
                        wrong.append(f"{factor}x: {keys} for {n} frames from {start} in room {room} leads to {off[0][1]}, Normal does not come by")
                    # How far in the same time, where nothing is in the way.
                    a, b = (abs(p[1][0] - start[0]) + abs(p[1][1] - start[1]) for p in (ran[n // 4 - 1], went[n // 2 - 1]))
                    free = abs(went[int(n * factor) // 2][1][0] - start[0]) + abs(went[int(n * factor) // 2][1][1] - start[1])
                    if n > 12 and b > n * 0.9 and free > b * factor * 0.9:      # it takes him some frames to get going
                        tried += 1
                        ratios.append(round(a / b, 2))
                        farther += 1 + (factor - 1) / 2 <= a / b <= factor * 1.1
        if tried < 4 or farther < tried * 0.8:
            wrong.append(f"{factor}x: so much farther in {farther} of {tried} ways that are free: {ratios}")
    return wrong


COUNTER = {"tbs": 0x02000478, "tla": 0x02000498}            # grows with each step; the next fight comes at a limit


def encounters(view, mark, G):
    """Encounters: on the same way the first fight comes twice as late at Half, twice as early at Double, and at Off not at all."""
    took, most = [], 7200
    for rate in (0, 1, 3, 2):                               # Normal, Half, Double, Off
        with G(view, options={"EncounterRate": rate}) as g:
            begin(g)
            g.poke([(COUNTER[g.which], bytes(4))])
            n = 0
            while n < most and not g.battle():
                g.run(10, ("LR" if g.which == "tbs" else "UD")[n // 60 % 2])
                n += 10
            took.append(n)
    normal, half, double, off = took
    wrong = [] if off == most else [f"at Off a fight came after {off} frames"]
    if not normal < most or not 1.7 <= half / normal <= 2.3 or not 1.7 <= normal / double <= 2.3:
        wrong.append(f"the first fight came after {normal} frames, at Half after {half}, at Double after {double}")
    return wrong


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


def cases(which):
    """[(name, scene, view)] for scenes.py."""
    G = {"tbs": Game, "tla": LostAge}[which]
    return [(("lost age " if which == "tla" else "") + "beta " + f.__name__.replace("_", " "),
             lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (hard, randomizer, challenge, custom_battle)] + \
        [(("lost age " if which == "tla" else "") + "option " + f.__name__.replace("_", " "),
          lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (battle_speed, rewards, walking_speed, encounters, autosave, enemy_hp_bar)]
