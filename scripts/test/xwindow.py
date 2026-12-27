"""Plays for hours in a real window on Linux, at normal speed, with sound, as the launcher starts it: keys at random, savestates with
F2 to F10, the F1 menu, fast forward, pauses, window sizes, Restart game. Needs an X display, best a virtual one with a graphics card.

  run.py xwindow [tbs] [tla] [--hours N] [--seed N] [--from DIR] [--calm]

Everything pressed is written down with its time, and by the program itself with its frame (GBARECOMP_INPUT_RECORD), which
GBARECOMP_INPUT_REPLAY plays again. Once a minute: memory, processor time, threads, how fast the game went. --calm leaves out the
menu, fast forward, pauses and sizes, so that the speed can be judged."""
import argparse
import ctypes
import ctypes.util
import glob
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import time

import build
import fuzz
import game
import run
from soak import sample

RESET = 0                                                   # exit code of Restart game, read from the engine's own headers
KEYS = dict(A="x", B="z", SE="Shift_R", ST="Return", R="Right", L="Left", U="Up", D="Down", RB="v", LB="c")
FRAME = 280896


class Screen:
    """An X display: finds the window, presses keys, takes its picture."""
    def __init__(self):
        self.x, self.t = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        for name in ("XOpenDisplay", "XDefaultRootWindow", "XStringToKeysym", "XGetImage"):
            getattr(self.x, name).restype = ctypes.c_void_p
        self.d = ctypes.c_void_p(self.x.XOpenDisplay(None))
        if not self.d:
            raise build.Unable("no X display")
        # A window that goes away between two calls is no reason to stop.
        self.handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *_: 0)
        self.x.XSetErrorHandler(self.handler)
        self.root, self.down = ctypes.c_ulong(self.x.XDefaultRootWindow(self.d)), set()

    def key(self, name, down):
        code = self.x.XKeysymToKeycode(self.d, ctypes.c_ulong(self.x.XStringToKeysym(name.encode())))
        self.t.XTestFakeKeyEvent(self.d, code, int(down), ctypes.c_ulong(0))
        self.x.XFlush(self.d)
        (self.down.add if down else self.down.discard)(name)

    def release(self):
        for name in list(self.down):
            self.key(name, False)

    def windows(self, at=None):
        at = at or self.root
        root, parent, kids, n = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
        if not self.x.XQueryTree(self.d, at, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(kids), ctypes.byref(n)):
            return []
        out = [ctypes.c_ulong(kids[i]) for i in range(n.value)]
        if kids:
            self.x.XFree(kids)
        return out + [w for k in out for w in self.windows(k)]

    def find(self, pid):
        atom = self.x.XInternAtom(self.d, b"_NET_WM_PID", 0)
        for w in self.windows():
            kind, form, n, left, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_ulong)()
            self.x.XGetWindowProperty(self.d, w, ctypes.c_ulong(atom), ctypes.c_long(0), ctypes.c_long(1), 0, ctypes.c_ulong(0), ctypes.byref(kind),
                                      ctypes.byref(form), ctypes.byref(n), ctypes.byref(left), ctypes.byref(data))
            if n.value and data[0] == pid:
                return w
        return None

    def size(self, w):
        root, x, y, wide, high, border, depth = ctypes.c_ulong(), *(ctypes.c_int() for _ in range(2)), *(ctypes.c_uint() for _ in range(4))
        self.x.XGetGeometry(self.d, w, ctypes.byref(root), ctypes.byref(x), ctypes.byref(y), ctypes.byref(wide), ctypes.byref(high), ctypes.byref(border), ctypes.byref(depth))
        return wide.value, high.value

    def resize(self, w, wide, high):
        self.x.XResizeWindow(self.d, w, wide, high)
        self.x.XFlush(self.d)

    def focus(self, w):
        self.x.XSetInputFocus(self.d, w, 1, ctypes.c_ulong(0))
        self.x.XFlush(self.d)

    def picture(self, w):
        """(width, height, BGRX bytes), or None."""
        wide, high = self.size(w)
        image = self.x.XGetImage(self.d, w, 0, 0, wide, high, ctypes.c_ulong(0xFFFFFFFF), 2) if wide and high else None
        if not image:
            return None
        data = ctypes.string_at(ctypes.cast(image + 16, ctypes.POINTER(ctypes.c_void_p))[0], wide * high * 4)
        self.x.XDestroyImage(ctypes.c_void_p(image))
        return wide, high, data


class Broke(Exception):
    pass


class Window:
    def __init__(self, which, seed, a, starts, folder):
        self.which, self.r, self.a, self.dir, self.t0 = which, random.Random(f"window {seed}"), a, folder, time.time()
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        self.notes, self.part, self.x, self.p, self.saved = [], 0, Screen(), None, set()
        self.presses, self.table = open(folder + "/presses.jsonl", "w"), open(folder + "/samples.jsonl", "w")
        with open(folder + "/config.ini", "w") as f:
            f.write("[KeyMap]\nSoftReset=Home\n[Video]\nShowFPS=1\n")
        view = self.r.choice((0, 1, 2))
        self.view = fuzz.VIEWS[view]
        mine = [f for f in starts if os.path.basename(f).startswith("tla-") == (which == "tla")]
        if mine:
            self.start_file = self.r.choice(mine)
            shutil.copy(self.start_file, folder + "/game.sav")

    def note(self, what, *more):
        self.presses.write(json.dumps([round(time.time() - self.t0, 3), what, *more]) + "\n")
        self.presses.flush()

    def start(self):
        self.part += 1
        e = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_"))}
        w, h = self.view.split("x")
        d = self.dir
        e.update(GBARECOMP_CONTROLS_DIR=d, GBARECOMP_STATE_BASE=d + "/state", GBARECOMP_PRESENT_IN_PLACE="0", GBARECOMP_AUDIO_STEREO="1",
                 GBARECOMP_HEAL_CACHE=d + "/heal", GBARECOMP_EXPERIMENTAL_FIXES="1", GSR_HOST_EFFECTS="1", GSR_GPU_FIELD="1", GSR_GPU_FIELD_ONLY="1",
                 GSR_FRAME_REWIND="1", GSR_SCREEN_FILTERS="1", GSR_UNPACKER_CATCH="1", GBARECOMP_SELFHEAL_RAM="1", GBARECOMP_LOG_DIR=d,
                 GBARECOMP_INPUT_RECORD=f"{d}/frames-{self.part}.csv", SDL_VIDEODRIVER="x11")
        self.log_path = f"{d}/log-{self.part}.txt"
        program = game.EXE[self.which]
        with open(self.log_path, "w") as log:
            self.p = subprocess.Popen([d + "/" + os.path.basename(program), "--window", "--rom", game.ROM[self.which], "--save-path", d + "/game.sav",
                                       "--view-width", w, "--view-height", h], cwd=d, env=e, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                      executable=program)
        game.running.add(self.p)
        self.note("start", self.part, self.view)
        end = time.time() + 90
        self.w = None
        while not self.w:
            if self.p.poll() is not None or time.time() > end:
                raise Broke(f"no window (exit {self.p.poll()}): " + fuzz.cause(self.log()))
            time.sleep(0.3)
            self.w = self.x.find(self.p.pid)
        time.sleep(1)
        self.x.focus(self.w)
        self.wait(11)
        for _ in range(3):                                  # title, Continue or New Game
            self.keys(["ST"], 0.1, 1.7)

    def log(self):
        with open(self.log_path, errors="replace") as f:
            return f.read()

    def alive(self):
        if self.p.poll() is not None:
            raise Broke(f"the program ended by itself, exit {self.p.returncode}: " + self.why())

    def why(self):
        said = fuzz.cause(self.log())
        for path in glob.glob(self.dir + "/**/crash_report.txt", recursive=True):
            with open(path, errors="replace") as f:
                said += "\n" + f.read()[:3000]
        return said

    def wait(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.alive()
            time.sleep(min(0.25, max(0.0, end - time.time())))

    def keys(self, names, hold, after):
        self.note("keys", names, round(hold, 3))
        for n in names:
            self.x.key(KEYS.get(n, n), True)
        self.wait(hold)
        for n in names:
            self.x.key(KEYS.get(n, n), False)
        self.wait(after)

    def press(self, key):
        """Without looking whether the program is still there."""
        self.note("keys", [key], 0.08)
        self.x.key(key, True)
        time.sleep(0.08)
        self.x.key(key, False)

    def gone(self, seconds):
        end = time.time() + seconds
        while self.p.poll() is None and time.time() < end:
            time.sleep(0.1)
        return self.p.poll() is not None

    def ends(self, how, code):
        if not self.gone(40):
            raise Broke(f"still running 40 s after {how}")
        if self.p.returncode != code:
            raise Broke(f"exit {self.p.returncode}, not {code}, after {how}: " + self.why())
        game.running.discard(self.p)
        self.x.release()

    def moves(self):
        """The picture changes while anything can be pressed; else it stands still."""
        seen = set()
        for i in range(60):
            pic = self.x.picture(self.w)
            if pic:
                seen.add(hashlib.sha1(pic[2]).digest())
            if len(seen) > 3:
                return
            self.keys([self.r.choice(("U", "D", "L", "R", "A", "B", "ST", "SE"))], 0.07, 0.3)
            if i == 30:                                     # perhaps the question whether to quit
                self.keys(["Escape"], 0.08, 0.5)
        raise Broke(fuzz.STUCK)

    def play(self, end):
        try:
            self.start()
            minute = time.time() + 60
            while time.time() < end:
                self.rest()
                self.some()
                self.alive()
                if time.time() > minute:
                    self.table.write(json.dumps(dict(t=round(time.time() - self.t0), part=self.part, **sample_of(self))) + "\n")
                    self.table.flush()
                    minute = time.time() + 60
                    self.moves()
            self.note("close")
            self.p.terminate()                              # SDL hands it to the program as "quit", which asks
            for key in ("Right", "Return"):
                time.sleep(1)
                self.press(key)
            try:
                self.ends("closing", 0)
            except Broke as e:
                self.notes.append(str(e))
        except Broke as e:
            pic = self.x.picture(self.w) if self.w else None
            if pic:
                save_picture(self.dir + "/end.png", pic)
            return str(e)
        finally:
            self.x.release()
            if self.p and self.p.poll() is None:
                self.p.kill()
                self.p.wait()
        return ""

    def rest(self):
        """While the computer is needed for something else the game stands in its own pause, as a player would leave it."""
        busy = lambda most: self.a.load and os.getloadavg()[0] > most or self.a.pause and os.path.exists(self.a.pause)
        if busy(self.a.load):
            self.keys(["Shift_L", "p"], 0.08, 1)
            self.note("rest")
            while busy(self.a.load - 2):
                self.wait(10)
            self.keys(["Shift_L", "p"], 0.08, 1)

    def some(self):
        r = self.r
        kind = r.random()
        if self.a.calm and kind > 0.9:
            kind = 0.5
        if kind < 0.88:
            for keys, n in fuzz.presses(r, r.choice(("free", "free", "battle", "menu", "busy"))):
                names = [k for k in keys.split("+") if k]
                if names:
                    self.keys(names, n / 60, 0)
                else:
                    self.wait(n / 60)
        elif kind < 0.92:                                   # savestates: Shift and a key saves, the key alone loads
            slot = r.choice(("F2", "F3", "F4"))
            if slot in self.saved and r.random() < 0.6:
                self.keys([slot], 0.08, 0.5)
            else:
                self.saved.add(slot)
                self.keys(["Shift_L", slot], 0.08, 0.7)
        elif kind < 0.94:
            self.keys(["F1"], 0.08, 0.5)
            for _ in range(r.randint(1, 12)):
                self.keys([r.choice(("U", "D", "D", "L", "R", "Return", "Tab"))], 0.06, r.uniform(0.05, 0.4))
            self.keys(["F1"], 0.08, 0.3)                    # not Escape: without a menu it asks whether to quit
        elif kind < 0.96:
            self.keys(["Tab"], r.uniform(0.5, 8), 0.2)
        elif kind < 0.97:
            self.keys(["Shift_L", "p"], 0.08, r.uniform(0.2, 5))
            self.keys(["Shift_L", "p"], 0.08, 0.3)
        elif kind < 0.99:
            wide, high = r.randrange(240, 1600), r.randrange(160, 1000)
            self.note("size", wide, high)
            self.x.resize(self.w, wide, high)
            self.wait(0.5)
        elif r.random() < self.a.restarts:
            for key in ("Home", "Home", "Escape", "Home", "F1", "Home"):    # a question or menu left open keeps it to itself
                self.press(key)
                if self.gone(4):
                    break
            self.ends("Restart game", RESET)
            self.start()


def sample_of(one):
    class P:
        p, log_path = one.p, one.log_path
    return sample(P)


def save_picture(path, pic):
    w, h, b = pic
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = b[2::4], b[1::4], b[0::4]
    game.png(path, w, h, bytes(rgb))


def reset_code():
    text = open(os.path.join(build.ROOT, "engine", "src", "runtime", "seamless.h")).read()
    return sum(int(re.search(name + r"\s*=\s*(\d+)", text)[1]) for name in ("kExitCodeBase", "kSlotCount"))


def main(argv):
    global RESET
    ap = argparse.ArgumentParser(prog="run.py xwindow", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("more", nargs="*")
    ap.add_argument("--hours", type=float, default=1)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--from", dest="start", default="")
    ap.add_argument("--calm", action="store_true")
    ap.add_argument("--restarts", type=float, default=0.4, help="how many of the few moments for Restart game are used, 0 to 1")
    ap.add_argument("--load", type=float, default=0, help="pause the game while the computer's load is above this")
    ap.add_argument("--pause", default="", help="pause it while this file is there")
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--bin")
    ap.add_argument("--out", default=os.path.join(build.OUT, "xwindow"))
    a = ap.parse_args(argv)
    a.safe = False
    RESET = reset_code()
    found = {w: r for w, r in run.roms(a.rom).items() if not a.more or w in a.more}
    from soak import programs
    for w, exe in programs(a, found).items():
        game.use(w, exe, found[w])
    starts, end, seed, bad = sorted(glob.glob(a.start + "/*.sav")) if a.start else [], time.time() + a.hours * 3600, a.seed, 0
    while time.time() < end - 60:
        which = sorted(found)[seed % len(found)]
        one = Window(which, seed, a, starts, f"{a.out}/{which}-{seed}")
        what = one.play(end)
        with open(one.dir + "/result.json", "w") as f:
            json.dump(dict(broke=what, notes=one.notes, starts=one.part, seconds=round(time.time() - one.t0)), f)
        print(f"{'BROKE' if what else 'ok   '} {which} seed {seed}: {(time.time() - one.t0) / 60:.0f} min, {one.part} starts {one.notes} {what[:900]}", flush=True)
        bad, seed = bad + bool(what), seed + 1
    return int(bool(bad))
