"""The measure of a round of bug hunting: it goes up only for a bug fixed with proof, or for a room that no longer gives a lead.

  run.py score            compares the last `game`, `prove` and `hunt rooms` (both games) with ledger.json here
  run.py score --keep     and writes the new state there, when nothing is worse and something is better
  run.py score --judge    a round that changes how rooms are judged or played (hunt.py): writes the rooms' new state, whatever it
                          is. The code under test must be the code that was kept last, so that no change to a game hides in it

Refused, because a score must not rise by looking away:
  - a check that was kept is gone, was changed, is only KNOWN, or does not pass
  - rooms that were played are no longer played, or a room has more leads, or a clearly larger one, than it had
  - results made with other code than what is here now, or with a hunt.py other than the one the kept rooms were judged by
  - a wide picture of a room is emptier than it was. If that is right (something was drawn that is not there), name the rooms after
    looking at them: --emptier tla:32,193
A kept check that has to change: `prove` must say FIXED for it again (--base the code before its fix)."""
import argparse
import hashlib
import json
import os

import build
import run

LEDGER = os.path.join(build.HERE, "ledger.json")


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return None


def bug_file(check):
    """bugs/quake_line.py of "bug quake line 480x320" and "bug lost age quake line 480x320"."""
    words = check.split()[1:-1]
    for w in (words, words[2:]):
        path = os.path.join(build.HERE, "bugs", "_".join(w) + ".py")
        if os.path.exists(path):
            return path
    return None


def heavier(new, old):
    """Is a room's list of leads worse? A picture may differ by a few pixels more without a new fault."""
    return len(new) > len(old) or sum(new) > sum(old) * 1.1 + 500


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py score", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--emptier", action="append", default=[], metavar="GAME:ROOMS")
    a = ap.parse_args(argv)
    looked = {(w, r) for part in a.emptier for w, _, rs in [part.partition(":")] for r in rs.split(",")}
    old = load(LEDGER) or dict(fixes={}, rooms={}, judge="", code="")
    code, judge, wrong, better = run.code(), digest(os.path.join(build.HERE, "hunt.py")), [], []
    played = load(os.path.join(build.OUT, "work", "game.json"))
    if not played or played.get("code") != code:
        wrong.append("`run.py game` was not run with the code as it is now")
    rows = {r["name"]: r for r in (played or {}).get("rows", [])}
    wrong += [f"{n} fails" for n, r in rows.items() if not r["ok"] and not r.get("known")]
    if len([n for n in rows if n.startswith("bug ")]) < len(old["fixes"]):
        wrong.append("the last `run.py game` did not play every check")
    proof = load(os.path.join(build.OUT, "prove", "verdicts.json")) or {}
    proved = {n for n, w in proof.get("verdicts", {}).items() if w == "FIXED"} if proof.get("code") == code and proof.get("whole") else set()
    fixes = dict(old["fixes"])
    for name, sha in old["fixes"].items():
        path = bug_file(name)
        if not path or name not in rows:
            wrong.append(f"{name} was kept and is gone")
        elif rows[name].get("known"):
            wrong.append(f"{name} was fixed and is only KNOWN now")
        elif digest(path) != sha and name not in proved:
            wrong.append(f"{name} was changed without a new proof")
    for name in sorted(proved):
        if name.startswith("bug ") and bug_file(name):
            if name not in fixes:
                better.append(f"fixed, with proof: {name}")
            fixes[name] = digest(bug_file(name))
    rooms = {}
    for which in run.NAMES:
        now, was = load(os.path.join(build.OUT, "hunt", which, "leads.json")), old["rooms"].get(which)
        if not now or now.get("code") != code:
            wrong.append(f"`run.py hunt rooms {which}` was not run with the code as it is now")
            continue
        rooms[which] = dict(played=len(now["rooms"]), entrance=now["entrance"], leads=now["leads"], lit=now["lit"])
        if a.judge or not was:
            continue
        if judge != old["judge"]:
            wrong.append("hunt.py is not the one the kept rooms were judged by: first `run.py score --judge` with the kept code")
            break
        if len(now["rooms"]) < was["played"] or now["entrance"] != was["entrance"]:
            wrong.append(f"{which}: not the same rooms were played")
        for room, was_lit in was.get("lit", {}).items():
            for view, n, o in zip(("360x240", "480x320"), now["lit"].get(room, (0, 0)), was_lit):
                if n < o * 0.97 - 300 and (which, room) not in looked:
                    wrong.append(f"{which} room {room}: {view} shows {n} pixels that are not black, kept were {o}")
        for room in sorted(set(now["leads"]) | set(was["leads"]), key=int):
            n, o = now["leads"].get(room, []), was["leads"].get(room, [])
            if heavier(n, o):
                wrong.append(f"{which} room {room}: {len(n)} leads of {sum(n)}, kept were {len(o)} of {sum(o)}")
            elif o and not n:
                better.append(f"{which} room {room} gives no lead any more")
            elif o and sum(n) < sum(o) * 0.7:
                better.append(f"{which} room {room}: leads of {sum(n)}, were {sum(o)}")
    if a.judge and old["code"] and old["code"] != code:
        wrong.append("--judge is for the code that was kept last; this is another")
    clean = {w: r["played"] - len(r["leads"]) for w, r in rooms.items()}
    for text in better:
        print("BETTER  " + text)
    for text in wrong:
        print("WORSE   " + text)
    print(f"SCORE: {len(fixes)} checks for bugs fixed with proof; " + "; ".join(
        f"{run.NAMES[w]}: {clean[w]} of {rooms[w]['played']} rooms without a lead"
        + (f" (was {old['rooms'][w]['played'] - len(old['rooms'][w]['leads'])})" if w in old["rooms"] else "") for w in rooms))
    if a.keep or a.judge:
        if wrong or not (better or a.judge or not old["rooms"]):
            print("NOT KEPT" + ("" if wrong else ": nothing is better"))
            return 1
        with open(LEDGER, "w", encoding="utf-8") as f:
            json.dump(dict(fixes=fixes, rooms=rooms, judge=judge, code=code), f, indent=1, sort_keys=True)
            f.write("\n")
        print("KEPT in scripts/test/ledger.json: commit it with the change")
    return int(bool(wrong))
