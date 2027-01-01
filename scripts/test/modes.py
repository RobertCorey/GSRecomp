"""The program's own modes and options, a few basic checks each: it starts, saves and loads, a fight can be fought, and it does what its
name says. That a mode which is off changes nothing is shown by all other scenes, which play with everything off, and by `original`."""
import os
import random
import struct
import subprocess
import sys
import time

import build
import full
import game
import seamless
import trackers
from game import BATTLE, EXE, ROM, WORLD, Game, LostAge, png, running

# Payload bytes the modes use in a save file, in both games: part of the work memory from 0x02000000 on.
CHALLENGE, RUN = 0x02000028, 0x02000030                    # Challenge Mode's four, then the random run and shuffled equipment, 16


def begin(g, difficulty=0, everything_random=False, heroes=()):
    """New Game with these answers, the opening skipped. `difficulty` counts down from Normal; everything_random: all
    there is to tick, and every question it leads to answered with its first row; heroes: a challenge with these
    of the list, counted from 0."""
    if not (difficulty or everything_random or heroes):     # the same presses
        g.new_game(True)
        if g.which == "tbs":
            g.run(100)
        return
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


def challenge_lesson_loaded(view, mark, G):
    """The Broken Seal: Isaac, left out, has a Djinni that the player gave him after Flint's lesson. That state, loaded while a lesson goes on,
    does not count as the lesson's end, which would give it to the first who was chosen at the next fight."""
    lesson = 0x16E
    with G(view) as g:
        begin(g, heroes=(1,))
        pick = WHO[G.which][1]
        g.poke([(g.UNITS + 332 * i + o, bytes([i == 0]) + bytes(n)) for i in (0, pick) for o, n in ((0xF8, 3), (0x118, 0))]
               + [(g.UNITS + 332 * pick + o, struct.pack("<H", 900)) for o in (0x10, 0x34, 0x38)])
        g.store(g.dir + "/after.st")
        at, bit = g.FLAGS + (lesson >> 3), 1 << (lesson & 7)
        g.poke([(at, (0xFF & ~bit, bit))])
        g.run(30)
        if not g.unit(0)["hp"]:
            return ["Isaac does not stand in the lesson"]
        g.load(g.dir + "/after.st")
        g.run(30)
        meet(g)
        g.fight()
        who = [i for i in (0, pick) if g.unit(i)["held"][0] & 1]
        return ([] if who == [0] else [f"the Djinni is with {who}, not [0]"]) + g.complaints()


def challenge_lesson(view, mark, G):
    """The Lost Age, outside the first town: Echo joins and explains the Djinn in a fight in which nobody hits before Felix, who has him, has let
    him loose and called him. Felix does that also when he was left out of the challenge, alone or beside four others, and goes down again;
    in the next fight Echo goes to the first who was chosen."""
    echo, wrong = 7, []
    held = lambda g, i: g.unit(i)["held"][0] >> echo & 1
    for rows in (1,), (1, 3, 4, 7):
        with G(view) as g:
            begin(g, heroes=rows)
            pick, there = WHO[G.which][rows[0]], everybody(g)
            # Skipping the opening skips this too, and gives them Echo. So they give him back, and come out of the town once more.
            g.poke([(g.FLAGS + (0x30 + echo >> 3), (0xFF & ~(1 << (0x30 + echo & 7)), 0))]
                   + [(g.UNITS + 332 * i + o, bytes(n)) for i in there for o, n in ((0xF8, 4), (0x108, 4), (0x118, 1), (0x11C, 1))]
                   + [(g.UNITS + 332 * pick + o, struct.pack("<H", 900)) for o in (0x10, 0x34, 0x38)])
            g.warp(10, 1)
            g.run(200)
            g.store(g.dir + "/before.st")
            for again in True, False:                       # a state from before the lesson, loaded in it, begins it anew
                g.warp(2, 2)
                for _ in range(200):
                    if g.battle():
                        break
                    g.tap("A", 40)
                else:
                    g.shot("challenge-lesson")
                    return ["Echo does not come"]
                if again:
                    g.run(200)
                    g.load(g.dir + "/before.st")
                    g.run(30)
            g.run(200)
            if not g.unit(4)["hp"]:
                wrong.append(f"{rows}: Felix does not stand in the lesson")
            mark(f"lesson of {len(rows)}", g)
            if g.fight(40000) is None:
                g.shot("challenge-lesson")
                return wrong + [f"{rows}: the lesson does not end; Felix has {g.unit(4)['hp']} HP, Echo {held(g, 4)}"]
            for _ in range(200):                            # what Echo has to say after it; No begins it anew
                if g.mode() == "free":
                    break
                g.tap("A", 40)
            g.run(120)
            up = [i for i in everybody(g) if g.unit(i)["hp"]]
            if 4 in up or pick not in up:
                wrong.append(f"{rows}: after the lesson heroes {up} stand")
            if not held(g, 4):
                wrong.append(f"{rows}: Echo was taken from Felix in the lesson already")
            meet(g)
            g.fight()
            if not held(g, pick) or held(g, 4):
                wrong.append(f"{rows}: after the next fight Echo is with {[i for i in everybody(g) if held(g, i)]}, not {[pick]}")
            wrong += g.complaints()
    return wrong


def challenge_full_bag(view, mark, G):
    """The Lost Age, Mars Lighthouse after the dragons: the Mars Star goes to Felix by name. Left out of the challenge and with a full bag, he
    has no room for it, and the story cannot go on without it: the first who has room gets it."""
    star, empty_bag, items = 0xDE, 0xE0, 0xD8
    with G(view) as g:
        begin(g, heroes=(1,))
        pick, there = WHO[G.which][1], everybody(g)
        bag = lambda i: [n & 0x1FF for n in struct.unpack("<15H", g.read(g.UNITS + 332 * i + items, 30))]
        flags = {}
        for f in (0x6C2, 0x6C3, 0xA3B, 0xA4A, 0xA4B):       # the dragons are beaten, and two lie there with the star
            flags[f >> 3] = flags.get(f >> 3, 0) | 1 << (f & 7)
        g.poke([(g.FLAGS + at, bytes([g.read(g.FLAGS + at, 1)[0] | bits])) for at, bits in flags.items()]
               + [(g.UNITS + 332 * 4 + items, struct.pack("<15H", *range(1, 16))),
                  (g.UNITS + 332 * pick + items + 28, struct.pack("<H", empty_bag))])
        g.warp(286, 20)
        g.run(300)
        if 4 not in there or empty_bag not in bag(pick):
            return [f"not set up: {there}, {bag(pick)}"]
        g.run(16, "R")
        g.run(20, "U")
        for _ in range(60):
            g.tap("A", 40)
            if empty_bag not in bag(pick):
                break
        g.run(120)
        mark("the star", g)
        who = [i for i in there if star in bag(i)]
        g.shot("challenge-full-bag")
        if empty_bag in bag(pick):
            return ["nobody hands the star over"]
        return ([] if who == [pick] else [f"the star is with {who}, not {[pick]}"]) + g.complaints()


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
    """The cheats for experience and coins: the same fight pays each setting's share of both, a part of one lost at most for each enemy;
    and each cheat leaves the other's reward alone."""
    halves, wrong, paid = (0, 1, 2, 4, 10, 20, 50, 100, 200), [], {}        # reward_cheats.h: 0x, 0.5x, 1x, 2x, 5x, 10x, 25x, 50x, 100x
    for exp, coins in ((2, 2), *((n, n) for n in range(9) if n != 2), (3, 2), (2, 3)):
        with G(view, options={"ExpMultiplier": exp, "CoinMultiplier": coins}) as g:
            begin(g)
            g.keys("ST .*60 B .*60")
            had = [u["exp"] for u in g.party()] + [g.coins()]
            foes = len(meet(g))
            if g.fight() is None or not g.until(lambda: g.mode() == "free", 30000, 60, "B"):     # many levels at once take their time
                wrong.append(f"experience {halves[exp] / 2}x, coins {halves[coins] / 2}x: the fight does not end")
                continue
            paid[exp, coins] = [b - a for a, b in zip(had, [u["exp"] for u in g.party()] + [g.coins()])]
            wrong += g.complaints()
    usual = paid.get((2, 2), [0])
    if min(usual) <= 0:
        return wrong + [f"experience and coins won without the cheats: {usual}"]
    for (exp, coins), got in paid.items():
        for i, (a, b) in enumerate(zip(usual, got)):
            times = halves[coins if i == len(usual) - 1 else exp]
            if not a * times / 2 - foes < b <= a * times / 2:
                wrong.append(f"experience {halves[exp] / 2}x, coins {halves[coins] / 2}x pay {got}, without the cheats {usual}")
                break
    return wrong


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


def tracker_lists(view, mark, G):
    """The trackers at several points of a story: a new game, then more and more found by whoever is in the party, up to everything. Djinn
    of people who have not joined yet do not count (The Lost Age has Isaac's four ready from the start), those of one who leaves for
    a while do. What each treasure and Djinni does to the lists: `beta randomizer`."""
    with G(view, options=dict(DjinnTracker=1, TreasureTracker=1)) as g:
        begin(g)
        wrong = ["in a new game " + w for w in trackers.agree(g)]
        rows = trackers.lists(g)["treasures"]
        if trackers.lists(g)["djinn_title"].split()[1] != {"tbs": "1/28", "tla": "1/72"}[g.which]:
            wrong.append(f"a new game with its one Djinni has {trackers.lists(g)['djinn_title']}")
        start, per = g.dir + "/start.st", {"tbs": 7, "tla": 18}[g.which]
        g.store(start)
        for part in range(1, 5):                            # quarters of everything
            g.load(start)
            bank = bytearray(g.read(g.FLAGS, 0x200))
            summons = bytearray(g.read(trackers.SUMMONS, 8))
            for i, row in enumerate(rows):
                if i % 4 < part:
                    into = summons if row["sub"] == trackers.FOUNTAIN else bank
                    into[row["flag"] >> 3] |= 1 << (row["flag"] & 7)
            who, bits = g.members(), [[0] * 4 for _ in range(8)]
            for n in range(4 * per):
                if n % 4 < part:
                    bits[who[n % len(who)]][n // per] |= 1 << n % per
                    flag = 0x30 + n // per * 20 + n % per
                    bank[flag >> 3] |= 1 << (flag & 7)
            writes = [(g.FLAGS, bytes(bank))] + ([(trackers.SUMMONS, bytes(summons))] if g.which == "tla" else [])
            for i in who:
                writes += [(g.UNITS + 332 * i + 0xF8, struct.pack("<4I", *bits[i])), (g.UNITS + 332 * i + 0x118, bytes(b.bit_count() for b in bits[i]))]
            g.poke(writes)
            g.run(5)
            wrong += [f"with {part} of 4 parts found " + w for w in trackers.agree(g)]
            before = trackers.lists(g)["djinn_title"]
            g.poke([(g.FLAGS, (255 & ~(1 << who[-1]), 0))])
            g.run(5)
            if trackers.lists(g)["djinn_title"] != before:
                wrong.append(f"when one hero leaves, {before} becomes {trackers.lists(g)['djinn_title']}")
        if before.split()[1].split("/")[0] != before.split("/")[1]:
            wrong.append(f"with everything found it says {before}")
        return wrong[:8] + g.complaints()


def walk_through_walls(view, mark, G):
    """The cheat Walk through walls: in a room the hero gets past where he stood against a wall, and off again he does not. In a
    Challenge Mode game the cheat stays off."""
    def ways(cheat, solo):
        with G(view, options={"WalkThroughWalls": cheat}) as g:
            begin(g, heroes=(0,) if solo else ())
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
    """Music picked for a place or for fights: another song is heard there, and a place's pick does not reach fights. With the choices switched
    off it sounds and plays as if none were made, also where they were never switched on: up to 0.9.6 the game kept picks without that. (The
    memory is compared before the test's own way into the place, which loads a savestate: once a player has used the switch, a song
    starts anew after loading, on purpose; area_music.h, on_load.)"""
    picks = {f"AreaMusic_{i}_0": -5 for i in range(400)}    # every place another song, by one fixed shuffle
    fights = {f"BattleMusic_{i}": 40 for i in range(1, 200)}        # every fight the same song, one of places (or of the arena)
    heard, fight = [], []

    def same(a, b):
        """The same song: the last song's end still changes a voice a little (measured 0.03 of the loudness), another song far more."""
        n = min(len(a), len(b))
        return sum((x - y) ** 2 for x, y in zip(a[:n], b[:n])) < 0.15 * sum(x * x for x in a[:n])
    for options in (None, dict(picks, AreaMusic=1), dict(picks, **fights, AreaMusic=0), dict(picks, **fights), dict(fights, AreaMusic=1)):
        with G(view, options=options) as g:
            begin(g)
            before = g.state()
            g.warp({"tbs": 5, "tla": 44}[g.which], 1)
            g.run(400)
            heard.append((g.listen(120), before))
            g.warp(BATTLE, 1)
            if not g.until(g.battle, 600):
                return ["no fight begins"]
            g.run(200)
            fight.append(struct.unpack("<%dh" % (len(sound := g.listen(120)) // 2), sound))
            if g.complaints():
                return g.complaints()
    (none, before), (picked, _), *silent, (only_fights, _) = heard
    wrong = [] if any(none) and any(picked) else ["there is no music to hear"]
    if picked == none:
        wrong.append("the picked song is not heard")
    if only_fights != none or not same(fight[0], fight[1]):
        wrong.append(f"a pick for fights is heard elsewhere {only_fights != none}, a pick for places in a fight {not same(fight[0], fight[1])}")
    if not any(fight[0]) or not any(fight[4]) or same(fight[0], fight[4]):
        wrong.append("the song picked for fights is not heard")
    for how, (off, after), fought_off in zip(("switched off", "never switched on"), silent, fight[2:4]):
        if off != none or fought_off != fight[0] or before != after:
            wrong.append(f"{how}, the picks still change something: sound {off != none}, in a fight {fought_off != fight[0]}, {[k for k in before if before[k] != after[k]]}")
    return wrong


HERB = 180                                                  # heals 50, in both games


def second_screen(view, mark, G):
    """The second screen of a handheld with two (Android only), asked and tapped by the test: it says what memory holds, an herb and a
    healing Psynergy do what they do in the menu, a tap that cannot work costs nothing, and none does anything outside the field.
    Connected and left alone it changes nothing. What Android draws of it is not seen here."""
    def screen(g, kind="", arg=0):
        return g.c(cmd="second_screen", kind=kind, arg=arg)["screen"]

    def tap(g, kind, arg):
        before = screen(g)["report"]["n"]
        for _ in range(3):                                  # a tap is void after 0.4 seconds, which a busy computer may take
            screen(g, kind, arg)
            g.run(12)
            said = screen(g)["report"]
            if said["n"] != before:
                return said["ok"]
        return None                                         # not a word: what it named is not there

    def hero(g, i):
        return g.UNITS + 332 * i
    wrong, ends = [], []
    for connected in (False, True):
        with G(view) as g:
            begin(g)
            if connected:
                screen(g)
            g.keys("SE*4 .*60 B*4 .*60 U*30 .*30 D*30 .*60")
            ends.append({k: v for k, v in g.state().items() if k != "picture"})
            if not connected:
                continue
            if ends[0] != ends[1]:
                wrong.append(f"connected and left alone it changes {[k for k in ends[0] if ends[0][k] != ends[1][k]]}")
            who = g.members()[0]
            herb = 0 | who << 4 | who << 8 | HERB << 12
            # Room to heal; the game works the most HP and PP out by class when something is used, so that comes first.
            g.poke([(hero(g, i) + 0x10, struct.pack("<2H", 200, 90)) for i in g.members()]
                   + [(hero(g, i) + 0x34, struct.pack("<4H", 200, 90, 100, 60)) for i in g.members()]
                   + [(hero(g, who) + 0xD8, struct.pack("<15H", HERB, *[0] * 14))])
            g.keys("ST*4 .*90 B*4 .*90")
            screen(g, "use", herb)
            g.run(30)
            most = [struct.unpack("<2H", g.read(hero(g, i) + 0x34, 4)) for i in g.members()]
            g.poke([(hero(g, who) + 0xD8, struct.pack("<15H", HERB | 1 << 11, *[0] * 14)), (g.COINS, struct.pack("<I", 4321))]
                   + [(hero(g, i) + 0x38, struct.pack("<2H", 100, 40)) for i in g.members()])
            g.run(30)
            said = screen(g)["game"]
            if said is None or not said["field"] or said["coins"] != 4321:
                return wrong + [f"on the field it says {str(said)[:300]}"]
            for h, u, m in zip(said["party"], g.party(), most):
                if (h["lv"], h["hp"], h["mhp"], h["pp"], h["mpp"]) != (u["lv"], 100, m[0], 40, m[1]):
                    wrong.append(f"it shows {h}, memory has {u}")
            if [h["id"] for h in said["party"]] != g.members() or [(i["id"], i["c"], i["use"]) for i in said["party"][0]["items"]] != [(HERB, 2, True)]:
                wrong.append(f"party or bag differ: {said['party']}")

            def numbers():
                return [struct.unpack("<4H", g.read(hero(g, i) + 0x34, 8))[2:] for i in g.members()], g.u16(hero(g, who) + 0xD8)
            if tap(g, "use", herb) is not True or numbers()[0][0] != (150, 40) or numbers()[1] != HERB:
                wrong.append(f"an herb on 100 HP: HP, PP and bag are {numbers()}")
            heals = [p for p in said["psy"] if p["heal"] and not p["all"]]
            if not heals:
                wrong.append("nobody has a healing Psynergy to try")
            for p in heals[:1]:
                hp, _ = numbers()
                done = tap(g, "heal", p["id"] | who << 16)
                now, _ = numbers()
                spent = [a[1] - b[1] for a, b in zip(hp, now)]
                if done is not True or not now[0][0] > hp[0][0] or sorted(spent)[-1] != p["pp"] or sum(spent) != p["pp"]:
                    wrong.append(f"{p['n']} ({p['pp']} PP): HP and PP went from {hp} to {now}")
                g.poke([(hero(g, i) + 0x3A, struct.pack("<H", p["pp"] - 1)) for i in g.members()])
                g.run(12)
                poor = numbers()
                if tap(g, "heal", p["id"] | who << 16) is not False or numbers() != poor:
                    wrong.append(f"{p['n']} without the PP for it: {poor} became {numbers()}")
            for hp, what in ((most[0][0], "at full HP"), (0, "on somebody who is down")):
                g.poke([(hero(g, who) + 0x38, struct.pack("<H", hp))])
                g.run(12)
                full = numbers()
                if tap(g, "use", herb) is not False or numbers() != full:
                    wrong.append(f"an herb {what}: {full} became {numbers()}")
            g.poke([(hero(g, who) + 0x38, struct.pack("<H", 100))])
            g.run(12)
            still = numbers()
            for bad in (herb ^ 1, herb ^ 7 << 4, herb ^ 7 << 8, herb + (1 << 12)):      # another slot, user, target, item
                if tap(g, "use", bad) or numbers() != still:
                    wrong.append(f"a tap for what is not there ({bad:X}) changed {still} to {numbers()}")
            g.keys("ST*4 .*90")                             # the menu is open
            for kind, arg in ("use", herb), ("heal", (heals or [{"id": 0}])[0]["id"] | who << 16), ("cast", 141):
                if tap(g, kind, arg) is not False or numbers() != still:
                    wrong.append(f"in the menu, a tap ({kind}) changed {still} to {numbers()}")
            g.keys("B*4 .*90 B*4 .*90")
            meet(g)
            now = numbers()
            if tap(g, "use", herb) is not False or numbers() != now:
                wrong.append(f"in a fight, an herb: {now} became {numbers()}")
            g.strengthen()
            fought(g, wrong, "second-screen")
            wrong += g.complaints()
    return wrong


def second_screen_menu(view, mark, G):
    """Android's second screen, asked without its display (companion_bridge.h): nothing before a file is loaded; names, coins and
    Djinn as in the memory; Cure does what the game's own menu does, at the same cost; an herb is used up, and only once."""
    wrong = []
    with G(view) as g:                                      # power-on to the title screen: the memory already holds a new game's party
        for i in range(70):
            g.run(10)
            shown = g.c(cmd="second_screen", kind="", arg=0)["screen"]["game"]
            if shown:
                wrong.append(f"no file is loaded, at frame {10 * i + 10} it shows {[h['n'] for h in shown['party']]}")
                break

    with G(view) as g:
        begin(g)
        save_and_continue(g, view).close()
        with G(view, save=g.save_path) as again:            # the list under Continue, with a saved file marked, and moved about in
            again.run(1000)
            for k in ("ST ST A" if g.which == "tbs" else "ST ST ST A A").split() + ["D", "U"] * 2:
                for part in range(5):
                    again.run(20) if part else again.tap(k, 14, 6)
                    if shown := again.c(cmd="second_screen", kind="", arg=0)["screen"]["game"]:
                        wrong.append(f"no file is loaded yet, on the way to Continue after {k} it shows {[h['n'] for h in shown['party']]}, room {again.room()}")
                        break
            again.tap("A", 100, 6)
            again.until(lambda: again.mode() == "free", 1200)
            again.run(30)
            if not again.c(cmd="second_screen", kind="", arg=0)["screen"]["game"]:
                wrong.append("a file is loaded and it shows nothing")

    with G(view) as g:
        begin(g)
        g.keys("ST .*60 B .*60")                            # who has opened no menu yet does not count as walking
        who = g.members()[0]
        at = g.UNITS + 332 * who

        def told():
            """What the screen is told, after the game had time to tell it."""
            g.run(12)
            return g.c(cmd="second_screen", kind="", arg=0)["screen"]

        def tap(kind, arg):
            """The answer to a tap. A tap that waits 0.4 s is dropped, which a busy computer can bring about."""
            before = told()["report"]["n"]
            for _ in range(5):
                g.c(cmd="second_screen", kind=kind, arg=arg)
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
        if not how[0] or now["hp"] != min(now["hpmax"], 10 + 50) or left or now["pp"] != pp:
            wrong.append(f"Herb: {how}, 10 HP {now['hp']}, its place in the bag holds {left}, {pp} PP {now['pp']}")
        how = tap("use", use)                               # it is gone now
        if how[0] is not False or g.unit(who) != now:
            wrong.append(f"a Herb that is gone: {how}, {now['hp']} HP {g.unit(who)['hp']}")

        g.load(start)
        g.poke([(at + 0x38, struct.pack("<h", now["hpmax"]))])
        g.run(30)
        before = g.unit(who)
        how = tap("heal", cure["id"] | who << 16)
        if how[0] is not False or g.unit(who) != before:
            wrong.append(f"Cure with full HP: {how}, {before['pp']} PP {g.unit(who)['pp']}")

        mark("second screen", g)
        wrong += g.complaints()
    with G(view, options={"SecondScreen": 0}) as g:         # there, but switched off: it is told nothing, and a tap does nothing
        begin(g)
        g.keys("ST .*60 B .*60")
        g.poke([(g.UNITS + 332 * who + 0x38, struct.pack("<h", 10))])
        g.run(30)
        before = g.unit(who)
        g.c(cmd="second_screen", kind="heal", arg=cure["id"] | who << 16)
        g.run(12)
        if g.c(cmd="second_screen", kind="", arg=0)["screen"]["game"] or g.unit(who) != before:
            wrong.append(f"switched off, a tap changed {before} to {g.unit(who)}, or it is told something")
        wrong += g.complaints()
    return wrong



def better_psynergy(view, mark, G):
    """Move by the game's menu, by the L button, and by the way that our own shortcuts take (the ring of icons, L2 and R2, the second
    screen): each costs its 2 PP once and leaves everybody where they were, also with Faster casts, which takes less time for the same."""
    words, way_down = {"tbs": (0x02000460, 1), "tla": (0x02000480, 2)}[G.which]
    wrong, took = [], {}
    for fast in (0, 1):
        with G(view, options=dict(FieldPsynergy=fast, FieldPsynergyReveal=0, FieldPsynergyRetreat=0)) as g:
            begin(g)
            g.keys("ST .*60 B .*60")                        # who has opened no menu yet does not count as walking
            g.warp({"tbs": 5, "tla": 44}[g.which], 1)
            g.run(400)
            start, who = g.dir + "/start.st", g.members()[0]
            g.store(start)
            before = g.party(), g.hero(), g.coins(), g.read(g.FLAGS, 0x200)
            for way in ("menu", "L", "shortcut"):
                g.load(start)
                g.run(20)
                if way == "menu":
                    g.keys("A .*40 A .*40 A .*40" + " D .*20" * way_down + " A")
                elif way == "L":
                    g.poke([(words, struct.pack("<H", MOVE | who << 10))])
                    g.run(10)
                    g.run(4, "LB")
                else:
                    g.c(cmd="second_screen", kind="cast", arg=MOVE)
                g.run(6)
                frames = 0
                while g.mode() != "free" and frames < 600:
                    g.run(2)
                    frames += 2
                g.run(30)
                took[fast, way] = frames
                after = g.party(), g.hero(), g.coins(), g.read(g.FLAGS, 0x200)
                spent = [a["pp"] - b["pp"] for a, b in zip(before[0], after[0])]
                if spent != [2] + [0] * (len(spent) - 1) or [dict(u, pp=0) for u in before[0]] != [dict(u, pp=0) for u in after[0]] or before[1:3] != after[1:3]:
                    wrong.append(f"Move by {way}, fast {fast}: PP spent {spent}, hero from {before[1]} to {after[1]}")
                if before[3] != after[3]:
                    wrong.append(f"Move by {way}, fast {fast} leaves other flags: {[hex(i) for i in range(0x200) if before[3][i] != after[3][i]]}")
            mark(f"better psynergy {fast}", g)
            wrong += g.complaints()
    if abs(took[0, "L"] - took[0, "shortcut"]) > 20 or not all(took[1, w] < 0.85 * took[0, w] for w in ("menu", "L", "shortcut")):
        wrong.append(f"frames from the press to walking again: {took}")
    return wrong



def retreat_travel(view, mark, G):
    """Retreat on the world map, a part of Better Psynergy: B leaves the list and costs nothing; each town visited is on it and is where
    one arrives, for the 6 PP of Retreat; with no town visited but one, the list holds that one."""
    wrong = []
    with G(view, options=dict(FieldPsynergy=0, FieldPsynergyReveal=0, FieldPsynergyRetreat=1)) as g:
        begin(g)
        g.keys("ST .*60 B .*60")
        start = g.dir + "/start.st"
        g.store(start)

        def visited(places):
            bits = {}
            for n in places:
                bits[n + 0x180 >> 3] = bits.get(n + 0x180 >> 3, 0) | 1 << (n + 0x180 & 7)
            g.load(start)
            g.poke([(g.FLAGS + at, (255 & ~sum(1 << (n + 0x180 & 7) for n in TOWNS[G.which] if n + 0x180 >> 3 == at), bits.get(at, 0)))
                    for at in {n + 0x180 >> 3 for n in TOWNS[G.which]}])
            g.run(30)

        def pick(row, key="A"):
            """PP spent, and the room one is in or beside."""
            pp = g.unit(g.members()[0])["pp"]
            g.c(cmd="second_screen", kind="cast", arg=RETREAT)
            g.run(60)
            for _ in range(row):
                g.tap("D", 12)
            g.tap(key, 60)
            g.until(lambda: g.mode() == "free", 600)        # in a town where a scene waits it is not
            g.run(60)
            pp -= g.unit(g.members()[0])["pp"]
            if G.which == "tla" and key == "A":             # one arrives beside the town
                g.run(60, TOWNS["tla"][towns[row]][1])
                g.run(200)
            return pp, g.room()
        towns = list(TOWNS[G.which])
        visited(towns)
        spot = g.hero()
        if pick(3, "B") != (0, WORLD) or g.hero() != spot:
            wrong.append(f"B leaves the list, but PP or place changed: {spot} to {g.hero()}")
        for i, n in enumerate(towns):
            visited(towns)
            got = pick(i)
            if got != (6, TOWNS[G.which][n][0]):
                wrong.append(f"town {n}: spent {got[0]} PP and came to room {got[1]}, not {TOWNS[G.which][n][0]}")
        last = towns[-1]
        visited([last])
        towns = [last]
        if (got := pick(0)) != (6, TOWNS[G.which][last][0]):
            wrong.append(f"with only town {last} visited, the first row leads to {got}")
        wrong += g.complaints()
    return wrong


MOVE, RETREAT = 140, 149
# The game's number of each town, the room one is in after arriving, or after walking on that way for a second.
TOWNS = {"tbs": {n: (room, "") for n, room in ((3, 5), (5, 20), (8, 30), (11, 36), (17, 50), (23, 72), (25, 75), (32, 99), (34, 104), (40, 135), (51, 167), (55, 178))},
         "tla": {2: (10, "U"), 9: (44, "U"), 14: (55, "U"), 15: (61, "U"), 20: (95, "U"), 23: (105, "U"), 27: (113, "U"), 33: (139, "D"), 36: (154, "R"),
                 38: (171, "R"), 40: (182, "U"), 45: (199, "U"), 54: (236, "U"), 58: (242, "U"), 59: (266, "U"), 62: (269, "U")}}


def taught(g, spells, pp=(300, 200)):
    """The first hero knows exactly these, the second only the last one, the others nothing."""
    a, b = (g.UNITS + 332 * i for i in g.members()[:2])
    return [(a + 0x58, struct.pack("<32I", *spells, *[0] * (32 - len(spells)))), (b + 0x58, struct.pack("<32I", spells[-1], *[0] * 31))] + \
        [(g.UNITS + 332 * i + 0x58, bytes(128)) for i in g.members()[2:]] + [(hero + 0x36, struct.pack("<H", 500)) for hero in (a, b)] + [(hero + 0x3A, struct.pack("<H", n)) for hero, n in zip((a, b), pp)]


def cost(g, spell):
    table, size = {"tbs": (0x0807EE58, 16), "tla": (0x080B7C14, 12)}[g.which]
    return g.u8(table + size * spell + 9)


def options_of(g, **want):
    """The options file, which the program writes beside the game: as soon as it says what is wanted, or as it is after five seconds."""
    end = time.time() + 5
    while True:
        with open(g.dir + "/game_options.ini") as f:
            now = {k: int(v) for k, _, v in (line.strip().partition("=") for line in f) if v.lstrip("-").isdigit()}
        if all(now.get(k) == v for k, v in want.items()) or time.time() > end:
            return now
        time.sleep(0.02)


# Everything that works in the field, by the games' numbers.
FIELD_PSYNERGY = {"tbs": [12, 24, 33, 78, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149],
                  "tla": [12, 24, 33, 78, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149, 151, 152, 153, 154, 156]}
# Where to stand (room, x, height, y), looking up: something that a Psynergy works on and which, and somebody to talk to.
REACTS = {"tbs": ((4, 150, 126, 1030, 148),), "tla": ((13, 184, 0, 326, 24), (13, 280, 0, 390, 24))}
TALKS = {"tbs": (4, 164, 0, 1250), "tla": (10, 50, 0, 292)}
NOTHING = {"tbs": (5, 186, 16, 474), "tla": (13, 375, 64, 149)}


def stand(g, room, x, height, y):
    g.warp(room, 0)
    g.run(200)
    for _ in range(40):
        if g.mode() == "free" and g.room() == room:
            break
        g.tap("B", 30)
    a = g.u32(g.u32(g.FIELD) + g.HERO)
    g.poke([(a + 6, struct.pack("<H", 0xC000)), (a + 8, struct.pack("<3i", x << 16, height << 16, y << 16))])
    g.run(3)


def tracker_windows(view, mark, G):
    """The Djinn Tracker and the Treasure Tracker, both switched on, as the program opens them the first time: not over each other, in the
    usual and a wide view. On the Mac they are drawn in the game's window, all inside it, with SDL's dummy display, which shows no window
    anywhere; the pictures are kept in work/out, to be looked at: that the words fit is seen only there. With OpenGL they are windows of
    their own, all on the screen: on Linux, on the virtual display. Windows does the same, but its dummy display has no OpenGL."""
    if build.ON:
        return [full.Skip("the phone has a page for them")]
    if os.name == "nt":
        return [full.Skip("without a display there is no OpenGL on Windows, so no window opens; the places: engine tracker_place, and this check on Linux")]
    own, wrong = sys.platform == "linux", []
    if own and not os.environ.get("DISPLAY"):
        return [full.Skip("no X display and no Xvfb")]
    for wide, scale in (("240x160", 4), ("480x320", 2)):
        with G(wide) as g:
            begin(g)
            g.keys("ST .*60 B .*60")
            stand(g, *TALKS[G.which])
            g.run(100)
            state, folder = g.dir + "/start.st", g.dir + "/window"
            g.store(state)
            os.makedirs(folder)
            options, shot, log = folder + "/game_options.ini", folder + "/shot.ppm", folder + "/log.txt"
            with open(options, "w") as f:
                f.write("DjinnTracker=1\nTreasureTracker=1\n")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_", "SDL_"))}
            env.update(dict(SDL_VIDEODRIVER="x11") if own else dict(SDL_VIDEODRIVER="dummy", SDL_RENDER_DRIVER="software", SDL_FRAMEBUFFER_ACCELERATION="0"))
            env.update(SDL_AUDIODRIVER="dummy", SDL_MAC_BACKGROUND_APP="1",
                       GBARECOMP_EXPERIMENTAL_FIXES="1", GBARECOMP_LOG_DIR=folder, GBARECOMP_CONTROLS_DIR=folder, GBARECOMP_STATE_BASE=folder + "/state",
                       GBARECOMP_HEAL_CACHE=folder + "/heal", GBARECOMP_WINDOW_SHOT=shot, GBARECOMP_WINDOW_SHOT_AT="120")
            with open(log, "w") as f:
                p = subprocess.Popen([os.path.join(folder, os.path.basename(EXE[G.which])), "--rom", ROM[G.which], "--save-path", folder + "/game.sav", "--view-width", wide.split("x")[0],
                                      "--view-height", wide.split("x")[1], "--scale", str(scale), "--load-state", state], executable=EXE[G.which], cwd=folder,
                                     env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            running.add(p)
            end = time.time() + 60
            while time.time() < end and p.poll() is None:
                with open(log, errors="replace") as f:
                    if "window shot" in f.read():
                        break
                time.sleep(0.1)
            p.kill()
            p.wait()
            running.discard(p)
            if not os.path.exists(shot):
                with open(log, errors="replace") as f:
                    return wrong + [f"{wide}: no picture of the window: {f.read()[-400:]}"]
            with open(shot, "rb") as f:
                _, size, _, rgb = f.read().split(b"\n", 3)
            w, h = map(int, size.split())
            shown = (0, 0, w, h)
            if own:
                with open(log, errors="replace") as f:
                    if "opengl renderer unavailable" in f.read():
                        return [full.Skip("no OpenGL on this display")]
                shown = game.display()
            png(os.path.join(game.WORK, "out", f"tracker-windows-{G.which}-{wide}.png"), w, h, rgb)
            with open(options) as f:
                now = {k: int(v) for k, v in (line.strip().split("=") for line in f if "=" in line)}
            one, two = ([now.get(name + what, -1) for what in ("X", "Y", "Width", "Height")] for name in ("DjinnTracker", "TreasureTracker"))
            for name, (x, y, wide_, high) in (("Djinn", one), ("Treasure", two)):
                if x < shown[0] or y < shown[1] or x + wide_ > shown[2] or y + high > shown[3]:
                    wrong.append(f"{wide}: the {name} Tracker is {wide_} x {high} at {x}, {y}, not all inside {'the screen' if own else 'the window'} of {shown[2]} x {shown[3]}")
            if one[0] < two[0] + two[2] and two[0] < one[0] + one[2] and one[1] < two[1] + two[3] and two[1] < one[1] + one[3]:
                wrong.append(f"{wide}: the trackers cover each other: {one} and {two}")
    return wrong


def auto_psynergy(view, mark, G):
    """"A uses the fitting Psynergy", with a party that knows them all: in front of something that one works on, A does what choosing it does,
    and who has the most PP pays; in front of somebody A talks; where nothing is, A opens the menu. Switched off, A never casts."""
    wrong, did = [], {}
    for auto in (0, 1):
        with G(view, options=dict(AutoFieldPsynergy=auto, FieldPsynergy=1, FieldPsynergyReveal=0, FieldPsynergyRetreat=0)) as g:
            begin(g)
            g.keys("ST .*60 B .*60")
            start, spot = g.dir + "/start.st", g.dir + "/spot.st"
            g.store(start)

            def now():
                return [u["pp"] for u in g.party()], g.read(g.FLAGS + 0x40, 0x1C0), g.room(), g.hero()
            for *at, spell in REACTS[G.which]:
                g.load(start)
                g.poke(taught(g, [s for s in FIELD_PSYNERGY[G.which] if s != spell] + [spell], (200, 300)))
                stand(g, *at)
                g.store(spot)
                before = now()
                if auto:
                    g.run(4, "A")
                else:
                    g.c(cmd="second_screen", kind="cast", arg=spell)
                g.run(300)
                did[auto, tuple(at)] = now()
                if [a - b for a, b in zip(before[0], now()[0])][:2] != [0, cost(g, spell)]:
                    wrong.append(f"auto {auto}, at {at}: PP {before[0]} become {now()[0]}, Psynergy {spell} costs {cost(g, spell)}")
                if now()[1] == before[1]:
                    wrong.append(f"auto {auto}, at {at}: Psynergy {spell} does nothing here")
                if not auto:
                    g.load(spot)
                    g.run(4, "A")
                    g.run(300)
                    if now()[0] != before[0]:
                        wrong.append(f"switched off, A at {at} costs PP: {before[0]} to {now()[0]}")
            for name, at, mode in (("somebody", TALKS[G.which], "busy"), ("nothing", NOTHING[G.which], "menu")):
                g.load(start)
                g.poke(taught(g, FIELD_PSYNERGY[G.which]))
                stand(g, *at)
                before = now()
                g.run(4, "A")
                g.run(60)
                if g.mode() != mode or now()[0] != before[0]:
                    wrong.append(f"auto {auto}, A in front of {name}: {g.mode()}, not {mode}; PP {before[0]} to {now()[0]}")
            wrong += g.complaints()
    for *at, spell in REACTS[G.which]:
        if did[0, tuple(at)] != did[1, tuple(at)]:
            wrong.append(f"at {at} A does something else than choosing Psynergy {spell}")
    return wrong


def select_only(view, mark, G):
    """"Menu on Select only": where nothing is, A opens the menu only when it is off, on the world map too, and Select always does. In front of
    somebody A talks, and with "A uses the fitting Psynergy" A still casts; without that, A in front of the same thing is an A at nothing."""
    wrong = []
    for only in (0, 1):
        for auto in (0, 1):
            with G(view, options=dict(SelectOnlyMenu=only, AutoFieldPsynergy=auto, FieldPsynergy=1, FieldPsynergyReveal=0, FieldPsynergyRetreat=0)) as g:
                begin(g)
                g.keys("ST .*60 B .*60")
                start, spot = g.dir + "/start.st", g.dir + "/spot.st"
                g.store(start)
                *at, spell = REACTS[G.which][0]
                a_does = "free" if only else "menu"
                for name, where, want in (("on the world map", None, a_does), ("at nothing", NOTHING[G.which], a_does), ("in front of somebody", TALKS[G.which], "busy"),
                                          ("at something for a Psynergy", at, "cast" if auto else a_does)):
                    g.load(start)
                    g.poke(taught(g, FIELD_PSYNERGY[G.which]))
                    if where:
                        stand(g, *where)
                    g.store(spot)
                    for key in ("A", "SE"):
                        g.load(spot)
                        pp = [u["pp"] for u in g.party()]
                        g.run(4, key)
                        g.run(60)
                        did = g.mode()
                        g.run(240)
                        if [u["pp"] for u in g.party()] != pp:
                            did = "cast"
                        if did != (want if key == "A" else "menu"):
                            g.shot(f"select-only-{G.which}-{only}{auto}-{key}")
                            wrong.append(f"only Select {only}, A casts {auto}, {key} {name}: {did}, not {want if key == 'A' else 'menu'}")
                wrong += g.complaints()
    return wrong


def psynergy_ring(view, mark, G):
    """The ring of icons: it holds what the party can cast in the field, once each, no healing; Left and Right turn it, A casts for its
    cost by who has the most PP, B leaves; L and R make it that button's shortcut, L2 and R2 theirs, and those cast. While it
    is open nothing reaches the game, and it opens on the last one cast."""
    words = {"tbs": 0x02000460, "tla": 0x02000480}[G.which]
    heal, spells = {"tbs": 93, "tla": 93}[G.which], [24, MOVE, 141]
    wrong = []
    with G(view, options=dict(FieldPsynergy=1, FieldPsynergyReveal=0, FieldPsynergyRetreat=0)) as g:
        begin(g)
        g.keys("ST .*60 B .*60")
        g.warp({"tbs": 5, "tla": 44}[g.which], 1)
        g.run(400)
        who = g.members()
        g.poke(taught(g, [141, heal, 24, MOVE], (300, 200)) + [(words, bytes(4))])
        g.run(10)

        def press(name):
            g.c(cmd="game_hotkey", name=name)
            g.run(6)

        def pp():
            return [u["pp"] for u in g.party()][:2]

        def shortcuts():
            return struct.unpack("<2H", g.read(words, 4))

        def casts(what, spell, caster):
            before = pp()
            what()
            g.run(6)
            if not g.until(lambda: g.mode() == "free", 900):
                wrong.append(f"after Psynergy {spell} the hero does not get to walk")
            g.run(30)
            want = [n - (cost(g, spell) if i == caster else 0) for i, n in enumerate(before)]
            if pp() != want or options_of(g, PsynergyLastCast=spell).get("PsynergyLastCast") != spell:
                wrong.append(f"Psynergy {spell}: PP {before} become {pp()}, not {want}; the last cast is {options_of(g).get('PsynergyLastCast')}")
        spot, start = g.hero(), g.dir + "/start.st"
        g.store(start)
        press("PsynergyMenu")
        seen = []
        for _ in range(len(spells) + 1):                    # once round, L on each
            g.run(4, "LB")
            g.run(8)
            seen.append(shortcuts()[0])
            g.run(4, "R")
            g.run(8)
        if seen != [s | who[0] << 10 for s in spells + spells[:1]]:
            wrong.append(f"the ring holds {[(s & 1023, s >> 10) for s in seen]} (Psynergy, hero), not {spells} of hero {who[0]}")
        mark("ring", g)
        for key in "UDLR":
            g.run(20, key)
        g.keys("SE ST")
        if g.hero() != spot or g.mode() != "free":
            wrong.append(f"while the ring is open the keys reach the game: {g.mode()}, hero from {spot} to {g.hero()}")
        before = pp()
        g.tap("B", 30)
        if pp() != before:
            wrong.append("B in the ring costs PP")
        g.run(20, "D")
        if g.hero() == spot:
            wrong.append("after B the hero does not walk")
        g.load(start)
        g.run(10)
        press("PsynergyMenu")                               # on the first
        g.tap("L", 12)                                      # back past it, to the last
        g.run(4, "RB")
        g.run(8)
        press("PsynergyL2")
        g.tap("L", 12)
        press("PsynergyR2")
        if shortcuts()[1] & 1023 != 141 or [options_of(g, PsynergyShortcutL2=141, PsynergyShortcutR2=MOVE).get("PsynergyShortcut" + b) for b in ("L2", "R2")] != [141, MOVE]:
            wrong.append(f"R, L2 and R2 were given 141, 141 and {MOVE}: {shortcuts()}, {options_of(g)}")
        casts(lambda: g.run(4, "A"), MOVE, 0)
        for key, spell in (("PsynergyL2", 141), ("PsynergyR2", MOVE)):
            casts(lambda: press(key), spell, 0)
        g.poke([(g.UNITS + 332 * i + 0x3A, struct.pack("<H", n)) for i, n in zip(who, (100, 200))])
        press("PsynergyMenu")                               # opens on Move, the last cast, which now the second hero has the most PP for
        casts(lambda: g.run(4, "A"), MOVE, 1)
        g.tap("SE", 60)
        before = g.mode()
        press("PsynergyMenu")
        g.tap("B", 60)
        g.tap("B", 60)
        if before != "menu" or g.mode() != "free":
            wrong.append(f"the hotkey in the game's own menu: {before}, then {g.mode()}")
        g.poke([(g.UNITS + 332 * i + 0x58, bytes(128)) for i in who])
        press("PsynergyMenu")
        at = g.hero()
        g.run(20, "D")
        g.run(20, "U")
        g.run(20, "L")
        if g.hero() == at:
            wrong.append("with no Psynergy to show, the hotkey stops the hero")
        wrong += g.complaints()
    return wrong


def infinite(view, mark, G):
    """The cheats Infinite HP and Infinite PP: each fills up its own of the two and leaves the other, in the field, when the game
    works out the stats anew and in a fight, for the heroes and not for the enemies; switched off, what is lost stays lost. A Challenge Mode game has neither."""
    wrong = []
    for solo in (False, True):
        with G(view) as g:
            begin(g, heroes=(0,) if solo else ())
            who, start = g.members(), g.dir + "/start.st"
            low = [(g.UNITS + 332 * i + 0x38, struct.pack("<2h", 5, 1)) for i in who]
            low += [(g.UNITS + 332 * i + 0x14, struct.pack("<2h", 5 * 0x4000 // u["hpmax"], 0x4000 // u["ppmax"])) for i, u in zip(who, g.party())]
            g.poke(low)                                     # the values, and the shares of the maximum that go with them
            g.run(5)
            g.store(start)

            def look():
                return [(u["hp"] == u["hpmax"], u["pp"] == u["ppmax"]) for u in g.party()]
            for hp in (0, 1):
                for pp in (0, 1):
                    g.load(start)
                    g.c(cmd="infinite", hp=hp, pp=pp)
                    g.run(5)
                    want = [(bool(hp) and not solo, bool(pp) and not solo)] * len(who)
                    if look() != want:
                        wrong.append(f"solo {solo}, HP {hp}, PP {pp}: (full HP, full PP) are {look()}, not {want}")
                    if solo:
                        continue
                    for i in who:                           # the game works out the stats anew: a Djinni comes and goes
                        for op in ("give_djinni", "take_djinni"):
                            g.c(cmd="save_editor", op=op, hero=i, value=3 * 32 + {"tbs": 6, "tla": 17}[g.which])
                            g.run(3)
                            if bool(g.u32(g.UNITS + 332 * i + 0x104)) != (op == "give_djinni"):
                                wrong.append(f"hero {i}: {op} leaves the Djinn at {g.u32(g.UNITS + 332 * i + 0x104):#x}")
                    if look() != want:
                        wrong.append(f"HP {hp}, PP {pp}, after the stats are worked out anew: (full HP, full PP) are {look()}, not {want}")
            g.c(cmd="infinite", hp=0, pp=0)
            g.poke(low)
            g.run(30)
            if any(a or b for a, b in look()):
                wrong.append(f"solo {solo}, switched off again: {look()}")
            if solo:
                continue
            g.load(start)
            g.c(cmd="infinite", hp=1, pp=1)
            foes = meet(g)
            low, down = False, sum(hp for hp, _ in foes)
            for _ in range(400):
                if not g.battle():
                    break
                g.tap("A", 20)
                now = g.foes()
                if now and sum(hp for hp, _ in now) < down:
                    low = True
                if g.battle() and look() != [(True, True)] * len(who):
                    g.run(2)
                    if g.battle() and look() != [(True, True)] * len(who):
                        wrong.append(f"in the fight the heroes have {[(u['hp'], u['pp']) for u in g.party()]}")
                        break
            if g.battle() or not low:
                wrong.append(f"with both on the fight goes on, enemies at {g.foes()}")
            wrong += g.complaints()
    return wrong


def save_editor(view, mark, G):
    """The save editor's changes, its page left aside (`window: save editor` clicks it): coins, a level, an item and a Djinni change what
    they name and nothing else; a Djinni given and taken away leaves no trace; what cannot be is refused. What was changed comes back
    from the game's own save, both trackers agree with it, and the next fight can be won. A Challenge Mode game refuses it all."""
    wrong, herb, most = [], 180, 999999
    bag = lambda r: [w for w in struct.unpack_from("<15H", r, 0xD8) if w]                   # noqa: E731
    djinn = lambda r: (struct.unpack_from("<4I", r, 0xF8), tuple(r[0x118:0x11C]))           # noqa: E731

    def now(g):
        return dict(coins=g.coins(), flags=g.read(g.FLAGS, 0x200), heroes=[g.read(g.UNITS + 332 * i, 332) for i in range(8)])

    def change(g, op, hero, value, may=()):
        """That hero's record before and after, once nothing but `may` and the hero has changed."""
        a = now(g)
        g.c(cmd="save_editor", op=op, hero=hero, value=value)
        g.run(4)
        b = now(g)
        others = [i for i in range(8) if i != hero and a["heroes"][i] != b["heroes"][i]]
        if others or any(a[k] != b[k] for k in ("coins", "flags") if k not in may):
            wrong.append(f"{op} {value} for hero {hero} also changes {others or 'coins or flags'}")
        return a["heroes"][hero], b["heroes"][hero]
    with G(view, options=dict(DjinnTracker=1, TreasureTracker=1)) as g:
        begin(g)
        g.keys("ST .*60 B .*60")
        for want, value in ((1234, 1234), (most, most + 5), (0, 0), (4321, 4321)):
            a, b = change(g, "coins", 0, value, ("coins",))
            if g.coins() != want or a != b:
                wrong.append(f"coins set to {value} are {g.coins()}")
        for me in g.members():
            start = g.read(g.UNITS + 332 * me, 332)
            a, b = change(g, "level", me, start[15] + 3)
            if b[15] != a[15] + 3 or bag(a) != bag(b) or djinn(a) != djinn(b) or b[0x34:0x36] == a[0x34:0x36]:
                wrong.append(f"hero {me}: level {a[15]} raised by 3 is {b[15]}, bag {bag(a)} and {bag(b)}")
            for low in (start[15], b[15], 100):             # only up, and not above 99
                a, b = change(g, "level", me, low)
                if a != b:
                    wrong.append(f"hero {me}: level {a[15]} set to {low} changes something")
            count = lambda r: sum((w >> 11) + 1 for w in bag(r) if w & 511 == herb)         # noqa: E731
            a, b = change(g, "give", me, herb)
            if count(b) != count(a) + 1 or [w for w in bag(b) if w & 511 != herb] != [w for w in bag(a) if w & 511 != herb]:
                wrong.append(f"hero {me}: a Herb given to {bag(a)} makes {bag(b)}")
            slots = [w & 511 for w in struct.unpack_from("<15H", b, 0xD8)]
            c, d = change(g, "remove", me, slots.index(herb))
            if bag(d) != bag(a):
                wrong.append(f"hero {me}: given a Herb and taken away, {bag(a)} is {bag(d)}")
            worn = next((i for i, w in enumerate(struct.unpack_from("<15H", d, 0xD8)) if w >> 9 & 1), None)
            if worn is not None and len(set(change(g, "remove", me, worn))) > 1:
                wrong.append(f"hero {me}: something worn can be removed")
            per, owned = {"tbs": 7, "tla": 18}[g.which], [struct.unpack_from("<4I", r, 0xF8) for r in now(g)["heroes"]]
            for e in range(4):
                free = next(i for i in range(per - 1, -1, -1) if not any(o[e] >> i & 1 for o in owned))
                flags = g.read(g.FLAGS, 0x200)
                a, b = change(g, "give_djinni", me, 32 * e + free, ("flags",))
                if djinn(b)[0][e] != djinn(a)[0][e] | 1 << free or djinn(b)[1][e] != djinn(a)[1][e] + 1 or not g.flag(0x30 + 20 * e + free):
                    wrong.append(f"hero {me}: Djinni {free} of element {e} given to {djinn(a)} makes {djinn(b)}")
                wrong += [f"after a Djinni was given {w}" for w in trackers.agree(g)]
                other = next(i for i in range(8) if i != me)
                if len(set(change(g, "give_djinni", other, 32 * e + free))) > 1 or len(set(change(g, "take_djinni", other, 32 * e + free))) > 1:
                    wrong.append(f"another hero gets or loses the Djinni that hero {me} holds")
                b, c = change(g, "take_djinni", me, 32 * e + free, ("flags",))
                if c != a or g.read(g.FLAGS, 0x200) != flags:
                    wrong.append(f"hero {me}: Djinni {free} of element {e}, given and taken away, leaves its mark on bytes {[hex(i) for i in range(332) if a[i] != c[i]]}")
                if e != 1:                                  # three stay
                    change(g, "give_djinni", me, 32 * e + free, ("flags",))
                    owned = [struct.unpack_from("<4I", r, 0xF8) for r in now(g)["heroes"]]
        me = g.members()[0]
        for _ in range(16):                                 # a full bag takes no more
            change(g, "give", me, 1)
        a, b = change(g, "give", me, 1)
        if a != b or len(bag(b)) != 15:
            wrong.append(f"a full bag of {len(bag(a))} takes one more: {len(bag(b))}")
        kept = now(g)
        with save_and_continue(g, view) as again:
            back = now(again)
            for i in again.members():
                if back["heroes"][i][:0x12B] != kept["heroes"][i][:0x12B]:
                    wrong.append(f"hero {i} comes back from the save with other bytes at {[hex(k) for k in range(0x12B) if back['heroes'][i][k] != kept['heroes'][i][k]]}")
            if back["coins"] != kept["coins"]:
                wrong.append(f"{kept['coins']} coins come back as {back['coins']}")
            again.run(5)
            wrong += [f"after loading {w}" for w in trackers.agree(again)]
            meet(again)
            fought(again, wrong, "after the changes")
            wrong += again.complaints()
    with G(view) as g:
        begin(g, heroes=(0,))
        before = now(g)
        for op, value in (("coins", 777), ("level", 9), ("give", herb), ("give_djinni", 3)):
            g.c(cmd="save_editor", op=op, hero=g.members()[0], value=value)
        g.run(5)
        if now(g) != before:
            wrong.append("a Challenge Mode game lets the save editor change it")
    return wrong


def seed_sheet(view, mark, G):
    """The seed's spoiler sheet with Psynergy by class: no two entries have the same name, a class of the story that nobody of the run can have
    is left out, and what a hero knows is what the sheet has for them and for the class the game says they are in: the usual one, and
    after a Djinni is set in the menu one of the two called Swordsman, which the elements it names tell apart."""
    import seeds                                            # which imports this file
    table, wide, elements = *{"tbs": (0x08084B1C, False), "tla": (0x080C15F4, True)}[G.which], ("Venus", "Mercury", "Mars", "Jupiter")
    wrong, seen = [], set()
    with G(view) as g:
        begin(g)
        g.keys("ST .*60 B .*60")
        two = g.members()[:2]
        first = 0 if G.which == "tbs" else 7                # the first Djinni that the game has of an element
        g.poke([(RUN, seeds.run_bytes(12345, treasure=0, coins=0, weapons=0, armour=0, psynergy=1, by_class=1))])
        for n, i in enumerate(two):                         # two of Mercury each, none set
            at = g.UNITS + 332 * i
            g.poke([(at + 0xF, b"\x32"), (at + 0xF8, struct.pack("<8I", 0, 3 << first + 2 * n, 0, 0, 0, 0, 0, 0)), (at + 0x118, bytes([0, 2, 0, 0, 0, 0, 0, 0]))])
        g.run(10)
        sheet = {s["title"].removeprefix("Psynergy: "): s for s in g.c(cmd="seed_sheet")["sheet"]}
        if len(sheet) != len(g.c(cmd="seed_sheet")["sheet"]):
            wrong.append("the sheet has two entries with the same name")
        if G.which == "tbs" and any(t.startswith("Flame User") for t in sheet):
            wrong.append("the sheet lists Flame User, which only Jenna has in the prologue, with the usual Psynergy")

        def look(when, two=two):
            g.c(cmd="second_screen", kind="", arg=0)        # the first word connects it
            g.run(10)
            heroes = {h["id"]: h for h in g.c(cmd="second_screen", kind="", arg=0)["screen"]["game"]["party"]}
            for i in two:
                at, name = g.UNITS + 332 * i, g.unit(i)["name"]
                cls = g.read(at + 0x129, 1)[0]
                need = g.read(table + 0x54 * cls + 4, 4)
                title = heroes[i]["cls"]
                if title not in sheet:                      # one of several with this name
                    order = sorted((e for e in range(4) if need[e]), key=lambda e: -need[e])
                    title += f" ({', '.join(f'{elements[e]} {need[e]}' for e in order)})"
                seen.add(title)
                if title not in sheet or name not in sheet:
                    wrong.append(f"{when}: the sheet has nothing for {name}, {title}")
                    continue
                want = {spell for level, spell in sheet[title]["grants"] + sheet[name]["grants"] if level <= 50}
                have = {w & 0x3FFF for w in struct.unpack("<64H", g.read(at + 0x58, 128))[::2] if w & 0x8000}
                if have != want:
                    wrong.append(f"{when}: {name}, {title}, knows {sorted(have)}, by the sheet {sorted(want)}")
        g.keys("A .*60 R .*20 A .*90 RB .*90")
        g.shot("seed-sheet-set-" + G.which)
        look("one Djinni set", two[:1])                 # the other has not been worked out since the run was put in
        g.keys("R .*30 RB .*90")
        look("both set")
        g.keys("RB .*90")
        look("one on standby again")
        wrong += g.complaints()
    if len([t for t in seen if t.startswith("Swordsman (")]) != 2:
        wrong.append(f"the classes seen are {sorted(seen)}, not both kinds of Swordsman")
    return wrong


def warned(g, wrong, what, expected):
    """Whether Infinite HP puts its warning into the picture of this fight: in the top left corner, and nowhere else."""
    state, seen = g.dir + "/warned.st", []
    g.store(state)
    for on in (0, 1):
        g.load(state)
        g.c(cmd="infinite", hp=on, pp=0)
        g.run(2)
        seen.append(g.shot(f"warned-{what}-{on}"))
    g.c(cmd="infinite", hp=0, pp=0)
    g.load(state)
    (w, h, off), (_, _, on) = seen
    dots = [(i // 3 % w - (w - 240) // 2, i // 3 // w - (h - 160) // 2) for i in range(0, len(off), 3) if off[i:i + 3] != on[i:i + 3]]
    if bool(dots) != expected:
        wrong.append(f"{what}: Infinite HP {'shows no' if expected else 'changes the picture, a'} warning")
    elif dots:
        box = min(x for x, _ in dots), min(y for _, y in dots), max(x for x, _ in dots), max(y for _, y in dots)
        if box[0] < 0 or box[1] < 0 or box[2] > 135 or box[3] > 39 or box[2] < 120 or box[3] < 30:
            wrong.append(f"{what}: the warning covers {box}, not the corner of 136 x 40")


def opening_fight(view, mark, G):
    """The fight that the story wants lost, or won by nobody (The Broken Seal's first night), with Infinite HP: it does not end while the
    cheat is on, and says so in a corner. Switched off in the middle, it ends, and the story goes on as without the cheat, three years
    later. Another fight has no such warning."""
    import scenes                                           # which imports this file
    wrong, went = [], []
    for on in (0, 1):
        with G(view) as g:
            g.new_game(skip_opening=False)
            for _ in range(200):
                g.tap("A", 40)
                if g.mode() == "free" and scenes.walks(g):
                    break
            bits = {}
            for flag in (1, 0x834, 0x837, 0x840, 0x842):    # Garet is there, the storm, he joined, sent to the elders, he left
                bits[g.FLAGS + (flag >> 3)] = bits.get(g.FLAGS + (flag >> 3), 0) | 1 << (flag & 7)
            g.poke([(at, (255, bit)) for at, bit in bits.items()] + [(g.PARTY, bytes([0, 1, 255, 255]))])
            g.run(5)
            g.warp(5, 8)                                    # Vale's plaza, where the travelers talk
            for _ in range(300):
                g.tap("A", 20)
                if g.battle() and g.foes():
                    break
            else:
                return wrong + [f"Infinite HP {on}: no fight, room {g.room()}, {g.mode()}"]
            mark("fight", g)
            if on:
                g.run(100)
                warned(g, wrong, "opening", True)
                g.c(cmd="infinite", hp=1, pp=0)
                if g.fight(12000) is not None:
                    wrong.append("the fight ends with Infinite HP on")
                g.c(cmd="infinite", hp=0, pp=0)
            if g.fight() is None:
                return wrong + [f"Infinite HP {on}, then off: the fight does not end"]
            way = []
            for _ in range(1500):
                now = g.room(), g.flag(0x834)
                if now not in way:
                    way.append(now)
                if g.room() != 5 and g.mode() == "free" and scenes.walks(g):
                    break
                g.tap("A", 20)
            else:
                wrong.append(f"Infinite HP {on}: the story stops in room {g.room()}, {g.mode()}")
            went.append((way, [u["name"] for u in g.party()]))
            wrong += g.complaints()
    with G(view) as g:
        begin(g)
        meet(g)
        warned(g, wrong, "other fight", False)
    return wrong + ([] if went[0] == went[1] else [f"the story goes on to {went[1]}, without the cheat to {went[0]}"])


def drop_chance(view, mark, G):
    """The cheat for found items: the same fight's last blow with 24 different dice. At 0x nothing is ever found, at 10x more often, and
    whatever is found at the usual chance is found then too."""
    wrong, found, state = [], {}, ""
    dice = {"tbs": 0x020023A8, "tla": 0x020054C8}[G.which]
    for step in (0, 2, 5):
        with G(view, options=dict(DropMultiplier=step)) as g:
            begin(g)
            g.strengthen()
            state = g.dir + "/fight.st"
            meet(g)
            g.store(state)
            found[step] = []
            for n in range(24):
                g.load(state)
                g.poke([(dice, struct.pack("<I", 0x1234567 * n + 1))])
                bags = lambda: sorted(x for u in g.members() for x in struct.unpack("<15H", g.read(g.UNITS + 332 * u + 0xD8, 30)) if x)
                before = bags()
                g.fight()
                found[step].append(bags() != before)
            wrong += g.complaints()
    if any(found[0]) or any(a and not b for a, b in zip(found[2], found[5])) or sum(found[5]) <= sum(found[2]):
        wrong.append(f"items found in 24 fights: {sum(found[0])} at 0x, {sum(found[2])} usually, {sum(found[5])} at 10x")
    return wrong


def encounter_rate(view, mark, G):
    """The setting for fights on the way: over the same steps the game's own count to the next fight grows as usual, half as fast, not at
    all, or twice as fast, and the hero walks the same."""
    count, ends = [], []
    at = {"tbs": 0x02000478, "tla": 0x02000498}[G.which]
    for rate in range(4):
        with G(view, options=dict(EncounterRate=rate)) as g:
            begin(g)
            g.keys("ST .*60 B .*60")
            g.poke([(at, bytes(4))])
            for _ in range(4):
                g.run(40, "L" if g.which == "tbs" else "U")
                g.run(40, "R" if g.which == "tbs" else "D")
            count.append(g.u32(at))
            ends.append((g.mode(), g.hero()))
    usual, half, off, double = count
    if not usual or off or double != 2 * usual or abs(2 * half - usual) > usual // 10:
        return [f"the count to the next fight: usually {usual}, half {half}, off {off}, double {double}"]
    return [f"the hero ends elsewhere: {ends}"] if len(set(ends)) > 1 else []


def through_people_not_doors(view, mark, G):
    """The cheat Walk through walls: he walks straight through a person who otherwise makes him step aside or stop. A house door, a talk, a ladder
    up and down and in The Lost Age a rope and a tightrope go as without the cheat. Sideways from a ladder the wall gives way after a push, and
    a door that has answered does so again after a savestate from before it."""
    tbs = G.which == "tbs"
    door, ladder, top = ((5, 1), (24, 648, 0, 424), 64) if tbs else ((44, 1), (17, 472, 0, 232), 32)
    ropes = () if tbs else ((103, 200, 96, 232), (54, 184, 32, 184))

    def tour(cheat):
        with G(view, options={"WalkThroughWalls": cheat}) as g:
            begin(g)
            g.keys("ST .*60 B .*60")
            stand(g, *TALKS[g.which])
            g.tap("A", 60)
            talk = g.mode(), g.hero()
            g.keys("B .*60 B .*60 B .*60 B .*60")
            g.warp(*door)
            g.run(250)
            before = g.dir + "/door.st"
            g.store(before)
            again = 0
            for _ in range(200):                            # until it answers, back, and once more
                g.run(1, "U")
                if g.mode() == "busy":
                    g.load(before)
                    g.run(170 if tbs else 100, "U")
                    again = g.room()
                    break
            g.load(before)
            through = []                                    # in at the door and out again
            for k, frames in (("U", 170 if tbs else 100), ("D", 240)):
                for _ in range(frames // 5):
                    g.run(5, k)
                    through.append((g.room(), g.hero()))
                    if k == "D" and g.room() == door[0] and g.hero():
                        break
                if k == "U":                                # inside: somebody in his way
                    inside = through[-1][0]
                    g.until(lambda: g.mode() == "free", 300)
                    g.run(10)
                    x, y, height = g.hero()[:3]
                    field = g.u32(g.FIELD)
                    people = [a for a in (g.u32(field + 0x14 + 4 * n) for n in range(8, 40)) if a and g.u32(a + 8)]
                    back = g.dir + "/inside.st"
                    g.store(back)
                    near = []
                    for _ in range(70):
                        if people:
                            g.poke([(people[0] + 8, struct.pack("<3i", x << 16, height << 16, (y + 24) << 16))])
                        g.run(1, "D")
                        near.append(abs(g.hero()[0] - x) + abs(g.hero()[1] - y - 24) if g.hero() else 99)
                    g.load(back)
            climbs = []
            stand(g, *ladder)
            for k in "UD":
                rail = []
                for _ in range(60):
                    g.run(3, k)
                    rail.append(g.hero()[1:3])
                    if rail[-1][1] == (top if k == "U" else 0):
                        break
                climbs.append(rail)
                g.run(2, k)
            streets = []
            for entrance in () if tbs else range(2, 10):    # Contigo's doors are exits, not steps
                g.warp(236, entrance)
                g.run(250)
                for _ in range(24):
                    g.run(5, "U")
                    if g.room() != 236:
                        break
                g.run(60)
                streets.append(g.room())
            stand(g, *ladder)
            g.run(60, "L")
            aside = ladder[1] - g.hero()[0]
            crossed = []
            for spot in ropes:
                stand(g, *spot)
                g.run(20)
                for _ in range(40):
                    g.run(3, "R")
                    crossed.append(g.hero())
            return inside, through, min(near), len(people), talk, climbs, again, aside, crossed, streets, g.complaints()
    off, on = tour(0), tour(1)
    wrong = off[-1] + on[-1]
    if off[0] == door[0] or not off[3] or off[4][0] != "busy" or [r[-1][1] for r in off[5]] != [top, 0] or off[7] > 24 or \
            ropes and (len({h for h in off[8]}) < 40 or 236 in off[9]):
        return wrong + [f"this shows nothing: door to room {off[0]}, {off[3]} people, talk {off[4]}, ladder {[r[-1] for r in off[5]]}, "
                        f"{off[7]} dots aside of it, ropes {off[8][::8]}, doors {off[9]}"]
    for what, a, b in (("the door leads to room", off[0], on[0]), ("the way out ends in", off[1][-1][0], on[1][-1][0]), ("a talk", off[4], on[4]),
                       ("the door after loading leads to room", off[6], on[6]), ("the ropes", off[8][::4], on[8][::4]),
                       ("Contigo's doors lead to rooms", off[9], on[9]),
                       ("the ladder's heights", *([[h for _, h in r] for r in t[5]] for t in (off, on)))):
        if a != b:
            wrong.append(f"{what} {a}, with the cheat {b}")
    if on[6] != on[0]:
        wrong.append(f"the door, after a savestate from before it was loaded: room {on[6]}, not {on[0]}")
    if on[7] < 40:
        wrong.append(f"sideways from the ladder he comes {on[7]} dots far with the cheat, {off[7]} without")
    if not on[2] <= 3 < off[2]:
        wrong.append(f"a person in his way: {off[2]} dots off is the nearest he gets, with the cheat {on[2]}")
    return wrong


SEED = {"tbs": 0x03001CB4, "tla": 0x030011BC}               # the game's random numbers


def same_fights(view, mark, G):
    """The setting for fights on the way changes when one comes, not which: where the game's own count is full, the next step brings the same
    enemies in the same order at every rate, at Off none. Eight times, each with other random numbers. At Half every other step
    counts, so that the fight comes with this step or the next."""
    way = "L" if G.which == "tbs" else "U"

    def tries(rate):
        out = []
        with G(view, options=dict(EncounterRate=rate)) as g:
            g.load(start)
            for n in range(8):
                for again in range(2):
                    if again:                               # one step for nothing, so that Half counts the next one
                        g.load(start)
                        g.poke([(COUNTER[G.which], bytes(4))])
                        g.run({"tbs": 3, "tla": 37}[G.which], way)
                    g.load(start)
                    g.run(1)
                    g.poke([(COUNTER[G.which], struct.pack("<I", 0x0FFFFFFF)), (SEED[G.which], struct.pack("<I", 12345 + 0x3C6EF35F * n & 0xFFFFFFFF))])
                    came = 0
                    while came < 240 and not g.battle():
                        g.run(1, way)
                        came += 1
                    if g.battle():
                        g.until(g.foes, 600)
                        g.run(300)
                        at = g.u32(g.FOES)
                        out.append((came, tuple(g.read(at + 332 * i, 0x3A) for i in range(5) if g.u32(at + 332 * i + 0x34) & 0xFFFF)))
                    else:
                        out.append((0, ()))
            return out, g.complaints()
    with G(view) as first:
        begin(first)
        first.keys("ST .*60 B .*60")
        start = first.dir + "/start.st"
        first.store(start)
        (usual, wrong), (half, a), (off, b), (double, c) = map(tries, range(4))
    wrong += a + b + c
    if any(not foes for _, foes in usual) or len({foes for _, foes in usual}) < 2:
        return wrong + [f"this shows little: {len({foes for _, foes in usual})} different fights, the steps took {[came for came, _ in usual]}"]
    if any(came for came, _ in off):
        wrong.append(f"at Off a fight came after {[came for came, _ in off]} frames")
    if double != usual:
        wrong.append(f"at Double other fights: {[n // 2 for n in range(16) if double[n] != usual[n]]}, after {[d[0] for d in double]} frames, usually {[u[0] for u in usual]}")
    for n in range(0, 16, 2):
        if usual[n] not in half[n:n + 2] or not all(foes for _, foes in half[n:n + 2]):
            wrong.append(f"at Half another fight, number {n // 2}: after {[h[0] for h in half[n:n + 2]]} frames, usually {usual[n][0]}")
    return wrong


def debug_rooms(view, mark, G):
    """The cheat Debug rooms in Retreat: below the towns the list has the games' leftover test rooms; going there costs nothing, and Retreat
    there leads back to the very spot. Switched off, they are not in the list."""
    wrong, (count, first) = [], {"tbs": (10, 191), "tla": (12, 313)}[G.which]
    town = list(TOWNS[G.which])[0]
    for on in (0, 1):
        with G(view, options=dict(DebugRoomsInRetreat=on, FieldPsynergy=0, FieldPsynergyReveal=0, FieldPsynergyRetreat=1)) as g:
            begin(g)
            g.keys("ST .*60 B .*60")
            start, bank = g.dir + "/start.st", bytearray(g.read(g.FLAGS + 0x30, 0x10))
            for n in TOWNS[G.which]:
                bank[n >> 3] &= ~(1 << (n & 7))
            bank[town >> 3] |= 1 << (town & 7)
            g.poke([(g.FLAGS + 0x30, bytes(bank))])
            g.run(20)
            g.store(start)
            spot, before = g.hero(), [u["pp"] for u in g.party()]
            for row in (1, 2, count) if on else (1,):
                g.load(start)
                g.run(5)
                g.c(cmd="second_screen", kind="cast", arg=RETREAT)
                g.run(60)
                for _ in range(row):
                    g.tap("D", 12)
                g.tap("A", 60)
                g.until(lambda: g.mode() == "free", 900)
                g.run(120)
                pp = [u["pp"] for u in g.party()]
                if not on:
                    if first <= g.room() < first + count:
                        wrong.append(f"switched off, the second row still leads to room {g.room()}")
                    continue
                if g.room() != first + row - 1 or pp != before and row < 9:        # "Menu test" itself gives levels
                    wrong.append(f"row {row + 1} leads to room {g.room()}, not {first + row - 1}; PP {before} to {pp}")
                    continue
                g.c(cmd="second_screen", kind="cast", arg=RETREAT)
                for _ in range(20):
                    g.tap("A", 40)
                    if g.room() == WORLD:
                        break
                g.until(lambda: g.mode() == "free", 1200)
                if g.room() != WORLD or g.hero() != spot:
                    wrong.append(f"Retreat in room {first + row - 1} leads to room {g.room()} at {g.hero()}, not back to {spot}")
            wrong += g.complaints()
    return wrong


def cases(which):
    """[(name, scene, view)] for scenes.py."""
    G = {"tbs": Game, "tla": LostAge}[which]
    return [(("lost age " if which == "tla" else "") + "beta " + f.__name__.replace("_", " "),
             lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (hard, hard_switched, randomizer, challenge, challenge_defeat, challenge_revive, custom_battle, custom_battle_crowded, custom_battle_giant, modes_and_seamless)
             + ((challenge_finals, challenge_lesson_loaded) if which == "tbs" else (challenge_lesson, challenge_full_bag, custom_battle_alone, custom_battle_story_boss))] + \
        [(("lost age " if which == "tla" else "") + "option " + f.__name__.replace("_", " "),
          lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (battle_speed, rewards, walking_speed, walk_through_walls, through_people_not_doors, music_choice, second_screen, second_screen_menu, better_psynergy, retreat_travel, autosave, enemy_hp_bar, tracker_lists, tracker_windows,
                                                                  auto_psynergy, select_only, psynergy_ring, infinite, save_editor, seed_sheet,
                                                                  *((opening_fight,) if which == "tbs" else ()), drop_chance, encounter_rate, encounters, same_fights, debug_rooms)]
