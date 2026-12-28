"""run.py window [WORD]: both games in a real window (Mac only): keyboard, controller, full screen, sizes, the F1 menu, quitting.

Presses, clicks and the window's own buttons are made inside the program (hands.mm) at the point where macOS hands them over, so all from
there to the game is the real way. Windows open on your screen; leave them alone. Not covered: a real keyboard, controller or
Bluetooth, very short controller taps, and how it sounds. --exe tests programs you have; else they are built."""
import argparse
import json
import math
import os
import shutil
import struct
import sys
import time
import wave
import traceback
from concurrent.futures import ThreadPoolExecutor

import build
import game
import hands

BITS = dict(X=1, Z=2, RSHIFT=4, RETURN=8, RIGHT=16, LEFT=32, UP=64, DOWN=128, V=256, C=512)
PADS = dict(A=1, B=2, SELECT=4, START=8, RIGHT=16, LEFT=32, UP=64, DOWN=128, R=256, L=512)
ROOM = dict(tbs=0x02000400, tla=0x02000428)
FACTS = dict(tbs=game.Game, tla=game.LostAge)
WORK = os.path.join(build.OUT, "window")
STATE = {}


def held(h):
    """The buttons the game itself has noticed."""
    return h.u16(hands.HELD[h.which]) & 0x3FF


def hero(h):
    c = FACTS[h.which]
    work = h.u32(c.FIELD)
    at = h.u32(work + c.HERO) if 0x02000000 <= work < 0x0203FF00 else 0
    return struct.unpack("<iii", h.read(at + 8, 12)) if 0x02000000 <= at < 0x0203FF00 else None


class Player:
    """One check's program in its own folder, standing on the world map."""
    def __init__(self, which, name):
        self.which, self.name, self.n = which, name, 0
        self.dir = os.path.join(WORK, f"{which} {name}")
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        shutil.copy(STATE[which], self.dir + "/state.state1")
        self.h = None

    def file(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def start(self, load=True, **env):
        self.h = hands.play(self.which, game.EXE[self.which], game.ROM[self.which], self.dir, env=env).connect()
        self.h.do("focus 1")
        self.h.until(lambda: self.h.cycles() > 90 * hands.FRAME, 20)
        if load:
            self.h.key("F2", after=1)
            if not self.h.until(lambda: hero(self.h), 5):
                raise RuntimeError("F2 did not bring the party onto the world map")
        return self.h

    def look(self):
        self.n += 1
        return self.h.picture(f"{self.dir}/{self.n}.png")

    def close(self):
        if self.h:
            self.h.kill()


def sees(h, down, up, bit, what):
    """The game sees exactly this button while it is down, and nothing after."""
    h.do(down)
    time.sleep(0.15)
    now = held(h)
    h.do(up)
    time.sleep(0.15)
    after = held(h)
    return ([f"{what}: the game sees {now:#x}, not {bit:#x}"] if now != bit else []) + ([f"{what}: still held after letting go"] if after else [])


def key(h, name, bit, what=None):
    return sees(h, f"key {hands.KEY[name]} 1", f"key {hands.KEY[name]} 0", bit, what or name)


def back(h, press=None):
    for _ in range(3):
        (press or (lambda: h.key("Z", after=0.3)))()


def pace(h, seconds=3):
    h.frames()
    n0, v = h.frames()[0], h.speed(seconds)
    n, late, gap = h.frames()
    out = [f"the game runs at {v:.1f} pictures a second"] if not 58 < v < 62 else []
    return out + ([f"only {(n - n0) / seconds:.0f} pictures a second are shown"] if (n - n0) / seconds < 55 else [])


# ---- the checks: each gets a Player and returns what is wrong
def early_load(p):
    """A savestate loaded while the program is still starting, the launcher's way and without the launcher."""
    wrong = []
    for in_place in "01":
        for second in (1, 2, 5, 8):
            try:
                h = p.start(load=False, GBARECOMP_PRESENT_IN_PLACE=in_place)
                h.until(lambda: h.cycles() > second * 60 * hands.FRAME, 30)
                h.key("F2", after=2)
                if h.u16(ROOM[p.which]) != 2 or not hero(h):
                    wrong.append(f"loaded after {second} s: not on the world map")
            except (RuntimeError, OSError):
                wrong.append(f"loaded after {second} s (PRESENT_IN_PLACE={in_place}): the program stopped, exit code {p.h.ended(5)}")
            p.close()
    return wrong


def keyboard(p):
    h, wrong = p.start(), []
    for name, bit in BITS.items():
        wrong += key(h, name, bit)
        back(h)
    h.do(f"key {hands.KEY['DOWN']} 1")
    h.do(f"key {hands.KEY['C']} 1")
    time.sleep(0.15)
    if held(h) != 128 + 512:
        wrong.append(f"DOWN and C together: the game sees {held(h):#x}")
    h.do(f"key {hands.KEY['C']} 0")
    h.do(f"key {hands.KEY['DOWN']} 0")
    back(h)
    spot = hero(h)
    h.key("LEFT", hold=0.6)
    if hero(h) == spot:
        wrong.append("LEFT does not walk")
    h.do(f"key {hands.KEY['LEFT']} 1")
    time.sleep(0.2)
    h.do("focus 0")
    time.sleep(0.3)
    if held(h):
        wrong.append("LEFT stays held when another window gets the keyboard")
    h.do(f"key {hands.KEY['LEFT']} 0")
    h.do("focus 1")
    time.sleep(0.3)
    if held(h):
        wrong.append("LEFT is held again when the window gets the keyboard back")
    for down, up in (("CMD", "LEFT"), ("LEFT", "CMD")):     # macOS swallows key-ups while Command is down
        for k in (down, up):
            h.do(f"key {hands.KEY[k]} 1")
            time.sleep(0.1)
        for k in ("LEFT", "CMD"):
            h.do(f"key {hands.KEY[k]} 0")
            time.sleep(0.15)
        if held(h):
            wrong.append(f"{down} then {up}: LEFT stays held")
    for what, first, second in [("tap", f"key {hands.KEY['C']} 1", f"key {hands.KEY['C']} 0")]:
        lost = sum(not quick(h, first, second) for _ in range(20))
        if lost:
            wrong.append(f"{lost} of 20 very short {what}s are lost")
    back(h)
    # Only told, never failed: a press of one picture is also missed when pictures and frames drift, more or less by chance.
    print(f"   {p.which}: a turbo button pressing every 2nd picture: the game notices {turbo(h, 2)} of 300")
    back(h)
    return wrong + pace(h)


def quick(h, down, up):
    """Pressed and let go within one frame: does the game notice?"""
    presses(h)
    h.s.sendall(f"{down}\n{up}\n".encode())
    h.f.readline(), h.f.readline()
    time.sleep(0.12)
    return presses(h) > 0  # counted all along: when the second line is answered, the game may have read both already


def presses(h):
    """How many presses the game itself has noticed since this was last asked."""
    return int(h.do(f"presses {hands.HELD[h.which]}"))


def turbo(h, every, times=300):
    """A key down for one picture out of so many: how many of the presses the game notices."""
    presses(h)
    h.do(f"turbo {hands.KEY['C']} {times} {every}")
    time.sleep(times * every / 60 + 0.5)
    return presses(h)


def controller(p):
    h, wrong = p.start(), []
    h.do("pad 1")
    time.sleep(1)
    b = lambda: h.button("B", after=0.3)
    back(h, b)
    for name, bit in PADS.items():
        wrong += sees(h, f"button {hands.PAD[name]} 1", f"button {hands.PAD[name]} 0", bit, f"controller {name}")
        back(h, b)
    h.do("axis 0 4000")
    time.sleep(0.2)
    if held(h):
        wrong.append("a stick slightly off centre presses something")
    h.do("axis 0 0")
    h.do(f"button {hands.PAD['L']} 1")
    time.sleep(0.2)
    h.do("pad 0")
    time.sleep(0.5)
    if held(h):
        wrong.append("L stays held after the controller is pulled out")
    wrong += key(h, "C", 512, "the keyboard after the controller is gone")
    h.do("pad 1")
    time.sleep(1)
    wrong += sees(h, f"button {hands.PAD['L']} 1", f"button {hands.PAD['L']} 0", 512, "controller L after plugging in again")
    return wrong + pace(h)


def two_controllers(p):
    """The one plugged in first plays. The other one neither helps nor harms, and takes over when the first is gone, also with the menu open."""
    h, wrong = p.start(), []

    def button(name, bit, what):
        wrong.extend(sees(h, f"button {hands.PAD[name]} 1", f"button {hands.PAD[name]} 0", bit, what))
    h.do("pad 1")
    time.sleep(1)
    h.do(f"button {hands.PAD['L']} 1")
    for plugged in "10":
        h.do("pad " + plugged)                              # the second one comes and goes
        time.sleep(1)
        h.do("use 0")
        if held(h) != 512:
            wrong.append(f"L held on the first controller is {held(h):#x} once the second one is {'plugged in' if plugged == '1' else 'pulled out'}")
        if plugged == "1":
            h.do("use 1")
    h.do(f"button {hands.PAD['L']} 0")
    time.sleep(0.2)
    h.do("pad 1")
    time.sleep(1)
    h.do("use 0")
    h.do(f"button {hands.PAD['L']} 1")
    time.sleep(0.2)
    h.do("pad 0")                                           # the first one, with L held
    time.sleep(1)
    if held(h):
        wrong.append("L stays held after the first controller is pulled out")
    button("L", 512, "L on the second controller, the first one gone")
    h.key("F1", after=0.8)
    h.do("pad 0")
    time.sleep(1)
    h.do("pad 1")
    time.sleep(1)
    h.button("B", after=0.8)                                # Back: closes the menu
    button("L", 512, "L on a controller plugged in with the menu open")
    wrong += key(h, "C", 512, "the keyboard beside it")
    return wrong + pace(h)


def changed_keys(p):
    p.file("keybinds.ini", "[player1]\n" + "".join(f"{k.lower()}={v}\n" for k, v in dict(
        A="K", B="J", SELECT="Tab", START="Return", RIGHT="D", LEFT="A", UP="W", DOWN="S", R="O", L="I").items()))
    h, wrong = p.start(), []
    for name, bit in dict(K=1, J=2, D=16, A=32, W=64, S=128, O=256, I=512).items():
        wrong += key(h, name, bit, f"changed key {name}")
        back(h, lambda: h.key("J", after=0.3))
    return wrong + key(h, "X", 0, "the old key X")


def odd_keys(p):
    """Keys that are easily lost: one that also stands for a savestate, one without a name, and # which begins a comment in the files."""
    p.file("keybinds.ini", "[player1]\na=F5\nb=Key 100\nselect=Key 240\nl=Keypad #\n")
    p.file("config.ini", "[KeyMap]\nPause=#\nVolumeUp=Shift+#\nVolumeDown=K  # quieter\nWindowSmaller=J #\nRewind=Shift+Key 240\n")
    shutil.copy(p.dir + "/state.state1", p.dir + "/state.state4")
    h, wrong = p.start(), []
    h.key("LEFT", hold=0.6)
    spot = hero(h)
    wrong += key(h, "F5", 1, "F5 as button A")
    if hero(h) != spot:
        wrong.append("F5 as button A also loads a savestate")
    for _ in range(3):
        h.key("ISO", after=0.3)
    wrong += key(h, "ISO", 2, "the key without a name as button B")
    h.do("size 1080 720")
    time.sleep(0.4)
    h.key("F1", after=0.8)
    h.click(360, 130)                                       # Controls: no key for Up any more
    h.click(415, 285)
    h.click(478, 130)                                       # Hotkeys: none for a bigger window. Both files are written anew
    h.click(635, 418)
    p.look()
    h.key("F1", after=0.8)
    wrong += key(h, "UP", 0, "UP without a key")
    for name, want in (("keybinds.ini", ("a=F5", "select=Key 240", "l=Keypad #", "up=None", "down=Down")),
                       ("config.ini", ("Pause=#", "VolumeUp=Shift+#", "VolumeDown=K", "WindowSmaller=J", "Rewind=Shift+Key 240", "WindowBigger=None"))):
        with open(os.path.join(p.dir, name)) as f:
            have = f.read().split("[player1_pad]")[0].split("[KeyMap.Pad]")[0].splitlines()
        wrong += [f"{name} no longer says {line}: {[x for x in have if x.startswith(line.split('=')[0] + '=')]}" for line in want if line not in have]
    return wrong


def changed_buttons(p):
    """The controller's buttons in other places, and the left stick for walking."""
    new = dict(A="x", B="y", SELECT="leftshoulder", START="rightshoulder", RIGHT="b", LEFT="a", UP="start", DOWN="back", R="dpup", L="dpdown")
    p.file("keybinds.ini", "[player1_pad]\n" + "".join(f"{k.lower()}={v}\n" for k, v in new.items()) +
           "\n[player1_pad_alt]\n" + "".join(f"{k}=leftstick{k}\n" for k in ("right", "left", "up", "down")))
    h, wrong = p.start(), []
    h.do("pad 1")
    time.sleep(1)
    b = lambda: h.button("Y", after=0.3)
    back(h, b)
    names = dict(x="X", y="Y", leftshoulder="L", rightshoulder="R", b="B", a="A", start="START", back="SELECT", dpup="UP", dpdown="DOWN")
    for name, bit in PADS.items():
        wrong += sees(h, f"button {hands.PAD[names[new[name]]]} 1", f"button {hands.PAD[names[new[name]]]} 0", bit, f"changed controller {name}")
        back(h, b)
    for name, axis, sign in (("LEFT", 0, -1), ("RIGHT", 0, 1), ("UP", 1, -1), ("DOWN", 1, 1)):
        wrong += sees(h, f"axis {axis} {sign * 30000}", f"axis {axis} 0", PADS[name], f"left stick {name}")
        back(h, b)
    h.do("axis 0 -25000")
    h.do("axis 1 -25000")
    time.sleep(0.15)
    if held(h) != PADS["UP"] + PADS["LEFT"]:
        wrong.append(f"left stick to the upper left: the game sees {held(h):#x}")
    h.do("axis 0 0")
    h.do("axis 1 0")
    time.sleep(0.15)
    return wrong + sees(h, f"button {hands.PAD['LEFT']} 1", f"button {hands.PAD['LEFT']} 0", 0, "the old button LEFT")


def full_screen(p):
    h = p.start()
    wrong, small = [], h.window()

    def now(full, what):
        h.until(lambda: h.window()["full"] == full and h.window()["native"] == full, 5)
        time.sleep(1.2)
        w = h.window()
        if (w["full"], w["native"]) != (full, full):
            wrong.append(f"{what}: {'no full screen' if full else 'still full screen'}")
        elif not full and (w["w"], w["h"]) != (small["w"], small["h"]):
            wrong.append(f"{what}: the window comes back as {w['w']}x{w['h']}, it was {small['w']}x{small['h']}")
        wrong.extend(key(h, "C", 512, f"a key after {what}"))
        back(h)

    def alt():
        h.do(f"key {hands.KEY['ALT']} 1")
        wrong.extend(key(h, "RETURN", 0, "Alt+Return for the game"))
        h.do(f"key {hands.KEY['ALT']} 0")
    alt(); now(1, "Alt+Return")
    p.look()
    wrong += pace(h)
    alt(); now(0, "Alt+Return again")
    h.do("green"); now(1, "the green button")
    alt(); now(0, "Alt+Return after the green button")
    alt(); now(1, "Alt+Return")
    h.do("green"); now(0, "the green button after Alt+Return")
    alt(); now(1, "Alt+Return after the green button twice")
    alt(); now(0, "Alt+Return at last")
    return wrong


def sizes(p):
    h, wrong = p.start(), []
    for w, hh in ((480, 320), (1000, 500), (600, 700), (240, 160), (960, 640), (720, 480)):
        h.do(f"size {w} {hh}")
        time.sleep(0.6)
        now = h.window()
        if abs(now["w"] - w) > 2 or abs(now["h"] - hh) > 2:
            wrong.append(f"asked for {w}x{hh}, got {now['w']}x{now['h']}")
        _, _, rgb = p.look()
        if len(set(rgb[i:i + 3] for i in range(0, len(rgb), 3000))) < 8:
            wrong.append(f"an empty picture at {w}x{hh}")
    for _ in range(40):                                     # dragged by its corner
        for w in (500, 700, 900):
            h.do(f"size {w} {w * 2 // 3}")
    return wrong + key(h, "C", 512, "a key after resizing") + pace(h)


def slow_disk(p):
    """Every file takes 1.5 s to be written: picture and sound go on meanwhile, the newest savestate and setting count, and quitting waits for them."""
    p.file("game_options.ini", "ConfirmQuit=0\n")
    p.file("config.ini", "[KeyMap]\nVolumeDown=K\n")
    h, wrong, slot = p.start(), [], os.path.join(p.dir, "state.state4")
    h.do("slow 1500")

    def save(walk):
        h.key(walk, hold=0.5, after=0.3)
        spot = hero(h)
        h.frames()
        h.key("F5", mods=("SHIFT",), after=0.7)
        gap = h.frames()[2] * 1000
        if gap > 120:
            wrong.append(f"the picture stands still for {gap:.0f} ms while a savestate is written")
        return spot
    first = save("LEFT")
    if os.path.exists(slot):
        wrong.append("the disk is not slow, so this shows nothing")
    second = save("RIGHT")
    if first == second:
        wrong.append("the hero did not move between the two savestates")
    h.key("LEFT", hold=0.5)
    h.key("F5", after=4)
    if hero(h) != second:
        wrong.append(f"loading at once brings the hero to {hero(h)}, not to {second}")
    h.frames()
    for _ in range(3):
        h.key("K", after=0.3)           # volume: settings, one after the other
    gap = h.frames()[2] * 1000
    if gap > 120:
        wrong.append(f"the picture stands still for {gap:.0f} ms while settings are written")
    third = save("LEFT")
    h.do("quit")
    if h.ended(20) != 0:
        wrong.append(f"quitting gives exit code {h.ended(0)}")
    p.close()
    with open(p.dir + "/config.ini") as f:
        text = f.read()
    if "Volume=" not in text:
        wrong.append("the volume chosen is not in config.ini: " + text[:200])
    h = p.start()
    h.key("F5", after=1)
    if hero(h) != third:
        wrong.append(f"the savestate made just before quitting has the hero at {hero(h)}, not at {third}")
    return wrong


def next_start(p):
    """The size and the full screen chosen are there again at the next start; a size that no screen has room for does no harm."""
    wrong = []

    def restart(h, what, full, size):
        h.do("quit")                                        # it does not ask: ConfirmQuit=0
        if h.ended(20) != 0:
            wrong.append(f"{what}: quitting gives exit code {h.ended(0)}")
        p.close()
        h = p.start()
        time.sleep(1.5)
        now(h, what + ", after a restart", full, size)
        return h

    def now(h, what, full, size):
        w = h.window()
        if (w["full"], w["native"]) != (full, full):
            wrong.append(f"{what}: {'no full screen' if full else 'full screen'}")
        elif not full and (w["w"], w["h"]) != size:
            wrong.append(f"{what}: the window is {w['w']}x{w['h']}, not {size[0]}x{size[1]}")
        wrong.extend(key(h, "C", 512, f"{what}: a key"))
        back(h)

    def alt(h):
        h.key("RETURN", mods=("ALT",), after=2.5)
    p.file("config.ini", "[Video]\nWindowScale=2\n")
    p.file("game_options.ini", "ConfirmQuit=0\n")
    h = p.start()
    now(h, "size 2", 0, (480, 320))
    h = restart(h, "size 2", 0, (480, 320))
    alt(h)
    now(h, "Alt+Return", 1, None)
    h = restart(h, "full screen", 1, None)
    alt(h)
    now(h, "Alt+Return out of it", 0, (480, 320))
    h = restart(h, "full screen left", 0, (480, 320))
    h.do("quit")
    h.ended(10)
    p.close()
    for bad in ("8", "99", "0", "-3", "big", ""):
        p.file("config.ini", f"[Video]\nWindowScale={bad}\n")
        h = p.start()
        w = h.window()
        p.look()
        print("  ", p.which, "WindowScale=" + bad, w)
        if not w["shown"] or w["w"] < 240 or w["h"] < 160 or w["x"] < 0:  # x: wider than the screen
            wrong.append(f"WindowScale={bad}: the window is {w['w']}x{w['h']}")
        wrong += key(h, "C", 512, f"a key with WindowScale={bad}")
        p.close()
    return wrong


def choose_view(p, h, n, was):
    """F1 > Video > View size, by mouse and arrow keys. At this size the menu stands in two columns."""
    h.do("size 1080 720")
    time.sleep(0.4)
    h.key("F1", after=0.8)
    w, _, rgb = p.look()
    k, lines = w // 1080, []                                # the first box with a bright line above and below, right of the middle
    for y in range(0, len(rgb) // (3 * w)):
        row = rgb[3 * (y * w + 900 * k):3 * (y * w + 950 * k)]
        if min(row) > 170 and (not lines or y > lines[-1] + 6 * k):
            lines.append(y)
    box = next(((a + b) // 2 for a, b in zip(lines, lines[1:]) if 15 * k < b - a < 40 * k), None)
    if not box:
        raise RuntimeError(f"no list of view sizes in the menu, see picture {p.n}")
    h.click(925, box // k)
    for _ in range(abs(n - was)):
        h.key("DOWN" if n > was else "UP", after=0.15)
    h.key("RETURN", after=0.6)
    h.key("F1", after=0.8)


def paused_save(p):
    """The save cannot be written and the player pauses: it is tried again meanwhile, and is on the disk before the game goes on."""
    path, wrong = p.dir + "/game.sav", []
    with open(path, "wb") as f:                             # an empty save, there from the start
        f.write(b"\xff" * 0x10000)
    h = p.start()
    tried = lambda: h.log().count("could not replace")      # noqa: E731
    time.sleep(1.5)                                         # what loading the savestate had to write
    if os.path.exists(path):
        os.remove(path)
    os.makedirs(path + "/in the way")
    for k in ("RETURN", "X"):                               # Save, the first empty file
        h.key(k, after=1.2)
    h.key("X", after=4)
    if not h.until(tried, 5):
        return ["it does not say that it cannot save, so this shows nothing"]
    h.key("P", mods=("SHIFT",), after=0.5)
    c, n = h.cycles(), tried()
    if not h.until(lambda: tried() >= n + 2, 6):
        wrong.append("a save that failed is not tried again while the game is paused")
    shutil.rmtree(path)
    if not h.until(lambda: os.path.isfile(path), 4):
        wrong.append("the save can be written again, but is not while the game is paused")
    if h.cycles() != c:
        wrong.append("the game is not paused, so this shows nothing")
    time.sleep(0.5)
    if os.path.exists(path + ".tmp"):
        wrong.append("the recovery copy stays after the save is written")
    h.key("P", mods=("SHIFT",), after=0.5)
    if h.cycles() == c:
        wrong.append("the game does not go on")
    return wrong


def refused(p):
    """A game that does not start tells the player why, and leaves the save as it is."""
    wrong, save = [], p.dir + "/game.sav"

    def tries(name, rom, says, args=()):
        open(p.dir + "/log.txt", "w").close()
        p.h = hands.play(p.which, game.EXE[p.which], rom, p.dir, args)
        code, log = p.h.ended(20), p.h.log()
        box = log[log.find("[box]"):] if "[box]" in log else ""
        if code != 1 or not all(s in box for s in ("cannot start", "again", *says)) or " bytes" in box or "SHA" in box:   # what is wrong, what to do
            wrong.append(f"{name}: exit code {code}, the player is told: {box[:300]!r}")
        p.close()
    os.symlink(p.dir + "/drive/far.sav", save)
    tries("the save is a link to a drive that is not there", game.ROM[p.which], ("not there", save))
    if not os.path.islink(save) or os.path.exists(p.dir + "/drive"):
        wrong.append("the link to the save is replaced, or its folder made up")
    os.remove(save)
    os.symlink(p.dir + "/drive", p.dir + "/Saves")          # the whole folder, as on Android
    tries("the folder with the save is a link to a drive that is not there", game.ROM[p.which], ("not there", p.dir + "/Saves/game.sav"),
          ("--save-path", p.dir + "/Saves/game.sav"))
    if not os.path.islink(p.dir + "/Saves") or os.path.exists(p.dir + "/drive"):
        wrong.append("the link to the folder with the save is replaced, or the folder made up")
    os.remove(p.dir + "/Saves")
    for file in (save, save + "4-9"):
        with open(file, "wb") as f:
            f.write(b"\xff" * 0x100000)
        tries("a save that is too large", game.ROM[p.which], ("too large", file + "\n"))
        if os.path.getsize(file) != 0x100000:
            wrong.append("the save that is too large is changed")
        os.remove(file)
    os.mkdir(save)
    tries("a save that cannot be read", game.ROM[p.which], ("cannot be read", save))
    os.rmdir(save)
    with open(game.ROM[p.which], "rb") as f, open(p.dir + "/half.gba", "wb") as half:
        half.write(f.read(0x100000))
    tries("half a ROM", p.dir + "/half.gba", ("ROM", "launcher", p.dir + "/half.gba"))
    os.remove(p.dir + "/half.gba")
    return wrong


def views(p):
    h, wrong, was, shapes = p.start(), [], 0, []
    for n in (1, 2, 0, 2, 1, 0):
        choose_view(p, h, n, was)
        was = n
        p.look()
        w = h.window()
        shapes.append((n, w["w"], w["h"]))
        wrong += key(h, "C", 512, f"a key in view {n}") + pace(h, 2)
        back(h)
    with open(p.dir + "/config.ini") as f:
        if "ViewMode=0" not in f.read():
            wrong.append("the last view size was not saved")
    print("  ", p.which, "windows of each view:", shapes)
    return wrong


def menu(p):
    h, wrong = p.start(), []
    for opens, closes in (("F1", "F1"), ("F1", "ESCAPE"), ("F11", "ESCAPE")):
        spot = hero(h)
        h.key(opens, after=0.8)
        p.look()
        wrong += key(h, "LEFT", 0, f"LEFT while {opens} is open")
        h.key(closes, after=0.8)
        if hero(h) != spot:
            wrong.append(f"the party walks behind {opens}")
        wrong += key(h, "C", 512, f"a key after {opens} was closed with {closes}")
        back(h)
    h.do(f"key {hands.KEY['LEFT']} 1")                      # opened while walking
    time.sleep(0.3)
    h.key("F1", after=0.5)
    h.do(f"key {hands.KEY['LEFT']} 0")
    h.key("F1", after=0.5)
    if held(h):
        wrong.append("LEFT let go inside the menu stays held in the game")
    return wrong + pace(h)


# F1 at 1080x720: each page by its tab, then how far down, and where each setting is changed. "list" opens a list and takes the next entry.
VIDEO, DISPLAY, COLOURS, EFFECTS = (78, 130), (94, 200), (205, 200), (317, 200)
PAGES = [("Display", [VIDEO, DISPLAY], 0, {"Show FPS": (282, 431), "Sharp pixels": (782, 331), "V-Sync": (782, 381)}),
         ("Colours", [VIDEO, COLOURS], 0, {"Colours": (690, 305, "list"), "Colour vision": (690, 355, "list")}),
         ("Effects", [VIDEO, EFFECTS], 0, {"Flicker reduction": (690, 409, "list")}),
         ("Audio", [(160, 130)], 0, {"Volume": (600, 255), "Mute": (375, 305), "Music volume": (650, 355), "Effects volume": (700, 405),
                                     "Speech volume": (750, 455)}),
         ("Music", [(252, 130)], 0, {"Enable area music choices": (62, 283)}),
         ("Speed", [(581, 130)], 0, {"Speed": (700, 255), "Mute while fast forwarding": (375, 355), "As fast as possible": (375, 305)}),
         ("Game", [(819, 130)], 0, {"Confirm before quitting": (375, 255), "Menu on Select only": (375, 305),
                                    "Walking character": (530, 387, (530, 484)), "Opacity for Dead Heroes": (650, 437)}),
         ("Cheats", [(912, 130)], 0, {"Infinite HP": (375, 255), "Infinite PP": (375, 305), "Experience": (680, 355, "list"), "Coins": (680, 405, "list"),
                                      "Drop chance": (680, 455, "list")}),
         ("Field cheats", [(912, 130)], 3, {"Debug rooms in Retreat": (375, 322)}),
         ("Help", [(1003, 130)], 0, {"Crash log": (375, 405)})]


def settings(p):
    """Every setting on F1's pages: it can be changed, and after a restart each page still looks the same. Keys are in changed keys and odd keys."""
    def shown(h):
        h.do("move 700 560")                                # away from anything that lights up
        time.sleep(0.4)
        w, _, rgb = p.look()
        k = w // 1080
        return b"".join(rgb[3 * (y * w + 30 * k):3 * (y * w + 1018 * k)] for y in range(170 * k, 545 * k))

    def page(h, tabs, down):
        for tab in tabs:
            h.click(*tab, after=0.3)
        h.do("move 700 420")
        time.sleep(0.1)
        h.do("wheel 30")
        time.sleep(0.2)
        if down:
            h.do(f"wheel {-down}")
            time.sleep(0.4)
        return shown(h)

    def menu_open():
        h = p.start()
        h.do("size 1080 720")
        time.sleep(0.4)
        h.key("F1", after=0.8)
        return h
    h, wrong, chosen = menu_open(), [], {}
    for name, tabs, down, options in PAGES:
        was = page(h, tabs, down)
        for option, (x, y, *how) in options.items():
            h.click(x, y)
            if how == ["list"]:
                h.key("DOWN")
                h.key("RETURN")
            elif how:
                h.click(*how[0])
            now = page(h, tabs, down)
            size = h.window()
            if (size["w"], size["h"]) != (1080, 720):
                wrong.append(f"{name}: {option} makes the window {size['w']}x{size['h']}")
                h.do("size 1080 720")
                time.sleep(0.4)
            elif now == was:
                wrong.append(f"{name}: {option} cannot be changed")
            was = now
    for name, tabs, down, _ in PAGES:
        chosen[name] = page(h, tabs, down)
    h.do("quit")
    if h.ended(10) is None:
        h.key("RETURN")
    if h.ended(10) != 0:
        wrong.append(f"quitting with these settings: exit code {h.ended(0)}")
    p.close()
    h = menu_open()
    for name, tabs, down, _ in PAGES:
        if page(h, tabs, down) != chosen[name]:
            wrong.append(f"{name}: not the same after a restart, see picture {p.n}")
    return wrong


def save_editor(p):
    """F1 > Cheats > Save editor: coins, a level, items and a Djinni. Each button changes what it names, and no other hero, coin or story flag."""
    at = FACTS[p.which]
    size, records = 0x14C, at.UNITS

    def now():
        return dict(coins=h.u32(0x02000250), flags=h.read(0x02000040, 0x200), heroes=[h.read(records + i * size, size) for i in range(8)])

    def bag(r):
        return [w for w in struct.unpack("<15H", r[0xD8:0xD8 + 30]) if w]

    def djinn(r):
        return [r[0xF8 + 4 * e:0xFC + 4 * e] for e in range(4)], list(r[0x118:0x11C])

    def page(down):
        h.do("move 700 540")
        h.do("wheel 40")
        time.sleep(0.2)
        h.do(f"wheel {-down}")
        time.sleep(0.4)

    def change(what, *clicks, may=()):
        """The hero's record before and after, once nothing but `may` and the hero has changed."""
        old = now()
        for c in clicks:
            c() if callable(c) else h.click(*c)
        time.sleep(0.4)
        new = now()
        p.look()
        for part in ("coins", "flags"):
            if part not in may and new[part] != old[part]:
                wrong.append(f"{what} also changes the {part}")
        if new["heroes"][:me] + new["heroes"][me + 1:] != old["heroes"][:me] + old["heroes"][me + 1:]:
            wrong.append(f"{what} also changes another hero")
        if new == old:
            wrong.append(f"{what}: nothing changes")
        return old, new, old["heroes"][me], new["heroes"][me]

    def first():
        h.key("DOWN")
        h.key("UP")
        h.key("RETURN", after=0.4)
    h, wrong, me = p.start(), [], 0 if p.which == "tbs" else 4         # Isaac, Felix
    h.do("size 1080 720")
    time.sleep(0.4)
    h.key("F1", after=0.8)
    h.click(912, 130)
    page(6)
    old, new, a, b = change("Set coins", (856, 264), (945, 264), may=("coins",))
    if new["coins"] != old["coins"] + 100 or a != b:
        wrong.append(f"Set coins: {old['coins']} became {new['coins']}")
    old, new, a, b = change("Raise level", (838, 413), (936, 413))
    if b[15] != a[15] + 1 or bag(a) != bag(b) or djinn(a) != djinn(b) or a[:15] != b[:15] or b[0x124:0x128][::-1] <= a[0x124:0x128][::-1]:
        wrong.append(f"Raise level: level {a[15]} became {b[15]}; changed in the hero's record: {[hex(i) for i in range(size) if a[i] != b[i]]}")
    page(40)

    def nut():
        h.click(500, 290)
        for k in "NUT":
            h.key(k, after=0.15)
        h.do("move 74 374")
        time.sleep(0.5)                                     # the list has become short
        h.click(74, 374)
    old, new, a, b = change("Give item", nut, (107, 340))
    given = list(set(bag(b)) - set(bag(a)))
    if len(given) != 1 or [w for w in bag(b) if w not in given] != bag(a) or djinn(a) != djinn(b):
        wrong.append(f"Give item: the bag was {bag(a)} and is {bag(b)}")
    page(40)                                                # its row is the last one now
    old, new, a, b = change("Remove item", (95, 233))
    if bag(b) != [w for w in bag(a) if w not in given]:
        wrong.append(f"Remove item: the bag was {bag(a)} and is {bag(b)}")
    page(40)
    old, new, whole, b = change("Remove Djinni", (95, 429), may=("flags",))
    if sum(djinn(b)[1]) != sum(djinn(whole)[1]) - 1 or bag(b) != bag(whole):
        wrong.append(f"Remove Djinni: {djinn(whole)} became {djinn(b)}")
    flags, bits = old["flags"], lambda f: int.from_bytes(f, "little")
    if (bits(flags) ^ bits(new["flags"])).bit_count() != 1 or bits(new["flags"]) > bits(flags):
        wrong.append("Remove Djinni: the Djinni cannot be found again, or another story flag changes")
    page(40)
    old, new, a, b = change("Give Djinni", (500, 470), first, (114, 520), may=("flags",))
    if sum(djinn(b)[1]) != sum(djinn(whole)[1]):
        wrong.append(f"Give Djinni: {djinn(a)} became {djinn(b)}")
    if p.which == "tbs" and (new["flags"] != flags or djinn(b) != djinn(whole)):   # the first in the list is the one taken away
        diff = [(i * 8 + b, x >> b & 1) for i, (x, y) in enumerate(zip(flags, new["flags"])) for b in range(8) if (x ^ y) >> b & 1]
        wrong.append(f"A Djinni taken away and given back is not as before: {djinn(whole)}, now {djinn(b)}; story flags {diff}")
    h.key("F1", after=0.8)
    spot = hero(h)
    h.key("LEFT", hold=0.6)
    if hero(h) == spot:
        wrong.append("the hero cannot walk afterwards")
    return wrong


def music_mod(p):
    """Recordings (three tones, one after the other) in place of every song: heard alone, looping where loops.txt says, once where it says once,
    at the music volume, standing still while the game is paused. Without a recording, or with the option off, the game's own music plays."""
    tones, rate, wrong = (500, 700, 900), 44100, []         # each makes a whole number of waves in 0.1 s

    def tone(f, seconds):
        wave_ = [int(9000 * math.sin(2 * math.pi * f * i / rate)) for i in range(rate // 10)]
        return struct.pack(f"<{len(wave_)}h", *wave_) * int(seconds * 10)

    def folder(name, tracks, loops):
        at = os.path.join(p.dir, name)
        os.makedirs(at)
        for t in tracks:
            with wave.open(f"{at}/1-{t:02d} tones.wav", "wb") as w:
                w.setparams((1, 2, rate, 0, "NONE", ""))
                w.writeframes(b"".join(tone(f, 2) for f in tones))
        with open(at + "/loops.txt", "w") as f:
            f.write("".join(f"{t} {loops}\n" for t in tracks))
        return at

    def heard(h, seconds, begin):
        """For each 0.1 s: the tone that makes up nearly all of the sound, else 0; and how loud it is."""
        h.do("sound 1")
        begin()
        time.sleep(seconds)
        freq = int(h.do(f"sound {p.dir}/sound"))
        with open(p.dir + "/sound", "rb") as f:
            data = f.read()
        v, n, out = struct.unpack(f"<{len(data) // 2}h", data), freq // 10, []
        for at in range(0, len(v) - n, n):
            part, all_, best = v[at:at + n:4], 0, (0, 0)
            all_ = sum(x * x for x in part) / len(part)
            for f in tones:
                k = 2 * math.pi * f * 4 / freq
                a = sum(x * math.cos(k * i) for i, x in enumerate(part)) * 2 / len(part)
                b = sum(x * math.sin(k * i) for i, x in enumerate(part)) * 2 / len(part)
                best = max(best, ((a * a + b * b) / 2, f))
            out.append((best[1] if all_ > 100 and best[0] > 0.9 * all_ else 0, math.sqrt(all_)))
        return out

    def runs(sound):
        """[tone, tenths of a second], one for each stretch."""
        out = []
        for f, _ in sound:
            if out and out[-1][0] == f:
                out[-1][1] += 1
            else:
                out.append([f, 1])
        return out

    def begin(options, at):
        p.close()
        p.file("game_options.ini", "ConfirmQuit=0\n" + options)
        return p.start(GBARECOMP_MUSIC_DIR=at)
    everything = range(1, 55)
    looping = folder("Looping", everything, f"{4 * rate} {2 * rate}")
    h = begin("MusicMod=1\n", looping)
    again = lambda: h.key("F2", after=0)                    # noqa: E731  loading starts the song anew
    full = heard(h, 9, again)
    got = [r for r in runs(full) if r[1] > 1]
    print("  ", p.which, "looping:", got)
    if len(got) < 2 or [f for f, _ in got[-2:]] != [500, 700] or not 18 <= got[-2][1] <= 21 or got[-1][1] < 55:
        wrong.append(f"looping: should be 500 for 2 s and then 700 without a gap: {got}")
    paused = heard(h, 2, lambda: h.key("P", mods=("SHIFT",), after=0))
    if any(f for f, _ in paused[-10:]):
        wrong.append("the recording goes on while the game is paused")
    h.key("P", mods=("SHIFT",), after=0.5)
    if {f for f, _ in heard(h, 1.5, lambda: None)} != {700}:
        wrong.append("the recording does not go on after the pause")
    h = begin("MusicMod=1\nMusicVolume=50\n", looping)
    half = heard(h, 4, again)
    loud = [max(v for f, v in x if f) if any(f for f, _ in x) else 0 for x in (full, half)]
    if not 0.4 < loud[1] / (loud[0] or 1) < 0.6:
        wrong.append(f"music volume 50: loudness {loud[1]:.0f}, at 100 it was {loud[0]:.0f}")
    h = begin("MusicMod=1\n", folder("Once", everything, "once"))
    got = [r for r in runs(heard(h, 9, again)) if r[1] > 1]
    print("  ", p.which, "once:", got)
    if [f for f, _ in got[-4:]] != [500, 700, 900, 0]:
        wrong.append(f"once: should be 500, 700, 900 and then nothing: {got}")
    for name, options, at in (("option off", "MusicMod=0\n", looping), ("no recording of this song", "MusicMod=1\n", folder("Other", [54], "once"))):
        h = begin(options, at)
        own = heard(h, 4, again)
        if any(f for f, _ in own[10:]) or max(v for _, v in own[10:]) < 100:
            wrong.append(f"{name}: the game's own music does not play")
    return wrong


def pauses(p):
    """The computer sleeps, the window is hidden or in the Dock: afterwards the game goes on at its own speed."""
    import signal
    h, wrong = p.start(), []

    def after(what):
        time.sleep(0.5)
        wrong.extend(f"after {what}: {w}" for w in pace(h, 2) + key(h, "C", 512))
        back(h)
    h.do("stall 5"); after("5 s without an answer")
    h.p.send_signal(signal.SIGSTOP)
    time.sleep(8)
    h.p.send_signal(signal.SIGCONT); after("8 s asleep")
    for what in ("mini", "hide"):
        h.do(what + " 1")
        time.sleep(1.5)
        v = h.speed(3)
        if not 55 < v < 62:
            wrong.append(f"{what}: the game runs at {v:.1f} pictures a second meanwhile")
        h.do(what + " 0")
        time.sleep(1)
        h.do("focus 1")
        after(what)
    h.key("P", mods=("SHIFT",), after=0.5)
    c = h.cycles()
    time.sleep(1)
    if h.cycles() != c:
        wrong.append("Shift+P does not pause")
    presses(h)
    h.key("C", hold=0.1, after=0.5)
    h.key("P", mods=("SHIFT",), after=0.5)
    if h.cycles() == c:
        wrong.append("Shift+P does not go on")
    if presses(h):
        wrong.append("a button tapped while paused reaches the game afterwards")
    after("Shift+P")
    h.do(f"key {hands.KEY['TAB']} 1")
    time.sleep(0.3)
    v = h.speed(2)
    h.do(f"key {hands.KEY['TAB']} 0")
    if v < 80:
        wrong.append(f"Tab does not speed up ({v:.0f})")
    after("Tab")
    return wrong


def quitting(p):
    """The red button and Command-Q ask first. Cancel goes on; Quit Game ends the program well, and the save is kept."""
    wrong = []
    for how in ("close", "quit"):
        for where in ("plain", "full screen", "menu open", "minimised", "hidden", "paused"):
            name = f"{how}, {where}"
            h = p.start()
            if where == "full screen":
                h.key("RETURN", mods=("ALT",), after=2.5)
            elif where == "menu open":
                h.key("F1", after=0.5)
            elif where in ("minimised", "hidden"):
                h.do("mini 1" if where == "minimised" else "hide 1")
                time.sleep(1.5)
            elif where == "paused":
                h.key("P", mods=("SHIFT",), after=0.5)
            h.do(how)
            time.sleep(1.5)
            w = h.window()
            if w["mini"] or not w["shown"]:
                wrong.append(f"{name}: the question waits in a window nobody can see")
            p.look()
            h.do("focus 1")                                 # as macOS does for the window in front
            c = h.cycles()
            time.sleep(0.5)
            if h.cycles() != c:
                wrong.append(f"{name}: does not ask")
            h.key("ESCAPE", after=1)
            if where != "paused" and not h.until(lambda: h.cycles() != c, 3):
                wrong.append(f"{name}: does not go on after Cancel")
            h.do(how)
            time.sleep(1)
            h.do("focus 1")
            h.key("RIGHT")
            try:
                h.key("RETURN")
            except (RuntimeError, OSError):
                pass
            code = h.ended(8)
            if code != 0:
                wrong.append(f"{name}: " + ("still runs after Quit Game" if code is None else f"exit code {code}"))
            p.close()
    return wrong


def steady(p):
    h, wrong = p.start(), []
    h.frames()
    n0, c, t = h.frames()[0], h.cycles(), time.time()
    while time.time() - t < 60:
        for k in ("LEFT", "RIGHT", "UP", "DOWN"):
            h.key(k, hold=0.4)
        back(h)
    s = time.time() - t
    n, late, gap = h.frames()
    v, shown = (h.cycles() - c) / hands.FRAME / s, (n - n0) / s
    print(f"   {p.which}: {v:.2f} pictures a second, {shown:.1f} shown, {late} late, longest gap {gap * 1000:.0f} ms")
    if not 59.3 < v < 60.5 or shown < 59 or gap > 0.1:
        wrong.append(f"{v:.2f} pictures a second, {shown:.1f} shown, longest gap {gap * 1000:.0f} ms")
    return wrong


def launcher(app, which):
    """Return alone starts building a game that needs it; Escape cancels it; the question goes away with Return."""
    folder = os.path.join(WORK, which + " launcher")
    shutil.rmtree(folder, ignore_errors=True)
    files = os.path.join(folder, "Library", "Application Support", "Golden Sun Recompiled")
    local = os.path.join(files, "games", ("The Broken Seal", "The Lost Age")[which == "tla"], "local")
    os.makedirs(local)
    with open(local + "/launcher-rom.txt", "w") as f:       # the ROM it was given last time
        f.write(os.path.realpath(game.ROM[which]) + "\n")
    h, wrong = hands.start(os.path.join(app, "Contents", "MacOS", "GoldenSunLauncher"), [], folder).connect(), []
    try:
        h.until(lambda: h.frames()[0] > 300, 20)
        h.do("focus 1")
        h.key("RIGHT" if which == "tla" else "LEFT", after=0.4)
        h.key("RETURN", after=2)
        h.do("focus 1")
        h.key("RETURN", after=2)
        if not h.until(lambda: os.path.exists(files + "/local/collection-build.log"), 15):
            wrong.append("Return on the question does not start the build")
        else:
            h.do("focus 1")
            h.key("ESCAPE", after=1)
            if not h.until(lambda: "Build cancelled" in h.do("dialog"), 10):
                wrong.append(f"Escape does not cancel the build: {h.do('dialog')!r}")
        if h.p.poll() is not None:
            wrong.append("the launcher ended")
    except RuntimeError as e:
        wrong.append(str(e))
    h.kill()
    print(f"{'FAIL' if wrong else 'ok  '} {which} launcher" + "".join(f"\n       {w}" for w in wrong), flush=True)
    return dict(name=f"{which} launcher", ok=not wrong, detail="\n".join(wrong))


CHECKS = (early_load, keyboard, controller, two_controllers, changed_keys, odd_keys, changed_buttons, full_screen, sizes, next_start, slow_disk, paused_save, refused, views, menu, settings, save_editor, music_mod, pauses, quitting, steady)


def one(case):
    which, check = case
    p, start = Player(which, check.__name__), time.time()
    try:
        wrong = check(p)
    except Exception as e:
        wrong = [f"{type(e).__name__}: {e}"] + ([] if isinstance(e, RuntimeError) else [traceback.format_exc(limit=-2)])
    p.close()
    name = f"{which} {check.__name__.replace('_', ' ')}"
    print(f"{'FAIL' if wrong else 'ok  '} {name} ({time.time() - start:.0f} s)" + "".join(f"\n       {w}" for w in wrong), flush=True)
    return dict(name=name, ok=not wrong, detail="\n".join(wrong))


def main(argv):
    import run
    ap = argparse.ArgumentParser(prog="run.py window", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("only", nargs="?", default="", help="only checks whose name holds this")
    ap.add_argument("--rom", action="append", default=[])
    ap.add_argument("--exe", action="append", default=[], help="one for each ROM, The Broken Seal first")
    ap.add_argument("--jobs", type=int, default=1, help="how many windows at once; timing suffers")
    ap.add_argument("--launcher", metavar="APP", help="also check this Golden Sun Recompiled.app, in a home folder of its own")
    a = ap.parse_args(argv)
    if sys.platform != "darwin":
        print("Only on a Mac: hands.mm works inside macOS's own window code.")
        return 3
    held_lock, found = build.lock(), run.roms(a.rom)        # noqa: F841
    if not found:
        print("No ROM of these games found. Name yours with --rom FILE.")
        return 3
    os.makedirs(WORK, exist_ok=True)
    game.setup(os.path.join(build.OUT, "work"))
    game.screen()
    for i, which in enumerate(found):
        game.use(which, a.exe[i] if i < len(a.exe) else build.game(which, found[which]), found[which])
        STATE[which] = os.path.join(WORK, which + ".state")
        if not os.path.exists(STATE[which]):
            with FACTS[which]() as g:
                g.new_game(skip_opening=True)
                g.run(60)
                g.store(STATE[which])
    cases = [(w, c) for w in found for c in CHECKS if a.only in f"{w} {c.__name__.replace('_', ' ')}"]
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(one, cases))
    if a.launcher:
        rows += [launcher(os.path.abspath(a.launcher), w) for w in found if a.only in w + " launcher"]
    with open(os.path.join(WORK, "window.json"), "w", encoding="utf-8") as f:
        json.dump(dict(run.about(found), what="window", rows=[run.shareable(r) for r in rows], other_program=bool(a.exe)), f, indent=1)
    good = [r["ok"] for r in rows]
    print(f"{'PASSED' if all(good) and good else 'FAILED'}: {sum(good)} of {len(good)} passed. Pictures and logs: {WORK}")
    return int(not (good and all(good)))
