"""Saved points of real play for the full set: work RAM images with a manifest, made by a recorded playthrough.

They hold game data, so they are not in the repository. GSR_TEST_CHECKPOINTS names their folder; without one the suites
that need them report "skipped". save_from() puts a memory image into a save file of the game's own format, so the game
loads it from its own title screen and Continue menu."""
import glob
import json
import os
import re
import struct

CHECKPOINTS = os.path.abspath(os.path.expanduser(os.environ.get("GSR_TEST_CHECKPOINTS", "checkpoints")))


def checkpoints():
    """[(name, row of its manifest, path without suffix)], the recorded playthrough in story order."""
    out = {}
    for front in ("front2", "front1"):
        path = f"{CHECKPOINTS}/{front}/manifest.jsonl"
        if not os.path.exists(path):
            continue
        for line in open(path):
            row = dict(json.loads(line), front=int(front[-1]))   # some rows name the other one
            base = f"{CHECKPOINTS}/{front}/states/{row['name']}"
            if os.path.exists(base + ".ew"):
                out[row["name"]] = (row["name"], row, base)
    return list(out.values())


_films = {}


def film(row, frames=None):
    """What the recording did from this checkpoint on: (key masks, one a frame; {frame: [(address, bytes)]}). The
    writes are the recording's own switches: random fights off while solving, stronger stats in its fights. The film
    is the longest later one that has this checkpoint's own as its beginning (the line was rewound and has branches)."""
    front = f"{CHECKPOINTS}/front{row['front']}"
    if front not in _films:
        _films[front] = {os.path.basename(p): open(p, "rb").read() for p in glob.glob(front + "/*.mv")}
    films = _films[front]
    own = films.get(f"mv-{row['name']}.mv")
    if own is None:
        return [], {}
    later = sorted(((len(b), n) for n, b in films.items() if len(b) > len(own) and b.startswith(own)), reverse=True)
    if not later:
        return [], {}
    keys = [int(x) for x in films[later[0][1]][len(own):].split()][:frames]
    first, writes = row["mf"], {}
    if os.path.exists(f"{front}/{later[0][1]}.ev"):
        for line in open(f"{front}/{later[0][1]}.ev"):
            at, _, what = line.partition(" ")
            at = int(at) - first
            if 0 <= at < len(keys):
                out = writes.setdefault(at, [])
                for size, addr, value in re.findall(r"emu:write(8|16|32)\((\d+), ?(\d+)\)", what):
                    out.append((int(addr), int(value).to_bytes(int(size) // 8, "little")))
                for addr, keep, set_ in re.findall(r"emu:write8\((\d+), \(emu:read8\(\d+\) & (\d+)\) \| (\d+)\)", what):
                    out.append((int(addr), (int(keep), int(set_))))
    return keys, writes


def save_from(mem, path):
    """A save file holding one game, file 1, as the game's own save routine would write it from this memory.

    Part n (0 to 2) is work RAM from 0x02000000 behind a header with its byte sum, part n+3 the 0xFF0 bytes from
    0x02001000. In front stand the lines the file list shows, and the play time twice, which must agree. Of the
    people in the room only the hero is written: he stands where he stood, the others where the room puts them.
    The place name in the file list is not right: the game looks it up in a table of its own."""
    m = bytearray(mem[:0x2000])
    def u32(a): return struct.unpack_from("<I", mem, a - 0x02000000)[0]
    lead, stamp, time_ = m[0x434], 0x1652, max(struct.unpack_from("<I", m, 0x244)[0], 3600)
    unit = 0x500 + 332 * lead
    members = [i for i in dict.fromkeys(m[0x438:0x43C]) if m[0x40] >> i & 1] or [0]
    struct.pack_into("<II", m, 0x240, stamp, time_)
    struct.pack_into("<I", m, 0x1100, time_)
    m[:0x30] = struct.pack("<12sBBHII4s5sbbBBBHII", bytes(m[unit:unit + 12]), m[unit + 15], m[unit + 0x129],
                           m[0x40C], time_, struct.unpack_from("<I", m, 0x250)[0], bytes(4),
                           bytes(members + [255] * (5 - len(members))), 0, 0, 0, m[0x445], m[0x446], stamp, 0, 0)
    m[0x61] &= 0xFD
    m[0x1104:0x1124] = b"\xff" * 32
    actor = u32(mem_field(mem) + 0x14 + 4 * lead) if mem_field(mem) else 0
    if 0x02000000 <= actor < 0x0203FF00:
        a = actor - 0x02000000
        m[0x1104] = lead
        m[0x1124:0x1124 + 0x70] = mem[a:a + 0x70]
        m[0x1F24], m[0x1F44], m[0x1F64] = 1, 1, 2           # standing, with a shadow, over the second layer
        m[0x41C:0x428] = mem[a + 8:a + 20]
        struct.pack_into("<H", m, 0x42C, mem[a + 0x22])
    struct.pack_into("<I", m, 0x2C, sum(struct.unpack_from("<968I", m, 0x40)) & 0xFFFFFFFF)
    out = bytearray(b"\xff" * 0x10000)
    for sector, part, off in ((0, 0, 0), (1, 3, 0x1000)):
        body = bytes(m[off:off + 0xFF0])
        out[sector * 0x1000:sector * 0x1000 + 0x1000] = struct.pack("<7sBHHI", b"CAMELOT", part, sum(body) & 0xFFFF, 1, 0) + body
    with open(path, "wb") as f:
        f.write(out)
    return path


def mem_field(mem):
    """The field's work, from a checkpoint's memory (work RAM, then internal RAM)."""
    w = struct.unpack_from("<I", mem, 0x40000 + 0x1EBC)[0] if len(mem) > 0x40000 else 0
    return w if 0x02000000 <= w < 0x0203FF00 else 0


def memory(base):
    return open(base + ".ew", "rb").read() + open(base + ".iw", "rb").read()
