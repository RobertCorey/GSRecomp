"""The program's own modes and options, a few basic checks each: it starts, saves and loads, a fight can be fought, and it does what its
name says. That a mode which is off changes nothing is shown by all other scenes, which play with everything off, and by `original`."""
import random
import struct

import game
import seamless
from game import WORLD, Game, LostAge

# Payload bytes the modes use in a save file, in both games: part of the work memory from 0x02000000 on.
CHALLENGE, RUN = 0x02000028, 0x02000030                    # Challenge Mode's four, then the random run and shuffled equipment, 16


def begin(g, difficulty=0, everything_random=False, heroes=()):
    """New Game with these answers, the opening skipped. `difficulty` counts down from Normal; everything_random: all
    there is to tick, and every question it leads to answered with its first row; heroes: a challenge with these
    of the list, counted from 0."""
    g.run(700)
    names = "ST A D A" if g.which == "tbs" else "ST A D A R A A"
    ticks = "A D A D A D A D A D D A ST" if everything_random else "ST"    # Weapons, Armor, Items, Coins, Psynergy, (Enemy Skills,) Djinn
    follow = "A A U A A" if everything_random else ""                  # stats: Off, prices: Normal, Fair Play: Continue, Play this seed
    chosen, row = "D " * len(heroes) + "A", 0               # the whole party; Solo, Duo or Triple, and then who
    for n in heroes:
        chosen += (" D" if n > row else " U") * abs(n - row) + " A"
        row = n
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


def hard_switched(view, mark, G):
    """Difficulty in the settings of a game that has begun: A keeps it and it is saved, B leaves it as it was, and back on Normal the same enemy
    has what it always had."""
    def settings(g, turns, last="A"):
        for k in ("ST", "D", "D", "A", "D", "D", "D", "D", *turns, last, "B", "B", "B"):
            g.tap(k, 60, 6)

    wrong, saves, met = [], {}, {}
    # name: (which save it starts from, turns of the row, key that ends it). All take the same time, so that the same enemy comes.
    for name, start, turns, last in (("on", None, "RR", "A"), ("still on", "on", "RL", "A"), ("off again", "on", "LL", "A"), ("given up", "on", "LL", "B")):
        with G(view) as g:
            if start is None:
                begin(g)
                settings(g, turns, last)
                g = save_and_continue(g, view)
                g.close()
                saves[name] = g.save_path
                continue
        with G(view, save=saves[start]) as g:
            if not g.resume():
                return ["the save does not go on"]
            settings(g, turns, last)
            met[name] = meet(g)
            mark(name, g)
            wrong += g.complaints()
    hard, off, same = met["still on"], met["off again"], met["given up"]
    if hard != [[a * 3 // 2, b * 3 // 2] for a, b in off]:
        wrong.append(f"enemies had {hard} (HP, most) on Hard and have {off} back on Normal, not two thirds")
    if same != hard:
        wrong.append(f"after B the enemies have {same}, before it {hard}")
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


# Who is chosen, by row of the list; somebody who is there from the start is always left out. The lists are Isaac, Garet, Ivan, Mia, and
# Felix, Jenna, Sheba, Piers, Isaac, Garet, Ivan, Mia; the last choice there, No 2nd party, has four.
CHOICES = {"tbs": ((1,), (3, 1), (1, 3, 2)), "tla": ((1,), (3, 1), (2, 3, 5), (1, 3, 4, 7))}
WHO = {"tbs": (0, 1, 2, 3), "tla": (4, 5, 6, 7, 0, 1, 2, 3)}           # hero by row


def everybody(g):
    """All who have joined, in the party's order; Game.members() names only the four in front."""
    flags = g.u8(g.FLAGS)
    return list(g.read(g.PARTY, bin(flags).count("1")))


def challenge(view, mark, G):
    """Challenge Mode with one, two and three heroes, in The Lost Age also four: only those chosen stand, and not whoever is there anyway:
    at the start, after a save, Continue and a fight, and when somebody joins who was not chosen."""
    with G(view) as g:
        begin(g)
        if any(g.read(CHALLENGE, 4)) or not all(u["hp"] for u in g.party()):
            return ["a game without a challenge has one"]
    wrong = []
    for rows in CHOICES[G.which]:
        picks, size = [WHO[G.which][n] for n in rows], len(rows)

        def standing(g, when):
            """Heroes who have joined stand when they are among those chosen, and nobody else; both kinds must be there."""
            there = everybody(g)
            up, chosen = [i for i in there if g.unit(i)["hp"]], [i for i in there if i in picks]
            return [] if up == chosen and up and up != there else [f"{picks} chosen: {when} heroes {up} stand of {there}"]
        with G(view) as g:
            begin(g, heroes=rows)
            rule = g.read(CHALLENGE, 4)
            if rule[0] != 0xC0 | size or [rule[1] >> 4, rule[1] & 15, rule[2] >> 4, rule[2] & 15][:size] != picks:   # challenge_format.h
                g.shot(f"challenge-{g.which}-{size}")
                wrong.append(f"{picks} chosen: the save says {rule.hex()}")
                continue
            wrong += standing(g, "at the start")
            g = save_and_continue(g, view)
            with g:
                wrong += standing(g, "after Continue")
                if g.read(CHALLENGE, 4) != rule:
                    wrong.append(f"the challenge was {rule.hex()}, is {g.read(CHALLENGE, 4).hex()}")
                # Alone at level 1 he can lose, and enemies run from him: one blow has to do.
                b = g.UNITS + 332 * next(i for i in everybody(g) if i in picks)
                g.poke([(b + o, struct.pack("<H", v)) for o, v in ((16, 3000), (24, 600), (26, 600), (28, 600), (52, 3000), (56, 3000))])
                meet(g)
                fought(g, wrong, f"challenge-{g.which}-{size}-fight")
                wrong += standing(g, "after a fight")
                # Somebody joins as the story does it: the flag, and a place at the end of the order.
                new = next((i for i in range(4 if g.which == "tbs" else 8) if i not in everybody(g) and i not in picks), None)
                if new is not None:
                    order = everybody(g) + [new]
                    g.poke([(g.FLAGS, (0xFF, 1 << new)), (g.PARTY, bytes(order))]
                           + [(g.UNITS + 332 * new + o, struct.pack("<H", 100)) for o in (0x34, 0x38)])
                    g.run(120)
                    if new not in everybody(g):
                        wrong.append(f"hero {new} did not join: this shows nothing")
                    wrong += standing(g, f"after hero {new} joined")
                wrong += g.complaints()
    return wrong


def challenge_defeat(view, mark, G):
    """A fight lost in Challenge Mode by a hero the game does not think of: the Sanctum brings back one of the party, and in a challenge that
    has to be the hero who was chosen, or nobody is left to play with. The save of that goes on."""
    wrong = []
    pick = WHO[G.which][1]                                  # Garet or Jenna alone; the game brings back Isaac or Felix
    with G(view) as g:
        begin(g, heroes=(1,))

        def standing(when):
            up = [i for i in everybody(g) if g.unit(i)["hp"]]
            return [] if up == [pick] else [f"{when} heroes {up} stand, not {[pick]}"]
        wrong += standing("at the start")
        meet(g)
        at, foes = g.u32(g.FOES), len(g.foes())
        g.poke([(at + 332 * i + o, struct.pack("<H", 900)) for i in range(foes) for o in (0x10, 0x34, 0x38)])
        for n in range(400):
            if not g.battle():
                break
            if n % 8 == 7:
                g.poke([(g.UNITS + 332 * pick + 0x38, struct.pack("<H", 1))] if g.unit(pick)["hp"] else [])
            g.tap("A", 20)
        else:
            return ["the fight is not lost"]
        g.run(900)
        mark("after it", g)
        wrong += standing("after the lost fight")
        if wrong:
            g.shot(f"challenge-defeat-{g.which}")
        g = save_and_continue(g, view)
        with g:
            wrong += standing("after Continue")
            wrong += g.complaints()
    return wrong


def challenge_revive(view, mark, G):
    """Water of Life and the Sanctum bring back a chosen hero, not one who was left out, and take nothing for trying: no item, no coins."""
    wrong = []
    left, friend = (0, 1) if G.which == "tbs" else (4, 5)
    with G(view) as g:
        begin(g, heroes=(3, 1))
        first, bag = everybody(g)[0], lambda: g.read(g.UNITS + 332 * first + 0xD8, 8)
        hp = lambda: (g.unit(friend)["hp"], g.unit(left)["hp"])
        down = [(g.UNITS + 332 * friend + 0x38, bytes(2)), (g.COINS, struct.pack("<I", 5000))]
        g.poke(down + [(g.UNITS + 332 * first + 0xD8, struct.pack("<3H", 189, 189, 189) + bytes(24))])
        to_left, to_friend = ("R", "R") if g.which == "tbs" else ("RR", "L")        # from the one with the item, who stands first
        for k in "ARRAAAA" + to_left + "A":
            g.tap(k, 60, 6)
        mark("item refused", g)
        if hp() != (0, 0) or bag()[4:6] != struct.pack("<H", 189):
            wrong.append(f"Water of Life for hero {left}, who was left out: HP {hp()}, bag {bag().hex()}")
        for k in to_friend + "A":
            g.tap(k, 60, 6)
        g.run(200)
        if not hp()[0] or hp()[1] or bag()[4:6] == struct.pack("<H", 189):
            wrong.append(f"Water of Life for hero {friend}, who was chosen: HP {hp()}, bag {bag().hex()}")
        for _ in range(6):
            g.tap("B", 40, 6)
        g.warp(*{"tbs": (9, 1), "tla": (12, 1)}[g.which])
        g.run(300)
        g.poke(down)
        for frames, k in ((20, "U"), (16, "R"), (50, "U"), (16, "L"), (30, "U")) if g.which == "tbs" else ((60, "U"),):
            g.run(frames, k)                                # to the healer
        for _ in range(24):
            if g.coins() < 5000:
                break
            g.tap("A", 90, 6)
        paid = g.coins()
        if not hp()[0] or hp()[1] or paid == 5000:
            g.shot(f"challenge-revive-{g.which}")
            wrong.append(f"the Sanctum: HP {hp()} of heroes {friend}, chosen, and {left}, left out; {paid} of 5000 coins")
        for _ in range(12):                                 # and again: now nobody needs it
            g.tap("A", 90, 6)
        mark("Sanctum", g)
        if hp()[1] or g.coins() != paid:
            wrong.append(f"the Sanctum once more: HP {hp()}, {g.coins()} coins, before {paid}")
        return wrong + g.complaints()


def challenge_finals(view, mark, G):
    """Colosso's finals begin when Isaac's friends have gone to cheer at the four stages. Those chosen for a challenge stay with him; the
    others still have to go, or no stage has a place left."""
    wrong = []
    for name, ivan, stages, begins in ("Ivan went", 0, 0, True), ("Ivan has not gone", 4, 0, False), ("no place left", 4, 0x1E, True):
        with G(view) as g:
            begin(g, heroes=(3, 1))                         # Mia and Garet; Isaac is there anyway
            for k in ("ST", "B", "B"):
                g.tap(k, 60, 6)
            g.poke([(g.FLAGS, (0xF0, 0x0B | ivan)), (g.PARTY, bytes((3, 0, 1, 2)))])
            g.warp(143, 3)
            g.run(400)
            for _ in range(80):                             # the rules
                if g.mode() == "free":
                    break
                g.tap("B", 50)
            g.poke([(g.FLAGS + (0x200 >> 3), (0xE1, stages))])
            g.run(60, "D")                                  # to the official
            before = g.hero()
            for _ in range(5):
                g.tap("A", 80)
            g.run(60)
            gone = g.hero() is None or abs(g.hero()[0] - before[0]) > 100
            mark(name, g)
            if gone != begins:
                g.shot(f"challenge-finals-{ivan}-{stages}")
                wrong.append(f"{name}: the first final {'begins' if gone else 'does not begin'}")
            wrong += g.complaints()
    return wrong


def modes_and_seamless(view, mark, G):
    """Modes and Seamless Mode. A challenge ends with The Broken Seal: its ending goes on to the credits as if Seamless Mode were off. The Lost
    Age from a game that had Hard Mode asks for itself: Normal is Normal and Hard is Hard. Of the challenges it lets nobody have "Solo" with a
    party that was handed over. What is handed over is the same in both."""
    wrong = []
    if G.which == "tbs":
        with G(view, options=seamless.ON) as g:
            begin(g, heroes=(1,))
            if seamless.to_the_end(g):
                g.shot("challenge-seamless")
                wrong.append("the ending of a challenge asks to save for The Lost Age")
            code = seamless.left(g, 600)
            return wrong + ([] if code is None else [f"the ending of a challenge leaves the game with code {code}"])

    def fill(first, second):                                # the first game's own Hard Mode
        first[0x46A] = 2
    for name, answers in ("plain", "A A A"), ("modes", "D A D A U A A"):
        save = game.WORK + f"/run/seamless-modes-{name}.sav"
        seamless.made_up(save, seamless.HEROES, 4321, fill=fill)
        with seamless.lost_age(view, save, 1) as t:
            wrong += seamless.start_felix(t, answers)
            if wrong:
                return wrong
            wrong += [f"{name}: {w}" for w in seamless.carried(t, seamless.HEROES, 4321)]
            rule, up = t.read(CHALLENGE, 4), [i for i in everybody(t) if t.unit(i)["hp"]]
            if any(rule) or up != everybody(t):
                wrong.append(f"{name}: the save says {rule.hex()}, heroes {up} stand of {everybody(t)}")
            if t.u8(0x020004C7) != (2 if name == "modes" else 0):
                wrong.append(f"{name}: Difficulty is {t.u8(0x020004C7)}")
            meet(t)
            mark(name, t)
            wrong += t.complaints()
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


def into_the_circle(g):
    """From the receptionist to the arena, when a fight is arranged."""
    for _ in range(3):
        g.tap("B", 120, 6)
    g.run(14, "D")
    counter, chance = g.hero()[0], random.Random(1)
    for _ in range(80):                                     # past the counter, then up; round whoever stands in the way
        if g.mode() == "busy":
            break
        x, y = g.hero()[:2]
        side = x < counter + 54
        g.run(8, "R" if side else "U")
        if g.mode() != "busy" and g.hero()[:2] == (x, y):
            g.run(chance.choice((10, 20, 30)) if side else 6, chance.choice("DDL" if side else "LRD"))
    for _ in range(12):                                     # "Good luck!", and through the gate
        g.tap("A", 60, 6)
        g.run(30, "U")
        if g.battle():
            break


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
        into_the_circle(g)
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


def custom_battle_crowded(view, mark, G):
    """Custom Battle with as many of the biggest monsters as fit, against four heroes: more pictures than the console has room for. The menu
    has to get its own all the same, and everybody looks the same in the Console view as in the middle of a wide one."""
    cleared, grants, team = {"tbs": (0x0200044F, 0x03001B10, (0, 1, 2, 3)), "tla": (0x02000021, 0x020036E0, (4, 5, 6, 7))}[G.which]
    with G(view, options={"CustomBattle": 1}) as g:
        to_receptionist(g)
        g.poke([(cleared, b"\1"), (g.FLAGS, (0, sum(1 << i for i in team))), (g.PARTY, bytes(team))]    # every monster is there to choose
               + [(g.UNITS + 332 * i + o, struct.pack("<H", 900)) for i in team for o in (0x10, 0x34, 0x38)])
        for k in "AAAA":
            g.tap(k, 90, 6)
        g.tap("R", 30)                                      # the bosses, and the last of them
        for _ in range(30):
            g.tap("RB", 12)
        for _ in range(12):
            if "opponents chosen" in g.log():
                break
            g.tap("A", 90, 6)
        into_the_circle(g)
        g.run(400)
        if not g.battle():
            g.shot("custom-battle-crowded")
            return ["the fight does not come"]
        table = struct.unpack("<192H", g.read(grants, 384))
        if not any(size > 16 and 0x8000 <= at < 0xFFFF for size, at in zip(table[::2], table[1::2])):
            return ["the pictures fit in the console's memory: this shows nothing"]
        wrong, state = [], g.dir + "/crowded.st"
        g.store(state)
        if len(g.foes()) < 3:
            return [f"no crowd: {g.foes()}"]
        card = dict.fromkeys(("GSR_GPU_FIELD", "GSR_GPU_FIELD_ONLY", "GSR_GPU_FIELD_WIDE"), "0")

        def middle(v, env, frames):
            """240 pixels from the middle, above the text and its blinking arrow, of these pictures in a row."""
            out = []
            with G(v, options={"CustomBattle": 1}, env=env) as other:
                other.load(state)
                for n in frames:
                    other.run(n)
                    w, h, data = other.picture()
                    size, left = len(data) // (w * h), (w - 240) // 2
                    out.append(b"".join(data[(y * w + left) * size:(y * w + left + 240) * size] for y in range(130)))
            return out
        wide = middle("320x160", {}, (3,))[0]
        if middle(view, {}, (3,))[0] != wide:
            wrong.append("the Console view shows other pictures than the middle of the wide view")
        # Without the graphics card a picture comes one earlier, and colours are rounded another way, by a level or two.
        off = min(max(abs(a - b) for a, b in zip(own, wide)) for own in middle(view, card, (2, 1, 1)))
        if off > 16:
            wrong.append(f"the console's own drawing shows other pictures than the graphics card, up to {off} of 255 apart")
        for _ in range(40):
            if commands(g):
                break
            g.tap("A", 30)
        else:
            wrong.append("the menu does not open")
        g.run(60)
        mark("menu", g)
        if any(g.read(0x06000000, 32)):                     # where the menu's pictures went when they got no room
            wrong.append("the empty tile of the background is overwritten")
        if wrong:
            g.shot("custom-battle-crowded")
        return wrong + g.complaints()


def custom_battle_giant(view, mark, G):
    """Custom Battle: of the monsters that are drawn in two halves the games can show one at a time, so a second is not offered, and the fight
    with one of them and somebody else can be won."""
    place, name = {"tbs": (15, b"Fusion Dragon"), "tla": (14, b"Serpent")}[G.which]
    with G(view, options={"CustomBattle": 1}) as g:
        to_receptionist(g)
        g.poke([({"tbs": 0x0200044F, "tla": 0x02000021}[G.which], b"\1")]
               + [(g.UNITS + 332 * i + o, struct.pack("<H", 3000)) for i in g.members() for o in (0x10, 0x34, 0x38)])
        for k in "AAAA":
            g.tap(k, 90, 6)
        g.tap("R", 30)
        for k in ["RB"] * (place // 6) + ["D"] * (place % 6):
            g.tap(k, 12)
        for k in "AAA" + "RAAAA":                           # he, one more, the first that is offered now, no more, fight
            if "opponents chosen" in g.log():
                break
            g.tap(k, 90, 6)
        into_the_circle(g)
        g.run(400)
        at = g.u32(g.FOES)
        names = [g.read(at + 332 * i, 15).split(b"\0")[0] for i in range(2)] if g.battle() else [b"", b""]
        if not names[0].startswith(name) or not names[1] or names[1].startswith(name):
            g.shot(f"custom-battle-giant-{G.which}")
            return [f"not {name.decode()} and one other kind, but {names}"]
        g.poke([(at + 332 * i + o, struct.pack("<H", 1)) for i in range(2) for o in (0x10, 0x34, 0x38)])
        mark("fight", g)
        if g.fight() is None:
            return ["the fight does not end"]
        g.run(300)
        return ([] if g.room() == HALL[g.which] else [f"after the fight the party is in room {g.room()}"]) + g.complaints()


def custom_battle_alone(view, mark, G):
    """Custom Battle in The Lost Age: Doom Dragon fights alone. Nobody else is offered after him, and he not after somebody else."""
    with G(view, options={"CustomBattle": 1}) as g:
        to_receptionist(g)
        g.poke([(0x02000021, b"\1")])
        start, wrong = g.dir + "/start.st", []
        g.store(start)
        place = ["RB"] * 14                                 # the 85th boss, his first stage
        for presses, count in (["R", *place, "A", "A", "A", "A"], 1), (["R", "A", "A", *place, "A", "R", "A", "A", "A"], 2):
            g.load(start)
            old = len(g.log())
            for k in ["A"] * 4 + presses:
                if "opponents chosen" in g.log()[old:]:
                    break
                g.tap(k, 12 if k == "RB" else 90, 6)
            if f"{count} opponents chosen" not in g.log()[old:]:
                g.shot(f"custom-battle-alone-{count}")
                wrong.append(f"not {count} chosen: {g.log()[old:][-200:]}")
        into_the_circle(g)                                  # with the second choice
        g.run(400)
        names = [g.read(g.u32(g.FOES) + 332 * i, 15).split(b"\0")[0] for i in range(2)] if g.battle() else []
        mark("fight", g)
        if len(names) != 2 or not all(names) or any(n.startswith(b"Doom Dragon") for n in names):
            g.shot("custom-battle-alone")
            wrong.append(f"beside somebody else: {names}")
        return wrong + g.complaints()


def custom_battle_story_boss(view, mark, G):
    """Custom Battle in The Lost Age against Agatio as he is met first: in the story no blow brings him below 1 HP, because the story ends that
    fight. Here he has to fall like anybody else."""
    with G(view, options={"CustomBattle": 1}) as g:
        to_receptionist(g)
        g.poke([(0x02000021, b"\1")] + [(g.UNITS + 332 * i + o, struct.pack("<H", 3000)) for i in g.members() for o in (0x10, 0x34, 0x38)])
        for k in "AAAA":
            g.tap(k, 90, 6)
        g.tap("R", 30)                                      # the bosses, the 31st of them
        for _ in range(5):
            g.tap("RB", 12)
        for k in "ARAAAA":
            if "opponents chosen" in g.log():
                break
            g.tap(k, 90, 6)
        into_the_circle(g)
        g.run(400)
        if not g.battle() or g.read(g.u32(g.FOES), 6) != b"Agatio" or g.u16(g.u32(g.FOES) + 0x14A) != 0x6E:
            g.shot("custom-battle-story-boss")
            return ["the fight with Agatio does not come"]
        g.poke([(g.u32(g.FOES) + o, struct.pack("<H", 1)) for o in (0x10, 0x34, 0x38)])
        mark("fight", g)
        if g.fight(6000) is None:
            return [f"Agatio does not fall: {g.foes()}"]
        g.run(300)
        return ([] if g.room() == HALL[g.which] else [f"after the fight the party is in room {g.room()}"]) + g.complaints()


def long_fight(g):
    """The fight they are in, made long: everybody can take many blows, and the party has taken half of them, so that something can be
    healed. The game counts the numbers it fights with from these."""
    base, foes, half = struct.pack("<H", 900), struct.pack("<H", 500), struct.pack("<H", 450)
    at = g.u32(g.FOES)
    g.poke([(g.UNITS + 332 * i + o, v) for i in g.members() for o, v in ((0x10, base), (0x34, base), (0x38, half), (0x14, struct.pack("<H", 0x2000)))]
           + [(at + 332 * i + o, foes) for i in range(len(g.foes())) for o in (0x10, 0x34, 0x38)])


# The menus of a fight: pointer to the fight's screen data; in it number of icons, cursor and icons; and what says that it is open.
COMMANDS = {"tbs": (0x03001F34, 0x2B0, 0x2E4, 0x03001E50, 0x03007DD8), "tla": (0x030000E4, 0x2C8, 0x2FC, 0x03000000, 0x03007E0C)}
ATTACK, PSYNERGY, ITEM, FIGHT, DJINN, SUMMON = 0, 1, 2, 14, 15, 16                          # icons


def commands(g):
    """(icons, the one the cursor is on, whose turn it is to choose), or None when no menu waits."""
    screen, at, top, topmost, who = COMMANDS[g.which]
    a = g.u32(screen)
    if not 0x02000000 <= a < 0x02040000 or g.u32(topmost) != a + top:
        return None
    w = struct.unpack("<24i", g.read(a + at, 96))
    return (w[7:7 + w[1]], w[5], g.u32(who)) if 1 <= w[1] <= 7 and 0 <= w[5] < w[1] else None


def fight_state(g):
    """HP and PP, Djinn that are set, and bags of the party; HP of the enemies."""
    units, foes, members = g.read(g.UNITS, 8 * 332), g.read(g.u32(g.FOES), 5 * 332), g.members()
    heroes = [units[332 * i:332 * i + 332] for i in members]
    return [(*struct.unpack_from("<hh", r, 0x38), struct.unpack_from("<4I", r, 0x108), r[0xD8:0xF6].hex().rstrip("0")) for r in heroes], \
        [struct.unpack_from("<h", foes, 332 * i + 0x38)[0] for i in range(5) if struct.unpack_from("<h", foes, 332 * i + 0x34)[0] > 0]


def herbs(bag):
    """A bag of fight_state() has something that heals: Herb, Nut or Vial, whose numbers these are in both games."""
    b = bytes.fromhex(bag + "0" * (60 - len(bag)))
    return any(v & 0x1FF in (180, 181, 182) for v in struct.unpack("<15H", b))


def full_fight(g):
    """A fight with all there is: summon, Psynergy, items, Djinn and attacks, chosen in the menus by what is there at that moment, so that
    the choices do not depend on how fast the fight runs. Every change of fight_state() from the first menu on, what was
    chosen, and the pictures it took. Presses last one picture, at 4x four frames."""
    out, chosen, count, turn, refused = [], [], [0], 0, set()

    def run(n, keys=""):
        for _ in range(n):
            g.run(1, keys)
            count[0] += 1
            keys = ""
            if started and g.battle():
                now = fight_state(g)
                if not out or out[-1] != now:
                    out.append(now)

    started, waited, last = False, 0, -1                    # last: who chose last in this round
    while g.battle() and count[0] < 40000:
        menu = commands(g)
        if not menu:
            waited += 1
            if waited % 60:
                # Texts go on by B, which would only lead back from a menu that opens right now; A would choose something unseen. Not
                # too often, or the first menu, which B closes and which comes again, is never seen: some thousand times of that in a row break
                # the original too. Between two heroes nothing is pressed: the second one's menu comes by itself.
                run(5, "B" if waited % 4 == 0 and (last in (-1, len(g.members()) - 1) or waited > 30) else "")
                continue
            for _ in range(3):                              # a list that takes nothing: out of it, and something else
                run(20, "B")
            refused |= {(turn, w, k) for w in range(8) for k in (SUMMON, DJINN, ITEM, PSYNERGY)}
            continue
        waited = 0
        icons, cursor, who = menu
        started = True
        if icons[0] == FIGHT:
            run(12, "A" if cursor == 0 else "L")
            continue
        if who <= last:                                     # a new round, counted by who chooses: "Fight" may go by unseen
            turn, last = turn + 1, -1
        heroes, _ = fight_state(g)
        hero = heroes[who] if who < len(heroes) else heroes[0]
        standby = any(g.unit(i)["held"][e] & ~g.unit(i)["set"][e] for i in g.members() for e in range(4))
        wish = [k for k, can in ((SUMMON, standby and who == 0), (DJINN, any(hero[2])), (ITEM, (turn + who) % 3 == 1 and herbs(hero[3])), (PSYNERGY, hero[1] > 8))
                if can and k in icons and (turn, who, k) not in refused] + [ATTACK]
        kind = wish[0]
        if icons[cursor] != kind:
            run(6, "R")
            continue
        run(30, "A")                                        # the list, then its first line, then the first target
        if kind != ATTACK:
            run(30, "A")
        run(30, "A")
        after = commands(g)
        if after and after[2] == who and after[0] == icons:    # the game does not take it
            refused.add((turn, who, kind))
        else:
            chosen.append((turn, who, kind))
            last = who
    return out, chosen, count[0]


def battle_speed(view, mark, G):
    """Battle Speed: at 2x and 4x the same fight goes the same way as at 1x, blow by blow, takes less time, and pays the same. The fight has
    attacks, Psynergy, items, a Djinni unleashed and one summoned."""
    seen = []
    for speed in (0, 1, 2):
        with G(view, options={"BattleSpeed": speed}) as g:
            begin(g)
            meet(g)
            long_fight(g)
            went, chosen, pictures = full_fight(g)
            g.until(lambda: g.mode() == "free", 3000, 60, "B")
            seen.append((went, [(u["hp"], u["pp"], u["exp"]) for u in g.party()] + [g.coins()], pictures, chosen))
    wrong = []
    lacks = {ATTACK: "attack", PSYNERGY: "Psynergy", ITEM: "item", DJINN: "Djinni", SUMMON: "summon"}
    lacks.pop(ATTACK)                                       # plain attacks fill up what is left; most fights here have some
    if len(seen[0][0]) < 15 or set(lacks) - {c[2] for c in seen[0][3]}:
        wrong.append(f"this shows little: {len(seen[0][0])} changes, without {[lacks[k] for k in set(lacks) - {c[2] for c in seen[0][3]}]}")
    for name, (went, end, _, chosen) in zip(("2x", "4x"), seen[1:]):
        # Every state must come at 1x too, in the same order. Two changes a frame or three apart fall into one picture at 4x, so that
        # some states of 1x are not seen: few, or this shows nothing.
        at, slow = 0, seen[0][0]
        for n, state in enumerate(went):
            if state not in slow[at:]:
                wrong.append(f"at {name} change {n} of {len(went)} does not come at 1x: {state}, after {went[n - 1]}; there it is {slow[at:at + 2]}")
                break
            at = slow.index(state, at) + 1
        if len(went) < len(slow) * 0.8:
            wrong.append(f"at {name} only {len(went)} of the {len(slow)} changes at 1x were seen")
        if chosen != seen[0][3]:
            wrong.append(f"at {name} something else was chosen: {[a for a, b in zip(chosen, seen[0][3]) if a != b][:3]}")
        if end != seen[0][1]:
            wrong.append(f"at {name} HP, PP, experience and coins afterwards are {end}, at 1x {seen[0][1]}")
    times = [s[2] for s in seen]
    # The menus wait for the same number of pictures at any speed, so 4x is not much ahead of 2x here.
    return wrong + ([] if times[0] > 1.2 * max(times[1:]) else [f"the fight took {times} pictures"])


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
             lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (hard, hard_switched, randomizer, challenge, challenge_defeat, challenge_revive, custom_battle, custom_battle_crowded, custom_battle_giant, modes_and_seamless)
             + ((challenge_finals,) if which == "tbs" else (custom_battle_alone, custom_battle_story_boss))] + \
        [(("lost age " if which == "tla" else "") + "option " + f.__name__.replace("_", " "),
          lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (battle_speed, rewards, walking_speed, encounters, autosave, enemy_hp_bar)]
