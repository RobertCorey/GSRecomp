"""Plays the recompiled games beside the original ROM on an emulator, with the same buttons, and compares their memory after
every frame.

  run.py original                             a few minutes: some rooms, talks, shops and fights of each game
  run.py original tla rooms people events menus battles djinn saves ship sound
                                              all of them, hours; --every 10 for each tenth, --only 44 for one;
                                              --seed x plays them with other random presses
  run.py original tbs story --checkpoints DIR The Broken Seal's recorded playthrough
  run.py original tla recorded                The Lost Age from New Game to the first town, its shops and the first Djinni
  run.py original --broken                    does it notice? takes one HP from somebody in the original, half way through a fight,
                                              and changes the coins that it saves or carries; makes the sound louder,
                                              quieter, silent, a semitone too high and half as fast

It also counts the frames that only one of them dropped. The original drops more where it saves and where it writes to video
memory on the world map: the recompiled games do not wait for either. More than one in a thousand of the recompiled game's own
means that its processor runs too slow.

What it lists is a difference in what the game itself keeps: a real one, or something the recompiled game does otherwise on purpose.
With --pictures the pictures are compared too, as the plain renderer draws them; with --card, as the graphics card does, which is
what players see. Those are leads only, as the two draw a few lines sooner or later. Known with --card, and no faults: the top line
of deserts (changed on purpose); near the top of the screen a sprite that changes every frame, which the console draws before its
new tiles arrive; big sprites in battle openings, which the console leaves out when a line has too many; the flicker reduction.

The emulator is mGBA (MPL 2.0), fetched once from its repository and built here; GSR_TEST_MGBA names a copy you already have."""
import argparse
import json
import os
import time
import traceback
from concurrent.futures import ProcessPoolExecutor

import build
import game
import run

from . import emulator, jobs

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(build.OUT, "original")
MGBA = "https://github.com/mgba-emu/mgba.git", "662dada8b79070bde93829a44d583c517fc5ec2d"


def right_block_reads(source):
    """The first word of a block transfer is the slow one. mGBA takes the difference off instead of adding it, so that LDM from
    the cartridge is 4 cycles too short with the games' settings."""
    path = os.path.join(source, "src", "gba", "memory.c")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    seq, nonseq = "memory->waitstatesSeq32[region]", "memory->waitstatesNonseq32[region]"
    wrong, right = f"int wait = {seq} - {nonseq};", f"int wait = {nonseq} - {seq};"
    if text.count(wrong) == 2:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(wrong, right))
    elif text.count(right) != 2:
        raise RuntimeError(f"{path} is not the version of mGBA that this correction is for")


def console():
    """The emulator as a program that takes the same commands as the recompiled games."""
    source, folder = os.environ.get("GSR_TEST_MGBA") or os.path.join(FOLDER, "mgba"), os.path.join(FOLDER, "build")
    if not os.path.exists(os.path.join(source, "CMakeLists.txt")):
        os.makedirs(source, exist_ok=True)
        url, commit = MGBA
        for i, command in enumerate((["init", "-q"], ["fetch", "-q", "--depth", "1", url, commit], ["checkout", "-q", "FETCH_HEAD"])):
            build.step(f"emulator-fetch-{i + 1}", ["git", "-C", source, *command])
    if not os.environ.get("GSR_TEST_MGBA"):
        right_block_reads(source)
    build.step("emulator-configure", ["cmake", "-S", HERE, "-B", folder, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", f"-DMGBA={source}"])
    build.step("emulator-build", ["cmake", "--build", folder, "--parallel", build.JOBS, "--target", "console"])
    return os.path.join(folder, "console" + build.EXE)


def show(d, most=6):
    if not d or d[0][0] == 0:
        return "they never came to the same frame of play again"
    return ", ".join(f"0x{a:08X} is {x:X}, not {y:X}" for a, _, x, y in d[:most]) + (f" and {len(d) - most} more places" if len(d) > most else "")


def one(which, kind, what, program, exe, rom, work, checkpoints, frames, pictures, broken, card=False):
    """One job in a process of its own pool."""
    game.WORK, game.LIMIT, emulator.PROGRAM = work, 3600, program
    game.use(which, exe, rom)
    if kind == "story":
        from full import checkpoints as recorded
        recorded.CHECKPOINTS = checkpoints
    title, start, pair = f"{which}-{kind}-{what}", time.time(), None
    row = dict(name=f"{which} {kind} {what}", frames=0, wrong=[], leads=[], late=0, late_differ=0, late_play=[], dropped=0, original_dropped=0)
    try:
        pair = jobs.play(which, kind, what, frames, pictures, broken, title, card)
        row.update(frames=pair.frames, late=len(pair.late), late_differ=sum(bool(d) for _, _, d in pair.late),
                   late_play=[[f, r, {k: show(d) for k, d in parts.items()}] for f, r, parts in pair.after], leads=[list(x) for x in pair.unlike],
                   dropped=sum(n for n in pair.slower if n > 0), original_dropped=-sum(n for n in pair.slower if n < 0),
                   wrong=[f"frame {f}, room {r}: {show(d)}" for f, r, d in pair.found] + [f"its log: {l}" for l in pair.g.complaints()
                          if kind != "saves" or "interpreted" not in l])     # the routines that write the save chip run from RAM
        if row["wrong"]:
            with open(os.path.join(work, "out", title + ".json"), "w") as f:
                json.dump(dict(row, differences=pair.found), f)
    except Exception:
        row["wrong"].append(traceback.format_exc(limit=-2).strip())
    finally:
        game.stop_all()
    row["seconds"] = round(time.time() - start)
    return row


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py original", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", nargs="*", help="tbs or tla, and rooms, people, events, menus, battles, djinn, saves, ship, sound, story, recorded, transfer")
    ap.add_argument("--only", help="only this room, group of enemies or checkpoint")
    ap.add_argument("--every", type=int, default=1, metavar="N", help="only each Nth")
    ap.add_argument("--frames", type=int, default=0, help="how long to play each, or to talk to each person")
    ap.add_argument("--seed", default="", help="any word: other random presses than without it")
    ap.add_argument("--pictures", action="store_true")
    ap.add_argument("--card", action="store_true")
    ap.add_argument("--broken", action="store_true")
    ap.add_argument("--checkpoints", default=os.environ.get("GSR_TEST_CHECKPOINTS", ""))
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="how many pairs play at once")
    a = ap.parse_args(argv)
    os.environ["GSR_TEST_SEED"] = a.seed
    kinds = [w for w in a.what if w in jobs.KINDS]
    games = [w for w in a.what if w in run.NAMES] or list(run.NAMES)
    if len(kinds) + len([w for w in a.what if w in run.NAMES]) != len(a.what):
        ap.error("name games (tbs, tla) and kinds (" + ", ".join(jobs.KINDS) + ")")
    if "story" in kinds:
        if not a.checkpoints:
            ap.error("story needs --checkpoints")
        from full import checkpoints
        a.checkpoints = checkpoints.CHECKPOINTS = os.path.abspath(os.path.expanduser(a.checkpoints))
    held, start = build.lock(), time.time()                 # noqa: F841
    found = run.roms(a.rom)
    if "tbs" in found and run.sha1(found["tbs"]) == run.TESTED["tbs"]:
        os.environ[jobs.transfer.CABLE_ROM] = found["tbs"]
    found = {w: rom for w, rom in found.items() if w in games}
    for which in [w for w in found if run.sha1(found[w]) != run.TESTED[w]]:
        print(f"{run.NAMES[which]}: only the USA/Europe ROM can be compared, this one is another.")
        del found[which]
    todo = []
    for which in found:
        chosen = [j for j in jobs.names(which, kinds) if a.only in (None, str(j[1]))][::a.every] if kinds else \
            [j for j in jobs.SHORT[which] if j[0] != "transfer" or os.environ.get(jobs.transfer.CABLE_ROM)]
        todo += [(which, *j) for j in chosen if not a.broken or j[0] in ("battles", "saves", "recorded", "sound", "transfer")]
    if not todo:
        raise build.Unable("nothing to play: no such ROM here, or no such room, group or checkpoint")
    work = os.path.join(FOLDER, "work")
    game.setup(work)
    game.screen()
    program, exes = console(), {which: build.game(which, found[which]) for which in found}
    if any(j[1] == "recorded" for j in todo):
        game.WORK, game.LIMIT = work, 3600
        game.use("tla", exes["tla"], found["tla"])
        away = jobs.replay(work)
        if away:
            print(f"The recording leads elsewhere now, from {away}. It is compared all the same.")
    rows = []
    with ProcessPoolExecutor(a.jobs) as pool:
        waits = [pool.submit(one, *j, program, exes[j[0]], found[j[0]], work, a.checkpoints, a.frames, 25 * (a.pictures or a.card), a.broken, a.card) for j in todo]
        for w in waits:
            r = w.result()
            rows.append(r)
            print(f"{'DIFFER' if r['wrong'] else 'alike '} {r['name']}: {r['frames']} frames, {r['seconds']} s; caught up {r['late']} times, {len(r['late_play'])} of them "
                  "with a difference in play", flush=True)
            for frame, room, parts in r["late_play"][:4]:
                print(f"       after catching up, not counted as wrong: frame {frame}, room {room}: " + "; ".join(f"{k}: {v}" for k, v in parts.items()))
            for text in r["wrong"][:4]:
                print("       " + text.replace("\n", "\n       "))
            for frame, room, n, box in r["leads"][:4]:
                print(f"       picture: frame {frame}, room {room}: {n} pixels in {tuple(box)}")
    bad, empty = [r for r in rows if r["wrong"]], [r for r in rows if not r["frames"] and not r["wrong"]]
    if not a.broken:                                        # those differ on purpose
        for r in rows:
            r.update(ok=not r["wrong"], skipped=not r["frames"] and not r["wrong"], detail="; ".join(r["wrong"][:2]) or ("" if r["frames"] else "nothing there to play"))
        with open(os.path.join(work, "original.json"), "w") as f:
            json.dump(dict(run.about(found), what="original", rows=[run.shareable(r) for r in rows]), f, indent=1)
    print(f"{len(rows) - len(bad) - len(empty)} of {len(rows)} alike, {len(bad)} differ" + (f", {len(empty)} had nothing to play" if empty else "")
          + f"; {sum(r['frames'] for r in rows)} frames in {time.time() - start:.0f} s. Pictures and all addresses: {work}/out")
    if a.broken:
        if len(empty) == len(rows):
            return 3
        missed = [r["name"] for r in rows if r not in empty and not any("0x" in text for text in r["wrong"] if text.startswith("frame"))]
        print("FAILED: did not notice in " + ", ".join(missed) if missed else "PASSED: it noticed every time")
        return int(bool(missed))
    frames, dropped, original = (sum(r[k] for r in rows) for k in ("frames", "dropped", "original_dropped"))
    late, differ = (sum(r[k] for r in rows) for k in ("late", "late_differ"))
    play = sum(len(r["late_play"]) for r in rows)
    print(f"The two came apart and were brought together again {late} times ({100 * late / max(1, frames):.2f}% of the frames). After it something "
          f"differed {differ} times, and {play} times the random numbers, the place or its people. None of that counts as a difference above.")
    slow = dropped > max(5, frames / 1000)
    print(f"{'TOO SLOW: d' if slow else 'D'}ropped {dropped} frames that the original did not, and the original {original} the other way round")
    return int(bool(bad) or slow) if len(empty) < len(rows) else 3
