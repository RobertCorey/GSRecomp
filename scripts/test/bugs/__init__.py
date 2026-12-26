"""One file for each bug that was fixed or is waiting for its fix, so that it stays fixed and pull requests do not touch the
same file. Each file has

    check(G, view, mark)    returns what is wrong, best nothing, like a scene in scenes.py; G is the game's class
    GAMES, VIEWS            where it runs: any of Game (The Broken Seal) and LostAge, and screen sizes
    KNOWN                   only while the fix is missing: what the check says because of the bug, and where the fix is.
                            Such a check is run and listed but fails the run only when it says something else, or nothing.
                            Take the line out with the fix.

New: copy a file here, see it fail, fix the bug, and let `run.py prove` show both."""
import functools
import importlib
import pkgutil


def cases(which):
    """[(name, scene, view, known)] for a game."""
    out = []
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        module = importlib.import_module("." + m.name, __package__)
        for G in module.GAMES:
            if G.which == which:
                name = "bug " + ("lost age " if which == "tla" else "") + m.name.replace("_", " ")
                out += [(f"{name} {view}", functools.partial(module.check, G), view, getattr(module, "KNOWN", None))
                        for view in module.VIEWS]
    return out
