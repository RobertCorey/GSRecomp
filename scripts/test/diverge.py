"""Where two builds part: plays one check in the build after, then the same presses in both, side by side.

  run.py diverge CHECK [--rom FILE]                      the two builds of the last `run.py prove`
  run.py diverge CHECK --before PROGRAM --after PROGRAM      any two builds of that game

Prints the first frame at which the console's memory or the picture is not the same, the presses there, the first addresses
that differ with both values, and the function each build was in; writes both pictures. Exit code 0: never differs. 1: does."""
import argparse
import os

import build
import game
import run

STRIDE = 60                                                 # frames between two looks, on the first pass
REGIONS = dict(iwram=(0x03000000, 0x8000), ewram=(0x02000000, 0x40000), vram=(0x06000000, 0x18000), pal=(0x05000000, 0x400), oam=(0x07000000, 0x400))


class Parted(Exception):
    pass


def replay(steps, pair, paths, single_from):
    """Does the steps in both games. single_from: from that frame on look after every frame, before it every STRIDE."""
    frame = 0

    def same():
        a, b = (g.state() for g in pair)
        off = [k for k in a if a[k] != b[k]]
        if off:
            raise Parted(frame, off)
    for step in steps:
        if step[0] == "run":
            left = step[1]
            while left:
                n = 1 if frame >= single_from else min(left, STRIDE - frame % STRIDE, max(1, single_from - frame))
                for g in pair:
                    g.c(cmd="run_frames", n=n, keyinput=0x3FF & ~step[2])
                left, frame = left - n, frame + n
                if frame >= single_from or frame % STRIDE == 0:
                    same()
        elif step[0] == "poke":
            for g in pair:
                g.poke([(a, bytes.fromhex(d) if isinstance(d, str) else tuple(d)) for a, d in step[1]])
        else:                                               # a savestate made by this check, each build its own
            for i, g in enumerate(pair):
                path = paths.setdefault((step[1], i), os.path.join(g.dir, f"state-{len(paths)}.st"))
                if step[0] == "save":
                    g.store(path)
                else:
                    g.load(path if os.path.exists(path) else step[1])
    same()


def first_difference(which, note, exes, paths):
    """None, or (frame, regions, the two games at that frame)."""
    G, single, parted = {"tbs": game.Game, "tla": game.LostAge}[which], 1 << 60, None
    for _ in range(2):
        pair = [G(note["view"], save=note["save"], env=note["env"], args=note["args"], exe=exe) for exe in exes]
        try:
            made = dict(paths)
            replay(note["steps"], pair, made, single)
        except RuntimeError as e:                            # one of them crashed or froze
            for g in pair:
                g.close()
            raise SystemExit(f"{note['name']}: before the two parted, one build gave up: {e}\n"
                             f"  gone: {', '.join(n for n, g in zip(('before', 'after'), pair) if g.timed_out or 'stopped' in str(e)) or '?'}")
        except Parted as e:
            parted = (*e.args, pair)
            if single < 1 << 60 or e.args[0] == 0:
                return parted
            single = (e.args[0] - 1) // STRIDE * STRIDE
            for g in pair:
                g.close()
            continue
        paths.update(made)                                  # its savestates, for the check's next game
        for g in pair:
            g.close()
        if parted:                                          # once, and not again with the same presses
            print(f"They parted near frame {parted[0]} of {note['name']} ({', '.join(parted[1])}), but not when played again: one of the "
                  "builds does not do the same every time. That is a finding of its own.")
            raise SystemExit(1)
        return None
    return parted


def tell(note, frame, off, pair):
    done = 0
    keys = "nothing"
    for step in note["steps"]:
        if step[0] == "run":
            done += step[1]
            if done >= frame:
                keys = "+".join(k for k, v in game.KEYS.items() if step[2] & v) or "nothing"
                break
    print(f"They part at frame {frame} of {note['name']}, while {keys} was held. Different: {', '.join(off)}")
    for name, (base, size) in REGIONS.items():
        if name in off:
            a, b = (g.read(base, size) for g in pair)
            at = [i for i in range(0, size, 2) if a[i:i + 2] != b[i:i + 2]]
            print(f"  {name}: {len(at)} halfwords, first " + ", ".join(
                f"{base + i:08X} {a[i:i + 2][::-1].hex()}/{b[i:i + 2][::-1].hex()}" for i in at[:6]) + "    (before/after)")
    if off == ["cycles"]:
        print("  only the console's clock: the same work was counted with another length")
    if off == ["picture"]:
        print("  the console's memory is the same: look in the code that draws, not in the game's")
    for side, g in zip(("before", "after"), pair):
        r = g.c(cmd="registers")
        pc = int(r.get("r15", "0"), 16) if isinstance(r.get("r15"), str) else r.get("r15", 0)
        try:
            name = g.c(cmd="symbol", addr=pc).get("name", "")
        except RuntimeError:
            name = ""
        path = os.path.join(game.WORK, "out", f"{side}.png")
        game.png(path, *g.picture())
        print(f"  {side}: in {name or 'no named function'} at {pc:08X}, room {g.room()}, {g.mode()}, picture {path}")


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py diverge", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("check")
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--before")
    ap.add_argument("--after")
    a = ap.parse_args(argv)
    found = [(which, c) for which in run.NAMES for c in run.cases_of(which) if c[0] == a.check]
    if not found:
        print(f"No check is called {a.check}: run.py game --list")
        return 3
    which, (name, scene, view, _) = found[0]
    rom = run.roms(a.rom).get(which)
    folder, program = ("The Broken Seal", "GoldenSunRecomp") if which == "tbs" else ("The Lost Age", "TLARecomp")
    built = os.path.join(folder, "build", "tests", build.ON or "game", program + build.EXE)
    exes = [os.path.abspath(p) for p in (a.before or os.path.join(build.OUT, "prove", "before-source", built), a.after or os.path.join(build.ROOT, built))]
    missing = [p for p in exes if not os.path.exists(p)] + ([] if rom else ["the ROM"])
    if missing:
        print("Missing: " + ", ".join(missing) + ". `run.py prove` builds both programs.")
        return 3
    game.setup(os.path.join(build.OUT, "diverge"))
    game.screen()
    game.use(which, exes[1], rom)
    game.ours.started = started = []
    try:
        wrong = scene(view, lambda label, g: None)
    except RuntimeError as e:
        wrong = [e]
    print(f"{name}: " + ("passes" if not wrong else "says " + str(wrong[0])[:200]) + " in the build after; now both, side by side", flush=True)
    del game.ours.started
    notes, paths = [dict(g.given, name=f"the check's game {i + 1} of {len(started)}", steps=g.steps) for i, g in enumerate(started)], {}
    for g in started:
        g.close()
    for note in notes:
        parted = first_difference(which, note, exes, paths)
        if parted:
            tell(note, *parted)
            for g in parted[2]:
                g.close()
            return 1
    print("Never: the same memory and the same picture at every frame looked at.")
    return 0
