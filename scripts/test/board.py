"""The scoreboard: every feature in RULES.md, on every system, for each game: pass, fail or untested.

  run.py board                     what the runs so far say about the code as it is now
  run.py board --all               also what each box still lacks
  run.py board --keep              writes the state to board.json here, when nothing is worse
      --agreed NAME                a test file, or a feature whose label or checks were changed: somebody looked, and it is meant

It is made from the reports that the tests write; nothing is filled in by hand. Every run of run.py adds its results, so a part can be run
again with --only. A result counts only for the code and the test file it was made with. A box passes when all that RULES.md asks for
has passed. A check fails for good, until the code or the check changes, if it failed once, or if two runs on one system did not do
exactly the same: something that varies is no measure. (A fault of the computer, a full disk for instance: `--forget NAME` takes a check's
results out, and it has to be run again.)

Stable features: passed boxes of all boxes. Beta features: passed boxes of those that were tested.
Also written, for people and programs: board.html and state.json in build/tests/board. No game data is in them.
Exit code 0: nothing is worse than what was kept. 1: something is."""
import argparse
import fnmatch
import functools
import glob
import hashlib
import html
import json
import os
import re
import time

import build
import run

RULES, KEPT = os.path.join(build.HERE, "RULES.md"), os.path.join(build.HERE, "board.json")
FOLDER = os.path.join(build.OUT, "board")
SYSTEMS = ("Mac", "Linux", "Windows", "Android")
SETS = ("engine", "game", "full", "original", "window", "fuzz")
# Where the runs leave their reports: on this computer, and brought back from the others.
REPORTS = ("engine.json", "work*/game.json", "work/full.json", "original/work/original.json", "window/window.json", "fuzz/fuzz.json",
           "*/engine.json", "*/work/game.json")
MEMORY = ("iwram", "ewram", "vram", "pal", "oam", "cycles")


# --- the rules ---------------------------------------------------------------

def rules(path=RULES):
    """[dict(name, label, rule, shown=[(game or "", set, pattern, how many)])]"""
    with open(path, encoding="utf-8") as f:
        text = f.read().split("\n## Features\n")[1]
    out = []
    for part in re.split(r"^### ", text, flags=re.M)[1:]:
        name, _, body = part.partition("\n")
        said = {k: " ".join(v.split()) for k, v in re.findall(r"^- (Label|Rule|Shown by): (.*?)(?=^- |\Z)", body, flags=re.M | re.S)}
        if set(said) != {"Label", "Rule", "Shown by"} or said["Label"] not in ("stable", "beta"):
            raise build.Failed(f"RULES.md: {name} needs Label (stable or beta), Rule and Shown by")
        shown = []
        for item in re.findall(r"`([^`]+)`", said["Shown by"]):
            m = re.fullmatch(r"(?:(tbs|tla) )?(\w+): (.+?)(?: x(\d+))?", item)
            if item == "nothing yet":
                shown.append(("", "", item, 1))
            elif m and m[2] in (*SETS, "same"):
                shown.append((m[1] or "", m[2], m[3], int(m[4] or 1)))
            else:
                raise build.Failed(f"RULES.md: {name} is shown by `{item}`, which is no set and check")
        if not shown:
            raise build.Failed(f"RULES.md: {name} is shown by nothing; write `nothing yet`")
        out.append(dict(name=name.strip(), label=said["Label"], rule=said["Rule"], shown=shown))
    return out


# --- the results ---------------------------------------------------------------

def test_files():
    """{file below scripts/test: hash}. Told in each report, so that a result can be tied to the check that gave it."""
    out = {}
    for folder, _, names in os.walk(build.HERE):
        for n in names:
            if n.endswith((".py", ".c", ".mm", ".txt", ".cpp")):
                path = os.path.join(folder, n)
                with open(path, "rb") as f:
                    out[os.path.relpath(path, build.HERE).replace(os.sep, "/")] = hashlib.sha1(f.read()).hexdigest()
    return out


TESTS = test_files()                                        # as they were when this program started: what it plays with


@functools.lru_cache(maxsize=None)
def helpers(path):
    """That test file and those it imports: the other bugs and the scenes' own helpers, but not the tools that play it."""
    try:
        with open(os.path.join(build.HERE, path), encoding="utf-8") as f:
            words = re.findall(r"^\s*(?:from|import) ([\w.]+)", f.read(), re.M)
    except OSError:
        return path, "game.py"
    more = {w.replace(".", "/") + ".py" for w in words if w.startswith("bugs.") or w in ("scenes", "modes", "seamless", "seeds")}
    return path, *sorted(more), "game.py"


def files_of(what, name):
    """The test files that a row of a report depends on."""
    if what == "engine":
        return ()                                           # its tests are part of the code
    if what == "game":
        words = name.split()
        if words[0] != "bug":
            return "scenes.py", "modes.py", "seeds.py", "seamless.py", "game.py"
        words = words[3:] if words[1:3] == ["lost", "age"] else words[1:]
        return helpers("bugs/" + "_".join(words[:-1]) + ".py")
    return {"full": (f"full/{name.split(':')[0]}.py", "full/checkpoints.py", "game.py"), "window": ("window.py", "hands.py", "hands.mm", "game.py"),
            "original": ("original/jobs.py", "original/lockstep.py", "original/console.c", "original/emulator.py", "original/tla-opening.txt", "game.py",
                         *(("original/transfer.py", "seamless.py") if " transfer " in name else ())),
            "fuzz": ("fuzz.py", "game.py")}[what]


def system(text):
    word = text.split()[0].capitalize() if text else ""
    return {"Darwin": "Mac"}.get(word, word)


def path_of(code):
    return os.path.join(FOLDER, f"results-{code[:12]}.json")


def load(path, other):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return other


def write(path, what):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(what, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(path + ".new", path)


def add(store, report):
    """One report's rows into the results of its code: {"set|system|check": {ok, detail, runs, checks, marks}}."""
    what, where, files = report["what"], system(report["system"]), report["tests"]
    for row in report["rows"]:
        if row.get("skipped"):
            continue
        mine = {f: files.get(f, "") for f in files_of(what, row["name"])}
        key = f"{what}|{where}|{row['name']}"
        old = store.get(key)
        if not old or old["tests"] != mine:
            old = store[key] = dict(ok=True, detail="", runs=0, failed=0, tests=mine, marks={})
        old["runs"] += 1
        old["when"] = report.get("when", "")
        if not row["ok"] or row.get("known"):
            old["failed"] += 1
            old["ok"], old["detail"] = False, old["detail"] or str(row.get("detail", "")).split("\n")[0][:300] or "failed"
            continue
        for label, state in row.get("marks", []):
            was = old["marks"].setdefault(label, state)
            off = [k for k in was if k in state and was[k] != state[k]]
            if off:
                old["ok"] = False
                old["detail"] = old["detail"] or f"varies: two runs were not the same at '{label}' ({', '.join(off)})"


def collect():
    """Takes in every report that is new. Called after each run of run.py."""
    seen, stores = load(os.path.join(FOLDER, "seen.json"), []), {}
    paths = sorted({p for pattern in REPORTS for p in glob.glob(os.path.join(build.OUT, pattern))}, key=os.path.getmtime)
    for path in paths:
        with open(path, "rb") as f:
            key = hashlib.sha1(f.read()).hexdigest()
        report = load(path, {})
        if key in seen or not isinstance(report, dict) or not {"what", "code", "tests", "system", "rows"} <= set(report) or report.get("other_program") or report.get("quick"):
            continue
        code = report["code"]
        add(stores.setdefault(code, load(path_of(code), {})), report)
        seen.append(key)
    for code, store in stores.items():
        write(path_of(code), store)
    if stores:
        write(os.path.join(FOLDER, "seen.json"), seen[-2000:])


# --- the boxes ---------------------------------------------------------------

def plain(what, name):
    """(game or "" for both, the name RULES.md uses) of a report's row."""
    if what == "game":
        words = name.split()
        words = words[1:] if words[0] == "bug" else words
        return ("tla", " ".join(words[2:])) if words[:2] == ["lost", "age"] else ("tbs", " ".join(words))
    if what == "full":
        return "tbs", name
    if what == "engine":
        return "", name
    which, _, rest = name.partition(" ")
    return which, rest


def alike(rows, which, where):
    """Is the memory in `game` the same here as elsewhere? (word, detail). The first system that has a moment is the measure."""
    all_ = {}
    for (what, s, game_, name), r in rows.items():
        if what == "game" and game_ == which:
            for label, state in r["marks"].items():
                all_.setdefault((name, label), {})[s] = {k: state[k] for k in MEMORY if k in state}
    shared = {k: v for k, v in all_.items() if where in v and len(v) > 1}
    for (name, label), v in sorted(shared.items()):
        first = next(s for s in SYSTEMS if s in v)
        off = [k for k in v[first] if v[first][k] != v[where].get(k)]
        if off:
            return "fail", f"{name}, {label}: {', '.join(off)} not as on {first}"
    return ("pass", "") if len(shared) >= 40 else ("untested", f"{len(shared)} moments to compare with another system, 40 are asked for")


def box(feature, which, where, rows):
    """(pass, fail or untested; what is wrong or missing; the checks that were counted)"""
    bad, missing, used = [], [], []
    for game_, what, pattern, least in feature["shown"]:
        if game_ and game_ != which:
            continue
        if not what:
            missing.append("no test yet")
            continue
        if what == "same":
            word, detail = alike(rows, which, where)
            (bad if word == "fail" else missing if word == "untested" else []).append(detail)
            continue
        hits = {name: r for (w, s, g, name), r in rows.items() if w == what and s == where and g in ("", which) and fnmatch.fnmatchcase(name, pattern)}
        bad += [f"{what}: {name}: {r['detail']}" for name, r in sorted(hits.items()) if not r["ok"]]
        used += [f"{what}: {name}" for name in sorted(hits)]
        if len(hits) < least:
            missing.append(f"{what}: {pattern}" + (f" ({len(hits)} of {least})" if least > 1 else ""))
    return dict(state="fail" if bad else "untested" if missing or not used and not any(s[1] == "same" for s in feature["shown"]) else "pass",
                failed=bad, missing=missing, checks=used)


def valid(store, files):
    """{(set, system, game, name): result} of the results whose test files are as they were then."""
    out = {}
    for key, r in store.items():
        what, where, name = key.split("|", 2)
        if all(files.get(f) == h for f, h in r["tests"].items()):
            out[(what, where, *plain(what, name))] = r
    return out


def boxes_of(features, rows):
    return [dict(feature=f["name"], label=f["label"], game=which, system=where, **box(f, which, where, rows))
            for f in features for where in SYSTEMS for which in run.NAMES]


def now():
    """The whole state, as written to state.json."""
    collect()
    code, features, about = run.code(), rules(), run.about({})
    rows = valid(load(path_of(code), {}), test_files())
    boxes = boxes_of(features, rows)
    stable, beta = ([b["state"] for b in boxes if b["label"] == w] for w in ("stable", "beta"))
    score = dict(stable=dict(passed=stable.count("pass"), failed=stable.count("fail"), untested=stable.count("untested"), of=len(stable)),
                 beta=dict(passed=beta.count("pass"), failed=beta.count("fail"), untested=beta.count("untested"), of=beta.count("pass") + beta.count("fail")))
    return dict(format=1, code=code, commit=about["commit"], changed=about["changed"], made=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), score=score,
                features=[dict(name=f["name"], label=f["label"], rule=f["rule"]) for f in features], games=run.NAMES, systems=SYSTEMS, boxes=boxes,
                checks=[dict(set=k[0], system=k[1], game=k[2], name=k[3], ok=r["ok"], detail=r["detail"], runs=r["runs"], failed=r["failed"], when=r["when"])
                        for k, r in sorted(rows.items())])


# --- what was kept ---------------------------------------------------------------

def items(feature):
    return sorted(" ".join(map(str, s)) for s in feature["shown"] if s[1])


def worse(state, old, agreed, features, files):
    """What stands in the way of keeping: (worse, not yet played with this code)."""
    bad, waiting = [], []
    here = {(b["feature"], b["game"], b["system"]): b for b in state["boxes"]}
    for key in old.get("passed", []):
        b = here.get(tuple(key.split("|")))
        if not b:
            bad.append(f"{key} was kept and is no longer in RULES.md")
        elif b["state"] == "fail":
            bad.append(f"{key} passed when it was kept: {b['failed'][0]}")
        elif b["state"] == "untested":
            waiting.append(key)
    features = {f["name"]: f for f in features}
    for name, was in old.get("features", {}).items():
        f = features.get(name)
        if name in agreed:
            continue
        if not f:
            bad.append(f"{name} was a feature and is gone")
        else:
            if f["label"] != was["label"]:
                bad.append(f"{name} was {was['label']} and is {f['label']} now")
            bad += [f"{name} no longer asks for `{gone}`" for gone in was["shown"] if gone not in items(f)]
    bad += [f"scripts/test/{f} " + ("changed" if f in files else "is gone") for f, h in old.get("tests", {}).items() if files.get(f) != h and f not in agreed]
    return bad, waiting


def keep(state, agreed):
    counted = {(c.split(": ")[0], c.split(": ", 1)[1], b["system"], b["game"]) for b in state["boxes"] if b["state"] == "pass" for c in b["checks"]}
    files, used = test_files(), set()
    for name in load(path_of(state["code"]), {}):
        what, where, row = name.split("|", 2)
        game_, short = plain(what, row)
        if any((what, short, where, g) in counted for g in ([game_] if game_ else run.NAMES)):
            used |= set(files_of(what, row))
    old = load(KEPT, {})
    write(KEPT, dict(code=state["code"], score=state["score"], passed=sorted("|".join((b["feature"], b["game"], b["system"])) for b in state["boxes"] if b["state"] == "pass"),
                     features={f["name"]: dict(label=f["label"], shown=items(f)) for f in rules()}, tests={f: files[f] for f in sorted(used)},
                     agreed=old.get("agreed", []) + ([dict(names=sorted(agreed), code=state["code"])] if agreed else [])))


# --- showing it ---------------------------------------------------------------

MARK = {"pass": "✓", "fail": "✗", "untested": "·"}


def table(state, more):
    out, width = [], max(len(f["name"]) for f in state["features"]) + 2
    at = {(b["feature"], b["system"], b["game"]): b for b in state["boxes"]}
    for label in ("stable", "beta"):
        out += ["", label.upper().ljust(width) + "".join(s.ljust(12) for s in SYSTEMS), " " * width + "tbs tla     " * len(SYSTEMS)]
        for f in state["features"]:
            if f["label"] == label:
                out.append(f["name"].ljust(width) + "".join(f" {MARK[at[f['name'], s, 'tbs']['state']]}   {MARK[at[f['name'], s, 'tla']['state']]}      " for s in SYSTEMS).rstrip())
    out.append("")
    seen = set()
    for b in state["boxes"]:
        for text in b["failed"]:
            if (text, b["system"], b["game"]) not in seen:
                seen.add((text, b["system"], b["game"]))
                out.append(f"FAIL {b['system']}, {run.NAMES[b['game']]}: {text}")
    if more:
        lacks = {}
        for b in state["boxes"]:
            for text in b["missing"]:
                lacks.setdefault((b["feature"], text), []).append(f"{b['system']} {b['game']}")
        out += [f"untested {f}: {text}: " + ("everywhere" if len(where) == len(SYSTEMS) * len(run.NAMES) else ", ".join(where)) for (f, text), where in lacks.items()]
    return "\n".join(out)


def said(score):
    s, b = score["stable"], score["beta"]
    return (f"stable: {s['passed']} of {s['of']} boxes pass, {s['failed']} fail, {s['untested']} untested; "
            f"beta: {b['passed']} of {b['of']} tested boxes pass, {b['untested']} untested")


def page(state):
    e, at = html.escape, {(b["feature"], b["system"], b["game"]): b for b in state["boxes"]}
    s, b = state["score"]["stable"], state["score"]["beta"]
    out = ["""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Scoreboard</title><style>
:root{color-scheme:light dark;--line:light-dark(#d8d8d8,#3c3c3c);--pass:light-dark(#1a7f37,#57c878);--fail:light-dark(#c4231c,#ff7b72);--soft:light-dark(#666,#a0a0a0)}
body{font:15px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}h1{font-size:1.5rem;margin:0}h2{font-size:1.1rem;margin:2rem 0 .25rem}
p{margin:.25rem 0}.soft{color:var(--soft)}.wide{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid var(--line);padding:.4rem .5rem;text-align:left;vertical-align:top}
th{font-weight:600}td.b{text-align:center;white-space:nowrap}th.b{text-align:center}.pass{color:var(--pass)}.fail{color:var(--fail);font-weight:600}.untested{color:var(--soft)}
summary{cursor:pointer}details p{max-width:36rem}li{overflow-wrap:anywhere}</style>""",
           f"<h1>{s['passed']} of {s['of']} stable boxes pass</h1><p>{s['failed']} fail, {s['untested']} are untested and count against the score. "
           f"Beta, scored apart: {b['passed']} of {b['of']} tested boxes pass, {b['untested']} are untested.</p>"
           f"<p class=soft>Code {e(state['commit'][:10])}{' with uncommitted changes' if state['changed'] else ''}, {e(state['made'].replace('T', ' ').replace('Z', ' UTC'))}</p>"]
    for label in ("stable", "beta"):
        out.append(f"<h2>{label.capitalize()}</h2><div class=wide><table><tr><th rowspan=2>Feature</th>" + "".join(f"<th class=b colspan=2>{x}</th>" for x in SYSTEMS) + "</tr><tr>"
                   + "".join(f'<th class=b title="{e(n)}">{w.upper()}</th>' for _ in SYSTEMS for w, n in run.NAMES.items()) + "</tr>")
        for f in state["features"]:
            if f["label"] != label:
                continue
            out.append(f"<tr><td><details><summary>{e(f['name'])}</summary><p>{e(f['rule'])}</p></details></td>")
            for x in SYSTEMS:
                for w in run.NAMES:
                    b = at[f["name"], x, w]
                    tip = "; ".join(b["failed"][:3] or b["missing"][:6]) or f"{len(b['checks'])} checks passed"
                    out.append(f'<td class="b {b["state"]}" title="{e(tip)}">{b["state"]}</td>')
            out.append("</tr>")
        out.append("</table></div>")
    fails = list(dict.fromkeys(f"{b['system']}, {run.NAMES[b['game']]}: {t}" for b in state["boxes"] for t in b["failed"]))
    if fails:
        out.append("<h2>What fails</h2><ul>" + "".join(f"<li>{e(t)}</li>" for t in fails) + "</ul>")
    return "".join(out) + "<p class=soft>TBS: The Broken Seal. TLA: The Lost Age. Made by <code>run.py board</code> from the tests' own reports.</p></html>\n"


def main(argv):
    ap = argparse.ArgumentParser(prog="run.py board", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--agreed", action="append", default=[], metavar="NAME")
    ap.add_argument("--forget", action="append", default=[], metavar="NAME")
    a = ap.parse_args(argv)
    if a.forget:
        collect()
        path = path_of(run.code())
        store = load(path, {})
        gone = [k for k in store if k.split("|", 2)[2] in a.forget]
        write(path, {k: v for k, v in store.items() if k not in gone})
        print("Forgotten, to be run again: " + (", ".join(gone) or "nothing has that name"))
    state, old = now(), load(KEPT, {})
    write(os.path.join(FOLDER, "state.json"), state)
    with open(os.path.join(FOLDER, "board.html"), "w", encoding="utf-8") as f:
        f.write(page(state))
    print(table(state, a.all))
    bad, waiting = worse(state, old, set(a.agreed), rules(), test_files())
    for text in bad:
        print("WORSE  " + text)
    if waiting:
        print(f"{len(waiting)} boxes that passed when they were kept have not been played with this code and these checks yet")
    print("SCORE  " + said(state["score"]) + (f"\nkept   {said(old['score'])}" if old else ""))
    print(f"Page: {os.path.join(FOLDER, 'board.html')}")
    if a.keep:
        if bad or waiting:
            print("NOT KEPT")
            return 1
        keep(state, set(a.agreed))
        print("KEPT in scripts/test/board.json: commit it with the change")
    return int(bool(bad))
