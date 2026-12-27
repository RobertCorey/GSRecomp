# For an AI agent working on this repository

You cannot see a screen, but you can play: every tool here takes button presses and answers with facts and a picture file you can
open. Details for people: `README.md` here.

| You want to | Run (`python3 scripts/test/run.py ...`) |
|---|---|
| know whether you can build and test here | `doctor` |
| check a change to engine, launcher or tools | `engine` |
| check a change to a game, the engine or `shared_game` | `game` |
| check the same sooner while you work on it | `game --quick`; the last run before you call it done is without `--quick` |
| check it on another system | `linux game`, `android engine`, `android game`, `android app`, `windows game`; `android doctor` and `windows doctor` say whether they are set up |
| check a change to the window, input, full screen, the F1 menu or quitting | `window` (Mac only), or one part: `window "tbs quitting"` |
| see what a player sees | `play start tbs` or `tla`, then `play press "U*80 SE"`, `play look`; open the picture it names |
| find where the game keeps a number | `play find 77`, change it in the game, `play narrow 71` |
| know what code is running | `play where` |
| look into a failed check | `play start --from "NAME"`; presses, log and picture are in the folder it was told |
| show that a fix works and harms nothing | `prove` |
| find why two builds differ | `diverge "NAME"` |
| look for bugs nobody has reported | `hunt rooms tbs` and `tla`, then `hunt sheet tla 33`; read `hunt-log.md` first |
| look for crashes, freezes and damaged memory | `fuzz run --minutes 30 --safe`, then `fuzz shrink FILE` on what it found |
| know whether a game plays like the original ROM | `original`, or `original tla battles --only 69` for one; `original tla recorded` plays the first 38 minutes of The Lost Age; a difference is real, or a feature that `original/lockstep.py` must leave out |
| know what works on which system, and what nobody has tested | `board`, `board --all`; what counts as right is in `RULES.md` |
| know whether a round of hunting made anything worse | `score`; `score --keep` when it did not |

## Rules

- **A bug is reproduced before it is fixed.** First a check in `bugs/` that fails because of it, then the fix. `play test NAME`
  writes the first draft from what you played.
- **Done means `prove` says PROVED**, or for a change without a bug that `game` passes and `prove` shows only `same`. Show the
  output. If something could not be run, say which and why.
- **Never make a check pass by weakening it**, by deleting it or by giving it a `KNOWN` line. If a check is wrong, say so and show why.
- **A new feature gets its rule in `RULES.md` before its check**, and the check's name goes under "Shown by". `board --agreed` is only for a change that somebody
  has looked at; say so in the commit.
- `CHANGED` in `prove` means the game no longer does the same with the same presses. Look at both pictures and run `diverge`. Only
  if the change is meant, pass `--expect NAME` and say so in the pull request.
- **Nothing from the game goes into Git, an issue or a pull request**: no ROM, save, savestate, picture, or code made from the ROM.
  Presses, facts, addresses and hashes are fine. `prove`'s `report.md` is made to be pasted.
- A failure that goes away when run again is a finding, not noise: the games are deterministic.

## Good to know

- Keys, always in quotes (the shell reads `*`): `A B SE ST U D L R LB RB`. `U*80` holds, `.*200` waits, `SE` taps. 60 frames are a second. Menus want about 60 frames
  between taps: `"SE .*60 A .*60"`.
- `mode` is `free`, `menu`, `battle` or `busy` (text, a scene, a door). After New Game with the opening skipped, The Broken Seal says
  `menu` until a menu has been opened once.
- `warp`, `strengthen` and `write` put the game where playing would take long. A bug that only shows after them may not be a real one:
  reach it by playing before you call it a bug.
- Rooms by number: 2 is the world map in both games, 5 is Vale (`tbs`), 44 Madra (`tla`). Wide views, where most drawing bugs are:
  `--view 360x240`, `--view 480x320`.
- One run at a time in a checkout. `play` may stay open meanwhile, but not across a rebuild on Windows. End it with `play stop`.
- Memory the same but picture different: look at the code that draws. Memory different: at the engine, the translation or a hook.
