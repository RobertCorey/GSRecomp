"""Drives a game over its debug connection: presses buttons, reads its memory, takes its picture. Game is The Broken
Seal, LostAge is The Lost Age.

No window, no sound and no waiting: a second of play takes a few milliseconds, and the same presses give the same game
every time. Everything is written to a work folder; no real save, setting or log is touched."""
import atexit
import copy
import functools
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

import build

EXE, ROM, WORK = {}, {}, ""                             # set by setup() and use(); the first two by game, "tbs" or "tla"
KEYS = dict(A=1, B=2, SE=4, ST=8, R=16, L=32, U=64, D=128, RB=256, LB=512)
BATTLE, WORLD = 0x1FE, 2
LIMIT = int(os.environ.get("GSR_TEST_LIMIT", 300))          # seconds a game may take over one answer
# 0: as fast as it can. 1: at the console's own speed, 59.73 frames a second, as a player sees it; 2: twice that.
SPEED = float(os.environ.get("GSR_TEST_SPEED") or 0)
FRAME = 280896 / 16777216                                # seconds
running = set()                                         # every copy, so that none outlives the tests
ours = threading.local()                                 # .started: the copies this thread's test has started; .boots: it always plays from power-on
QUICK = False                                           # new games go on from a savestate that this same run made (`quick` below)
starts, making = {}, threading.Lock()                   # {(game, view): Start}


@atexit.register
def stop_all():
    for p in list(running):
        p.kill()


SETTLE = 60                                              # frames: after a load there is no picture until the next, and that one can still differ


class Start:
    """The moment SETTLE frames before New Game is done, once for a game and view in each run: never kept, so it always comes from the build under test."""
    def __init__(self):
        self.lock, self.path, self.steps = threading.Lock(), None, None


def quick(new_game):
    """With QUICK, a new game with the opening skipped is played once for each game and view, and its savestate loaded by all others.
    A copy with a save, options or settings of its own always boots, and so does one that has already been told something."""
    @functools.wraps(new_game)
    def begin(self, skip_opening=True):
        given = self.given
        if not QUICK or not skip_opening or getattr(ours, "boots", False) or self.steps or any(given[k] for k in ("save", "env", "args", "options")):
            new_game(self, skip_opening)
            return self.run(SETTLE)
        with making:
            start = starts.setdefault((self.which, self.view), Start())
        with start.lock:
            if not start.path:                              # by a copy of its own, so that all who load it are alike
                counted = ours.__dict__.pop("started", None)
                try:
                    with type(self)(self.view) as g:
                        new_game(g, True)
                        path = os.path.join(WORK, "run", f"start-{self.which}-{self.view}.st")
                        g.quiet = True
                        g.store(path)
                        if g.complaints():
                            raise RuntimeError(f"on the way to a new game: {g.complaints()}")
                    start.path, start.steps = path, g.steps
                    shutil.rmtree(g.dir, ignore_errors=True)
                finally:
                    if counted is not None:
                        ours.started = counted
        self.quiet = True
        self.load(start.path)
        self.quiet = False
        self.steps = copy.deepcopy(start.steps)             # what led here, for whoever plays it again
        self.run(SETTLE)
    return begin


def use(which, exe, rom):
    EXE[which], ROM[which] = os.path.abspath(exe), os.path.abspath(rom)


def which_game(rom):
    """tbs or tla, by the code in the ROM's header; None for anything else."""
    try:
        with open(rom, "rb") as f:
            return {b"AGS": "tbs", b"AGF": "tla"}.get(f.read(0xB0)[0xAC:0xAF])
    except OSError:
        return None


def setup(work):
    global WORK
    WORK = os.path.abspath(work)
    mark = os.path.join(WORK, "gsrecomp-test-work")
    if not os.path.exists(mark):
        if any(os.path.exists(os.path.join(WORK, d)) for d in ("run", "out")) and not WORK.startswith(build.OUT + os.sep):
            raise build.Unable(f"{WORK} holds a folder `run` or `out` that these tests did not make, and would empty: name another --work")
        os.makedirs(WORK, exist_ok=True)
        open(mark, "w").close()
    for d in ("run", "out"):                                # the last run's saves and pictures go
        shutil.rmtree(os.path.join(WORK, d), ignore_errors=True)
        os.makedirs(os.path.join(WORK, d), exist_ok=True)


def screen(keep=False):
    """Linux without a screen: a virtual one, with software drawing, for the graphics card's part. Returns its process."""
    if sys.platform != "linux" or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or not shutil.which("Xvfb"):
        return None
    ours_, theirs = os.pipe()
    p = subprocess.Popen(["Xvfb", "-displayfd", str(theirs), "-screen", "0", "1280x1024x24", "-nolisten", "tcp"], pass_fds=[theirs],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    os.close(theirs)
    with os.fdopen(ours_) as f:
        os.environ["DISPLAY"] = ":" + f.readline().strip()
    if not keep:
        running.add(p)
    return p


def display():
    """The X display's edges: left, top, right, bottom."""
    import ctypes
    x = ctypes.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    d = ctypes.c_void_p(x.XOpenDisplay(None))
    size = 0, 0, x.XDisplayWidth(d, 0), x.XDisplayHeight(d, 0)
    x.XCloseDisplay(d)
    return size


def remove(path):
    for _ in range(100):
        try:
            return os.remove(path)
        except PermissionError:                             # Windows lets go of a library a moment after the game ended
            time.sleep(0.1)
    os.remove(path)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def plain(name):
    return re.sub(r"[^\w.-]+", "-", name)


def png(path, w, h, rgb):
    rows = b"".join(b"\0" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    def part(t, b): return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))


class Game:
    which, quiet = "tbs", False                             # quiet: do not note savestates in .steps
    MAP = GO = 0x02000400                                   # the room the party is in; where to write room and entrance
    PARTY, UNITS, COINS, FLAGS = 0x02000438, 0x02000500, 0x02000250, 0x02000040
    FOES = 0x03001F28                                       # pointer to the enemies' records
    FIELD, HERO, LEAVE = 0x03001EBC, 0x14, 0x170            # pointer to the field's own data; in it the hero, and 999 leaves

    def __init__(self, view="240x160", save=None, env=None, args=(), exe=None, detached=False, options=None):
        w, h = view.split("x")
        self.view, self.save, self.steps = view, save, []    # .steps: all it was told to do, to do it again
        self.marked = True                                  # its memory at the end can be compared with another run's
        self.given = dict(view=view, save=save, env=env, args=args, options=options)
        self.dir = tempfile.mkdtemp(dir=os.path.join(WORK, "run"))
        self.save_path = os.path.join(self.dir, "game.sav")
        if save:
            ends = [e for e in ("", "4-9") if os.path.exists(save + e)]     # files 1 to 3; files 4 to 9 and the Autosave
            if not ends:
                raise FileNotFoundError(save)
            for e in ends:                                  # who only saved in file 4 has no first one
                shutil.copy(save + e, self.save_path + e)
        if options:                                         # {name: number}, as the game's own menus write them
            with open(os.path.join(self.dir, "game_options.ini"), "w") as f:
                f.writelines(f"{k}={v}\n" for k, v in options.items())
        # What the launcher sets for a player, and settings of the tester's own shell kept out.
        e = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
        e.update(GBARECOMP_TCP_PRESENT="1", GBARECOMP_EXPERIMENTAL_FIXES="1", GBARECOMP_AUDIO_STEREO="1",
                 GSR_HOST_EFFECTS="1", GSR_GPU_FIELD="1", GSR_GPU_FIELD_ONLY="1", GSR_GPU_FIELD_WIDE="1",
                 GSR_UNPACKER_CATCH="1", GBARECOMP_LOG_DIR=self.dir, GBARECOMP_CONTROLS_DIR=self.dir,
                 GBARECOMP_STATE_BASE=os.path.join(self.dir, "state"), GBARECOMP_HEAL_CACHE=os.path.join(self.dir, "heal"),
                 # Judges by the clock on the wall, which means nothing at this speed; a hang fails by time instead.
                 # Off at normal speed too: there it calls The Broken Seal's own start a hang, also in a window (seconds without a HALT).
                 GBARECOMP_HANG_WATCHDOG="0", SDL_AUDIODRIVER="dummy", SDL_MAC_BACKGROUND_APP="1")
        e.update(env or {})
        self.log_path = os.path.join(self.dir, "log.txt")
        self.p = self.timer = self.last = None              # .last: the state it was closed in
        program = exe or EXE[self.which]
        self.pace = dict(frames=0, seconds=0.0, late=0, longest=0.0)    # with SPEED: how well it was kept
        for attempt in range(3):                            # another program may take the port first
            self.port = free_port()
            with open(self.log_path, "w") as log:
                self.p = subprocess.Popen(
                    # The game keeps its options beside the program it is called as: here, so that no run finds another's.
                    [os.path.join(self.dir, os.path.basename(program)), "--no-window", "--tcp", str(self.port), "--rom", ROM[self.which], "--save-path", self.save_path,
                     "--view-width", w, "--view-height", h, *args], cwd=self.dir, env=e, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    start_new_session=detached, executable=program)
            if not detached:
                running.add(self.p)
            if hasattr(ours, "started"):
                ours.started.append(self)
            if self.connect():
                break
        else:
            raise RuntimeError(f"the game did not start (exit {self.p.poll()}): " + self.log()[-600:])
        self.f = self.s.makefile("r")
        # A frozen game never answers: stop it, so that the waiting test fails instead of hanging. One that answers may take
        # its time: without a graphics card, on a busy computer, some fights need more than LIMIT from start to end.
        self.timed_out, self.asked = False, None            # .asked: since when it owes an answer
        self.watch(LIMIT, start=not detached)               # play.py: it waits for the next command

    def connect(self):
        """Not before the program says that the port is its own. Whoever took it first would answer too: another test's game, or in
        Linux this very socket, which can meet itself while nobody listens."""
        end = time.time() + 30
        while time.time() < end and self.p.poll() is None:
            if f"listening on 127.0.0.1:{self.port}\n" not in self.log():
                time.sleep(0.02)
                continue
            try:
                self.s = socket.create_connection(("127.0.0.1", self.port), timeout=LIMIT + 30)
                return True
            except OSError:
                time.sleep(0.02)
        self.kill()
        return False

    def watch(self, seconds, start=True):
        self.timer = threading.Timer(seconds, self.stop_late)
        self.timer.daemon = True
        if start:
            self.timer.start()

    def stop_late(self):
        if self.p.poll() is not None:                       # gone by itself: that is another failure
            return
        left = self.asked + LIMIT - time.monotonic() if self.asked else LIMIT
        if left > 0:
            return self.watch(left)
        self.timed_out = True
        self.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def c(self, **k):
        if k["cmd"] == "run_frames":
            step = ["run", k["n"], 0x3FF & ~k["keyinput"]]
            if self.steps and self.steps[-1][0] == "run" and self.steps[-1][2] == step[2]:
                self.steps[-1][1] += step[1]
            else:
                self.steps.append(step)
        elif k["cmd"] in ("savestate_load", "savestate_save") and not self.quiet:
            self.steps.append([k["cmd"][10:], k["path"]])
        if SPEED and k["cmd"] == "run_frames" and k["n"]:
            return self.paced(k)
        return self.ask(k)

    def paced(self, k):
        """The same frames one by one, each when it is due. What the test does between two commands is no delay of the game's."""
        due = start = time.monotonic()
        for _ in range(k["n"]):
            before = time.monotonic()
            r = self.ask(dict(k, n=1))
            now = time.monotonic()
            due += FRAME / SPEED
            self.pace["longest"] = max(self.pace["longest"], now - before)
            if now > due:                                   # does not hurry afterwards: late is late, and is counted
                self.pace["late"] += 1
                due = now
            else:
                time.sleep(due - now)
        self.pace["frames"] += k["n"]
        self.pace["seconds"] += time.monotonic() - start
        return dict(r, frames=k["n"])

    def ask(self, k):
        self.asked = time.monotonic()
        try:
            self.s.sendall((json.dumps(k, separators=(",", ":"), ensure_ascii=False) + "\n").encode())
            line = self.f.readline()
        except ConnectionError:                             # how Windows tells that the game has ended
            line = ""
        self.asked = None
        if not line:
            self.p.wait(20)
            if self.timed_out:
                raise RuntimeError(f"the game gave no answer for {LIMIT} s and was stopped (frozen?)")
            raise RuntimeError(f"the game stopped (exit {self.p.poll()}): " + self.log()[-600:])
        r = json.loads(line)
        if r.get("ok") is False or "error" in r:
            raise RuntimeError(f"{k.get('cmd')}: {r}")
        return r

    def run(self, n, keys=""):
        v = 0x3FF
        for k in keys.split("+"):
            if k:
                v &= ~KEYS[k]
        return self.c(cmd="run_frames", n=n, keyinput=v)

    def tap(self, keys, after=20, held=4):
        self.run(held, keys)
        self.run(after)

    def keys(self, text):
        """The short way to write presses: "U*80 .*200 SE A" holds UP for 80 frames, waits 200, taps SELECT, then A.
        A key without a number is tapped: 4 frames, then 20 of waiting. "U+B*60" holds two."""
        words = []
        for word in text.split():                           # all of it, before the first is pressed
            key, _, n = word.partition("*")
            key = "" if key == "." else key.upper()
            if any(k not in KEYS for k in key.split("+") if k) or (_ and not n.isdigit()):
                raise ValueError(f"{word}: keys are {' '.join(KEYS)} and . to wait, as in U*80 .*200 A")
            words.append((key, int(n) if n else 0))
        for key, n in words:
            self.run(n, key) if n else self.tap(key)

    def read(self, a, n):
        cmd, base = {2: ("read_ewram", 0x02000000), 3: ("read_iwram", 0x03000000), 5: ("read_pal", 0x05000000),
                     6: ("read_vram", 0x06000000), 7: ("read_oam", 0x07000000), 8: ("read_rom", 0x08000000)}[a >> 24]
        out = b""
        while len(out) < n:
            k = min(n - len(out), 0x8000)
            out += bytes.fromhex(self.c(cmd=cmd, offset=a - base + len(out), addr=a + len(out), len=k, size=k, count=k)["data"])
        return out

    def u8(self, a): return self.read(a, 1)[0]
    def u16(self, a): return struct.unpack("<H", self.read(a, 2))[0]
    def u32(self, a): return struct.unpack("<I", self.read(a, 4))[0]
    def room(self): return self.u16(self.MAP)
    def battle(self): return self.room() == BATTLE
    def flag(self, n): return bool(self.u8(self.FLAGS + (n >> 3)) >> (n & 7) & 1)
    def coins(self): return self.u32(self.COINS)

    def hero(self):
        """(x, y, height, layer), or None when no room is up."""
        w = self.u32(self.FIELD)
        if not 0x02000000 <= w < 0x0203FF00:
            return None
        a = self.u32(w + self.HERO)
        if not 0x02000000 <= a < 0x0203FF00:
            return None
        b = self.read(a, 0x24)
        x, z, y = struct.unpack_from("<iii", b, 8)
        return x >> 16, y >> 16, z >> 16, b[0x22]

    def mode(self):
        """battle, menu (the field menu), busy (text, a scene, a door) or free, by the game's own flags. After skipping the
        opening the menu's flag stays set until a menu has been opened once."""
        if self.battle():
            return "battle"
        b = self.read(0x02000060, 2)
        if b[0] >> 6 & 1:
            return "menu"
        if b[0] >> 4 & 1 or b[0] >> 3 & 1 or not self.hero():
            return "busy"
        return "free"

    def until(self, test, frames, step=10, keys=""):
        for _ in range(0, frames, step):
            if test():
                return True
            self.run(step, keys)
        return test()

    def reach(self, mode, keys, frames=20000):
        """Repeats the presses until mode() is battle, menu, busy or free."""
        start = sum(s[1] for s in self.steps if s[0] == "run")
        while self.mode() != mode:
            if sum(s[1] for s in self.steps if s[0] == "run") - start > frames:
                return False
            for word in keys.split():
                self.keys(word)
                if self.mode() == mode:
                    break
        return True

    def unit(self, i):
        r = self.read(self.UNITS + 332 * i, 332)
        u = lambda o, f: struct.unpack_from("<" + f, r, o)
        return dict(name=r[:15].split(b"\0")[0].decode("latin1"), lv=r[15], hpmax=u(0x34, "h")[0], ppmax=u(0x36, "h")[0],
                    hp=u(0x38, "h")[0], pp=u(0x3A, "h")[0], held=u(0xF8, "4I"), set=u(0x108, "4I"), exp=u(0x124, "I")[0])

    def members(self):
        """Who is in the party, in order: flags 0 to 7 say who has joined, the list keeps those who left."""
        joined = self.u8(self.FLAGS)
        return [i for i in dict.fromkeys(self.read(self.PARTY, 4)) if i < 8 and joined >> i & 1]

    def party(self): return [self.unit(i) for i in self.members()]

    def poke(self, writes):
        """[(address in either work RAM, bytes, or (keep, set) bits of one byte)], by way of a savestate: the game has no other door."""
        self.steps.append(["poke", [(a, d.hex() if isinstance(d, bytes) else d) for a, d in writes]])
        path, self.quiet = self.dir + "/poke.st", True
        self.store(path)
        with open(path, "rb") as f:
            b = bytearray(f.read())
        found = {}
        for a, d in writes:
            start, size = (0x03000000, 0x8000) if a >> 24 == 3 else (0x02000000, 0x40000)
            if start not in found:
                found[start] = b.find(self.read(start, size))
                if found[start] < 0:
                    raise RuntimeError("work RAM not found in the savestate")
            a += found[start] - start
            if isinstance(d, tuple):
                d = bytes([b[a] & d[0] | d[1]])
            b[a:a + len(d)] = d
        with open(path, "wb") as f:
            f.write(b)
        self.load(path)
        self.quiet = False

    def play(self, keys, writes={}, stop=None, every=30):
        """Recorded presses, one key mask a frame. Ends early when stop() says so, asked every `every` frames."""
        i = 0
        while i < len(keys):
            if i in writes:
                self.poke(writes[i])
            n = 1
            while i + n < len(keys) and keys[i + n] == keys[i] and (i + n) % every and i + n not in writes:
                n += 1
            self.c(cmd="run_frames", n=n, keyinput=0x3FF & ~keys[i])
            i += n
            if stop and i % every == 0 and stop():
                break
        return i

    def listen(self, n, keys=""):
        """Runs n frames and returns what the player would have heard: 65536 Hz, 16 bit, left and right in turn."""
        v, out = 0x3FF, b""
        for k in keys.split("+"):
            if k:
                v &= ~KEYS[k]
        for _ in range(n):
            self.c(cmd="run_frames", n=1, keyinput=v)
            out += bytes.fromhex(self.c(cmd="audio_samples", stereo=1, count=8192)["data"])
        return out

    def foes(self):
        """The enemies' [HP, most HP] in a battle."""
        out = []
        p = self.u32(self.FOES)
        for i in range(5):
            a = p + 332 * i
            if 0x02000000 <= a < 0x0203F000:
                r = self.read(a, 332)
                hpmax, _, hp = struct.unpack_from("<hhh", r, 0x34)
                if hpmax > 0:
                    out.append([hp, hpmax])
        return out

    def warp(self, room, entrance):
        """Crafted, not reached by playing: tells the game's own scene code to go to a room by an entrance, or with room
        BATTLE to fight a formation, after which the party is back where it was."""
        here = self.read(self.GO, 4)
        writes = [(self.GO, struct.pack("<HH", room, entrance)), (self.u32(self.FIELD) + self.LEAVE, struct.pack("<H", 999))]
        if self.which == "tbs" and room == BATTLE:
            writes.append((0x02000408, here))
        self.poke(writes)

    def strengthen(self):
        """What the recording did in its fights: numbers that cannot lose. Rewards stay the game's own."""
        writes = []
        for i in self.members():
            b = self.UNITS + 332 * i
            for o, v in ((16, 3000), (18, 600), (24, 600), (26, 600), (28, 600), (52, 9999), (54, 999), (56, 9999),
                         (58, 999), (60, 999), (62, 999), (64, 999)):
                writes.append((b + o, struct.pack("<H", v)))
        self.poke(writes)

    def fight(self, frames=30000):
        """Attacks with everyone until the battle is over. Returns the frames it took, None when it did not end."""
        for i in range(0, frames, 24):
            if not self.battle():
                return i
            self.tap("A", 20)
        return None

    def load(self, path):
        r = self.c(cmd="savestate_load", path=path)
        if not r.get("ok"):
            raise RuntimeError(f"state {path}: {r}")

    def store(self, path):
        r = self.c(cmd="savestate_save", path=path)
        if not r.get("ok"):
            raise RuntimeError(f"state {path}: {r}")

    def resize(self, view):
        """Changes the view size while the game runs, as a player does in the menu or with the window's edge."""
        w, h = map(int, view.split("x"))
        self.steps.append(["view", view])
        self.view = view
        return self.c(cmd="set_view", w=w, h=h)

    def picture(self):
        r = self.c(cmd="screenshot")
        return r["w"], r["h"], bytes.fromhex(r["data"])

    def state(self):
        """Hashes of the console's whole memory, by region, and of the picture. Two builds given the same presses must
        agree on the memory; on the picture too when the same graphics card drew it."""
        r = self.c(cmd="state_hash")
        return dict({k: r[k] for k in ("iwram", "ewram", "vram", "pal", "oam", "cycles")},
                    picture=hashlib.sha1(self.picture()[2]).hexdigest()[:16])

    def shot(self, name):
        p = self.picture()
        png(os.path.join(WORK, "out", plain(name) + ".png"), *p)
        return p

    def facts(self):
        """What can be said in words about this moment."""
        out = {"room": self.room(), "entrance": self.u16(self.GO + 2), "hero (x, y, height, layer)": self.hero(), "mode": self.mode(),
               "coins": self.coins()}
        for u in self.party():
            out[u["name"]] = f"level {u['lv']}, HP {u['hp']} of {u['hpmax']}, PP {u['pp']} of {u['ppmax']}, experience {u['exp']}"
        if self.battle():
            out["enemies (HP, most)"] = self.foes()
        return out

    @quick
    def new_game(self, skip_opening):
        """From power-on through the title screen, the names and the New Game questions, by the buttons a player
        presses. With skip_opening the game starts on the world map outside Vale, with Garet; else in Isaac's bed."""
        self.run(700)
        last = "D A ST" if skip_opening else "ST"           # Last choices: tick the second row, then Continue
        for k in f"ST A D A A ST A {last} A".split():       # name, others' names: No, Normal, nothing random, whole party
            self.tap(k, 60, 6)
        self.run(400 - SETTLE)

    def resume(self):
        """From power-on through the title screen and Continue into file 1, by the buttons a player presses."""
        self.run(700)
        for k in ("ST", "ST", "ST"):
            self.tap(k, 100, 6)
        for _ in range(12):
            if self.until(lambda: self.hero() is not None and self.room() not in (0, 1), 120):
                break
            self.tap("A", 60, 6)
        else:
            return False
        self.run(200)
        return True

    def log(self):
        try:
            return open(self.log_path, errors="replace").read()
        except OSError:
            return ""

    def complaints(self):
        """What the game itself reported going wrong. Code met at an address the translation did not foresee
        ("dispatch-miss") is run by the interpreter and is no fault while it is little; much of it would be slow."""
        out = {l.strip()[:200] for l in self.log().splitlines() if re.search(
            r"refused \d+ frame|[Ee]rror|FATAL|declined|hang|failed=[1-9]|\[djinn-repair\]|dispatch-miss\] reason=(?!not-healed)", l)}
        out = {l for l in out if "previous run ended" not in l}   # another copy running beside this one
        for n in re.findall(r"interpreted_insns=(\d+)", self.log()):
            if int(n) > 200000:
                out.add(f"{n} instructions interpreted")
        # The same complaint with another count is one complaint.
        return sorted({re.sub(r"\d+", "N", l): l for l in sorted(out)}.values())[:6]

    def keep(self, folder):
        """Leaves what is needed to look into this moment: `run.py play start --from` goes on from it."""
        os.makedirs(folder, exist_ok=True)
        with open(folder + "/steps.json", "w") as f:        # what led here, also when the game is gone
            json.dump(dict(game=self.which, view=self.view, save=bool(self.save), steps=self.steps), f)
        if self.save and os.path.exists(self.save):
            shutil.copy(self.save, folder + "/start.sav")
        shutil.copy(self.log_path, folder + "/log.txt")
        try:
            self.last = self.state()
            png(folder + "/picture.png", *self.picture())
            facts = self.facts()
            with open(folder + "/facts.txt", "w") as f:
                f.writelines(f"{k}: {v}\n" for k, v in facts.items())
            self.quiet = True
            self.store(folder + "/state.st")
            self.quiet = False
        except (RuntimeError, OSError, ValueError, KeyError, struct.error):
            pass                                            # it stopped or froze; the steps and the log tell

    def close(self):
        if hasattr(ours, "started") and self.p.poll() is None and not self.timed_out:
            self.keep(self.dir + "/end")
        if self.p.poll() is not None or not self.timer:     # gone, or never came up
            return self.kill()
        self.timer.cancel()
        try:
            self.s.sendall(b'{"cmd":"quit"}\n')
            self.p.wait(20)
        except Exception:
            self.kill()

    def kill(self):
        if self.timer:
            self.timer.cancel()
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        running.discard(self.p)


class LostAge(Game):
    which = "tla"
    MAP, GO = 0x02000428, 0x02000420                        # MAP is 0 between rooms and 1 on the title screen
    PARTY, UNITS, FOES = 0x02000458, 0x02000520, 0x030000D8
    FIELD, HERO, LEAVE = 0x0300006C, 0x24, 0x158

    def battle(self): return self.u32(0x03000024) != 0

    @quick
    def new_game(self, skip_opening=True):
        """From power-on to the world map with Felix, Jenna and Sheba, by way of "Skip Opening" in the program's own New
        Game questions."""
        self.run(700)
        for k in "ST A D A R A A A ST A A ST A".split():
            self.tap(k, 60, 6)
        self.run(500 - SETTLE)
