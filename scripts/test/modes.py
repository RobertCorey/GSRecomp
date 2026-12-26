"""The program's own modes and options, a few basic checks each: it starts, saves and loads, a fight can be fought, and it does what its
name says. That a mode which is off changes nothing is shown by all other scenes, which play with everything off, and by `original`."""
import struct

from game import BATTLE, Game, LostAge

# Payload bytes the modes use in a save file, by game: they are part of the work memory from 0x02000000 on.
CHALLENGE = {"tbs": 0x02000028, "tla": 0x02000028}
RUN, EQUIPMENT = 0x02000030, 0x02000038                    # the random run, and the shuffled equipment


def begin(g, difficulty=0, random=False, solo=False):
    """New Game with these answers, the opening skipped. `difficulty` counts down from Normal; random: everything there is to tick, and
    every question it leads to answered with its first row."""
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
    if not again.resume():
        again.shot("does not continue")
        raise RuntimeError("the game does not continue from its own save")
    return again


def meet(g):
    """Walks the world map until something attacks; its enemies' [HP, most]."""
    for i in range(160):
        g.run(60, "DLDL"[i] if i < 4 and g.which == "tbs" else "UD"[i % 2] if g.which == "tla" else "LR"[i % 2])
        if g.battle():
            g.until(g.foes, 600)
            g.run(300)
            return g.foes()
    raise RuntimeError("two minutes and more on the world map without a fight")


def fought(g, wrong, name):
    """Plain attacks until the fight they are in is over; experience must come."""
    before = sum(u["exp"] for u in g.party())
    if g.fight() is None:
        g.shot(name)
        return wrong.append("the fight does not end")
    g.until(lambda: g.mode() == "free", 3000, 60, "B")
    if sum(u["exp"] for u in g.party()) <= before:
        g.shot(name)
        wrong.append("the won fight gives no experience")


def hard(view, mark, G):
    """Hard Mode: the same enemy with half as much HP again, also after a save and Continue."""
    with G(view) as g:
        begin(g)
        normal = meet(g)
    with G(view) as g:
        begin(g, difficulty=1)
        g.run(4, "SE")                                      # the menu's flag stays set until a menu was open once
        g.run(60)
        g.tap("B", 60)
        g = save_and_continue(g, view)
        with g:
            strong = meet(g)
            wrong = [] if strong and [[a * 3 // 2, b * 3 // 2] for a, b in normal] == strong else \
                [f"enemies had {normal} (HP, most) on Normal and have {strong} on Hard, not half as much again"]
            fought(g, wrong, "hard-fight")
            return wrong + g.complaints()


def randomizer(view, mark, G):
    """Everything random: the game begins, a fight can be won, and the run is the same one after a save and Continue. Without, the
    save holds nothing of it. The seed differs each time; a failure names it."""
    with G(view) as g:
        begin(g)
        if any(g.read(RUN, 16)):
            return [f"a game without anything random has a run: {g.read(RUN, 16).hex()}"]
    with G(view) as g:
        begin(g, random=True)
        run, party = g.read(RUN, 16), g.party()
        if run[4:5] != b"R" or g.room() != 2:
            g.shot("randomizer")
            return [f"the random run does not begin: room {g.room()}, run {run.hex()}"]
        g = save_and_continue(g, view)
        with g:
            wrong = []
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


def cases(which):
    """[(name, scene, view)] for scenes.py."""
    G = {"tbs": Game, "tla": LostAge}[which]
    return [(("lost age " if which == "tla" else "") + "beta " + f.__name__.replace("_", " "),
             lambda view, mark, f=f: f(view, mark, G), "240x160") for f in (hard, randomizer, challenge, custom_battle)]
