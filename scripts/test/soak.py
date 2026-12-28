"""Plays for hours in one go, where the other tests last minutes: crashes, freezes, lost saves, memory that grows, a game that gets
slower or stops doing the same with the same presses.

  run.py soak run [tbs] [tla] [--hours N] [--jobs N] [--seed N] [--frames N] [--one] [--safe] [--from DIR] [--load N]
  run.py soak again DIR [--last]          play a run again: all of it, or from the last savestate it kept
  run.py soak shrink DIR [--last]         make its presses as few as they can be while it still fails the same way
  run.py soak table DIR...                what each run's memory and speed did over time

A run plays stretches of random presses, as `fuzz` does, but goes on: to other rooms and fights, through its own saves, savestates and
restarts. Every so often it goes back to one savestate and plays the same presses, which must end in the same memory and picture as the
first time and take as long, however long the program has been running.
--one keeps one copy of the program running all the time; without it, it is also closed and started again.
--from names a folder of save files and savestates (NAME.sav, NAME.st; tla-NAME... for The Lost Age) to start from. All presses are kept, also those of clean runs."""
import argparse
import collections
import contextlib
import glob
import gzip
import json
import operator
import os
import random
import shutil
import threading
import time

import build
import fuzz
import game
import run
import usage
from bugs.savestate_keeps_files import files as on_disk
from scenes import different, facts

FOLDER = os.path.join(build.OUT, "soak")
FIGHTS = {"tbs": 379, "tla": 660}                           # enemy groups; numbers without foes are skipped by the game's own table


def give_way(most, file):
    """Waits, between two steps, while the computer is busier than `most` or a file `file` is there: others come first. The game itself
    is not stopped, so no clock of the test runs out meanwhile."""
    limit = most
    while most and os.getloadavg()[0] > limit or file and os.path.exists(file):
        limit = most - 2
        time.sleep(10)


class Tape:
    """The steps done, on disk at once: a run of hours must not keep them in memory, nor lose them."""
    def __init__(self, path):
        self.f, self.n = open(path, "w"), 0

    def append(self, step):
        self.f.write(json.dumps(step, separators=(",", ":")) + "\n")
        self.f.flush()
        self.n += 1


def sample(g):
    """What the program uses now: private memory in KiB, processor seconds, threads, open files, bytes written."""
    out = usage.of(g.p.pid)
    out["log"] = os.path.getsize(g.log_path)
    return out


def kept(g):
    """The facts a save must bring back. Heroes raised by `strong` are above what the game allows and are counted anew by it."""
    out = facts(g)
    out["party"] = [tuple(kv for kv in u if dict(u)["hpmax"] <= 1999 or kv[0] not in ("hpmax", "ppmax", "hp", "pp")) for u in out["party"]]
    return out


def same(a, b):
    """Two parties, by what both tell."""
    return len(a) == len(b) and all(dict(x)[k] == dict(y)[k] for x, y in zip(a, b) for k in dict(x).keys() & dict(y).keys())


def resume(g, row):
    """Continue, as Game.resume, but with the file so many rows further down."""
    g.run(700)
    for k in ("ST", "ST", "ST"):
        g.tap(k, 100, 6)
    for i in range(12):
        if g.until(lambda: g.hero() is not None and g.room() not in (0, 1), 120):
            g.run(200)
            return True
        for k in "D" * row if i == 1 else "":               # first the title's icons, where DOWN goes to the next one, then the list
            g.tap(k, 30, 6)
        g.tap("A", 60, 6)
    return False


class Long(fuzz.Run):
    def __init__(self, p, exe, folder):
        super().__init__(p, exe, folder)
        self.frames, self.notes, self.first, self.refused, self.saves = 0, [], None, 0, 0
        self.into = collections.Counter()                   # which of the nine files the saves went to

    def tape(self):
        self.done = Tape(self.folder + "/steps.jsonl")
        with open(self.folder + "/plan.json", "w") as f:
            json.dump(dict(self.p, steps=[]), f)
        self.table = open(self.folder + "/samples.jsonl", "w")

    def start(self, save=None, view=None):
        self.stop()
        env = dict(fuzz.ENV, **(fuzz.PLAYER if self.p["player"] else {}))
        if self.p.get("warm"):                              # the code compiled so far is there again, as on a player's computer
            env["GBARECOMP_HEAL_CACHE"] = self.folder + "/heal"
        self.g = fuzz.CLASSES[self.p["game"]](view or self.p["view"], save=save, exe=self.exe, env=env, options=self.p["options"] or None)
        self.g.timer.cancel()
        self.copies.append(self.g)
        self.seen = 0
        run_, g = self.g.run, self.g

        def counted(n, keys=""):
            self.frames += n
            r = run_(n, keys)
            g.steps.clear()                                 # the tape has them
            return r
        g.run = counted

    def begin(self):
        if self.p["start"][0] == "state":
            self.start()
            self.watched(self.g.run, 30)
            self.watched(self.g.load, self.p["start"][1])
            self.watched(self.g.run, 30)
        elif self.p["start"][0] == "sav":
            self.start(save=self.p["start"][1])
            self.watched(self.g.resume)
        else:
            super().begin()

    def look(self):
        """As fuzz.Run.look, but reads only what is new: this log is long."""
        with open(self.g.log_path, "rb") as f:
            if os.path.getsize(self.g.log_path) < self.seen:
                self.seen = 0
            f.seek(self.seen)
            new = f.read()
        self.seen += len(new)
        text = new.decode(errors="replace")
        hit = fuzz.re.search(r"runtime error: |ERROR: AddressSanitizer|FATAL|[Ee]rror:|refused \d+ frame", text)
        if hit:
            raise fuzz.Broke("report: " + fuzz.cause(text[max(0, hit.start() - 300):]))

    def do(self, step, note=True):
        give_way(self.p.get("load", 0), self.p.get("pause"))
        if step[0] in ("quest", "bench", "alive", "restart", "power", "copy", "nine"):
            if note:
                self.done.append(step)
            getattr(self, step[0])(*step[1:])
            self.look()
        else:
            super().do(step, note)

    # --- steps of its own

    def quest(self, how):
        """Saves in the game's own menu, plays on, and continues from the file after `how`: "power", the program closed and started
        again (as Soft Reset does too); "beside", another copy of the program while this one plays on; "none", not at all."""
        g, w = self.g, self.watched
        for _ in range(12):
            if w(g.mode) == "free":
                break
            w(g.tap, "B", 30)
        else:
            return
        w(g.run, 60)
        if w(g.mode) != "free":
            return
        want = self.save(0)
        if not want:
            return
        if how == "none":
            return
        for k in "DLUR":
            w(g.run, 20, k)
        sav = None
        if how == "beside":                                 # this copy plays on; what it saved is loaded by others
            sav = self.folder + "/beside.sav"
            self.flush()
            self.files(sav)
        self.continues(sav, want, how)

    def save(self, down):
        """Saves in the game's own menu, so many rows below the one it offers. What the save must bring back; None if refused."""
        g, w = self.g, self.watched
        before, want = self.written(), w(kept, g)
        w(g.tap, "ST", 70, 6)
        w(g.tap, "A", 70, 6)
        for _ in range(down):
            w(g.tap, "D", 40, 5)
        for k, n in ("A", 70), ("L", 40), ("A", 240):
            w(g.tap, k, n, 6)
        for k in "BBBBB":
            w(g.tap, k, 60)
        if self.written() == before:                                   # some rooms and moments refuse it, which is the game's own right
            self.refused += 1
            return None
        self.saves += 1
        self.fresh = {h[:10] for h in self.written() - before if h[7] < 16}     # number and sum of each new record; 16 is a free place
        return want

    def flush(self):
        """Loading a savestate first writes what is still on its way to the disk; without a window the program does so only then
        and as it ends."""
        path = self.folder + "/flush.st"
        self.watched(self.g.store, path)
        self.watched(self.g.load, path)

    def disk(self):
        return on_disk(type(self.g), self.g.save_path)

    def nine(self, down, slot, again):
        """An older savestate, then a save in any of the nine files: on the disk that file is new and whole and every other one as
        before, also after the program is closed. With Autosave, file 9 is the game's own."""
        g, w = self.g, self.watched
        self.flush()
        had = self.disk()
        if os.path.exists(f"{self.folder}/{slot}.st"):
            w(g.load, f"{self.folder}/{slot}.st")
        for _ in range(12):
            if w(g.mode) == "free":
                break
            w(g.tap, "B", 30)
        w(g.run, 60)
        if w(g.mode) != "free":
            return
        want = self.save(down)
        self.flush()
        has = self.disk()
        own = {9} if self.p["options"].get("Autosave") else set()
        new = {f for f in had.keys() | has.keys() if had.get(f) != has.get(f)}
        self.into.update(new)
        # Looked for itself, for the same presses after the same savestate make the same save again.
        lost = want and not all(any(h in b for b in self.files(self.folder + "/nine.sav")) for h in self.fresh)
        if "half" in has.values() or len(new - own) > 1 or lost or not want and new - own:
            raise fuzz.Broke(f"files on the disk: {'a save' if want else 'no save'} {down} rows down{', not there,' if lost else ''} changed {sorted(new)}: {had} became {has}")
        if want and again:
            self.continues(None, want, "power")

    def continues(self, sav, want, how):
        """Some file of the Continue list brings back what was saved: in a copy with the files `sav`, or here after a restart."""
        w = self.watched
        for row in range(10):                               # the list may have put the save in another file than the first
            if sav:
                g = self.other(self.g.view, sav)
            else:
                if row:                                     # from the same files each time: the list opens where one was last used
                    view = self.g.view
                    w(self.quit)
                    self.start(save=self.folder + "/first.sav", view=view)
                    w(self.g.run, 30)
                else:
                    self.restart()
                    self.files(self.folder + "/first.sav")
                g = self.g
            up = w(resume, g, row)
            have = w(kept, g) if up else None
            if sav:
                g.close()
            # Going into a room again may start its scene; what a save must bring back is the party and what it owns.
            wrong = [k for k in ("room", "coins", "party", "bags") if not (same if k == "party" else operator.eq)(have[k], want[k])] if up else ["no Continue"]
            if not wrong:
                return
            first = first if row else (wrong, have)
        wrong, have = first
        raise fuzz.Broke(f"lost save: {', '.join(wrong)} differ after {how}: "
                         + "; ".join(f"{k} {str(want[k])[:300]} became {str(have[k])[:300]}" for k in wrong if have))

    def other(self, view, save=None):
        g = fuzz.CLASSES[self.p["game"]](view, save=save, exe=self.exe, env=fuzz.ENV, options=self.p["options"] or None)
        self.copies.append(g)
        return g

    def written(self):
        """The headers of what the game has written to its save memory, which reaches the file only later: number, sum and count."""
        path = self.folder + "/written.st"
        self.watched(self.g.store, path)
        with open(path, "rb") as f:
            state = f.read()
        ram = state.find(self.watched(self.g.read, 0x02000000, 0x40000))
        return {state[m.start():m.start() + 16] for m in fuzz.re.finditer(b"CAMELOT", state) if not ram <= m.start() < ram + 0x40000}

    def files(self, to):
        """Copies the save files as they are on the disk now; what is in them."""
        found = []
        for end in ("", "4-9"):
            if os.path.exists(to + end):
                os.remove(to + end)
            if os.path.exists(self.g.save_path + end):
                shutil.copy(self.g.save_path + end, to + end)
                with open(to + end, "rb") as f:
                    found.append(f.read())
        return found

    def restart(self):
        g, sav = self.g, self.folder + "/on.sav"
        view = g.view
        self.flush()
        had = self.disk()
        self.watched(self.quit)
        if self.disk() != had:
            raise fuzz.Broke(f"files on the disk: closing the program changed {had} to {self.disk()}")
        self.start(save=sav if self.files(sav) else None, view=view)
        self.watched(self.g.run, 30)

    def power(self):
        self.restart()
        if os.path.exists(self.g.save_path) or os.path.exists(self.g.save_path + "4-9"):
            self.watched(self.g.resume)

    def copy(self, slot):
        self.restart()
        if os.path.exists(f"{self.folder}/{slot}.st"):
            self.watched(self.g.load, f"{self.folder}/{slot}.st")

    def bench(self):
        """The same savestate and the same presses as at the start of the run: the same memory and picture, in the same time."""
        g, w, home, here = self.g, self.watched, self.folder + "/bench.st", self.folder + "/here.st"
        if not self.first:
            w(g.store, home)
        w(g.store, here)
        view = g.view
        got = []
        for turn in range(4 if self.first else 2):          # the walking speed lives in the program: random presses may have changed it
            w(g.resize, "360x240")
            w(g.load, home)
            if turn and self.first:
                for k in ("ST", "D", "A", "R", "B", "B", "B", "B"):     # Quality of Life > Walking speed, one step on
                    w(g.tap, k, 40, 5)
                w(g.load, home)
            t = sample(g)["cpu"]
            for k in "DLUR":
                w(g.run, 60, k)
            w(g.tap, "SE", 60)
            w(g.tap, "B", 60)
            cost = sample(g)["cpu"] - t
            s = w(g.state)
            got.append((s, w(g.picture), cost))
            w(g.store, self.folder + "/bench-end.st" if not self.first else self.folder + "/now.st")
            if self.first and all(s[k] == self.first["state"][k] for k in s if k != "cycles"):
                break
        state, pic, cost = got[-1]
        if not self.first:
            self.first = dict(state=state, pic=pic, same=got[0][0] == state, cost=[])
        self.cost = round(cost, 2)
        old = self.first["state"]
        off = [k for k in state if state[k] != old[k]]
        rate = self.option("EncounterRate")                 # how many monsters come lives in the program too, and shows in the game's memory
        self.first.setdefault("rate", rate)
        if off and off != ["cycles"] and rate == self.first["rate"]:
            n = different(self.first["pic"][2], pic[2]) if "picture" in off else 0
            self.remark(bench=off, pixels=n, calibrated=self.first["same"])
            shutil.copy(self.folder + "/now.st", f"{self.folder}/bench-end-{min(len(self.notes), 4)}.st")   # to compare with bench-end.st
        w(g.resize, view)
        w(g.load, here)

    def option(self, name):
        with contextlib.suppress(FileNotFoundError), open(self.g.dir + "/game_options.ini") as f:
            return dict(l.strip().split("=", 1) for l in f if "=" in l).get(name, "0")
        return "0"

    def remark(self, **what):
        self.notes.append(dict(frame=self.frames, step=getattr(self.done, "n", len(self.done) if isinstance(self.done, list) else 0), **what))
        with open(self.folder + "/notes.jsonl", "a") as f:
            f.write(json.dumps(self.notes[-1]) + "\n")

    def alive(self):
        if self.stuck():
            self.remark(stuck=self.watched(self.g.room), mode=self.watched(self.g.mode))
            self.watched(self.g.keep, f"{self.folder}/stuck-{len(self.notes)}")
            self.watched(self.g.load, self.folder + "/bench.st")

    # --- the run

    def long(self, r, frames, end):
        which, slots, n = self.p["game"], set(), 0
        self.do(["bench"])
        self.note(n)
        while self.frames < frames and time.time() < end:
            n += 1
            self.watched(self.g.store, f"{self.folder}/part{n % 3}.st")
            with open(f"{self.folder}/part{n % 3}.json", "w") as f:
                json.dump(dict(step=self.done.n, frame=self.frames, view=self.g.view), f)
            place = r.random()
            if self.watched(self.g.mode) == "free":
                if place < 0.35:
                    self.do(["warp", r.randint(*fuzz.ROOMS[which]), r.choice((0, 1, 1, 1, 2, 3, 4))])
                elif place < 0.5:
                    self.do(["warp", game.BATTLE, r.randrange(1, FIGHTS[which])])
            if place > 0.92:
                self.do(["load", "bench"])
            if r.random() < 0.4:
                self.do(["strong"])
            stop = self.frames + r.randint(4000, 16000)
            while self.frames < stop:
                if r.random() < self.p["calm"]:
                    step = fuzz.event(r, slots, False)
                    if step[0] in ("copy", "power") and self.p["one"]:
                        continue
                    if step[0] == "save":
                        slots.add(step[1])
                elif r.random() < 0.02:
                    step = ["twice", fuzz.presses(r, self.watched(self.g.mode))[:12], False]
                else:
                    step = ["run", fuzz.presses(r, self.watched(self.g.mode))]
                if r.random() < 0.03:
                    self.do(["nine", r.randrange(9), r.choice(sorted(slots) or [0]), not self.p["one"] and r.random() < 0.5])
                self.do(step)
                self.tap()
            if r.random() < 0.5:
                self.do(["quest", r.choice(("none", "beside") if self.p["one"] else ("none", "beside", "power"))])
            self.do(["alive"])
            if n % 5 == 0:
                self.do(["bench"])
            self.note(n)

    def note(self, n):
        self.table.write(json.dumps(dict(n=n, frame=self.frames, t=round(time.time() - self.t0), bench=getattr(self, "cost", 0),
                                         saves=self.saves, refused=self.refused, notes=len(self.notes), **sample(self.g))) + "\n")
        self.table.flush()

    def play(self, r=None, frames=0, end=0):
        self.t0 = time.time()
        try:
            if r:
                self.tape()
            self.begin()
            for step in list(self.p["steps"]):
                self.do(step)
            if r:
                self.long(r, frames, end)
            self.look()
            self.stop()
        except fuzz.Broke as e:
            if self.g.p.poll() is None:
                try:
                    self.watched(self.g.keep, self.folder + "/end")
                except fuzz.Broke:
                    pass
            return str(e)
        finally:
            if self.g:
                self.missing = self.g.complaints()
                self.g.kill()
        return ""


def plan(which, seed, a, starts):
    p = fuzz.plan(which, seed, [])
    r = random.Random(f"soak {seed}")
    p["load"], p["pause"] = a.load, a.pause
    p["warm"] = r.random() < 0.5
    p["one"], p["calm"] = a.one, r.choice((0.01, 0.05, 0.3))
    if p["steps"]:                                          # from the new game's first place; a warp comes soon enough
        p["steps"] = p["steps"][:1]
    starts = [f for f in starts if os.path.basename(f).startswith("tla-") == (which == "tla")]
    if starts and r.random() < 0.7:
        at = r.choice(starts)
        p["start"], p["steps"] = ["state" if at.endswith(".st") else "sav", at], []
    if a.modes and r.random() < 0.5:
        p["steps"][:0] = [["modes", [[at, b.hex()] for at, b in fuzz.modes(which, random.Random(seed))]], ["gifts", seed]]
    return p


def programs(a, found):
    names = dict(tbs="GoldenSunRecomp", tla="TLARecomp")
    return {w: f"{a.bin}/{w}/{names[w]}" for w in found} if a.bin else fuzz.programs(found, a.safe)


def many(a, found):
    exes, starts = programs(a, found), sorted(glob.glob(os.path.abspath(a.start) + "/*.s[at]*")) if a.start else []
    end, lock, seeds, bad = time.time() + a.hours * 3600, threading.Lock(), iter(range(a.seed, 10 ** 9)), []

    def worker():
        while time.time() < end - 60:
            with lock:
                if sum(w.startswith("tool: ") for w in bad) > 20:      # nothing starts, or this file is wrong: do not go on for hours
                    return
                seed = next(seeds)
            which = sorted(found)[seed % len(found)]
            folder = f"{a.out}/{which}-{seed}{'-safe' if a.safe else ''}"
            shutil.rmtree(folder, ignore_errors=True)
            one = Long(plan(which, seed, a, starts), exes[which], folder)
            try:
                what = one.play(random.Random(seed * 7919 + 1), a.frames, end)
            except Exception as e:                          # a fault of this file, or a place it cannot handle
                what = f"tool: {type(e).__name__}: {e}"
            finish(one, what, folder)
            with lock:
                bad.extend([what] if what else [])
                print(f"{'BROKE' if what else 'ok   '} {which} seed {seed}: {one.frames} frames ({one.frames / 215000:.1f} hours of play) in "
                      f"{(time.time() - one.t0) / 60:.0f} min, {one.saves} saves ({one.refused} refused), {len(one.notes)} notes  {what[:900]}", flush=True)
    threads = [threading.Thread(target=worker) for _ in range(a.jobs)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return int(bool(bad))


def finish(one, what, folder):
    """A clean run leaves its presses and numbers, a failed one also its last savestates and log."""
    with open(folder + "/result.json", "w") as f:
        json.dump(dict(broke=what, frames=one.frames, steps=getattr(one.done, "n", 0), saves=one.saves, refused=one.refused, into=dict(sorted(one.into.items())),
                       notes=one.notes, complaints=getattr(one, "missing", [])), f, indent=1)
    if hasattr(one.done, "f"):
        one.done.f.close()
        with open(folder + "/steps.jsonl", "rb") as f, gzip.open(folder + "/steps.jsonl.gz", "wb") as z:
            shutil.copyfileobj(f, z)
        os.remove(folder + "/steps.jsonl")
    if what and one.g:
        with open(one.g.log_path, "rb") as f:
            f.seek(max(0, os.path.getsize(one.g.log_path) - 2_000_000))
            open(folder + "/log.txt", "wb").write(f.read())
    elif not one.notes:
        for f in glob.glob(folder + "/*.st") + glob.glob(folder + "/*.sav"):
            os.remove(f)
    one.clean()


def plan_of(folder, last):
    p = json.load(open(folder + "/plan.json"))
    path = folder + "/steps.jsonl"
    steps = [json.loads(l) for l in (gzip.open(path + ".gz", "rt") if os.path.exists(path + ".gz") else open(path))]
    p["steps"] = steps
    if last:
        parts = sorted(glob.glob(folder + "/part*.json"), key=lambda f: json.load(open(f))["step"])[-last:]
        if parts:
            at = json.load(open(parts[0]))
            p.update(start=["state", os.path.abspath(parts[0][:-4] + "st")], view=at["view"], steps=steps[at["step"]:])
    p["slots"], p["load"], p["pause"] = folder, 0, ""
    return p


def again(p, exe, label):
    folder = f"{game.WORK}/soak-{label}"
    shutil.rmtree(folder, ignore_errors=True)
    one = Long(p, exe, folder)
    for f in glob.glob(p["slots"] + "/*.st"):               # savestates made before the part that is played
        shutil.copy(f, folder)
    what = one.play()
    return what or (f"notes: {[{k: v for k, v in n.items() if k != 'frame'} for n in one.notes]}" if one.notes else ""), one


def table(folders):
    for folder in folders:
        rows = [json.loads(l) for l in open(folder + "/samples.jsonl")]
        print(folder)
        for i in sorted({round(k * (len(rows) - 1) / 12) for k in range(13)}):
            r = rows[i]
            print(f"  {r['frame']:>9} frames  anon {r['RssAnon'] // 1024:>5} MiB  data {r['VmData'] // 1024:>5}  threads {r['Threads']:>3}"
                  f"  files {r['files']:>3}  maps {r['maps']:>5}  log {r['log'] // 1024:>6} KiB  bench {r['bench']:.2f} s")


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py soak", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("run", "again", "shrink", "table"))
    ap.add_argument("more", nargs="*")
    ap.add_argument("--hours", type=float, default=1)
    ap.add_argument("--frames", type=int, default=1_000_000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--from", dest="start", default="")
    ap.add_argument("--load", type=float, default=0, help="pause while the computer's load is above this")
    ap.add_argument("--pause", default="", help="pause while this file is there")
    ap.add_argument("--one", action="store_true")
    ap.add_argument("--safe", action="store_true")
    ap.add_argument("--modes", action="store_true")
    ap.add_argument("--last", type=int, nargs="?", const=1, default=0)
    ap.add_argument("--bin", help="a folder with tbs/ and tla/, each with a built program: used instead of building")
    ap.add_argument("--out", default=FOLDER)
    ap.add_argument("--work", default=os.path.join(build.OUT, "soak-work"))
    a = ap.parse_args(argv)
    if a.what == "table":
        table(a.more)
        return 0
    fuzz.SLOW, game.LIMIT = 240, 10 ** 5                    # the checked build is slow; fuzz.Run.watched ends what hangs
    found = run.roms(a.rom)
    if a.what == "run":
        found = {w: r for w, r in found.items() if not a.more or w in a.more}
    else:
        p = plan_of(a.more[0], a.last)
        found = {p["game"]: found[p["game"]]}
        a.safe = a.safe or a.more[0].rstrip("/").endswith("-safe")
    if not found:
        print("No ROM of these games: name yours with --rom FILE.")
        return 3
    game.setup(a.work)
    os.environ.setdefault("XDG_RUNTIME_DIR", a.work)        # or the graphics library's first line is an "error:"
    if not glob.glob("/dev/dri/render*"):                   # with a graphics card the game draws on it without any screen
        game.screen()
    for w, rom in found.items():
        game.use(w, "", rom)
    if a.what == "run":
        return many(a, found)
    exe = programs(a, found)[p["game"]]
    if a.what == "shrink":
        fuzz.again = lambda q, x, label="again": again(q, x, label)
        path = a.more[0] + "/short.json"
        json.dump(p, open(path, "w"))
        return fuzz.shrink(path, exe, a.jobs)
    what, one = again(p, exe, "again")
    print(what or "nothing broke")
    print("log: " + one.g.log_path)
    return int(bool(what))
