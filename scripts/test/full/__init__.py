"""The full set: the whole story, from checkpoints of recorded play (see checkpoints.py). For a release, not for each change."""
import importlib
import os

from . import checkpoints

SUITES = ("saves", "ownsave", "states", "playon", "bosses", "summons", "levels")
VIEWS = ("240x160", "360x240", "480x320")


class Skip(str):
    """Returned alone by a test that had nothing to test, with the reason."""


def cases(folder):
    """[(name, scene, view)] as in scenes.py; none without checkpoints."""
    checkpoints.CHECKPOINTS = os.path.abspath(os.path.expanduser(folder or os.environ.get("GSR_TEST_CHECKPOINTS", "")))
    if not (folder or os.environ.get("GSR_TEST_CHECKPOINTS")) or not checkpoints.checkpoints():
        return []
    out = []
    for suite in SUITES:
        module = importlib.import_module("." + suite, __package__)
        for title, test, *args in module.cases(VIEWS, False):
            out.append((f"{suite}: {title}", lambda view, mark, test=test, args=args: test(*args), None))
    return out
