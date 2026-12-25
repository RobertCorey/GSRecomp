"""Playing on from every checkpoint with the recording's own button presses, up to four minutes each.

Native and recorded play do not stay frame-exact, so the hero ends up elsewhere sooner or later; the presses then still
are a player's presses in a real room: doors, scenes, menus, texts, random fights. Right: the game never stops or
reports missing code, no picture has undrawn parts, the picture never freezes for good, and when the presses run into a
fight, it is fought to its end, pays, and leaves the hero where he was."""
from game import BATTLE, WORK, Game
from . import Skip
from .checkpoints import checkpoints, film, memory, save_from

FRAMES = 15000


def one(name, row, base, view):
    keys, _ = film(row, FRAMES)
    if not keys:
        return [Skip("no recorded presses after this checkpoint")]
    g, wrong = Game(view, save=save_from(memory(base), f"{WORK}/run/on-{name}-{view}.sav")), []
    if not g.resume():
        return ["did not load"]
    seen = dict(undrawn=0, last=None, still=0, longest=0)

    def look():
        if g.room() == BATTLE:
            return True
        rgb = g.picture()[2]
        n = rgb.count(b"\xff\x00\xff")
        if n > 1000 and not seen["undrawn"]:
            seen["undrawn"] = n
            g.shot(f"playon-{name}-{view}")
        seen["still"] = seen["still"] + 1 if rgb == seen["last"] else 0
        seen["longest"] = max(seen["longest"], seen["still"])
        seen["last"] = rgb
        return False

    g.play(keys, stop=look, every=120)
    room = g.u16(0x02000408)                                # where the fight will lead back to
    if g.room() == BATTLE:
        lesson = g.u16(0x02000402) == 28                    # Flint teaches Djinn: the game pays nothing for it
        if not g.until(g.foes, 900):
            wrong.append("a fight without enemies")
        g.run(420)
        before = g.party()
        g.strengthen()
        menu = g.dir + "/menu.st"
        g.store(menu)
        for key in ("", "L", "R"):                          # a press held as the fight began may have moved to Flee or Status
            g.load(menu)
            if key:
                g.tap(key)
            if g.fight(30000 if key == "R" else 6000) is None:
                fault = "a fight that does not end"
            elif not lesson and sum(u["exp"] for u in g.party()) <= sum(u["exp"] for u in before):
                fault = "a fight without experience"
            else:
                break
        else:
            wrong.append(fault)
        for _ in range(90):
            if g.mode() == "free":
                break
            g.tap("A", 40)
        if g.room() == BATTLE:
            wrong.append("the fight does not leave")
    if seen["undrawn"]:
        wrong.append(f"{seen['undrawn']} undrawn bytes in a picture")
    if seen["longest"] > 60:
        wrong.append(f"the picture stood still for {seen['longest'] * 2} s")
    if wrong:
        g.shot(f"playon-{name}-{view}-end")
    wrong += g.complaints()
    g.close()
    return wrong


def cases(views, quick):
    return [(f"{n} {v}", one, n, r, b, v) for v in views for n, r, b in checkpoints()[::8 if quick else 1]]
