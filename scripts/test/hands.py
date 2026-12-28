"""Hands on a real window of the launcher or a game (Mac): starts the packaged app, or one game, with hands.mm inside."""
import os
import re
import shutil
import socket
import struct
import subprocess
import time

import build
import game

HERE = os.path.dirname(os.path.abspath(__file__))
# macOS's own numbers for the keys.
KEY = dict(A=0, S=1, D=2, F=3, H=4, G=5, Z=6, X=7, C=8, V=9, B=11, Q=12, W=13, E=14, R=15, Y=16, T=17, O=31, U=32, I=34, P=35, L=37, J=38, K=40,
           N=45, M=46, RETURN=36, TAB=48, SPACE=49, DELETE=51, ESCAPE=53, CMD=55, SHIFT=56, ALT=58, CTRL=59, RSHIFT=60, F1=122, F2=120, F3=99,
           F4=118, F5=96, F6=97, F7=98, F8=100, F9=101, F10=109, F11=103, F12=111, LEFT=123, RIGHT=124, DOWN=125, UP=126, ISO=10)
PAD = dict(A=0, B=1, X=2, Y=3, SELECT=4, START=6, LS=7, RS=8, L=9, R=10, UP=11, DOWN=12, LEFT=13, RIGHT=14)
HELD = dict(tbs=0x03001AE8, tla=0x03001150)
FRAME = 280896


def library():
    """hands.mm. It is not linked with SDL: it finds the copy that the program under test has loaded."""
    lib, source = os.path.join(build.OUT, "hands.dylib"), os.path.join(HERE, "hands.mm")
    if not os.path.exists(lib) or os.path.getmtime(lib) < os.path.getmtime(source):
        brew = subprocess.run(["brew", "--prefix"], capture_output=True, text=True).stdout.strip()
        build.step("hands", ["clang++", "-std=c++17", "-w", "-dynamiclib", "-undefined", "dynamic_lookup", "-framework", "AppKit", "-framework", "Carbon",
                             "-framework", "QuartzCore", f"-I{brew}/include/SDL2", f"-I{brew}/include", source, "-o", lib + ".new"])
        os.replace(lib + ".new", lib)
    return lib


class Hands:
    """One program with a window."""
    def __init__(self, port, process, log):
        self.port, self.p, self.log_path, self.s = port, process, log, None

    def connect(self, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.s = socket.create_connection(("127.0.0.1", self.port), timeout=20)
                self.f = self.s.makefile("r")
                while time.time() < end:
                    if self.ask("window").startswith("ok"):
                        return self
                    time.sleep(0.1)
            except (OSError, RuntimeError):
                time.sleep(0.1)
        raise RuntimeError(f"no window after {seconds} s: " + self.log()[-500:])

    def ask(self, line):
        self.s.sendall((line + "\n").encode())
        r = self.f.readline()
        if not r:
            raise RuntimeError("the program stopped: " + self.log()[-500:])
        return r.strip()

    def do(self, line):
        r = self.ask(line)
        if not r.startswith("ok"):
            raise RuntimeError(f"{line}: {r}")
        return r[3:]

    def log(self):
        try:
            with open(self.log_path, errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def window(self):
        text = self.do("window")
        out = {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)", text.split(" title=")[0])}
        return dict(out, title=text.split("title=", 1)[1])

    def key(self, name, hold=0.08, after=0.15, mods=()):
        for m in mods:
            self.do(f"key {KEY[m]} 1")
        self.do(f"key {KEY[name]} 1")
        time.sleep(hold)
        self.do(f"key {KEY[name]} 0")
        for m in reversed(mods):
            self.do(f"key {KEY[m]} 0")
        time.sleep(after)

    def click(self, x, y, after=0.4):
        self.do(f"move {x} {y}")
        time.sleep(0.08)
        self.do(f"press {x} {y} 1")
        time.sleep(0.08)
        self.do(f"press {x} {y} 0")
        time.sleep(after)

    def button(self, name, hold=0.08, after=0.15):
        self.do(f"button {PAD[name]} 1")
        time.sleep(hold)
        self.do(f"button {PAD[name]} 0")
        time.sleep(after)

    def picture(self, path):
        """What the window shows, as a PNG; works behind other windows and on a locked screen."""
        raw = path + ".ppm"
        self.do("picture " + raw)
        end = time.time() + 5
        while not os.path.exists(raw):
            if time.time() > end:
                raise RuntimeError("the window draws nothing")
            time.sleep(0.05)
        with open(raw, "rb") as f:
            _, w, h, _, rgb = _ppm(f.read())
        os.remove(raw)
        game.png(path, w, h, rgb)
        return w, h, rgb

    def frames(self):
        n, late, gap = self.do("frames").split()
        return int(n), int(late), float(gap)

    # ---- games only
    def read(self, a, n): return bytes.fromhex(self.do(f"read {a} {n}"))
    def u16(self, a): return struct.unpack("<H", self.read(a, 2))[0]
    def u32(self, a): return struct.unpack("<I", self.read(a, 4))[0]
    def cycles(self): return int(self.do("cycles"))

    def speed(self, seconds):
        """The game's own pictures a second."""
        c, t = self.cycles(), time.time()
        time.sleep(seconds)
        return (self.cycles() - c) / FRAME / (time.time() - t)

    def until(self, test, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if test():
                return True
            time.sleep(0.05)
        return bool(test())

    def ended(self, seconds=10):
        """Its exit code, or None while it runs."""
        try:
            return self.p.wait(seconds)
        except subprocess.TimeoutExpired:
            return None

    def kill(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()


def _ppm(data):
    head = data.split(b"\n", 1)[0].split()
    return head[0], int(head[1]), int(head[2]), head[3], data[data.index(b"\n") + 1:]


def start(program, args, folder, env=None, extra=""):
    """Starts a program with a window. Its home, settings, saves and log are in `folder`."""
    os.makedirs(folder, exist_ok=True)
    port, name = game.free_port(), os.path.basename(program)
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GBARECOMP_", "GSR_", "SDL_", "DYLD_"))}
    e.update(HOME=folder, DYLD_INSERT_LIBRARIES=library(), HANDS=f"{name}={port}" + extra,
             SDL_AUDIODRIVER="dummy", SDL_MAC_BACKGROUND_APP="1", SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS="1")
    e.update(env or {})
    log = os.path.join(folder, "log.txt")
    with open(log, "a") as f:
        p = subprocess.Popen([program, *args], cwd=folder, env={k: v for k, v in e.items() if v is not None}, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    game.running.add(p)
    return Hands(port, p, log)


def play(which, exe, rom, folder, args=(), env=None, save=None):
    """A game in a window, set up as the launcher does it."""
    os.makedirs(folder, exist_ok=True)
    if save:
        shutil.copy(save, folder + "/game.sav")
    more = dict(GBARECOMP_PRESENT_IN_PLACE="0", GBARECOMP_EXPERIMENTAL_FIXES="1", GBARECOMP_AUDIO_STEREO="1", GSR_HOST_EFFECTS="1", GSR_GPU_FIELD="1", GSR_GPU_FIELD_ONLY="1",
                GSR_GPU_FIELD_WIDE="1", GSR_FRAME_REWIND="1", GSR_SCREEN_FILTERS="1", GSR_UNPACKER_CATCH="1", GBARECOMP_SELFHEAL_RAM="1",
                GBARECOMP_CONTROLS_DIR=folder, GBARECOMP_STATE_BASE=folder + "/state", GBARECOMP_HEAL_CACHE=folder + "/heal", GBARECOMP_LOG_DIR=folder, HANDS_BOX="log")
    # Called by a name in the folder: the game keeps its options beside its program.
    h = start_as(exe, folder, ["--rom", rom, "--save-path", folder + "/game.sav", *args], dict(more, **(env or {})))
    h.which = which
    return h


def start_as(exe, folder, args, env):
    link = os.path.join(folder, os.path.basename(exe))
    if not os.path.lexists(link):
        os.symlink(exe, link)
    return start(link, args, folder, env)
