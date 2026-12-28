#!/usr/bin/env python3
"""The tests, and the tools to find, reproduce and prove a bug. See README.md here; for an AI agent, AGENTS.md.

  run.py doctor                 what this computer still needs, and how to get it
  run.py engine                 no ROM: builds the engine, the launcher and the tools, and runs their tests
  run.py game                   builds the games from your ROMs and plays: real scenes, and one check for each old bug
  run.py full --checkpoints DIR     The Broken Seal's whole story too, before a release
  run.py linux game             engine, game or play in a Linux container, with nothing installed but Docker
  run.py android game           the games on Android, on an emulator or a phone on a cable (run.py android --help)
  run.py windows game           engine, game or play in Windows 11, in a virtual machine on a Mac (run.py windows --help)

  run.py play ...               play by hand or by agent: press keys, get a picture and the facts back (run.py play)
  run.py prove                  a change: what failed before it and passes after it, and that nothing else changed
  run.py compare A.json B.json  two reports of `game`, from two builds or computers: did both do exactly the same?
  run.py hunt rooms tbs|tla     looks for bugs nobody has reported: every room, in set-ups that must agree
  run.py fuzz run [--safe]      plays at random, saves, loads and changes the view until something breaks; keeps the presses
  run.py original [tbs|tla]     plays beside the original ROM on an emulator and compares the memory after every frame
  run.py shortcuts [tbs|tla]    do the tests' own shortcuts change the game? the same presses with and without each (Linux)
  run.py board [--keep]         the scoreboard: every feature in RULES.md on every system, from the reports of all runs
  run.py score [--keep]         bugs fixed with proof and rooms without a lead; says what got worse since it was last kept
  run.py diverge TEST           the first frame and address at which the two builds of `prove` part

ROMs: --rom FILE (again for the second game), GSR_TEST_ROM, or the checkout's ROMs folder.
Prints a line for each check and what went wrong. Exit code 0: all passed. 1: something failed. 3: could not be run."""
import argparse
import glob
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as xml
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import board  # noqa: E402
import build  # noqa: E402
import bugs  # noqa: E402
import full  # noqa: E402
import game  # noqa: E402
import scenes  # noqa: E402

# Must be among the tests that ran: they vanish without a word when their files are missing.
ENGINE_TESTS = {"test_rom_arm", "test_rom_thumb", "codegen_tests", "armv4t_tests", "thumb_tests", "public_repository_audit"}
# What ram_heal_tests says when compiled code is not opened at the start: all of it passes once that is switched on.
AT_START = r"warm|disk(-backed)? PIC|restart exact bytes"
# With --quick these still play from power-on: what they check is the start, a save, a savestate, or an answer to New Game's questions; or it compares copies
# of which some have options and so start there anyway.
BOOTS = re.compile(r"\b(opening|music choice|start|closing|save|savestate|autosave|seamless|load|beta|challenge)\b")
NAMES = {"tbs": "The Broken Seal", "tla": "The Lost Age"}
# The ROMs the scenes were written with. Others may work; names and presses can differ.
TESTED = {"tbs": "5c4695205413df7db52b9a184815a07783999971", "tla": "b500663220cb9bf56b9f8e8c0c544f1d6fa3a824"}


def shareable(row):
    """A line of a report, without this computer's paths."""
    out = dict(row)
    places = [(game.WORK, "WORK"), (build.ROOT, "CHECKOUT"), *((os.path.dirname(p), "ROMS") for p in game.ROM.values()), (os.path.expanduser("~"), "~")]
    for key in ("detail", "evidence"):
        for path, word in places:
            for form in {path, path.replace("\\", "/"), path.replace("\\", "\\\\")} - {""}:
                out[key] = out.get(key, "").replace(form, word)
    return out


def show(row):
    word = "SKIP" if row.get("skipped") else "KNOWN" if row.get("known") else "ok  " if row["ok"] else "FAIL"
    print(f"{word} {row['name']} ({row['seconds']:.1f} s)" + (f"\n       {row['detail']}" if row["detail"] else ""), flush=True)
    return row


def engine():
    build.gba_tests()
    rows, folder, parts = [], build.TOOLS, (("engine", ["gbarecomp_build/all"]), ("launcher", ["GoldenSunCollection", "all"]))
    if build.ON:
        import android
        folder, parts = android.engine(), (("engine", ["gbarecomp_build/all", "all"]),)
    else:
        build.configure_tools()
    # Apart, so that a launcher that does not build still leaves the engine's tests to run.
    for name, targets in parts:
        start, detail = time.time(), ""
        try:
            build.tools("build-" + name, *targets, folder=folder)
        except build.Failed as e:
            detail = str(e)
        rows.append(show(dict(name=f"the {name} builds", ok=not detail, detail=detail, seconds=time.time() - start)))
    out = os.path.join(build.OUT, "ctest.xml")
    if os.path.exists(out):
        os.remove(out)
    if build.WINDOWS and shutil.which("g++"):               # ram_heal_tests looks in C:/msys64 only
        os.environ.setdefault("GBARECOMP_HEAL_CXX", shutil.which("g++").replace("\\", "/"))
    subprocess.run(["ctest", "--test-dir", folder, "--parallel", build.JOBS, "--timeout", "120", "--output-junit", out],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for case in xml.parse(out).getroot().iter("testcase"):
        text = (case.findtext("system-out") or "").strip().splitlines()
        ok = case.get("status") == "run" and not any("SKIPPED" in line for line in text)
        detail = "" if ok else "\n       ".join(text[-15:]) or "was not built or did not run"
        wrong = [line for line in text if line.startswith("FAIL: ")]
        if build.ON and case.get("name") == "ram_heal_tests" and wrong and all(re.search(AT_START, line) for line in wrong):
            ok, detail = True, f"{len(wrong)} parts do not apply: Android opens compiled code when it is needed, not all at the start (overlay_loader.cpp)"
        rows.append(show(dict(name=case.get("name"), ok=ok, seconds=float(case.get("time") or 0), detail=detail)))
    try:
        import board_check
        wrong = board_check.wrong()
    except Exception:
        wrong = [traceback.format_exc(limit=-2)]
    rows.append(show(dict(name="scoreboard_tests", ok=not wrong, seconds=0, detail="\n       ".join(wrong))))
    for name in sorted(ENGINE_TESTS - {r["name"] for r in rows}):
        rows.append(show(dict(name=name, ok=False, seconds=0, detail="is no longer among the tests")))
    return rows


def roms(named=()):
    """{"tbs": path, "tla": path} of those there are."""
    named = list(named) or [p for p in os.environ.get("GSR_TEST_ROM", "").split(os.pathsep) if p]
    named = named or sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(HERE)), "ROMs", "*.gba")))
    out = {}
    for path in named:
        for p in sorted(glob.glob(os.path.join(path, "*.gba"))) if os.path.isdir(path) else [path]:
            which = game.which_game(p)
            if which and (which not in out or sha1(p) == TESTED[which]):    # of several languages the tested one
                out[which] = os.path.abspath(p)
    return out


def without_roms(argv):
    """(the words without --rom FILE, the files): for the tests that run in another machine."""
    rest, named = [], []
    it = iter(argv)
    for a in it:
        if a == "--rom":
            named.append(next(it, ""))
        elif a.startswith("--rom="):
            named.append(a[6:])
        else:
            rest.append(a)
    return rest, named


def sha1(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def one(case):
    name, scene, view, known = case
    marks, start = [], time.time()
    game.ours.started, game.ours.boots = [], bool(BOOTS.search(name))

    def mark(label, g):
        marks.append([label, g.state()])
        if os.environ.get("GSR_TEST_PICTURES"):             # prove.py: to look at side by side
            folder = os.path.join(game.WORK, "moments")
            os.makedirs(folder, exist_ok=True)
            game.png(os.path.join(folder, game.plain(f"{name} {label}") + ".png"), *g.picture())
    try:
        wrong = list(scene(view, mark) or [])
    except Exception as e:
        wrong = [f"{type(e).__name__}: {e}"]
        if not isinstance(e, RuntimeError):
            wrong.append(traceback.format_exc(limit=-2))
    for i, g in enumerate(game.ours.started):               # a test that gave up early leaves its game running
        if not g.last:
            g.close()
        if g.last and g.marked:
            marks.append([f"end of its game {i + 1}", g.last])
    skipped = len(wrong) == 1 and isinstance(wrong[0], full.Skip)
    folder = os.path.join(game.WORK, "out", game.plain(name))
    for i, g in enumerate(game.ours.started):
        if wrong and not skipped and os.path.isdir(g.dir + "/end"):
            shutil.copytree(g.dir + "/end", os.path.join(folder, str(i + 1)))
        shutil.rmtree(g.dir, ignore_errors=True)
    row = dict(name=name, seconds=time.time() - start, marks=marks, evidence=folder if os.path.isdir(folder) else "")
    if game.SPEED:
        paces = [g.pace for g in game.ours.started if g.pace["frames"]]
        row["pace"] = dict(frames=sum(p["frames"] for p in paces), seconds=sum(p["seconds"] for p in paces),
                           late=sum(p["late"] for p in paces), longest=max((p["longest"] for p in paces), default=0))
    if skipped:
        return show(dict(row, ok=True, skipped=True, detail=str(wrong[0])))
    if os.environ.get("GSR_TEST_KNOWN") == "off":           # prove.py judges for itself
        known = None
    if known and not wrong:
        wrong, known = [f"passes now: take KNOWN out of the check, its bug is fixed ({known['fix']})"], None
    elif known and not all(re.search(known["says"], str(w)) for w in wrong):
        known = None                                        # something else is wrong as well
    if known:
        wrong.append(f"known, waiting for {known['fix']}")
    return show(dict(row, ok=not wrong, known=bool(known), detail="\n       ".join(map(str, wrong))))


def play(cases, jobs):
    with ThreadPoolExecutor(jobs) as pool:
        return list(pool.map(one, cases))


def cases_of(which):
    return [(*c, None) for c in scenes.SCENES[which]] + bugs.cases(which)


def pace(rows):
    """What a run with --speed says of itself: a computer too slow for it did not test normal speed."""
    paces = [r["pace"] for r in rows if r.get("pace", {}).get("frames")]
    if not paces:
        return ""
    frames, seconds, late = (sum(p[k] for p in paces) for k in ("frames", "seconds", "late"))
    kept = frames * game.FRAME / game.SPEED / seconds
    return (f"Speed {game.SPEED:g}: {frames} frames, {frames / seconds:.2f} a second where {game.SPEED / game.FRAME:.2f} were asked for; "
            f"{late} late, the longest took {max(p['longest'] for p in paces) * 1000:.0f} ms"
            + ("" if kept > 0.98 else ". TOO SLOW: this computer did not keep the speed, so this was no test of it"))


def moments(report):
    return {(r["name"], label): state for r in report["rows"] for label, state in r.get("marks", [])}


def compare(paths):
    a, b = (json.load(open(p, encoding="utf-8")) for p in paths)
    first, second = moments(a), moments(b)
    both = [k for k in first if k in second]
    if bool(a.get("quick")) != bool(b.get("quick")):        # a savestate does not keep how long the console has been on
        for state in (*first.values(), *second.values()):
            state.pop("cycles", None)
    if not both:
        print("FAIL the reports have no scene in common")
        return 1
    here = a["system"] == b["system"]                       # another graphics card may round a colour differently
    bad = pictures = 0
    for key in both:
        off = [k for k in first[key] if first[key][k] != second[key].get(k)]
        if "picture" in off and not here:
            off.remove("picture")
            pictures += 1
        bad += bool(off)
        print(f"{'FAIL' if off else 'ok  '} {key[0]}, {key[1]}" + (f": differs in {', '.join(off)}" if off else ""))
    only = len(first) + len(second) - 2 * len(both)
    print(f"{len(both) - bad} of {len(both)} moments are the same in {a['system']} and {b['system']}"
          + (f"; {only} are in one report only" if only else "") + (f"; {pictures} pictures differ, as they may between two systems" if pictures else ""))
    return int(bool(bad))


def code():
    """One hash over the code under test, without these tests: was a result made with the code as it is now? The same
    before and after a commit."""
    names = subprocess.run(["git", "-C", build.ROOT, "ls-files", "-c", "-o", "--exclude-standard", "-z"], capture_output=True).stdout
    key = hashlib.sha1()
    for name in sorted(n for n in set(names.decode().split("\0")) if n and not n.startswith("scripts/test/")):
        path = os.path.join(build.ROOT, name)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                key.update(name.encode() + b"\0" + hashlib.sha1(f.read()).digest())
    return key.hexdigest()


def about(found):
    """What a report says of where it was made. No name, path or game data."""
    def git(*args):
        return subprocess.run(["git", "-C", build.ROOT, *args], capture_output=True, text=True).stdout.strip()
    return dict(system=build.ON.capitalize() or f"{platform.system()} {platform.machine()}", commit=git("rev-parse", "HEAD"),
                changed=bool(git("status", "--porcelain", "-uno")), code=code(), tests=board.TESTS,
                when=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), roms={which: sha1(rom) for which, rom in found.items()})


def main(argv):
    if argv and argv[0] in ("play", "prove", "diverge", "doctor", "linux", "hunt", "score", "fuzz", "soak", "xwindow", "original", "window", "shortcuts", "android", "windows", "board"):
        import importlib
        return importlib.import_module(argv[0]).main(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("engine", "game", "full", "compare", "play", "prove", "diverge", "doctor", "linux", "hunt", "score", "fuzz", "soak", "xwindow", "original", "window", "shortcuts", "android", "windows", "board"), metavar="what")
    ap.add_argument("reports", nargs="*", help="for compare")
    ap.add_argument("--rom", action="append", default=[], help="a ROM or a folder of them")
    ap.add_argument("--exe", action="append", default=[], help="test this program instead of building; one for each ROM, same order; with --only, one for each game it leaves will do")
    ap.add_argument("--checkpoints", help="folder of recorded play, for full")
    ap.add_argument("--only", default="", help="only checks whose name holds this")
    ap.add_argument("--list", action="store_true", help="only name the checks")
    ap.add_argument("--work", default=build.work(), help="where evidence and reports go")
    ap.add_argument("--speed", type=float, default=game.SPEED, metavar="N", help="play at N times the console's own speed (1: as a player sees it) "
                    "instead of as fast as it can; then `compare` its report with a fast one")
    ap.add_argument("--quick", action="store_true", help="plays New Game once for each game and view, and starts the checks that do not test the start "
                    "from there; for work in between: not counted by the scoreboard, and no test for a release")
    ap.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="how many games play at once")
    a = ap.parse_args(argv)
    if not 0 <= a.speed < float("inf"):
        ap.error("--speed wants 0 (as fast as it can) or a number above it")
    if a.quick and a.what != "game":
        ap.error("--quick is for `game`")
    game.SPEED, game.QUICK = a.speed, a.quick
    if a.what == "compare":
        if len(a.reports) != 2:
            ap.error("compare needs two reports")
        return compare(a.reports)
    if a.reports:
        ap.error("unexpected: " + " ".join(a.reports))
    if a.list:
        print("\n".join(c[0] for which in NAMES for c in cases_of(which)))
        return 0
    signal.signal(signal.SIGTERM, lambda *_: (game.stop_all(), os._exit(1)))
    start, held, found, begun = time.time(), build.lock(), {}, code()   # noqa: F841
    if a.what == "engine":
        rows = engine()
        a.work = build.OUT
    else:
        found = roms(a.rom)
        if a.what == "full":
            found.pop("tla", None)                          # nothing recorded yet
        if not found:
            print("No ROM of these games found. Name yours with --rom FILE, or put it in the checkout's ROMs folder.\n"
                  "Without one, `run.py engine` tests everything that needs none.")
            return 3
        for which in found:
            if sha1(found[which]) != TESTED[which]:
                print(f"Note: the scenes were written with the USA/Europe ROM of {NAMES[which]}; this one is another.")
        game.setup(a.work)
        more = full.cases(a.checkpoints) if a.what == "full" else []
        if a.what == "full" and not more:
            print("The full set needs a folder of checkpoints: name it with --checkpoints.")
            return 3
        cases = {which: [c for c in cases_of(which) + ([(*c, None) for c in more] if which == "tbs" else []) if a.only in c[0]]
                 for which in found}
        if not any(cases.values()):
            print(f"No check is called {a.only}. --list names them.")
            return 3
        game.screen()
        rows = []
        played = [w for w in found if cases[w]]             # programs for all games, or only for those that --only leaves
        given = dict(zip(found if len(a.exe) > len(played) else played, a.exe))
        for which in played:
            try:
                exe = given.get(which) or build.game(which, found[which])
            except build.Failed as e:
                rows.append(show(dict(name=f"{NAMES[which]} builds", ok=False, detail=str(e), seconds=0)))
                continue
            game.use(which, exe, found[which])
        rows += play([c for which in cases if which in game.EXE for c in cases[which]], a.jobs)
        for which in NAMES:
            if which not in found and a.what == "game" and not a.only:
                rows.append(show(dict(name=NAMES[which], ok=True, skipped=True, seconds=0, detail="no ROM of it here")))
    skipped, known = ([r for r in rows if r.get(k)] for k in ("skipped", "known"))
    bad = [r for r in rows if not r["ok"] and not r.get("known")]
    report = os.path.join(a.work, a.what + ".json")
    with open(report, "w", encoding="utf-8") as f:
        json.dump(dict(about(found), what=a.what, speed=a.speed, quick=a.quick, rows=[shareable(r) for r in rows],
                       other_program=bool(a.exe) or begun != code()), f, indent=1)
    if a.quick:
        print("Quick: most checks began from a savestate that this run made after New Game. Before a release, run it without --quick.")
    if pace(rows):
        print(pace(rows))
    changed = subprocess.run(["git", "-C", HERE, "status", "--porcelain", "--", HERE], capture_output=True, text=True).stdout
    if changed.strip():
        print("Note: the tests themselves have uncommitted changes:\n" + changed.rstrip())
    if not any(r["ok"] and not r.get("skipped") for r in rows) and not known:
        bad = rows                                          # nothing passed at all
    print(f"{'FAILED' if bad else 'PASSED'}: {len(rows) - len(bad) - len(skipped) - len(known)} of {len(rows)} passed"
          + (f", {len(skipped)} skipped" if skipped else "") + (f", {len(known)} known bugs" if known else "")
          + f" in {time.time() - start:.0f} s. Report: {report}")
    for r in bad[:3]:
        if r.get("evidence"):
            print(f"Look into it: run.py play start --from \"{r['name']}\"    pictures, presses, log: {r['evidence']}")
    return int(bool(bad))


if __name__ == "__main__":
    try:
        done = main(sys.argv[1:])
        if sys.argv[1:2] != ["board"]:
            board.collect()                                 # for the scoreboard, before the next run writes over the report
        sys.exit(done)
    except build.Failed as e:
        print(f"{'Cannot run' if isinstance(e, build.Unable) else 'FAILED'}: {e}")
        sys.exit(3 if isinstance(e, build.Unable) else 1)
