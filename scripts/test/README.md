# Tests

One command says whether a change broke something, on Linux, macOS and Windows:

```text
python3 scripts/test/run.py doctor      what this computer still needs, and how to get it
python3 scripts/test/run.py engine      no ROM needed
python3 scripts/test/run.py game        plays both games, built from your own ROMs
```

Put your ROMs in the checkout's `ROMs` folder, which Git ignores, or name them with `--rom FILE` or `GSR_TEST_ROM`. One game is
enough; the other is then skipped. The same checks run on other systems from one computer, see "Linux, Android and Windows" below.

It prints a line for each check and, for one that failed, what the game did and what was expected. Exit code 0: everything
passed. 1: something failed. 3: it could not run. `--only fight` runs the checks whose name holds that word, `--list` names them.

| Set | What it does | Time |
|---|---|---|
| `engine` | builds the engine, the launcher and the ROM tools; runs every CTest test, with the recompiled processor tests of [gba-tests](https://github.com/jsmolka/gba-tests) (MIT, fetched once) | about 1 minute from nothing, then half a minute |
| `game` | builds the games and plays: New Game, the world map, a town, the menu, a random fight, saving and Continue, a savestate, sound, the wide views, and a check for each old bug | 5 minutes from nothing, then 1 |
| `full` | also plays The Broken Seal from recorded checkpoints through the whole story: every place, boss, summon, level-ups | 35 minutes; 19 at one size (`--only 480x320`) |
| `window` | Mac only: both games in a real window, started as the launcher starts them: keys, a controller, full screen, sizes, view sizes, the F1 menu, pauses, quitting, a minute of steady play. `window keyboard` runs one check, `--launcher APP` adds the launcher of a packaged app | 20 minutes; leave its windows alone |

**Quicker, for work in between.** `run.py game --quick` plays New Game once for each game and view, and starts the checks that do not test the
start from a savestate of that moment, instead of sitting through logo, title and names again. The savestate is made by the build under
test in the same run and never kept. Checks about the start, New Game's answers, saves, savestates and options still play from power-on
(`BOOTS` in `run.py`, `quick` in `game.py`). The scoreboard does not count such a run, and before a release the set is played without it.
`run.py compare QUICK.json NORMAL.json` must find every moment the same; only the console's clock, which a savestate does not hold, is left out.

**At normal speed.** The tests play as fast as the computer can, which could hide a fault or make one up. `run.py game --speed 1`
(or `full`) plays the same presses at the console's own 59.73 frames a second, frame by frame, and says
whether the computer kept up. Then `run.py compare FAST.json NORMAL.json` must find every moment the same; give the two runs
different `--work` folders. It is still without a window, and `--jobs` should leave a processor core for each game.

**The other shortcuts.** `run.py shortcuts` (Linux) plays the same presses without the debug connection, in a window at normal speed, with
a sound device, and with code compiled while playing, and compares the game's whole memory at the end; and it compares warping with
walking in, and a fight with raised numbers with the same fight without. `--minutes 30 --seed 2` plays longer and otherwise.

Times are from an 18-core Mac. `full` needs `--checkpoints DIR`, a folder of savestates and recorded presses. They hold game data and
are not in this repository.

GitHub runs `engine` on all three systems for each push. It has no ROM and must never get one, so `game` is run by whoever makes
the change, and its result goes in the pull request (below).

## What you bring yourself

Everything here can be shared; what the tests play cannot. Without a file, its part is skipped or says so, and the scoreboard calls it
untested.

| Part | What you need | Why it is not here |
|---|---|---|
| `engine` | nothing | |
| `game`, `play`, `prove`, `diverge`, `hunt`, `fuzz`, `original`, `window` | your own ROMs, USA/Europe: The Broken Seal (SHA-1 `5c4695205413df7db52b9a184815a07783999971`), The Lost Age (`b500663220cb9bf56b9f8e8c0c544f1d6fa3a824`) | they are the games |
| `full`, `original tbs story` | a folder of recorded checkpoints, `--checkpoints DIR` | they hold the game's memory. `full/checkpoints.py` reads them; nothing here records a new set yet |
| `window --launcher` | a built app | it is built from your ROM on your computer |
| `android`, `windows` | Google's tools, Microsoft's trial | under their own terms; `setup` gets them |

Pictures, savestates and reports with pictures hold game data too: keep them on your computer. A clip or a page made from a run is for you,
not for a repository. `RULES.md`, `board.json`, `ledger.json`, `report.md` and `state.json` hold names, numbers and hashes only.

## The scoreboard

`RULES.md` says what counts as right, feature by feature: with the extras off the original game is the answer, each extra has a written
rule, and what is a matter of taste is decided by a person once. `run.py board` shows for each feature, system and game whether that was
shown: pass, fail or untested. It is counted from the reports of the runs, which every command adds by itself.

```text
python3 scripts/test/run.py board            the table and the score; --all says what is missing
python3 scripts/test/run.py board --keep     writes the state to board.json, refused when anything is worse
```

Stable features count with every box, untested ones too. Beta features are scored apart. Results count only for the code and the test file
they were made with, so after a change the boxes are empty until the tests have run again. A check that did not do the same in two
runs has failed. `score` is something else: the measure of a round of bug hunting.

## Linux, Android and Windows

| Command | Where the games run | What it needs |
|---|---|---|
| `run.py linux game` | a Linux container | Docker |
| `run.py android engine`, `game` | an Android emulator, or a phone on a cable | `run.py android setup`, once: about 8 GB of Google's tools and the emulator |
| `run.py windows game` | Windows 11 in a virtual machine | a Mac with an Apple processor, Microsoft's free 90-day trial, `run.py windows setup`, once: about 30 GB |

`run.py android doctor` and `run.py windows doctor` say what is missing. After setup nothing has to be clicked: each command starts
the emulator or the machine by itself, without a window, and leaves it on; `stop` turns it off and `clean` deletes it.

On Android the test stays on this computer and only the game runs there, so `play`, `prove`, `hunt`, `fuzz`, `original` and
`diverge` work too. It is the code of the app, not the app: a small program in its place gives it a screen to draw on, so the
app's Java half, touch and the building of a game on the phone are not tried. In Windows everything runs in the machine:
`engine`, `game` and `play`. Its pictures are drawn by the processor, as in the container, so faults of a graphics driver do not show.
Not covered in Windows: a game started with an empty ROM file. It opens a window there that asks for another ROM, and waits.

Both are slower than this computer: most checks take three to eight times as long.

## A bug, from finding it to the pull request

1. **Reproduce it.** `run.py play start`, then `run.py play press "U*80 .*200 SE"`: each command prints where the party is and writes
   a picture. `run.py play` lists the rest.
2. **Make it a test.** `run.py play test NAME` writes `bugs/NAME.py` with what you pressed. Say in it what must be true. See it fail.
3. **Fix it.**
4. **Prove it.** `run.py prove` plays every check in the code before your change and after it, on your computer:

```text
FIXED    bug debug room list 240x160
10 checks are exactly the same in both
PROVED: it fixes what failed and changes nothing else that is checked.
```

It writes `report.md` for the pull request, with no name, path, picture or game data in it. When a check plays differently than
before, `run.py diverge "NAME"` finds the first frame at which the two builds part, the button held there, the addresses that
differ and the function that was running.

A failed check leaves its presses, picture, facts, log and a savestate in `build/tests/work/out`.
`run.py play start --from "NAME"` goes on from there.

## Looking for bugs nobody has reported

`run.py hunt rooms tbs` (and `tla`) enters every room of a game in four set-ups: the console's view drawn by the processor, the same
view drawn by the graphics card, and the two larger views. They have to agree. Where they do not is a lead, largest first, in
`leads.txt`; `hunt sheet tla 33` puts the pictures of one room side by side. Many leads are no bug: read `hunt-log.md` first, it lists
them, what each round found, and what was tried in vain.

A round is: take a lead, write a file in `bugs/` that fails, repair it, then `game`, `prove`, `hunt rooms` for both games and `score`.
`score` compares with `ledger.json` and refuses a round that makes any room worse, drops a check, or empties a picture;
`score --keep` writes the new state down.

## Does it play like the original?

`run.py original` plays each recompiled game beside the original ROM on an emulator ([mGBA](https://github.com/mgba-emu/mgba), MPL
2.0, fetched and built once) with the same buttons, and compares the whole work memory after every frame: HP, items, coins, flags,
positions, random numbers. Without more words it is a short set of about two minutes; `run.py original tla rooms people events menus battles djinn`
goes through every room, everybody in it and every group of enemies, which takes hours. The original always starts from a savestate
of the recompiled game, and does so again wherever one of them needs a refresh longer, so what the recompiled game does on
purpose has to be left out: nine save files, its battle speed, its Hard Mode, the walking party leader. `--broken` shows that it
notices: it takes one HP from somebody in the original, changes the coins, and makes the sound too loud, too quiet, silent, too high
and too slow.

`run.py original tla transfer` needs both ROMs: it sends a finished save over an emulated cable from the original Broken Seal to the
original Lost Age, gives the same save to ours by Seamless Mode, and compares what arrives and what is kept. The saves are made up; for a
real one name it and its file: `GSR_TEST_FINISHED=FILE.sav:1`. The check `seamless ending` plays the real ending with Seamless Mode on; it
is skipped without a recording of it, which `GSR_TEST_ENDING` names (see `scenes.py`).

## Why tests can be shared though ROMs cannot

A test is a list of button presses and what must be true afterwards. The same presses give the same game, down to the last byte of
its memory, on every system tried so far. So a test holds nothing from the game, and anyone with their own ROM can run it.
`run.py compare a.json b.json` compares two reports of `game` (`build/tests/work/game.json`): a hash of the memory at each
moment they have in common.

## Writing one

A scene for every change belongs in `scenes.py`, a check for one bug in its own file in `bugs/`:

```python
def travel(view, mark):
    with Game(view) as g:
        g.new_game(skip_opening=True)
        g.run(80, "U")                  # hold UP for 80 frames
        g.run(200)
        return [] if g.room() == 5 else [f"walking up into Vale led to room {g.room()}, not 5"]
```

Then break what it checks once and see it fail. A bug whose fix is not in yet has a `KNOWN` line: it is listed and fails nothing,
until it passes; then the line has to go.

## What this does not show

It opens no real window and not the launcher, uses no real controller and plays through no speakers, and only an ear can tell
whether music sounds right. A picture is checked for being blank, having undrawn parts, or differing between two builds, not for
looking right. The Lost Age is played through its opening hours' places only.

ROMs, saves, savestates, pictures and code made from a ROM stay in the `build` folders, or for `run.py linux`, `android` and
`windows` in the Docker volume, the emulator (or your phone) and the virtual machine. `clean` empties those. Do not commit them.
