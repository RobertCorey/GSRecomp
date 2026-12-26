"""Do the shortcuts of these tests change the game? Plays the same presses with and without them and compares the whole memory.

  run.py shortcuts [tbs|tla] [--minutes 2] [--seed 1] [--view 240x160] [--only WORD]

The tests play without a window, without sound, faster than a player and over a debug connection, with compiling while playing left
out. From one savestate this plays: `debug` as the tests do; `plain` the same presses by the game's own replay, without the connection;
then as a player has it, in a window at normal speed: `window`, `window sound` with a sound device that takes its time, and
`window compile` and `window compiled`, which translate code while playing, with an empty folder for it and with a full one.
At the end each has written its memory: with and without a window it must be the same, byte for byte. The debug connection stops
some 68 lines of the picture earlier in the frame than the game's own replay writes its memory, so between those two only what the
game would save is compared: party, bags, coins, flags, the room and where the party stands.

Two shortcuts change the game on purpose, so there the outcome is compared: `warp` against walking in through the door, and `strong`,
a fight with raised numbers, against the same fight without."""
import argparse
import json
import os
import random
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import build
import game

CLASSES = {"tbs": game.Game, "tla": game.LostAge}
WORK = os.path.join(build.OUT, "shortcuts")
# Where the game writes its memory (GBARECOMP_MEM_DUMP): the parts that hold the game, without the console's registers, which count on.
PARTS = (("work RAM", 0, 0x40000), ("fast RAM", 0x40000, 0x8000), ("colours", 0x48400, 0x400), ("picture memory", 0x48800, 0x18000),
         ("sprites", 0x60800, 0x400))
PLAYER = dict(GBARECOMP_PRESENT_IN_PLACE="0", GBARECOMP_EXPERIMENTAL_FIXES="1", GBARECOMP_AUDIO_STEREO="1", GSR_HOST_EFFECTS="1", GSR_GPU_FIELD="1",
              GSR_GPU_FIELD_ONLY="1", GSR_GPU_FIELD_WIDE="1", GSR_UNPACKER_CATCH="1", GBARECOMP_HANG_WATCHDOG="0", SDL_AUDIODRIVER="dummy")


def presses(seed, frames):
    """[(frames, buttons)] of somebody who walks about, talks, opens menus and fights. The same for the same seed."""
    r, out, n = random.Random(seed), [], 0
    while n < frames:
        kind = r.random()
        if kind < 0.6:
            some = [(r.randint(20, 200), r.choice("UDLR") + r.choice(("", "", "+B")))]
        elif kind < 0.9:
            some = [(4, "A"), (r.randint(16, 60), "")] * r.randint(1, 8)
        elif kind < 0.95:
            some = [(4, r.choice(("SE", "ST"))), (60, ""), (4, r.choice("UDLR")), (30, ""), (4, "B"), (40, ""), (4, "B"), (40, "")]
        else:
            some = [(4, "B"), (30, "")]
        out += some
        n += sum(s[0] for s in some)
    return out


def mask(keys):
    v = 0x3FF
    for k in filter(None, keys.split("+")):
        v &= ~game.KEYS[k]
    return v


def split(dump):
    if len(dump) != 0x60C00:
        raise RuntimeError(f"the memory written has {len(dump)} bytes")
    return {name: dump[a:a + n] for name, a, n in PARTS}


def debug(which, state, plan, view):
    """As the tests play. Returns (memory, frame number at the start, frames, what happened on the way)."""
    seen = dict(rooms=set(), fights=0)
    with CLASSES[which](view) as g:
        g.load(state)
        first = g.c(cmd="frame")["frame"]
        was = False
        for n, keys in plan:
            g.run(n, keys)
            now = g.battle()
            seen["fights"] += now and not was
            was = now
            seen["rooms"].add(g.room())
        last = g.c(cmd="frame")["frame"]
        memory = {"work RAM": g.read(0x02000000, 0x40000), "fast RAM": g.read(0x03000000, 0x8000), "colours": g.read(0x05000000, 0x400),
                  "picture memory": g.read(0x06000000, 0x18000), "sprites": g.read(0x07000000, 0x400)}
        return memory, first, last - first, f"{len(seen['rooms'])} rooms, {seen['fights']} fights", g.complaints()


def replay(which, state, plan, view, name, first, frames, window, heal=None, sound=False):
    """The same presses by the game's own replay, without the debug connection."""
    folder = os.path.join(WORK, f"{which} {name}")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    # The replay changes the buttons where the picture ends, the debug connection where it began: a frame earlier for the game.
    at, rows = first + 1, [f"{first},0x03FF\n"]
    for n, keys in plan:
        rows.append(f"{at},0x{mask(keys):04X}\n")
        at += n
    with open(folder + "/keys.txt", "w") as f:
        f.writelines(["# gbarecomp-keyinput-v1\n", *rows])
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
    e.update(PLAYER, GBARECOMP_INPUT_REPLAY=folder + "/keys.txt", GBARECOMP_MEM_DUMP=f"{first + frames + 1}:{folder}/memory", GBARECOMP_LOG_DIR=folder,
             GBARECOMP_CONTROLS_DIR=folder, GBARECOMP_STATE_BASE=folder + "/state", GBARECOMP_HEAL_CACHE=heal or folder + "/heal")
    if heal:
        e.update(GBARECOMP_SELFHEAL_RAM="1")
    if sound:                                               # SDL's sound card that is a file: it takes the samples in real time
        e.update(SDL_AUDIODRIVER="disk", SDL_DISKAUDIOFILE=os.devnull)
    w, h = view.split("x")
    exe = game.EXE[which]
    start = time.time()
    with open(folder + "/log.txt", "w") as log:
        p = subprocess.Popen([os.path.join(folder, os.path.basename(exe)), "--window" if window else "--no-window", "--rom", game.ROM[which],
                              "--save-path", folder + "/game.sav", "--load-state", state, "--view-width", w, "--view-height", h, "--frames", str(frames + 5)],
                             cwd=folder, env=e, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, executable=exe)
        game.running.add(p)
        try:
            code = p.wait(frames / 20 + 120)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            code = "it did not end"
        game.running.discard(p)
    seconds = time.time() - start
    with open(folder + "/log.txt", errors="replace") as f:
        log = f.read()
    if code != 0 or not os.path.exists(folder + "/memory"):
        raise RuntimeError(f"exit {code}: " + log[-500:])
    with open(folder + "/memory", "rb") as f:
        return split(f.read()), seconds, log


KEPT = 0x2000                                           # what goes into a save file


def kept(memory):
    return {name: memory[name][:KEPT] if name == "work RAM" else b"" for name, *_ in PARTS}


def differs(a, b):
    out = []
    for name, *_ in PARTS:
        off = [i for i in range(len(a[name])) if a[name][i] != b[name][i]] if a[name] != b[name] else []
        if off:
            out.append(f"{name}: {len(off)} bytes differ, the first at {off[0]:#x}, the last at {off[-1]:#x}")
    return out


VARIANTS = (("plain", dict(window=False)), ("window", dict(window=True)), ("window sound", dict(window=True, sound=True)),
            ("window compile", dict(window=True, heal=True)), ("window compiled", dict(window=True, heal=True)))


def one(which, view, seed, minutes, only):
    rows, title = [], run_name(which)
    state = os.path.join(WORK, which + ".st")
    with CLASSES[which](view) as g:
        g.new_game(skip_opening=True)
        g.run(60)
        g.store(state)
    plan = presses(seed, int(minutes * 60 / game.FRAME))
    base, first, frames, seen, wrong = debug(which, state, plan, view)
    print(f"{title}: {frames} frames, {frames * game.FRAME / 60:.1f} minutes of play at {view}, seed {seed}: {seen}", flush=True)
    rows.append(dict(name="debug", wrong=wrong, frames=frames))
    again = debug(which, state, plan, view)[0]
    rows.append(dict(name="debug again", wrong=differs(base, again), frames=frames))
    say(rows[-1])
    heal = os.path.join(WORK, which + " compiled")
    shutil.rmtree(heal, ignore_errors=True)
    def go(variant, against):
        name, how = variant
        how = dict(how, **({"heal": heal} if how.get("heal") else {}))
        memory = None
        try:
            memory, seconds, log = replay(which, state, plan, view, name, first, frames, **how)
            row = dict(name=name, wrong=differs(against, memory) if against else differs(kept(base), kept(memory)), frames=frames,
                       seconds=seconds, a_second=frames / seconds)
            row["compiled files"] = sum(len(f) for _, _, f in os.walk(heal)) if how.get("heal") else 0
        except RuntimeError as e:
            row = dict(name=name, wrong=[str(e)], frames=0)
        say(row)
        return row, memory
    row, plain = go(VARIANTS[0], None)
    rows.append(row)
    if plain:
        some = [v for v in VARIANTS[1:] if only in v[0]]
        with ThreadPoolExecutor(3) as pool:                 # the last one needs what "window compile" leaves
            rows += [x[0] for x in pool.map(lambda v: go(v, plain), [v for v in some if v[0] != "window compiled"])]
        rows += [go(v, plain)[0] for v in some if v[0] == "window compiled"]
    return [dict(r, game=which, view=view, seed=seed) for r in rows]


def warp(which, view):
    """Into the first town by its door on the map, and by warp to the same room and entrance: the same place, people and picture?"""
    G, seen = CLASSES[which], []
    for way in ("walk", "warp"):
        with G(view) as g:
            g.new_game(skip_opening=True)
            here = g.room()
            if way == "walk":
                g.until(lambda: g.room() != here, 200, 1, "U")
                g.run(280)
                if g.room() == here:
                    return dict(name="warp", wrong=["walking up did not lead into a town"], frames=0)
                room, entrance = g.room(), g.u16(g.GO + 2)
            else:
                g.warp(room, entrance)
                g.run(280)
            g.run(300)
            seen.append(dict(room=g.room(), entrance=g.u16(g.GO + 2), hero=g.hero(), mode=g.mode(), coins=g.coins(), party=g.party(),
                             flags=g.read(g.FLAGS, 0x200), colours=g.read(0x05000000, 0x400)))
            seen[-1]["picture"] = g.shot(f"{which} {way} {view}")[2]
    a, b = seen
    from scenes import different
    wrong = [f"{k}: {a[k] if len(str(a[k])) < 80 else '...'} walking in, {b[k] if len(str(b[k])) < 80 else '...'} by warp" for k in a if k != "picture" and a[k] != b[k]]
    off = different(a["picture"], b["picture"])
    if off > len(a["picture"]) // 300:                      # one in a hundred: people and water move on their own clock
        wrong.append(f"{off} pixels differ, see the pictures `{which} walk` and `{which} warp`")
    return dict(name="warp", wrong=wrong, pixels=off, frames=0)


def strong(which, view):
    """The same fight with the party's own numbers and with raised ones: the same experience and coins?"""
    G, got = CLASSES[which], []
    with G(view) as g:
        g.new_game(skip_opening=True)
        g.keys("SE*4 .*60 B*4 .*60")
        if not g.reach("battle", "D*60 U*60"):
            return dict(name="strong", wrong=["no fight came"], frames=0)
        g.until(g.foes, 900)
        g.run(420)
        path = os.path.join(WORK, which + " fight.st")
        g.store(path)
    for raised in (False, True):
        with G(view) as g:
            g.run(30)
            g.load(path)
            g.run(5)
            before, coins = g.party(), g.coins()
            if raised:
                g.strengthen()
            if g.fight(60000) is None:
                return dict(name="strong", wrong=["the fight does not end" + (" with raised numbers" if raised else "")], frames=0)
            g.run(300)
            got.append(dict(experience=[u["exp"] - v["exp"] for u, v in zip(g.party(), before)], coins=g.coins() - coins, room=g.room()))
    print(f"   {run_name(which)}: own numbers {got[0]}, raised {got[1]}")
    return dict(name="strong", wrong=[f"{k}: {got[0][k]} with their own numbers, {got[1][k]} with raised ones" for k in got[0] if got[0][k] != got[1][k]], frames=0)


def run_name(which):
    import run
    return run.NAMES[which]


def say(row):
    more = f", {row['a_second']:.1f} frames a second" if row.get("a_second") else ""
    more += f", {row['pixels']} pixels differ" if row.get("pixels") else ""
    more += f", {row['compiled files']} compiled files" if row.get("compiled files") else ""
    print(f"{'DIFFER' if row['wrong'] else 'same  '} {row['name']}{more}" + "".join(f"\n       {w}" for w in row["wrong"][:6]), flush=True)


def main(argv):
    import run
    ap = argparse.ArgumentParser(prog="run.py shortcuts", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game", nargs="?", choices=("tbs", "tla"))
    ap.add_argument("--minutes", type=float, default=2)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--view", default="240x160")
    ap.add_argument("--only", default="")
    ap.add_argument("--rom", action="append", default=[])
    a = ap.parse_args(argv)
    if build.WINDOWS or build.MAC:
        print("Only on Linux: elsewhere the windows would open on your screen.")
        return 3
    held, found = build.lock(), run.roms(a.rom)             # noqa: F841
    found = {w: r for w, r in found.items() if a.game in (None, w)}
    if not found:
        print("No ROM of these games found. Name yours with --rom FILE.")
        return 3
    os.makedirs(WORK, exist_ok=True)
    game.setup(os.path.join(build.OUT, "work"))
    game.screen()
    game.LIMIT = max(game.LIMIT, int(a.minutes * 120))
    rows = []
    for which in found:
        game.use(which, build.game(which, found[which]), found[which])
        rows += one(which, a.view, a.seed, a.minutes, a.only)
        for check in (warp, strong):
            if a.only in check.__name__:
                try:
                    row = check(which, a.view)
                except RuntimeError as e:
                    row = dict(name=check.__name__, wrong=[str(e)], frames=0)
                say(row)
                rows.append(dict(row, game=which, view=a.view))
    report = os.path.join(WORK, f"shortcuts-{a.view}-{a.seed}-{a.minutes:g}.json")
    with open(report, "w") as f:
        json.dump(dict(run.about(found), minutes=a.minutes, rows=rows), f, indent=1)
    bad = [r for r in rows if r["wrong"]]
    print(f"{len(rows) - len(bad)} of {len(rows)} the same" + (f", {len(bad)} differ" if bad else "") + f". Report: {report}")
    return int(bool(bad))
