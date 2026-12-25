# Tests

One command says whether a change broke something:

```text
python3 scripts/test/run.py engine                    no ROM needed
python3 scripts/test/run.py game --rom GAME.gba       after each change to the engine or The Broken Seal
python3 scripts/test/run.py full --rom GAME.gba --checkpoints DIR      before a release
```

It prints a line for each check and, for one that failed, what the game did and what was expected.
Exit code 0: everything passed. 1: something failed. 3: it could not run (no ROM, no
checkpoints).
`--only fight` runs the checks whose name holds that word. Needs Python 3.10, CMake, Ninja and what the game's own
build needs (GCC 15 on Linux and Windows). On a Mac it needs a tree that builds there.

| Set | What it does | Time |
|---|---|---|
| `engine` | builds the engine, the launcher and the ROM tools; runs every CTest test, with the recompiled processor tests of [gba-tests](https://github.com/jsmolka/gba-tests) (MIT, fetched once) | about 1 minute from nothing, then half a minute |
| `game` | builds The Broken Seal from your ROM and plays: New Game, the world map, walking into Vale, the menu, a random fight and Cure, saving and Continue, a savestate, sound, and the wide views | 2 minutes from nothing, then 20 s |
| `full` | also plays from recorded checkpoints through the whole story: every place, boss, summon, level-ups | 35 minutes; 19 at one size (`--only 480x320`) |

Times are from an 18-core Mac. On Linux the drawing is done by the graphics card, or without one in software, which is
slower; without a screen the tests start `xvfb-run` themselves.

`game` needs no save: it starts at the title screen. `full` needs a folder of checkpoints, which hold game data and are
not in this repository; without them it does not run (exit code 3).

One run at a time in a checkout: they share the build folders.

## Did two builds do the same?

The same button presses give the same game, down to the last byte of its memory. `game` notes a hash of the whole
memory at 22 moments, so two builds or two computers can be compared:

```text
python3 scripts/test/run.py compare before.json after.json
```

The reports are `The Broken Seal/build/tests/work/game.json`. A change that is meant to alter the game or its timing
will differ here; one that only touches drawing, the launcher or another system must not.

## Writing one

A scene is a function in `scenes.py`. It presses buttons, asks the game's memory what is true, and returns what was
wrong:

```python
def travel(view, mark):
    with Game(view) as g:
        g.new_game(skip_opening=True)
        g.run(80, "U")                  # hold UP for 80 frames
        g.run(200)
        return [] if g.room() == 5 else [f"walking up into Vale led to room {g.room()}, not 5"]
```

Then break what it checks once and see it fail.

## What this does not show

It does not open a real window or the launcher, use a real controller or play through speakers, and only an ear can
tell whether music sounds right. It covers The Broken Seal; of The Lost Age nothing is played yet. A picture is only
checked for being blank or having undrawn parts, not for looking right.

ROMs, saves, savestates, pictures and code made from the ROM stay in `The Broken Seal/build`, which Git ignores.
Do not commit them.
