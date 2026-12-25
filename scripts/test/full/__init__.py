"""The full set: the whole story, from checkpoints of recorded play (see checkpoints.py). For a release, not for each change."""
import importlib
import os

from . import checkpoints

SUITES = ("saves", "ownsave", "states", "playon", "bosses", "summons", "levels")
VIEWS = ("240x160", "360x240", "480x320")


def cases(folder):
    """[(name, scene, view)] as in scenes.py, or [(name, None, reason)] for a suite that cannot run here."""
    checkpoints.CHECKPOINTS = os.path.abspath(os.path.expanduser(folder or os.environ.get("GSR_TEST_CHECKPOINTS", "")))
    if not (folder or os.environ.get("GSR_TEST_CHECKPOINTS")) or not checkpoints.checkpoints():
        return [(suite, None, "no checkpoints: name their folder with --checkpoints") for suite in SUITES]
    out = []
    for suite in SUITES:
        module = importlib.import_module("." + suite, __package__)
        for title, test, *args in module.cases(VIEWS, False):
            out.append((f"{suite}: {title}", lambda view, mark, test=test, args=args: test(*args), None))
    return out
