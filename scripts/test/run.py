#!/usr/bin/env python3
"""One command that says whether a change broke something. See README.md here.

  run.py engine                     no ROM: builds the engine, the launcher and the tools, and runs their tests
  run.py game --rom GAME.gba        builds The Broken Seal from your ROM and plays a few scenes (add --exe to skip the build)
  run.py full --rom GAME.gba --checkpoints DIR     everything, before a release
  run.py compare A.json B.json      two reports of `game`: did both builds do exactly the same?

Prints one line for each check and what went wrong. Exit code 0: all passed. 1: something failed. 3: could not be run."""
import argparse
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
import build  # noqa: E402
import full  # noqa: E402
import game  # noqa: E402
import scenes  # noqa: E402

# Must be among the tests that ran: they vanish without a word when their files are missing.
ENGINE_TESTS = {"test_rom_arm", "test_rom_thumb", "codegen_tests", "armv4t_tests", "thumb_tests", "public_repository_audit"}


def show(row):
    word = "SKIP" if row.get("skipped") else "KNOWN" if row.get("known") else "ok  " if row["ok"] else "FAIL"
    print(f"{word} {row['name']} ({row['seconds']:.1f} s)" + (f"\n       {row['detail']}" if row["detail"] else ""), flush=True)
    return row


def engine():
    build.gba_tests()
    build.configure_tools()
    rows = []
    # Apart, so that a launcher that does not build still leaves the engine's tests to run.
    for name, targets in (("engine", ["gbarecomp_build/all"]), ("launcher", ["GoldenSunCollection", "all"])):
        start, detail = time.time(), ""
        try:
            build.tools("build-" + name, *targets)
        except build.Failed as e:
            detail = str(e)
        rows.append(show(dict(name=f"the {name} builds", ok=not detail, detail=detail, seconds=time.time() - start)))
    out = os.path.join(build.OUT, "ctest.xml")
    if os.path.exists(out):
        os.remove(out)
    if build.WINDOWS and shutil.which("g++"):               # ram_heal_tests looks in C:/msys64 only
        os.environ.setdefault("GBARECOMP_HEAL_CXX", shutil.which("g++").replace("\\", "/"))
    subprocess.run(["ctest", "--test-dir", build.TOOLS, "--parallel", build.JOBS, "--timeout", "120", "--output-junit", out],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for case in xml.parse(out).getroot().iter("testcase"):
        text = (case.findtext("system-out") or "").strip().splitlines()
        ok = case.get("status") == "run" and not any("SKIPPED" in line for line in text)
        rows.append(show(dict(name=case.get("name"), ok=ok, seconds=float(case.get("time") or 0),
                              detail="" if ok else "\n       ".join(text[-15:]) or "was not built or did not run")))
    for name in sorted(ENGINE_TESTS - {r["name"] for r in rows}):
        rows.append(show(dict(name=name, ok=False, seconds=0, detail="is no longer among the tests")))
    return rows


def one(case):
    name, scene, view = case
    marks, start = [], time.time()
    game.ours.started = []

    def mark(label, g):
        marks.append([label, g.state()])
    try:
        wrong = list(scene(view, mark) or [])
    except Exception as e:
        wrong = [f"{type(e).__name__}: {e}"]
        if not isinstance(e, RuntimeError):
            wrong.append(traceback.format_exc(limit=-2))
    for g in game.ours.started:                             # a test that gave up early leaves its game running
        g.kill()
    known = scenes.KNOWN.get(name)
    if known and not wrong:
        wrong, known = [f"passes now: take it out of KNOWN in scenes.py ({known})"], None
    elif known and not all(re.search(known, str(w)) for w in wrong):
        known = None                                        # something else is wrong as well
    if len(wrong) == 1 and isinstance(wrong[0], full.Skip):
        return show(dict(name=name, ok=True, skipped=True, detail=str(wrong[0]), seconds=time.time() - start))
    return show(dict(name=name, ok=not wrong, known=bool(known), detail="\n       ".join(map(str, wrong)),
                     seconds=time.time() - start, marks=marks))


def play(cases, jobs):
    with ThreadPoolExecutor(jobs) as pool:
        return list(pool.map(one, cases))


def compare(paths):
    a, b = (json.load(open(p)) for p in paths)
    marks = [{(r["name"], label): state for r in x["rows"] for label, state in r.get("marks", [])} for x in (a, b)]
    if not marks[0] or marks[0].keys() != marks[1].keys():
        print("FAIL the reports do not hold the same scenes")
        return 1
    bad = 0
    for key, state in marks[0].items():
        off = [k for k in state if state[k] != marks[1][key][k]]
        bad += bool(off)
        print(f"{'FAIL' if off else 'ok  '} {key[0]}, {key[1]}" + (f": differs in {', '.join(off)}" if off else ""))
    print(f"{len(marks[0]) - bad} of {len(marks[0])} moments are the same in {a['system']} and {b['system']}")
    return int(bool(bad))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("engine", "game", "full", "compare"))
    ap.add_argument("reports", nargs="*", help="for compare")
    ap.add_argument("--rom", default=os.environ.get("GSR_TEST_ROM", os.path.join(build.ROOT, "ROMs", "The Broken Seal.gba")))
    ap.add_argument("--exe", help="test this program instead of building one")
    ap.add_argument("--checkpoints", help="folder of recorded play, for full")
    ap.add_argument("--only", default="", help="only checks whose name holds this")
    ap.add_argument("--work", default=os.path.join(build.OUT, "work"), help="where saves, pictures and reports go")
    ap.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    a = ap.parse_args()
    if a.what == "compare":
        if len(a.reports) != 2:
            ap.error("compare needs two reports")
        return compare(a.reports)
    if a.reports:
        ap.error("unexpected: " + " ".join(a.reports))
    signal.signal(signal.SIGTERM, lambda *_: (game.stop_all(), os._exit(1)))
    start, held = time.time(), None
    if not (sys.platform == "linux" and os.environ.get("GSR_TEST_LOCKED")):
        held = build.lock()                                 # noqa: F841
    if a.what == "engine":
        rows = engine()
        a.work = build.OUT
    else:
        if not os.path.isfile(a.rom):
            print(f"No ROM at {a.rom}. Name yours with --rom or GSR_TEST_ROM.")
            return 3
        if sys.platform == "linux" and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
            # The graphics card's drawing needs a screen; on a server a virtual one with software drawing does.
            return subprocess.run(["xvfb-run", "-a", sys.executable, os.path.abspath(__file__), *sys.argv[1:]],
                                  env=dict(os.environ, GSR_TEST_LOCKED="1")).returncode
        exe = a.exe or build.game(os.path.abspath(a.rom))
        game.setup(exe, a.rom, a.work)
        cases = list(scenes.SCENES)
        if a.what == "full":
            more = full.cases(a.checkpoints)
            if not more:
                print("The full set needs a folder of checkpoints: name it with --checkpoints.")
                return 3
            cases += more
        cases = [c for c in cases if a.only in c[0]]
        if not cases:
            print(f"No check is called {a.only}.")
            return 3
        rows = play(cases, a.jobs)
    skipped, known = ([r for r in rows if r.get(k)] for k in ("skipped", "known"))
    bad = [r for r in rows if not r["ok"] and not r.get("known")]
    report = os.path.join(a.work, a.what + ".json")
    with open(report, "w") as f:
        json.dump(dict(system=f"{platform.system()} {platform.machine()}", what=a.what, rows=rows), f, indent=1)
    changed = subprocess.run(["git", "-C", build.ROOT, "status", "--porcelain", "--", HERE], capture_output=True, text=True).stdout
    if changed.strip():
        print("Note: the tests themselves have uncommitted changes:\n" + changed.rstrip())
    if not any(r["ok"] and not r.get("skipped") for r in rows):
        bad = rows                                          # nothing passed at all
    print(f"{'FAILED' if bad else 'PASSED'}: {len(rows) - len(bad) - len(skipped) - len(known)} of {len(rows)} passed"
          + (f", {len(skipped)} skipped" if skipped else "") + (f", {len(known)} known bugs" if known else "") + f" in {time.time() - start:.0f} s. Report: {report}"
          + (f", pictures: {os.path.join(a.work, 'out')}" if bad and a.what != "engine" else ""))
    return int(bool(bad))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except build.Failed as e:
        print(f"FAILED: {e}")
        sys.exit(1)
