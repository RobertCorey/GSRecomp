"""The Djinn Tracker and the Treasure Tracker: what their two windows would show, which nobody sees in these tests, against the game's memory."""
import struct

GIFT, MIMIC, FOUNTAIN, TABLET, COINS = 0x10000, 0x10001, 0x10002, 0x1A, 1 << 31      # shared_game/treasure_tracker_types.h
SUMMONS = 0x0200024C                                        # The Lost Age's summons, a bit each
ALL = {"tbs": (28, 212), "tla": (72, 287)}                  # Djinn and treasures


def lists(g):
    """What the two windows would show now."""
    return g.c(cmd="game_report")["report"]


def ticked(report):
    """{(flag, sort of place)} of the treasures that are shown as taken."""
    return {(t["flag"], t["sub"]) for t in report["treasures"] if t["line"].startswith("x ")}


def contents(report):
    """{flag: what is said to be there} for everything with a flag of its own."""
    return {t["flag"]: ("coins", t["reward"] & ~COINS) if t["reward"] & COINS else ("item", t["reward"])
            for t in report["treasures"] if t["sub"] not in (MIMIC, FOUNTAIN, TABLET)}


def held(g, heroes):
    """The Djinn of these heroes, each as the flag of the place where the usual game has it."""
    return {0x30 + 20 * element + i for who in heroes for element, bits in enumerate(struct.unpack("<4I", g.read(g.UNITS + 332 * who + 0xF8, 16)))
            for i in range(20) if bits >> i & 1}


def agree(g, run=b""):
    """Do both lists say what the game's memory says? In a run with Djinn a place counts once it is empty, whoever came."""
    report, wrong = lists(g), []
    shows = {d["flag"] for d in report["djinn"] if d["have"]}
    want = {d["flag"] for d in report["djinn"] if g.flag(d["flag"])} if any(run) else \
        held(g, g.members()) | {f for f in held(g, range(8)) if g.flag(f)}      # one who is away (at Colosso, everybody but Isaac) keeps what was found
    if shows != want:
        wrong.append(f"the Djinn Tracker shows {sorted(shows)}, not {sorted(want)}")
    counted = sum(sum(g.read(g.UNITS + 332 * who + 0x118, 4)) for who in g.members())      # the game's own count
    if counted != len(held(g, g.members())):
        wrong.append(f"the heroes count {counted} Djinn and hold {len(held(g, g.members()))}")
    taken = {(t["flag"], t["sub"]) for t in report["treasures"]
             if (g.u8(SUMMONS + (t["flag"] >> 3)) >> (t["flag"] & 7) & 1 if t["sub"] == FOUNTAIN else g.flag(t["flag"]))}
    if ticked(report) != taken:
        wrong.append(f"the Treasure Tracker ticks {sorted(ticked(report) ^ taken)} wrongly")
    lines = [t["line"].startswith("x ") for t in report["treasures"]]
    titles = f"Djinn  {len(shows)}/{ALL[g.which][0]}", f"Treasures  {sum(lines)}/{ALL[g.which][1]}"
    if (report["djinn_title"], report["treasure_title"]) != titles or len(lines) != ALL[g.which][1]:
        wrong.append(f"the titles say {report['djinn_title']} and {report['treasure_title']}, not {titles}")
    return wrong
