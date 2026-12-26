"""Looks for bugs nobody has reported: visits every room of a game in several set-ups that must agree, and lists where they do not.

  run.py hunt rooms tbs|tla [--rooms 5,20-30] [--entrance N] [--jobs N]      play every room in all four set-ups, then compare
  run.py hunt compare tbs|tla                 compare again what was played last
  run.py hunt sheet tbs|tla ROOM [MOMENT]     one picture with the four set-ups side by side

The set-ups, all given the same presses:
  console   240x160, the console's own way of drawing (the measure)
  card      240x160, drawn by the graphics card as for a player: memory and picture must be the console's
  tall      360x240 and
  wide      480x320: the memory must be the console's, but for the camera; the console's picture must be somewhere in theirs

What it lists are leads, not bugs: the rooms are entered by number, with the story of a new game. Reach a lead by playing, or
show that its cause does not depend on how the room was entered, before you call it a bug. Then make it a check in bugs/."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor

import build
import game
import run

FOLDER = os.path.join(build.OUT, "hunt")
SETUPS = {"console": ("240x160", dict(GSR_GPU_FIELD="0", GSR_GPU_FIELD_ONLY="0", GSR_GPU_FIELD_WIDE="0")),
          "card": ("240x160", {}), "tall": ("360x240", {}), "wide": ("480x320", {})}
ROOMS = {"tbs": "3-201", "tla": "3-324"}
# The console's stacks in its fast memory: the interrupts' and, below 0x7F00 down to the stack pointer, the game's own part that is
# free. What was left there means nothing to the game. It depends on where an interrupt fell, and that differs between two runs of
# the same set-up when the computer is busy.
INTERRUPTS, STACK = range(0x7F00, 0x7FA0), 0x7800
CLASSES = {"tbs": game.Game, "tla": game.LostAge}
# After entering: (label, presses). The menu is SELECT.
MOMENTS = (("in", ""), ("moved", "D*24 R*24 U*24 L*12 .*30"), ("menu", "SE*4 .*60"), ("back", "B*4 .*60"))


def numbers(text):
    out = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


def visit(which, setup, rooms, entrance, work, exe, rom):
    """One process: plays these rooms in one set-up and leaves a file for each."""
    import numpy as np
    game.WORK = work
    game.use(which, exe, rom)
    view, env = SETUPS[setup]
    g, base, notes = None, None, {}
    for room in rooms:
        out, facts = {}, {}
        try:
            if g is None:
                g = CLASSES[which](view, env=env)
                g.new_game(skip_opening=True)
                g.keys("SE*4 .*60 B*4 .*60")                # the menu's flag stays set until a menu was open once
                base = g.dir + "/base.st"
                g.store(base)
            heard = len(g.log())
            g.timer.cancel()                                # a limit for each room, not for the whole visit
            g.load(base)
            g.run(10)
            g.warp(room, entrance)
            g.run(300)
            facts["flash"] = flash(g)
            for label, keys in MOMENTS:
                g.keys(keys)
                near = []                                   # the two ways of drawing may show a moment one frame apart
                for _ in range(3):
                    g.run(1)
                    w, h, rgb = g.picture()
                    near.append(np.frombuffer(rgb, np.uint8).reshape(h, w, 3))
                if setup in ("console", "card"):
                    out[label + "-iwram"] = np.frombuffer(b"".join(g.read(0x03000000 + k, 0x1000) for k in range(0, 0x8000, 0x1000)), np.uint8)
                out[label] = np.stack(near) if setup == "console" else near[1]
                facts[label] = dict(room=g.room(), hero=g.hero(), mode=g.mode(), hash={k: v for k, v in g.state().items() if k != "picture"},
                                    sp=g.c(cmd="registers")["r13"] & 0x7FFF)
            text = g.log()
            facts["log"] = [l for l in g.complaints() if l in text[heard:]]
        except Exception as e:                              # it stopped: the next room gets a new copy
            facts["stopped"] = f"{type(e).__name__}: {str(e)[-500:]}"
            if g:
                g.kill()
            g = None
        np.savez_compressed(f"{work}/{setup}-{room}.npz", **out)
        with open(f"{work}/{setup}-{room}.json", "w") as f:
            json.dump(facts, f)
    if g:
        g.close()
    return setup


def flash(g, frames=40):
    """Lines of the picture that light up for a single frame while most of the picture holds still: [first line, last line,
    pixels, frame], for lines and for columns. Drawing that comes and goes at an edge looks like this."""
    import numpy as np
    seen, out = [], {}
    for i in range(frames):
        w, h, rgb = g.picture()
        seen.append(np.frombuffer(rgb, np.uint8).reshape(h, w, 3))
        g.run(1)
        if i > 1:
            a, b, c = seen[-3:]
            lone = off(a, b) & off(b, c) & ~off(a, c)
            for way, axis in (("lines", 1), ("columns", 0)):
                n = lone.sum(axis=axis)
                hit = np.flatnonzero(n > lone.shape[axis] // 4)
                if 0 < len(hit) < 12 and n[hit].sum() > out.get(way, [0, 0, 0, 0])[2]:
                    out[way] = [int(hit[0]), int(hit[-1]), int(n[hit].sum()), i - 1]
    return out


def play(which, rooms, entrance, jobs, found):
    exe, work = build.game(which, found[which]), os.path.join(FOLDER, which)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work + "/run")
    share = max(1, len(rooms) * len(SETUPS) // jobs // 2 + 1)
    parts = [(s, rooms[i:i + share]) for s in SETUPS for i in range(0, len(rooms), share)]
    with ProcessPoolExecutor(jobs) as pool:
        waits = [pool.submit(visit, which, s, part, entrance, work, exe, found[which]) for s, part in parts]
        for w in waits:
            w.result()
    with open(work + "/about.json", "w") as f:
        json.dump(dict(rooms=rooms, entrance=entrance, code=run.code()), f)


def off(a, b):
    """Which pixels differ by more than a rounding."""
    import numpy as np
    return (np.abs(a.astype(np.int16) - b.astype(np.int16)) > 8).any(axis=2)


def within(small, large):
    """How many pixels of the small picture are wrong at the best place for it in the large one, and that place."""
    import numpy as np
    h, w = small.shape[:2]
    H, W = large.shape[:2]
    ys, xs = np.random.default_rng(1).integers(0, h, 600), np.random.default_rng(2).integers(0, w, 600)
    probe, best = small[ys, xs].astype(np.int16), []
    big = large.astype(np.int16)
    for y in range(H - h + 1):
        for x in range(W - w + 1):
            best.append(((np.abs(big[ys + y, xs + x] - probe) > 8).any(axis=1).sum(), y, x))
    best.sort()
    tries = [(int(off(small, large[y:y + h, x:x + w]).sum()), y, x) for _, y, x in best[:4]]
    return min(tries)


def one_room(work, room):
    """[(pixels or 0, what is wrong)] of one room."""
    import numpy as np
    facts = {s: json.load(open(f"{work}/{s}-{room}.json")) for s in SETUPS}
    pictures = {s: np.load(f"{work}/{s}-{room}.npz") for s in SETUPS}
    out = []
    for s in SETUPS:
        if "stopped" in facts[s]:
            out.append((10 ** 6, f"{s}: {facts[s]['stopped']}"))
        out += [(10 ** 5, f"{s}: {l}") for l in facts[s].get("log", [])]
    for s in ("tall", "wide"):
        for way, (a, b, n, i) in facts[s].get("flash", {}).items():
            if way not in facts["console"].get("flash", {}):
                out.append((20000 + n, f"in, {s}: {way} {a} to {b} flash for a single frame ({n} pixels, {i} frames in)"))
    for label, _ in MOMENTS:
        if any(label not in facts[s] for s in SETUPS):
            continue
        want = facts["console"][label]
        for s in ("card", "tall", "wide"):
            have, picture = facts[s][label], pictures[s][label]
            if (have["room"], have["mode"]) != (want["room"], want["mode"]) or have["hero"] != want["hero"]:
                out.append((90000, f"{label}, {s}: room {have['room']} {have['mode']} {have['hero']}, console {want['room']} {want['mode']} {want['hero']}"))
                continue
            magenta = int((picture == (255, 0, 255)).all(axis=2).sum())
            if magenta > 200:
                out.append((magenta, f"{label}, {s}: {magenta} pixels undrawn"))
            if s == "card":
                differ = [k for k in want["hash"] if want["hash"][k] != have["hash"].get(k)]
                if differ == ["iwram"]:
                    at = np.flatnonzero(pictures["console"][label + "-iwram"] != pictures[s][label + "-iwram"])
                    at = [int(a) for a in at if a not in INTERRUPTS and not STACK <= a < min(want["sp"], have["sp"])]
                    differ = [f"iwram at {', '.join(f'0x{0x03000000 + a:08X}' for a in at[:4])}, {len(at)} bytes"] if at else []
                if differ:
                    out.append((50000, f"{label}, card: memory differs: {', '.join(differ)}"))
                n = min(int(off(p, picture).sum()) for p in pictures["console"][label])
                if n > 20:
                    out.append((n, f"{label}, card: {n} pixels are not the console's"))
            elif label != "menu":                           # menus stand elsewhere in a larger view, on purpose
                n, y, x = min(within(p, picture) for p in pictures["console"][label])
                if n > 60:
                    out.append((n, f"{label}, {s}: {n} pixels are not the console's (best at {x},{y})"))
                if s == "wide":
                    n, y, x = within(pictures["tall"][label], picture)
                    if n > 200:
                        out.append((n, f"{label}, wide: {n} pixels are not those of tall (best at {x},{y})"))
    return room, out


def lit(work, room):
    """How many pixels of the wide pictures are not black, on entering. A repair that empties a view leaves the console's picture
    in it as it was, so nothing else here would notice."""
    import numpy as np
    out = []
    for s in ("tall", "wide"):
        p = np.load(f"{work}/{s}-{room}.npz")
        out.append(int((p["in"] > 8).any(axis=2).sum()) if "in" in p else 0)
    return out


def compare(which, jobs):
    work = os.path.join(FOLDER, which)
    rooms = json.load(open(work + "/about.json"))["rooms"]
    with ProcessPoolExecutor(jobs) as pool:
        rows = list(pool.map(one_room, [work] * len(rooms), rooms))
        shown = dict(zip(map(str, rooms), pool.map(lit, [work] * len(rooms), rooms)))
    bad = [(sum(n for n, _ in out), room, out) for room, out in rows if out]
    with open(work + "/leads.txt", "w") as f:
        for _, room, out in sorted(bad, reverse=True):
            f.write(f"room {room}\n" + "".join(f"    {text}\n" for _, text in out))
    about = json.load(open(work + "/about.json"))
    about["leads"] = {str(room): [n for n, _ in out] for room, out in rows if out}
    about["lit"] = shown
    with open(work + "/leads.json", "w") as f:
        json.dump(about, f)
    print(open(work + "/leads.txt").read())
    print(f"{len(rooms) - len(bad)} of {len(rooms)} rooms agree in every set-up. Leads: {work}/leads.txt")


def sheet(which, room, moment):
    """Above the pictures, below them where each differs from the console's (white), at the best place for it."""
    import numpy as np
    work = os.path.join(FOLDER, which)
    files = {s: np.load(f"{work}/{s}-{room}.npz")[moment] for s in SETUPS}
    columns, gap = [files["console"][1]], 6
    marks = [np.zeros_like(columns[0])]
    for s in list(SETUPS)[1:]:
        picture = files[s]
        (n, y, x), i = min((within(p, picture), i) for i, p in enumerate(files["console"]))
        want, mask = files["console"][i], np.full_like(picture, 60)
        h, w = want.shape[:2]
        mask[y:y + h, x:x + w] = off(want, picture[y:y + h, x:x + w])[..., None] * np.uint8(255)
        columns.append(picture)
        marks.append(mask)
    height = max(p.shape[0] for p in columns)
    out = np.full((height * 2 + gap, sum(p.shape[1] + gap for p in columns), 3), 90, np.uint8)
    x = 0
    for p, m in zip(columns, marks):
        out[:p.shape[0], x:x + p.shape[1]] = p
        out[height + gap:height + gap + m.shape[0], x:x + m.shape[1]] = m
        x += p.shape[1] + gap
    path = f"{work}/sheet-{room}-{moment}.png"
    game.png(path, out.shape[1], out.shape[0], out.tobytes())
    print(path)


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py hunt", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("rooms", "compare", "sheet"))
    ap.add_argument("game", choices=("tbs", "tla"))
    ap.add_argument("more", nargs="*")
    ap.add_argument("--rooms")
    ap.add_argument("--entrance", type=int, default=1)
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 4))
    a = ap.parse_args(argv)
    python = build.python_with("numpy", folder="python-hunt")
    if os.path.abspath(python) != os.path.abspath(sys.executable):
        return subprocess.run([python, os.path.join(build.HERE, "run.py"), "hunt", *argv]).returncode
    if a.what == "sheet":
        for moment in a.more[1:] or [m for m, _ in MOMENTS]:
            sheet(a.game, int(a.more[0]), moment)
        return 0
    if a.what == "rooms":
        found, start = run.roms(a.rom), time.time()
        if a.game not in found:
            print("No ROM of this game: name yours with --rom FILE.")
            return 3
        held = build.lock()                                 # noqa: F841
        play(a.game, numbers(a.rooms or ROOMS[a.game]), a.entrance, a.jobs, found)
        print(f"played in {time.time() - start:.0f} s", flush=True)
    compare(a.game, a.jobs)
    return 0
