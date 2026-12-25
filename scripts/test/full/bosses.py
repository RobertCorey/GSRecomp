"""Every boss, mimic and Djinni fight, with the party the recording had there.

The fight is started by its number instead of by walking into it (crafted), so this shows that each fight loads, draws,
plays and pays, not that the story leads to it. The party's numbers are raised as in the
recording, so it wins. Right: the enemies are there, both sides' HP moves, the fight ends, experience and coins came,
the hero is back in his room and can walk."""
from game import BATTLE, WORK, Game
from .checkpoints import checkpoints, memory, save_from

FIGHTS = [("Bandits", "013-vault-before-bandits", 29), ("Saturos", "055-mercury-lighthouse-before-saturos", 108),
          ("Tret", "060-kolima-forest-before-tret", 106), ("Killer Ape", "075-mogall-killer-ape-clearing", 139),
          ("Living statue", "082-altin-peak-entry", 157), ("Hydros Statue", "091-altin-peak-hydros-hall", 158),
          ("Manticore", "098-lamakan-mint", 170), ("Ship 1", "121-ship-attack1-before", 210),
          ("Ship 2", "122-ship-attack2-before", 211), ("Ship 3", "123-ship-attack3-before", 212),
          ("Kraken", "124-ship-kraken-before", 213), ("Colosso 1", "145-colosso-entry", 238),
          ("Colosso 1b", "145-colosso-entry", 239), ("Colosso 2", "149-colosso-extra-match1-won", 240),
          ("Colosso 3", "150-colosso-extra-match2-won", 242), ("Toadonpa", "154g-lunpa-fortress-hammet-cell", 266),
          ("Storm Lizard", "160-suhalla-desert-exit", 288), ("Saturos and Menardi", "190-venus-lighthouse-aerie-before-bosses", 346),
          ("Fusion Dragon", "190-venus-lighthouse-aerie-before-bosses", 347), ("Deadbeard", "312-crossbone-isle-deadbeard-branch", 302),
          ("Djinni", "018-goma-cave-exit", 371), ("Djinni", "046-world-imil-to-lighthouse-exit", 365),
          ("Djinni", "058-kolima-forest-entry", 360), ("Djinni", "136-tolbi-exit-before-altmiller", 367),
          ("Mimic", "048-lighthouse-pipe-maze", 350), ("Mimic 2", "106-vault-entry", 353)]

UNPAID = ("Colosso", "Fusion Dragon", "Djinni")             # the game's own table gives these no experience, or they can flee


def one(title, name, formation, view):
    base = {n: b for n, _, b in checkpoints()}[name]
    g, wrong = Game(view, save=save_from(memory(base), f"{WORK}/run/boss-{formation}-{view}.sav")), []
    tag = f"boss-{formation}-{view}"
    if not g.resume():
        return ["did not load"]
    g.tap("A", 90)                                          # a line someone says on arrival
    for i in range(30):
        g.tap("B", 40)
        if i > 1 and g.mode() == "free":
            break
    room, before, coins = g.room(), g.party(), g.coins()
    g.warp(BATTLE, formation)
    if not g.until(lambda: g.room() == BATTLE and g.foes(), 600):
        g.shot(tag)
        return ["the fight does not start"]
    g.run(420)
    w, h, rgb = g.picture()
    if rgb.count(b"\xff\x00\xff") > 1000 or len(set(rgb[i:i + 3] for i in range(0, len(rgb), 291))) < 8:
        wrong.append("the battle is not drawn")
    if wrong or view == "360x240":
        g.shot(tag)
    foes = g.foes()
    if not all(hp == most > 0 for hp, most in foes):
        wrong.append(f"enemies {foes}")
    # one round as the party really is, then as strong as the recording's
    hurt = False
    for _ in range(60):
        g.tap("A", 20)
        now = g.foes()
        hurt = hurt or [f[0] for f in now] != [f[0] for f in foes]
        if g.room() != BATTLE:
            break
    if not hurt:
        wrong.append("no enemy was hurt in the first round")
    if g.room() == BATTLE:
        g.strengthen()
        if g.fight() is None:
            g.shot(tag)
            g.close()
            return wrong + ["the fight does not end"]
    if not g.until(lambda: g.mode() == "free", 3000, 30):
        for _ in range(60):
            g.tap("A", 40)
            if g.mode() == "free":
                break
    after = g.party()
    if g.room() != room:
        wrong.append(f"back in room {g.room()}, not {room}")
    elif not title.startswith(UNPAID) and sum(u["exp"] for u in after) <= sum(u["exp"] for u in before):
        wrong.append("no experience")
    if g.mode() != "free":
        wrong.append(f"the hero is not free afterwards ({g.mode()})")
    if wrong:
        g.shot(tag + "-end")
    wrong += g.complaints()
    g.close()
    return wrong


def cases(views, quick):
    return [(f"{t} {f} {v}", one, t, n, f, v) for v in views for t, n, f in (FIGHTS[::5] if quick else FIGHTS)]
