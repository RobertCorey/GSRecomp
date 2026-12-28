"""The recompiled game and the original ROM side by side: the same buttons, and after every frame the same memory.

Pair starts the original from a savestate of the recompiled game, so any moment will do. Both then play frame by frame.
While they need the same number of screen refreshes for a frame of play, all of their work RAM must agree, but for what
an interrupt left behind on the stack. Where one of them takes a refresh longer (loading a room), the sound and what
counts refreshes move apart, and that is no fault: they are brought back to the same frame of play, what the game itself
knows is compared, and the original goes on from the recompiled game's savestate again."""
import os
import struct

import game
from .emulator import Original, OriginalLostAge

# The game's own count of frames of play; the random numbers; where the stack may hold leftovers.
FRAMES = {"tbs": 0x03001E40, "tla": 0x0300122C}
REFRESHES = {"tbs": 0x03001800, "tla": 0x03001100}         # the game's count of screen refreshes
REST = {"tbs": 0x08003324, "tla": 0x0801353A}              # here it waits for the next refresh, its frame's work done
PEOPLE = {"tbs": (66, 0x70), "tla": (80, 0x80)}            # how many the place's list holds, from its sixth word on, and the size of one
SEED = {"tbs": 0x03001CB4, "tla": 0x030011BC}
LEFTOVERS = {"tbs": [(0x03007800, 0x03008000), (0x030009A0, 0x030009A8)], "tla": [(0x03007800, 0x03008000), (0x030009A0, 0x030009A8)]}
# What goes by refreshes and not by frames of play: the sound, the counts of refreshes, and how far a frame's work gets.
# 0x02002090 is how many copies wait for the next refresh; what they are is compared.
BY_REFRESH = {"tbs": [(0x02002090, 0x02002094), (0x02003000, 0x02005000), (0x03000990, 0x030009B0), (0x03000DF8, 0x03001804), (0x03001CCC, 0x03001CD4), (0x03001D28, 0x03001D2C),
                      (0x03001E44, 0x03001E48), (0x03001B00, 0x03001B04)],
              "tla": [(0x02003000, 0x02007800), (0x03000990, 0x030009B0), (0x03000AE8, 0x03000D40), (0x03001100, 0x03001104),
                      (0x030011D4, 0x030011DC), (0x03001138, 0x03001144), (0x03001184, 0x03001188), (0x03001230, 0x03001234), (0x03001158, 0x0300117C), (0x03006FC0, 0x03007800)]}
# The list of save files: the recompiled game's has nine and its own autosave, so while it is open nothing is compared.
FILE_BOX = {"tbs": (0x08020244, 0x080207C0), "tla": (0x08043CD8, 0x08044340)}
# Where the Pause menu's routine waits for a choice. Its row "Quality of Life" has more letters than "Sleep", and each is a sprite.
PAUSE = {"tbs": 0x0802950B, "tla": 0x0804E0DB}
QUALITY = struct.pack("<II", 0x514F4C4D, 0xFFFFFFFF ^ 0x514F4C4D)  # on the stack while its Quality of Life page, in place of Sleep, is open
# What a save holds: story flags, coins, the party and what it carries. This must agree at any speed.
KEPT = (0x02000040, 0x02001000)
HARD = 0x02000045, 0x40                                    # The Lost Age's flag 0x2E, see new_game()
# Its own options that change how the game plays, set to the original's way.
ORIGINAL_WAY = {"WalkingCharacter": 1}                     # it lets the party's first member walk, the original the hero
# What the console answers when a game reads where its BIOS is: the first after a call of it, the second after an interrupt. The
# Broken Seal copies it through an empty pointer into a word of each person that a place leaves unused.
BIOS_LINES = {0xE3A02004, 0xE55EC002}
EWRAM, IWRAM = 0x02000000, 0x03000000


def where(i):
    return EWRAM + i if i < 0x40000 else IWRAM + i - 0x40000


def index(a):
    return a - EWRAM if a < IWRAM else a - IWRAM + 0x40000


def word(ram, i):
    return struct.unpack_from("<I", ram, i)[0]


# The console's own way of drawing, not the graphics card's.
PLAIN = dict(GSR_GPU_FIELD="0", GSR_GPU_FIELD_ONLY="0", GSR_GPU_FIELD_WIDE="0", GSR_HOST_EFFECTS="0")


def pixels(a, b, most=12):
    """How many pixels of two pictures differ, and where. Mixed colours may be rounded differently: up to `most`."""
    w, h, a = a
    b, off = b[2], []
    for y in range(h):
        row, other = a[y * w * 3:(y + 1) * w * 3], b[y * w * 3:(y + 1) * w * 3]
        if row != other:
            off += [(i // 3, y) for i in range(0, w * 3, 3)
                    if max(abs(row[i] - other[i]), abs(row[i + 1] - other[i + 1]), abs(row[i + 2] - other[i + 2])) > most]
    return off


class Pair:
    def __init__(self, which, warm=900, pictures=0, name="", card=False, **more):
        """pictures: compare them too, every so many frames. card: those that the graphics card draws,
        a frame behind the console's. name: of the pictures it leaves where something differs."""
        self.name, self.broken = name, False
        self.which, self.pictures, self.drawn, self.streak, self.unlike = which, pictures, 0, 0, []
        self.previous = self.last = b"", b""
        self.card, self.seen = card and bool(pictures), None    # seen: the original's picture of the frame before
        if pictures and not card:
            more["env"] = {**PLAIN, **(more.get("env") or {})}
        self.g = (game.Game if which == "tbs" else game.LostAge)(options=ORIGINAL_WAY, **more)
        run, self.ran = self.g.run, 0                       # ran: frames that the recompiled game has played

        def counted(n, keys=""):
            self.ran += n
            return run(n, keys)
        self.g.run = counted
        self.o = (Original if which == "tbs" else OriginalLostAge)()
        self.o.quiet = True
        self.o.run(warm)                                    # its sound must be running before it can take over a game
        self.g.quiet = True
        self.parts = [self.stretches(LEFTOVERS[which]), self.stretches(LEFTOVERS[which] + BY_REFRESH[which])]
        self.blips, self.level = [], False                 # level: the last two states on disk are the same moment
        self.found, self.late, self.frames, self.early, self.boxed = [], [], 0, False, False
        self.met, self.after = b"", []                      # after: the rows of .late where seed, place or people differ, by name
        self.sent, self.following = "", False               # the buttons of the last step; is it a recording, see follow()
        self.held = ""                                      # the buttons of the last frame, also from one play() to the next
        self.gap = False                                    # in_the_gap() was so in a frame that is not compared
        self.shut = -99                                     # when the last of those pages was left
        self.paused = -99                                   # when the Pause menu was last seen open
        self.slower = []                                    # refreshes the recompiled game needed more, each time they came apart
        self.pc_g = self.pc_o = self.sp_g = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.g.close()
        self.o.close()

    def new_game(self, **more):
        """New Game in the recompiled game. "Skip Opening" also sets the original's flag for its Hard level; the
        recompiled game has its own Hard Mode and clears that flag at the first enemy, the original would obey it."""
        self.g.new_game(**more)
        if self.which == "tla":
            at, bit = HARD
            self.g.poke([(at, bytes([self.g.u8(at) & ~bit]))])

    def kept(self, d):
        """The differences in what a save holds or in the enemies of a battle."""
        areas = [KEPT]
        foes = self.g.u32(self.g.FOES)
        if self.g.battle() and EWRAM <= foes < EWRAM + 0x3F000:
            areas.append((foes, foes + 5 * 332))
        return [x for x in d if any(a <= x[1] and x[0] < b for a, b in areas)]

    def settled(self, keys="", most=30):
        """A blow is counted in the middle of a slow frame, so one game may have it a frame before the other. True when what a
        save holds and the enemies agree again within a few frames."""
        for _ in range(most):
            self.g.run(1, keys)
            self.o.run(1, keys)
            self.frames += 1
            if not self.kept(self.differences(self.ram(self.g), self.ram(self.o), True)):
                return True
        return False

    def bubbles(self, a):
        """The Lost Age: where the first of the 24 bubbles is that in_the_gap() is about, None when there are none."""
        first = word(a, index(0x030000E0)) + 0x50 if self.which == "tla" else 0
        if 0x02000000 <= first < 0x02040000 - 24 * 0x48 or 0x03000000 <= first < 0x03008000 - 24 * 0x48:
            first = index(first)
            if any(word(a, i + 0x34) == 0x080D7B05 for i in range(first, first + 24 * 0x48, 0x48)):
                return first
        return None

    def in_the_gap(self):
        """The Lost Age moves the bubbles of a Psynergy (0x080D7B04) with a slip of its own: it gives its stack back with
        "add sp" and reads the new Z from there two instructions later. An interrupt in between leaves a return address in its
        place, and the bubble is off the screen for a frame. That happens to both games, by chance in other frames."""
        a, b = self.last
        first = self.bubbles(a)
        return first is not None and any(word(a, i + 0x34) == word(b, i + 0x34) == 0x080D7B05 and
                                         (word(a, i + 8) == 0x030001BD) != (word(b, i + 8) == 0x030001BD)
                                         for i in range(first, first + 24 * 0x48, 0x48))

    def early_markers(self):
        """In a fight, the menu to choose a target keeps x, y, flags and a place for its cursor on the stack, and reads that
        place before it has set it. When a 0 was left there, its flag to move (1) stays set, and the markers of the others show
        a frame early. That happens to both games, by chance in other fights. The flags are 2 and 3 for a frame then. The Lost Age
        has the same code, but no fight there was ever seen to differ by it."""
        a, b = self.previous
        low, high = index(0x03007800), index(0x03007F00)
        return bool(a and b) and self.which == "tbs" and self.g.battle() and any(
            word(a, i) ^ word(b, i) == 0x10000 and word(a, i) >> 17 == 1 for i in range(low, high, 4) if a[i:i + 4] != b[i:i + 4])

    def parts_of_play(self, d, a):
        """The differences in the random numbers, in the place's own data, and in the people and things that stand in it: three
        lists by name, without the empty ones. a: the recompiled game's memory that d is from."""
        field = word(a, index(self.g.FIELD))
        areas = {"seed": [(SEED[self.which], SEED[self.which] + 4)]}
        if EWRAM <= field < EWRAM + 0x3F000:
            count, size = PEOPLE[self.which]
            actors = struct.unpack_from(f"<{count}I", a, index(field) + 20)     # the party's are listed before the others'
            areas["place"] = [(field, field + 0x200)]
            areas["people"] = [(x, x + size) for x in actors if EWRAM <= x < EWRAM + 0x3FF00]
        d = [x for x in d if not (x[0] == x[1] and {x[2], x[3]} == BIOS_LINES)]
        found = {name: [x for x in d if any(low <= x[1] and x[0] < high for low, high in those)] for name, those in areas.items()}
        return {name: those for name, those in found.items() if those}

    def about_play(self, d):
        """True when one of them differs. A bubble that is off the screen for a frame changes what is drawn, and none of these."""
        return bool(self.parts_of_play(d, self.last[0]))

    def off_the_stack(self, d):
        """The games copy some bytes from the stack that they never set, such as the character widths of a window's unused
        lines. An interrupt left them there, sooner in one game than in the other: each side's value was at one and the same
        place of its own stack, now or a frame ago."""
        a, b = self.last
        halves = [index(x[0]) + i for x in d for i in range(0, x[1] - x[0] + 4, 2)]
        halves = [i for i in halves if a[i:i + 2] != b[i:i + 2]]
        low, high = index(0x03007800), index(0x03007F00)
        return all(any(p[j:j + 2] == a[i:i + 2] and q[j:j + 2] == b[i:i + 2] for p, q in (self.last, self.previous) for j in range(low, high, 2))
                   for i in halves)

    @staticmethod
    def stretches(but):
        """The memory that is compared: all but these."""
        out, at = [], 0
        for a, b in sorted((index(a), index(b)) for a, b in but):
            if a > at:
                out.append((at, a))
            at = max(at, b)
        return out + [(at, 0x48000)] * (at < 0x48000)

    def by_refresh(self, x):
        """Is a difference all in what goes by refreshes?"""
        return any(a <= x[0] and x[1] < b for a, b in BY_REFRESH[self.which])

    def ram(self, x):
        """Work RAM and the chip's own, by way of a savestate: much faster than asking for it."""
        path = x.dir + "/pair.st"
        if os.path.exists(path):
            os.replace(path, x.dir + "/before.st")          # leap() goes back to it
        x.store(path)
        with open(path, "rb") as f:
            b = f.read()
        if x is self.o:                                     # mGBA's format, version 11; it counts what it has fetched ahead
            self.pc_o = word(b, 0x5C) - (2 if word(b, 0x60) & 32 else 4)
            return b[0x21000:0x61000] + b[0x19000:0x21000]
        at, out = 52, b""
        while at < len(b):
            size, name = word(b, at + 4), b[at:at + 4]
            if name == b"CPU0":
                self.pc_g, self.sp_g = word(b, at + 8 + 60), word(b, at + 8 + 52)
            elif name == b"BUS0":
                out = b[at + 8:at + 8 + 0x48000]
            elif name == b"IO_0":                           # it can stop just before the refresh's routine instead of after it
                self.early = bool(b[at + 8 + 0x200] & b[at + 8 + 0x202] & 1)
            at += 8 + size
        return out

    def leave_quality(self, a):
        """Out of the Quality of Life page by B, before a press changes anything there. True when it was open."""
        if QUALITY not in a[index(self.sp_g & ~3):index(0x03007F00)] or self.sp_g < 0x03006000:
            return False
        for i in range(40):
            self.g.run(1, "B" * (i % 20 < 4))
        return True

    def file_box(self, a):
        """Is the list of save files open in the recompiled game: is its routine among those that wait on the stack?"""
        low, high = FILE_BOX[self.which]
        return any(low < word(a, i) < high for i in range(index(self.sp_g & ~3), index(0x03007F00), 4)) if self.sp_g > 0x03006000 else False

    def pause_menu(self):
        """Was the Pause menu open in the recompiled game in the last few frames?"""
        a = self.last[0]
        if self.sp_g > 0x03006000 and any(word(a, i) == PAUSE[self.which] for i in range(index(self.sp_g & ~3), index(0x03007F00), 4)):
            self.paused = self.frames
        return self.frames - self.paused < 9

    def together(self):
        """The original goes on from where the recompiled game is. False where that cannot be (inside the BIOS)."""
        path = self.g.dir + "/adopt.st"
        self.level = False                                  # leap() must not go back to a moment before this one
        for _ in range(30):
            self.ram(self.g)
            if self.early:
                self.g.run(1)
                continue
            self.g.store(path)
            try:
                self.o.adopt(path)
                return True
            except RuntimeError as e:
                if "BIOS" not in str(e):
                    raise
                self.g.run(1)
        return False

    def differences(self, a, b, late=False):
        """[(first address, last address, value here, value in the original)] of runs of words that differ."""
        out = []
        for start, end in self.parts[late]:
            if a[start:end] == b[start:end]:
                continue
            for block in range(start, end, 256):
                stop = min(block + 256, end)
                if a[block:stop] == b[block:stop]:
                    continue
                for i in range(block, stop, 4):
                    if a[i:i + 4] != b[i:i + 4]:
                        if out and i - out[-1][1] <= 16:
                            out[-1][1] = i
                        else:
                            out.append([i, i])
        return [(where(i), where(j), word(a, i), word(b, i)) for i, j in out]

    def step(self, keys=""):
        """One frame in both. Returns the differences, [] when there are none, None when they cannot be compared now: one
        is in the middle of its work, or needed more refreshes for it."""
        self.g.run(1, self.sent if self.early and not self.following else keys)     # just before the refresh's routine: that one
        self.sent = keys                                    # still has the buttons that the original had a frame ago
        self.seen = self.o.picture() if self.card else None
        self.chance = self.o.run(1, keys)["chances"] > 0
        self.frames += 1
        a = self.ram(self.g)
        if self.early:
            if self.bubbles(a) is not None:                 # one missed now is still a step behind when they are compared again
                self.last = a, self.ram(self.o)
                self.gap = self.gap or self.in_the_gap()
            return []
        if self.file_box(a) or self.leave_quality(a):
            self.boxed = True
            return []
        if self.boxed:
            self.boxed = not self.together()
            self.shut = self.frames
            return []
        b = self.ram(self.o)
        self.previous, self.last = self.last, (a, b)
        rest = REST[self.which]
        if a[index(FRAMES[self.which]):][:4] != b[index(FRAMES[self.which]):][:4] or \
           a[index(REFRESHES[self.which]):][:4] != b[index(REFRESHES[self.which]):][:4]:
            return None
        if self.pc_g != rest or self.pc_o != rest:
            return None if a != b else []
        return self.differences(a, b)

    def look(self):
        """Compares the pictures when it is time to; both have just been found alike in memory. A single frame may differ:
        the game writes tiles and sprites while the screen is drawn, and is then a few lines sooner or later. Pixels that stay
        different for eight frames are noted."""
        if not self.pictures or self.frames - self.drawn < (1 if self.streak else self.pictures):
            return
        self.drawn = self.frames
        off = set(pixels(self.g.picture(), self.seen or self.o.picture()))
        if self.g.mode() == "menu":                         # the Quality of Life page has its own icon in place of Sleep's
            off = {(x, y) for x, y in off if not (60 <= x <= 82 and 68 <= y <= 90)}
        self.off = off & self.off if self.streak else off
        self.streak = self.streak + 1 if self.off else 0
        if self.streak == 8:
            self.streak = 0
            off = self.off
            xs, ys = zip(*off)
            self.unlike.append((self.frames, self.g.room(), len(off), (min(xs), min(ys), max(xs), max(ys))))
            name = f"{self.name or self.which}-frame-{self.frames}"
            self.g.shot(name + "-here")
            game.png(os.path.join(game.WORK, "out", game.plain(name) + "-original.png"), *(self.seen or self.o.picture()))

    def leap(self, keys, n):
        """n frames with the same keys in one go. True when nothing differs after them; else both are back at the start."""
        if not self.level or self.streak:
            return False
        self.sent = keys
        self.g.run(n, keys)
        if self.card:
            self.o.run(n - 1, keys)
            self.seen = self.o.picture()
        self.o.run(1 if self.card else n, keys)
        a = self.ram(self.g)
        if not self.early and self.pc_g == REST[self.which]:
            b = self.ram(self.o)
            if self.pc_o == self.pc_g and not self.differences(a, b):
                self.frames += n
                self.last = a, b
                self.look()
                return True
            self.o.load(self.o.dir + "/before.st")
        else:
            self.o.load(self.o.dir + "/pair.st")
        self.g.load(self.g.dir + "/before.st")
        self.ran -= n
        self.level = False
        return False

    def catch_up(self, keys="", most=900):
        """After a None: on to a moment where both have done the same frames of play and wait. Then what differs, though
        what goes by refreshes may; None when there is no such moment."""
        rest, count = REST[self.which], index(FRAMES[self.which])
        refreshes = index(REFRESHES[self.which])
        for _ in range(most):
            a = self.ram(self.g)
            early = self.early
            b = self.ram(self.o)
            m, n = word(a, count), word(b, count)
            ready = self.pc_g == rest and not early
            if m == n and ready and self.pc_o == rest:
                self.met = a
                self.slower += (word(a, refreshes) - word(b, refreshes)),
                return self.differences(a, b, True)
            if m < n or (m == n and not ready):
                self.g.run(1, keys)
            if n < m or (m == n and self.pc_o != rest):
                self.o.run(1, keys)
            self.frames += 1
        return None

    def play(self, keys):
        """keys: one entry a frame. What differs while both keep the same time goes to .found, what differs after one
        needed longer to .late; then the original goes on from the recompiled game's state."""
        i, slow, wait = 0, 0, 0
        while i < len(keys):
            k, n = keys[i], 1
            if "SE" in k.split("+") and self.g.battle():    # changes the recompiled game's own battle speed
                i += 1
                continue
            if self.early and k != self.held and wait < 30: # it stands just before the refresh's routine, which reads the buttons:
                k, i, wait = self.held, i - 1, wait + 1     # new ones would count there, but in the original, which is past it,
            else:                                           # only at the next refresh
                self.held, wait = k, 0
            while n < 12 and i + n < len(keys) and keys[i + n] == k:
                n += 1
            if n > 1 and not slow and self.leap(k, n):
                i += n
                continue
            slow = max(0, slow - 1) if slow else n - 1
            i += 1
            d = self.step(k)
            self.level = d == [] and not self.early and not self.boxed
            gap = self.gap or bool(d) and self.in_the_gap()
            self.gap = self.gap and self.early
            if d == []:
                if self.level and self.pc_g == REST[self.which]:
                    self.look()
                continue
            if d and not self.kept(d) and (self.chance or self.off_the_stack(d) or (gap or self.early_markers() or self.pause_menu()) and not self.about_play(d) or self.frames - self.shut < 9):
                self.blips.append((self.frames, self.g.room(), d))
                self.together()
                self.level = False
                continue
            if d:                                           # one moment only: an interrupt came just before or after a write
                sound = all(map(self.by_refresh, d))
                at, again = self.frames, self.step(k)
                for _ in range(10 * sound):
                    if not again:
                        break
                    again = self.step(k)
                if again == []:
                    self.blips.append((at, self.g.room(), d))
                    continue
                if sound:                                   # each has its own clock for it: no two runs give a note the same channel
                    d = None
            late = None if d else self.catch_up(k)
            if late:
                parts = self.parts_of_play(late, self.met)
                if parts:
                    self.after.append((self.frames, self.g.room(), parts))
            wrong = d or (self.kept(late) if late is not None else [(0, 0, 0, 0)])  # they never met again
            if wrong and late and self.settled(k):
                wrong = None
                self.catch_up(k)
            row = (self.frames, self.g.room(), wrong or late)
            (self.found if wrong else self.late).append(row)
            if wrong and len(self.found) == 1 and self.name:
                self.g.shot(self.name + "-here")
                self.o.shot(self.name + "-original")
            self.together()
            self.level = False

    def follow(self, keys):
        """As play(), for the presses of a recording: they go by the recompiled game's own frames. What it plays while the two
        meet again is part of the recording, or the presses after it would come too late."""
        start, self.following = self.ran, True
        while self.ran - start < len(keys):
            at = self.ran - start
            n = 1
            while n < 120 and at + n < len(keys) and keys[at + n] == keys[at]:
                n += 1
            self.play(keys[at:at + n])
            if self.ran - start == at:                      # play() has left them out
                self.ran += n
