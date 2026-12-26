"""Does the scoreboard notice? Made-up reports, no ROM; run with `run.py engine`. A box may be green only when all it asks for was
played with this code and these checks and passed every time."""
import copy
import fnmatch

import board
import run


def report(rows, system="Darwin arm64", what="game", tests=None):
    return dict(what=what, system=system, tests=board.TESTS if tests is None else tests, rows=rows)


def row(name, ok=True, memory="1", **more):
    return dict(name=name, ok=ok, detail="" if ok else "it is wrong", marks=[["end", dict(iwram=memory, cycles=5)]], **more)


def wrong():
    """What the scoreboard does not notice, best nothing."""
    out, tests = [], board.TESTS
    asks = [dict(name="Saves", label="stable", rule="", shown=[("", "game", "save", 1), ("tbs", "game", "travel *", 2)])]
    good = [row("save"), row("travel 360x240"), row("travel 480x320"), row("lost age save")]

    def states(*reports, features=asks, files=tests):
        store = {}
        for r in reports:
            board.add(store, r)
        return {(b["system"], b["game"]): b for b in board.boxes_of(features, board.valid(store, files))}

    def want(what, box, state):
        if box["state"] != state:
            out.append(f"{what}: the box says {box['state']}, not {state}")

    want("everything passed", states(report(good))["Mac", "tbs"], "pass")
    want("the other game passed", states(report(good))["Mac", "tla"], "pass")
    want("played on another system only", states(report(good))["Linux", "tbs"], "untested")
    want("one check was not played", states(report(good[:2]))["Mac", "tbs"], "untested")
    want("one check was skipped", states(report([*good[:2], row("travel 480x320", skipped=True)]))["Mac", "tbs"], "untested")
    want("a known bug", states(report([*good[:2], row("travel 480x320", ok=False, known=True)]))["Mac", "tbs"], "fail")
    bad = report([row("save", ok=False), *good[1:]])
    want("failed first, passed when run again", states(bad, report(good))["Mac", "tbs"], "fail")
    want("passed first, failed when run again", states(report(good), bad)["Mac", "tbs"], "fail")
    want("passed twice, not in the same way", states(report(good), report([row("save", memory="2")]))["Mac", "tbs"], "fail")
    want("a check that changed since", states(report(good), files=dict(tests, **{"scenes.py": "other"}))["Mac", "tbs"], "untested")
    want("a check that failed and was corrected", states(report([row("save", ok=False)], tests=dict(tests, **{"scenes.py": "old"})), report(good))["Mac", "tbs"], "pass")
    want("nothing asked for yet", states(report(good), features=[dict(asks[0], shown=[*asks[0]["shown"], ("", "", "nothing yet", 1)])])["Mac", "tbs"], "untested")

    same = [dict(name="Same", label="stable", rule="", shown=[("", "same", "game", 1)])]
    many = [dict(row("travel 360x240"), marks=[[str(i), dict(iwram="1", cycles=i)] for i in range(50)])]
    other = copy.deepcopy(many)
    other[0]["marks"][49][1]["cycles"] = 0
    want("two systems alike", states(report(many), report(many, "Linux aarch64"), features=same)["Linux", "tbs"], "pass")
    want("two systems not alike", states(report(many), report(other, "Linux aarch64"), features=same)["Linux", "tbs"], "fail")
    want("nothing to compare with", states(report(many), features=same)["Mac", "tbs"], "untested")

    store = {}
    board.add(store, report(good))
    kept = dict(passed=["Saves|tbs|Mac"], features={"Saves": dict(label="stable", shown=board.items(asks[0]))}, tests={"scenes.py": tests["scenes.py"]})

    def refused(what, features=asks, files=tests, rows=good, agreed=(), expect=True):
        store = {}
        board.add(store, report(rows, tests=files))
        state = dict(boxes=board.boxes_of(features, board.valid(store, files)))
        if any(board.worse(state, kept, set(agreed), features, files)) != expect:
            out.append(f"{what}: " + ("would be kept" if expect else "is refused"))
    refused("nothing changed", expect=False)
    refused("a box fails", rows=[row("save", ok=False), *good[1:]])
    refused("a box was not played", rows=good[1:])
    refused("a rule asks for less", features=[dict(asks[0], shown=asks[0]["shown"][:1])])
    refused("a stable feature became beta", features=[dict(asks[0], label="beta")])
    refused("a feature is gone", features=[])
    changed = dict(tests, **{"scenes.py": "other"})
    refused("a test file changed", files=changed)
    refused("a test file changed, and somebody looked", files=changed, agreed=["scenes.py"], expect=False)
    names = [board.plain("game", c[0]) for which in run.NAMES for c in run.cases_of(which)]
    for f in board.rules():                                 # a name that no check has can never pass
        for game_, what, pattern, least in f["shown"]:
            for which in ([game_] if game_ else run.NAMES) if what == "game" else ():
                n = sum(w == which and fnmatch.fnmatchcase(name, pattern) for w, name in names)
                if n < least:
                    out.append(f"RULES.md, {f['name']}: `{pattern}` x{least} is asked for, {run.NAMES[which]} has {n}")
    return out


if __name__ == "__main__":
    print("\n".join(wrong()) or "The scoreboard notices everything it was tried with.")
