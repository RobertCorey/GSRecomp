"""Plays at random until something breaks: presses, savestates saved and loaded, other view sizes, the power cut, all at random
moments and from many places of the story. Everything a run did is written down, so it can be played again and cut short.

  run.py fuzz run [tbs] [tla] [--minutes N] [--jobs N] [--seed N] [--checkpoints DIR] [--safe] [--modes]     play, collect failures
  run.py fuzz again FILE [--safe]         play a failure's file again and say what it does now
  run.py fuzz shrink FILE [--safe]        make its file as short as it can be while it still fails the same way
  run.py fuzz list                        what was found so far

--modes gives every run a new game's random choices: random Psynergy, treasure, Djinn, equipment, Challenge Mode;
also experience and random items, so that what these change is used.
--safe uses a build that checks every memory access and calculation of our own code (AddressSanitizer and UBSan), which finds
damage that does not stop the game. Rooms entered by number are marked `crafted`: reach a failure from there by playing, or show
that its cause does not depend on it, before you call it a bug."""
import argparse
import glob
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

import build
import game
import run
import usage
from full import checkpoints

FOLDER = os.path.join(build.OUT, "fuzz")
CLASSES = {"tbs": game.Game, "tla": game.LostAge}
ROOMS = {"tbs": (3, 200), "tla": (3, 324)}
VIEWS = ("240x160", "360x240", "480x320")
# Options a player can choose, with the values they take.
OPTIONS = dict(Autosave=(0, 1), BattleRetarget=(0, 1), CustomBattle=(0, 1), AutoFieldPsynergy=(0, 1), SelectOnlyMenu=(0, 1),
               WalkingCharacter=(0, 1, 2, 3), DjinnTracker=(0, 1), DjinnTrackerShowAll=(0, 1), EnemyHpBar=(0, 1), TreasureTracker=(0, 1),
               TreasureTrackerContents=(0, 1), Seamless=(0, 1), EncounterRate=(0, 1, 2, 3), BattleSpeed=(0, 1, 2, 3), FieldPsynergy=(0, 1, 2, 3),
               ExpMultiplier=(100, 200, 1000), CoinMultiplier=(100, 200), DropMultiplier=(100, 200), FallenHeroOpacity=(100, 40),
               PsynergyShortcutL2=(0, 1), PsynergyShortcutR2=(0, 1))
# For the checked build: leaks are not looked for, and on a Mac SDL2 finds SDL3 by its name only.
ENV = dict(ASAN_OPTIONS="detect_leaks=0:strict_string_checks=1", UBSAN_OPTIONS="print_stacktrace=1",
           DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/lib:/usr/local/lib:/usr/lib")
# What the launcher also sets for players and the other tests leave off: code in RAM compiled while playing, the last two seconds
# kept for a report, the filters. The first makes runs a little different from each other.
PLAYER = dict(GBARECOMP_SELFHEAL_RAM="1", GSR_FRAME_REWIND="1", GSR_SCREEN_FILTERS="1")
STUCK = "the picture stands still whatever is pressed"
ENOUGH = 100                                                # runs of a game without a failure, for the scoreboard
SLOW = 60                                                   # processor seconds one step may take before it counts as a hang; ten times that on the clock


# --- one run ---------------------------------------------------------------

def plan(which, seed, points):
    """What a run starts from. The steps are chosen while it plays."""
    r = random.Random(seed)
    out = dict(game=which, seed=seed, view=r.choice(VIEWS), options={}, steps=[], player=seed % 2 == 0)
    if r.random() < 0.6:
        out["options"] = {k: r.choice(v) for k, v in OPTIONS.items() if r.random() < 0.4}
    extra = random.Random(seed + 1_000_003)                  # of its own, so that the seeds from before still play the same steps
    if extra.random() < 0.3:
        out["options"]["WalkThroughWalls"] = 1
    if extra.random() < 0.3:                                # another song in every place, by a fixed shuffle, and in fights
        song = -extra.randrange(1, 1000)
        out["options"].update({f"AreaMusic_{i}_0": song for i in range(400)}, MusicShuffle=-song, AreaMusic=1)
        out["options"].update({f"BattleMusic_{i}": extra.randrange(1, 120) for i in range(1, 120)})
    out["second"] = extra.random() < 0.3                    # a handheld's second screen is there, and tapped
    kind = r.random()
    if points and kind < 0.7:
        out["start"] = ["checkpoint", r.choice(points)]
    elif which == "tbs" and kind < 0.75:
        out["start"] = ["opening"]
    else:
        out["start"] = ["new"]
        if which == "tla" or r.random() < 0.7:
            # The menu's flag stays set until a menu was open once.
            out["steps"].append(["run", [["SE", 4], ["", 60], ["B", 4], ["", 60]]])
            out["steps"].append(["warp", r.randint(*ROOMS[which]), r.choice((0, 1, 1, 1, 2, 3, 4))])
    return out


def modes(which, r):
    """What a new game's questions leave in the save data, chosen at random: random Psynergy, treasure, shops, coins, Djinn and
    scaled enemies (random_psynergy_format.h), shuffled weapons and armor (random_weapons_format.h), now and then a Challenge Mode
    party (challenge_format.h)."""
    def sealed(b):
        check = 0x5A
        for x in b:
            check ^= x
        return bytes(b + [check])
    seed = r.randrange(1, 1 << 25)
    low = [seed & 255, seed >> 8 & 255, seed >> 16 & 255]
    out = [(0x02000030, sealed(low + [seed >> 24 | r.randrange(4) << 1, ord("R"), 7 | r.randrange(16) << 4, r.randrange(256)]))]
    if r.random() < 0.6:
        out.append((0x02000038, sealed(low + [seed >> 24, ord("W"), 1, r.randrange(1, 8)])))
    if r.random() < 0.25:
        picks = r.sample(range(4 if which == "tbs" else 8), r.randint(1, 4))
        picks += [15] * (4 - len(picks))
        out.append((0x02000028, sealed([0xC0 | sum(x < 15 for x in picks), picks[0] << 4 | picks[1], picks[2] << 4 | picks[3]])))
    return out


def gifts(g, r):
    """For runs with modes: experience for many levels in the next won battle, and random items where a hero carries none. New
    levels and equipment are what makes the modes draw."""
    out = []
    for i in g.members():
        at = g.UNITS + 332 * i
        out.append((at + 0x124, r.choice((400, 5000, 80000, 900000)).to_bytes(4, "little")))
        bag = [int.from_bytes(g.read(at + 0xD8 + 2 * n, 2), "little") for n in range(15)]
        free = [n for n, v in enumerate(bag) if not v]
        for n in free[:r.randint(0, len(free))]:
            out.append((at + 0xD8 + 2 * n, r.randrange(1, 268 if g.__class__ is game.Game else 460).to_bytes(2, "little")))
    return out


def presses(r, mode):
    """A stretch of play in one manner: [[keys, frames], ...]."""
    way, out = r.choice("UDLR"), []
    kind = r.choice({"battle": ("mash", "mash", "menu", "menu", "wild"), "menu": ("menu", "menu", "wild", "back"),
                     "busy": ("mash", "mash", "wild", "wait")}.get(mode, ("walk",) * 5 + ("talk", "menu", "wild", "wait", "open")))
    for _ in range(r.randint(3, 14)):
        if kind == "walk":
            way = r.choice("UDLR") if r.random() < 0.7 else way
            out.append([way + ("+B" if r.random() < 0.4 else ""), r.randint(8, 90)])
            if r.random() < 0.2:
                out += [["A", 3], ["", r.randint(4, 30)]]
        elif kind in ("mash", "talk"):
            out += [["A" if r.random() < 0.85 else "B", r.randint(2, 5)], ["", r.randint(3, 40)]]
            if kind == "talk" and r.random() < 0.3:
                out.append([r.choice("UDLR"), r.randint(4, 16)])
        elif kind == "menu":
            out += [[r.choice(("U", "D", "L", "R", "A", "A", "A", "B", "RB", "LB", "SE", "ST")), r.randint(2, 6)], ["", r.randint(3, 40)]]
        elif kind == "open":
            out += [[r.choice(("SE", "ST", "LB", "RB")), 4], ["", r.randint(10, 60)], [r.choice(("U", "D", "L", "R", "A")), 4], ["", r.randint(5, 40)]]
        elif kind == "back":
            out += [["B", 4], ["", r.randint(8, 30)]]
        elif kind == "wild":
            out.append(["+".join(k for k in game.KEYS if r.random() < 0.15), r.randint(1, 8)])
        else:
            out.append(["", r.randint(10, 200)])
    return out


def event(r, slots, crafted):
    """Something a player does to the program rather than to the game."""
    kind = r.random()
    if kind < 0.35 or not slots:
        return ["save", r.randrange(4)]
    if kind < 0.6:
        return ["load", r.choice(sorted(slots))]
    if kind < 0.85:                                         # a window's edge gives sizes in between as well
        return ["view", r.choice(VIEWS) if r.random() < 0.6 else f"{r.randrange(240, 481, 2)}x{r.randrange(160, 321, 2)}"]
    if kind < 0.93:
        return ["copy", r.choice(sorted(slots))]            # the program closed and started again, the state loaded there
    if kind < 0.97 or not crafted:
        return ["power"]                                    # closed and started again, Continue from the title
    return ["warp", 0, 1]


class Broke(Exception):
    pass


class Run:
    """Plays a plan and tells what broke."""
    def __init__(self, p, exe, folder):
        self.p, self.exe, self.folder, self.g, self.done, self.copies = p, exe, folder, None, [], []
        self.seen, self.logs, self.taps = 0, [], random.Random(p["seed"] + 2_000_003)
        os.makedirs(folder, exist_ok=True)

    def start(self, save=None, view=None):
        self.stop()
        self.g = CLASSES[self.p["game"]](view or self.p["view"], save=save, exe=self.exe, env=dict(ENV, **PLAYER) if self.p.get("player") else ENV, options=self.p["options"] or None)
        self.g.timer.cancel()
        self.copies.append(self.g)

    def stop(self):
        if self.g:
            log = self.g.log()
            if self.g.p.poll() is None:
                self.watched(self.quit)
                log = self.g.log()
                if self.g.p.returncode:
                    raise Broke(self.crash(f"exit {self.g.p.returncode} on closing"))
            self.logs.append(log)

    def quit(self):
        self.g.s.sendall(b'{"cmd":"quit"}\n')
        self.g.p.wait(SLOW * 10)

    def watched(self, what, *args):
        """Runs one step; a hang is looked into and ended."""
        g, hung = self.g, []

        def busy():
            """Processor seconds used so far, where the system tells: a computer that has other work is no hang."""
            try:
                return usage.of(g.p.pid)["cpu"]
            except (OSError, ValueError, AttributeError):
                return None

        def late():
            before, start = busy(), time.time()
            while not done.wait(1):
                now = busy()
                if time.time() - start > SLOW * (10 if now is not None else 1) or None not in (now, before) and now - before > SLOW:
                    break
            else:
                return
            hung.append(1)
            g.p.send_signal(signal.SIGABRT)                 # the game's own crash report then says where it was
            time.sleep(5)
            g.kill()
        done = threading.Event()
        t = threading.Thread(target=late, daemon=True)
        t.start()
        try:
            return what(*args)
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
            if hung:
                raise Broke("hang: " + cause(g.log()))
            if g.p.poll() is None and isinstance(e, RuntimeError) and "not up" in str(e):
                raise
            try:
                g.p.wait(20)
            except subprocess.TimeoutExpired:
                raise Broke(f"no answer: {e}")
            raise Broke(self.crash(f"exit {g.p.returncode}"))
        finally:
            done.set()

    def crash(self, what):
        said = cause(self.g.log())
        for report in glob.glob(self.g.dir + "/**/crash_report.txt", recursive=True):
            with open(report, errors="replace") as f:
                said += "\n    " + "\n    ".join(l for l in f.read().splitlines()[:40] if l.strip())
        return f"crash: {what}: " + said

    def begin(self):
        kind, *more = self.p["start"]
        if kind == "checkpoint":
            row = next(c for c in checkpoints.checkpoints() if c[0] == more[0])
            self.start(save=checkpoints.save_from(checkpoints.memory(row[2]), self.folder + "/start.sav"))
            self.watched(self.g.resume)
        else:
            self.start()
            self.watched(self.g.new_game, kind == "new")
        if self.p.get("second"):                            # connected from the start, so a replay has it too
            self.watched(lambda: self.g.c(cmd="second_screen", kind="", arg=0))

    def do(self, step, note=True):
        if note:
            self.done.append(step)
        what, g = step[0], self.g
        if what == "run":
            for keys, n in step[1]:
                self.watched(g.run, n, keys)
        elif what == "save":
            self.watched(g.store, f"{self.folder}/{step[1]}.st")
        elif what == "load":
            if os.path.exists(f"{self.folder}/{step[1]}.st"):
                self.watched(g.load, f"{self.folder}/{step[1]}.st")
        elif what == "view":
            self.watched(g.resize, step[1])
        elif what in ("copy", "power"):
            sav = self.folder + "/on.sav"
            if os.path.exists(g.save_path):
                view = g.view
                self.watched(self.quit)
                shutil.copy(g.save_path, sav)
                self.start(save=sav, view=view)
                g = self.g
                if what == "power":
                    self.watched(g.resume)
                else:
                    self.watched(g.run, 30)
                    if os.path.exists(f"{self.folder}/{step[1]}.st"):
                        self.watched(g.load, f"{self.folder}/{step[1]}.st")
        elif what == "warp":
            if g.u32(g.FIELD) >> 24 == 2 and self.watched(g.mode) == "free":
                self.watched(g.warp, *step[1:])
                self.watched(g.run, 200)
        elif what == "twice":
            self.twice(step[1], step[2])
        elif what == "tap":
            self.watched(lambda: g.c(cmd="second_screen", kind=step[1], arg=step[2]))
            self.watched(g.run, 8)
        elif what == "strong":
            self.watched(g.strengthen)
        elif what == "modes":
            self.watched(g.poke, [(at, bytes.fromhex(b)) for at, b in step[1]])
        elif what == "gifts":
            self.watched(g.poke, gifts(g, random.Random(step[1])))
            self.watched(g.strengthen)
        self.look()

    def tap(self):
        """Now and then a tap on the second screen, in any moment: something it offers, or something it does not."""
        if not self.p.get("second") or self.taps.random() > 0.15:
            return
        r, g = self.taps, self.g
        said = self.watched(lambda: g.c(cmd="second_screen", kind="", arg=0))["screen"]["game"]
        if not said or not said["party"]:
            return
        who, target = r.choice(said["party"]), r.choice(said["party"])["id"]
        kind, arg = "use", r.randrange(1 << 21)
        if r.random() < 0.5 and said["psy"]:
            spell = r.choice(said["psy"])
            kind, arg = ("heal", spell["id"] | target << 16) if spell["heal"] else ("cast", spell["id"])
        elif r.random() < 0.9 and who["items"]:
            item = r.choice(who["items"])
            arg = item["s"] | who["id"] << 4 | target << 8 | item["id"] << 12
        self.do(["tap", kind, arg])

    def twice(self, keys, copy):
        """From one savestate the same presses must lead to the same place, also in a copy of the program that has seen nothing
        else. Both times after a load, for the map is painted afresh then, which can cost a frame. An option that changes how many
        monsters come counts in the program, not in the savestate: a battle in one of the two says nothing then. The battle speed
        is kept there too, and L goes to the next of its three: after a battle the fourth time has the speed of the first."""
        path, ends, seen = self.folder + "/twice.st", [], len(self.g.log())
        self.watched(self.g.store, path)
        for i in range(4):
            if i == 2 and (ends[0] == ends[1] or "[battle-speed]" not in fought):
                break
            if i == 1 and copy and os.path.exists(self.g.save_path):
                self.do(["copy", "twice"], False)
            else:
                self.watched(self.g.load, path)
            for k, n in keys:
                self.watched(self.g.run, n, k)
            self.watched(self.g.run, 60)
            ends.append((self.watched(self.g.room), self.watched(self.g.mode)))
            if i == 0:
                fought = self.g.log()[seen:]
            elif i == 1 and copy and "[battle-speed]" in fought:        # a new copy starts at its own speed
                return
        ends[1] = ends[-1]
        if ends[0] != ends[1] and not (self.p["options"].get("EncounterRate") and "battle" in (ends[0][1], ends[1][1])):
            raise Broke(f"goes on differently after loading a savestate{' in a new copy' if copy else ''}: {ends[0]}, then {ends[1]}")

    def look(self):
        """What the program itself says went wrong since last time."""
        text = self.g.log()
        new, self.seen = text if len(text) < self.seen else text[self.seen:], len(text)
        hit = re.search(r"runtime error: |ERROR: AddressSanitizer|FATAL|[Ee]rror:|refused \d+ frame", new)
        if hit:
            raise Broke("report: " + cause(new[hit.start() - 300 if hit.start() > 300 else 0:]))

    def stuck(self):
        """True if nothing on the screen moves in half a minute of every button."""
        r, pictures = random.Random(5), set()
        for _ in range(250):
            self.watched(self.g.run, r.randint(2, 6), r.choice(("U", "D", "L", "R", "A", "A", "B", "ST", "SE")))
            self.watched(self.g.run, r.randint(4, 16))
            pictures.add(hashlib.sha1(self.g.picture()[2]).digest())
            if len(pictures) > 3:
                return False
        return True

    def play(self, r=None, frames=20000):
        """With r a new run of about so many frames; without it the plan's steps. Returns what broke, or ""."""
        try:
            self.begin()
            for step in list(self.p["steps"]):
                self.do(step)
            if r:
                self.random(r, frames)
            if self.stuck():
                raise Broke(STUCK)
            self.look()
            self.stop()
        except Broke as e:
            if self.g.p.poll() is None:
                self.watched(self.g.keep, self.folder + "/end")
            return str(e)
        finally:
            if self.g:
                self.g.kill()
        return ""

    def random(self, r, frames):
        crafted, slots = any(s[0] == "warp" for s in self.p["steps"]), set()
        calm = r.random() < 0.3                             # some runs only play, some hardly do
        while frames > 0:
            if r.random() < (0.03 if calm else 0.3):
                step = event(r, slots, crafted)
                if step[0] == "warp":
                    step = ["warp", r.randint(*ROOMS[self.p["game"]]), r.choice((0, 1, 1, 1, 2, 3, 4))]
                if step[0] == "save":
                    slots.add(step[1])
            elif r.random() < 0.01:
                step = ["strong"]
            elif r.random() < (0.02 if calm else 0.08):
                step = ["twice", presses(r, self.watched(self.g.mode))[:12], r.random() < 0.3]
                frames -= 2 * sum(n for _, n in step[1])
            else:
                step = ["run", presses(r, self.watched(self.g.mode))]
                frames -= sum(n for _, n in step[1])
            self.do(step)
            self.tap()

    def clean(self):
        for g in self.copies:
            shutil.rmtree(g.dir, ignore_errors=True)


def cause(text):
    """The telling lines of a log: the kind of fault and the first functions of our own on the stack."""
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if re.search(r"runtime error: |ERROR: AddressSanitizer|FATAL|Error:|abort|CRASH|crash", l):
            stack = [m[1] for m in (re.search(r"#\d+ 0x[0-9a-f]+ in (.+)", x) for x in lines[i:i + 60]) if m]
            stack = [re.sub(r"/\S*/", "", s) for s in stack if "/src/" in s or "shared_game" in s][:4]
            return re.sub(r"/\S*/", "", l.strip())[:300] + "".join("\n    " + s for s in stack)
    return " | ".join(lines[-4:])[:600]


def signature(what):
    """One bug, one signature: without the numbers that differ from run to run."""
    kind = re.sub(r"0x[0-9a-fA-F]+|\d{3,}", "N", re.sub(r"==\d+==", "", what))
    return hashlib.sha1(kind.encode()).hexdigest()[:8]


# --- many runs -------------------------------------------------------------

def programs(found, safe):
    if safe:
        return {w: build.safe(w, found[w]) for w in found}
    return {w: build.game(w, found[w]) for w in found}


def many(a, found):
    exes, points = programs(found, a.safe), [c[0] for c in checkpoints.checkpoints()]
    end, lock, count = time.time() + a.minutes * 60, threading.Lock(), dict(runs=0, failures=0)
    rows = {w: dict(name=f"{w} random play" + (", memory checked" if a.safe else ""), runs=0, wrong=[]) for w in found}
    seeds = iter(range(a.seed, 10 ** 9))

    def worker(i):
        while time.time() < end:
            with lock:
                seed = next(seeds)
                which = sorted(found)[seed % len(found)]
            r = random.Random(seed * 7919 + 1)
            folder = f"{game.WORK}/fuzz-{seed}"
            p = plan(which, seed, points if which == "tbs" else [])
            if a.modes:
                p["steps"][:0] = [["modes", [[at, b.hex()] for at, b in modes(which, random.Random(seed))]], ["gifts", seed]]
            one = Run(p, exes[which], folder)
            try:
                what = one.play(r, a.frames)
            except Exception as e:                          # a fault of this file, or a place it cannot handle
                what = f"tool: {type(e).__name__}: {e}"
            with lock:
                count["runs"] += 1
                rows[which]["runs"] += 1
                if what:
                    count["failures"] += 1
                    keep(one, what, a.safe)
                    rows[which]["wrong"].append(f"seed {seed}: {what}")
                elif count["runs"] % 25 == 0:
                    print(f"{count['runs']} runs, {count['failures']} failures, seed {seed}", flush=True)
            shutil.rmtree(folder, ignore_errors=True)
            one.clean()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(a.jobs)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    print(f"{count['runs']} runs, {count['failures']} failures. run.py fuzz list")
    os.makedirs(FOLDER, exist_ok=True)
    with open(f"{FOLDER}/fuzz.json", "w") as f:             # a short run without a failure shows nothing
        json.dump(dict(run.about(found), what="fuzz", other_program=bool(a.exe), rows=[run.shareable(dict(
            name=r["name"], runs=r["runs"], ok=not r["wrong"], skipped=not r["wrong"] and r["runs"] < ENOUGH, detail="; ".join(r["wrong"][:3]))) for r in rows.values()]), f, indent=1)
    return int(bool(count["failures"]))


def keep(one, what, safe):
    sig = signature(what)
    folder = f"{FOLDER}/{sig}"
    os.makedirs(folder, exist_ok=True)
    n = len(glob.glob(folder + "/*.json"))
    with open(folder + "/count", "a") as f:
        f.write(f"{one.p['seed']}\n")
    if n == 0:
        print(f"NEW {sig} seed {one.p['seed']} {one.p['game']}: {what}", flush=True)
    if n < 4:
        with open(f"{folder}/{one.p['seed']}.json", "w") as f:
            json.dump(dict(one.p, steps=one.done, broke=what, safe=safe), f)
        if one.g:
            shutil.copy(one.g.log_path, f"{folder}/{one.p['seed']}.log")


def again(p, exe, label="again"):
    folder = f"{game.WORK}/fuzz-{label}"
    shutil.rmtree(folder, ignore_errors=True)
    one = Run(p, exe, folder)
    what = one.play()
    return what, one


def shrink(path, exe, jobs):
    from concurrent.futures import ThreadPoolExecutor
    p = json.load(open(path))
    what, _ = again(p, exe)
    if not what:
        print("does not fail when played again: a finding in itself")
        return 1
    want, n = signature(what), 0
    print(f"{len(p['steps'])} steps: {what}", flush=True)

    def fails(steps, i):
        got, one = again(dict(p, steps=steps), exe, f"shrink-{i}")
        one.clean()
        return bool(got) and signature(got) == want
    steps = flat(p["steps"])
    size = max(1, len(steps) // 2)
    with ThreadPoolExecutor(jobs) as pool:
        while True:
            cuts = [steps[:i] + steps[i + size:] for i in range(0, len(steps), size)]
            hit = None
            for k in range(0, len(cuts), jobs):
                for cut, bad in zip(cuts[k:k + jobs], pool.map(fails, cuts[k:k + jobs], range(jobs))):
                    if bad and hit is None:
                        hit = cut
                if hit is not None:
                    break
            if hit is not None:
                steps = hit
                size = min(size, max(1, len(steps) // 2))
            elif size == 1:
                break
            else:
                size //= 2
            n += 1
            print(f"  {len(steps)} steps left, cutting {size}", flush=True)
            json.dump(dict(p, steps=steps, broke=what), open(path.replace(".json", ".short.json"), "w"))
    print(json.dumps(dict(p, steps=steps)))
    return 0


def flat(steps):
    return [t for s in steps for t in ([["run", [k]] for k in s[1]] if s[0] == "run" else [s])]


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py fuzz", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("run", "again", "shrink", "list"))
    ap.add_argument("more", nargs="*")
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--frames", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 4))
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--checkpoints", default="")
    ap.add_argument("--safe", action="store_true")
    ap.add_argument("--modes", action="store_true")
    ap.add_argument("--exe", help="for again and shrink: this program")
    ap.add_argument("--work", default=os.path.join(build.OUT, "fuzz-work"))
    a = ap.parse_args(argv)
    checkpoints.CHECKPOINTS = a.checkpoints
    if a.what == "list":
        for folder in sorted(glob.glob(FOLDER + "/*/"), key=lambda d: -len(open(d + "count").readlines())):
            first = next(iter(sorted(glob.glob(folder + "*.json"))), None)
            if first:
                p = json.load(open(first))
                print(f"{len(open(folder + 'count').readlines())}x {p['game']} {first}\n    {p['broke']}")
        return 0
    found = run.roms(a.rom)
    if a.what == "run":
        found = {w: r for w, r in found.items() if not a.more or w in a.more}
    else:
        p = json.load(open(a.more[0]))
        found = {p["game"]: found[p["game"]]}
        a.safe = a.safe or p.get("safe", False)
    if not found:
        print("No ROM of these games: name yours with --rom FILE.")
        return 3
    game.setup(a.work)
    for w, rom in found.items():
        game.use(w, "", rom)
    if a.what == "run":
        return many(a, found)
    exe = a.exe or programs(found, a.safe)[p["game"]]
    if a.what == "shrink":
        return shrink(a.more[0], exe, a.jobs)
    what, one = again(p, exe)
    print(what or "nothing broke")
    print(f"log: {one.g.log_path}" + (f"\nend: {one.folder}/end" if os.path.isdir(one.folder + "/end") else ""))
    return int(bool(what))
