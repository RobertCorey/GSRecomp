"""Plays a game step by step from the command line; the game waits between commands. For exploring, for reproducing a
bug, and for turning what was done into a test.

  run.py play start [tbs|tla] [--view 480x320] [--opening] [--new-build]     New Game, on the world map
  run.py play start --from TEST|FILE.st     where a failed check ended, or a savestate; --copy 2 for its second game
  run.py play press "U*80 .*200 SE A"       hold UP 80 frames, wait 200, tap SELECT, tap A. Keys: A B SE ST U D L R LB RB
  run.py play until battle|menu|free|busy KEYS     repeat the presses until then (battle: walk about with "D*60 U*60")
  run.py play look                          the picture and the facts again
  run.py play warp ROOM [ENTRANCE]          crafted: enter a room by the game's own scene code
  run.py play strengthen | fight            crafted: a party that cannot lose; attack until the battle is over
  run.py play read ADDRESS [COUNT]          bytes, as hex      run.py play write ADDRESS HEX      crafted
  run.py play find VALUE | narrow VALUE     addresses in work memory that hold a number; then those that hold the next
  run.py play state FILE | load FILE        make or load a savestate
  run.py play where                         the function the game is in, and its registers
  run.py play test NAME                     writes bugs/NAME.py from what was done since start
  run.py play stop

Each command prints the facts and the path of a picture. Presses are exact: the same ones always lead to the same game."""
import json
import os
import signal
import socket
import struct
import subprocess
import time

import build
import game

FOLDER = os.path.join(build.OUT, "play")
SESSION = os.path.join(FOLDER, "session.json")
CLASSES = {"tbs": game.Game, "tla": game.LostAge}


class Process:
    """The game as an earlier command started it."""
    def __init__(self, pid): self.pid = pid
    def poll(self): return None if alive(self.pid) else 0
    def kill(self): stop_pid(self.pid)
    def wait(self, *_): pass


def alive(pid):
    """Does this number still belong to a program that `play start` started? Numbers are given out again."""
    command = ["tasklist", "/NH", "/FI", f"PID eq {pid}"] if build.WINDOWS else ["ps", "-p", str(pid), "-o", "stat=,command="]
    try:
        text = subprocess.run(command, capture_output=True, text=True, errors="replace").stdout.strip()
    except OSError:
        return False
    return any(n in text for n in ("GoldenSunRecomp", "TLARecomp", "Xvfb")) and not text.startswith("Z")


def stop_pid(pid):
    if pid and alive(pid):
        try:
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass


def attach(s):
    """The game of the session, over a new connection."""
    g = object.__new__(CLASSES[s["game"]])
    g.view, g.save, g.steps, g.dir, g.log_path = s["view"], None, [], s["dir"], s["log"]
    g.p, g.timed_out, g.timer, g.last = Process(s["pid"]), False, None, None
    g.pace = dict(frames=0, seconds=0.0, late=0, longest=0.0)
    try:
        g.s = socket.create_connection(("127.0.0.1", s["port"]), timeout=game.LIMIT)
    except OSError:
        raise SystemExit(f"The game is gone. Its last words:\n{g.log()[-800:]}\nBegin again with: run.py play start")
    g.f = g.s.makefile("r")
    return g


def say(g, s):
    s["looks"] += 1
    path = os.path.join(FOLDER, f"look-{s['looks']:03d}.png")
    game.png(path, *g.picture())
    for k, v in g.facts().items():
        print(f"{k}: {v}")
    for line in g.complaints():
        print(f"the game complains: {line}")
    print(f"picture: {path}")


def start(argv):
    import argparse
    import shutil
    import run
    ap = argparse.ArgumentParser(prog="run.py play start")
    ap.add_argument("game", nargs="?", choices=("tbs", "tla"))
    ap.add_argument("--view", default="240x160")
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--exe")
    ap.add_argument("--opening", action="store_true", help="with the prologue")
    ap.add_argument("--new-build", action="store_true", help="build first; otherwise the last build of the tests is used")
    ap.add_argument("--from", dest="source")
    ap.add_argument("--copy", default="")
    ap.add_argument("--work", default=os.path.join(build.OUT, "work"))
    a = ap.parse_args(argv)
    stop([])
    state, told, which, view = None, "", a.game, a.view
    if a.source:
        state = os.path.abspath(a.source)
        if not os.path.isfile(state):
            folder = os.path.join(a.work, "out", game.plain(a.source))
            copies = sorted(n for n in os.listdir(folder) if n.isdigit()) if os.path.isdir(folder) else []
            if not copies:
                print(f"No failed check of that name in {a.work}/out, and no such file.")
                return 3
            folder = os.path.join(folder, a.copy or copies[-1])
            with open(folder + "/steps.json") as f:
                note = json.load(f)
            which, view, state = note["game"], note["view"], folder + "/state.st"
            told = f"from the end of '{a.source}', game {os.path.basename(folder)} of {len(copies)}"
            if not os.path.exists(state):
                print(f"That game had stopped or frozen, so there is no savestate. Its presses and log are in {folder}")
                return 3
    which = which or "tbs"
    rom = run.roms(a.rom).get(which)
    if not rom:
        print(f"No ROM of {run.NAMES[which]} found: --rom FILE")
        return 3
    exe = a.exe or os.path.join(build.OUT if which == "tbs" else os.path.join(build.LOST_AGE, "build", "tests"), "game",
                                ("GoldenSunRecomp" if which == "tbs" else "TLARecomp") + build.EXE)
    if a.new_build or not os.path.exists(exe):
        held = build.lock()                                 # noqa: F841
        exe = build.game(which, rom)
    shutil.rmtree(FOLDER, ignore_errors=True)
    os.makedirs(FOLDER)
    game.WORK = FOLDER
    os.makedirs(FOLDER + "/run")
    game.use(which, exe, rom)
    display = game.screen(keep=True)
    g = CLASSES[which](view, detached=True)
    s = dict(game=which, view=view, port=g.port, pid=g.p.pid, display=display.pid if display else None, dir=g.dir,
             log=g.log_path, looks=0, done=[])
    write(s)
    if state:
        g.run(30)
        g.load(state)
        g.run(1)
        s["done"].append(["load", state])
    else:
        g.new_game(skip_opening=not a.opening)
        s["done"].append(["new game", not a.opening])
    if told:
        print(told)
    s["facts"] = {k: str(v) for k, v in g.facts().items()}
    say(g, s)
    write(s)
    return 0


def write(s):
    with open(SESSION, "w") as f:
        json.dump(s, f, indent=1)


def stop(_):
    try:
        with open(SESSION) as f:
            s = json.load(f)
    except (OSError, ValueError):
        return 0
    if alive(s["pid"]):
        try:
            with socket.create_connection(("127.0.0.1", s["port"]), timeout=2) as c:
                c.sendall(b'{"cmd":"quit"}\n')
                c.recv(100)
        except OSError:
            pass
        for _ in range(30):
            if not alive(s["pid"]):
                break
            time.sleep(0.1)
        stop_pid(s["pid"])                                  # frozen
    stop_pid(s.get("display"))
    os.remove(SESSION)
    return 0


def find(g, value, among=None):
    size, form = (2, "<H") if 0 <= value < 65536 else (4, "<I")
    memory = {0x02000000: g.read(0x02000000, 0x40000), 0x03000000: g.read(0x03000000, 0x8000)}
    want, out = struct.pack(form, value), []
    if among is not None:
        return [a for a in among if memory[a & 0xFF000000][(o := a & 0xFFFFFF):o + size] == want]
    for base, m in memory.items():
        i = m.find(want)
        while i >= 0:
            if i % size == 0:
                out.append(base + i)
            i = m.find(want, i + 1)
    return out


def as_test(name, s):
    path = os.path.join(build.HERE, "bugs", name + ".py")
    if not name.isidentifier() or os.path.exists(path):
        print(f"{path} exists already" if name and os.path.exists(path) else f"{name or 'NAME'}: letters, digits and _ only")
        return 3
    lines = []
    for verb, *args in s["done"]:
        lines.append({"new game": lambda skip: f"g.new_game(skip_opening={skip})",
                      "press": lambda keys: f'g.keys("{keys}")',
                      "until": lambda mode, keys: f'g.reach("{mode}", "{keys}")',
                      "warp": lambda room, entrance: f"g.warp({room}, {entrance})\n        g.run(300)",
                      "write": lambda a, d: f'g.poke([(0x{a:08X}, bytes.fromhex("{d}"))])',
                      "strengthen": lambda: "g.strengthen()", "fight": lambda: "g.fight()",
                      "load": lambda p: "raise RuntimeError('began from a savestate, which cannot be shared: play here from New Game')",
                      }[verb](*args))
    text = f'''"""TODO: what a player saw, and why."""
from game import {CLASSES[s["game"]].__name__}

GAMES, VIEWS = ({CLASSES[s["game"]].__name__},), ("{s["view"]}",)


def check(G, view, mark):
    with G(view) as g:
        {(chr(10) + " " * 8).join(lines)}
        wrong = g.complaints()
        # TODO: ask what must be true here, so that it fails with the bug. Now the game says:
        # {str({k: v for k, v in s["facts"].items()})[:400]}
        return wrong
'''
    with open(path, "w") as f:
        f.write(text)
    print(f"Wrote {path}. Say in it what must be true, then: run.py game --only \"{name.replace('_', ' ')}\"")
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    verb, args = argv[0], argv[1:]
    if verb == "start":
        return start(args)
    if verb == "stop":
        return stop(args)
    if not os.path.exists(SESSION):
        print("Nothing is being played. Begin with: run.py play start")
        return 3
    with open(SESSION) as f:
        s = json.load(f)
    if verb == "test":
        return as_test(args[0] if args else "", s)
    g = attach(s)
    try:
        if verb == "press":
            g.keys(" ".join(args))
            s["done"].append(["press", " ".join(args)])
        elif verb == "until":
            if not g.reach(args[0], " ".join(args[1:]) or ".*30"):
                print(f"not {args[0]} after a long time")
            s["done"].append(["until", args[0], " ".join(args[1:]) or ".*30"])
        elif verb == "warp":
            room, entrance = int(args[0], 0), int(args[1], 0) if len(args) > 1 else 1
            g.warp(room, entrance)
            g.run(300)
            s["done"].append(["warp", room, entrance])
        elif verb in ("strengthen", "fight"):
            print(f"{verb}: {getattr(g, verb)() or 'done'}")
            s["done"].append([verb])
        elif verb == "write":
            g.poke([(int(args[0], 16), bytes.fromhex("".join(args[1:])))])
            s["done"].append(["write", int(args[0], 16), "".join(args[1:])])
        elif verb == "load":
            g.load(os.path.abspath(args[0]))
            g.run(1)
            s["done"].append(["load", os.path.abspath(args[0])])
        elif verb == "state":
            g.store(os.path.abspath(args[0]))
            print(f"savestate: {os.path.abspath(args[0])} (it holds game data: do not share it)")
            return 0
        elif verb == "read":
            a, n = int(args[0], 16), int(args[1], 0) if len(args) > 1 else 16
            for i in range(0, n, 16):
                print(f"{a + i:08X}: {g.read(a + i, min(16, n - i)).hex(' ')}")
            return 0
        elif verb in ("find", "narrow"):
            s["found"] = find(g, int(args[0], 0), s.get("found") if verb == "narrow" else None)
            print(f"{len(s['found'])} addresses: " + " ".join(f"{a:08X}" for a in s["found"][:40]))
            write(s)
            return 0
        elif verb == "where":
            r = g.c(cmd="registers")
            print(json.dumps({k: f"{v:08X}" if isinstance(v, int) else v for k, v in r.items() if k != "ok"}))
            pc = r.get("pc", r.get("r15", 0))
            print(json.dumps(g.c(cmd="symbol", addr=pc)) if isinstance(pc, int) else "")
            return 0
        elif verb != "look":
            print(__doc__)
            return 3
        s["facts"] = {k: str(v) for k, v in g.facts().items()}
        say(g, s)
    except (IndexError, ValueError) as e:
        print(f"{verb}: {e}\n\n{__doc__}")
        return 3
    except RuntimeError as e:
        print(f"FAIL {e}")
        return 1
    finally:
        write(s)
    return 0
