"""Shows what a change does: plays every check in the code before it and in the code as it is now, on this computer.

  run.py prove [--base COMMIT] [--only NAME] [--rom FILE ...]

--base is the code before; left out, it is where this branch left the main branch, or, when that cannot be played by these
tests, the last commit under your uncommitted changes. It is built once, in its own folder (3 GB for both games; --clean
removes it).

  FIXED      failed before, passes now: the proof of a fix
  BROKE      passed before, fails now
  CHANGED    passes in both, but at the same moment the game's memory or picture is no longer the same. Look at the two
             pictures; when the change is meant, name it with --expect NAME
  STILL      fails in both, in the same way

Writes a report to paste in the pull request: no name, path, picture or game data in it. Exit code 0: something was fixed and
nothing broke or changed unasked. 1: not so. 3: could not be compared."""
import argparse
import json
import os
import shutil
import subprocess
import sys

import build
import run

FOLDER = os.path.join(build.OUT, "prove")
BEFORE = os.path.join(FOLDER, "before-source")


def git(*args, at=build.ROOT):
    return subprocess.run(["git", "-C", at, *args], capture_output=True, text=True).stdout.strip()


def playable(commit):
    """Has it the debug connection's part that these tests need?"""
    return bool(git("grep", "-l", "GBARECOMP_TCP_PRESENT", commit, "--", "engine"))


def changed(base):
    names = git("diff", "--name-only", "-z", base).split("\0") + git("ls-files", "-o", "--exclude-standard", "-z").split("\0")
    return sorted({n for n in names if n and not n.startswith("scripts/test/")})


def find_base(named):
    if named:
        base = git("rev-parse", "--verify", "-q", named + "^{commit}")
        if not base:
            raise build.Unable(f"{named} is no commit here")
        if not playable(base):
            raise build.Unable(f"{named} is older than the debug connection these tests play through. Put the change on top of a "
                               "commit that has it (GBARECOMP_TCP_PRESENT in engine/), and name that commit with --base")
        return base
    main = next((m for m in ("upstream/HEAD", "upstream/main", "origin/HEAD", "origin/main", "main") if git("rev-parse", "-q", "--verify", m)), "")
    base = git("merge-base", "HEAD", main) if main else ""
    if base and playable(base) and changed(base):
        return base
    head = git("rev-parse", "HEAD")
    if changed(head) and playable(head):
        return head
    raise build.Unable("name the code before your change with --base COMMIT")


def checkout(base):
    """The code before, in a worktree of its own that keeps its build from one proof to the next."""
    if git("rev-parse", "--show-toplevel", at=BEFORE) and os.path.exists(os.path.join(BEFORE, ".git")):
        done = subprocess.run(["git", "-C", BEFORE, "checkout", "-q", "--detach", base], capture_output=True, text=True)
    else:
        shutil.rmtree(BEFORE, ignore_errors=True)
        git("worktree", "prune")
        os.makedirs(FOLDER, exist_ok=True)
        done = subprocess.run(["git", "-C", build.ROOT, "worktree", "add", "-q", "--detach", BEFORE, base], capture_output=True, text=True)
    if done.returncode:
        raise build.Unable("the code before: " + done.stderr.strip())


def tested(side, roms, only, jobs):
    """Runs the game checks in one of the two; returns its report."""
    work = os.path.join(FOLDER, side)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    env = dict(os.environ, GSR_TEST_KNOWN="off", GSR_TEST_PICTURES="1")
    if side == "before":
        env["GSR_TEST_SOURCE"] = BEFORE
    command = [sys.executable, os.path.join(build.HERE, "run.py"), "game", "--work", work, "--jobs", str(jobs), "--only", only]
    for rom in roms.values():
        command += ["--rom", rom]
    print(f"{side}: building and playing", flush=True)
    with open(os.path.join(work, "output.txt"), "w", encoding="utf-8") as f:
        subprocess.run(command, env=env, stdout=f, stderr=subprocess.STDOUT)
    try:
        with open(os.path.join(work, "game.json"), encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        with open(os.path.join(work, "output.txt"), encoding="utf-8") as f:
            raise build.Failed(f"{side} could not be played:\n{f.read()[-1500:]}")


def verdicts(a, b, expected):
    """[(word, check, detail)], the telling ones first."""
    for side, r in (("before", a), ("after", b)):
        for row in r["rows"]:
            if row["name"].endswith(" builds") and not row["ok"]:
                raise build.Failed(f"{side}: {row['name'][:-7]} does not build, so nothing is proved\n{row['detail']}")
    lone = {r["name"] for r in a["rows"]} ^ {r["name"] for r in b["rows"]}
    if lone:
        raise build.Unable("played on one side only: " + ", ".join(sorted(lone)))
    old, first, second, out = {r["name"]: r for r in a["rows"]}, run.moments(a), run.moments(b), []
    for r in b["rows"]:
        name, was = r["name"], old[r["name"]]
        if r.get("skipped") or was.get("skipped"):
            continue
        if not r["ok"] and not was["ok"] and r["detail"] != was["detail"]:
            out.append(("CHANGED", name, f"fails in another way: {r['detail'].splitlines()[0]}, before: {was['detail'].splitlines()[0]}"))
            continue
        if not r["ok"] or not was["ok"]:
            word = "BROKE" if was["ok"] else "FIXED" if r["ok"] else "STILL"
            out.append((word, name, (was if word == "FIXED" else r)["detail"].split("\n")[0]))
            continue
        off = {label: [k for k in state if state[k] != second.get((name, label), {}).get(k)]
               for (scene, label), state in first.items() if scene == name}
        off = {label: ks for label, ks in off.items() if ks}
        if off:
            label, ks = next(iter(off.items()))
            out.append(("EXPECTED" if any(e in name for e in expected) else "CHANGED", name,
                        f"first at '{label}': {', '.join(ks)}"))
        else:
            out.append(("same", name, ""))
    order = ["BROKE", "CHANGED", "FIXED", "STILL", "EXPECTED", "same"]
    return sorted(out, key=lambda v: order.index(v[0]))


def report(b, rows, base, only):
    """For a pull request: nothing in it that is not ours to share, or that tells who made it."""
    count = {w: sum(r[0] == w for r in rows) for w in ("same", "FIXED", "BROKE", "CHANGED", "EXPECTED", "STILL")}
    says = {"FIXED": "failed before, passes now", "BROKE": "**passed before, fails now**", "CHANGED": "**passes, but plays or looks different**",
            "EXPECTED": "different, as intended", "STILL": "fails before and now"}
    lines = [f"### Played before and after: {count['FIXED']} fixed, {count['BROKE']} broken, {count['CHANGED']} changed, {count['same']} the same", "",
             "| Check | | What it said |", "| --- | --- | --- |"]
    lines += [f"| {name} | {says[word]} | {detail.replace('|', '/')[:200]} |" for word, name, detail in rows if word != "same"]
    lines += ["", f"The {count['same']} others pass in both, with identical memory and pictures at the moments compared, at least where each check ends." if count["same"] else "",
              *(["", f"**Only the checks named `{only}` were played.**"] if only else []),
              "", f"- System: {b['system']}", f"- Before: `{base[:10]}`. After: `{b['commit'][:10]}`" + (" with uncommitted changes" if b["changed"] else ""),
              *(f"- ROM of {run.NAMES[w]}: SHA-1 `{h}`" for w, h in b["roms"].items()),
              f"- Again: `python3 scripts/test/run.py prove --base {base[:10]}{" --only " + repr(only) if only else ""}` with your own ROMs", ""]
    path = os.path.join(FOLDER, "report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py prove", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base")
    ap.add_argument("--only", default="")
    ap.add_argument("--expect", action="append", default=[])
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--clean", action="store_true", help="remove the folder with the code before and its build")
    a = ap.parse_args(argv)
    if a.clean:
        git("worktree", "remove", "--force", BEFORE)
        shutil.rmtree(FOLDER, ignore_errors=True)
        git("worktree", "prune")
        return 0
    base = find_base(a.base)
    files = changed(base)
    if not files:
        print(f"Nothing but tests differs from {base[:10]}: name the code before with --base.")
        return 3
    found = run.roms(a.rom)
    # Neither game's folder is used to build the other game.
    for which, folder in run.NAMES.items():
        if all(n.startswith(folder + "/") for n in files):
            found = {w: r for w, r in found.items() if w == which}
    if not found:
        print("No ROM for the changed game: name yours with --rom FILE.")
        return 3
    print(f"{len(files)} files differ from {base[:10]} ({git('log', '-1', '--format=%s', base)[:60]}); playing {' and '.join(run.NAMES[w] for w in found)}")
    checkout(base)
    before, after = tested("before", found, a.only, a.jobs), tested("after", found, a.only, a.jobs)
    rows = verdicts(before, after, a.expect)
    for word, name, detail in rows:
        if word != "same":
            print(f"{word:8} {name}" + (f"\n         {detail}" if detail else ""))
    words = [r[0] for r in rows]
    print(f"{words.count('same')} checks are exactly the same in both")
    for name in [r[1] for r in rows if r[0] in ("BROKE", "CHANGED")][:3]:
        print(f"Where it parts: run.py diverge \"{name}\"    pictures: {FOLDER}/before/moments and {FOLDER}/after/moments")
    with open(os.path.join(FOLDER, "verdicts.json"), "w") as f:     # for run.py score
        json.dump(dict(base=base, code=after["code"], verdicts={name: word for word, name, _ in rows}, whole=not a.only), f)
    good = "FIXED" in words and not {"BROKE", "CHANGED"} & set(words)
    print("PROVED: it fixes what failed and changes nothing else that is checked." + (f" Only {a.only!r} was played." if a.only else "") if good else
          "NOT PROVED: " + ("something else is not as it was." if {"BROKE", "CHANGED"} & set(words) else
                            "no check failed before and passes now. Write one that shows the bug (run.py play test NAME)."))
    print(f"Report for the pull request: {report(after, rows, base, a.only)}")
    return 0 if good else 1
