"""The Lost Age: Yes to "Name the other characters?" went past Jenna's naming screen, unless A was let go at once. The question hides the
buttons from the game while it is open; the A that closed it was still down afterwards and looked like a new press, on Jenna's END."""
from game import LostAge

GAMES, VIEWS = (LostAge,), ("240x160",)
JENNA, SHEBA = 5, 6


def check(G, view, mark):
    """The last letter taken off on the screen that comes after Yes must be missing in Jenna's name."""
    wrong = []
    for held in (1, 4, 25):
        with G(view) as g:
            g.run(700)
            for key in "ST A".split():
                g.tap(key, 60, 6)
            g.run(held, "A")
            g.run(120)
            g.shot(f"after Yes {held}")
            g.tap("B", 40)
            g.tap("ST", 40)
            g.tap("A", 150)
            names = [g.unit(i)["name"] for i in (JENNA, SHEBA)]
            g.shot(f"then {held}")
            if names[0] == "Jenna" or names[1] != "Sheba":
                wrong.append(f"A held for {held} frames on Yes: a letter off on the next screen, and the names are {', '.join(names)}")
    return wrong
